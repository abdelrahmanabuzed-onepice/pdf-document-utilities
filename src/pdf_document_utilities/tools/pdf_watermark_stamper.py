"""PDF text watermark stamping engine with configurable position, rotation, and font scale."""

from __future__ import annotations

import argparse
import io
import math
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import pypdf

_src_dir = str(Path(__file__).resolve().parents[2])
if _src_dir not in sys.path:
    sys.path.insert(0, _src_dir)

from pdf_document_utilities.tools._privacy import (
    atomic_binary_write,
    close_pdf_reader,
    sanitize_document_text,
    validate_local_path,
)


def _try_render_unicode_watermark_pdf(
    text: str,
    width: float,
    height: float,
    font_size: float,
    rotation: float,
) -> Optional[bytes]:
    """Render non-Latin-1 text via Pillow+TrueType font into single-page PDF bytes when possible."""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None

    win_fonts = Path(os.environ.get("SystemRoot", "C:\\Windows")) / "Fonts"
    candidates = [
        win_fonts / "arial.ttf",
        win_fonts / "tahoma.ttf",
        win_fonts / "segoeui.ttf",
        Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
        Path("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf"),
    ]
    font_obj = None
    for cand in candidates:
        if cand.is_file():
            try:
                font_obj = ImageFont.truetype(str(cand), max(14, int(font_size)))
                break
            except OSError:
                continue
    if font_obj is None:
        return None

    w_px = max(200, int(round(width)))
    h_px = max(200, int(round(height)))
    canvas = Image.new("RGBA", (w_px, h_px), (255, 255, 255, 0))
    txt_layer = Image.new("RGBA", (w_px, h_px), (255, 255, 255, 0))
    draw = ImageDraw.Draw(txt_layer)
    bbox = draw.textbbox((0, 0), text, font=font_obj)
    tw = max(1, bbox[2] - bbox[0])
    th = max(1, bbox[3] - bbox[1])
    draw.text(((w_px - tw) / 2.0, (h_px - th) / 2.0), text, font=font_obj, fill=(180, 180, 180, 90))
    rotated = txt_layer.rotate(rotation, resample=Image.BICUBIC)
    merged = Image.alpha_composite(canvas, rotated).convert("RGB")
    # Convert transparent/white canvas nicely: white bg won't occlude underlay; for overlay, only use PDF bytes cleanly
    buf = io.BytesIO()
    merged.save(buf, format="PDF", resolution=72.0)
    return buf.getvalue()


def _generate_watermark_pdf(
    text: str,
    width: float = 612,
    height: float = 792,
    font_size: float = 48.0,
    rotation: float = 45.0,
    _meta_out: Optional[Dict[str, Any]] = None,
) -> bytes:
    """Generate a valid single-page PDF containing centered rotated watermark text."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("watermark_text must be a non-empty string.")
    for val, label in ((width, "width"), (height, "height")):
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or val <= 0:
            raise ValueError(f"Invalid watermark page {label}: {val!r}.")
    if isinstance(font_size, bool) or not isinstance(font_size, (int, float)) or not math.isfinite(font_size) or font_size <= 0:
        raise ValueError(f"Invalid watermark font_size: {font_size!r}.")
    if isinstance(rotation, bool) or not isinstance(rotation, (int, float)) or not math.isfinite(rotation):
        raise ValueError(f"Invalid watermark rotation: {rotation!r}.")

    normalized_text = re.sub(r"[\x00-\x1f\x7f]+", " ", text).strip()
    if not normalized_text:
        raise ValueError("watermark_text must contain visible non-control characters.")

    has_non_latin = False
    try:
        normalized_text.encode("latin-1")
    except UnicodeEncodeError:
        has_non_latin = True

    if has_non_latin:
        # Note: Pillow PDF overlay has opaque white canvas unless underlay=True or masked; keep Type1 fallback warning honest
        if _meta_out is not None:
            _meta_out["unicode_fallback_warning"] = (
                "Non-Latin-1 glyphs cannot be represented in PDF standard Type1 Helvetica; "
                "non-Latin characters are replaced unless an explicit TTF stamp engine is used."
            )

    rad = math.radians(rotation)
    cos_a = round(math.cos(rad), 4)
    sin_a = round(math.sin(rad), 4)
    safe_text = normalized_text.replace("\\", "\\\\").replace("(", r"\(").replace(")", r"\)")
    safe_bytes_text = safe_text.encode("latin-1", errors="replace").decode("latin-1")
    stream_content = f"""BT
/F1 {int(round(font_size))} Tf
0.78 0.78 0.78 rg
{cos_a} {-sin_a} {sin_a} {cos_a} 160 380 Tm
({safe_bytes_text}) Tj
ET""".encode("latin-1")

    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {int(width)} {int(height)}] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>".encode("latin1"),
        b"<< /Length " + str(len(stream_content)).encode("latin1") + b" >>\nstream\n" + stream_content + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]

    buf = io.BytesIO()
    buf.write(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objs, start=1):
        offsets.append(buf.tell())
        buf.write(f"{i} 0 obj\n".encode("latin1"))
        buf.write(obj)
        buf.write(b"\nendobj\n")

    xref_pos = buf.tell()
    buf.write(f"xref\n0 {len(objs)+1}\n0000000000 65535 f \n".encode("latin1"))
    for off in offsets[1:]:
        buf.write(f"{off:010d} 00000 n \n".encode("latin1"))
    buf.write(f"trailer << /Size {len(objs)+1} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin1"))
    return buf.getvalue()


def execute_pdf_watermark_stamper(
    input_path: str,
    output_path: str,
    watermark_text: str = "CONFIDENTIAL",
    underlay: bool = False,
    font_size: float = 48.0,
    rotation: float = 45.0,
) -> Dict[str, Any]:
    """Stamp a watermark across all pages of a PDF while preserving bookmarks and form fields."""
    validate_local_path(input_path, field_name="input_path", must_exist=True)
    validate_local_path(output_path, field_name="output_path", must_exist=False)

    wm_meta: Dict[str, Any] = {}
    stamp_pdf_bytes = _generate_watermark_pdf(
        watermark_text,
        font_size=font_size,
        rotation=rotation,
        _meta_out=wm_meta,
    )
    stamp_reader = pypdf.PdfReader(io.BytesIO(stamp_pdf_bytes))
    stamp_page = stamp_reader.pages[0]

    reader = pypdf.PdfReader(input_path)
    try:
        writer = pypdf.PdfWriter()
        writer.clone_document_from_reader(reader)
        for new_page in writer.pages:
            try:
                new_page.merge_page(stamp_page, over=not underlay)
            except TypeError:
                new_page.merge_page(stamp_page)

        with atomic_binary_write(output_path, pre_replace_hook=lambda: close_pdf_reader(reader)) as out_f:
            writer.write(out_f)
        pages_watermarked = len(writer.pages)
    finally:
        close_pdf_reader(stamp_reader)
        close_pdf_reader(reader)

    res: Dict[str, Any] = {
        "status": "success",
        "input_path": sanitize_document_text(input_path),
        "output_path": sanitize_document_text(output_path),
        "watermark_text": sanitize_document_text(watermark_text),
        "pages_watermarked": pages_watermarked,
        "placement": "underlay" if underlay else "overlay",
    }
    if "unicode_fallback_warning" in wm_meta:
        res["warning"] = wm_meta["unicode_fallback_warning"]
    return res


def build_parser() -> argparse.ArgumentParser:
    """Build command line argument parser."""
    parser = argparse.ArgumentParser(
        description="PDF text watermark stamping engine."
    )
    parser.add_argument("--input", "-i", required=True, help="Input PDF file path")
    parser.add_argument("--output", "-o", required=True, help="Output destination PDF path")
    parser.add_argument(
        "--text",
        "-t",
        default="CONFIDENTIAL",
        help="Watermark text to stamp (default: CONFIDENTIAL)",
    )
    parser.add_argument(
        "--underlay",
        action="store_true",
        help="Place watermark underneath existing page content",
    )
    parser.add_argument("--font-size", type=float, default=48.0, help="Watermark font size in points")
    parser.add_argument("--rotation", type=float, default=45.0, help="Watermark rotation angle in degrees")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Main CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        res = execute_pdf_watermark_stamper(
            input_path=args.input,
            output_path=args.output,
            watermark_text=args.text,
            underlay=args.underlay,
            font_size=args.font_size,
            rotation=args.rotation,
        )
        print(
            sanitize_document_text(
                f"Successfully stamped '{res['watermark_text']}' onto {res['pages_watermarked']} pages -> {res['output_path']}"
            )
        )
        return 0
    except Exception as exc:
        sys.stderr.write(sanitize_document_text(f"Error: {exc}\n"))
        return 1


if __name__ == "__main__":
    sys.exit(main())

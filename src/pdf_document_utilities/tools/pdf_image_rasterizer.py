"""PDF embedded image extraction and page rasterization utility."""

from __future__ import annotations

import argparse
import io
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
import pypdf

_src_dir = str(Path(__file__).resolve().parents[2])
if _src_dir not in sys.path:
    sys.path.insert(0, _src_dir)

from pdf_document_utilities.tools._privacy import (
    atomic_binary_write,
    close_pdf_reader,
    sanitize_document_text,
    validate_local_path,
    validate_output_dir,
)

_ALLOWED_IMAGE_EXTENSIONS = frozenset({"png", "jpg", "jpeg"})


def _transcode_image_bytes(raw_bytes: bytes, target_ext: str) -> bytes:
    """Ensure extracted bytes match target_ext ('png' or 'jpg'/'jpeg') using Pillow when needed."""
    want_fmt = "JPEG" if target_ext in ("jpg", "jpeg") else "PNG"
    if target_ext == "png" and raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        return raw_bytes
    if want_fmt == "JPEG" and raw_bytes.startswith(b"\xff\xd8\xff"):
        return raw_bytes
    try:
        from PIL import Image
    except ImportError:
        return raw_bytes
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            out_buf = io.BytesIO()
            if want_fmt == "JPEG" and img.mode in ("RGBA", "LA", "P"):
                img = img.convert("RGB")
            img.save(out_buf, format=want_fmt)
            return out_buf.getvalue()
    except Exception:
        return raw_bytes


def execute_pdf_image_rasterizer(
    input_path: str,
    output_dir: str,
    page_numbers: Optional[List[int]] = None,
    image_format: str = "png",
) -> Dict[str, Any]:
    """Extract embedded raster images from PDF pages.

    Args:
        input_path: Path to target PDF.
        output_dir: Directory where extracted images will be saved.
        page_numbers: Optional 1-indexed list of pages to scan.
        image_format: Target format extension ('png', 'jpg', or 'jpeg').

    Returns:
        Structured dictionary reporting extracted images and file paths.
    """
    validate_local_path(input_path, field_name="input_path", must_exist=True)
    if not isinstance(image_format, str) or not image_format.strip():
        raise ValueError("image_format must be a non-empty string ('png', 'jpg', or 'jpeg').")
    safe_ext = re.sub(r"[^a-z0-9]", "", image_format.lower())
    if safe_ext not in _ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError(
            f"Unsupported image_format: {image_format!r}. Choose 'png', 'jpg', or 'jpeg'."
        )

    if page_numbers is not None and not isinstance(page_numbers, (list, tuple)):
        raise ValueError("page_numbers must be a list or tuple of 1-indexed page numbers.")
    validate_output_dir(output_dir, field_name="output_dir")

    reader = pypdf.PdfReader(input_path)
    try:
        total_pages = len(reader.pages)

        if page_numbers:
            target_indices = [
                p - 1 for p in page_numbers
                if not isinstance(p, bool) and isinstance(p, int) and 1 <= p <= total_pages
            ]
        else:
            target_indices = list(range(total_pages))

        extracted_images: List[Dict[str, Any]] = []

        for idx in target_indices:
            page = reader.pages[idx]
            for img_idx, img in enumerate(page.images):
                file_name = f"page_{idx + 1}_img_{img_idx + 1}.{safe_ext}"
                file_path = os.path.join(output_dir, file_name)
                validate_local_path(file_path, field_name="image_output_path", must_exist=False)

                out_bytes = _transcode_image_bytes(img.data, safe_ext)
                with atomic_binary_write(file_path) as f:
                    f.write(out_bytes)

                extracted_images.append({
                    "page": idx + 1,
                    "image_index": img_idx + 1,
                    "file_path": sanitize_document_text(file_path),
                    "size_bytes": len(out_bytes),
                    "original_name": sanitize_document_text(str(img.name)),
                })
    finally:
        close_pdf_reader(reader)

    return {
        "status": "success",
        "input_path": sanitize_document_text(input_path),
        "output_directory": sanitize_document_text(output_dir),
        "images_extracted": len(extracted_images),
        "pages_scanned": len(target_indices),
        "files": extracted_images,
    }


def build_parser() -> argparse.ArgumentParser:
    """Build command line argument parser."""
    parser = argparse.ArgumentParser(
        description="PDF embedded image extraction and page rasterization utility."
    )
    parser.add_argument("--input", "-i", required=True, help="Input PDF file path")
    parser.add_argument("--output-dir", "-o", required=True, help="Output directory for extracted images")
    parser.add_argument(
        "--pages",
        "-p",
        type=int,
        nargs="+",
        help="Specific 1-indexed page numbers to scan",
    )
    parser.add_argument(
        "--format",
        "-f",
        choices=["png", "jpg", "jpeg"],
        default="png",
        help="Image file extension",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Main CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        res = execute_pdf_image_rasterizer(
            input_path=args.input,
            output_dir=args.output_dir,
            page_numbers=args.pages,
            image_format=args.format,
        )
        print(f"Extracted {res['images_extracted']} images to {res['output_directory']}")
        return 0
    except Exception as exc:
        sys.stderr.write(sanitize_document_text(f"Error: {exc}\n"))
        return 1


if __name__ == "__main__":
    sys.exit(main())

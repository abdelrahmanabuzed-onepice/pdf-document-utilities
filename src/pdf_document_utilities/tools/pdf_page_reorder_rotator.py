"""PDF page reordering, rearrangement, and rotation tool."""

from __future__ import annotations

import argparse
import os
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
)


def execute_pdf_page_reorder_rotator(
    input_path: str,
    output_path: str,
    page_order: Optional[List[int]] = None,
    rotations: Optional[Dict[int, int]] = None,
    global_rotation: int = 0,
) -> Dict[str, Any]:
    """Reorder and rotate pages of a PDF document.

    Args:
        input_path: Path to target PDF document.
        output_path: Output path for modified PDF.
        page_order: 1-indexed list of page order (e.g. [3, 1, 2]). Defaults to sequential.
        rotations: Dictionary mapping 1-indexed page numbers to rotation angles (90, 180, 270).
        global_rotation: Rotation angle applied to all pages not explicitly mapped.

    Returns:
        Structured dictionary summarizing executed reordering and rotations.
    """
    if isinstance(global_rotation, bool) or global_rotation not in (0, 90, 180, 270):
        raise ValueError(f"Invalid global_rotation angle: {global_rotation!r}. Expected 0, 90, 180, or 270.")
    rotations = rotations or {}
    if not isinstance(rotations, dict):
        raise ValueError("rotations must be a mapping of 1-indexed page number to angle.")
    for p_key, rot_val in rotations.items():
        if isinstance(p_key, bool) or not isinstance(p_key, int):
            raise ValueError(f"Invalid page number key in rotations: {p_key!r}.")
        if isinstance(rot_val, bool) or rot_val not in (0, 90, 180, 270):
            raise ValueError(f"Invalid rotation angle for page {p_key}: {rot_val!r}. Expected 0, 90, 180, or 270.")
    if page_order is not None and not isinstance(page_order, (list, tuple)):
        raise ValueError("page_order must be a list or tuple of 1-indexed page numbers.")
    validate_local_path(input_path, field_name="input_path", must_exist=True)
    validate_local_path(output_path, field_name="output_path", must_exist=False)

    reader = pypdf.PdfReader(input_path)
    try:
        total_pages = len(reader.pages)

        if page_order is None or (isinstance(page_order, (list, tuple)) and len(page_order) == 0):
            page_order = list(range(1, total_pages + 1))

        writer = pypdf.PdfWriter()
        applied_rotations: Dict[int, int] = {}

        for target_p in page_order:
            if isinstance(target_p, bool):
                continue
            if not isinstance(target_p, int) or not (1 <= target_p <= total_pages):
                raise ValueError(f"Page number {target_p!r} is out of range (1..{total_pages}).")
            added_page = writer.add_page(reader.pages[target_p - 1])
            rot = rotations.get(target_p, global_rotation)
            if rot in (90, 180, 270):
                added_page.rotate(rot)
                applied_rotations[target_p] = rot

        with atomic_binary_write(output_path, pre_replace_hook=lambda: close_pdf_reader(reader)) as out_f:
            writer.write(out_f)
        output_page_count = len(writer.pages)
    finally:
        close_pdf_reader(reader)

    return {
        "status": "success",
        "input_path": sanitize_document_text(input_path),
        "output_path": sanitize_document_text(output_path),
        "original_page_count": total_pages,
        "output_page_count": output_page_count,
        "page_order": page_order,
        "rotations_applied": applied_rotations,
    }


def build_parser() -> argparse.ArgumentParser:
    """Build command line argument parser."""
    parser = argparse.ArgumentParser(
        description="PDF page reordering, rearrangement, and rotation tool."
    )
    parser.add_argument("--input", "-i", required=True, help="Input PDF file path")
    parser.add_argument("--output", "-o", required=True, help="Output destination PDF path")
    parser.add_argument(
        "--order",
        "-p",
        type=int,
        nargs="+",
        help="1-indexed sequence of page numbers (e.g. 3 1 2)",
    )
    parser.add_argument(
        "--rotate",
        "-r",
        type=int,
        choices=[0, 90, 180, 270],
        default=0,
        help="Uniform rotation angle in degrees clockwise",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Main CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        res = execute_pdf_page_reorder_rotator(
            input_path=args.input,
            output_path=args.output,
            page_order=args.order,
            global_rotation=args.rotate,
        )
        print(f"Reordered PDF written to {res['output_path']} ({res['output_page_count']} pages)")
        return 0
    except Exception as exc:
        sys.stderr.write(sanitize_document_text(f"Error: {exc}\n"))
        return 1


if __name__ == "__main__":
    sys.exit(main())

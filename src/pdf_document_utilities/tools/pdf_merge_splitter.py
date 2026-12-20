"""PDF merging and page range splitting utility utilizing offline stream processing."""

from __future__ import annotations

import argparse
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
)


def _parse_page_ranges(range_str: str, max_pages: int) -> List[int]:
    """Parse comma-separated page ranges (e.g. '1-3,5,7-9') into zero-indexed integer list."""
    if not isinstance(range_str, str):
        raise ValueError("page_ranges must be a comma-separated string.")
    pages = []
    for part in range_str.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", part)
            if not m:
                raise ValueError(f"Invalid page range segment: '{part}' (expected positive N-M).")
            raw_start = int(m.group(1))
            raw_end = int(m.group(2))
            if raw_start < 1 or raw_end < 1:
                raise ValueError(f"Page numbers must be >= 1 in range '{part}'.")
            if raw_start > raw_end:
                raise ValueError(f"Invalid inverted page range: '{part}'")
            start = max(1, raw_start)
            end = min(max_pages, raw_end)
            if start <= end:
                pages.extend(range(start - 1, end))
        else:
            if not re.fullmatch(r"\d+", part):
                raise ValueError(f"Invalid page number: '{part}' (expected positive integer).")
            p = int(part)
            if p < 1:
                raise ValueError(f"Page number must be >= 1, got '{part}'.")
            if 1 <= p <= max_pages:
                pages.append(p - 1)
    return pages


def execute_pdf_merge_splitter(
    mode: str,
    input_files: List[str],
    output_path: str,
    page_ranges: Optional[str] = None,
    rotation: int = 0,
) -> Dict[str, Any]:
    """Merge multiple PDFs or split a PDF across designated page ranges.

    Args:
        mode: Operation mode ('merge' or 'split').
        input_files: List of input PDF file paths.
        output_path: Target path for output PDF file.
        page_ranges: 1-indexed page ranges for splitting (e.g. '1-3,5').
        rotation: Optional rotation angle (0, 90, 180, 270) to apply.

    Returns:
        Structured dictionary reporting operations and final page count.
    """
    if mode not in ("merge", "split"):
        raise ValueError(f"Unknown mode: {mode}. Choose 'merge' or 'split'.")
    if page_ranges is not None and not isinstance(page_ranges, str):
        raise ValueError("page_ranges must be a string (e.g. '1-3,5').")
    if isinstance(rotation, bool) or rotation not in (0, 90, 180, 270):
        raise ValueError(f"Invalid rotation angle: {rotation!r}. Expected 0, 90, 180, or 270.")
    if not isinstance(input_files, (list, tuple)):
        raise ValueError("input_files must be a list or tuple of PDF file paths.")
    if not input_files:
        raise ValueError("At least one input PDF file is required.")
    for f in input_files:
        validate_local_path(f, field_name="input_path", must_exist=True)
    validate_local_path(output_path, field_name="output_path", must_exist=False)

    writer = pypdf.PdfWriter()
    readers: List[pypdf.PdfReader] = []

    def _close_all_readers() -> None:
        for r in readers:
            close_pdf_reader(r)

    try:
        if mode == "merge":
            total_source_pages = 0
            for f in input_files:
                reader = pypdf.PdfReader(f)
                readers.append(reader)
                for page in reader.pages:
                    added_page = writer.add_page(page)
                    if rotation in (90, 180, 270):
                        added_page.rotate(rotation)
                    total_source_pages += 1

        elif mode == "split":
            source_file = input_files[0]
            reader = pypdf.PdfReader(source_file)
            readers.append(reader)
            total_source_pages = len(reader.pages)

            if page_ranges:
                if not page_ranges.strip():
                    raise ValueError("page_ranges cannot be blank whitespace when provided.")
                selected_indices = _parse_page_ranges(page_ranges, total_source_pages)
                if not selected_indices:
                    raise ValueError(
                        f"No valid pages in range '{page_ranges}' for {total_source_pages}-page document."
                    )
            else:
                selected_indices = list(range(total_source_pages))

            for idx in selected_indices:
                added_page = writer.add_page(reader.pages[idx])
                if rotation in (90, 180, 270):
                    added_page.rotate(rotation)
        else:
            raise ValueError(f"Unknown mode: {mode}. Choose 'merge' or 'split'.")

        with atomic_binary_write(output_path, pre_replace_hook=_close_all_readers) as out_f:
            writer.write(out_f)
        pages_written = len(writer.pages)
    finally:
        _close_all_readers()

    return {
        "status": "success",
        "mode": mode,
        "input_files": [sanitize_document_text(f) for f in input_files],
        "output_path": sanitize_document_text(output_path),
        "pages_written": pages_written,
        "rotation_applied": rotation,
    }


def build_parser() -> argparse.ArgumentParser:
    """Build command line argument parser."""
    parser = argparse.ArgumentParser(
        description="PDF merging and page range splitting utility."
    )
    parser.add_argument(
        "--mode",
        "-m",
        choices=["merge", "split"],
        required=True,
        help="Operation mode: 'merge' or 'split'",
    )
    parser.add_argument(
        "--inputs",
        "-i",
        nargs="+",
        required=True,
        help="Input PDF file path(s)",
    )
    parser.add_argument("--output", "-o", required=True, help="Output destination PDF path")
    parser.add_argument(
        "--pages",
        "-p",
        help="Page range expression for split mode (e.g. '1-4,7,9-12')",
    )
    parser.add_argument(
        "--rotate",
        "-r",
        type=int,
        choices=[0, 90, 180, 270],
        default=0,
        help="Clockwise rotation degrees",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Main CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        res = execute_pdf_merge_splitter(
            mode=args.mode,
            input_files=args.inputs,
            output_path=args.output,
            page_ranges=args.pages,
            rotation=args.rotate,
        )
        print(f"Success: {res['mode'].capitalize()} written {res['pages_written']} pages to {res['output_path']}")
        return 0
    except Exception as exc:
        sys.stderr.write(sanitize_document_text(f"Error: {exc}\n"))
        return 1


if __name__ == "__main__":
    sys.exit(main())

"""PDF hierarchical bookmark outline and Table of Contents injection builder."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
import pypdf

_src_dir = str(Path(__file__).resolve().parents[2])
if _src_dir not in sys.path:
    sys.path.insert(0, _src_dir)

from pdf_document_utilities.tools._privacy import (
    atomic_binary_write,
    close_pdf_reader,
    has_symlink_or_reparse_ancestor,
    is_symlink_or_reparse,
    read_safe_bytes_file,
    sanitize_document_text,
    validate_local_path,
)

_MAX_BOOKMARK_DEPTH = 64


def execute_pdf_bookmark_toc_builder(
    input_path: str,
    output_path: str,
    bookmarks: List[Dict[str, Any]],
) -> Dict[str, Any]:
    """Inject hierarchical outline bookmarks into a PDF document.

    Args:
        input_path: Path to target PDF document.
        output_path: Output path for PDF with outline bookmarks.
        bookmarks: List of bookmark objects, each having 'title', 'page' (1-indexed),
                   and optional nested 'children' list.

    Returns:
        Structured dictionary summarizing injected bookmarks.
    """
    validate_local_path(input_path, field_name="input_path", must_exist=True)
    validate_local_path(output_path, field_name="output_path", must_exist=False)
    if not isinstance(bookmarks, list):
        raise ValueError("bookmarks must be a list of bookmark definitions.")

    reader = pypdf.PdfReader(input_path)
    try:
        total_pages = len(reader.pages)
        if total_pages == 0:
            raise ValueError("Cannot inject bookmarks into a PDF with zero pages.")

        writer = pypdf.PdfWriter()
        writer.clone_document_from_reader(reader)

        injected_count = 0
        seen_containers: Set[int] = set()

        def add_outline_recursive(items: List[Dict[str, Any]], parent_outline=None, depth: int = 0) -> None:
            nonlocal injected_count
            if depth > _MAX_BOOKMARK_DEPTH:
                raise ValueError(f"Bookmark nesting depth exceeds maximum of {_MAX_BOOKMARK_DEPTH}.")
            container_id = id(items)
            if container_id in seen_containers:
                raise ValueError("Cyclic bookmark hierarchy detected.")
            seen_containers.add(container_id)
            try:
                for item in items:
                    if not isinstance(item, dict):
                        raise ValueError("Each bookmark entry must be a mapping object.")
                    raw_title = str(item.get("title", "Untitled"))
                    title = re.sub(r"[\x00-\x1f\x7f]+", " ", raw_title).strip() or "Untitled"
                    raw_page = item.get("page", 1)
                    if isinstance(raw_page, bool) or not isinstance(raw_page, (int, str)):
                        raise ValueError(f"Invalid bookmark page value: {raw_page!r}.")
                    page_num = int(raw_page) - 1
                    if not (0 <= page_num < total_pages):
                        raise ValueError(f"Bookmark page {int(raw_page)} is out of bounds (1..{total_pages}).")

                    outline_item = writer.add_outline_item(
                        title=title,
                        page_number=page_num,
                        parent=parent_outline,
                    )
                    injected_count += 1

                    children = item.get("children", [])
                    if children:
                        if not isinstance(children, list):
                            raise ValueError("Bookmark 'children' must be a list.")
                        add_outline_recursive(children, parent_outline=outline_item, depth=depth + 1)
            finally:
                seen_containers.discard(container_id)

        add_outline_recursive(bookmarks)

        with atomic_binary_write(output_path, pre_replace_hook=lambda: close_pdf_reader(reader)) as out_f:
            writer.write(out_f)
    finally:
        close_pdf_reader(reader)

    return {
        "status": "success",
        "input_path": sanitize_document_text(input_path),
        "output_path": sanitize_document_text(output_path),
        "bookmarks_injected": injected_count,
        "total_pages": total_pages,
    }


def build_parser() -> argparse.ArgumentParser:
    """Build command line argument parser."""
    parser = argparse.ArgumentParser(
        description="PDF hierarchical bookmark outline and Table of Contents injection builder."
    )
    parser.add_argument("--input", "-i", required=True, help="Input PDF file path")
    parser.add_argument("--output", "-o", required=True, help="Output PDF destination path")
    parser.add_argument(
        "--bookmarks-json",
        "-b",
        required=True,
        help="Path to JSON file containing bookmark definitions or JSON string",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Main CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if any(ord(ch) < 32 or ord(ch) == 127 for ch in args.bookmarks_json):
            raise ValueError("Invalid control character in bookmarks_json.")
        stripped_bm = args.bookmarks_json.lstrip("\ufeff").strip()
        if stripped_bm.startswith(("[", "{")):
            b_data = json.loads(stripped_bm)
        else:
            if is_symlink_or_reparse(args.bookmarks_json) or has_symlink_or_reparse_ancestor(args.bookmarks_json):
                raise ValueError(sanitize_document_text(f"Refusing symlink/reparse bookmarks_json: {args.bookmarks_json}"))
            if os.path.isfile(args.bookmarks_json):
                max_json_bytes = 10 * 1024 * 1024
                raw_json = read_safe_bytes_file(
                    args.bookmarks_json,
                    field_name="bookmarks_json",
                    max_bytes=max_json_bytes,
                )
                b_data = json.loads(raw_json.decode("utf-8-sig"))
            else:
                b_data = json.loads(args.bookmarks_json)
        if not isinstance(b_data, (list, dict)):
            raise ValueError("Bookmarks JSON must decode to a list or bookmark object.")

        res = execute_pdf_bookmark_toc_builder(
            input_path=args.input,
            output_path=args.output,
            bookmarks=b_data if isinstance(b_data, list) else [b_data],
        )
        print(f"Injected {res['bookmarks_injected']} bookmarks into {res['output_path']}")
        return 0
    except Exception as exc:
        sys.stderr.write(sanitize_document_text(f"Error: {exc}\n"))
        return 1


if __name__ == "__main__":
    sys.exit(main())

"""PDF tabular structure detection and CSV extraction engine."""

from __future__ import annotations

import argparse
import csv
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
    atomic_write_text,
    close_pdf_reader,
    csv_safe_cell,
    sanitize_document_text,
    validate_local_path,
)


def _extract_tables_from_text(text: str, min_columns: int = 2) -> List[List[List[str]]]:
    """Parse structured text lines into detected table matrix representations."""
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    tables: List[List[List[str]]] = []
    current_table: List[List[str]] = []

    for line in lines:
        # Check if line contains pipe or multi-space column separators
        if "|" in line:
            stripped = line.strip()
            if stripped.startswith("|") and stripped.endswith("|") and len(stripped) > 1:
                stripped = stripped[1:-1]
            parts = [p.strip() for p in stripped.split("|")]
            has_enough = sum(1 for p in parts if p) >= min_columns
        else:
            parts = [p.strip() for p in re.split(r"\s{2,}|\t+", line) if p.strip()]
            has_enough = len(parts) >= min_columns

        if has_enough:
            current_table.append(parts)
        else:
            if len(current_table) >= 2:
                tables.append(current_table)
            current_table = []

    if len(current_table) >= 2:
        tables.append(current_table)

    return tables


def execute_pdf_table_extractor(
    input_path: str,
    output_path: Optional[str] = None,
    page_numbers: Optional[List[int]] = None,
    min_columns: int = 2,
    redact_privacy: bool = True,
    excel_bom: bool = False,
) -> Dict[str, Any]:
    """Extract structured tabular data from PDF documents into sanitized CSV matrices."""
    if isinstance(min_columns, bool) or not isinstance(min_columns, int) or min_columns < 1:
        raise ValueError("min_columns must be an integer >= 1.")
    if page_numbers is not None and not isinstance(page_numbers, (list, tuple)):
        raise ValueError("page_numbers must be a list or tuple of 1-indexed page numbers.")
    validate_local_path(input_path, field_name="input_path", must_exist=True)
    if output_path is not None:
        validate_local_path(output_path, field_name="output_path", must_exist=False)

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

        all_tables: List[Dict[str, Any]] = []
        flat_rows: List[List[str]] = []

        for idx in target_indices:
            page = reader.pages[idx]
            try:
                text = page.extract_text(extraction_mode="layout") or ""
            except (TypeError, KeyError):
                text = page.extract_text() or ""
            if redact_privacy:
                text = sanitize_document_text(text)
            page_tables = _extract_tables_from_text(text, min_columns=min_columns)

            for t_idx, tbl in enumerate(page_tables):
                all_tables.append({
                    "page": idx + 1,
                    "table_index": t_idx + 1,
                    "row_count": len(tbl),
                    "column_count": max(len(r) for r in tbl) if tbl else 0,
                    "rows": tbl,
                })
                flat_rows.extend(tbl)

        if output_path:
            out_enc = "utf-8-sig" if excel_bom else "utf-8"
            buf = io.StringIO()
            if flat_rows:
                max_cols = max(len(r) for r in flat_rows)
                writer = csv.writer(buf)
                for row in flat_rows:
                    padded = row + [""] * (max_cols - len(row))
                    writer.writerow([csv_safe_cell(cell) for cell in padded])
            atomic_write_text(output_path, buf.getvalue(), encoding=out_enc, newline="")
    finally:
        close_pdf_reader(reader)

    return {
        "status": "success",
        "input_path": sanitize_document_text(input_path),
        "output_path": sanitize_document_text(output_path) if output_path else None,
        "tables_detected": len(all_tables),
        "total_rows_extracted": len(flat_rows),
        "tables": all_tables,
    }


def build_parser() -> argparse.ArgumentParser:
    """Build command line argument parser."""
    parser = argparse.ArgumentParser(
        description="PDF tabular structure detection and CSV extraction engine."
    )
    parser.add_argument("--input", "-i", required=True, help="Input PDF file path")
    parser.add_argument("--output", "-o", help="Output CSV file path")
    parser.add_argument(
        "--pages",
        "-p",
        type=int,
        nargs="+",
        help="Specific 1-indexed page numbers to scan",
    )
    parser.add_argument(
        "--min-cols",
        "-c",
        type=int,
        default=2,
        help="Minimum columns to qualify as tabular data",
    )
    parser.add_argument("--excel-bom", action="store_true", help="Write UTF-8-SIG BOM for Arabic Excel CSV compatibility")
    parser.add_argument("--no-redact", action="store_true", help="Disable automatic IP/user-path privacy redaction")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Main CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        res = execute_pdf_table_extractor(
            input_path=args.input,
            output_path=args.output,
            page_numbers=args.pages,
            min_columns=args.min_cols,
            redact_privacy=not args.no_redact,
            excel_bom=args.excel_bom,
        )
        print(f"Extracted {res['tables_detected']} tables ({res['total_rows_extracted']} rows) from {res['input_path']}")
        return 0
    except Exception as exc:
        sys.stderr.write(sanitize_document_text(f"Error: {exc}\n"))
        return 1


if __name__ == "__main__":
    sys.exit(main())

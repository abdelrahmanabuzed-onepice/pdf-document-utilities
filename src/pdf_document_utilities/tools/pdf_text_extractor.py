"""PDF text extraction utility preserving layout with IOC redaction and Arabic metrics."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from typing import Any, Dict, List, Optional
import pypdf

from pdf_document_utilities.tools._privacy import sanitize_document_text

_EMAIL_RE = re.compile(r"[a-zA-Z0-9_.+-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
_URL_RE = re.compile(r"https?://[^\s<>\"']+")


def execute_pdf_text_extractor(
    input_path: str,
    output_path: Optional[str] = None,
    output_format: str = "text",
    page_numbers: Optional[List[int]] = None,
    redact_public_ips: bool = True,
) -> Dict[str, Any]:
    """Extract textual content from PDF pages with bilingual Arabic stats and IOC scrubbing."""
    if not os.path.isfile(input_path):
        raise FileNotFoundError(sanitize_document_text(f"PDF document not found: {input_path}"))
    fmt = output_format.lower()
    if fmt not in ("text", "json"):
        raise ValueError(f"Unsupported output_format: {output_format!r}. Choose 'text' or 'json'.")

    reader = pypdf.PdfReader(input_path)
    total_pages = len(reader.pages)

    if page_numbers:
        target_indices = [p - 1 for p in page_numbers if 1 <= p <= total_pages]
    else:
        target_indices = list(range(total_pages))

    pages_text: List[Dict[str, Any]] = []
    full_text_chunks: List[str] = []
    found_urls: List[str] = []
    found_emails: List[str] = []
    arabic_chars_total = 0

    for idx in target_indices:
        page = reader.pages[idx]
        raw_extracted = page.extract_text() or ""
        safe_extracted = sanitize_document_text(raw_extracted, redact_ips=redact_public_ips)
        arabic_chars_total += sum(1 for ch in safe_extracted if "\u0600" <= ch <= "\u06FF")

        for u in _URL_RE.findall(safe_extracted):
            cleaned_u = u.rstrip(".,;:)]}>")
            if cleaned_u not in found_urls:
                found_urls.append(cleaned_u)
        for em in _EMAIL_RE.findall(safe_extracted):
            em_low = em.lower()
            if em_low not in found_emails:
                found_emails.append(em_low)

        pages_text.append({
            "page_number": idx + 1,
            "text": safe_extracted,
            "character_count": len(safe_extracted),
            "word_count": len(safe_extracted.split()),
        })
        full_text_chunks.append(f"--- Page {idx + 1} ---\n{safe_extracted}\n")

    combined_text = "\n".join(full_text_chunks)

    if output_path:
        os.makedirs(os.path.dirname(os.path.abspath(output_path)) or ".", exist_ok=True)
        with open(output_path, "w", encoding="utf-8") as out_f:
            if fmt == "json":
                json.dump(pages_text, out_f, indent=2, ensure_ascii=False)
            else:
                out_f.write(combined_text)

    total_characters = sum(p["character_count"] for p in pages_text)
    total_words = sum(p["word_count"] for p in pages_text)

    return {
        "status": "success",
        "input_path": sanitize_document_text(input_path),
        "output_path": sanitize_document_text(output_path) if output_path else None,
        "pages_extracted": len(pages_text),
        "total_pages": total_pages,
        "total_characters": total_characters,
        "arabic_character_count": arabic_chars_total,
        "total_words": total_words,
        "extracted_urls": found_urls,
        "extracted_emails": found_emails,
        "pages": pages_text,
    }


def build_parser() -> argparse.ArgumentParser:
    """Build command line argument parser."""
    parser = argparse.ArgumentParser(
        description="PDF text extraction utility preserving page layout, IOC scrubbing, and word statistics."
    )
    parser.add_argument("--input", "-i", required=True, help="Path to input PDF file")
    parser.add_argument("--output", "-o", help="Path to write extracted text output")
    parser.add_argument(
        "--format",
        "-f",
        choices=["text", "json"],
        default="text",
        help="Format for output file (plain text or structured JSON)",
    )
    parser.add_argument(
        "--pages",
        "-p",
        type=int,
        nargs="+",
        help="Specific 1-indexed page numbers to extract",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Main CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        res = execute_pdf_text_extractor(
            input_path=args.input,
            output_path=args.output,
            output_format=args.format,
            page_numbers=args.pages,
        )
        print(
            f"Extracted {res['pages_extracted']} pages ({res['total_words']} words, "
            f"{res['total_characters']} characters)"
        )
        return 0
    except Exception as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())

"""Interactive PDF form field, AcroForm value, and digital signature inspector."""

from __future__ import annotations

import argparse
import json
import os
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
    sanitize_document_text,
    validate_local_path,
)
from pdf_document_utilities.tools.pdf_metadata_scrubber import _is_dangerous_action


def _safe_flag_int(raw_flags: Any) -> int:
    """Safely parse AcroForm /Ff integer bitmasks without crashing on malformed values."""
    if isinstance(raw_flags, bool):
        return int(raw_flags)
    try:
        return int(raw_flags)
    except (ValueError, TypeError):
        return 0


def execute_pdf_form_field_inspector(
    input_path: str,
    output_path: Optional[str] = None,
) -> Dict[str, Any]:
    """Inspect and extract AcroForm fields, signature flags, AA triggers, and sanitized values."""
    validate_local_path(input_path, field_name="input_path", must_exist=True)
    if output_path is not None:
        validate_local_path(output_path, field_name="output_path", must_exist=False)

    reader = pypdf.PdfReader(input_path)
    try:
        fields = reader.get_fields() or {}

        inspected_fields: List[Dict[str, Any]] = []
        signature_count = 0
        aa_trigger_fields: List[str] = []
        action_fields: List[str] = []
        suspicious_action_fields: List[str] = []
        _suspicious_subtypes = {"/JavaScript", "/JS", "/Launch", "/SubmitForm", "/GoToR", "/GoToE", "/ImportData", "/Rendition"}

        for field_name, field_data in fields.items():
            safe_name = sanitize_document_text(str(field_name))
            has_aa = False
            has_action = False
            action_subtype: Optional[str] = None
            is_suspicious = False
            if isinstance(field_data, dict):
                field_type = str(field_data.get("/FT", "Unknown"))
                value = sanitize_document_text(str(field_data.get("/V", "")))
                default_val = sanitize_document_text(str(field_data.get("/DV", "")))
                read_only = bool(_safe_flag_int(field_data.get("/Ff", 0)) & 1)
                has_aa = "/AA" in field_data
                has_action = "/A" in field_data or "/JS" in field_data or "/JavaScript" in field_data
                act_obj = field_data.get("/A")
                if hasattr(act_obj, "get_object"):
                    act_obj = act_obj.get_object()
                if isinstance(act_obj, dict):
                    raw_sub = act_obj.get("/S")
                    if raw_sub is not None:
                        action_subtype = sanitize_document_text(str(raw_sub))
                    is_suspicious = (
                        str(raw_sub or "") in _suspicious_subtypes
                        or "/JS" in act_obj
                        or "/JavaScript" in act_obj
                        or _is_dangerous_action(act_obj)
                    )
                if "/JS" in field_data or "/JavaScript" in field_data or has_aa:
                    is_suspicious = True
            else:
                field_type = "Object"
                value = sanitize_document_text(str(field_data))
                default_val = ""
                read_only = False

            if field_type == "/Sig":
                signature_count += 1
            if has_aa:
                aa_trigger_fields.append(safe_name)
            if has_action:
                action_fields.append(safe_name)
            if is_suspicious:
                suspicious_action_fields.append(safe_name)

            inspected_fields.append({
                "name": safe_name,
                "type": field_type,
                "value": value,
                "default_value": default_val,
                "read_only": read_only,
                "has_additional_actions": has_aa,
                "has_action": has_action,
                "action_subtype": action_subtype,
                "suspicious_action": is_suspicious,
            })

        result = {
            "status": "success",
            "input_path": sanitize_document_text(input_path),
            "output_path": sanitize_document_text(output_path) if output_path else None,
            "total_fields": len(inspected_fields),
            "fields": inspected_fields,
            "has_form_fields": len(inspected_fields) > 0,
            "signature_fields_count": signature_count,
            "has_digital_signatures": signature_count > 0,
            "additional_action_fields": aa_trigger_fields,
            "action_fields": action_fields,
            "suspicious_action_fields": suspicious_action_fields,
        }

        if output_path:
            atomic_write_text(
                output_path,
                json.dumps(result, indent=2, ensure_ascii=False),
                encoding="utf-8",
                newline="",
            )
    finally:
        close_pdf_reader(reader)

    return result


def build_parser() -> argparse.ArgumentParser:
    """Build command line argument parser."""
    parser = argparse.ArgumentParser(
        description="Interactive PDF form field, AcroForm value, and signature inspector."
    )
    parser.add_argument("--input", "-i", required=True, help="Input PDF file path")
    parser.add_argument("--output", "-o", help="Output path for JSON report")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Main CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        res = execute_pdf_form_field_inspector(
            input_path=args.input,
            output_path=args.output,
        )
        print(f"Found {res['total_fields']} form fields in {res['input_path']}")
        return 0
    except Exception as exc:
        sys.stderr.write(sanitize_document_text(f"Error: {exc}\n"))
        return 1


if __name__ == "__main__":
    sys.exit(main())

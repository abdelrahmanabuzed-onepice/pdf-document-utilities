"""PDF metadata inspector, active-trigger security auditor, and sanitizer."""

from __future__ import annotations

import argparse
import logging
import os
import re
import sys
from typing import Any, Dict, List, Optional, Set
from urllib.parse import unquote
import pypdf

from pdf_document_utilities.tools._privacy import sanitize_document_text

logger = logging.getLogger(__name__)

_SUSPICIOUS_PDF_KEYS: Dict[str, str] = {
    "/JS": "javascript_action",
    "/JavaScript": "javascript_action",
    "/OpenAction": "open_action",
    "/AA": "additional_action",
    "/Launch": "launch_action",
    "/SubmitForm": "submit_form_action",
    "/GoToR": "remote_goto_action",
    "/GoToE": "embedded_goto_action",
    "/ImportData": "import_data_action",
    "/EmbeddedFiles": "embedded_files",
    "/RichMedia": "rich_media",
    "/XFA": "xfa_script_form",
    "/URI": "external_uri",
}

_ACTIVE_STRIP_SUBTYPES = {"/JavaScript", "/Launch", "/SubmitForm", "/GoToR", "/GoToE", "/ImportData"}

_DANGEROUS_URI_SCHEMES = (
    "javascript:",
    "vbscript:",
    "data:",
    "file:",
    "ms-msdt:",
    "ms-appinstaller:",
    "search-ms:",
    "smb:",
    "cmd:",
)
_METADATA_URI_RE = re.compile(
    r"(?i)(?:(?:::ffff:)?169\.254\.169\.254|169\.254\.170\.2|100\.100\.100\.200|fd00:ec2::254|metadata\.google\.internal|metadata\.goog|instance-data)"
)


def _classify_uri_risk(raw_uri: str) -> Optional[str]:
    """Return risk indicator label if a PDF /URI contains a dangerous execution scheme or cloud IMDS target."""
    decoded = unquote(raw_uri or "")
    compact = re.sub(r"[\x00-\x20]+", "", decoded.strip()).lower()
    if compact.startswith(_DANGEROUS_URI_SCHEMES):
        return "dangerous_uri_scheme"
    if _METADATA_URI_RE.search(compact):
        return "metadata_uri_ssrf"
    return None

_WIN_PATH_PATTERN = re.compile(
    r"(?i)[A-Z]:[\\/]+Users[\\/]+(?!Public(?:[\\/]|$)|Default(?:[\\/]|$)|All Users(?:[\\/]|$)|\[REDACTED-USER\])[^\\/:*?\"<>|\r\n]+"
)
_LINUX_HOME_PATTERN = re.compile(
    r"/home/(?!(?:<USER>|linuxbrew|\[REDACTED-USER\])(?:/|$))[^/\r\n\s\"'<>]+"
)


def _scan_pdf_objects_for_triggers(reader: pypdf.PdfReader) -> List[str]:
    """Walk PDF root catalog and page dictionaries to detect active script/launch triggers."""
    found: Set[str] = set()

    def _walk(obj: Any, depth: int = 0, seen: Optional[Set[int]] = None) -> None:
        if depth > 6:
            return
        if seen is None:
            seen = set()
        if isinstance(obj, pypdf.generic.IndirectObject):
            key_id = (obj.idnum, obj.generation)
            if key_id in seen:
                return
            seen.add(key_id)
            try:
                obj = obj.get_object()
            except Exception as exc:
                logger.debug("Skipping unreadable PDF indirect object: %s", exc)
                return

        if isinstance(obj, dict):
            for k, v in obj.items():
                ks = str(k)
                if ks in _SUSPICIOUS_PDF_KEYS:
                    found.add(_SUSPICIOUS_PDF_KEYS[ks])
                    if ks == "/URI":
                        uri_risk = _classify_uri_risk(str(v))
                        if uri_risk:
                            found.add(uri_risk)
                if ks == "/S" and str(v) in _SUSPICIOUS_PDF_KEYS:
                    found.add(_SUSPICIOUS_PDF_KEYS[str(v)])
                _walk(v, depth + 1, seen)
        elif isinstance(obj, list):
            for item in obj[:50]:
                _walk(item, depth + 1, seen)

    root = reader.trailer.get("/Root")
    if root is not None:
        _walk(root, 0)
    for page in reader.pages[:25]:
        _walk(page, 0)

    root_obj = root.get_object() if hasattr(root, "get_object") else root
    if isinstance(root_obj, dict) and "/Metadata" in root_obj:
        found.add("xmp_metadata_present")
        try:
            meta_ref = root_obj["/Metadata"]
            meta_obj = meta_ref.get_object() if hasattr(meta_ref, "get_object") else meta_ref
            if hasattr(meta_obj, "get_data"):
                xmp_text = meta_obj.get_data().decode("utf-8", errors="replace")
                if _WIN_PATH_PATTERN.search(xmp_text):
                    found.add("xmp_windows_path_leak")
                if _LINUX_HOME_PATTERN.search(xmp_text):
                    found.add("xmp_linux_home_leak")
        except Exception as exc:
            logger.debug("Skipping unreadable XMP metadata stream: %s", exc)

    return sorted(found)


def _strip_page_active_annotations(page: pypdf.PageObject) -> None:
    """Remove /AA and /Annots links containing /JS, /Launch, /SubmitForm, /GoToR, or /AA triggers."""
    if "/AA" in page:
        del page["/AA"]
    annots = page.get("/Annots")
    if not isinstance(annots, list):
        return
    clean_annots = []
    for ref in annots:
        try:
            obj = ref.get_object() if hasattr(ref, "get_object") else ref
            if isinstance(obj, dict) and "/AA" in obj:
                del obj["/AA"]
            action = obj.get("/A") if isinstance(obj, dict) else None
            if hasattr(action, "get_object"):
                action = action.get_object()
            if isinstance(action, dict):
                subtype = str(action.get("/S", ""))
                if subtype in _ACTIVE_STRIP_SUBTYPES:
                    continue
                if subtype == "/URI":
                    if _classify_uri_risk(str(action.get("/URI", ""))) is not None:
                        continue
            clean_annots.append(ref)
        except Exception as exc:
            logger.debug("Dropped unreadable PDF annotation during strip: %s", exc)
            continue
    if clean_annots:
        page[pypdf.generic.NameObject("/Annots")] = pypdf.generic.ArrayObject(clean_annots)
    elif "/Annots" in page:
        del page["/Annots"]


def execute_pdf_metadata_scrubber(
    input_path: str,
    output_path: Optional[str] = None,
    inspect_only: bool = False,
    strip_active_actions: bool = True,
) -> Dict[str, Any]:
    """Inspect or purge metadata fields and active threat triggers from a PDF file."""
    if not os.path.isfile(input_path):
        raise FileNotFoundError(sanitize_document_text(f"PDF file not found: {input_path}"))

    reader = pypdf.PdfReader(input_path)
    raw_metadata = reader.metadata or {}

    metadata_dict: Dict[str, str] = {}
    has_win_path_leak = False
    has_linux_path_leak = False
    for k, v in raw_metadata.items():
        key_str = str(k).lstrip("/")
        raw_val = str(v)
        if _WIN_PATH_PATTERN.search(raw_val):
            has_win_path_leak = True
        if _LINUX_HOME_PATTERN.search(raw_val):
            has_linux_path_leak = True
        metadata_dict[key_str] = sanitize_document_text(raw_val)

    security_indicators = _scan_pdf_objects_for_triggers(reader)
    if has_win_path_leak and "windows_path_leak" not in security_indicators:
        security_indicators.append("windows_path_leak")
    if has_linux_path_leak and "linux_home_path_leak" not in security_indicators:
        security_indicators.append("linux_home_path_leak")

    if inspect_only or not output_path:
        return {
            "status": "success",
            "mode": "inspect",
            "input_path": sanitize_document_text(input_path),
            "metadata_fields": metadata_dict,
            "field_count": len(metadata_dict),
            "security_indicators": sorted(security_indicators),
        }

    writer = pypdf.PdfWriter()
    for page in reader.pages:
        added_page = writer.add_page(page)
        if strip_active_actions:
            _strip_page_active_annotations(added_page)

    writer.add_metadata({})

    os.makedirs(os.path.dirname(os.path.abspath(output_path)) or ".", exist_ok=True)
    with open(output_path, "wb") as out_f:
        writer.write(out_f)

    return {
        "status": "success",
        "mode": "scrub",
        "input_path": sanitize_document_text(input_path),
        "output_path": sanitize_document_text(output_path),
        "purged_fields": list(metadata_dict.keys()),
        "purged_count": len(metadata_dict),
        "security_indicators_found": sorted(security_indicators),
        "active_actions_stripped": strip_active_actions,
    }


def build_parser() -> argparse.ArgumentParser:
    """Build command line argument parser."""
    parser = argparse.ArgumentParser(
        description="PDF metadata inspector, security auditor, and sanitizer."
    )
    parser.add_argument("--input", "-i", required=True, help="Input PDF file path")
    parser.add_argument("--output", "-o", help="Output sanitized PDF path")
    parser.add_argument(
        "--inspect",
        action="store_true",
        help="Inspect metadata and triggers only without writing output",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Main CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        res = execute_pdf_metadata_scrubber(
            input_path=args.input,
            output_path=args.output,
            inspect_only=args.inspect,
        )
        if res["mode"] == "inspect":
            print(f"Found {res['field_count']} metadata attributes in {res['input_path']}:")
            for k, v in res["metadata_fields"].items():
                print(f"  {k}: {v}")
            if res["security_indicators"]:
                print(f"Security Indicators: {', '.join(res['security_indicators'])}")
        else:
            print(f"Purged {res['purged_count']} metadata attributes -> {res['output_path']}")
        return 0
    except Exception as exc:
        sys.stderr.write(f"Error: {exc}\n")
        return 1


if __name__ == "__main__":
    sys.exit(main())

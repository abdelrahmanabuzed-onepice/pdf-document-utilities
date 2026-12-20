"""PDF metadata inspector, active-trigger security auditor, and sanitizer."""

from __future__ import annotations

import argparse
import ipaddress
import logging
import os
import re
import socket
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional, Set
from urllib.parse import unquote, urlsplit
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
    "/FileAttachment": "file_attachment_annotation",
    "/Rendition": "rendition_action",
    "/Screen": "active_media_action",
    "/Movie": "active_media_action",
    "/Sound": "active_media_action",
    "/PieceInfo": "pieceinfo_metadata_present",
    "/XFA": "xfa_script_form",
    "/URI": "external_uri",
}

_ACTIVE_STRIP_SUBTYPES = {"/JavaScript", "/Launch", "/SubmitForm", "/GoToR", "/GoToE", "/ImportData", "/Rendition"}
_DANGEROUS_ANNOT_SUBTYPES = {"/RichMedia", "/FileAttachment", "/Screen", "/Movie", "/Sound"}

_DANGEROUS_URI_SCHEMES = (
    "javascript:",
    "vbscript:",
    "data:",
    "file:",
    "ms-msdt:",
    "ms-appinstaller:",
    "ms-officecmd:",
    "ms-word:",
    "ms-excel:",
    "ms-powerpoint:",
    "ms-visio:",
    "ms-project:",
    "ms-access:",
    "mhtml:",
    "search-ms:",
    "search:",
    "smb:",
    "cmd:",
    "acrobat:",
    "shell:",
    "hcp:",
    "ms-settings:",
    "ms-cxh:",
    "ms-cxh-full:",
    "powershell:",
    "jscript:",
)
_METADATA_URI_HOSTS = frozenset({
    "metadata.google.internal",
    "metadata.goog",
    "metadata.azure.internal",
    "metadata.tencentyun.com",
    "instance-data",
    "metadata",
})
_IMDS_V4_NET = ipaddress.ip_network("169.254.0.0/16")
_ALIBABA_IMDS = ipaddress.ip_address("100.100.100.200")
_AZURE_WIRESERVER = ipaddress.ip_address("168.63.129.16")
_ORACLE_IMDS = ipaddress.ip_address("192.0.0.192")
_EC2_V6_IMDS = ipaddress.ip_address("fd00:ec2::254")
_METADATA_URI_RE = re.compile(
    r"(?i)(?:(?:::ffff:)?(?:169\.254\.169\.254|169\.254\.170\.2|100\.100\.100\.200|168\.63\.129\.16|192\.0\.0\.192)|fd00:ec2::254|metadata\.google\.internal|metadata\.azure\.internal|metadata\.tencentyun\.com|metadata\.goog|instance-data)"
)


def _is_imds_uri_host(host: str) -> bool:
    clean = (host or "").strip().strip("[]").rstrip(".").split("%", 1)[0].lower()
    if not clean or any(ch.isspace() for ch in clean):
        return False
    if clean in _METADATA_URI_HOSTS or clean.endswith((".internal", ".local", ".localdomain", ".onion", ".home.arpa", ".lan", ".arpa")):
        return True
    addr = None
    try:
        addr = ipaddress.ip_address(clean)
    except ValueError:
        try:
            addr = ipaddress.IPv4Address(socket.inet_aton(clean))
        except OSError:
            return False
    mapped = getattr(addr, "ipv4_mapped", None)
    if mapped is not None:
        addr = mapped
    if (
        addr.is_link_local
        or addr.is_unspecified
        or addr.is_multicast
        or addr in (_ALIBABA_IMDS, _AZURE_WIRESERVER, _ORACLE_IMDS, _EC2_V6_IMDS)
    ):
        return True
    if isinstance(addr, ipaddress.IPv4Address):
        return addr in _IMDS_V4_NET
    return False


def _classify_uri_risk(raw_uri: str) -> Optional[str]:
    """Return risk indicator label if a PDF /URI contains a dangerous execution scheme or cloud IMDS target."""
    decoded = unquote(raw_uri or "")
    compact = re.sub(r"[\x00-\x20]+", "", decoded.strip()).lower()
    if compact.startswith(_DANGEROUS_URI_SCHEMES):
        return "dangerous_uri_scheme"
    if _METADATA_URI_RE.search(compact):
        return "metadata_uri_ssrf"
    try:
        host = urlsplit(compact).hostname or ""
    except ValueError:
        host = ""
    if host and _is_imds_uri_host(host):
        return "metadata_uri_ssrf"
    return None

_WIN_PATH_PATTERN = re.compile(
    r"(?i)[A-Z]:[\\/]+Users[\\/]+(?!Public(?:[\\/]|$|;|,|\]|\}|\)|\"|'|\s)|Default(?:\s+User)?(?:[\\/]|$|;|,|\]|\}|\)|\"|'|\s)|All Users(?:[\\/]|$|;|,|\]|\}|\)|\"|'|\s)|<USER>(?:[\\/]|$|;|,|\]|\}|\)|\"|'|\s)|\[REDACTED-USER\](?:[\\/]|$|;|,|\]|\}|\)|\"|'|\s))[^\\/:*?\"<>|\r\n;\]},)\s]+"
)
_LINUX_HOME_PATTERN = re.compile(
    r"/home/(?!(?:<USER>|linuxbrew|\[REDACTED-USER\])(?:/|$|;|,|\]|\}|\)|\"|'|\s))[^/\r\n\s\"'<>;\]},)]+"
)


def _scan_pdf_objects_for_triggers(reader: pypdf.PdfReader) -> List[str]:
    """Walk PDF root catalog and page dictionaries to detect active script/launch triggers."""
    found: Set[str] = set()

    def _walk(obj: Any, depth: int = 0, seen: Optional[Set[Any]] = None) -> None:
        if depth > 32:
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
                if ks in ("/S", "/Subtype") and str(v) in _SUSPICIOUS_PDF_KEYS:
                    found.add(_SUSPICIOUS_PDF_KEYS[str(v)])
                _walk(v, depth + 1, seen)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item, depth + 1, seen)

    def _scan_xmp_stream(meta_ref: Any) -> None:
        if meta_ref is None:
            return
        found.add("xmp_metadata_present")
        try:
            meta_obj = meta_ref.get_object() if hasattr(meta_ref, "get_object") else meta_ref
            if hasattr(meta_obj, "get_data"):
                xmp_text = meta_obj.get_data().decode("utf-8", errors="replace")
                if _WIN_PATH_PATTERN.search(xmp_text):
                    found.add("xmp_windows_path_leak")
                if _LINUX_HOME_PATTERN.search(xmp_text):
                    found.add("xmp_linux_home_leak")
        except Exception as exc:
            logger.debug("Skipping unreadable XMP metadata stream: %s", exc)

    root = reader.trailer.get("/Root")
    if root is not None:
        _walk(root, 0)
    for page in reader.pages:
        _walk(page, 0)
        page_obj = page.get_object() if hasattr(page, "get_object") else page
        if isinstance(page_obj, dict) and "/Metadata" in page_obj:
            _scan_xmp_stream(page_obj["/Metadata"])

    root_obj = root.get_object() if hasattr(root, "get_object") else root
    if isinstance(root_obj, dict) and "/Metadata" in root_obj:
        _scan_xmp_stream(root_obj["/Metadata"])

    return sorted(found)


def _is_dangerous_action(action: Any, depth: int = 0) -> bool:
    """Return True if an annotation action (or chained /Next action) carries script, launch, or unsafe URI triggers."""
    if depth > 4 or action is None:
        return False
    if hasattr(action, "get_object"):
        action = action.get_object()
    if isinstance(action, list):
        return any(_is_dangerous_action(item, depth + 1) for item in action)
    if not isinstance(action, dict):
        return False
    subtype = str(action.get("/S", ""))
    if subtype in _ACTIVE_STRIP_SUBTYPES or "/JS" in action or "/JavaScript" in action:
        return True
    if subtype == "/URI" and _classify_uri_risk(str(action.get("/URI", ""))) is not None:
        return True
    if "/Next" in action:
        return _is_dangerous_action(action.get("/Next"), depth + 1)
    return False


def _strip_page_active_annotations(page: pypdf.PageObject) -> None:
    """Remove /AA, direct /JS|/JavaScript, and /Annots links containing active script or unsafe URI triggers."""
    for page_danger in ("/AA", "/JS", "/JavaScript"):
        if page_danger in page:
            del page[page_danger]
    annots = page.get("/Annots")
    if hasattr(annots, "get_object"):
        annots = annots.get_object()
    if not isinstance(annots, list):
        return
    clean_annots = []
    for ref in annots:
        try:
            obj = ref.get_object() if hasattr(ref, "get_object") else ref
            if isinstance(obj, dict):
                for annot_danger in ("/AA", "/JS", "/JavaScript"):
                    if annot_danger in obj:
                        del obj[annot_danger]
                if str(obj.get("/Subtype", "")) in _DANGEROUS_ANNOT_SUBTYPES:
                    continue
                if _is_dangerous_action(obj.get("/A")):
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
    validate_local_path(input_path, field_name="input_path", must_exist=True)
    if not inspect_only and output_path is not None:
        validate_local_path(output_path, field_name="output_path", must_exist=False)

    reader = pypdf.PdfReader(input_path)
    try:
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
        writer.clone_document_from_reader(reader)
        for added_page in writer.pages:
            for meta_key in ("/Metadata", "/PieceInfo"):
                if meta_key in added_page:
                    del added_page[meta_key]
            if strip_active_actions:
                _strip_page_active_annotations(added_page)

        writer.add_metadata({})
        info_ref = getattr(writer, "_info", None)
        if info_ref is not None:
            info_obj = info_ref.get_object() if hasattr(info_ref, "get_object") else info_ref
            if isinstance(info_obj, dict):
                info_obj.clear()
            writer._info = None  # type: ignore[assignment]
        if hasattr(writer, "_root_object"):
            for meta_root_key in ("/Metadata", "/PieceInfo"):
                if meta_root_key in writer._root_object:
                    del writer._root_object[meta_root_key]
            if strip_active_actions:
                for dangerous_root_key in ("/OpenAction", "/AA", "/Names"):
                    if dangerous_root_key in writer._root_object:
                        del writer._root_object[dangerous_root_key]
                acro_ref = writer._root_object.get("/AcroForm")
                acro_obj = acro_ref.get_object() if hasattr(acro_ref, "get_object") else acro_ref
                if isinstance(acro_obj, dict):
                    for form_key in ("/XFA", "/CO", "/AA"):
                        if form_key in acro_obj:
                            del acro_obj[form_key]
                    def _scrub_form_fields(field_list: Any, depth: int = 0, seen: Optional[Set[Any]] = None) -> None:
                        if depth > 12 or not isinstance(field_list, list):
                            return
                        if seen is None:
                            seen = set()
                        for f_ref in field_list:
                            if hasattr(f_ref, "idnum") and hasattr(f_ref, "generation"):
                                ref_key: Any = ("ref", f_ref.idnum, f_ref.generation)
                                if ref_key in seen:
                                    continue
                                seen.add(ref_key)
                            f_obj = f_ref.get_object() if hasattr(f_ref, "get_object") else f_ref
                            if isinstance(f_obj, dict):
                                obj_id = ("obj", id(f_obj))
                                if obj_id in seen:
                                    continue
                                seen.add(obj_id)
                                for field_danger in ("/AA", "/JS", "/JavaScript"):
                                    if field_danger in f_obj:
                                        del f_obj[field_danger]
                                if _is_dangerous_action(f_obj.get("/A")):
                                    del f_obj["/A"]
                                if "/Kids" in f_obj:
                                    kids_val = f_obj.get("/Kids")
                                    kids_obj = kids_val.get_object() if hasattr(kids_val, "get_object") else kids_val
                                    _scrub_form_fields(kids_obj, depth + 1, seen)

                    _scrub_form_fields(acro_obj.get("/Fields"))

        with atomic_binary_write(output_path, pre_replace_hook=lambda: close_pdf_reader(reader)) as out_f:
            writer.write(out_f)
    finally:
        close_pdf_reader(reader)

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
        sys.stderr.write(sanitize_document_text(f"Error: {exc}\n"))
        return 1


if __name__ == "__main__":
    sys.exit(main())

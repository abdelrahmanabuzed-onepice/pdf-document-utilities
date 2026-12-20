from __future__ import annotations

import io
import os
import subprocess
import sys
from pathlib import Path

import pypdf
import pytest

from pdf_document_utilities.cli import __version__, main as cli_main
from pdf_document_utilities.tools._privacy import atomic_write_text, sanitize_document_text
from pdf_document_utilities.tools.pdf_bookmark_toc_builder import execute_pdf_bookmark_toc_builder
from pdf_document_utilities.tools.pdf_encryption_manager import _SUPPORTS_AES, execute_pdf_encryption_manager
from pdf_document_utilities.tools.pdf_image_rasterizer import _transcode_image_bytes
from pdf_document_utilities.tools.pdf_metadata_scrubber import execute_pdf_metadata_scrubber
from pdf_document_utilities.tools.pdf_page_reorder_rotator import execute_pdf_page_reorder_rotator
from pdf_document_utilities.tools.pdf_table_extractor import execute_pdf_table_extractor
from pdf_document_utilities.tools.pdf_text_extractor import execute_pdf_text_extractor
from pdf_document_utilities.tools.pdf_watermark_stamper import execute_pdf_watermark_stamper


def _make_pdf_with_outline_and_form(path: Path) -> None:
    w = pypdf.PdfWriter()
    for _ in range(3):
        w.add_blank_page(width=400, height=500)
    w.add_outline_item("Chapter One", 0)
    field = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/FT"): pypdf.generic.NameObject("/Tx"),
        pypdf.generic.NameObject("/T"): pypdf.generic.create_string_object("UserName"),
        pypdf.generic.NameObject("/V"): pypdf.generic.create_string_object("Alice"),
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Widget"),
        pypdf.generic.NameObject("/Rect"): pypdf.generic.ArrayObject(
            [pypdf.generic.NumberObject(10), pypdf.generic.NumberObject(10), pypdf.generic.NumberObject(100), pypdf.generic.NumberObject(30)]
        ),
    })
    field_ref = w._add_object(field)
    w.pages[0][pypdf.generic.NameObject("/Annots")] = pypdf.generic.ArrayObject([field_ref])
    w._root_object[pypdf.generic.NameObject("/AcroForm")] = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Fields"): pypdf.generic.ArrayObject([field_ref])
    })
    w.add_metadata({"/Author": "Secret User"})
    with open(path, "wb") as fh:
        w.write(fh)


def test_clone_document_preserves_outlines_and_acroform_across_tools(tmp_path: Path):
    src = tmp_path / "rich.pdf"
    _make_pdf_with_outline_and_form(src)

    # Watermark stamper must preserve bookmarks & AcroForm
    wm_out = tmp_path / "wm.pdf"
    wm_res = execute_pdf_watermark_stamper(str(src), str(wm_out), watermark_text="CONFIDENTIAL")
    assert wm_res["pages_watermarked"] == 3
    r_wm = pypdf.PdfReader(str(wm_out))
    assert len(r_wm.outline) >= 1
    assert "/AcroForm" in r_wm.trailer["/Root"]

    # Encryption manager (RC4-128 works with or without cryptography; AES-256 when available) must preserve bookmarks & AcroForm
    algo = "AES-256" if _SUPPORTS_AES else "RC4-128"
    enc_out = tmp_path / "enc.pdf"
    execute_pdf_encryption_manager("encrypt", str(src), str(enc_out), password="pw123", algorithm=algo)
    dec_out = tmp_path / "dec.pdf"
    execute_pdf_encryption_manager("decrypt", str(enc_out), str(dec_out), password="pw123")
    r_dec = pypdf.PdfReader(str(dec_out))
    assert len(r_dec.outline) >= 1
    assert "/AcroForm" in r_dec.trailer["/Root"]

    # Metadata scrubber must purge cloned /Author metadata while preserving AcroForm cleanly
    scrub_out = tmp_path / "scrub.pdf"
    execute_pdf_metadata_scrubber(str(src), str(scrub_out))
    r_scrub = pypdf.PdfReader(str(scrub_out))
    assert not (r_scrub.metadata or {}).get("/Author")
    assert "/AcroForm" in r_scrub.trailer["/Root"]


def test_metadata_scrubber_scans_past_page_25_and_list_50(tmp_path: Path):
    w = pypdf.PdfWriter()
    for _ in range(28):
        w.add_blank_page(width=200, height=200)
    xmp_bytes = b"<xmp>C:\\Users\\alice_page28\\secret.pdf</xmp>"
    xmp_stream = pypdf.generic.StreamObject()
    xmp_stream.set_data(xmp_bytes)
    w.pages[27][pypdf.generic.NameObject("/Metadata")] = w._add_object(xmp_stream)

    deep_pdf = tmp_path / "p28.pdf"
    with open(deep_pdf, "wb") as fh:
        w.write(fh)

    res = execute_pdf_metadata_scrubber(str(deep_pdf), inspect_only=True)
    assert "xmp_windows_path_leak" in res["security_indicators"]


def test_win_user_path_boundary_atomic_write_crlf_and_no_redact_cli(tmp_path: Path):
    msg = r"Saved C:\Users\alice in monthly financial report yesterday."
    red = sanitize_document_text(msg)
    assert red == r"Saved C:\Users\[REDACTED-USER] in monthly financial report yesterday."

    txt_file = tmp_path / "crlf.txt"
    atomic_write_text(str(txt_file), "line1\r\nline2\r\n")
    raw = txt_file.read_bytes()
    assert b"\r\r\n" not in raw

    # --no-redact CLI opt-out on text extractor
    w = pypdf.PdfWriter()
    w.add_blank_page(width=200, height=200)
    pdf_p = tmp_path / "blank.pdf"
    with open(pdf_p, "wb") as fh:
        w.write(fh)
    res_noredact = execute_pdf_text_extractor(str(pdf_p), redact_public_ips=False)
    assert res_noredact["status"] == "success"
    tbl_noredact = execute_pdf_table_extractor(str(pdf_p), redact_privacy=False)
    assert tbl_noredact["status"] == "success"


def test_page_bounds_image_transcoding_and_cli_version(tmp_path: Path):
    from PIL import Image

    pdf = tmp_path / "three.pdf"
    w = pypdf.PdfWriter()
    for _ in range(3):
        w.add_blank_page(width=200, height=200)
    with open(pdf, "wb") as fh:
        w.write(fh)

    with pytest.raises(ValueError, match="out of range"):
        execute_pdf_page_reorder_rotator(str(pdf), str(tmp_path / "bad_rot.pdf"), page_order=[1, 99])
    with pytest.raises(ValueError, match="out of bounds"):
        execute_pdf_bookmark_toc_builder(str(pdf), str(tmp_path / "bad_toc.pdf"), bookmarks=[{"title": "X", "page": 99}])

    # Pillow transcoding converts JPEG bytes to valid PNG signature when target_ext == "png"
    jpg_buf = io.BytesIO()
    Image.new("RGB", (8, 8), color=(10, 20, 30)).save(jpg_buf, format="JPEG")
    png_bytes = _transcode_image_bytes(jpg_buf.getvalue(), "png")
    assert png_bytes.startswith(b"\x89PNG\r\n\x1a\n")

    # --version CLI check and standalone script execution without RuntimeWarning
    repo_root = Path(__file__).resolve().parents[1]
    assert cli_main(["--version"]) == 0
    proc = subprocess.run(
        [sys.executable, "-W", "error", "-m", "pdf_document_utilities.tools.pdf_merge_splitter", "--help"],
        cwd=str(repo_root),
        env={**os.environ, "PYTHONPATH": str(repo_root / "src")},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=10,
    )
    assert proc.returncode == 0
    assert "RuntimeWarning" not in proc.stderr
    assert __version__ == "1.1.0"

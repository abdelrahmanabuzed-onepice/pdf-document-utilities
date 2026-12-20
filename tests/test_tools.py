"""Unit tests for all 10 PDF document utilities tools."""

import io
import os
import sys
import tempfile
from pathlib import Path
import pypdf

SRC_DIR = Path(__file__).resolve().parent.parent / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from pdf_document_utilities.tools.pdf_merge_splitter import execute_pdf_merge_splitter
from pdf_document_utilities.tools.pdf_metadata_scrubber import execute_pdf_metadata_scrubber
from pdf_document_utilities.tools.pdf_text_extractor import execute_pdf_text_extractor
from pdf_document_utilities.tools.pdf_watermark_stamper import execute_pdf_watermark_stamper
from pdf_document_utilities.tools.pdf_page_reorder_rotator import execute_pdf_page_reorder_rotator
from pdf_document_utilities.tools.pdf_table_extractor import execute_pdf_table_extractor
from pdf_document_utilities.tools.pdf_encryption_manager import execute_pdf_encryption_manager
from pdf_document_utilities.tools.pdf_bookmark_toc_builder import execute_pdf_bookmark_toc_builder
from pdf_document_utilities.tools.pdf_image_rasterizer import execute_pdf_image_rasterizer
from pdf_document_utilities.tools.pdf_form_field_inspector import execute_pdf_form_field_inspector


def _create_dummy_pdf(path: str, pages: int = 2, metadata: dict = None) -> None:
    """Helper to create minimal valid multi-page PDF."""
    writer = pypdf.PdfWriter()
    for _ in range(pages):
        writer.add_blank_page(width=300, height=400)
    if metadata:
        writer.add_metadata(metadata)
    with open(path, "wb") as f:
        writer.write(f)


def test_tool_01_merge_splitter(tmp_path):
    pdf_a = tmp_path / "a.pdf"
    pdf_b = tmp_path / "b.pdf"
    _create_dummy_pdf(str(pdf_a), pages=2)
    _create_dummy_pdf(str(pdf_b), pages=3)

    out_merged = tmp_path / "merged.pdf"
    res_merge = execute_pdf_merge_splitter(
        mode="merge",
        input_files=[str(pdf_a), str(pdf_b)],
        output_path=str(out_merged),
    )
    assert res_merge["status"] == "success"
    assert res_merge["pages_written"] == 5

    out_split = tmp_path / "split.pdf"
    res_split = execute_pdf_merge_splitter(
        mode="split",
        input_files=[str(out_merged)],
        output_path=str(out_split),
        page_ranges="1-2,4",
    )
    assert res_split["status"] == "success"
    assert res_split["pages_written"] == 3


def test_tool_02_metadata_scrubber(tmp_path):
    pdf = tmp_path / "meta.pdf"
    _create_dummy_pdf(str(pdf), pages=1, metadata={"/Author": "Secret Author", "/Title": "Internal Draft"})

    # Inspect
    res_inspect = execute_pdf_metadata_scrubber(input_path=str(pdf), inspect_only=True)
    assert res_inspect["status"] == "success"
    assert "Author" in res_inspect["metadata_fields"]

    # Scrub
    out_clean = tmp_path / "clean.pdf"
    res_scrub = execute_pdf_metadata_scrubber(input_path=str(pdf), output_path=str(out_clean))
    assert res_scrub["status"] == "success"
    assert res_scrub["purged_count"] >= 1


def test_tool_03_text_extractor(tmp_path):
    pdf = tmp_path / "text.pdf"
    _create_dummy_pdf(str(pdf), pages=2)

    res = execute_pdf_text_extractor(input_path=str(pdf))
    assert res["status"] == "success"
    assert res["pages_extracted"] == 2


def test_tool_04_watermark_stamper(tmp_path):
    pdf = tmp_path / "doc.pdf"
    _create_dummy_pdf(str(pdf), pages=2)
    out_wm = tmp_path / "stamped.pdf"

    res = execute_pdf_watermark_stamper(
        input_path=str(pdf),
        output_path=str(out_wm),
        watermark_text="CONFIDENTIAL",
    )
    assert res["status"] == "success"
    assert res["pages_watermarked"] == 2
    assert os.path.isfile(str(out_wm))


def test_tool_05_page_reorder_rotator(tmp_path):
    pdf = tmp_path / "doc3.pdf"
    _create_dummy_pdf(str(pdf), pages=3)
    out_reordered = tmp_path / "reordered.pdf"

    res = execute_pdf_page_reorder_rotator(
        input_path=str(pdf),
        output_path=str(out_reordered),
        page_order=[3, 1],
        global_rotation=90,
    )
    assert res["status"] == "success"
    assert res["output_page_count"] == 2


def test_tool_06_table_extractor(tmp_path):
    pdf = tmp_path / "table.pdf"
    _create_dummy_pdf(str(pdf), pages=1)

    res = execute_pdf_table_extractor(input_path=str(pdf))
    assert res["status"] == "success"
    assert "tables_detected" in res


def test_tool_07_encryption_manager(tmp_path):
    from pdf_document_utilities.tools.pdf_encryption_manager import _SUPPORTS_AES
    import pytest

    pdf = tmp_path / "plain.pdf"
    _create_dummy_pdf(str(pdf), pages=2)
    out_enc = tmp_path / "enc.pdf"
    out_dec = tmp_path / "dec.pdf"

    if not _SUPPORTS_AES:
        with pytest.raises(RuntimeError, match="cryptography"):
            execute_pdf_encryption_manager(
                mode="encrypt",
                input_path=str(pdf),
                output_path=str(out_enc),
                password="PassWord123!",
            )
        algo = "RC4-128"
    else:
        algo = "AES-256"

    # Encrypt
    res_enc = execute_pdf_encryption_manager(
        mode="encrypt",
        input_path=str(pdf),
        output_path=str(out_enc),
        password="PassWord123!",
        algorithm=algo,
    )
    assert res_enc["status"] == "success"
    assert res_enc["algorithm"] == algo

    # Decrypt
    res_dec = execute_pdf_encryption_manager(
        mode="decrypt",
        input_path=str(out_enc),
        output_path=str(out_dec),
        password="PassWord123!",
    )
    assert res_dec["status"] == "success"
    assert res_dec["pages_processed"] == 2


def test_tool_08_toc_builder(tmp_path):
    pdf = tmp_path / "book.pdf"
    _create_dummy_pdf(str(pdf), pages=4)
    out_toc = tmp_path / "book_toc.pdf"

    bookmarks = [
        {"title": "Chapter 1", "page": 1},
        {"title": "Chapter 2", "page": 3, "children": [{"title": "Section 2.1", "page": 4}]},
    ]

    res = execute_pdf_bookmark_toc_builder(
        input_path=str(pdf),
        output_path=str(out_toc),
        bookmarks=bookmarks,
    )
    assert res["status"] == "success"
    assert res["bookmarks_injected"] == 3


def test_tool_09_image_rasterizer(tmp_path):
    pdf = tmp_path / "img_test.pdf"
    _create_dummy_pdf(str(pdf), pages=1)
    out_dir = tmp_path / "extracted_images"

    res = execute_pdf_image_rasterizer(
        input_path=str(pdf),
        output_dir=str(out_dir),
    )
    assert res["status"] == "success"
    assert res["pages_scanned"] == 1


def test_tool_10_form_field_inspector(tmp_path):
    pdf = tmp_path / "form.pdf"
    _create_dummy_pdf(str(pdf), pages=1)

    res = execute_pdf_form_field_inspector(input_path=str(pdf))
    assert res["status"] == "success"
    assert res["total_fields"] == 0


def test_metadata_scrubber_detects_active_js_and_windows_path_leak(tmp_path):
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=300, height=400)
    js_action = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/JavaScript"),
        pypdf.generic.NameObject("/JS"): pypdf.generic.TextStringObject("app.alert(1);"),
    })
    annot = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Link"),
        pypdf.generic.NameObject("/A"): js_action,
    })
    page[pypdf.generic.NameObject("/Annots")] = pypdf.generic.ArrayObject([annot])
    writer._root_object[pypdf.generic.NameObject("/OpenAction")] = js_action
    writer.add_metadata({"/Author": r"C:\Users\abdelrahman\Desktop\secret.docx"})

    src_pdf = tmp_path / "risky.pdf"
    with open(src_pdf, "wb") as f:
        writer.write(f)

    insp = execute_pdf_metadata_scrubber(input_path=str(src_pdf), inspect_only=True)
    assert "javascript_action" in insp["security_indicators"]
    assert "open_action" in insp["security_indicators"]
    assert "windows_path_leak" in insp["security_indicators"]
    assert "[REDACTED-USER]" in insp["metadata_fields"]["Author"]
    assert "abdelrahman" not in insp["metadata_fields"]["Author"]

    clean_pdf = tmp_path / "scrubbed.pdf"
    scrub = execute_pdf_metadata_scrubber(input_path=str(src_pdf), output_path=str(clean_pdf))
    assert scrub["active_actions_stripped"] is True

    post = execute_pdf_metadata_scrubber(input_path=str(clean_pdf), inspect_only=True)
    assert "javascript_action" not in post["security_indicators"]
    assert "open_action" not in post["security_indicators"]
    assert "Author" not in post["metadata_fields"]


def test_pdf_text_extractor_redacts_public_ip_and_user_path_in_text(tmp_path, monkeypatch):
    pdf = tmp_path / "sample.pdf"
    _create_dummy_pdf(str(pdf), pages=1)

    class _FakePage:
        def extract_text(self):
            return (
                "تقرير فحص: https://admin:pw99@203.0.113.45/api "
                "file C:\\Users\\sampleuser\\notes.txt contact lead@acme.test local 192.168.1.1"
            )

    class _FakeReader:
        def __init__(self, _path):
            self.pages = [_FakePage()]

    monkeypatch.setattr(pypdf, "PdfReader", _FakeReader)
    res = execute_pdf_text_extractor(input_path=str(pdf))
    text_out = res["pages"][0]["text"]
    assert res["arabic_character_count"] > 0
    assert "[REDACTED-SECRET]" in text_out
    assert "[REDACTED-IP]" in text_out
    assert "[REDACTED-USER]" in text_out
    assert "203.0.113.45" not in text_out
    assert "192.168.1.1" in text_out
    assert "lead@acme.test" in res["extracted_emails"]
    assert any("[REDACTED-IP]" in u for u in res["extracted_urls"])


def test_encryption_manager_rejects_empty_and_wrong_reencrypt_password(tmp_path):
    import pytest
    from pdf_document_utilities.tools.pdf_encryption_manager import _SUPPORTS_AES

    pdf = tmp_path / "plain.pdf"
    _create_dummy_pdf(str(pdf), pages=1)
    enc_pdf = tmp_path / "enc.pdf"
    reenc_pdf = tmp_path / "reenc.pdf"

    with pytest.raises(ValueError, match="empty"):
        execute_pdf_encryption_manager(
            mode="encrypt", input_path=str(pdf), output_path=str(enc_pdf), password=""
        )

    algo = "AES-256" if _SUPPORTS_AES else "RC4-128"
    execute_pdf_encryption_manager(
        mode="encrypt", input_path=str(pdf), output_path=str(enc_pdf), password="CorrectPassword1!", algorithm=algo
    )
    with pytest.raises(ValueError, match="incorrect"):
        execute_pdf_encryption_manager(
            mode="encrypt", input_path=str(enc_pdf), output_path=str(reenc_pdf), password="WrongPassword!", algorithm=algo
        )


def test_privacy_ipv6_public_folder_and_idempotent_redaction():
    from pdf_document_utilities.tools._privacy import (
        csv_safe_cell,
        is_local_ip,
        is_public_ip,
        sanitize_document_text,
    )

    assert is_local_ip("::1") is True
    assert is_local_ip("::ffff:127.0.0.1") is True
    assert is_public_ip("2001:db8::9") is True
    assert is_public_ip("::ffff:203.0.113.5") is True
    assert is_public_ip("10:12:45") is False

    raw = (
        "10:12:45 https://u:pass@203.0.113.8/p v6=2001:db8::9 mapped=::ffff:198.51.100.2 "
        r"local=::1/127.0.0.1 token=github_pat_1234567890abcdef path=C:\Users\sampleuser\doc C:\Users\Public\ok"
    )
    once = sanitize_document_text(raw)
    assert once == sanitize_document_text(once)
    assert "10:12:45" in once
    assert "203.0.113.8" not in once
    assert "2001:db8::9" not in once
    assert "198.51.100.2" not in once
    assert "github_pat_1234567890abcdef" not in once
    assert "C:\\Users\\[REDACTED-USER]" in once
    assert "C:\\Users\\Public\\ok" in once
    assert "127.0.0.1" in once
    assert csv_safe_cell(" =CMD|calc\r\nx") == "' =CMD|calc\nx"


def test_metadata_scrubber_strips_submitform_and_gotor_triggers(tmp_path):
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=300, height=400)
    submit_action = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/SubmitForm"),
    })
    gotor_action = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/GoToR"),
    })
    ann1 = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/A"): submit_action,
    })
    ann2 = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/A"): gotor_action,
    })
    page[pypdf.generic.NameObject("/Annots")] = pypdf.generic.ArrayObject([ann1, ann2])

    src_pdf = tmp_path / "submit_gotor.pdf"
    with open(src_pdf, "wb") as f:
        writer.write(f)

    insp = execute_pdf_metadata_scrubber(input_path=str(src_pdf), inspect_only=True)
    assert {"submit_form_action", "remote_goto_action"} <= set(insp["security_indicators"])

    clean_pdf = tmp_path / "scrubbed_triggers.pdf"
    execute_pdf_metadata_scrubber(input_path=str(src_pdf), output_path=str(clean_pdf))
    post = execute_pdf_metadata_scrubber(input_path=str(clean_pdf), inspect_only=True)
    assert "submit_form_action" not in post["security_indicators"]
    assert "remote_goto_action" not in post["security_indicators"]


def test_pdf_table_extractor_formula_guard_privacy_and_rc4_warning(tmp_path, monkeypatch):
    pdf = tmp_path / "tables.pdf"
    _create_dummy_pdf(str(pdf), pages=1)
    out_csv = tmp_path / "tables.csv"

    class _FakePage:
        def extract_text(self):
            return (
                "الاسم | المضيف | ملاحظة\n"
                "أحمد | 203.0.113.50 | =SUM(A1:A2)\n"
            )

    class _FakeReader:
        def __init__(self, _path):
            self.pages = [_FakePage()]

    monkeypatch.setattr(pypdf, "PdfReader", _FakeReader)
    res = execute_pdf_table_extractor(input_path=str(pdf), output_path=str(out_csv), excel_bom=True)
    assert res["tables_detected"] == 1
    raw = out_csv.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    text = raw.decode("utf-8-sig")
    assert "[REDACTED-IP]" in text
    assert "203.0.113.50" not in text
    assert "'=SUM(A1:A2)" in text

    monkeypatch.undo()
    rc4_out = tmp_path / "rc4.pdf"
    rc4_res = execute_pdf_encryption_manager(
        mode="encrypt", input_path=str(pdf), output_path=str(rc4_out), password="SecretPassword1!", algorithm="RC4-128"
    )
    assert rc4_res["security_warning"] is not None
    assert "RC4-128" in rc4_res["security_warning"]


def test_metadata_scrubber_xmp_leak_and_dangerous_uri_stripping(tmp_path):
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=300, height=400)
    writer.add_metadata({"/Author": "C:/Users/abdelrahman/Desktop/source.docx"})

    xmp_stream = pypdf.generic.StreamObject()
    xmp_stream.set_data(
        b"<x:xmpmeta><dc:creator>C:/Users/abdelrahman/xmp/tool.exe</dc:creator></x:xmpmeta>"
    )
    xmp_ref = writer._add_object(xmp_stream)
    writer._root_object[pypdf.generic.NameObject("/Metadata")] = xmp_ref

    js_uri_annot = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Link"),
        pypdf.generic.NameObject("/A"): pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/URI"),
            pypdf.generic.NameObject("/URI"): pypdf.generic.TextStringObject("javascript:alert(1)"),
        }),
    })
    gotoe_annot = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Link"),
        pypdf.generic.NameObject("/A"): pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/GoToE"),
        }),
    })
    safe_uri_annot = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Link"),
        pypdf.generic.NameObject("/A"): pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/URI"),
            pypdf.generic.NameObject("/URI"): pypdf.generic.TextStringObject("https://example.org/docs"),
        }),
    })
    page[pypdf.generic.NameObject("/Annots")] = pypdf.generic.ArrayObject(
        [js_uri_annot, gotoe_annot, safe_uri_annot]
    )

    src_pdf = tmp_path / "xmp_uri.pdf"
    with open(src_pdf, "wb") as f:
        writer.write(f)

    insp = execute_pdf_metadata_scrubber(input_path=str(src_pdf), inspect_only=True)
    assert "xmp_metadata_present" in insp["security_indicators"]
    assert "xmp_windows_path_leak" in insp["security_indicators"]
    assert "windows_path_leak" in insp["security_indicators"]
    assert "embedded_goto_action" in insp["security_indicators"]
    assert "abdelrahman" not in insp["metadata_fields"]["Author"]

    clean_pdf = tmp_path / "cleaned_xmp_uri.pdf"
    execute_pdf_metadata_scrubber(input_path=str(src_pdf), output_path=str(clean_pdf))
    post = execute_pdf_metadata_scrubber(input_path=str(clean_pdf), inspect_only=True)
    assert "xmp_metadata_present" not in post["security_indicators"]
    assert "xmp_windows_path_leak" not in post["security_indicators"]
    assert "embedded_goto_action" not in post["security_indicators"]

    clean_reader = pypdf.PdfReader(str(clean_pdf))
    remaining_annots = clean_reader.pages[0].get("/Annots") or []
    assert len(remaining_annots) == 1
    kept_uri = str(remaining_annots[0].get_object()["/A"]["/URI"])
    assert kept_uri == "https://example.org/docs"


def test_form_field_inspector_privacy_signatures_aa_and_proxy_auth(tmp_path, monkeypatch):
    from pdf_document_utilities.tools._privacy import sanitize_document_text

    pdf = tmp_path / "acro.pdf"
    _create_dummy_pdf(str(pdf), pages=1)
    out_json = tmp_path / "acro_report.json"

    class _FakeFormReader:
        def __init__(self, _path):
            pass

        def get_fields(self):
            return {
                "sig_approver": {
                    "/FT": "/Sig",
                    "/V": "Signed C:/Users/abdelrahman/cert.pfx",
                    "/Ff": 1,
                },
                "notes": {
                    "/FT": "/Tx",
                    "/V": "توقيع Proxy-Authorization: Basic secret12345 IP 203.0.113.77 Basic docs",
                    "/DV": "https://u:pw99@198.51.100.4/cb",
                    "/AA": {"/K": "calc()"},
                },
            }

    monkeypatch.setattr(pypdf, "PdfReader", _FakeFormReader)
    res = execute_pdf_form_field_inspector(input_path=str(pdf), output_path=str(out_json))
    assert res["signature_fields_count"] == 1
    assert res["has_digital_signatures"] is True
    assert res["additional_action_fields"] == ["notes"]

    raw_report = out_json.read_text(encoding="utf-8")
    assert "توقيع" in raw_report
    assert "abdelrahman" not in raw_report
    assert "secret12345" not in raw_report
    assert "pw99" not in raw_report
    assert "203.0.113.77" not in raw_report
    assert "198.51.100.4" not in raw_report
    assert "Basic docs" in raw_report
    assert "[REDACTED-USER]" in raw_report
    assert "[REDACTED-SECRET]" in raw_report
    assert "[REDACTED-IP]" in raw_report
    assert sanitize_document_text(raw_report) == raw_report


def test_privacy_kv_prose_pdf_dangerous_uri_ssrf_and_encrypt_path_redaction(tmp_path):
    from pdf_document_utilities.tools._privacy import sanitize_document_text

    sample = (
        'Authorization: rawtok444 X-Goog-Api-Key: goog_9988 '
        'password="qSec!" "client_secret": "sec_12345" ghs_serviceToken1234 '
        'Basic docs explain Token bucket and Password failed prose'
    )
    once = sanitize_document_text(sample)
    assert once == sanitize_document_text(once)
    assert "Authorization: [REDACTED-SECRET]" in once
    assert "rawtok444" not in once
    assert "goog_9988" not in once
    assert 'password="[REDACTED-SECRET]"' in once
    assert "qSec!" not in once
    assert '"client_secret": "[REDACTED-SECRET]"' in once
    assert "sec_12345" not in once
    assert "ghs_serviceToken1234" not in once
    assert "Basic docs explain Token bucket and Password failed prose" in once

    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=300, height=400)
    msix_annot = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Link"),
        pypdf.generic.NameObject("/A"): pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/URI"),
            pypdf.generic.NameObject("/URI"): pypdf.generic.TextStringObject("ms-appinstaller:?source=https://evil.test/app.appinstaller"),
        }),
    })
    imds_annot = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Link"),
        pypdf.generic.NameObject("/A"): pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/URI"),
            pypdf.generic.NameObject("/URI"): pypdf.generic.TextStringObject("http://169.254.169.254/latest/meta-data/"),
        }),
    })
    page[pypdf.generic.NameObject("/Annots")] = pypdf.generic.ArrayObject([msix_annot, imds_annot])

    bad_pdf = tmp_path / "uri_risks.pdf"
    with open(bad_pdf, "wb") as f:
        writer.write(f)

    insp = execute_pdf_metadata_scrubber(input_path=str(bad_pdf), inspect_only=True)
    assert "dangerous_uri_scheme" in insp["security_indicators"]
    assert "metadata_uri_ssrf" in insp["security_indicators"]

    scrubbed_pdf = tmp_path / "uri_risks_clean.pdf"
    execute_pdf_metadata_scrubber(input_path=str(bad_pdf), output_path=str(scrubbed_pdf))
    post = execute_pdf_metadata_scrubber(input_path=str(scrubbed_pdf), inspect_only=True)
    assert "dangerous_uri_scheme" not in post["security_indicators"]
    assert "metadata_uri_ssrf" not in post["security_indicators"]

    enc_out = tmp_path / "enc_out.pdf"
    enc_res = execute_pdf_encryption_manager(
        mode="encrypt",
        input_path=str(scrubbed_pdf),
        output_path=str(enc_out),
        password="StrongPassword!1",
        algorithm="RC4-128",
    )
    import getpass
    user = getpass.getuser()
    assert "[REDACTED-USER]" in enc_res["input_path"] or "Users" not in enc_res["input_path"]
    assert f"Users\\{user}" not in enc_res["output_path"]
    assert f"/home/{user}" not in enc_res["output_path"]


def test_privacy_linux_home_unspecified_percent_encoded_uri_xmp_and_text_extractor_paths(tmp_path):
    import pytest
    from pdf_document_utilities.tools._privacy import is_local_ip, is_public_ip, sanitize_document_text
    from pdf_document_utilities.tools.pdf_text_extractor import execute_pdf_text_extractor

    assert is_local_ip("0.0.0.0") is True
    assert is_local_ip("::") is True
    assert is_public_ip("0.0.0.0") is False
    assert is_public_ip("::") is False

    cleaned = sanitize_document_text(
        "bind=http://0.0.0.0:8080/ok path=/home/abdelrahman/docs.pdf "
        "refresh_token=rt_8899 secret_key=sk_1122 sk-proj-short123456 AIza1234567890abcdef 203.0.113.5"
    )
    assert cleaned == sanitize_document_text(cleaned)
    assert "http://0.0.0.0:8080/ok" in cleaned
    assert "/home/[REDACTED-USER]/docs.pdf" in cleaned
    assert "abdelrahman" not in cleaned
    assert "203.0.113.5" not in cleaned
    for leaked in ("rt_8899", "sk_1122", "sk-proj-short123456", "AIza1234567890abcdef"):
        assert leaked not in cleaned

    # Percent-encoded javascript:%61lert(1), IMDS %31%36%39.254.169.254, and Linux /home/ creator XMP leak
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=300, height=400)
    writer.add_metadata({"/Creator": "/home/abdelrahman/src/report.tex"})
    xmp_stream = pypdf.generic.StreamObject()
    xmp_stream.set_data(b"<x:xmpmeta><dc:creator>/home/abdelrahman/build</dc:creator></x:xmpmeta>")
    writer._root_object[pypdf.generic.NameObject("/Metadata")] = writer._add_object(xmp_stream)

    enc_js_annot = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Link"),
        pypdf.generic.NameObject("/A"): pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/URI"),
            pypdf.generic.NameObject("/URI"): pypdf.generic.TextStringObject("java%00script:%61lert(1)"),
        }),
    })
    page[pypdf.generic.NameObject("/Annots")] = pypdf.generic.ArrayObject([enc_js_annot])

    pdf_path = tmp_path / "encoded_js_linux_xmp.pdf"
    with open(pdf_path, "wb") as f:
        writer.write(f)

    insp = execute_pdf_metadata_scrubber(input_path=str(pdf_path), inspect_only=True)
    assert {"dangerous_uri_scheme", "xmp_linux_home_leak", "linux_home_path_leak"} <= set(insp["security_indicators"])
    assert "abdelrahman" not in insp["metadata_fields"]["Creator"]

    # Reject unknown algorithm explicitly in pdf_encryption_manager & unsupported output_format / missing path in pdf_text_extractor
    with pytest.raises(ValueError, match="Unsupported encryption algorithm"):
        execute_pdf_encryption_manager(
            mode="encrypt", input_path=str(pdf_path), output_path=str(tmp_path / "x.pdf"), password="pw", algorithm="DES-56"
        )
    with pytest.raises(ValueError, match="Unsupported output_format"):
        execute_pdf_text_extractor(input_path=str(pdf_path), output_format="xml")
    with pytest.raises(FileNotFoundError, match=r"\[REDACTED-USER\]"):
        execute_pdf_text_extractor(input_path="C:/Users/abdelrahman/missing.pdf")

    import getpass
    user = getpass.getuser()
    txt_out = tmp_path / "extracted.json"
    ext_res = execute_pdf_text_extractor(input_path=str(pdf_path), output_path=str(txt_out), output_format="json")
    assert ext_res["status"] == "success"
    assert f"Users\\{user}" not in ext_res["input_path"]
    assert f"/home/{user}" not in ext_res["input_path"]


def test_cycle_243_privacy_underlay_watermark_scrubber_richmedia_merge_and_cli_errors(tmp_path, capsys):
    import pytest
    from pdf_document_utilities.tools._privacy import csv_safe_cell, sanitize_document_text
    from pdf_document_utilities.tools import pdf_watermark_stamper as wm_mod
    from pdf_document_utilities.tools import pdf_merge_splitter as ms_mod
    from pdf_document_utilities.tools import pdf_image_rasterizer as ir_mod
    from pdf_document_utilities.tools import pdf_bookmark_toc_builder as toc_mod
    from pdf_document_utilities.tools import pdf_page_reorder_rotator as rot_mod
    from pdf_document_utilities.tools import pdf_metadata_scrubber as scrub_mod

    # 1. Privacy fixes: dotted IP filename, --private-key, bracket boundary, malformed URL port, path ';', CSV \n formula
    sample = (
        "scan_203.0.113.5.log 1.2.3.4.5 --private-key pkey999 [secret=s777] "
        "https://203.0.113.5:99999/v1 /home/abdelrahman/in.pdf;x C:\\Users\\abdelrahman\\out.pdf;y"
    )
    cleaned = sanitize_document_text(sample)
    assert cleaned == sanitize_document_text(cleaned)
    assert "203.0.113.5" not in cleaned
    assert "1.2.3.4.5" in cleaned
    assert "pkey999" not in cleaned and "s777" not in cleaned
    assert "[secret=[REDACTED-SECRET]]" in cleaned
    assert "/home/[REDACTED-USER]/in.pdf;x" in cleaned
    assert "abdelrahman" not in cleaned
    assert csv_safe_cell("\n+2010") == "'\n+2010"

    # 2. Metadata scrubber removes /RichMedia annotations & chained /Next /JS triggers
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=300, height=400)
    richmedia = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/RichMedia"),
    })
    chained = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Link"),
        pypdf.generic.NameObject("/A"): pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/URI"),
            pypdf.generic.NameObject("/URI"): pypdf.generic.TextStringObject("https://example.org"),
            pypdf.generic.NameObject("/Next"): pypdf.generic.DictionaryObject({
                pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/JavaScript"),
                pypdf.generic.NameObject("/JS"): pypdf.generic.TextStringObject("app.alert(1)"),
            }),
        }),
    })
    page[pypdf.generic.NameObject("/Annots")] = pypdf.generic.ArrayObject([richmedia, chained])
    dirty_pdf = tmp_path / "rich_chained.pdf"
    with open(dirty_pdf, "wb") as f:
        writer.write(f)

    pre = scrub_mod.execute_pdf_metadata_scrubber(input_path=str(dirty_pdf), inspect_only=True)
    assert {"rich_media", "javascript_action"} <= set(pre["security_indicators"])
    clean_pdf = tmp_path / "rich_chained_clean.pdf"
    scrub_mod.execute_pdf_metadata_scrubber(input_path=str(dirty_pdf), output_path=str(clean_pdf))
    post = scrub_mod.execute_pdf_metadata_scrubber(input_path=str(clean_pdf), inspect_only=True)
    assert "rich_media" not in post["security_indicators"]
    assert "javascript_action" not in post["security_indicators"]

    # 3. Watermark stamper supports underlay=True and non-Latin Unicode watermark without crashing
    wm_out = tmp_path / "watermarked_underlay.pdf"
    wm_res = wm_mod.execute_pdf_watermark_stamper(
        input_path=str(clean_pdf),
        output_path=str(wm_out),
        watermark_text="سري (Confidential) \\ Test",
        underlay=True,
    )
    assert wm_res["placement"] == "underlay"
    assert wm_res["pages_watermarked"] == 1
    assert wm_out.is_file()

    # 4. Merge/splitter validates non-empty input_files cleanly instead of IndexError
    with pytest.raises(ValueError, match="At least one input PDF"):
        ms_mod.execute_pdf_merge_splitter(mode="split", input_files=[], output_path=str(tmp_path / "x.pdf"))

    # 5. Rasterizer safely strips path-traversal characters in image_format
    rast_res = ir_mod.execute_pdf_image_rasterizer(
        input_path=str(clean_pdf), output_dir=str(tmp_path / "imgs"), image_format="../png"
    )
    assert rast_res["status"] == "success"

    # 6. CLI stderr sanitizes user paths and public IPs across PDF tools
    for mod, args in (
        (wm_mod, ["--input", "C:/Users/abdelrahman/203.0.113.5/missing.pdf", "--output", str(tmp_path / "o.pdf")]),
        (ms_mod, ["--mode", "merge", "--inputs", "C:/Users/abdelrahman/203.0.113.5/a.pdf", "--output", str(tmp_path / "o.pdf")]),
        (ir_mod, ["--input", "C:/Users/abdelrahman/203.0.113.5/missing.pdf", "--output-dir", str(tmp_path / "imgs")]),
        (toc_mod, ["--input", "C:/Users/abdelrahman/203.0.113.5/missing.pdf", "--output", str(tmp_path / "o.pdf"), "--bookmarks-json", "[]"]),
        (rot_mod, ["--input", "C:/Users/abdelrahman/203.0.113.5/missing.pdf", "--output", str(tmp_path / "o.pdf")]),
        (scrub_mod, ["--input", "C:/Users/abdelrahman/203.0.113.5/missing.pdf", "--inspect"]),
    ):
        assert mod.main(args) == 1
        err = capsys.readouterr().err
        assert "abdelrahman" not in err and "203.0.113.5" not in err
        assert "[REDACTED-USER]" in err and "[REDACTED-IP]" in err


def test_cycle_265_privacy_json_pdf_alt_imds_uri_arabic_presentation_and_table_bool(tmp_path, monkeypatch):
    """Verify Cycle #265 JSON privacy bounds, hex/dword/octal IMDS /URI stripping, Arabic presentation glyph counts, and bool min_columns guard."""
    import pytest
    from pdf_document_utilities.tools._privacy import sanitize_document_text
    from pdf_document_utilities.tools import (
        pdf_metadata_scrubber as scrub_mod,
        pdf_table_extractor as tbl_mod,
        pdf_text_extractor as txt_mod,
    )

    # 1. Privacy brace/quote idempotency + 12-char AQ. + short dotted SG. tokens
    raw_json = (
        '{"Authorization": "Bearer secret_tok_99", "aq": "AQ.Abcdef123456", '
        '"sg": "SG.PrefixToken123456.s4", "win": "C:\\Users\\abdelrahman", "nix": "/home/abdelrahman"}'
    )
    cleaned = sanitize_document_text(raw_json)
    assert cleaned == sanitize_document_text(cleaned)
    for leak in ("secret_tok_99", "AQ.Abcdef123456", "PrefixToken123456", ".s4", "abdelrahman"):
        assert leak not in cleaned
    assert '"Bearer [REDACTED-SECRET]"' in cleaned
    assert '"/home/[REDACTED-USER]"' in cleaned

    # 2. PDF /URI annotations with hex, dword, octal & IPv4-mapped IMDS URLs trigger metadata_uri_ssrf and get stripped
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=300, height=400)
    imds_links = []
    for bad_uri in (
        "http://0xa9fea9fe/latest/meta-data/",
        "http://2852039166/latest/",
        "http://0251.0376.0251.0376/latest/",
        "http://[::ffff:a9fe:a9fe]/latest/",
    ):
        imds_links.append(pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
            pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Link"),
            pypdf.generic.NameObject("/A"): pypdf.generic.DictionaryObject({
                pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/URI"),
                pypdf.generic.NameObject("/URI"): pypdf.generic.TextStringObject(bad_uri),
            }),
        }))
    page[pypdf.generic.NameObject("/Annots")] = pypdf.generic.ArrayObject(imds_links)
    imds_pdf = tmp_path / "alt_imds_links.pdf"
    with open(imds_pdf, "wb") as f:
        writer.write(f)

    pre = scrub_mod.execute_pdf_metadata_scrubber(input_path=str(imds_pdf), inspect_only=True)
    assert "metadata_uri_ssrf" in pre["security_indicators"]
    clean_out = tmp_path / "alt_imds_clean.pdf"
    scrub_mod.execute_pdf_metadata_scrubber(input_path=str(imds_pdf), output_path=str(clean_out))
    post = scrub_mod.execute_pdf_metadata_scrubber(input_path=str(clean_out), inspect_only=True)
    assert "metadata_uri_ssrf" not in post["security_indicators"]

    # 3. Arabic Presentation Forms-B glyphs counted in arabic_character_count + bool min_columns rejected
    class _FakePage:
        def extract_text(self):
            return "\ufefb\ufefc\ufe94 مرحبا"

    class _FakeReader:
        def __init__(self, *_a, **_kw):
            self.pages = [_FakePage()]

    monkeypatch.setattr(txt_mod.pypdf, "PdfReader", _FakeReader)
    t_res = txt_mod.execute_pdf_text_extractor(input_path=str(imds_pdf))
    assert t_res["arabic_character_count"] == 8

    with pytest.raises(ValueError, match="min_columns"):
        tbl_mod.execute_pdf_table_extractor(input_path=str(imds_pdf), min_columns=True)  # type: ignore[arg-type]


def test_cycle_292_privacy_parens_xfa_ms_officecmd_rotation_bounds_and_bool_pages(tmp_path):
    """Verify Cycle #292 parens/SG. privacy, XFA + ms-officecmd/lan stripping, rotation/range guards, and bool page filtering."""
    import pytest
    from pdf_document_utilities.tools._privacy import sanitize_document_text
    from pdf_document_utilities.tools import (
        pdf_image_rasterizer as img_mod,
        pdf_merge_splitter as split_mod,
        pdf_metadata_scrubber as scrub_mod,
        pdf_page_reorder_rotator as rot_mod,
        pdf_text_extractor as txt_mod,
    )

    # 1. Parenthesized delimiters + 8-char SendGrid key redaction idempotency
    raw = (
        r"(https://u:sec@203.0.113.5/doc.pdf) (password=pass_99) "
        r"(/home/alice) (C:\Users\alice) sg=SG.abc12345.xyz1234567"
    )
    masked = sanitize_document_text(raw)
    assert sanitize_document_text(masked) == masked
    for leak in ("sec", "203.0.113.5", "pass_99", "alice", "abc12345", "xyz1234567"):
        assert leak not in masked
    assert "(https://[REDACTED-SECRET]@[REDACTED-IP]/doc.pdf)" in masked
    assert "(password=[REDACTED-SECRET])" in masked
    assert "(/home/[REDACTED-USER])" in masked
    assert "(C:\\Users\\[REDACTED-USER])" in masked
    assert "sg=[REDACTED-SECRET]" in masked

    # 2. Metadata scrubber detects and scrubs /AcroForm /XFA + ms-officecmd:/node.lan /URI triggers
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=300, height=400)
    writer._root_object[pypdf.generic.NameObject("/AcroForm")] = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/XFA"): pypdf.generic.ArrayObject([]),
        pypdf.generic.NameObject("/Fields"): pypdf.generic.ArrayObject([]),
    })
    annots = []
    for bad_uri in ("ms-officecmd:%7Ccalc", "http://router.lan/admin"):
        annots.append(pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
            pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Link"),
            pypdf.generic.NameObject("/A"): pypdf.generic.DictionaryObject({
                pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/URI"),
                pypdf.generic.NameObject("/URI"): pypdf.generic.TextStringObject(bad_uri),
            }),
        }))
    page[pypdf.generic.NameObject("/Annots")] = pypdf.generic.ArrayObject(annots)

    xfa_pdf = tmp_path / "xfa_uri.pdf"
    with open(xfa_pdf, "wb") as f:
        writer.write(f)

    pre = scrub_mod.execute_pdf_metadata_scrubber(input_path=str(xfa_pdf), inspect_only=True)
    assert {"xfa_script_form", "dangerous_uri_scheme", "metadata_uri_ssrf"} <= set(pre["security_indicators"])
    scrubbed = tmp_path / "xfa_uri_clean.pdf"
    scrub_mod.execute_pdf_metadata_scrubber(input_path=str(xfa_pdf), output_path=str(scrubbed))
    post = scrub_mod.execute_pdf_metadata_scrubber(input_path=str(scrubbed), inspect_only=True)
    assert "xfa_script_form" not in post["security_indicators"]
    assert "dangerous_uri_scheme" not in post["security_indicators"]
    assert "metadata_uri_ssrf" not in post["security_indicators"]

    # 3. Merge/splitter & reorder rotator reject invalid/bool rotation angles and inverted ranges
    for bad_rot in (45, True):
        with pytest.raises(ValueError, match="rotation"):
            split_mod.execute_pdf_merge_splitter(mode="merge", input_files=[str(scrubbed)], output_path=str(tmp_path / "m.pdf"), rotation=bad_rot)  # type: ignore[arg-type]
        with pytest.raises(ValueError, match="rotation"):
            rot_mod.execute_pdf_page_reorder_rotator(input_path=str(scrubbed), output_path=str(tmp_path / "r.pdf"), global_rotation=bad_rot)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="rotation"):
        rot_mod.execute_pdf_page_reorder_rotator(input_path=str(scrubbed), output_path=str(tmp_path / "r2.pdf"), rotations={1: 45})
    with pytest.raises(ValueError, match="inverted"):
        split_mod.execute_pdf_merge_splitter(mode="split", input_files=[str(scrubbed)], output_path=str(tmp_path / "s.pdf"), page_ranges="3-1")

    # 4. Boolean page_numbers/page_order are ignored instead of coercing True to page 1
    txt_res = txt_mod.execute_pdf_text_extractor(input_path=str(scrubbed), page_numbers=[True])  # type: ignore[list-item]
    assert txt_res["pages_extracted"] == 0
    img_res = img_mod.execute_pdf_image_rasterizer(input_path=str(scrubbed), output_dir=str(tmp_path / "img_bool"), page_numbers=[True])  # type: ignore[list-item]
    assert img_res["pages_scanned"] == 0
    rot_bool = rot_mod.execute_pdf_page_reorder_rotator(input_path=str(scrubbed), output_path=str(tmp_path / "r_bool.pdf"), page_order=[True])  # type: ignore[list-item]
    assert rot_bool["output_page_count"] == 0


def test_cycle_312_privacy_pdf_triggers_validation_and_atomic_io(tmp_path, monkeypatch):
    """Verify Cycle #312 0.0.0.0/8 & URL idempotency, per-page XMP/PieceInfo/attachment stripping, atomic/path safety, and input guards."""
    import math
    import pytest
    from pdf_document_utilities.tools import _privacy as priv_mod
    from pdf_document_utilities.tools import (
        pdf_bookmark_toc_builder as toc_mod,
        pdf_encryption_manager as enc_mod,
        pdf_form_field_inspector as form_mod,
        pdf_image_rasterizer as img_mod,
        pdf_merge_splitter as split_mod,
        pdf_metadata_scrubber as scrub_mod,
        pdf_page_reorder_rotator as rot_mod,
        pdf_table_extractor as tbl_mod,
        pdf_text_extractor as txt_mod,
        pdf_watermark_stamper as wm_mod,
    )

    # 1. 0.0.0.0/8 local IP allowlist & bracketed [REDACTED-IP] URL idempotency
    assert priv_mod.is_local_ip("0.1.2.3") is True
    assert priv_mod.is_public_ip("0.1.2.3") is False
    url_once = priv_mod.sanitize_document_text("https://203.0.113.5/api http://0.1.2.3:8080/health")
    assert url_once == "https://[REDACTED-IP]/api http://0.1.2.3:8080/health"
    assert priv_mod.sanitize_document_text(url_once) == url_once

    # 2. Per-page XMP, /PieceInfo, /FileAttachment, /Screen (/Rendition), /AcroForm /CO & ms-word: stripping + in-place atomic scrub
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=300, height=400)
    page_xmp = pypdf.generic.StreamObject()
    page_xmp.set_data(rb"<x:xmpmeta><dc:creator>C:\Users\abdelrahman\page.psd</dc:creator></x:xmpmeta>")
    page[pypdf.generic.NameObject("/Metadata")] = writer._add_object(page_xmp)
    page[pypdf.generic.NameObject("/PieceInfo")] = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Photoshop"): pypdf.generic.DictionaryObject()
    })
    writer._root_object[pypdf.generic.NameObject("/PieceInfo")] = pypdf.generic.DictionaryObject()
    writer._root_object[pypdf.generic.NameObject("/AcroForm")] = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/CO"): pypdf.generic.ArrayObject([]),
        pypdf.generic.NameObject("/Fields"): pypdf.generic.ArrayObject([]),
    })
    file_attach = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/FileAttachment"),
    })
    screen_annot = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Screen"),
        pypdf.generic.NameObject("/A"): pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/Rendition"),
        }),
    })
    office_uri = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Link"),
        pypdf.generic.NameObject("/A"): pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/URI"),
            pypdf.generic.NameObject("/URI"): pypdf.generic.TextStringObject("ms-word:ofe|u|https://evil.test/a.docx"),
        }),
    })
    page[pypdf.generic.NameObject("/Annots")] = pypdf.generic.ArrayObject([file_attach, screen_annot, office_uri])

    deep_pdf = tmp_path / "deep_triggers.pdf"
    with open(deep_pdf, "wb") as f:
        writer.write(f)

    insp = scrub_mod.execute_pdf_metadata_scrubber(input_path=str(deep_pdf), inspect_only=True)
    assert {
        "xmp_metadata_present",
        "xmp_windows_path_leak",
        "pieceinfo_metadata_present",
        "file_attachment_annotation",
        "active_media_action",
        "rendition_action",
        "dangerous_uri_scheme",
    } <= set(insp["security_indicators"])

    # In-place atomic scrub (input_path == output_path) without file-lock corruption
    scrub_mod.execute_pdf_metadata_scrubber(input_path=str(deep_pdf), output_path=str(deep_pdf))
    post = scrub_mod.execute_pdf_metadata_scrubber(input_path=str(deep_pdf), inspect_only=True)
    assert post["security_indicators"] == []

    # 3. Watermark stamper rejects empty/bool/NaN/inf geometry & strips stream control characters
    wm_out = tmp_path / "wm_clean.pdf"
    wm_mod.execute_pdf_watermark_stamper(
        input_path=str(deep_pdf),
        output_path=str(wm_out),
        watermark_text="Line1\nLine2\x00OK",
    )
    assert wm_out.is_file()
    with pytest.raises(ValueError, match="non-empty"):
        wm_mod.execute_pdf_watermark_stamper(input_path=str(deep_pdf), output_path=str(wm_out), watermark_text="   ")
    with pytest.raises(ValueError, match="width"):
        wm_mod._generate_watermark_pdf("OK", width=math.nan)
    with pytest.raises(ValueError, match="height"):
        wm_mod._generate_watermark_pdf("OK", height=True)  # type: ignore[arg-type]

    # 4. Bookmark builder rejects zero-page PDFs, bool page numbers, cyclic trees & strips control chars
    zero_pdf = tmp_path / "zero.pdf"
    _create_dummy_pdf(str(zero_pdf), pages=0)
    with pytest.raises(ValueError, match="zero pages"):
        toc_mod.execute_pdf_bookmark_toc_builder(input_path=str(zero_pdf), output_path=str(tmp_path / "z.pdf"), bookmarks=[])
    with pytest.raises(ValueError, match="bookmark page"):
        toc_mod.execute_pdf_bookmark_toc_builder(
            input_path=str(deep_pdf),
            output_path=str(tmp_path / "b.pdf"),
            bookmarks=[{"title": "Bad", "page": True}],
        )
    cyclic_list: list = []
    cyclic_list.append({"title": "Cycle", "page": 1, "children": cyclic_list})
    with pytest.raises(ValueError, match="Cyclic"):
        toc_mod.execute_pdf_bookmark_toc_builder(
            input_path=str(deep_pdf),
            output_path=str(tmp_path / "c.pdf"),
            bookmarks=cyclic_list,
        )

    # 5. Reorder rotator avoids double-rotating duplicate page entries & rejects bool rotation keys
    dup_out = tmp_path / "dup_rot.pdf"
    rot_mod.execute_pdf_page_reorder_rotator(
        input_path=str(deep_pdf),
        output_path=str(dup_out),
        page_order=[1, 1],
        global_rotation=90,
    )
    dup_reader = pypdf.PdfReader(str(dup_out))
    assert len(dup_reader.pages) == 2
    assert dup_reader.pages[0].get("/Rotate") == 90
    assert dup_reader.pages[1].get("/Rotate") == 90
    with pytest.raises(ValueError, match="Invalid page number key"):
        rot_mod.execute_pdf_page_reorder_rotator(
            input_path=str(deep_pdf), output_path=str(tmp_path / "r_bad.pdf"), rotations={True: 90}  # type: ignore[dict-item]
        )

    # 6. Rasterizer format allowlist, form inspector malformed /Ff, encryption bool password, & symlink/control-char guards
    with pytest.raises(ValueError, match="Unsupported image_format"):
        img_mod.execute_pdf_image_rasterizer(input_path=str(deep_pdf), output_dir=str(tmp_path / "i_bad"), image_format="exe")
    with pytest.raises(ValueError, match="empty|Password"):
        enc_mod.execute_pdf_encryption_manager(mode="encrypt", input_path=str(deep_pdf), output_path=str(tmp_path / "e.pdf"), password=True)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="control character"):
        tbl_mod.execute_pdf_table_extractor(input_path=str(deep_pdf), output_path=str(tmp_path / "bad\x00.csv"))
    with pytest.raises(ValueError, match="empty"):
        split_mod.execute_pdf_merge_splitter(mode="merge", input_files=[str(deep_pdf)], output_path="  ")

    class _BadFlagsReader:
        def __init__(self, _path):
            pass

        def get_fields(self):
            return {"bad_flag_field": {"/FT": "/Tx", "/V": "hello", "/Ff": "/NotAnInt"}}

    monkeypatch.setattr(form_mod.pypdf, "PdfReader", _BadFlagsReader)
    f_res = form_mod.execute_pdf_form_field_inspector(input_path=str(deep_pdf))
    assert f_res["fields"][0]["read_only"] is False
    monkeypatch.undo()

    monkeypatch.setattr(priv_mod.os.path, "islink", lambda p: str(p).endswith("deep_triggers.pdf"))
    with pytest.raises(ValueError, match="symlink/reparse"):
        txt_mod.execute_pdf_text_extractor(input_path=str(deep_pdf))


def test_cycle335_reparse_tag_precision_size_cap_uri_acroform_bookmarks_and_type_guards(monkeypatch, tmp_path, capsys):
    """Verify Cycle #335 broken-symlink & OneDrive reparse precision, PDF size cap, AcroForm /Fields /AA scrub, unspecified/multicast URI detection, bookmark CLI guard, and type guards."""
    import os
    from types import SimpleNamespace
    import pytest
    from pdf_document_utilities.tools import _privacy as priv_mod
    from pdf_document_utilities.tools import (
        pdf_bookmark_toc_builder as toc_mod,
        pdf_encryption_manager as enc_mod,
        pdf_image_rasterizer as img_mod,
        pdf_merge_splitter as split_mod,
        pdf_metadata_scrubber as scrub_mod,
        pdf_table_extractor as tbl_mod,
        pdf_text_extractor as txt_mod,
    )

    # 1. Extended KV privacy, non-str redact_target_ip, broken symlink islink-first, and OneDrive reparse tag precision
    raw_kv = "x_auth_token=tok_pdf99 db_password=db_pdf88 proxy_pass=px_pdf77 smtp_password=sm_pdf66"
    scrubbed = priv_mod.sanitize_document_text(raw_kv)
    assert priv_mod.sanitize_document_text(scrubbed) == scrubbed
    for secret in ("tok_pdf99", "db_pdf88", "px_pdf77", "sm_pdf66"):
        assert secret not in scrubbed
    assert priv_mod.redact_target_ip(123) == "[INVALID]"  # type: ignore[arg-type]

    monkeypatch.setattr(os.path, "islink", lambda _p: True)
    monkeypatch.setattr(os, "lstat", lambda _p: (_ for _ in ()).throw(FileNotFoundError("dangling")))
    assert priv_mod.is_symlink_or_reparse(str(tmp_path / "broken.pdf")) is True

    monkeypatch.setattr(os.path, "islink", lambda _p: False)
    monkeypatch.setattr(os, "lstat", lambda _p: SimpleNamespace(st_mode=0, st_file_attributes=0x400, st_reparse_tag=0xA0000003))
    assert priv_mod.is_symlink_or_reparse(str(tmp_path / "junction.pdf")) is True
    monkeypatch.setattr(os, "lstat", lambda _p: SimpleNamespace(st_mode=0, st_file_attributes=0x400, st_reparse_tag=0x9000101A))
    assert priv_mod.is_symlink_or_reparse(str(tmp_path / "onedrive_cloud.pdf")) is False
    monkeypatch.undo()

    # 2. Dynamic _MAX_PDF_BYTES file-size cap enforced cleanly
    sample_pdf = tmp_path / "cap_test.pdf"
    _create_dummy_pdf(str(sample_pdf), pages=1)
    monkeypatch.setattr(priv_mod, "_MAX_PDF_BYTES", 32)
    with pytest.raises(ValueError, match="maximum allowed size"):
        priv_mod.validate_local_path(str(sample_pdf), must_exist=True)
    monkeypatch.undo()

    # 3. Unspecified/multicast URI SSRF + /AcroForm /Fields /AA & /A stripping in metadata scrubber
    assert scrub_mod._is_imds_uri_host("0.0.0.0") is True
    assert scrub_mod._is_imds_uri_host("224.0.0.1") is True
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=200, height=200)
    field_dict = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/FT"): pypdf.generic.NameObject("/Btn"),
        pypdf.generic.NameObject("/AA"): pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/E"): pypdf.generic.DictionaryObject({
                pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/JavaScript"),
                pypdf.generic.NameObject("/JS"): pypdf.generic.TextStringObject("app.alert(1)"),
            })
        }),
    })
    writer._root_object[pypdf.generic.NameObject("/AcroForm")] = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Fields"): pypdf.generic.ArrayObject([writer._add_object(field_dict)]),
        pypdf.generic.NameObject("/AA"): pypdf.generic.DictionaryObject(),
    })
    acro_pdf = tmp_path / "acro_aa.pdf"
    with open(acro_pdf, "wb") as fh:
        writer.write(fh)

    clean_acro = tmp_path / "acro_aa_clean.pdf"
    scrub_mod.execute_pdf_metadata_scrubber(input_path=str(acro_pdf), output_path=str(clean_acro))
    post_acro = scrub_mod.execute_pdf_metadata_scrubber(input_path=str(clean_acro), inspect_only=True)
    assert "additional_action" not in post_acro["security_indicators"]
    assert "javascript_action" not in post_acro["security_indicators"]

    # 4. Bookmark CLI symlink/control-char bookmarks_json rejection & string/sequence input guards
    rc_ctl = toc_mod.main(["-i", str(sample_pdf), "-o", str(tmp_path / "o.pdf"), "-b", "bad\x00.json"])
    assert rc_ctl == 1
    assert "control character" in capsys.readouterr().err

    monkeypatch.setattr(toc_mod, "is_symlink_or_reparse", lambda _p: True)
    assert toc_mod.main(["-i", str(sample_pdf), "-o", str(tmp_path / "o.pdf"), "-b", "link.json"]) == 1
    assert "symlink/reparse" in capsys.readouterr().err
    monkeypatch.undo()

    with pytest.raises(ValueError, match="input_files"):
        split_mod.execute_pdf_merge_splitter(mode="merge", input_files=str(sample_pdf), output_path=str(tmp_path / "bad.pdf"))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="Unsupported encryption algorithm"):
        enc_mod.execute_pdf_encryption_manager(mode="encrypt", input_path=str(sample_pdf), output_path=str(tmp_path / "enc.pdf"), password="pw", algorithm=123)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="page_numbers"):
        txt_mod.execute_pdf_text_extractor(input_path=str(sample_pdf), page_numbers=1)  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="page_numbers"):
        tbl_mod.execute_pdf_table_extractor(input_path=str(sample_pdf), page_numbers=1)  # type: ignore[arg-type]
    assert img_mod.build_parser().parse_args(["-i", "in.pdf", "-o", "out", "-f", "jpeg"]).format == "jpeg"


def test_cycle_362_nonnumeric_port_ancestor_junctions_and_imds_uri_guards(
    tmp_path: Path, monkeypatch
) -> None:
    """Verify nonnumeric-port secret scrubbing, ancestor NTFS junction blocks, and expanded IMDS/URI detection."""
    import os
    from types import SimpleNamespace
    import pypdf
    import pytest
    from pdf_document_utilities.tools import (
        _privacy as priv_mod,
        pdf_bookmark_toc_builder as toc_mod,
        pdf_metadata_scrubber as scrub_mod,
    )

    # 1. Privacy helper scrubs http.client nonnumeric-port credential leaks, X-Auth/CSRF tokens, and non-str inputs
    leaked = (
        "InvalidURL: nonnumeric port: 'docuser:pw123@203.0.113.9' | "
        "X-Auth-Token: tok_pdf1 | X-CSRF-Token: csrf_pdf2 | session_token=sess_pdf3"
    )
    scrubbed = priv_mod.sanitize_document_text(leaked)
    assert priv_mod.sanitize_document_text(scrubbed) == scrubbed
    for secret in ("docuser:pw123", "tok_pdf1", "csrf_pdf2", "sess_pdf3", "203.0.113.9"):
        assert secret not in scrubbed
    assert "[REDACTED-SECRET]@" in scrubbed
    assert priv_mod.sanitize_document_text(None) == ""  # type: ignore[arg-type]
    assert priv_mod.is_local_ip(None) is False  # type: ignore[arg-type]
    assert priv_mod.is_public_ip(None) is False  # type: ignore[arg-type]

    # 2. Ancestor NTFS junction traversal refused across validate_local_path, validate_output_dir, atomic_binary_write & bookmark CLI
    junc_dir = tmp_path / "junc_parent"
    junc_dir.mkdir()
    child_pdf = junc_dir / "doc.pdf"
    sample_writer = pypdf.PdfWriter()
    sample_writer.add_blank_page(width=200, height=200)
    with open(child_pdf, "wb") as fh:
        sample_writer.write(fh)

    orig_lstat = os.lstat

    def _fake_lstat(p: object):
        if Path(p) == junc_dir:
            return SimpleNamespace(st_mode=0, st_file_attributes=0x400, st_reparse_tag=0xA0000003)
        return orig_lstat(p)

    monkeypatch.setattr(os.path, "islink", lambda _p: False)
    monkeypatch.setattr(os, "lstat", _fake_lstat)
    assert priv_mod.has_symlink_or_reparse_ancestor(child_pdf) is True
    with pytest.raises(ValueError, match="symlink/reparse"):
        priv_mod.validate_local_path(str(child_pdf), must_exist=True)
    with pytest.raises(ValueError, match="symlink/reparse"):
        priv_mod.validate_output_dir(str(junc_dir / "out"))
    with pytest.raises(ValueError, match="symlink/reparse"):
        with priv_mod.atomic_binary_write(str(junc_dir / "nested" / "out.pdf")):
            pass
    assert toc_mod.main(["-i", str(child_pdf), "-o", str(tmp_path / "o.pdf"), "-b", str(junc_dir / "bm.json")]) == 1
    monkeypatch.undo()

    # 3. Cloud IMDS (Azure WireServer / Oracle IMDS / .local) and acrobat:/shell:/hcp:/ms-settings: URI risk classification
    assert scrub_mod._classify_uri_risk("http://168.63.129.16/machine?comp=goalstate") == "metadata_uri_ssrf"
    assert scrub_mod._classify_uri_risk("http://192.0.0.192/opc/v2/instance/") == "metadata_uri_ssrf"
    assert scrub_mod._classify_uri_risk("http://service.local/api") == "metadata_uri_ssrf"
    assert scrub_mod._classify_uri_risk("acrobat://open") == "dangerous_uri_scheme"
    assert scrub_mod._classify_uri_risk("ms-settings:windowsdefender") == "dangerous_uri_scheme"


def test_cycle_390_ipv6_zone_xsrf_symlink_and_split_range_validation(
    tmp_path: Path, monkeypatch, capsys
) -> None:
    """Verify bracketed/%zone IPv6 + XSRF scrubbing, S_ISLNK fallback, strict split ranges, and CLI output hygiene."""
    import os
    import stat
    from types import SimpleNamespace
    import pytest
    from pdf_document_utilities.tools import (
        _privacy as priv_mod,
        pdf_merge_splitter as split_mod,
        pdf_watermark_stamper as wm_mod,
    )

    # 1. Bracketed and zone-scoped IPv6 detection & idempotent redaction + XSRF/CSRF headers/flags
    assert priv_mod.is_local_ip("[fe80::1%eth0]") is True
    assert priv_mod.is_local_ip("[::1]") is True
    assert priv_mod.is_public_ip("[2001:db8::1%eth0]") is True
    assert priv_mod.is_public_ip("[fe80::1%eth0]") is False

    raw = (
        "peer=[2001:db8::1%eth0] bare=2001:db8::2%wlan0 mapped=::ffff:203.0.113.5%eth0 "
        "local=[fe80::1%eth0] hdr='X-XSRF-Token: xsrf_tok_1' --x-xsrf-token=xsrf_tok_2 csrftoken=csrf_tok_3"
    )
    cleaned = priv_mod.sanitize_document_text(raw)
    assert priv_mod.sanitize_document_text(cleaned) == cleaned
    for leaked in ("2001:db8::1", "2001:db8::2", "203.0.113.5", "xsrf_tok_1", "xsrf_tok_2", "csrf_tok_3", "[[REDACTED-IP]]", "%eth0 peer"):
        assert leaked not in cleaned
    assert "local=[fe80::1%eth0]" in cleaned
    assert "peer=[REDACTED-IP]" in cleaned
    assert "bare=[REDACTED-IP]" in cleaned
    assert "mapped=[REDACTED-IP]" in cleaned

    # 2. POSIX stat.S_ISLNK fallback even if os.path.islink is bypassed
    sample = tmp_path / "sample.pdf"
    _create_dummy_pdf(str(sample), pages=2)
    monkeypatch.setattr(os.path, "islink", lambda _p: False)
    monkeypatch.setattr(os, "lstat", lambda _p: SimpleNamespace(st_mode=stat.S_IFLNK, st_file_attributes=0))
    assert priv_mod.is_symlink_or_reparse(sample) is True
    monkeypatch.undo()

    # 3. pdf_merge_splitter rejects non-positive/empty/out-of-bounds split ranges before creating 0-page PDFs
    out_split = tmp_path / "split_out.pdf"
    for bad_range in ("0", "-2", "1--3", "abc", "   ", "99-100"):
        with pytest.raises(ValueError):
            split_mod.execute_pdf_merge_splitter(
                mode="split", input_files=[str(sample)], output_path=str(out_split), page_ranges=bad_range
            )
    with pytest.raises(ValueError, match="page_ranges"):
        split_mod.execute_pdf_merge_splitter(
            mode="split", input_files=[str(sample)], output_path=str(out_split), page_ranges=123  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="Unknown mode"):
        split_mod.execute_pdf_merge_splitter(
            mode="bad", input_files=[str(sample)], output_path=str(out_split)
        )
    ok_res = split_mod.execute_pdf_merge_splitter(
        mode="split", input_files=[str(sample)], output_path=str(out_split), page_ranges="1-999"
    )
    assert ok_res["pages_written"] == 2

    # 4. Watermark CLI sanitizes printed stdout telemetry
    wm_out = tmp_path / "wm_cli.pdf"
    rc = wm_mod.main(["-i", str(sample), "-o", str(wm_out), "-t", "203.0.113.77 Bearer secret_wm_99"])
    assert rc == 0
    captured = capsys.readouterr().out
    assert "203.0.113.77" not in captured
    assert "secret_wm_99" not in captured
    assert "[REDACTED-IP]" in captured


def test_cycle_414_apikey_toctou_atomic_write_reorder_page_guard_bookmark_cap_and_wm_dict(
    tmp_path: Path, monkeypatch
) -> None:
    """Verify ApiKey/Api-Key scrubbing, fail-closed ancestor + pre-replace TOCTOU, page_order guards, 10 MiB bookmarks read cap, and sanitized watermark return dict."""
    import pytest
    from pdf_document_utilities.tools import (
        _privacy as priv_mod,
        pdf_bookmark_toc_builder as bm_mod,
        pdf_page_reorder_rotator as rot_mod,
        pdf_watermark_stamper as wm_mod,
    )

    # 1. ApiKey / Api-Key scrubbing + idempotence + --api-key separation
    sample = (
        "Authorization: ApiKey Secret~Key_987654 "
        "Proxy-Authorization: Api-Key Proxy~Secret_1234 "
        "standalone ApiKey standAlone~Key12345 "
        "--api-key cliSecret99 "
        "token=ApiKey [REDACTED-SECRET]"
    )
    once = priv_mod.sanitize_document_text(sample)
    assert once == priv_mod.sanitize_document_text(once)
    for leak in ("Secret~Key_987654", "Proxy~Secret_1234", "standAlone~Key12345", "cliSecret99"):
        assert leak not in once

    # 2. Fail-closed ancestor guard & pre-os.replace TOCTOU check in atomic_binary_write
    assert priv_mod.has_symlink_or_reparse_ancestor(None) is True
    assert priv_mod.has_symlink_or_reparse_ancestor("bad\x00path") is True
    out_file = tmp_path / "toctou.pdf"
    calls = {"n": 0}
    real_has_anc = priv_mod.has_symlink_or_reparse_ancestor

    def _toctou_anc(p):
        calls["n"] += 1
        if str(p).endswith("toctou.pdf") and calls["n"] >= 3:
            return True
        return real_has_anc(p)

    with monkeypatch.context() as mp:
        mp.setattr(priv_mod, "has_symlink_or_reparse_ancestor", _toctou_anc)
        with pytest.raises(ValueError, match="symlink/reparse"):
            priv_mod.atomic_write_text(str(out_file), "hello")

    # 3. pdf_page_reorder_rotator rejects scalar str/int page_order cleanly
    sample_pdf = tmp_path / "src.pdf"
    _create_dummy_pdf(str(sample_pdf), pages=2)
    rot_out = tmp_path / "rot_out.pdf"
    with pytest.raises(ValueError, match="page_order"):
        rot_mod.execute_pdf_page_reorder_rotator(
            input_path=str(sample_pdf), output_path=str(rot_out), page_order="12"  # type: ignore[arg-type]
        )
    with pytest.raises(ValueError, match="page_order"):
        rot_mod.execute_pdf_page_reorder_rotator(
            input_path=str(sample_pdf), output_path=str(rot_out), page_order=1  # type: ignore[arg-type]
        )

    # 4. Bookmarks JSON CLI enforces bounded 10 MiB read cap against TOCTOU file growth
    bm_json = tmp_path / "bookmarks.json"
    bm_json.write_text('[{"title": "Intro", "page": 1}]', encoding="utf-8")
    real_open = open

    class _OversizedJson:
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def read(self, n=-1): return b"[" * (10 * 1024 * 1024 + 1)

    with monkeypatch.context() as mp:
        mp.setattr("builtins.open", lambda *a, **k: _OversizedJson() if str(a[0]) == str(bm_json) else real_open(*a, **k))
        assert bm_mod.main(["-i", str(sample_pdf), "-o", str(rot_out), "-b", str(bm_json)]) == 1

    # 5. Watermark stamper sanitizes watermark_text inside the returned metadata dict too
    wm_out = tmp_path / "wm_dict.pdf"
    wm_res = wm_mod.execute_pdf_watermark_stamper(
        input_path=str(sample_pdf), output_path=str(wm_out), watermark_text="203.0.113.88 ApiKey Secret~Wm1"
    )
    assert "203.0.113.88" not in wm_res["watermark_text"]
    assert "Secret~Wm1" not in wm_res["watermark_text"]
    assert "[REDACTED-IP]" in wm_res["watermark_text"]


def test_cycle_438_hyphen_prose_cli_flags_fail_closed_toctou_and_bookmark_safe_reads(tmp_path: Path, monkeypatch) -> None:
    """Verify hyphenated prose preservation, single/double CLI flag scrubbing, fail-closed lstat, dual lstat/fstat S_ISREG, and safe bookmarks JSON loading."""
    import os
    import stat
    from types import SimpleNamespace
    import pytest
    from pdf_document_utilities.tools import (
        _privacy as priv_mod,
        pdf_bookmark_toc_builder as bm_mod,
    )

    sample = (
        "prose: non-bearer header, non-basic item, non-token value, non-api-key header, non-secret value | "
        "-api-key cliTok1 -token=cliTok2 --secret cliTok3 token=ApiKey Secret~Auth99"
    )
    once = priv_mod.sanitize_document_text(sample)
    assert once == priv_mod.sanitize_document_text(once)
    for kept in ("non-bearer header", "non-basic item", "non-token value", "non-api-key header", "non-secret value", "token=ApiKey [REDACTED-SECRET]"):
        assert kept in once
    for leak in ("cliTok1", "cliTok2", "cliTok3", "Secret~Auth99"):
        assert leak not in once

    assert priv_mod.is_symlink_or_reparse(None) is True
    assert priv_mod.is_symlink_or_reparse("   ") is True
    assert priv_mod.is_symlink_or_reparse("bad\x00path") is True
    assert priv_mod.is_symlink_or_reparse(tmp_path / "missing_doc.pdf") is False

    sample_pdf = tmp_path / "doc.pdf"
    _create_dummy_pdf(str(sample_pdf), pages=1)
    bm_json = tmp_path / "bookmarks.json"
    bm_json.write_text('[{"title": "Sec 1", "page": 1}]', encoding="utf-8")

    with monkeypatch.context() as mp:
        mp.setattr(os, "lstat", lambda _p: (_ for _ in ()).throw(PermissionError("denied")))
        assert priv_mod.is_symlink_or_reparse(sample_pdf) is True

    fifo_stub = SimpleNamespace(st_mode=stat.S_IFIFO | 0o600, st_file_attributes=0, st_ino=10, st_dev=1, st_size=32)
    reg_stub = SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_file_attributes=0, st_ino=20, st_dev=1, st_size=32)

    with monkeypatch.context() as mp:
        mp.setattr(os.path, "islink", lambda _p: False)
        mp.setattr(priv_mod, "is_symlink_or_reparse", lambda _p: False)
        mp.setattr(priv_mod, "has_symlink_or_reparse_ancestor", lambda _p: False)
        mp.setattr(os, "lstat", lambda _p: fifo_stub)
        with pytest.raises(ValueError, match="non-regular"):
            priv_mod.validate_local_path(str(sample_pdf), must_exist=True)
        with pytest.raises(ValueError, match="non-regular"):
            priv_mod.read_safe_bytes_file(str(bm_json))

    with monkeypatch.context() as mp:
        mp.setattr(os.path, "islink", lambda _p: False)
        mp.setattr(priv_mod, "is_symlink_or_reparse", lambda _p: False)
        mp.setattr(priv_mod, "has_symlink_or_reparse_ancestor", lambda _p: False)
        mp.setattr(os, "lstat", lambda _p: reg_stub)
        mp.setattr(os, "fstat", lambda _fd: SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_ino=999, st_dev=1, st_size=32))
        with pytest.raises(ValueError, match="concurrently"):
            priv_mod.read_safe_bytes_file(str(bm_json))
        assert bm_mod.main(["-i", str(sample_pdf), "-o", str(tmp_path / "out.pdf"), "-b", str(bm_json)]) == 1


def test_cycle_448_inline_bookmarks_json_winerror123_and_hyphen_bearer_nodeids(tmp_path: Path, monkeypatch) -> None:
    """Verify inline JSON --bookmarks-json bypasses Windows WinError 123 lstat checks and hyphenated Bearer token IDs redact safely."""
    import pypdf
    from pdf_document_utilities.tools import (
        _privacy as priv_mod,
        pdf_bookmark_toc_builder as bm_mod,
    )

    sample_pdf = tmp_path / "inline_src.pdf"
    out_pdf = tmp_path / "inline_out.pdf"
    _create_dummy_pdf(str(sample_pdf), pages=2)

    inline_json = '[{"title": "Chapter 1", "page": 1, "children": [{"title": "Section 1.1", "page": 2}]}]'
    rc = bm_mod.main(["-i", str(sample_pdf), "-o", str(out_pdf), "-b", inline_json])
    assert rc == 0
    reader = pypdf.PdfReader(str(out_pdf))
    try:
        assert len(reader.outline) >= 1
    finally:
        priv_mod.close_pdf_reader(reader)

    # Symlink refusal still holds for actual file path arguments
    bm_path = tmp_path / "bm.json"
    bm_path.write_text(inline_json, encoding="utf-8")
    with monkeypatch.context() as mp:
        mp.setattr(bm_mod, "is_symlink_or_reparse", lambda _p: True)
        assert bm_mod.main(["-i", str(sample_pdf), "-o", str(tmp_path / "blk.pdf"), "-b", str(bm_path)]) == 1

    # Hyphenated Bearer token IDs redact while prose compound words stay clean
    raw = "non-bearer header; non-bearer check-up; node[foo-Bearer tokNode88] [203.0.113.55-Bearer tokSecret77]"
    scrubbed = priv_mod.sanitize_document_text(raw)
    assert priv_mod.sanitize_document_text(scrubbed) == scrubbed
    assert "non-bearer header" in scrubbed
    assert "non-bearer check-up" in scrubbed
    assert "tokNode88" not in scrubbed
    assert "tokSecret77" not in scrubbed
    assert "203.0.113.55" not in scrubbed
    assert "node[foo-Bearer [REDACTED-SECRET]]" in scrubbed
    assert "[[REDACTED-IP]-Bearer [REDACTED-SECRET]]" in scrubbed


def test_cycle_463_hyphen_prose_kv_ms_cxh_uri_and_form_field_actions(tmp_path: Path, monkeypatch) -> None:
    """Verify hyphenated prose & non-secret KV guards, ms-cxh/powershell/jscript URI blocking, hierarchical AcroForm /Kids scrubbing, and form field /A detection."""
    import pypdf
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject, TextStringObject
    from pdf_document_utilities.tools import (
        _privacy as priv_mod,
        pdf_form_field_inspector as form_mod,
        pdf_metadata_scrubber as scrub_mod,
    )

    sample = (
        "notes: non-bearer check-up, basic check-up complete, token pre-flight passed, "
        "apikey rotation schedule, api-key read-only mode, non-secret=keepme, non-token=safe | "
        "real node[foo-Bearer tokNode88] Basic Secret-Auth99 Api-Key ab_cd12 secret=topSecret12"
    )
    once = priv_mod.sanitize_document_text(sample)
    assert once == priv_mod.sanitize_document_text(once)
    for kept in (
        "non-bearer check-up",
        "basic check-up complete",
        "token pre-flight passed",
        "apikey rotation schedule",
        "api-key read-only mode",
        "non-secret=keepme",
        "non-token=safe",
    ):
        assert kept in once
    for secret in ("tokNode88", "Secret-Auth99", "ab_cd12", "topSecret12"):
        assert secret not in once

    for uri in ("ms-cxh:test", "ms-cxh-full:flow", "powershell:whoami", "jscript:alert(1)"):
        assert scrub_mod._classify_uri_risk(uri) == "dangerous_uri_scheme"

    # Build real PDF with nested AcroForm /Fields -> /Kids holding both /AA and /A (/S /Launch) triggers
    src_pdf = tmp_path / "nested_form.pdf"
    out_pdf = tmp_path / "nested_form_scrubbed.pdf"
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=200, height=200)
    kid_dict = DictionaryObject({
        NameObject("/FT"): NameObject("/Btn"),
        NameObject("/T"): TextStringObject("SubmitBtn"),
        NameObject("/AA"): DictionaryObject({NameObject("/E"): DictionaryObject({NameObject("/S"): NameObject("/JavaScript"), NameObject("/JS"): TextStringObject("app.alert(1)")})}),
        NameObject("/A"): DictionaryObject({NameObject("/S"): NameObject("/Launch"), NameObject("/F"): TextStringObject("calc.exe")}),
    })
    kid_ref = writer._add_object(kid_dict)
    parent_dict = DictionaryObject({
        NameObject("/T"): TextStringObject("OuterGroup"),
        NameObject("/Kids"): ArrayObject([kid_ref]),
    })
    parent_ref = writer._add_object(parent_dict)
    writer._root_object[NameObject("/AcroForm")] = writer._add_object(
        DictionaryObject({NameObject("/Fields"): ArrayObject([parent_ref])})
    )
    with open(src_pdf, "wb") as f:
        writer.write(f)

    pre_res = scrub_mod.execute_pdf_metadata_scrubber(
        input_path=str(src_pdf),
        inspect_only=True,
    )
    assert {"additional_action", "javascript_action", "launch_action"} <= set(pre_res["security_indicators"])

    scrub_res = scrub_mod.execute_pdf_metadata_scrubber(
        input_path=str(src_pdf),
        output_path=str(out_pdf),
        inspect_only=False,
        strip_active_actions=True,
    )
    assert scrub_res["status"] == "success"
    post_res = scrub_mod.execute_pdf_metadata_scrubber(
        input_path=str(out_pdf),
        inspect_only=True,
    )
    assert post_res["security_indicators"] == []

    dummy_pdf = tmp_path / "dummy_fields.pdf"
    _create_dummy_pdf(str(dummy_pdf), pages=1)
    with monkeypatch.context() as mp:
        mp.setattr(
            pypdf.PdfReader,
            "get_fields",
            lambda _self: {
                "SafeText": {"/FT": "/Tx", "/V": "hello", "/DV": "", "/Ff": 0},
                "ActionBtn": {"/FT": "/Btn", "/V": "", "/DV": "", "/Ff": 0, "/A": {"/S": "/URI", "/URI": "https://example.com"}},
            },
        )
        form_res = form_mod.execute_pdf_form_field_inspector(str(dummy_pdf))
        assert form_res["action_fields"] == ["ActionBtn"]
        assert any(f["name"] == "ActionBtn" and f["has_action"] is True for f in form_res["fields"])
        assert any(f["name"] == "SafeText" and f["has_action"] is False for f in form_res["fields"])


def test_cycle_484_hyphen_kv_compound_deep_acroform_kids_scrub_and_suspicious_fields(tmp_path: Path, monkeypatch) -> None:
    """Verify non-secret=keepme preservation, depth-7 AcroForm /Kids /JS scrub, and suspicious_action_fields triage."""
    import pypdf
    from pdf_document_utilities.tools._privacy import sanitize_document_text
    from pdf_document_utilities.tools import pdf_form_field_inspector as form_mod
    from pdf_document_utilities.tools import pdf_metadata_scrubber as scrub_mod

    sample = (
        "non-secret=keepme non-token=safe non-password=keep non-auth=keep "
        "basic check-up complete token pre-flight passed api-key read-only mode "
        "node[foo-Bearer tokNode88] Basic Secret-Auth99 Api-Key ab_cd12 "
        "app-token=\"HyphenTok88\" helper-203.0.113.77-token=secretVal99.cmd secret=RealPass12"
    )
    cleaned = sanitize_document_text(sample)
    assert sanitize_document_text(cleaned) == cleaned
    for kept in (
        "non-secret=keepme",
        "non-token=safe",
        "non-password=keep",
        "non-auth=keep",
        "basic check-up complete",
        "token pre-flight passed",
        "api-key read-only mode",
    ):
        assert kept in cleaned
    for leak in ("tokNode88", "Secret-Auth99", "ab_cd12", "HyphenTok88", "secretVal99", "RealPass12", "203.0.113.77"):
        assert leak not in cleaned
    assert "node[foo-Bearer [REDACTED-SECRET]]" in cleaned
    assert 'app-token="[REDACTED-SECRET]"' in cleaned
    assert "helper-[REDACTED-IP]-token=[REDACTED-SECRET]" in cleaned
    assert "secret=[REDACTED-SECRET]" in cleaned

    # Nested 7-level AcroForm /Fields -> /Kids chain containing /JavaScript and /Launch actions
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=200, height=200)
    leaf = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/T"): pypdf.generic.create_string_object("DeepLeaf"),
        pypdf.generic.NameObject("/FT"): pypdf.generic.NameObject("/Btn"),
        pypdf.generic.NameObject("/JS"): pypdf.generic.create_string_object("app.alert(1)"),
        pypdf.generic.NameObject("/A"): pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/Launch"),
            pypdf.generic.NameObject("/F"): pypdf.generic.create_string_object("cmd.exe"),
        }),
    })
    node: pypdf.generic.DictionaryObject = leaf
    for depth_i in range(6):
        node = pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/T"): pypdf.generic.create_string_object(f"Node{depth_i}"),
            pypdf.generic.NameObject("/Kids"): pypdf.generic.ArrayObject([node]),
        })
    writer._root_object[pypdf.generic.NameObject("/AcroForm")] = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Fields"): pypdf.generic.ArrayObject([node]),
    })
    deep_pdf = tmp_path / "deep_acro.pdf"
    clean_pdf = tmp_path / "clean_acro.pdf"
    with open(deep_pdf, "wb") as f:
        writer.write(f)

    pre = scrub_mod.execute_pdf_metadata_scrubber(str(deep_pdf), inspect_only=True)
    assert {"javascript_action", "launch_action"} <= set(pre["security_indicators"])
    scrub_mod.execute_pdf_metadata_scrubber(str(deep_pdf), str(clean_pdf), inspect_only=False, strip_active_actions=True)
    post = scrub_mod.execute_pdf_metadata_scrubber(str(clean_pdf), inspect_only=True)
    assert post["security_indicators"] == []

    with monkeypatch.context() as mp:
        mp.setattr(
            pypdf.PdfReader,
            "get_fields",
            lambda _self: {
                "SafeURI": {"/FT": "/Btn", "/V": "", "/A": {"/S": "/URI", "/URI": "https://example.com"}},
                "JsTrigger": {"/FT": "/Btn", "/V": "", "/A": {"/S": "/JavaScript", "/JS": "app.alert(1)"}},
            },
        )
        form_out = form_mod.execute_pdf_form_field_inspector(str(clean_pdf))
        assert form_out["suspicious_action_fields"] == ["JsTrigger"]
        js_entry = next(f for f in form_out["fields"] if f["name"] == "JsTrigger")
        assert js_entry["action_subtype"] == "/JavaScript"
        assert js_entry["suspicious_action"] is True


def test_cycle_490_direct_dict_acroform_scrub_without_self_collision_and_page_js(tmp_path: Path, monkeypatch) -> None:
    """Verify inline DictionaryObject /Fields -> /Kids never self-collide in seen set and page/annot direct /JS gets scrubbed."""
    import pypdf
    from pdf_document_utilities.tools import pdf_metadata_scrubber as scrub_mod

    # Direct inline DictionaryObject tree in writer._root_object during scrub
    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=200, height=200)
    direct_leaf = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/FT"): pypdf.generic.NameObject("/Btn"),
        pypdf.generic.NameObject("/T"): pypdf.generic.create_string_object("DirectLeaf"),
        pypdf.generic.NameObject("/JS"): pypdf.generic.create_string_object("app.alert('direct')"),
        pypdf.generic.NameObject("/AA"): pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/E"): pypdf.generic.DictionaryObject({
                pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/Launch"),
            })
        }),
    })
    direct_group = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/T"): pypdf.generic.create_string_object("DirectGroup"),
        pypdf.generic.NameObject("/Kids"): pypdf.generic.ArrayObject([direct_leaf]),
    })

    class _WriterStub(pypdf.PdfWriter):
        def clone_document_from_reader(self, rdr, *a, **kw):
            out = super().clone_document_from_reader(rdr, *a, **kw)
            self._root_object[pypdf.generic.NameObject("/AcroForm")] = pypdf.generic.DictionaryObject({
                pypdf.generic.NameObject("/Fields"): pypdf.generic.ArrayObject([direct_group]),
            })
            return out

    # Also test page & widget direct /JS stripping end-to-end
    src_writer = pypdf.PdfWriter()
    page = src_writer.add_blank_page(width=200, height=200)
    page[pypdf.generic.NameObject("/JS")] = pypdf.generic.create_string_object("app.alert('page_js')")
    widget_annot = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Widget"),
        pypdf.generic.NameObject("/JS"): pypdf.generic.create_string_object("app.alert('widget_js')"),
    })
    page[pypdf.generic.NameObject("/Annots")] = pypdf.generic.ArrayObject([src_writer._add_object(widget_annot)])
    dirty_pdf = tmp_path / "page_widget_js.pdf"
    clean_pdf = tmp_path / "clean_widget_js.pdf"
    with open(dirty_pdf, "wb") as fh:
        src_writer.write(fh)

    pre = scrub_mod.execute_pdf_metadata_scrubber(str(dirty_pdf), inspect_only=True)
    assert "javascript_action" in pre["security_indicators"]

    with monkeypatch.context() as mp:
        mp.setattr(pypdf, "PdfWriter", _WriterStub)
        scrub_mod.execute_pdf_metadata_scrubber(str(dirty_pdf), str(clean_pdf), inspect_only=False, strip_active_actions=True)

    post = scrub_mod.execute_pdf_metadata_scrubber(str(clean_pdf), inspect_only=True)
    assert post["security_indicators"] == []
    assert "/JS" not in direct_leaf
    assert "/AA" not in direct_leaf


def test_cycle_508_query_amp_indirect_annots_form_uri_text_email_filter_and_pipe_cells(
    tmp_path: Path, monkeypatch
) -> None:
    """Verify query-& preservation, indirect /Annots stripping, unsafe AcroForm /URI triage, package-version email filtering, and empty-cell PDF table parsing."""
    import pypdf
    from pdf_document_utilities.tools import (
        _privacy as priv_mod,
        pdf_form_field_inspector as form_mod,
        pdf_metadata_scrubber as scrub_mod,
        pdf_table_extractor as tbl_mod,
        pdf_text_extractor as txt_mod,
    )

    # 1. URL query parameter preservation after redacted secret
    raw_url = "GET https://api.example.com/pdf?token=SecPdf99&next=ok&api_key=Abc~123&page=2 from 203.0.113.88"
    cleaned = priv_mod.sanitize_document_text(raw_url)
    assert cleaned == priv_mod.sanitize_document_text(cleaned)
    assert "SecPdf99" not in cleaned and "Abc~123" not in cleaned and "203.0.113.88" not in cleaned
    assert "token=[REDACTED-SECRET]&next=ok&api_key=[REDACTED-SECRET]&page=2" in cleaned

    # 2. Indirect /Annots ArrayObject reference on a page must be dereferenced & stripped
    writer = pypdf.PdfWriter()
    page = writer.add_blank_page(width=200, height=200)
    bad_link = pypdf.generic.DictionaryObject({
        pypdf.generic.NameObject("/Type"): pypdf.generic.NameObject("/Annot"),
        pypdf.generic.NameObject("/Subtype"): pypdf.generic.NameObject("/Link"),
        pypdf.generic.NameObject("/A"): pypdf.generic.DictionaryObject({
            pypdf.generic.NameObject("/S"): pypdf.generic.NameObject("/URI"),
            pypdf.generic.NameObject("/URI"): pypdf.generic.create_string_object("http://169.254.169.254/latest/meta-data"),
        }),
    })
    annots_ref = writer._add_object(pypdf.generic.ArrayObject([writer._add_object(bad_link)]))
    page[pypdf.generic.NameObject("/Annots")] = annots_ref
    indirect_pdf = tmp_path / "indirect_annots.pdf"
    clean_indirect_pdf = tmp_path / "indirect_clean.pdf"
    with open(indirect_pdf, "wb") as fh:
        writer.write(fh)

    pre = scrub_mod.execute_pdf_metadata_scrubber(str(indirect_pdf), inspect_only=True)
    assert "metadata_uri_ssrf" in pre["security_indicators"]
    scrub_mod.execute_pdf_metadata_scrubber(str(indirect_pdf), str(clean_indirect_pdf), inspect_only=False)
    post = scrub_mod.execute_pdf_metadata_scrubber(str(clean_indirect_pdf), inspect_only=True)
    assert post["security_indicators"] == []

    # 3. AcroForm field inspector flags unsafe /URI schemes, IMDS links & chained /Next triggers
    with monkeypatch.context() as mp:
        mp.setattr(
            pypdf.PdfReader,
            "get_fields",
            lambda _self: {
                "SafeURI": {"/FT": "/Btn", "/V": "", "/A": {"/S": "/URI", "/URI": "https://example.com"}},
                "ImdsBtn": {"/FT": "/Btn", "/V": "", "/A": {"/S": "/URI", "/URI": "http://169.254.169.254/latest"}},
                "MsdtBtn": {"/FT": "/Btn", "/V": "", "/A": {"/S": "/URI", "/URI": "ms-msdt:/id PCWDiagnostic"}},
            },
        )
        form_res = form_mod.execute_pdf_form_field_inspector(str(clean_indirect_pdf))
        assert form_res["suspicious_action_fields"] == ["ImdsBtn", "MsdtBtn"]

    # 4. pdf_text_extractor ignores react@18.2.0 / font@2x.woff2 false-positive emails
    class _FakePage:
        def extract_text(self) -> str:
            return "Packages: react@18.2.0 icon@2x.woff2 | Contact: lead@example.com"

    with monkeypatch.context() as mp:
        mp.setattr(pypdf.PdfReader, "pages", property(lambda _self: [_FakePage()]))
        txt_res = txt_mod.execute_pdf_text_extractor(str(clean_indirect_pdf))
        assert txt_res["extracted_emails"] == ["lead@example.com"]

    # 5. pdf_table_extractor preserves empty middle cells in pipe tables and writes empty CSV on 0 tables
    tables = tbl_mod._extract_tables_from_text("| Name | Note | City |\n| Ali |  | Cairo |")
    assert tables == [[["Name", "Note", "City"], ["Ali", "", "Cairo"]]]
    empty_csv = tmp_path / "no_tables.csv"
    tbl_res = tbl_mod.execute_pdf_table_extractor(str(clean_indirect_pdf), output_path=str(empty_csv), excel_bom=True)
    assert tbl_res["tables_detected"] == 0 and empty_csv.is_file()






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
                "file C:\\Users\\nuns\\notes.txt contact lead@acme.test local 192.168.1.1"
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
        r"local=::1/127.0.0.1 token=github_pat_1234567890abcdef path=C:\Users\nuns\doc C:\Users\Public\ok"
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


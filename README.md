# PDF Document Utilities

[![Python 3.9+](https://img.shields.io/badge/Python-3.9%2B-3776ab)](https://www.python.org/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Portfolio Hub](https://img.shields.io/badge/Portfolio-pdf--document--utilities-0ea5e9)](https://abdelrahmanabuzed-onepice.github.io/#pdf-document-utilities)

An offline, stream-oriented Python suite for PDF document restructuring, full-document metadata/trigger scrubbing, layout-preserving text & CSV table extraction, watermarking, AES-128/256 encryption, bookmark outlines, image extraction/transcoding, and AcroForm field inspection.

## Architecture

```text
[ Input PDF Files ]
  │   ├── Encrypted / Password Protected Documents
  │   ├── Multi-Page Reports & Forms (Bookmarks + AcroForm preserved)
  │   └── Interactive AcroForm Fillable Files
  ▼
[ Document Operations Engine ]
  │   ├── Merge & Page Range Splitter
  │   ├── Full-Document Metadata Sanitization & Active Trigger Scrubber
  │   ├── Layout Text & Word/Arabic Metric Extractor (with --no-redact opt-out)
  │   ├── Watermark Injection (Overlay/Underlay, --font-size, --rotation)
  │   ├── Arbitrary Page Reordering & Orthogonal Rotation (strict bounds check)
  │   ├── Tabular Layout Detection & CSV Exporter (with --no-redact opt-out)
  │   ├── Cryptographic Encryption / Decryption (AES-256 / AES-128 / RC4-128)
  │   ├── Hierarchical Bookmark & Table of Contents Builder
  │   ├── Embedded Image Extractor & Format Transcoder (Pillow PNG/JPEG)
  │   └── AcroForm & Signature Field Inspector
  ▼
[ Output Artifacts ]
  ├── Sanitized Production PDFs (preserving Outlines & AcroForm)
  ├── Structured CSV Tables & JSON Text Dumps
  └── Extracted Embedded Raster Assets (format-matched via Pillow)
```

## Tool Inventory

| Tool | Module | Subcommand | Description |
|---|---|---|---|
| Merge & Splitter | `pdf_merge_splitter.py` | `merge-split` | Combines multiple PDF streams and extracts arbitrary page ranges |
| Metadata Scrubber | `pdf_metadata_scrubber.py` | `scrub-metadata` | Scans all pages/objects (including XMP & AcroForm triggers), purges `/Info` metadata & active actions cleanly |
| Text Extractor | `pdf_text_extractor.py` | `extract-text` | Extracts text using `extraction_mode="layout"` with Arabic metrics & optional `--no-redact` |
| Watermark Stamper | `pdf_watermark_stamper.py` | `watermark` | Stamps Latin-1 vector watermarks (`--font-size`, `--rotation`, `--underlay`) while preserving bookmarks & forms; warns on non-Latin-1 Type1 fallback |
| Page Reorder & Rotator | `pdf_page_reorder_rotator.py` | `reorder-rotate` | Reorders page sequences with strict bounds errors and applies 90/180/270 degree rotations |
| Table Extractor | `pdf_table_extractor.py` | `extract-table` | Uses `extraction_mode="layout"` to detect aligned tables and exports CSV (`--excel-bom`, `--no-redact`) |
| Encryption Manager | `pdf_encryption_manager.py` | `encryption` | Secures documents with AES-256/AES-128/RC4-128 passwords while preserving bookmarks & AcroForm |
| TOC & Bookmark Builder | `pdf_bookmark_toc_builder.py` | `toc-builder` | Injects nested outline bookmarks with strict page-bounds validation |
| Image Rasterizer | `pdf_image_rasterizer.py` | `extract-images` | Extracts embedded raster images and transcodes mismatched streams via Pillow to match `--format` |
| Form Field Inspector | `pdf_form_field_inspector.py` | `inspect-fields` | Inspects interactive AcroForm widgets, values, actions, and signatures |

> [!NOTE]
> `pdf_watermark_stamper` renders standard PDF Type1 Helvetica vector stamps (`latin-1`); passing Arabic/CJK characters succeeds cleanly with an explicit non-Latin fallback warning in the result summary.

## Quickstart

### Installation

```bash
git clone https://github.com/abdelrahmanabuzed-onepice/pdf-document-utilities.git
cd pdf-document-utilities
pip install -r requirements.txt
pip install -e .
```

### Usage Examples

```bash
# Check CLI version and help
pdf-tools-cli --version
pdf-tools-cli --help

# Merge multiple documents into a single PDF
pdf-tools-cli merge-split --mode merge --inputs part1.pdf part2.pdf --output combined.pdf

# Scrub metadata and active JS/XFA triggers across all pages
pdf-tools-cli scrub-metadata --input contract.pdf --output contract_sanitized.pdf

# Extract layout-preserving text (add --no-redact to disable privacy masking)
pdf-tools-cli extract-text --input report.pdf --output report.txt --no-redact

# Encrypt a document with AES-256 while keeping bookmarks and forms intact
pdf-tools-cli encryption --mode encrypt --input report.pdf --output secure.pdf --password SecretKey123
```

Or execute individual tool scripts directly without installing:

```bash
python src/pdf_document_utilities/tools/pdf_watermark_stamper.py --input doc.pdf --output watermarked.pdf --text "INTERNAL ONLY"
```

## Testing

```bash
python -m pytest -W error -q
```

## What Was Fixed (v1.1.0)

- **Document Structure Preservation (`clone_document_from_reader`)**: Updated `pdf_encryption_manager`, `pdf_watermark_stamper`, `pdf_bookmark_toc_builder`, and `pdf_metadata_scrubber` to clone the document root cleanly—preserving `/Outlines` bookmarks and `/AcroForm` fields (making `/AcroForm` action scrubbing effective instead of unreachable) and clearing cloned `/Info` entries during metadata scrubbing.
- **Full-Document Auditing (No Truncation)**: Removed `[:50]` array truncation and `[:25]` page truncation in `pdf_metadata_scrubber.py` so XMP leaks and dangerous actions beyond page 25 are always detected.
- **Regex Word-Boundary & Line-Ending Fixes (`_privacy.py`, `pdf_metadata_scrubber.py`)**: Added `\s` boundary to `_WIN_USER_PATH_RE` / `_WIN_PATH_PATTERN` so sentences following `C:\Users\<user>` are never eaten, fixed `\r\r\n` duplication in `atomic_write_text()`, and added `--no-redact` CLI opt-outs on text/table extraction.
- **Layout Extraction, Image Transcoding & Bounds**: Enabled `pypdf` `extraction_mode="layout"` for text & tables, added Pillow image transcoding matching `--format` extensions, raised explicit `ValueError` on out-of-range page numbers in `reorder-rotate` & `toc-builder`, surfaced non-Latin Type1 watermark warnings, and added `--font-size` / `--rotation` / `--version`.
- **Packaging, Imports & Licensing**: Declared `cryptography>=41.0.0` & `Pillow>=9.5.0`, restored full 21-line MIT `LICENSE`, bumped `setuptools>=64.0` + `setup.py`, added `sys.path` bootstrap on standalone tools + PEP 562 lazy `tools/__init__.py` (eliminating `runpy` warnings).

## Author & Bilingual Summary (نبذة عربية)

Abdelrahman Abouzed — [GitHub `@abdelrahmanabuzed-onepice`](https://github.com/abdelrahmanabuzed-onepice) • [Portfolio Hub (`#pdf-document-utilities`)](https://abdelrahmanabuzed-onepice.github.io/#pdf-document-utilities) • [everyday-dev-tools](https://github.com/abdelrahmanabuzed-onepice/everyday-dev-tools) • [100 Python Automation Arsenal](https://github.com/abdelrahmanabuzed-onepice/100-python-automation-arsenal).

**بالعربية:** أدوات معالجة وفحص ملفات PDF أوفلاين (استخراج النصوص والجداول مع الحفاظ على التخطيط والإشارات المرجعية والنماذج، مسح البيانات الوصفية، وكشف السكربتات والأفعال التلقائية الخطرة) مع تعقيم المعلومات الحساسة.

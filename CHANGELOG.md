# Changelog

All notable changes to `pdf-document-utilities` are documented in this file.

## [1.1.0] - 2026-12-20

### Fixed
- **Catalog, Outline & AcroForm Preservation**: Switched `pdf_encryption_manager`, `pdf_watermark_stamper`, `pdf_bookmark_toc_builder`, and `pdf_metadata_scrubber` to `clone_document_from_reader(reader)`, preserving `/Outlines` bookmarks and `/AcroForm` fields while clearing `/Info` metadata cleanly during scrubs.
- **Unbounded Trigger & XMP Scanning (`pdf_metadata_scrubber.py`)**: Removed `[:50]` array and `[:25]` page truncation limits so pages beyond page 25 and nested arrays are audited completely.
- **Path Regex & Line-Ending Fixes (`_privacy.py`)**: Bounded `_WIN_USER_PATH_RE` and `_WIN_PATH_PATTERN` at whitespace (`\s`) so prose after `C:\Users\<user>` is preserved, normalized CRLF prior to `os.linesep` expansion in `atomic_write_text()` (eliminating `\r\r\n`), and added `--no-redact` to text/table extractors.
- **Layout Mode, Pillow Transcoding & Strict Bounds**: Enabled `extraction_mode="layout"` in `pdf_text_extractor` and `pdf_table_extractor`, transcoded extracted raster streams with `Pillow` to match requested `--format`, validated out-of-range page numbers in `pdf_page_reorder_rotator` and `pdf_bookmark_toc_builder`, added watermark `--font-size`/`--rotation` flags and non-Latin Type1 warning.
- **Packaging, Imports & Licensing**: Declared `cryptography>=41.0.0` and `Pillow>=9.5.0`, restored full 21-line MIT `LICENSE`, bumped `setuptools>=64.0` + `setup.py`, added `sys.path` bootstrap on all standalone tools, PEP 562 lazy `tools/__init__.py`, and `--version` (`1.1.0`).

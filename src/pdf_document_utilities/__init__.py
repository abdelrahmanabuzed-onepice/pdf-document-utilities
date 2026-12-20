"""PDF Document Utilities Suite (lazy PEP 562 exports)."""

from __future__ import annotations

import importlib
from typing import Any

__version__ = "1.1.0"
__author__ = "Abdelrahman Abouzed"

_TOOL_EXPORTS = {
    "execute_pdf_merge_splitter": ("pdf_document_utilities.tools.pdf_merge_splitter", "execute_pdf_merge_splitter"),
    "execute_pdf_metadata_scrubber": ("pdf_document_utilities.tools.pdf_metadata_scrubber", "execute_pdf_metadata_scrubber"),
    "execute_pdf_text_extractor": ("pdf_document_utilities.tools.pdf_text_extractor", "execute_pdf_text_extractor"),
    "execute_pdf_watermark_stamper": ("pdf_document_utilities.tools.pdf_watermark_stamper", "execute_pdf_watermark_stamper"),
    "execute_pdf_page_reorder_rotator": ("pdf_document_utilities.tools.pdf_page_reorder_rotator", "execute_pdf_page_reorder_rotator"),
    "execute_pdf_table_extractor": ("pdf_document_utilities.tools.pdf_table_extractor", "execute_pdf_table_extractor"),
    "execute_pdf_encryption_manager": ("pdf_document_utilities.tools.pdf_encryption_manager", "execute_pdf_encryption_manager"),
    "execute_pdf_bookmark_toc_builder": ("pdf_document_utilities.tools.pdf_bookmark_toc_builder", "execute_pdf_bookmark_toc_builder"),
    "execute_pdf_image_rasterizer": ("pdf_document_utilities.tools.pdf_image_rasterizer", "execute_pdf_image_rasterizer"),
    "execute_pdf_form_field_inspector": ("pdf_document_utilities.tools.pdf_form_field_inspector", "execute_pdf_form_field_inspector"),
}

__all__ = ["__version__", "__author__", *_TOOL_EXPORTS]


def __getattr__(name: str) -> Any:
    if name in _TOOL_EXPORTS:
        mod_name, attr_name = _TOOL_EXPORTS[name]
        mod = importlib.import_module(mod_name)
        return getattr(mod, attr_name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(list(globals()) + __all__)

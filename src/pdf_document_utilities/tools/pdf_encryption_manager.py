"""PDF encryption and decryption security management tool with AES support."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional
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

try:
    import cryptography  # noqa: F401
    _SUPPORTS_AES = True
except ImportError:
    _SUPPORTS_AES = False


def execute_pdf_encryption_manager(
    mode: str,
    input_path: str,
    output_path: str,
    password: str,
    owner_password: Optional[str] = None,
    algorithm: str = "AES-256",
) -> Dict[str, Any]:
    """Encrypt or decrypt a PDF file using standard AES/RC4 cipher suites.

    Args:
        mode: Operation mode ('encrypt' or 'decrypt').
        input_path: Path to target PDF.
        output_path: Path to save result PDF.
        password: User password for encryption or decryption.
        owner_password: Optional distinct owner/admin password for encryption.
        algorithm: Encryption algorithm ('AES-128', 'AES-256', 'RC4-128').

    Returns:
        Structured dictionary reporting encryption status.
    """
    if not isinstance(mode, str) or mode not in ("encrypt", "decrypt"):
        raise ValueError(f"Unknown mode: {mode!r}. Choose 'encrypt' or 'decrypt'.")
    if isinstance(password, bool) or not isinstance(password, str) or not password:
        raise ValueError("Password must not be empty.")
    if owner_password is not None and (isinstance(owner_password, bool) or not isinstance(owner_password, str)):
        raise ValueError("owner_password must be a string when provided.")
    if not isinstance(algorithm, str):
        raise ValueError(f"Unsupported encryption algorithm: {algorithm!r}. Choose 'AES-256', 'AES-128', or 'RC4-128'.")
    validate_local_path(input_path, field_name="input_path", must_exist=True)
    validate_local_path(output_path, field_name="output_path", must_exist=False)

    reader = pypdf.PdfReader(input_path)
    try:
        selected_algo = "none"
        if mode == "decrypt":
            if reader.is_encrypted:
                decrypt_res = reader.decrypt(password)
                if decrypt_res == 0:
                    raise ValueError("Decryption failed: Incorrect password provided.")

            writer = pypdf.PdfWriter()
            writer.clone_document_from_reader(reader)

        elif mode == "encrypt":
            if reader.is_encrypted:
                decrypt_res = reader.decrypt(password)
                if decrypt_res == 0:
                    raise ValueError("Input PDF is already encrypted and provided password is incorrect.")

            writer = pypdf.PdfWriter()
            writer.clone_document_from_reader(reader)

            # Enforce explicit allowed algorithm rather than silently falling back on unknown strings
            algo_flag = (algorithm or "").strip().upper()
            if algo_flag not in {"AES-256", "AES-128", "RC4-128"}:
                raise ValueError(f"Unsupported encryption algorithm: {algorithm!r}. Choose 'AES-256', 'AES-128', or 'RC4-128'.")
            if "AES" in algo_flag:
                if not _SUPPORTS_AES:
                    raise RuntimeError(
                        "AES encryption requires the 'cryptography' package. "
                        "Install 'cryptography' or explicitly specify algorithm='RC4-128'."
                    )
                selected_algo = algo_flag
            else:
                selected_algo = "RC4-128"

            writer.encrypt(
                user_password=password,
                owner_password=owner_password or password,
                algorithm=selected_algo,
            )
        else:
            raise ValueError(f"Unknown mode: {mode}. Choose 'encrypt' or 'decrypt'.")

        with atomic_binary_write(output_path, pre_replace_hook=lambda: close_pdf_reader(reader)) as out_f:
            writer.write(out_f)
        pages_processed = len(writer.pages)
    finally:
        close_pdf_reader(reader)

    return {
        "status": "success",
        "mode": mode,
        "input_path": sanitize_document_text(input_path),
        "output_path": sanitize_document_text(output_path),
        "pages_processed": pages_processed,
        "algorithm": selected_algo if mode == "encrypt" else "none",
        "security_warning": (
            "RC4-128 is cryptographically deprecated; migrate to AES-256."
            if mode == "encrypt" and selected_algo == "RC4-128"
            else None
        ),
    }


def build_parser() -> argparse.ArgumentParser:
    """Build command line argument parser."""
    parser = argparse.ArgumentParser(
        description="PDF encryption and decryption security management tool."
    )
    parser.add_argument(
        "--mode",
        "-m",
        choices=["encrypt", "decrypt"],
        required=True,
        help="Security operation: 'encrypt' or 'decrypt'",
    )
    parser.add_argument("--input", "-i", required=True, help="Input PDF file path")
    parser.add_argument("--output", "-o", required=True, help="Output destination PDF path")
    parser.add_argument("--password", "-p", required=True, help="Password key")
    parser.add_argument("--owner-password", help="Optional owner/admin password")
    parser.add_argument(
        "--algo",
        choices=["AES-128", "AES-256", "RC4-128"],
        default="AES-256",
        help="Cipher algorithm for encryption",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Main CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        res = execute_pdf_encryption_manager(
            mode=args.mode,
            input_path=args.input,
            output_path=args.output,
            password=args.password,
            owner_password=args.owner_password,
            algorithm=args.algo,
        )
        print(f"Success: {res['mode'].capitalize()} written to {res['output_path']} ({res['pages_processed']} pages)")
        return 0
    except Exception as exc:
        sys.stderr.write(sanitize_document_text(f"Error: {exc}\n"))
        return 1


if __name__ == "__main__":
    sys.exit(main())

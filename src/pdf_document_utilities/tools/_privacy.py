"""Shared privacy, secret, CSV safety, and Windows path scrubbing helpers."""

from __future__ import annotations

import contextlib
import io
import ipaddress
import os
import re
import stat
import tempfile
from typing import Any, BinaryIO, Iterator, Optional, Tuple
from urllib.parse import urlsplit

_LOCAL_NETS = (
    ipaddress.ip_network("0.0.0.0/8"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("fc00::/7"),
    ipaddress.ip_network("fe80::/10"),
)

_REPARSE_POINT_ATTR = 0x400

_IPV4_RE = re.compile(r"(?<!\d)(?<!\d\.)(\d{1,3}(?:\.\d{1,3}){3})(?!\d|\.\d)")
_IPV6_CORE = r"(?:(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}(?:\.\d{1,3}){0,3}|::ffff:\d{1,3}(?:\.\d{1,3}){3})(?:%[A-Za-z0-9_.-]+)?"
_BRACKETED_IPV6_RE = re.compile(rf"\[({_IPV6_CORE})\]")
_IPV6_RE = re.compile(rf"(?<![A-Za-z0-9:])({_IPV6_CORE})(?![A-Za-z0-9:])")
_URL_RE = re.compile(
    r"\b((?:https?|ftps?|smb|file|socks4a?|socks5h?)://[^\s'\"<>()]+)",
    re.IGNORECASE,
)
_URL_USERINFO_RE = re.compile(r"(?i)\b([a-z][a-z0-9+.-]{0,15}://)([^/\s@?#]+@)")
_NONNUMERIC_PORT_USERINFO_RE = re.compile(
    r"(?i)(nonnumeric port:\s*['\"]?)((?!\[REDACTED-SECRET\b|\[REDACTED\b)[^/'\"@\s]+@)"
)
_AUTH_HEADER_RE = re.compile(
    r"("
    r"\b(?:Proxy-)?Authorization[\"']?\s*:\s*[\"']?(?:(?:Bearer|Basic|Token|ApiKey|Api-Key)\s+)?"
    r"|\b(?:X-Goog-Api-Key|X-Api-Key|Api-Key|ApiKey|X-Auth-Token|X-CSRF-Token|X-XSRF-Token)[\"']?\s*:\s*[\"']?"
    r"|(?<!-)\bBearer\s+"
    r"|(?<=-)\bbearer\s+(?=(?-i:[A-Za-z0-9._~+/=-]*(?:[\d_~+/=]|[a-z][A-Z]|[A-Z]{2,}[a-z0-9])|[A-Za-z0-9]{12,}))"
    r"|(?<!-)\b(?:Basic|Token|ApiKey|Api-Key)\s+(?=(?-i:[A-Za-z0-9._~+/=-]*(?:[\d_~+/=]|[a-z][A-Z]|[A-Z]{2,}[a-z0-9])|[A-Za-z0-9]{12,}))"
    r")"
    r"(?!(?:Bearer|Basic|Token|ApiKey|Api-Key)\s+\[REDACTED(?:-SECRET)?\b|\[REDACTED(?:-SECRET)?\b)"
    r"([A-Za-z0-9._~+/=-]{4,})",
    re.IGNORECASE,
)
_KV_SECRET_KEYS = (
    r"x[-_]goog[-_]api[-_]key|x[-_]api[-_]key|x[-_]auth[-_]token|x[-_]csrf[-_]token|"
    r"x[-_]xsrf[-_]token|db[-_]?password|proxy[-_]pass(?:word)?|smtp[-_]pass(?:word)?|"
    r"api[-_]?key|apikey|client[_-]?secret|access[_-]?token|refresh[_-]?token|"
    r"auth[_-]?token|session[_-]?token|id[_-]?token|csrf[_-]?token|xsrf[-_]?token|"
    r"csrftoken|secret[_-]?key|private[_-]?key|token|password|passwd|pwd|secret|auth"
)
_CLI_SECRET_RE = re.compile(
    r"("
    r"(?:^|(?<=[\s(\[{,;\"'=]))--?(?:" + _KV_SECRET_KEYS + r"|pass)\s*(?:=|\s+)\s*[\"']?"
    r"|(?<![A-Za-z0-9_-])(?:" + _KV_SECRET_KEYS + r")[\"']?\s*[:=]\s*[\"']?"
    r"|(?<=-)(?<!\bnon-)\b(?:" + _KV_SECRET_KEYS
    + r")[\"']?\s*[:=]\s*[\"']?(?=(?-i:[^\s\"'&,;\}\])]*(?:[\d_~+/=]|[a-z][A-Z]|[A-Z]{2,}[a-z0-9])|[A-Za-z0-9]{12,}))"
    r")"
    r"(?!\[REDACTED(?:-SECRET)?\b|(?:Bearer|Basic|Token|ApiKey|Api-Key)\s+\[REDACTED(?:-SECRET)?\b)([^\s'\"&,;\]\)}]+)",
    re.IGNORECASE,
)
_TOKEN_PREFIX_RE = re.compile(
    r"(?<![A-Za-z0-9_-])("
    r"github_pat_[A-Za-z0-9_]{12,}"
    r"|gh[pousr]_[A-Za-z0-9_]{12,}"
    r"|sk-(?:ant-|proj-|live-|test-)?[A-Za-z0-9_-]{12,}"
    r"|AIza[0-9A-Za-z_-]{16,}"
    r"|AKIA[0-9A-Z]{16}"
    r"|SG\.(?:[A-Za-z0-9_-]{12,}(?:\.[A-Za-z0-9_-]+)?|[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,})"
    r"|xox[baprs]-[A-Za-z0-9-]{12,}"
    r"|gsk_[A-Za-z0-9_-]{12,}"
    r"|pplx-[A-Za-z0-9_-]{12,}"
    r"|nvapi-[A-Za-z0-9_-]{12,}"
    r"|hf_[A-Za-z0-9_-]{12,}"
    r"|csk-[A-Za-z0-9_-]{12,}"
    r"|AQ\.[A-Za-z0-9_-]{12,}"
    r")"
)
_LINUX_HOME_PATH_RE = re.compile(
    r"(/home/)(?!(?:<USER>|linuxbrew|\[REDACTED-USER\])(?:/|$|;|,|\]|\}|\)|\"|'|\s))([^/\r\n\s\"';\]},)]+)"
)
_WIN_USER_PATH_RE = re.compile(
    r"([A-Za-z]:[\\/]+Users[\\/]+)(?!Public(?:[\\/]|$|;|,|\]|\}|\)|\"|'|\s)|Default(?:\s+User)?(?:[\\/]|$|;|,|\]|\}|\)|\"|'|\s)|All Users(?:[\\/]|$|;|,|\]|\}|\)|\"|'|\s)|<USER>(?:[\\/]|$|;|,|\]|\}|\)|\"|'|\s)|\[REDACTED-USER\](?:[\\/]|$|;|,|\]|\}|\)|\"|'|\s))([^\\/:*?\"<>|\r\n;\]},)\s]+)",
    re.IGNORECASE,
)


def is_local_ip(candidate: str) -> bool:
    """Return True if candidate parses as an explicitly allowed local/loopback IP."""
    if not isinstance(candidate, str) or not candidate:
        return False
    clean = candidate.strip().strip("[]")
    if "%" in clean:
        clean = clean.split("%", 1)[0]
    try:
        addr = ipaddress.ip_address(clean)
    except ValueError:
        return False
    mapped = getattr(addr, "ipv4_mapped", None)
    if mapped is not None:
        addr = mapped
    if addr.is_unspecified:
        return True
    return any(addr in net for net in _LOCAL_NETS)


def is_public_ip(candidate: str) -> bool:
    """Return True if candidate parses as a valid non-local IPv4 or IPv6 address."""
    if not isinstance(candidate, str) or not candidate:
        return False
    clean = candidate.strip().strip("[]")
    if "%" in clean:
        clean = clean.split("%", 1)[0]
    try:
        addr = ipaddress.ip_address(clean)
    except ValueError:
        return False
    mapped = getattr(addr, "ipv4_mapped", None)
    if mapped is not None:
        addr = mapped
    if addr.is_unspecified:
        return False
    return not any(addr in net for net in _LOCAL_NETS)


def redact_target_ip(target: str) -> str:
    """Mask raw public IP literals while keeping hostnames and local IPs intact."""
    if not isinstance(target, str):
        return "[INVALID]"
    clean = target.strip()
    if clean.startswith("[") and clean.endswith("]"):
        clean = clean[1:-1]
    try:
        ipaddress.ip_address(clean.split("%", 1)[0])
    except ValueError:
        return target
    return target if is_local_ip(clean) else "[REDACTED-IP]"


def _sanitize_url_match(match: re.Match[str]) -> str:
    raw_url = match.group(1)
    if "[REDACTED-IP]" in raw_url:
        return _URL_USERINFO_RE.sub(r"\1[REDACTED-SECRET]@", raw_url)
    try:
        parts = urlsplit(raw_url)
    except ValueError:
        return _URL_USERINFO_RE.sub(r"\1[REDACTED-SECRET]@", raw_url)

    scheme = parts.scheme
    host = parts.hostname or ""
    if host.lower() == "redacted-ip" and "[REDACTED-IP]" in raw_url:
        safe_host = "[REDACTED-IP]"
    else:
        safe_host = redact_target_ip(host) if host else ""
    if safe_host and ":" in safe_host and safe_host != "[REDACTED-IP]":
        safe_host = f"[{safe_host}]"

    netloc = ""
    try:
        port = parts.port
    except ValueError:
        port = None
    if safe_host:
        prefix = "[REDACTED-SECRET]@" if (parts.username or parts.password) else ""
        port_str = f":{port}" if port is not None else ""
        netloc = f"{prefix}{safe_host}{port_str}"
    elif parts.netloc:
        netloc = _URL_USERINFO_RE.sub("[REDACTED-SECRET]@", parts.netloc)

    out = f"{scheme}://{netloc}{parts.path}"
    if parts.query:
        out += f"?{parts.query}"
    if parts.fragment:
        out += f"#{parts.fragment}"
    return out


def sanitize_document_text(text: str, *, redact_ips: bool = True) -> str:
    """Idempotently scrub URL userinfo, Bearer/API tokens, Windows user paths, and public IPs."""
    if text is None:
        return ""
    if not isinstance(text, str):
        text = str(text)
    if not text:
        return text
    cleaned = _URL_RE.sub(_sanitize_url_match, text) if redact_ips else text
    cleaned = _URL_USERINFO_RE.sub(r"\1[REDACTED-SECRET]@", cleaned)
    cleaned = _NONNUMERIC_PORT_USERINFO_RE.sub(r"\1[REDACTED-SECRET]@", cleaned)
    cleaned = _AUTH_HEADER_RE.sub(r"\1[REDACTED-SECRET]", cleaned)
    cleaned = _CLI_SECRET_RE.sub(r"\1[REDACTED-SECRET]", cleaned)
    cleaned = _TOKEN_PREFIX_RE.sub("[REDACTED-SECRET]", cleaned)
    cleaned = _WIN_USER_PATH_RE.sub(r"\1[REDACTED-USER]", cleaned)
    cleaned = _LINUX_HOME_PATH_RE.sub(r"\1[REDACTED-USER]", cleaned)
    if not redact_ips:
        return cleaned

    def _sub_v6(match: re.Match[str]) -> str:
        candidate = match.group(1)
        bare = candidate.split("%", 1)[0]
        if bare.count(":") < 2:
            return match.group(0)
        return "[REDACTED-IP]" if is_public_ip(bare) else match.group(0)

    def _sub_v4(match: re.Match[str]) -> str:
        candidate = match.group(1)
        return "[REDACTED-IP]" if is_public_ip(candidate) else candidate

    cleaned = _BRACKETED_IPV6_RE.sub(_sub_v6, cleaned)
    cleaned = _IPV6_RE.sub(_sub_v6, cleaned)
    return _IPV4_RE.sub(_sub_v4, cleaned)


def csv_safe_cell(value: object) -> str:
    """Normalize CRLF and neutralize spreadsheet formula injection characters."""
    s = "" if value is None else str(value).replace("\r\n", "\n").replace("\r", "\n")
    stripped = s.lstrip(" \t\r\n\x0b\x0c")
    if s and (s[0] in ("=", "+", "-", "@", "\t", "\r", "\x0b", "\x0c") or (stripped and stripped[0] in ("=", "+", "-", "@"))):
        return f"'{s}"
    return s


_MAX_PDF_BYTES = 128 * 1024 * 1024
_UNSET = object()


def is_symlink_or_reparse(path: object) -> bool:
    """Return True if *path* is invalid, unreadable, or a symlink/NTFS junction (ignoring benign cloud-sync tags)."""
    try:
        s = os.fspath(path)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return True
    if not isinstance(s, str) or not s.strip() or any(ord(ch) < 32 or ord(ch) == 127 for ch in s):
        return True
    try:
        if os.path.islink(s):
            return True
        st = os.lstat(s)
    except FileNotFoundError:
        return False
    except OSError:
        return True
    if stat.S_ISLNK(getattr(st, "st_mode", 0)):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    if attrs & _REPARSE_POINT_ATTR:
        tag = getattr(st, "st_reparse_tag", 0)
        if tag in (0, 0xA0000003, 0xA000000C):
            return True
    return False


def has_symlink_or_reparse_ancestor(path: object) -> bool:
    """Return True if *path* or any ancestor directory is a symlink or NTFS junction/symlink."""
    try:
        raw_path = os.fspath(path)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return True
    if not isinstance(raw_path, str) or not raw_path.strip() or any(ord(ch) < 32 or ord(ch) == 127 for ch in raw_path):
        return True
    try:
        cur = os.path.abspath(raw_path)
    except (OSError, ValueError):
        return True
    while True:
        if is_symlink_or_reparse(cur):
            return True
        parent = os.path.dirname(cur)
        if not parent or parent == cur:
            break
        cur = parent
    return False


def _assert_no_ctl(value: str, field_name: str = "path") -> None:
    """Reject C0/DEL control characters in raw user inputs prior to normalization."""
    for ch in value:
        code = ord(ch)
        if code < 32 or code == 127:
            raise ValueError(f"Invalid control character in {field_name}.")


def _validate_regular_lstat(
    path: object,
    *,
    field_name: str = "path",
    max_bytes: object = _UNSET,
) -> Tuple[str, os.stat_result]:
    if not isinstance(path, str) or not path.strip():
        raise ValueError(f"Invalid empty {field_name}.")
    _assert_no_ctl(path, field_name=field_name)
    if has_symlink_or_reparse_ancestor(path):
        raise ValueError(sanitize_document_text(f"Refusing symlink/reparse {field_name}: {path}"))
    try:
        st = os.lstat(path)
    except FileNotFoundError as exc:
        raise FileNotFoundError(sanitize_document_text(f"PDF document not found: {path}")) from exc
    st_mode = getattr(st, "st_mode", 0)
    if st_mode and stat.S_ISDIR(st_mode):
        raise FileNotFoundError(sanitize_document_text(f"PDF document not found: {path}"))
    if st_mode and not stat.S_ISREG(st_mode):
        raise ValueError(sanitize_document_text(f"Refusing non-regular {field_name}: {path}"))
    effective_max = _MAX_PDF_BYTES if max_bytes is _UNSET else max_bytes
    if (
        not isinstance(effective_max, bool)
        and isinstance(effective_max, int)
        and effective_max > 0
        and getattr(st, "st_size", 0) > effective_max
    ):
        raise ValueError(
            sanitize_document_text(
                f"Document exceeds maximum allowed size ({effective_max} bytes): {path}"
            )
        )
    return path, st


def validate_local_path(
    path: object,
    *,
    field_name: str = "path",
    must_exist: bool = False,
    max_bytes: object = _UNSET,
) -> str:
    """Validate non-empty local path without control characters, symlinks, NTFS junctions, or oversized files."""
    if must_exist:
        clean_path, _ = _validate_regular_lstat(path, field_name=field_name, max_bytes=max_bytes)
        return clean_path
    if not isinstance(path, str) or not path.strip():
        raise ValueError(f"Invalid empty {field_name}.")
    _assert_no_ctl(path, field_name=field_name)
    if has_symlink_or_reparse_ancestor(path):
        raise ValueError(sanitize_document_text(f"Refusing symlink/reparse {field_name}: {path}"))
    return path


def _verify_open_regular_fd(
    fh: Any,
    pre_stat: Optional[os.stat_result],
    path_str: str,
    *,
    field_name: str,
) -> Optional[os.stat_result]:
    fileno_fn = getattr(fh, "fileno", None)
    if not callable(fileno_fn):
        return None
    try:
        fd = fileno_fn()
    except io.UnsupportedOperation:
        return None
    if not isinstance(fd, int) or isinstance(fd, bool):
        return None
    fst = os.fstat(fd)
    fst_mode = getattr(fst, "st_mode", 0)
    if fst_mode and not stat.S_ISREG(fst_mode):
        raise ValueError(sanitize_document_text(f"Refusing non-regular {field_name}: {path_str}"))
    if pre_stat is not None:
        pre_ino = getattr(pre_stat, "st_ino", 0)
        fst_ino = getattr(fst, "st_ino", 0)
        pre_dev = getattr(pre_stat, "st_dev", 0)
        fst_dev = getattr(fst, "st_dev", 0)
        if pre_ino and fst_ino and (pre_ino != fst_ino or pre_dev != fst_dev):
            raise ValueError(
                sanitize_document_text(f"Refusing {field_name} modified concurrently during open: {path_str}")
            )
    return fst


def read_safe_bytes_file(
    path: object,
    *,
    field_name: str = "file",
    max_bytes: object = _UNSET,
) -> bytes:
    """Read binary file with dual lstat/fstat S_ISREG, ancestor reparse, and TOCTOU size guards."""
    clean_path, pre_stat = _validate_regular_lstat(path, field_name=field_name, max_bytes=max_bytes)
    effective_max = _MAX_PDF_BYTES if max_bytes is _UNSET else max_bytes
    if has_symlink_or_reparse_ancestor(clean_path):
        raise ValueError(sanitize_document_text(f"Refusing symlink/reparse {field_name}: {clean_path}"))
    with open(clean_path, "rb") as fh:
        fst = _verify_open_regular_fd(fh, pre_stat, clean_path, field_name=field_name)
        if (
            fst is not None
            and not isinstance(effective_max, bool)
            and isinstance(effective_max, int)
            and effective_max > 0
            and getattr(fst, "st_size", 0) > effective_max
        ):
            raise ValueError(
                sanitize_document_text(
                    f"Document exceeds maximum allowed size ({effective_max} bytes): {clean_path}"
                )
            )
        if not isinstance(effective_max, bool) and isinstance(effective_max, int) and effective_max > 0:
            raw = fh.read(effective_max + 1)
            if len(raw) > effective_max:
                raise ValueError(
                    sanitize_document_text(
                        f"Document exceeds maximum allowed size ({effective_max} bytes): {clean_path}"
                    )
                )
            return raw
        return fh.read()


def validate_output_dir(path: object, *, field_name: str = "output_dir") -> str:
    """Validate and safely prepare a non-symlink local output directory."""
    if not isinstance(path, str) or not path.strip():
        raise ValueError(f"Invalid empty {field_name}.")
    _assert_no_ctl(path, field_name=field_name)
    if has_symlink_or_reparse_ancestor(path):
        raise ValueError(sanitize_document_text(f"Refusing symlink/reparse {field_name}: {path}"))
    if os.path.exists(path) and not os.path.isdir(path):
        raise ValueError(sanitize_document_text(f"Output directory path is a file: {path}"))
    os.makedirs(path, exist_ok=True)
    if has_symlink_or_reparse_ancestor(path):
        raise ValueError(sanitize_document_text(f"Refusing symlink/reparse {field_name}: {path}"))
    return path


def close_pdf_reader(reader: object) -> None:
    """Best-effort close of any open underlying file stream on a PdfReader."""
    stream = getattr(reader, "stream", None)
    if stream is not None and hasattr(stream, "close"):
        try:
            stream.close()
        except OSError:
            pass


@contextlib.contextmanager
def atomic_binary_write(output_path: str, *, pre_replace_hook: Optional[object] = None) -> Iterator[BinaryIO]:
    """Write binary output via a sibling temp file and atomically replace destination."""
    abs_out = os.path.abspath(output_path)
    parent = os.path.dirname(abs_out) or "."
    if has_symlink_or_reparse_ancestor(abs_out):
        raise ValueError(sanitize_document_text(f"Refusing symlink/reparse parent directory: {parent}"))
    os.makedirs(parent, exist_ok=True)
    if has_symlink_or_reparse_ancestor(abs_out):
        raise ValueError(sanitize_document_text(f"Refusing symlink/reparse parent directory: {parent}"))
    tmp_fd, tmp_name = tempfile.mkstemp(dir=parent, prefix=".pdf_util_", suffix=".tmp")
    handle = os.fdopen(tmp_fd, "wb")
    try:
        yield handle
        handle.flush()
        os.fsync(handle.fileno())
        handle.close()
        if callable(pre_replace_hook):
            pre_replace_hook()
        if is_symlink_or_reparse(abs_out) or has_symlink_or_reparse_ancestor(abs_out):
            raise ValueError(sanitize_document_text(f"Refusing symlink/reparse output path: {output_path}"))
        os.replace(tmp_name, output_path)
    except BaseException:
        try:
            if not handle.closed:
                handle.close()
        except OSError:
            pass
        try:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
        except OSError:
            pass
        raise


def atomic_write_text(output_path: str, content: str, *, encoding: str = "utf-8", newline: Optional[str] = None) -> None:
    """Atomically write text content to output_path via sibling temp file."""
    data = content
    if newline == "":
        raw_bytes = data.encode(encoding)
    else:
        normalized = data.replace("\r\n", "\n").replace("\r", "\n")
        raw_bytes = normalized.replace("\n", os.linesep).encode(encoding)
    with atomic_binary_write(output_path) as out_f:
        out_f.write(raw_bytes)

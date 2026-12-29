"""Common strict JSON, SHA-256, timestamp, and safe filesystem utilities."""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{3,96}$")
SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")

_OS_SYSTEM_ANCESTOR_DIRS: frozenset[Path] = frozenset(
    {
        Path("/var"),
        Path("/tmp"),
        Path("/etc"),
        Path("/private"),
        Path("/home"),
        Path("/Users"),
        Path("/bin"),
        Path("/lib"),
        Path("/lib64"),
        Path("/sbin"),
    }
)


class GrokobotError(Exception):
    """Structured error carrying an error code and deterministic exit code."""

    def __init__(
        self,
        message: str,
        *,
        error_code: str = "GROKOBOT_ERROR",
        exit_code: int = 1,
        gate_d_status: str = "BLOCKED_ERROR",
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.error_code = error_code
        self.exit_code = exit_code
        self.gate_d_status = gate_d_status
        self.details = details or {}


def utc_now_iso() -> str:
    """Return current UTC timestamp in RFC 3339 seconds precision."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def default_repo_root() -> Path:
    """Resolve repository root relative to this module."""
    return Path(__file__).resolve().parent.parent


def reject_nul(value: str, field_name: str = "input") -> str:
    """Reject any string containing a NUL byte."""
    if not isinstance(value, str):
        raise GrokobotError(
            f"{field_name} must be a string",
            error_code="INVALID_TYPE",
        )
    if "\x00" in value:
        raise GrokobotError(
            f"{field_name} contains forbidden NUL byte",
            error_code="INVALID_NUL_BYTE",
        )
    return value


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-RFC-8259 JSON constant forbidden: {token}")


def loads_strict_json(raw_text: str, *, source: str = "json") -> Any:
    """Parse strict RFC 8259 JSON, rejecting NaN, Infinity, -Infinity, and NUL."""
    reject_nul(raw_text, source)
    try:
        return json.loads(raw_text, parse_constant=_reject_json_constant)
    except ValueError as exc:
        raise GrokobotError(
            f"Invalid RFC 8259 JSON in {source}: {exc}",
            error_code="INVALID_JSON",
        ) from exc


def dumps_pretty_json(obj: Any) -> str:
    """Serialize strict RFC 8259 JSON with deterministic key ordering."""
    try:
        return (
            json.dumps(obj, indent=2, sort_keys=True, ensure_ascii=True, allow_nan=False)
            + "\n"
        )
    except (TypeError, ValueError) as exc:
        raise GrokobotError(
            f"Cannot serialize strict JSON: {exc}",
            error_code="JSON_SERIALIZE_ERROR",
        ) from exc


def canonical_json_bytes(obj: Any) -> bytes:
    """Produce canonical RFC 8259 compact UTF-8 JSON bytes for SHA-256 hashing."""
    try:
        text = json.dumps(
            obj,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
            allow_nan=False,
        )
    except (TypeError, ValueError) as exc:
        raise GrokobotError(
            f"Cannot canonicalize JSON: {exc}",
            error_code="JSON_CANONICALIZE_ERROR",
        ) from exc
    return text.encode("utf-8")


def sha256_bytes(data: bytes) -> str:
    """Return lowercase 64-hex SHA-256 digest of bytes."""
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    """Return SHA-256 digest of a verified regular non-symlink file."""
    try:
        if path.is_symlink() or not path.is_file():
            raise GrokobotError(
                f"Expected regular non-symlink file: {path}",
                error_code="UNSAFE_PATH",
            )
        data = path.read_bytes()
    except OSError as exc:
        raise GrokobotError(
            f"Cannot read file {path}: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc
    return sha256_bytes(data)


def validate_safe_external_dir(
    raw_path: str | Path,
    *,
    field_name: str,
    must_exist: bool = False,
) -> Path:
    """Validate an external directory path (--root, --out-dir, --run-dir).

    Rejects NUL bytes, '..' traversal components, symlink targets, and symlink loops.
    Tolerates OS ancestor symlinks (e.g., macOS /var -> /private/var) while rejecting
    any symlink at the target path itself.
    """
    raw_str = os.fspath(raw_path)
    reject_nul(raw_str, field_name)
    if not raw_str.strip():
        raise GrokobotError(
            f"{field_name} cannot be empty",
            error_code="INVALID_PATH",
        )
    candidate = Path(raw_str)
    if ".." in candidate.parts:
        raise GrokobotError(
            f"{field_name} cannot contain '..' path traversal components",
            error_code="PATH_TRAVERSAL",
        )
    try:
        cand_is_link = candidate.is_symlink()
    except OSError as exc:
        raise GrokobotError(
            f"{field_name} cannot be inspected safely: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc
    if cand_is_link:
        raise GrokobotError(
            f"{field_name} must not be a symlink: {raw_str}",
            error_code="SYMLINK_FORBIDDEN",
        )
    abs_candidate = candidate if candidate.is_absolute() else (Path.cwd() / candidate)
    cur = Path(abs_candidate.anchor) if abs_candidate.anchor else Path("/")
    for part in (abs_candidate.parts[1:] if abs_candidate.anchor else abs_candidate.parts):
        cur = cur / part
        try:
            is_link = cur.is_symlink()
        except OSError as exc:
            raise GrokobotError(
                f"{field_name} cannot be inspected safely: {exc}",
                error_code="UNSAFE_PATH",
            ) from exc
        if cur not in _OS_SYSTEM_ANCESTOR_DIRS and is_link:
            raise GrokobotError(
                f"{field_name} ancestor or target component must not be a symlink: {cur}",
                error_code="SYMLINK_FORBIDDEN",
            )
        try:
            exists = cur.exists()
            is_dir = cur.is_dir() if exists else False
        except OSError as exc:
            raise GrokobotError(
                f"{field_name} cannot be inspected safely: {exc}",
                error_code="UNSAFE_PATH",
            ) from exc
        if exists and not is_dir:
            raise GrokobotError(
                f"{field_name} ancestor or target exists and is not a directory: {cur}",
                error_code="NOT_A_DIRECTORY",
            )
    try:
        resolved = candidate.resolve(strict=must_exist)
    except (OSError, RuntimeError, ValueError) as exc:
        raise GrokobotError(
            f"{field_name} cannot be resolved safely: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc
    try:
        resolved_exists = resolved.exists()
        resolved_is_dir = resolved.is_dir() if resolved_exists else False
    except OSError as exc:
        raise GrokobotError(
            f"{field_name} cannot be inspected safely: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc
    if must_exist and not resolved_is_dir:
        raise GrokobotError(
            f"{field_name} does not exist or is not a directory: {raw_str}",
            error_code="DIR_NOT_FOUND",
        )
    if resolved_exists and not resolved_is_dir:
        raise GrokobotError(
            f"{field_name} exists and is not a directory: {raw_str}",
            error_code="NOT_A_DIRECTORY",
        )
    return resolved


def resolve_safe_child(root: Path, rel_path: str, *, field_name: str = "path") -> Path:
    """Resolve a relative POSIX path strictly inside root with zero symlinks."""
    reject_nul(rel_path, field_name)
    if not rel_path or rel_path.startswith("/") or rel_path.startswith("\\") or "\\" in rel_path:
        raise GrokobotError(
            f"{field_name} must be a clean relative POSIX path: {rel_path!r}",
            error_code="UNSAFE_PATH",
        )
    parts = [p for p in rel_path.split("/") if p]
    if not parts or any(p in (".", "..") for p in parts):
        raise GrokobotError(
            f"{field_name} contains unsafe path segment: {rel_path!r}",
            error_code="PATH_TRAVERSAL",
        )
    try:
        root_resolved = root.resolve(strict=True)
    except (OSError, RuntimeError, ValueError) as exc:
        raise GrokobotError(
            f"Root directory invalid: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc

    cur = root_resolved
    for part in parts:
        cur = cur / part
        try:
            cur_is_link = cur.is_symlink()
        except OSError as exc:
            raise GrokobotError(
                f"{field_name} cannot be inspected safely: {exc}",
                error_code="UNSAFE_PATH",
            ) from exc
        if cur_is_link:
            raise GrokobotError(
                f"Symlink component forbidden inside root: {cur}",
                error_code="SYMLINK_FORBIDDEN",
            )
    try:
        resolved = cur.resolve(strict=False)
    except (OSError, RuntimeError, ValueError) as exc:
        raise GrokobotError(
            f"Path resolution failed: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc
    if not resolved.is_relative_to(root_resolved):
        raise GrokobotError(
            f"{field_name} escapes root directory: {rel_path!r}",
            error_code="PATH_TRAVERSAL",
        )
    return resolved


def read_strict_json_file(root: Path, rel_path: str) -> Any:
    """Read and strictly parse a JSON file safely inside root."""
    path = resolve_safe_child(root, rel_path, field_name=rel_path)
    try:
        is_file = path.is_file()
    except OSError as exc:
        raise GrokobotError(
            f"Cannot inspect {rel_path}: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc
    if not is_file:
        raise GrokobotError(
            f"Required JSON file missing: {rel_path}",
            error_code="FILE_NOT_FOUND",
        )
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise GrokobotError(
            f"Unable to read {rel_path}: {exc}",
            error_code="READ_ERROR",
        ) from exc
    return loads_strict_json(raw, source=rel_path)


def read_safe_text_file(root: Path, rel_path: str) -> str:
    """Read a UTF-8 text file safely inside root, rejecting NUL bytes."""
    path = resolve_safe_child(root, rel_path, field_name=rel_path)
    try:
        is_file = path.is_file()
    except OSError as exc:
        raise GrokobotError(
            f"Cannot inspect {rel_path}: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc
    if not is_file:
        raise GrokobotError(
            f"Required file missing: {rel_path}",
            error_code="FILE_NOT_FOUND",
        )
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise GrokobotError(
            f"Unable to read {rel_path}: {exc}",
            error_code="READ_ERROR",
        ) from exc
    return reject_nul(raw, rel_path)


def write_text_no_symlink(path: Path, content: str) -> None:
    """Write UTF-8 text safely after ensuring target is not a symlink."""
    reject_nul(content, path.name)
    try:
        if path.is_symlink():
            raise GrokobotError(
                f"Refusing to write through symlink: {path}",
                error_code="SYMLINK_FORBIDDEN",
            )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    except OSError as exc:
        raise GrokobotError(
            f"Cannot write file {path}: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc


def write_json_no_symlink(path: Path, obj: Any) -> None:
    """Write strict pretty JSON safely without following symlinks."""
    write_text_no_symlink(path, dumps_pretty_json(obj))


def assert_dir_has_no_symlinks(directory: Path) -> None:
    """Fail closed if directory itself or any entry inside it is a symlink or unreadable."""
    try:
        dir_is_link = directory.is_symlink()
    except OSError as exc:
        raise GrokobotError(
            f"Cannot inspect directory {directory}: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc
    if dir_is_link:
        raise GrokobotError(
            f"Directory must not be a symlink: {directory}",
            error_code="SYMLINK_FORBIDDEN",
        )
    try:
        dir_is_dir = directory.is_dir()
    except OSError as exc:
        raise GrokobotError(
            f"Cannot inspect directory {directory}: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc
    if not dir_is_dir:
        raise GrokobotError(
            f"Not a directory: {directory}",
            error_code="DIR_NOT_FOUND",
        )

    def _raise_walk_err(exc: OSError) -> None:
        raise GrokobotError(
            f"Cannot inspect directory {directory}: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc

    for dirpath, dirnames, filenames in os.walk(directory, followlinks=False, onerror=_raise_walk_err):
        for name in dirnames + filenames:
            full_path = os.path.join(dirpath, name)
            try:
                st = os.lstat(full_path)
            except OSError as exc:
                raise GrokobotError(
                    f"Cannot inspect directory entry {full_path}: {exc}",
                    error_code="UNSAFE_PATH",
                ) from exc
            if stat.S_ISLNK(st.st_mode):
                raise GrokobotError(
                    f"Symlink entry forbidden inside run directory: {full_path}",
                    error_code="SYMLINK_FORBIDDEN",
                )


def _is_stripped_control_or_format_char(ch: str) -> bool:
    """Return True for non-whitespace Cc control chars, Cf format chars, and Default_Ignorable fillers."""
    cat = unicodedata.category(ch)
    if cat == "Cf":
        return True
    if cat == "Cc" and ch not in "\t\n\v\f\r\x1c\x1d\x1e\u0085":
        return True
    if ch in (
        "\u034f",
        "\u115f",
        "\u1160",
        "\u17b4",
        "\u17b5",
        "\u180b",
        "\u180c",
        "\u180d",
        "\u180e",
        "\u180f",
        "\u3164",
        "\uffa0",
    ):
        return True
    if "\ufe00" <= ch <= "\ufe0f" or "\U000e0100" <= ch <= "\U000e01ef":
        return True
    return False


def sanitize_single_line(value: str, *, field_name: str, max_len: int = 160) -> str:
    """Sanitize metadata strings (e.g., approver) into clean single-line text."""
    reject_nul(value, field_name)
    filtered = "".join(ch for ch in value if not _is_stripped_control_or_format_char(ch))
    cleaned = re.sub(r"[\r\n\t\v\f\x1c\x1d\x1e\u0085\u2028\u2029]+", " ", filtered).strip()
    if not cleaned:
        raise GrokobotError(
            f"{field_name} cannot be blank",
            error_code="INVALID_INPUT",
        )
    if len(cleaned) > max_len:
        cleaned = cleaned[:max_len]
    return cleaned

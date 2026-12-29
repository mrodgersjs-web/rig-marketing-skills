"""Base interface for Grokobot's 6-primitive dual-mode adapter layer."""

from __future__ import annotations

import os
import re
import shutil
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal, Mapping, Sequence

from grokobot import CANONICAL_PRIMITIVES
from grokobot.common import (
    GrokobotError,
    reject_nul,
    resolve_safe_child,
    validate_safe_external_dir,
)

PreflightStatus = Literal["AVAILABLE", "UNAVAILABLE", "SKIP"]
InvokeStatus = Literal["AVAILABLE", "EXECUTED_FAKE", "UNAVAILABLE", "SKIP"]

READ_ONLY_SQL_PREFIXES: frozenset[str] = frozenset({"SELECT", "WITH", "EXPLAIN", "SHOW"})
FORBIDDEN_SQL_KEYWORDS: frozenset[str] = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "ALTER",
        "TRUNCATE",
        "CREATE",
        "GRANT",
        "REVOKE",
        "MERGE",
        "REPLACE",
        "EXEC",
        "EXECUTE",
        "CALL",
        "ATTACH",
        "DETACH",
        "PRAGMA",
        "COPY",
        "VACUUM",
        "LOCK",
        "INTO",
        "OUTFILE",
        "DUMPFILE",
        "LOAD_EXTENSION",
        "SET",
        "DO",
        "PG_WRITE_FILE",
        "PG_READ_FILE",
        "PG_READ_BINARY_FILE",
        "PG_LS_DIR",
        "LO_EXPORT",
        "LO_IMPORT",
        "LO_FROM_BYTEA",
        "LO_UNLINK",
        "DBLINK",
        "DBLINK_EXEC",
        "PG_TERMINATE_BACKEND",
        "PG_CANCEL_BACKEND",
        "PG_RELOAD_CONF",
        "SET_CONFIG",
        "LOAD_FILE",
        "DBLINK_SEND_QUERY",
        "DBLINK_CONNECT",
        "DBLINK_CONNECT_U",
        "DBLINK_OPEN",
        "PG_FILE_WRITE",
        "PG_FILE_UNLINK",
        "PG_FILE_RENAME",
        "PG_FILE_SYNC",
        "PG_STAT_FILE",
        "PG_LS_LOGDIR",
        "PG_LS_WALDIR",
        "PG_LS_TMPDIR",
        "PG_LS_ARCHIVE_STATUSDIR",
        "PG_ROTATE_LOGFILE",
        "PG_SWITCH_WAL",
        "PG_NOTIFY",
        "LO_PUT",
        "LO_TRUNCATE",
        "LO_TRUNCATE64",
        "LOWRITE",
        "LO_CREATE",
        "LO_CREAT",
        "LO_OPEN",
        "SETVAL",
        "QUERY_TO_XML",
        "QUERY_TO_XML_AND_XMLSCHEMA",
        "QUERY_TO_XMLSCHEMA",
        "CURSOR_TO_XML",
        "CURSOR_TO_XMLSCHEMA",
        "WRITEFILE",
        "READFILE",
        "EDIT",
        "NEXTVAL",
        "PG_BACKUP_START",
        "PG_START_BACKUP",
        "PG_STOP_BACKUP",
        "PG_CREATE_PHYSICAL_REPLICATION_SLOT",
        "PG_CREATE_LOGICAL_REPLICATION_SLOT",
        "PG_DROP_REPLICATION_SLOT",
        "PG_REPLICATION_SLOT_ADVANCE",
        "PG_EXPORT_SNAPSHOT",
        "PG_ADVISORY_LOCK",
        "PG_ADVISORY_XACT_LOCK",
        "PG_TRY_ADVISORY_LOCK",
        "PG_TRY_ADVISORY_XACT_LOCK",
        "PG_ADVISORY_LOCK_SHARED",
        "PG_ADVISORY_XACT_LOCK_SHARED",
        "PG_TRY_ADVISORY_LOCK_SHARED",
        "PG_TRY_ADVISORY_XACT_LOCK_SHARED",
        "PG_ADVISORY_UNLOCK",
        "PG_ADVISORY_UNLOCK_SHARED",
        "PG_ADVISORY_UNLOCK_ALL",
        "PG_SLEEP",
        "PG_SLEEP_FOR",
        "PG_SLEEP_UNTIL",
        "SLEEP",
        "BENCHMARK",
        "LO_GET",
        "CURRENT_SETTING",
        "TXID_CURRENT",
        "PG_CURRENT_XACT_ID",
        "READ_CSV",
        "READ_CSV_AUTO",
        "READ_TEXT",
        "READ_BLOB",
        "READ_JSON",
        "READ_JSON_AUTO",
        "READ_JSON_OBJECTS",
        "READ_JSON_OBJECTS_AUTO",
        "READ_NDJSON",
        "READ_NDJSON_AUTO",
        "READ_NDJSON_OBJECTS",
        "READ_PARQUET",
        "READ_XLSX",
        "SNIFF_CSV",
        "GLOB",
    }
)
_DOLLAR_TAG_RE = re.compile(
    r"\$(?:(?:[A-Za-z_]|[^\x00-\x7f])(?:[A-Za-z0-9_]|[^\x00-\x7f])*)?\$"
)
_SQL_WORD_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\b")
_SQL_LINE_BREAKS: frozenset[str] = frozenset({"\n", "\r", "\u0085", "\u2028", "\u2029"})
_FORBIDDEN_QUOTED_IDENTS: frozenset[str] = frozenset(
    {
        "LOAD_EXTENSION",
        "EXEC",
        "EXECUTE",
        "PG_WRITE_FILE",
        "PG_READ_FILE",
        "PG_READ_BINARY_FILE",
        "PG_LS_DIR",
        "LO_EXPORT",
        "LO_IMPORT",
        "LO_FROM_BYTEA",
        "LO_UNLINK",
        "DBLINK",
        "DBLINK_EXEC",
        "PG_TERMINATE_BACKEND",
        "PG_CANCEL_BACKEND",
        "PG_RELOAD_CONF",
        "SET_CONFIG",
        "LOAD_FILE",
        "DBLINK_SEND_QUERY",
        "DBLINK_CONNECT",
        "DBLINK_CONNECT_U",
        "DBLINK_OPEN",
        "PG_FILE_WRITE",
        "PG_FILE_UNLINK",
        "PG_FILE_RENAME",
        "PG_FILE_SYNC",
        "PG_STAT_FILE",
        "PG_LS_LOGDIR",
        "PG_LS_WALDIR",
        "PG_LS_TMPDIR",
        "PG_LS_ARCHIVE_STATUSDIR",
        "PG_ROTATE_LOGFILE",
        "PG_SWITCH_WAL",
        "PG_NOTIFY",
        "LO_PUT",
        "LO_TRUNCATE",
        "LO_TRUNCATE64",
        "LOWRITE",
        "LO_CREATE",
        "LO_CREAT",
        "LO_OPEN",
        "SETVAL",
        "QUERY_TO_XML",
        "QUERY_TO_XML_AND_XMLSCHEMA",
        "QUERY_TO_XMLSCHEMA",
        "CURSOR_TO_XML",
        "CURSOR_TO_XMLSCHEMA",
        "WRITEFILE",
        "READFILE",
        "EDIT",
        "NEXTVAL",
        "PG_BACKUP_START",
        "PG_START_BACKUP",
        "PG_STOP_BACKUP",
        "PG_CREATE_PHYSICAL_REPLICATION_SLOT",
        "PG_CREATE_LOGICAL_REPLICATION_SLOT",
        "PG_DROP_REPLICATION_SLOT",
        "PG_REPLICATION_SLOT_ADVANCE",
        "PG_EXPORT_SNAPSHOT",
        "PG_ADVISORY_LOCK",
        "PG_ADVISORY_XACT_LOCK",
        "PG_TRY_ADVISORY_LOCK",
        "PG_TRY_ADVISORY_XACT_LOCK",
        "PG_ADVISORY_LOCK_SHARED",
        "PG_ADVISORY_XACT_LOCK_SHARED",
        "PG_TRY_ADVISORY_LOCK_SHARED",
        "PG_TRY_ADVISORY_XACT_LOCK_SHARED",
        "PG_ADVISORY_UNLOCK",
        "PG_ADVISORY_UNLOCK_SHARED",
        "PG_ADVISORY_UNLOCK_ALL",
        "PG_SLEEP",
        "PG_SLEEP_FOR",
        "PG_SLEEP_UNTIL",
        "SLEEP",
        "BENCHMARK",
        "LO_GET",
        "CURRENT_SETTING",
        "TXID_CURRENT",
        "PG_CURRENT_XACT_ID",
        "READ_CSV",
        "READ_CSV_AUTO",
        "READ_TEXT",
        "READ_BLOB",
        "READ_JSON",
        "READ_JSON_AUTO",
        "READ_JSON_OBJECTS",
        "READ_JSON_OBJECTS_AUTO",
        "READ_NDJSON",
        "READ_NDJSON_AUTO",
        "READ_NDJSON_OBJECTS",
        "READ_PARQUET",
        "READ_XLSX",
        "SNIFF_CSV",
        "GLOB",
    }
)


def _scan_sql_single_pass(sql: str) -> tuple[str, str]:
    """Single-pass left-to-right SQL lexer.

    Simultaneously handles single-quoted strings (with '' escapes, rejecting
    backslash-escaped quotes, triple-quoted literals, and E'...' backslash escapes),
    double-quoted identifiers (with "" escapes, rejecting backslash-escaped quotes
    and triple-quoted literals), backtick-quoted identifiers (with `` escapes),
    bracket-quoted identifiers (with ]] escapes), PostgreSQL dollar-quoted strings
    ($tag$...$tag$), block comments (/*...*/, rejecting executable /*! comments),
    and line comments (--... terminated only at LF, CRLF, or EOF, rejecting bare CR
    and Unicode line separators as well as unquoted '#' MySQL/BigQuery line-comment
    differentials). Fails closed on any unclosed delimiter or parser differential.

    Returns (cleaned_sql, sanitized_sql) where:
      - cleaned_sql strips comments to spaces while preserving valid string literals.
      - sanitized_sql strips comments to spaces and replaces string literals with
        " '' " and quoted identifiers with " _ident_ " for safe keyword & semicolon checks.
    """
    cleaned_parts: list[str] = []
    sanitized_parts: list[str] = []
    i = 0
    n = len(sql)

    while i < n:
        ch = sql[i]

        # 1. Line comment: -- terminated ONLY at \n, CRLF (\r\n), or EOF.
        # Reject '--' followed by non-ASCII-whitespace (MySQL/MariaDB parser differential:
        # '--1', '--+1', '---1', and '--\u00a0', '--\u2000', '--\u3000').
        # Also reject bare '\r' (not immediately followed by '\n') and Unicode line
        # separators ('\u0085', '\u2028', '\u2029') inside/after '--' (cross-engine
        # SQLite/MySQL/PostgreSQL/BigQuery/DuckDB parser differentials).
        if ch == "-" and i + 1 < n and sql[i + 1] == "-":
            if i + 2 < n and sql[i + 2] not in " \t\n\r\v\f":
                raise GrokobotError(
                    "SQL '--' comment without following ASCII whitespace (MySQL parser differential) forbidden in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            j = i + 2
            while j < n and sql[j] != "\n":
                if sql[j] == "\r":
                    if j + 1 < n and sql[j + 1] == "\n":
                        j += 1  # consume full CRLF together with i = j + 1
                        break
                    raise GrokobotError(
                        "Bare CR ('\\r') inside SQL '--' line comment (PostgreSQL vs SQLite/MySQL parser differential) forbidden in read-only warehouse adapter",
                        error_code="SQL_READ_ONLY_VIOLATION",
                    )
                if sql[j] in ("\u0085", "\u2028", "\u2029"):
                    raise GrokobotError(
                        "Unicode line separator inside SQL '--' line comment (cross-engine parser differential) forbidden in read-only warehouse adapter",
                        error_code="SQL_READ_ONLY_VIOLATION",
                    )
                j += 1
            i = j + 1 if j < n else n
            cleaned_parts.append(" ")
            sanitized_parts.append(" ")
            continue

        # 2. Block comment: /* ... */ (reject MySQL/MariaDB executable conditional comments)
        if ch == "/" and i + 1 < n and sql[i + 1] == "*":
            if (
                (i + 2 < n and sql[i + 2] == "!")
                or (i + 3 < n and sql[i + 2] in ("M", "m") and sql[i + 3] == "!")
            ):
                raise GrokobotError(
                    "Executable conditional SQL comment ('/*!') forbidden in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            end = sql.find("*/", i + 2)
            if end == -1:
                raise GrokobotError(
                    "Unclosed SQL block comment ('/*') forbidden in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            if "/*" in sql[i + 2 : end]:
                raise GrokobotError(
                    "Nested SQL block comment forbidden in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            i = end + 2
            cleaned_parts.append(" ")
            sanitized_parts.append(" ")
            continue

        # Stray closing block comment delimiter outside a comment
        if ch == "*" and i + 1 < n and sql[i + 1] == "/":
            raise GrokobotError(
                "Unexpected SQL block comment terminator ('*/') in read-only warehouse adapter",
                error_code="SQL_READ_ONLY_VIOLATION",
            )

        # Reject unquoted '#' outside string literals/identifiers/comments
        # (closes BigQuery/MySQL '#' line-comment vs quote/block-comment differentials).
        if ch == "#":
            raise GrokobotError(
                "Unquoted '#' (MySQL/BigQuery line-comment differential) forbidden in read-only warehouse adapter",
                error_code="SQL_READ_ONLY_VIOLATION",
            )

        # Reject BigQuery triple-quoted string literals ('''...''' and """...""").
        if ch in ("'", '"') and sql[i : i + 3] in ("'''", '"""'):
            raise GrokobotError(
                f"Triple-quoted SQL string literal ({sql[i : i + 3]}) forbidden in read-only warehouse adapter",
                error_code="SQL_READ_ONLY_VIOLATION",
            )

        # Reject PostgreSQL Unicode escape strings/identifiers (U&'...' / U&"..." / u&'...' / u&"...").
        if (
            ch in ("'", '"')
            and i >= 2
            and sql[i - 1] == "&"
            and sql[i - 2] in ("u", "U")
            and (i == 2 or not (sql[i - 3].isalnum() or sql[i - 3] == "_"))
        ):
            raise GrokobotError(
                f"PostgreSQL Unicode escape SQL token ({sql[i - 2 : i + 1]}) forbidden in read-only warehouse adapter",
                error_code="SQL_READ_ONLY_VIOLATION",
            )

        # 3. Single-quoted string literal: '(?:''|[^'])*' (reject \' MySQL/BigQuery escape differentials)
        if ch == "'":
            is_pg_escape_str = (
                i > 0
                and sql[i - 1] in ("e", "E")
                and (i == 1 or not (sql[i - 2].isalnum() or sql[i - 2] == "_"))
            )
            j = i + 1
            closed = False
            while j < n:
                if is_pg_escape_str and sql[j] == "\\":
                    if j + 1 >= n:
                        break
                    j += 2
                    continue
                if sql[j] == "'":
                    if j + 1 < n and sql[j + 1] == "'":
                        j += 2
                        continue
                    closed = True
                    break
                j += 1
            if not closed:
                raise GrokobotError(
                    "Unclosed single-quoted SQL string literal forbidden in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            if is_pg_escape_str and "\\" in sql[i + 1 : j]:
                raise GrokobotError(
                    "Backslash-escaped E'...' SQL strings are forbidden in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            if "\\'" in sql[i + 1 : j + 1]:
                raise GrokobotError(
                    "Backslash-escaped quote (\\') inside SQL string literal is forbidden in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            cleaned_parts.append(sql[i : j + 1])
            sanitized_parts.append(" '' ")
            i = j + 1
            continue

        # 4. Double-quoted identifier: "(?:""|[^"])*" (reject \" MySQL/BigQuery escape differentials)
        if ch == '"':
            j = i + 1
            closed = False
            while j < n:
                if sql[j] == '"':
                    if j + 1 < n and sql[j + 1] == '"':
                        j += 2
                        continue
                    closed = True
                    break
                j += 1
            if not closed:
                raise GrokobotError(
                    "Unclosed double-quoted SQL identifier forbidden in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            if '\\"' in sql[i + 1 : j + 1]:
                raise GrokobotError(
                    'Backslash-escaped quote (\\") inside double-quoted SQL token is forbidden in read-only warehouse adapter',
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            inner = sql[i + 1 : j].replace('""', '"')
            if inner.strip().upper() in _FORBIDDEN_QUOTED_IDENTS:
                raise GrokobotError(
                    f"Forbidden quoted SQL identifier {inner!r} in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            cleaned_parts.append(sql[i : j + 1])
            sanitized_parts.append(" _ident_ ")
            i = j + 1
            continue

        # 5. Backtick-quoted identifier: `(?:``|[^`])*` (BigQuery / MySQL / SQLite)
        if ch == "`":
            j = i + 1
            closed = False
            while j < n:
                if sql[j] == "`":
                    if j + 1 < n and sql[j + 1] == "`":
                        j += 2
                        continue
                    closed = True
                    break
                j += 1
            if not closed:
                raise GrokobotError(
                    "Unclosed backtick-quoted SQL identifier forbidden in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            inner = sql[i + 1 : j].replace("``", "`")
            if "\\" in inner:
                raise GrokobotError(
                    "Backslash inside backtick-quoted SQL identifier forbidden in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            if (
                any(c in inner for c in ("'", '"', "`", "(", ")", ";", ",", "$", "#", "\\"))
                or any(c in inner for c in _SQL_LINE_BREAKS)
                or "--" in inner
                or "/*" in inner
                or "*/" in inner
            ):
                raise GrokobotError(
                    "Unsafe SQL metacharacters inside backtick-quoted identifier forbidden in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            if inner.strip().upper() in _FORBIDDEN_QUOTED_IDENTS:
                raise GrokobotError(
                    f"Forbidden quoted SQL identifier {inner!r} in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            cleaned_parts.append(sql[i : j + 1])
            sanitized_parts.append(" _ident_ ")
            i = j + 1
            continue

        # 6. Bracket-quoted identifier: [...] (SQLite / MSSQL; ]] escape, no nested '[')
        if ch == "[":
            j = i + 1
            closed = False
            while j < n:
                if sql[j] == "[":
                    raise GrokobotError(
                        "Nested '[' inside bracket-quoted SQL identifier forbidden in read-only warehouse adapter",
                        error_code="SQL_READ_ONLY_VIOLATION",
                    )
                if sql[j] == "]":
                    if j + 1 < n and sql[j + 1] == "]":
                        j += 2
                        continue
                    closed = True
                    break
                j += 1
            if not closed:
                raise GrokobotError(
                    "Unclosed bracket-quoted SQL identifier forbidden in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            inner = sql[i + 1 : j].replace("]]", "]")
            if (
                any(c in inner for c in ("'", '"', "`", "(", ")", ";", ",", "$", "#", "\\"))
                or any(c in inner for c in _SQL_LINE_BREAKS)
                or "--" in inner
                or "/*" in inner
                or "*/" in inner
            ):
                raise GrokobotError(
                    "Unsafe SQL metacharacters inside bracket-quoted identifier forbidden in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            if inner.strip().upper() in _FORBIDDEN_QUOTED_IDENTS:
                raise GrokobotError(
                    f"Forbidden quoted SQL identifier {inner!r} in read-only warehouse adapter",
                    error_code="SQL_READ_ONLY_VIOLATION",
                )
            cleaned_parts.append(sql[i : j + 1])
            sanitized_parts.append(" _ident_ ")
            i = j + 1
            continue

        if ch == "]":
            raise GrokobotError(
                "Unexpected closing ']' outside bracket-quoted SQL identifier in read-only warehouse adapter",
                error_code="SQL_READ_ONLY_VIOLATION",
            )

        # 7. Dollar-quoted string literal: $tag$...$tag$ (matching exact ASCII tag; reject non-ASCII tags)
        if ch == "$":
            tag_match = _DOLLAR_TAG_RE.match(sql, i)
            if tag_match is not None:
                tag = tag_match.group(0)
                if not tag.isascii():
                    raise GrokobotError(
                        f"Non-ASCII dollar-quoted SQL tag ({tag!r}) forbidden in read-only warehouse adapter",
                        error_code="SQL_READ_ONLY_VIOLATION",
                    )
                end = sql.find(tag, tag_match.end())
                if end == -1:
                    raise GrokobotError(
                        f"Unclosed dollar-quoted SQL string ({tag}) forbidden in read-only warehouse adapter",
                        error_code="SQL_READ_ONLY_VIOLATION",
                    )
                cleaned_parts.append(sql[i : end + len(tag)])
                sanitized_parts.append(" '' ")
                i = end + len(tag)
                continue

        cleaned_parts.append(ch)
        sanitized_parts.append(ch)
        i += 1

    return "".join(cleaned_parts).strip(), "".join(sanitized_parts).strip()


def assert_read_only_sql(sql: str) -> str:
    """Strictly validate that a warehouse SQL query is read-only.

    Uses a single-pass left-to-right SQL scanner and allows only single-statement
    SELECT / WITH / EXPLAIN / SHOW queries with zero DDL/DML keywords and zero
    multi-statement semicolons.
    """
    reject_nul(sql, "sql")
    cleaned, sanitized = _scan_sql_single_pass(sql)
    if not cleaned or not sanitized:
        raise GrokobotError(
            "Warehouse SQL query cannot be empty",
            error_code="INVALID_SQL",
        )
    # Allow at most one trailing semicolon outside quotes/comments.
    stripped_tail = sanitized.rstrip()
    if stripped_tail.endswith(";"):
        stripped_tail = stripped_tail[:-1].rstrip()
    if ";" in stripped_tail:
        raise GrokobotError(
            "Multi-statement SQL is forbidden in read-only warehouse adapter",
            error_code="SQL_READ_ONLY_VIOLATION",
        )
    tokens = [tok.upper() for tok in _SQL_WORD_RE.findall(stripped_tail)]
    if not tokens:
        raise GrokobotError(
            "Warehouse SQL query contains no executable statement",
            error_code="INVALID_SQL",
        )
    if tokens[0] not in READ_ONLY_SQL_PREFIXES:
        raise GrokobotError(
            f"Warehouse queries must be read-only ({', '.join(sorted(READ_ONLY_SQL_PREFIXES))}); got {tokens[0]}",
            error_code="SQL_READ_ONLY_VIOLATION",
        )
    if tokens[0] == "EXPLAIN" and "ANALYZE" in tokens:
        raise GrokobotError(
            "EXPLAIN ANALYZE executes the query and is forbidden in read-only warehouse adapter",
            error_code="SQL_READ_ONLY_VIOLATION",
        )
    if re.search(r"\bFOR\s+(?:KEY\s+)?SHARE\b", stripped_tail, re.IGNORECASE):
        raise GrokobotError(
            "Row-locking clause (FOR SHARE / FOR KEY SHARE) is forbidden in read-only warehouse adapter",
            error_code="SQL_READ_ONLY_VIOLATION",
        )
    forbidden_found = sorted(set(tokens) & FORBIDDEN_SQL_KEYWORDS)
    if forbidden_found:
        raise GrokobotError(
            f"Mutating SQL keyword(s) forbidden in read-only warehouse adapter: {', '.join(forbidden_found)}",
            error_code="SQL_READ_ONLY_VIOLATION",
        )
    return cleaned


@dataclass(frozen=True)
class PrimitivePreflight:
    """Honest preflight status for one of the 6 Graphed primitives."""

    primitive: str
    backend: str
    required: bool
    status: PreflightStatus
    mode: str
    configured_providers: tuple[str, ...]
    missing_requirements: tuple[str, ...]
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "primitive": self.primitive,
            "backend": self.backend,
            "required": self.required,
            "status": self.status,
            "mode": self.mode,
            "configured_providers": list(self.configured_providers),
            "missing_requirements": list(self.missing_requirements),
            "detail": self.detail,
        }


@dataclass(frozen=True)
class PrimitiveResult:
    """Honest execution result for one primitive operation."""

    primitive: str
    backend: str
    status: InvokeStatus
    send_executed: bool
    data: dict[str, Any]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "primitive": self.primitive,
            "backend": self.backend,
            "status": self.status,
            "send_executed": self.send_executed,
            "data": self.data,
            "reason": self.reason,
        }


class BaseAdapter(ABC):
    """Abstract 6-primitive adapter with deterministic DI hooks."""

    backend_name: str = "base"

    def __init__(
        self,
        *,
        env: Mapping[str, str] | None = None,
        which: Callable[[str], str | None] | None = None,
        command_runner: Callable[[list[str]], tuple[int, str, str]] | None = None,
        local_storage_dir: Path | None = None,
    ) -> None:
        self._env: dict[str, str] = dict(os.environ if env is None else env)
        self._which: Callable[[str], str | None] = shutil.which if which is None else which
        self._command_runner = command_runner
        self._local_storage_dir = local_storage_dir
        self._fakes: dict[str, Callable[..., dict[str, Any]]] = {}

    def _has_env(self, key: str) -> bool:
        val = self._env.get(key)
        return isinstance(val, str) and bool(val.strip())

    def set_fake_primitive(
        self,
        primitive: str,
        fn: Callable[..., dict[str, Any]] | None,
    ) -> None:
        if primitive not in CANONICAL_PRIMITIVES:
            raise GrokobotError(
                f"Unknown primitive for fake hook: {primitive!r}",
                error_code="INVALID_PRIMITIVE",
            )
        if fn is None:
            self._fakes.pop(primitive, None)
        else:
            self._fakes[primitive] = fn

    def set_fake_tools(self, fn: Callable[..., dict[str, Any]] | None) -> None:
        self.set_fake_primitive("tools", fn)

    def set_fake_llm(self, fn: Callable[..., dict[str, Any]] | None) -> None:
        self.set_fake_primitive("llm", fn)

    def set_fake_connections(self, fn: Callable[..., dict[str, Any]] | None) -> None:
        self.set_fake_primitive("connections", fn)

    def set_fake_warehouse(self, fn: Callable[..., dict[str, Any]] | None) -> None:
        self.set_fake_primitive("warehouse", fn)

    def set_fake_storage(self, fn: Callable[..., dict[str, Any]] | None) -> None:
        self.set_fake_primitive("storage", fn)

    def set_fake_runtime(self, fn: Callable[..., dict[str, Any]] | None) -> None:
        self.set_fake_primitive("runtime", fn)

    def clear_fakes(self) -> None:
        self._fakes.clear()

    @abstractmethod
    def probe_tools(
        self,
        *,
        required_providers: Sequence[str] = (),
        local_bins: Sequence[str] = (),
        required: bool = True,
    ) -> PrimitivePreflight:
        """Probe tools capability without side effects."""

    @abstractmethod
    def probe_llm(self, *, required: bool = True) -> PrimitivePreflight:
        """Probe LLM capability without side effects."""

    @abstractmethod
    def probe_connections(
        self,
        *,
        toolkits: Sequence[str] = (),
        required: bool = True,
    ) -> PrimitivePreflight:
        """Probe OAuth / MCP connections capability without side effects."""

    @abstractmethod
    def probe_warehouse(self, *, required: bool = True) -> PrimitivePreflight:
        """Probe read-only warehouse capability without side effects."""

    @abstractmethod
    def probe_storage(
        self,
        *,
        require_remote: bool = False,
        required: bool = True,
    ) -> PrimitivePreflight:
        """Probe local or remote storage capability without side effects."""

    @abstractmethod
    def probe_runtime(
        self,
        *,
        require_hosted: bool = False,
        required: bool = True,
        graphed_only: bool = False,
    ) -> PrimitivePreflight:
        """Probe local or hosted runtime capability without side effects."""

    def run_tool(
        self,
        tool_id: str,
        payload: dict[str, Any],
        *,
        connection: str | None = None,
    ) -> PrimitiveResult:
        reject_nul(tool_id, "tool_id")
        fake = self._fakes.get("tools")
        if fake is not None:
            result_data = fake(tool_id=tool_id, payload=payload, connection=connection)
            return PrimitiveResult(
                primitive="tools",
                backend=self.backend_name,
                status="EXECUTED_FAKE",
                send_executed=False,
                data=dict(result_data),
                reason="Executed via injected tools fake (zero live network calls).",
            )
        probe = self.probe_tools(required_providers=(tool_id,), required=True)
        return PrimitiveResult(
            primitive="tools",
            backend=self.backend_name,
            status="UNAVAILABLE",
            send_executed=False,
            data={"tool_id": tool_id, "missing_requirements": list(probe.missing_requirements)},
            reason=(
                probe.detail
                if probe.status == "UNAVAILABLE"
                else "External live tool dispatch is disabled in offline pure-stdlib Gate-D runtime."
            ),
        )

    def invoke_llm(
        self,
        *,
        system: str,
        prompt: str,
        model: str | None = None,
    ) -> PrimitiveResult:
        reject_nul(system, "system")
        reject_nul(prompt, "prompt")
        fake = self._fakes.get("llm")
        if fake is not None:
            result_data = fake(system=system, prompt=prompt, model=model)
            return PrimitiveResult(
                primitive="llm",
                backend=self.backend_name,
                status="EXECUTED_FAKE",
                send_executed=False,
                data=dict(result_data),
                reason="Executed via injected LLM fake (zero live network calls).",
            )
        probe = self.probe_llm(required=True)
        return PrimitiveResult(
            primitive="llm",
            backend=self.backend_name,
            status="UNAVAILABLE",
            send_executed=False,
            data={"model": model, "missing_requirements": list(probe.missing_requirements)},
            reason=(
                probe.detail
                if probe.status == "UNAVAILABLE"
                else "External LLM HTTP transport is disabled in offline pure-stdlib Gate-D runtime."
            ),
        )

    def list_connections(self, *, toolkits: Sequence[str] = ()) -> PrimitiveResult:
        fake = self._fakes.get("connections")
        if fake is not None:
            result_data = fake(toolkits=list(toolkits))
            return PrimitiveResult(
                primitive="connections",
                backend=self.backend_name,
                status="EXECUTED_FAKE",
                send_executed=False,
                data=dict(result_data),
                reason="Executed via injected connections fake (zero live network calls).",
            )
        probe = self.probe_connections(toolkits=toolkits, required=True)
        return PrimitiveResult(
            primitive="connections",
            backend=self.backend_name,
            status="UNAVAILABLE",
            send_executed=False,
            data={"toolkits": list(toolkits), "missing_requirements": list(probe.missing_requirements)},
            reason=(
                probe.detail
                if probe.status == "UNAVAILABLE"
                else "External OAuth connection transport is disabled in offline pure-stdlib Gate-D runtime."
            ),
        )

    def query_warehouse(self, sql: str) -> PrimitiveResult:
        cleaned_sql = assert_read_only_sql(sql)
        fake = self._fakes.get("warehouse")
        if fake is not None:
            result_data = fake(sql=cleaned_sql)
            return PrimitiveResult(
                primitive="warehouse",
                backend=self.backend_name,
                status="EXECUTED_FAKE",
                send_executed=False,
                data=dict(result_data),
                reason="Executed read-only SQL via injected warehouse fake.",
            )
        probe = self.probe_warehouse(required=True)
        return PrimitiveResult(
            primitive="warehouse",
            backend=self.backend_name,
            status="UNAVAILABLE",
            send_executed=False,
            data={"sql": cleaned_sql, "missing_requirements": list(probe.missing_requirements)},
            reason=(
                probe.detail
                if probe.status == "UNAVAILABLE"
                else "Live warehouse database driver is not attached in offline pure-stdlib Gate-D runtime."
            ),
        )

    def put_storage(
        self,
        key: str,
        content: bytes,
        *,
        remote: bool = False,
    ) -> PrimitiveResult:
        reject_nul(key, "storage_key")
        fake = self._fakes.get("storage")
        if fake is not None:
            result_data = fake(key=key, content=content, remote=remote)
            return PrimitiveResult(
                primitive="storage",
                backend=self.backend_name,
                status="EXECUTED_FAKE",
                send_executed=False,
                data=dict(result_data),
                reason="Executed via injected storage fake.",
            )
        if not remote and self.backend_name == "grokobot" and self._local_storage_dir is not None:
            base_dir = validate_safe_external_dir(
                self._local_storage_dir,
                field_name="local_storage_dir",
                must_exist=False,
            )
            try:
                base_dir.mkdir(parents=True, exist_ok=True)
            except OSError as exc:
                raise GrokobotError(
                    f"Unable to prepare local storage directory {base_dir}: {exc}",
                    error_code="UNSAFE_PATH",
                ) from exc
            target = resolve_safe_child(base_dir, key, field_name="storage_key")
            rel_parts = target.relative_to(base_dir).parts
            cur = base_dir
            for part in rel_parts[:-1]:
                cur = cur / part
                try:
                    cur_is_link = cur.is_symlink()
                    cur_exists = cur.exists() if not cur_is_link else True
                    cur_is_dir = cur.is_dir() if (cur_exists and not cur_is_link) else False
                except OSError as exc:
                    raise GrokobotError(
                        f"Unable to inspect local storage directory path {cur}: {exc}",
                        error_code="UNSAFE_PATH",
                    ) from exc
                if cur_is_link:
                    raise GrokobotError(
                        f"Symlink component forbidden inside local storage directory: {cur}",
                        error_code="SYMLINK_FORBIDDEN",
                    )
                if cur_exists and not cur_is_dir:
                    raise GrokobotError(
                        f"Storage parent path exists and is not a directory: {cur}",
                        error_code="UNSAFE_PATH",
                    )
            try:
                target_exists = target.exists()
                target_is_file = target.is_file() if target_exists else False
            except OSError as exc:
                raise GrokobotError(
                    f"Unable to inspect local storage target {key!r}: {exc}",
                    error_code="UNSAFE_PATH",
                ) from exc
            if target_exists and not target_is_file:
                raise GrokobotError(
                    f"Storage target exists and is not a regular file: {key!r}",
                    error_code="UNSAFE_PATH",
                )
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
            except OSError as exc:
                raise GrokobotError(
                    f"Unable to write local storage artifact {key!r}: {exc}",
                    error_code="UNSAFE_PATH",
                ) from exc
            return PrimitiveResult(
                primitive="storage",
                backend=self.backend_name,
                status="AVAILABLE",
                send_executed=False,
                data={"path": str(target), "bytes": len(content)},
                reason="Stored artifact in local Gate-D draft storage.",
            )
        probe = self.probe_storage(require_remote=remote, required=True)
        return PrimitiveResult(
            primitive="storage",
            backend=self.backend_name,
            status="UNAVAILABLE",
            send_executed=False,
            data={"key": key, "missing_requirements": list(probe.missing_requirements)},
            reason=(
                probe.detail
                if probe.status == "UNAVAILABLE"
                else "Remote S3 object upload is disabled in offline pure-stdlib Gate-D runtime."
            ),
        )

    def runtime_info(self, *, require_hosted: bool = False) -> PrimitiveResult:
        fake = self._fakes.get("runtime")
        if fake is not None:
            result_data = fake(require_hosted=require_hosted)
            return PrimitiveResult(
                primitive="runtime",
                backend=self.backend_name,
                status="EXECUTED_FAKE",
                send_executed=False,
                data=dict(result_data),
                reason="Executed via injected runtime fake.",
            )
        probe = self.probe_runtime(require_hosted=require_hosted, required=True)
        return PrimitiveResult(
            primitive="runtime",
            backend=self.backend_name,
            status="AVAILABLE" if probe.status == "AVAILABLE" else "UNAVAILABLE",
            send_executed=False,
            data={"mode": probe.mode, "missing_requirements": list(probe.missing_requirements)},
            reason=probe.detail,
        )

    def preflight_skill(
        self,
        skill_meta: Mapping[str, Any],
        *,
        action: str,
    ) -> dict[str, Any]:
        """Run honest read-only preflight across all 6 canonical primitives."""
        reqs = skill_meta.get("primitive_requirements", {})
        tools_req = reqs.get("tools", {})
        llm_req = reqs.get("llm", {})
        conn_req = reqs.get("connections", {})
        wh_req = reqs.get("warehouse", {})
        stor_req = reqs.get("storage", {})
        rt_req = reqs.get("runtime", {})

        is_outward = action not in ("read", "draft")
        tools_probe = self.probe_tools(
            required_providers=tools_req.get("providers", ()),
            local_bins=tools_req.get("local_bins", ()),
            required=bool(tools_req.get("required", False)),
        )
        llm_probe = self.probe_llm(required=bool(llm_req.get("required", False)))
        conn_probe = self.probe_connections(
            toolkits=conn_req.get("toolkits", ()),
            required=bool(conn_req.get("required", False) or (is_outward and conn_req.get("toolkits"))),
        )
        wh_probe = self.probe_warehouse(required=bool(wh_req.get("required", False)))
        stor_probe = self.probe_storage(
            require_remote=bool(stor_req.get("require_remote", False)),
            required=bool(stor_req.get("required", False)),
        )
        rt_probe = self.probe_runtime(
            require_hosted=bool(rt_req.get("require_hosted", False)),
            required=bool(rt_req.get("required", False) or self.backend_name == "graphed"),
            graphed_only=bool(
                rt_req.get("graphed_only", False) or skill_meta.get("slug") == "feedback"
            ),
        )

        probes = {
            "tools": tools_probe,
            "llm": llm_probe,
            "connections": conn_probe,
            "warehouse": wh_probe,
            "storage": stor_probe,
            "runtime": rt_probe,
        }

        missing: list[str] = []
        any_unavailable = False
        any_available = False
        for name in CANONICAL_PRIMITIVES:
            probe = probes[name]
            if probe.status == "UNAVAILABLE":
                any_unavailable = True
                for item in probe.missing_requirements:
                    if item not in missing:
                        missing.append(item)
            elif probe.status == "AVAILABLE":
                any_available = True

        if any_unavailable:
            overall_status = "UNAVAILABLE"
        elif any_available:
            overall_status = "AVAILABLE"
        else:
            overall_status = "SKIP"

        return {
            "backend": self.backend_name,
            "skill": str(skill_meta.get("slug", "")),
            "portability_tier": skill_meta.get("portability_tier"),
            "action": action,
            "overall_status": overall_status,
            "skip_is_not_pass": True,
            "missing_requirements": missing,
            "primitives": {name: probes[name].to_dict() for name in CANONICAL_PRIMITIVES},
        }

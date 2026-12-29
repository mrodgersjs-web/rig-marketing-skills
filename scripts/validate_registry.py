#!/usr/bin/env python3
"""Deterministic stdlib-only registry validator for rig-marketing-skills.

Validates:
  1. index.json (version == 1, scaffolds including base@0.2.0, skills schema, thumbnails)
  2. catalog-copy.json (required fields, non-empty themes, optional bool flags)
  3. skills/ directory parity with index.json and catalog-copy.json
  4. skills/<slug>/SKILL.md YAML frontmatter (stdlib parser; name == slug; 1..1024 char description)
  5. AGENTS.md (< 60 lines, non-empty)
  6. CLAUDE.md and GEMINI.md (strictly 1 non-empty line referencing AGENTS.md)
  7. LICENSE (retains Graphed Inc. + MIT License text)
  8. pack.json (rig.pack.v1 schema + rigmarket policy safety checks)
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

# Regex constants
KEBAB_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
PACK_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+$")
SECTION_RE = re.compile(r"^#{1,6} ")
ENV_NAME_RE = re.compile(r"^[A-Z_][A-Z0-9_]*$")
TEST_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")
KEY_LINE_RE = re.compile(r"^([A-Za-z0-9_.-]+):(?:([ \t]+)(.*)|[ \t]*)$")
BLOCK_HEADER_RE = re.compile(r"^([|>])([+-]?)([1-9]?)([+-]?)(?:[ \t]+(?:#.*)?)?$")
PLAIN_COLON_RE = re.compile(r":[ \t]")

# rigmarket/policy.py safety constants
BUILTIN_ALLOWED_COMMANDS = frozenset({"{python}"})
ALLOWED_PYTHON_MODULES = frozenset({"rigmarket.checks"})
FORBIDDEN_COMMANDS = frozenset(
    {
        "sh",
        "bash",
        "zsh",
        "dash",
        "fish",
        "env",
        "xargs",
        "eval",
        "exec",
        "perl",
        "ruby",
        "node",
        "deno",
        "bun",
        "php",
        "lua",
        "osascript",
        "pwsh",
        "powershell",
        "cmd",
        "rm",
        "rmdir",
        "unlink",
        "shred",
        "dd",
        "mv",
        "cp",
        "ln",
        "chmod",
        "chown",
        "sudo",
        "su",
        "find",
        "kill",
        "crontab",
        "curl",
        "wget",
        "nc",
        "ncat",
        "netcat",
        "socat",
        "ssh",
        "scp",
        "sftp",
        "rsync",
        "ftp",
        "telnet",
        "git",
        "pip",
        "pip3",
        "npm",
        "npx",
        "uv",
        "gh",
    }
)
FORBIDDEN_ENV_EXACT = frozenset({"PATH", "HOME", "TMPDIR", "PYTHONPATH"})
FORBIDDEN_ENV_PREFIXES = ("PYTHON", "LD_", "DYLD_")

DOUBLE_QUOTE_ESCAPES = {
    '"': '"',
    "\\": "\\",
    "/": "/",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "b": "\b",
    "f": "\f",
    "a": "\a",
    "v": "\v",
    "e": "\x1b",
    " ": " ",
}


class FrontmatterError(ValueError):
    """Raised when SKILL.md YAML frontmatter is missing or malformed."""


def _check_trailing_comment(tail: str, line_no: int) -> None:
    if not tail or re.fullmatch(r"[ \t]*", tail):
        return
    if not re.match(r"^[ \t]+#", tail):
        raise FrontmatterError(f"line {line_no}: unexpected trailing content: {tail.strip()!r}")


def _parse_double_quoted(lines: list[str], start_idx: int, raw: str) -> tuple[str, int]:
    """Parse a double-quoted YAML scalar starting at raw[0] == '\"'."""
    out: list[str] = []
    idx = start_idx
    pos = 1
    cur = raw

    while True:
        while pos < len(cur):
            ch = cur[pos]
            if ch == '"':
                _check_trailing_comment(cur[pos + 1 :], idx + 2)
                return "".join(out), idx + 1
            if ch == "\\":
                pos += 1
                if pos >= len(cur):
                    # Escaped line break continues onto next indented line
                    if idx + 1 >= len(lines):
                        raise FrontmatterError(f"line {idx + 2}: unclosed double-quoted scalar")
                    nxt = lines[idx + 1]
                    if nxt.startswith("\t"):
                        raise FrontmatterError(f"line {idx + 3}: tab indentation not allowed in YAML")
                    if nxt and not nxt.startswith(" "):
                        raise FrontmatterError(f"line {idx + 2}: unclosed double-quoted scalar")
                    idx += 1
                    cur = nxt.lstrip(" ")
                    pos = 0
                    continue
                esc = cur[pos]
                if esc in DOUBLE_QUOTE_ESCAPES:
                    out.append(DOUBLE_QUOTE_ESCAPES[esc])
                    pos += 1
                elif esc == "0":
                    raise FrontmatterError(f"line {idx + 2}: NUL escape '\\0' not allowed in frontmatter")
                elif esc == "x":
                    hex_str = cur[pos + 1 : pos + 3]
                    if len(hex_str) != 2 or not re.fullmatch(r"[0-9A-Fa-f]{2}", hex_str):
                        raise FrontmatterError(f"line {idx + 2}: invalid \\x escape")
                    cp = int(hex_str, 16)
                    if cp == 0:
                        raise FrontmatterError(f"line {idx + 2}: NUL code point U+0000 not allowed in \\x escape")
                    out.append(chr(cp))
                    pos += 3
                elif esc == "u":
                    hex_str = cur[pos + 1 : pos + 5]
                    if len(hex_str) != 4 or not re.fullmatch(r"[0-9A-Fa-f]{4}", hex_str):
                        raise FrontmatterError(f"line {idx + 2}: invalid \\u escape")
                    cp = int(hex_str, 16)
                    if cp == 0 or cp > 0x10FFFF or 0xD800 <= cp <= 0xDFFF:
                        raise FrontmatterError(f"line {idx + 2}: invalid Unicode code point U+{cp:04X} in \\u escape")
                    out.append(chr(cp))
                    pos += 5
                elif esc == "U":
                    hex_str = cur[pos + 1 : pos + 9]
                    if len(hex_str) != 8 or not re.fullmatch(r"[0-9A-Fa-f]{8}", hex_str):
                        raise FrontmatterError(f"line {idx + 2}: invalid \\U escape")
                    cp = int(hex_str, 16)
                    if cp == 0 or cp > 0x10FFFF or 0xD800 <= cp <= 0xDFFF:
                        raise FrontmatterError(f"line {idx + 2}: invalid Unicode code point U+{cp:04X} in \\U escape")
                    out.append(chr(cp))
                    pos += 9
                else:
                    raise FrontmatterError(f"line {idx + 2}: unknown escape sequence '\\{esc}'")
            else:
                out.append(ch)
                pos += 1

        # Reached end of line without closing quote; allow indented continuation only
        if idx + 1 >= len(lines):
            raise FrontmatterError(f"line {idx + 2}: unclosed double-quoted scalar")
        nxt = lines[idx + 1]
        if nxt.startswith("\t"):
            raise FrontmatterError(f"line {idx + 3}: tab indentation not allowed in YAML")
        if nxt != "" and not nxt.startswith(" "):
            raise FrontmatterError(f"line {idx + 2}: unclosed double-quoted scalar")
        idx += 1
        if nxt.strip() == "":
            out.append("\n")
            cur = ""
        else:
            if not out or out[-1] != "\n":
                out.append(" ")
            cur = nxt.lstrip(" ")
        pos = 0


def _parse_single_quoted(lines: list[str], start_idx: int, raw: str) -> tuple[str, int]:
    """Parse a single-quoted YAML scalar starting at raw[0] == \"'\"."""
    out: list[str] = []
    idx = start_idx
    pos = 1
    cur = raw

    while True:
        while pos < len(cur):
            ch = cur[pos]
            if ch == "'":
                if pos + 1 < len(cur) and cur[pos + 1] == "'":
                    out.append("'")
                    pos += 2
                    continue
                _check_trailing_comment(cur[pos + 1 :], idx + 2)
                return "".join(out), idx + 1
            out.append(ch)
            pos += 1

        if idx + 1 >= len(lines):
            raise FrontmatterError(f"line {idx + 2}: unclosed single-quoted scalar")
        nxt = lines[idx + 1]
        if nxt.startswith("\t"):
            raise FrontmatterError(f"line {idx + 3}: tab indentation not allowed in YAML")
        if nxt != "" and not nxt.startswith(" "):
            raise FrontmatterError(f"line {idx + 2}: unclosed single-quoted scalar")
        idx += 1
        if nxt.strip() == "":
            out.append("\n")
            cur = ""
        else:
            if not out or out[-1] != "\n":
                out.append(" ")
            cur = nxt.lstrip(" ")
        pos = 0


def _parse_inline_scalar(raw: str, line_no: int) -> Any:
    """Parse a single-line scalar inside a flow sequence or block list item."""
    val = raw.strip()
    if not val:
        return ""
    if val.startswith('"'):
        parsed, _ = _parse_double_quoted([val], 0, val)
        return parsed
    if val.startswith("'"):
        parsed, _ = _parse_single_quoted([val], 0, val)
        return parsed
    if PLAIN_COLON_RE.search(val) or val.endswith(":"):
        raise FrontmatterError(f"line {line_no}: ambiguous ':' in unquoted scalar: {val!r}")
    low = val.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    if low in ("null", "~"):
        return None
    return val


def _parse_flow_list(raw: str, line_no: int) -> list[Any]:
    """Parse a single-line YAML inline flow list like [a, "b, c", 'd']."""
    in_dq = False
    in_sq = False
    escaped = False
    close_idx = -1
    i = 1
    while i < len(raw):
        ch = raw[i]
        if in_dq:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_dq = False
        elif in_sq:
            if ch == "'":
                if i + 1 < len(raw) and raw[i + 1] == "'":
                    i += 2
                    continue
                in_sq = False
        else:
            if ch == '"':
                in_dq = True
            elif ch == "'":
                in_sq = True
            elif ch == "#" and (i == 1 or raw[i - 1] in (" ", "\t")):
                break
            elif ch == "]":
                close_idx = i
                break
        i += 1

    if close_idx < 0:
        raise FrontmatterError(f"line {line_no}: unclosed inline flow list")
    _check_trailing_comment(raw[close_idx + 1 :], line_no)

    inner = raw[1:close_idx].strip()
    if not inner:
        return []

    items: list[str] = []
    cur: list[str] = []
    in_dq = False
    in_sq = False
    escaped = False
    i = 0
    while i < len(inner):
        ch = inner[i]
        if in_dq:
            cur.append(ch)
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_dq = False
        elif in_sq:
            cur.append(ch)
            if ch == "'":
                if i + 1 < len(inner) and inner[i + 1] == "'":
                    cur.append("'")
                    i += 2
                    continue
                in_sq = False
        else:
            if ch == '"':
                in_dq = True
                cur.append(ch)
            elif ch == "'":
                in_sq = True
                cur.append(ch)
            elif ch == ",":
                item_str = "".join(cur).strip()
                if not item_str:
                    raise FrontmatterError(f"line {line_no}: empty item in inline flow list")
                items.append(item_str)
                cur = []
            else:
                cur.append(ch)
        i += 1

    last_item = "".join(cur).strip()
    if last_item:
        items.append(last_item)

    return [_parse_inline_scalar(it, line_no) for it in items]


def _parse_block_scalar(lines: list[str], header_idx: int, header_raw: str) -> tuple[str, int]:
    """Parse a literal (|) or folded (>) YAML block scalar."""
    m = BLOCK_HEADER_RE.fullmatch(header_raw)
    if not m:
        raise FrontmatterError(f"line {header_idx + 2}: invalid block scalar header {header_raw!r}")
    style, chomp1, indent_digit, chomp2 = m.groups()
    if chomp1 and chomp2:
        raise FrontmatterError(f"line {header_idx + 2}: conflicting chomping indicators in {header_raw!r}")
    chomp = chomp1 or chomp2 or "clip"
    explicit_indent = int(indent_digit) if indent_digit else None

    block_lines: list[str] = []
    i = header_idx + 1
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("\t"):
            raise FrontmatterError(f"line {i + 2}: tab indentation not allowed in YAML")
        if ln.strip() == "":
            block_lines.append(ln)
            i += 1
            continue
        leading = len(ln) - len(ln.lstrip(" "))
        if leading == 0:
            break
        if explicit_indent is not None and leading < explicit_indent:
            break
        block_lines.append(ln)
        i += 1

    # Determine indentation level
    indent = explicit_indent
    if indent is None:
        for ln in block_lines:
            if ln.strip() != "":
                indent = len(ln) - len(ln.lstrip(" "))
                break

    if indent is None:
        # Only blank lines (or empty block)
        if chomp == "+":
            return "\n" * len(block_lines), i
        return "", i

    # Trim trailing blank lines for chomp handling while counting them
    trailing_blanks = 0
    while block_lines and block_lines[-1].strip() == "":
        block_lines.pop()
        trailing_blanks += 1

    if not block_lines:
        return ("\n" * trailing_blanks) if chomp == "+" else "", i

    stripped_lines: list[str] = []
    for ln in block_lines:
        if ln.strip() == "":
            stripped_lines.append("")
        else:
            if len(ln) - len(ln.lstrip(" ")) < indent:
                raise FrontmatterError(f"line {header_idx + 2}: inconsistent block scalar indentation")
            stripped_lines.append(ln[indent:])

    if style == "|":
        content = "\n".join(stripped_lines)
    else:
        # Folded block scalar (>): fold consecutive non-empty base-indented lines with spaces
        parts: list[str] = []
        prev_was_normal = False
        pending_blanks = 0
        for ln in stripped_lines:
            if ln == "":
                pending_blanks += 1
                prev_was_normal = False
                continue
            is_more_indented = ln.startswith(" ")
            if not parts:
                if pending_blanks > 0:
                    parts.append("\n" * pending_blanks + ln)
                    pending_blanks = 0
                else:
                    parts.append(ln)
            elif pending_blanks > 0:
                # Preserve blank lines: 1 blank line -> single newline (if preceded by normal) or +1 for more-indented
                parts.append("\n" * pending_blanks + ln)
                pending_blanks = 0
            elif is_more_indented or not prev_was_normal:
                parts.append("\n" + ln)
            else:
                parts.append(" " + ln)
            prev_was_normal = not is_more_indented
        content = "".join(parts)

    if chomp == "-":
        return content, i
    if chomp == "+":
        return content + ("\n" * (1 + trailing_blanks)), i
    # Default "clip"
    return (content + "\n") if content else "", i


def _strip_inline_comment(val: str) -> str:
    if val.lstrip(" \t").startswith("#"):
        return ""
    return re.sub(r"[ \t]+#.*$", "", val).rstrip()


def parse_frontmatter(text: str) -> dict[str, Any]:
    """Parse YAML frontmatter from a SKILL.md document using Python stdlib only."""
    if "\x00" in text:
        raise FrontmatterError("NUL byte found in frontmatter document")
    if text.startswith("\ufeff"):
        text = text[1:]
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    lines = normalized.split("\n")

    if len(lines) < 3 or not re.fullmatch(r"---[ \t]*", lines[0]):
        raise FrontmatterError("missing opening '---' delimiter on line 1")

    end_idx = -1
    for idx in range(1, len(lines)):
        if re.fullmatch(r"---[ \t]*", lines[idx]):
            end_idx = idx
            break
    if end_idx < 0:
        raise FrontmatterError("missing closing '---' delimiter")

    fm_lines = lines[1:end_idx]
    if not any(ln.strip() and not ln.lstrip().startswith("#") for ln in fm_lines):
        raise FrontmatterError("empty frontmatter")

    data: dict[str, Any] = {}
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        line_no = i + 2
        if not line.strip() or line.lstrip().startswith("#"):
            i += 1
            continue
        if line.startswith("\t"):
            raise FrontmatterError(f"line {line_no}: tab indentation not allowed in YAML")
        if line.startswith(" "):
            raise FrontmatterError(f"line {line_no}: unexpected top-level indentation")

        m = KEY_LINE_RE.match(line)
        if not m:
            raise FrontmatterError(f"line {line_no}: invalid YAML mapping line: {line!r}")

        key = m.group(1)
        if key in data:
            raise FrontmatterError(f"line {line_no}: duplicate key {key!r}")

        raw_val = (m.group(3) or "").lstrip(" \t")

        if raw_val.startswith('"'):
            val, i = _parse_double_quoted(fm_lines, i, raw_val)
            data[key] = val
            continue

        if raw_val.startswith("'"):
            val, i = _parse_single_quoted(fm_lines, i, raw_val)
            data[key] = val
            continue

        if raw_val.startswith("|") or raw_val.startswith(">"):
            val, i = _parse_block_scalar(fm_lines, i, raw_val)
            data[key] = val
            continue

        if raw_val.startswith("["):
            data[key] = _parse_flow_list(raw_val, line_no)
            i += 1
            continue

        if raw_val == "" or raw_val.startswith("#"):
            # Look ahead for indented block list or 1-level nested mapping
            j = i + 1
            while j < len(fm_lines) and (not fm_lines[j].strip() or fm_lines[j].lstrip().startswith("#")):
                j += 1
            if j >= len(fm_lines):
                data[key] = None
                i = j
                continue
            nxt = fm_lines[j]
            if nxt.startswith("\t"):
                raise FrontmatterError(f"line {j + 2}: tab indentation not allowed in YAML")
            indent = len(nxt) - len(nxt.lstrip(" "))
            if indent == 0:
                data[key] = None
                i += 1
                continue

            stripped_nxt = nxt[indent:]
            if stripped_nxt == "-" or stripped_nxt.startswith("- "):
                items: list[Any] = []
                k = j
                while k < len(fm_lines):
                    ln = fm_lines[k]
                    if not ln.strip() or ln.lstrip().startswith("#"):
                        k += 1
                        continue
                    if ln.startswith("\t"):
                        raise FrontmatterError(f"line {k + 2}: tab indentation not allowed in YAML")
                    cur_indent = len(ln) - len(ln.lstrip(" "))
                    if cur_indent == 0:
                        break
                    if cur_indent != indent:
                        raise FrontmatterError(f"line {k + 2}: inconsistent list indentation")
                    body = ln[indent:]
                    if not (body == "-" or body.startswith("- ")):
                        raise FrontmatterError(f"line {k + 2}: expected '-' list item")
                    item_raw = body[2:].strip() if body.startswith("- ") else ""
                    if not (item_raw.startswith('"') or item_raw.startswith("'")):
                        item_raw = _strip_inline_comment(item_raw)
                    items.append(_parse_inline_scalar(item_raw, k + 2))
                    k += 1
                data[key] = items
                i = k
                continue

            # 1-level nested mapping
            nested: dict[str, Any] = {}
            k = j
            while k < len(fm_lines):
                ln = fm_lines[k]
                if not ln.strip() or ln.lstrip().startswith("#"):
                    k += 1
                    continue
                if ln.startswith("\t"):
                    raise FrontmatterError(f"line {k + 2}: tab indentation not allowed in YAML")
                cur_indent = len(ln) - len(ln.lstrip(" "))
                if cur_indent == 0:
                    break
                if cur_indent != indent:
                    raise FrontmatterError(f"line {k + 2}: inconsistent nested mapping indentation")
                sub_m = KEY_LINE_RE.match(ln[indent:])
                if not sub_m:
                    raise FrontmatterError(f"line {k + 2}: invalid nested YAML mapping line")
                sub_k = sub_m.group(1)
                if sub_k in nested:
                    raise FrontmatterError(f"line {k + 2}: duplicate nested key {sub_k!r}")
                sub_v_raw = (sub_m.group(3) or "").lstrip(" \t")
                if sub_v_raw.startswith('"'):
                    sub_v, k = _parse_double_quoted(fm_lines, k, sub_v_raw)
                    nested[sub_k] = sub_v
                    continue
                if sub_v_raw.startswith("'"):
                    sub_v, k = _parse_single_quoted(fm_lines, k, sub_v_raw)
                    nested[sub_k] = sub_v
                    continue
                if sub_v_raw.startswith("["):
                    nested[sub_k] = _parse_flow_list(sub_v_raw, k + 2)
                    k += 1
                    continue
                cleaned = _strip_inline_comment(sub_v_raw)
                nested[sub_k] = _parse_inline_scalar(cleaned, k + 2) if cleaned else None
                k += 1
            data[key] = nested
            i = k
            continue

        # Plain unquoted scalar (with optional indented continuation lines)
        val_parts = [_strip_inline_comment(raw_val)]
        if PLAIN_COLON_RE.search(val_parts[0]) or val_parts[0].endswith(":"):
            raise FrontmatterError(f"line {line_no}: unquoted ':' in plain scalar for key {key!r}")
        i += 1
        while i < len(fm_lines):
            ln = fm_lines[i]
            if not ln.strip():
                break
            if ln.startswith("\t"):
                raise FrontmatterError(f"line {i + 2}: tab indentation not allowed in YAML")
            if not ln.startswith(" "):
                break
            cont = _strip_inline_comment(ln.strip())
            if cont.startswith("#") or not cont:
                i += 1
                continue
            if PLAIN_COLON_RE.search(cont) or cont.endswith(":"):
                raise FrontmatterError(f"line {i + 2}: unquoted ':' in continuation line for key {key!r}")
            val_parts.append(cont)
            i += 1
        combined = " ".join(p for p in val_parts if p)
        low = combined.lower()
        if low == "true":
            data[key] = True
        elif low == "false":
            data[key] = False
        elif low in ("null", "~"):
            data[key] = None
        else:
            data[key] = combined

    return data


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-RFC-8259 JSON constant forbidden: {token}")


def _load_json(path: Path, label: str, errors: list[str]) -> Any | None:
    try:
        if path.is_symlink():
            errors.append(f"{label}: {path.name} must not be a symlink")
            return None
        if not path.is_file():
            errors.append(f"{label}: missing file {path.name}")
            return None
        return json.loads(path.read_text(encoding="utf-8"), parse_constant=_reject_json_constant)
    except (OSError, UnicodeDecodeError, ValueError) as exc:
        errors.append(f"{label}: invalid JSON ({exc})")
        return None


def _is_non_empty_str(val: Any) -> bool:
    return isinstance(val, str) and bool(val.strip())


def _is_strict_int(val: Any) -> bool:
    return type(val) is int


def _safe_resolve(path: Path) -> Path | None:
    """Safely resolve a path, returning None on NUL bytes, symlink loops, or OS errors."""
    if "\x00" in str(path):
        return None
    try:
        return path.resolve()
    except (ValueError, RuntimeError, OSError):
        return None


def _has_symlink_component(base: Path, rel_path: Path) -> bool:
    """Return True if any path component from base through base/rel_path is a symlink."""
    cur = base
    for part in rel_path.parts:
        if "\x00" in part:
            return True
        cur = cur / part
        try:
            if cur.is_symlink():
                return True
        except (ValueError, OSError):
            return True
    return False


def _validate_index_json(root: Path) -> tuple[list[str], set[str]]:
    errors: list[str] = []
    slugs: set[str] = set()
    root_resolved = _safe_resolve(root)
    if root_resolved is None:
        errors.append(f"index.json: unable to resolve repository root {str(root)!r}")
        return errors, slugs
    data = _load_json(root / "index.json", "index.json", errors)
    if data is None:
        return errors, slugs
    if not isinstance(data, dict):
        errors.append("index.json: root must be a JSON object")
        return errors, slugs

    version = data.get("version")
    if not (_is_strict_int(version) and version == 1):
        errors.append(f"index.json: version must be integer 1 (got {version!r})")

    scaffolds = data.get("scaffolds")
    if not isinstance(scaffolds, list) or len(scaffolds) == 0:
        errors.append("index.json: scaffolds must be a non-empty list")
    else:
        found_base = False
        for idx, sc in enumerate(scaffolds):
            if not isinstance(sc, dict):
                errors.append(f"index.json: scaffolds[{idx}] must be an object")
                continue
            sc_name = sc.get("name")
            sc_ver = sc.get("version")
            sc_path = sc.get("path")
            if not _is_non_empty_str(sc_name):
                errors.append(f"index.json: scaffolds[{idx}].name must be a non-empty string")
            if not _is_non_empty_str(sc_ver):
                errors.append(f"index.json: scaffolds[{idx}].version must be a non-empty string")
            if not _is_non_empty_str(sc_path):
                errors.append(f"index.json: scaffolds[{idx}].path must be a non-empty string")
            elif "\x00" in sc_path:
                errors.append(f"index.json: scaffolds[{idx}].path has unsafe path {sc_path!r}")
            else:
                sc_rel = Path(sc_path)
                if sc_path.startswith(("/", "\\")) or "\\" in sc_path or sc_rel.is_absolute() or ".." in sc_rel.parts:
                    errors.append(f"index.json: scaffolds[{idx}].path has unsafe path {sc_path!r}")
                elif _has_symlink_component(root, sc_rel):
                    errors.append(f"index.json: scaffolds[{idx}].path must not use symlinks: {sc_path!r}")
                else:
                    sc_dir = _safe_resolve(root / sc_rel)
                    try:
                        if sc_dir is None or not sc_dir.is_relative_to(root_resolved):
                            errors.append(f"index.json: scaffolds[{idx}].path escapes repository root: {sc_path!r}")
                        elif not sc_dir.is_dir():
                            errors.append(f"index.json: scaffold directory missing: {sc_path}")
                        elif sc_name == "base":
                            sc_yaml = root / sc_rel / "scaffold.yaml"
                            if sc_yaml.is_symlink():
                                errors.append(f"index.json: {sc_path}/scaffold.yaml must not use symlinks")
                            else:
                                sc_yaml_resolved = _safe_resolve(sc_yaml)
                                if sc_yaml_resolved is None or not sc_yaml_resolved.is_relative_to(sc_dir):
                                    errors.append(f"index.json: {sc_path}/scaffold.yaml must not use symlinks")
                                elif not sc_yaml.is_file():
                                    errors.append(f"index.json: missing {sc_path}/scaffold.yaml")
                    except OSError as exc:
                        errors.append(f"index.json: scaffolds[{idx}].path unreadable ({exc})")
            if sc_name == "base" and sc_ver == "0.2.0":
                found_base = True
        if not found_base:
            errors.append("index.json: scaffolds must include base@0.2.0")

    if "plugins" in data and not isinstance(data["plugins"], list):
        errors.append("index.json: plugins must be a list")

    skills = data.get("skills")
    if not isinstance(skills, list) or len(skills) == 0:
        errors.append("index.json: skills must be a non-empty list")
        return errors, slugs

    seen: set[str] = set()
    for idx, sk in enumerate(skills):
        if not isinstance(sk, dict):
            errors.append(f"index.json: skills[{idx}] must be an object")
            continue
        name = sk.get("name")
        if not isinstance(name, str) or not KEBAB_RE.fullmatch(name):
            errors.append(f"index.json: skills[{idx}].name must be valid kebab-case (got {name!r})")
            continue
        if name in seen:
            errors.append(f"index.json: duplicate skill name {name!r}")
        else:
            seen.add(name)
            slugs.add(name)

        ver = sk.get("version")
        if not isinstance(ver, str) or not SEMVER_RE.fullmatch(ver):
            errors.append(f"index.json: skill {name!r} version must be X.Y.Z semver (got {ver!r})")

        expected_path = f"skills/{name}"
        if sk.get("path") != expected_path:
            errors.append(f"index.json: skill {name!r} path must be {expected_path!r} (got {sk.get('path')!r})")

        if not _is_non_empty_str(sk.get("summary")):
            errors.append(f"index.json: skill {name!r} summary must be a non-empty string")

        thumbs = sk.get("thumbnails")
        if thumbs is not None:
            if not isinstance(thumbs, dict):
                errors.append(f"index.json: skill {name!r} thumbnails must be an object")
            else:
                skill_rel = Path("skills") / name
                skill_dir = root / skill_rel
                if _has_symlink_component(root, skill_rel):
                    errors.append(
                        f"index.json: skill {name!r} directory must not use symlinks or escape repository root"
                    )
                else:
                    skill_root = _safe_resolve(skill_dir)
                    if skill_root is None or not skill_root.is_relative_to(root_resolved):
                        errors.append(
                            f"index.json: skill {name!r} directory must not use symlinks or escape repository root"
                        )
                    else:
                        for theme_key, rel_thumb in thumbs.items():
                            if not _is_non_empty_str(rel_thumb):
                                errors.append(
                                    f"index.json: skill {name!r} thumbnail {theme_key!r} must be a non-empty string"
                                )
                                continue
                            if "\x00" in rel_thumb:
                                errors.append(
                                    f"index.json: skill {name!r} thumbnail {theme_key!r} has unsafe path {rel_thumb!r}"
                                )
                                continue
                            rel_path = Path(rel_thumb)
                            if (
                                rel_thumb.startswith(("/", "\\"))
                                or "\\" in rel_thumb
                                or rel_path.is_absolute()
                                or ".." in rel_path.parts
                            ):
                                errors.append(
                                    f"index.json: skill {name!r} thumbnail {theme_key!r} has unsafe path {rel_thumb!r}"
                                )
                                continue
                            if _has_symlink_component(skill_dir, rel_path):
                                errors.append(
                                    f"index.json: skill {name!r} thumbnail {theme_key!r} must not use symlinks: {rel_thumb!r}"
                                )
                                continue
                            candidate = _safe_resolve(skill_dir / rel_path)
                            if (
                                candidate is None
                                or not candidate.is_relative_to(skill_root)
                                or not candidate.is_relative_to(root_resolved)
                            ):
                                errors.append(
                                    f"index.json: skill {name!r} thumbnail {theme_key!r} escapes skill directory: {rel_thumb!r}"
                                )
                                continue
                            try:
                                if not candidate.is_file():
                                    errors.append(f"index.json: skill {name!r} missing thumbnail {rel_thumb!r}")
                            except OSError as exc:
                                errors.append(f"index.json: skill {name!r} thumbnail {rel_thumb!r} unreadable ({exc})")

    return errors, slugs


def _validate_catalog_copy_json(root: Path) -> tuple[list[str], set[str]]:
    errors: list[str] = []
    slugs: set[str] = set()
    data = _load_json(root / "catalog-copy.json", "catalog-copy.json", errors)
    if data is None:
        return errors, slugs
    if not isinstance(data, dict) or len(data) == 0:
        errors.append("catalog-copy.json: root must be a non-empty JSON object")
        return errors, slugs

    for slug, entry in data.items():
        slugs.add(slug)
        if not isinstance(entry, dict):
            errors.append(f"catalog-copy.json: entry {slug!r} must be an object")
            continue
        for field in ("title", "outcome", "detail", "summary"):
            if not _is_non_empty_str(entry.get(field)):
                errors.append(f"catalog-copy.json: {slug!r}.{field} must be a non-empty string")
        themes = entry.get("themes")
        if not isinstance(themes, list) or len(themes) == 0 or not all(_is_non_empty_str(t) for t in themes):
            errors.append(f"catalog-copy.json: {slug!r}.themes must be a non-empty list of strings")
        for flag in ("lead", "hidden"):
            if flag in entry and type(entry[flag]) is not bool:
                errors.append(f"catalog-copy.json: {slug!r}.{flag} must be a boolean")

    return errors, slugs


def _validate_skills_parity(root: Path, index_slugs: set[str], catalog_slugs: set[str]) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    root_resolved = _safe_resolve(root)
    if root_resolved is None:
        errors.append(f"skills/: unable to resolve repository root {str(root)!r}")
        return errors, []
    skills_dir = root / "skills"
    try:
        if skills_dir.is_symlink():
            errors.append("skills/: directory must not be a symlink")
            return errors, []
        if not skills_dir.is_dir():
            errors.append("skills/: directory missing")
            return errors, []
    except OSError as exc:
        errors.append(f"skills/: directory unreadable ({exc})")
        return errors, []
    skills_resolved = _safe_resolve(skills_dir)
    if skills_resolved is None or not skills_resolved.is_relative_to(root_resolved):
        errors.append("skills/: directory escapes repository root")
        return errors, []

    try:
        entries = list(skills_dir.iterdir())
    except OSError as exc:
        errors.append(f"skills/: directory unreadable ({exc})")
        return errors, []
    dir_slugs: set[str] = set()
    for p in sorted(entries, key=lambda x: x.name):
        try:
            if p.is_symlink():
                errors.append(f"skills/: symlink entry forbidden inside skills/: {p.name}")
            elif p.is_dir() and not p.name.startswith("."):
                dir_slugs.add(p.name)
        except OSError as exc:
            errors.append(f"skills/: entry unreadable inside skills/: {p.name} ({exc})")
    sorted_skills = sorted(dir_slugs)

    if not dir_slugs:
        errors.append("skills/: no skill directories found")

    if index_slugs != dir_slugs:
        missing_in_index = sorted(dir_slugs - index_slugs)
        extra_in_index = sorted(index_slugs - dir_slugs)
        if missing_in_index:
            errors.append(f"skills_parity: dirs missing from index.json: {missing_in_index}")
        if extra_in_index:
            errors.append(f"skills_parity: index.json entries missing from skills/: {extra_in_index}")

    if catalog_slugs != dir_slugs:
        missing_in_catalog = sorted(dir_slugs - catalog_slugs)
        extra_in_catalog = sorted(catalog_slugs - dir_slugs)
        if missing_in_catalog:
            errors.append(f"skills_parity: dirs missing from catalog-copy.json: {missing_in_catalog}")
        if extra_in_catalog:
            errors.append(f"skills_parity: catalog-copy.json entries missing from skills/: {extra_in_catalog}")

    if index_slugs != catalog_slugs:
        only_index = sorted(index_slugs - catalog_slugs)
        only_catalog = sorted(catalog_slugs - index_slugs)
        if only_index:
            errors.append(f"skills_parity: in index.json but missing from catalog-copy.json: {only_index}")
        if only_catalog:
            errors.append(f"skills_parity: in catalog-copy.json but missing from index.json: {only_catalog}")

    return errors, sorted_skills


def _validate_skill_frontmatter(root: Path, sorted_skills: list[str]) -> list[str]:
    errors: list[str] = []
    root_resolved = _safe_resolve(root)
    if root_resolved is None:
        errors.append(f"skill_frontmatter: unable to resolve repository root {str(root)!r}")
        return errors
    try:
        if (root / "skills").is_symlink():
            errors.append("skill_frontmatter: skills/ directory must not be a symlink")
            return errors
    except OSError as exc:
        errors.append(f"skill_frontmatter: skills/ directory unreadable ({exc})")
        return errors
    for slug in sorted_skills:
        skill_rel = Path("skills") / slug
        skill_dir = root / skill_rel
        skill_md = skill_dir / "SKILL.md"
        if _has_symlink_component(root, skill_rel / "SKILL.md"):
            errors.append(f"skill_frontmatter: skills/{slug}/SKILL.md must not use symlinks")
            continue
        skill_dir_resolved = _safe_resolve(skill_dir)
        skill_md_resolved = _safe_resolve(skill_md)
        if (
            skill_dir_resolved is None
            or skill_md_resolved is None
            or not skill_dir_resolved.is_relative_to(root_resolved)
            or not skill_md_resolved.is_relative_to(root_resolved)
        ):
            errors.append(f"skill_frontmatter: skills/{slug}/SKILL.md escapes repository root")
            continue
        try:
            if not skill_md.is_file():
                errors.append(f"skill_frontmatter: skills/{slug}/SKILL.md missing")
                continue
            text = skill_md.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"skill_frontmatter: skills/{slug}/SKILL.md unreadable ({exc})")
            continue
        try:
            fm = parse_frontmatter(text)
        except FrontmatterError as exc:
            errors.append(f"skill_frontmatter: skills/{slug}/SKILL.md invalid frontmatter: {exc}")
            continue

        fm_name = fm.get("name")
        if not isinstance(fm_name, str) or fm_name != slug:
            errors.append(f"skill_frontmatter: skills/{slug}/SKILL.md name {fm_name!r} != directory slug {slug!r}")

        desc = fm.get("description")
        if not isinstance(desc, str) or not desc.strip():
            errors.append(f"skill_frontmatter: skills/{slug}/SKILL.md description must be a non-empty string")
        elif len(desc) > 1024:
            errors.append(f"skill_frontmatter: skills/{slug}/SKILL.md description length {len(desc)} > 1024")

        if "argument-hint" in fm and not _is_non_empty_str(fm.get("argument-hint")):
            errors.append(f"skill_frontmatter: skills/{slug}/SKILL.md argument-hint must be a non-empty string")

    return errors


def _validate_agents_md(root: Path) -> list[str]:
    errors: list[str] = []
    agents_path = root / "AGENTS.md"
    try:
        if agents_path.is_symlink():
            errors.append("agents_md: AGENTS.md must not be a symlink")
            return errors
        if not agents_path.is_file():
            errors.append("agents_md: AGENTS.md missing")
            return errors
        text = agents_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"agents_md: AGENTS.md unreadable ({exc})")
        return errors

    lines = text.splitlines()
    if len(lines) == 0 or not text.strip():
        errors.append("agents_md: AGENTS.md must not be empty")
        return errors

    line_count = max(len(lines), text.count("\n"))
    if line_count >= 60:
        errors.append(f"agents_md: AGENTS.md has {line_count} lines (must be strictly < 60)")
    return errors


def _validate_aliases(root: Path) -> list[str]:
    errors: list[str] = []
    for alias in ("CLAUDE.md", "GEMINI.md"):
        p = root / alias
        try:
            if p.is_symlink():
                errors.append(f"aliases: {alias} must not be a symlink")
                continue
            if not p.is_file():
                errors.append(f"aliases: {alias} missing")
                continue
            text = p.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            errors.append(f"aliases: {alias} unreadable ({exc})")
            continue
        lines = text.splitlines()
        if len(lines) != 1 or not lines[0].strip() or "AGENTS.md" not in lines[0]:
            errors.append(f"aliases: {alias} must be a 1-line non-empty alias referencing AGENTS.md")
    return errors


def _validate_license(root: Path) -> list[str]:
    errors: list[str] = []
    lic_path = root / "LICENSE"
    try:
        if lic_path.is_symlink():
            errors.append("license: LICENSE must not be a symlink")
            return errors
        if not lic_path.is_file():
            errors.append("license: LICENSE missing")
            return errors
        text = lic_path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"license: LICENSE unreadable ({exc})")
        return errors

    if "Graphed Inc." not in text:
        errors.append("license: LICENSE must retain 'Graphed Inc.' copyright attribution")
    if "MIT License" not in text or "Permission is hereby granted, free of charge" not in text:
        errors.append("license: LICENSE must contain MIT License text")
    return errors


def _validate_pack_json(root: Path) -> list[str]:
    errors: list[str] = []
    data = _load_json(root / "pack.json", "pack.json", errors)
    if data is None:
        return errors
    if not isinstance(data, dict):
        errors.append("pack.json: root must be a JSON object")
        return errors

    allowed_root = {"schema", "name", "version", "description", "contract", "permissions", "done_tests", "includes"}
    required_root = {"schema", "name", "version", "description", "contract", "permissions", "done_tests"}
    extra_keys = sorted(set(data.keys()) - allowed_root)
    missing_keys = sorted(required_root - set(data.keys()))
    if extra_keys:
        errors.append(f"pack.json: unexpected top-level keys: {extra_keys}")
    if missing_keys:
        errors.append(f"pack.json: missing required keys: {missing_keys}")

    if data.get("schema") != "rig.pack.v1":
        errors.append(f"pack.json: schema must be 'rig.pack.v1' (got {data.get('schema')!r})")

    name = data.get("name")
    if not isinstance(name, str) or not PACK_NAME_RE.fullmatch(name):
        errors.append(f"pack.json: invalid name {name!r}")

    version = data.get("version")
    if not isinstance(version, str) or not SEMVER_RE.fullmatch(version):
        errors.append(f"pack.json: invalid semver version {version!r}")

    desc = data.get("description")
    if not isinstance(desc, str) or len(desc.strip()) < 10:
        errors.append("pack.json: description must be a string with length >= 10")

    if "includes" in data:
        inc = data["includes"]
        if not isinstance(inc, list) or len(inc) != len(set(inc)) or not all(
            isinstance(x, str) and PACK_NAME_RE.fullmatch(x) for x in inc
        ):
            errors.append("pack.json: includes must be a list of unique valid pack names")

    # contract
    contract = data.get("contract")
    if not isinstance(contract, dict):
        errors.append("pack.json: contract must be an object")
    else:
        allowed_c = {"runtime", "doctrine", "provides", "agent_sections"}
        required_c = {"runtime", "provides", "agent_sections"}
        if set(contract.keys()) - allowed_c:
            errors.append(f"pack.json: unexpected contract keys: {sorted(set(contract.keys()) - allowed_c)}")
        if required_c - set(contract.keys()):
            errors.append(f"pack.json: missing contract keys: {sorted(required_c - set(contract.keys()))}")
        if not _is_non_empty_str(contract.get("runtime")):
            errors.append("pack.json: contract.runtime must be a non-empty string")
        if "doctrine" in contract and not _is_non_empty_str(contract.get("doctrine")):
            errors.append("pack.json: contract.doctrine must be a non-empty string")

        provides = contract.get("provides")
        if not isinstance(provides, dict) or set(provides.keys()) != {"agents", "harnesses", "skills"}:
            errors.append("pack.json: contract.provides must have exact keys agents, harnesses, skills")
        else:
            for k in ("agents", "harnesses", "skills"):
                v = provides.get(k)
                if not (_is_strict_int(v) and v >= 0):
                    errors.append(f"pack.json: contract.provides.{k} must be a non-negative integer (got {v!r})")

        sections = contract.get("agent_sections")
        if (
            not isinstance(sections, list)
            or len(sections) != len(set(sections))
            or not all(isinstance(s, str) and SECTION_RE.match(s) for s in sections)
        ):
            errors.append("pack.json: contract.agent_sections must be a list of unique markdown headings")

    # permissions
    perms = data.get("permissions")
    allowed_cmds: set[str] = set()
    if not isinstance(perms, dict) or set(perms.keys()) != {"commands", "env", "writes_pack"}:
        errors.append("pack.json: permissions must have exact keys commands, env, writes_pack")
    else:
        cmds = perms.get("commands")
        if not isinstance(cmds, list) or len(cmds) == 0 or len(cmds) != len(set(cmds)):
            errors.append("pack.json: permissions.commands must be a non-empty list of unique strings")
        else:
            for cmd in cmds:
                if not _is_non_empty_str(cmd):
                    errors.append("pack.json: permissions.commands entries must be non-empty strings")
                    continue
                base = Path(cmd).name.lower()
                if base in FORBIDDEN_COMMANDS or cmd not in BUILTIN_ALLOWED_COMMANDS:
                    errors.append(f"pack.json: forbidden or unapproved command in permissions.commands: {cmd!r}")
                else:
                    allowed_cmds.add(cmd)

        env = perms.get("env")
        if not isinstance(env, list) or len(env) != len(set(env)):
            errors.append("pack.json: permissions.env must be a list of unique strings")
        else:
            for var in env:
                if not isinstance(var, str) or not ENV_NAME_RE.fullmatch(var):
                    errors.append(f"pack.json: invalid env var name {var!r}")
                elif var in FORBIDDEN_ENV_EXACT or var.startswith(FORBIDDEN_ENV_PREFIXES):
                    errors.append(f"pack.json: forbidden env var in permissions.env: {var!r}")

        if type(perms.get("writes_pack")) is not bool:
            errors.append("pack.json: permissions.writes_pack must be a boolean")

    # done_tests
    tests = data.get("done_tests")
    if not isinstance(tests, list) or len(tests) == 0:
        errors.append("pack.json: done_tests must be a non-empty list")
    else:
        seen_ids: set[str] = set()
        allowed_t = {"id", "description", "run", "expect_exit", "expect_stdout_contains", "timeout_s"}
        for idx, item in enumerate(tests):
            if not isinstance(item, dict):
                errors.append(f"pack.json: done_tests[{idx}] must be an object")
                continue
            extra_t = sorted(set(item.keys()) - allowed_t)
            if extra_t:
                errors.append(f"pack.json: done_tests[{idx}] unexpected keys: {extra_t}")
            tid = item.get("id")
            if not isinstance(tid, str) or not TEST_ID_RE.fullmatch(tid):
                errors.append(f"pack.json: done_tests[{idx}].id invalid: {tid!r}")
            elif tid in seen_ids:
                errors.append(f"pack.json: duplicate done_tests id {tid!r}")
            else:
                seen_ids.add(tid)

            if "description" in item and not isinstance(item["description"], str):
                errors.append(f"pack.json: done_tests[{idx}].description must be a string")

            run = item.get("run")
            if (
                not isinstance(run, list)
                or len(run) == 0
                or not all(isinstance(a, str) and bool(a) and "\x00" not in a for a in run)
            ):
                errors.append(f"pack.json: done_tests[{idx}].run must be a non-empty list of non-empty strings")
            else:
                exe = run[0]
                exe_base = Path(exe).name.lower()
                if exe_base in FORBIDDEN_COMMANDS or exe not in BUILTIN_ALLOWED_COMMANDS:
                    errors.append(f"pack.json: done_tests[{idx}] forbidden executable {exe!r}")
                elif allowed_cmds and exe not in allowed_cmds:
                    errors.append(f"pack.json: done_tests[{idx}] executable {exe!r} not in permissions.commands")
                if exe == "{python}":
                    if len(run) < 2:
                        errors.append(f"pack.json: done_tests[{idx}] {{python}} requires script or -m target")
                    elif run[1] == "-m":
                        if len(run) < 3 or run[2] not in ALLOWED_PYTHON_MODULES:
                            errors.append(f"pack.json: done_tests[{idx}] disallowed python -m module")
                    elif run[1].startswith("-"):
                        errors.append(f"pack.json: done_tests[{idx}] disallowed python flag {run[1]!r}")
                    else:
                        target = run[1]
                        rel_str = target.removeprefix("{pack}/") if target.startswith("{pack}/") else target
                        rel_path = Path(rel_str)
                        if (
                            not target.endswith(".py")
                            or "{" in rel_str
                            or "}" in rel_str
                            or not rel_str
                            or rel_str.startswith(("/", "\\"))
                            or "\\" in rel_str
                            or rel_path.is_absolute()
                            or ".." in rel_path.parts
                            or not rel_path.stem.strip()
                            or rel_path.name == ".py"
                        ):
                            errors.append(
                                f"pack.json: done_tests[{idx}] unsafe or invalid python script path {target!r}"
                            )
                for arg in run[1:]:
                    low_arg = arg.lower()
                    if "http://" in low_arg or "https://" in low_arg:
                        errors.append(f"pack.json: done_tests[{idx}] network URL disallowed in run args: {arg!r}")
                    if Path(arg).name.lower() in {"curl", "wget", "nc", "ssh", "gh"}:
                        errors.append(f"pack.json: done_tests[{idx}] network client disallowed in run args: {arg!r}")

            if "expect_exit" in item:
                ex = item["expect_exit"]
                if not (_is_strict_int(ex) and 0 <= ex <= 255):
                    errors.append(f"pack.json: done_tests[{idx}].expect_exit must be int 0..255")

            if "expect_stdout_contains" in item:
                esc = item["expect_stdout_contains"]
                valid_str = isinstance(esc, str) and len(esc) >= 1
                valid_list = (
                    isinstance(esc, list)
                    and len(esc) >= 1
                    and all(isinstance(s, str) and len(s) >= 1 for s in esc)
                )
                if not (valid_str or valid_list):
                    errors.append(
                        f"pack.json: done_tests[{idx}].expect_stdout_contains must be a non-empty string or non-empty list of non-empty strings"
                    )

            if "timeout_s" in item:
                to = item["timeout_s"]
                if not ((type(to) is int or type(to) is float) and 0 < to <= 600):
                    errors.append(f"pack.json: done_tests[{idx}].timeout_s must be in (0, 600]")

    return errors


CANONICAL_CHECKS = (
    "index_json",
    "catalog_copy_json",
    "skills_parity",
    "skill_frontmatter",
    "agents_md",
    "aliases",
    "license",
    "pack_json",
)


def _invalid_root_result(root: Path, reason: str) -> dict[str, Any]:
    return {
        "status": "FAIL",
        "skill_count": 0,
        "skills": [],
        "errors": [f"root: invalid repository root {str(root)!r}: {reason}"],
        "root": str(root),
        "checks": {name: False for name in CANONICAL_CHECKS},
    }


def validate_registry(root: Path) -> dict[str, Any]:
    """Run all 8 deterministic registry checks against `root`."""
    raw_root = str(root)
    if "\x00" in raw_root:
        return _invalid_root_result(root, "embedded NUL byte in path")
    try:
        root = root.resolve()
        if root.exists() and root.is_dir():
            os.listdir(root)
    except (ValueError, RuntimeError, OSError) as exc:
        return _invalid_root_result(root, f"unreadable directory: {exc}")
    all_errors: list[str] = []

    idx_errs, index_slugs = _validate_index_json(root)
    cat_errs, catalog_slugs = _validate_catalog_copy_json(root)
    par_errs, sorted_skills = _validate_skills_parity(root, index_slugs, catalog_slugs)
    fm_errs = _validate_skill_frontmatter(root, sorted_skills)
    ag_errs = _validate_agents_md(root)
    al_errs = _validate_aliases(root)
    lic_errs = _validate_license(root)
    pk_errs = _validate_pack_json(root)

    checks = {
        "index_json": len(idx_errs) == 0,
        "catalog_copy_json": len(cat_errs) == 0,
        "skills_parity": len(par_errs) == 0,
        "skill_frontmatter": len(fm_errs) == 0,
        "agents_md": len(ag_errs) == 0,
        "aliases": len(al_errs) == 0,
        "license": len(lic_errs) == 0,
        "pack_json": len(pk_errs) == 0,
    }

    for group in (idx_errs, cat_errs, par_errs, fm_errs, ag_errs, al_errs, lic_errs, pk_errs):
        all_errors.extend(group)

    return {
        "status": "PASS" if len(all_errors) == 0 else "FAIL",
        "skill_count": len(sorted_skills),
        "skills": sorted_skills,
        "errors": all_errors,
        "root": str(root),
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Validate rig-marketing-skills registry integrity.")
    parser.add_argument("--json", action="store_true", help="Emit JSON result to stdout")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory to validate",
    )
    args = parser.parse_args(argv)

    result = validate_registry(args.root)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Registry validation: {result['status']} ({result['skill_count']} skills) [{result['root']}]")
        for name, ok in result["checks"].items():
            mark = "OK" if ok else "FAIL"
            print(f"  [{mark}] {name}")
        for err in result["errors"]:
            print(f"  ERROR: {err}", file=sys.stderr)

    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

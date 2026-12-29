#!/usr/bin/env python3
"""Deterministic pure-stdlib BMAD Estate verifier for rig-marketing-skills.

Validates all 8 BMAD Estate artifacts under `_bmad/` and `_bmad-output/`:
  1. `_bmad/config.yaml`
  2. `_bmad/workflows/marketing-skills-delivery.yaml`
  3. `_bmad-output/planning-artifacts/product-brief.md`
  4. `_bmad-output/planning-artifacts/prd.md`
  5. `_bmad-output/planning-artifacts/architecture.md`
  6. `_bmad-output/planning-artifacts/epics-and-stories.md`
  7. `_bmad-output/planning-artifacts/implementation-readiness-report.md`
  8. `_bmad-output/implementation-artifacts/sprint-status.yaml`

Uses a deterministic, recursive-descent Python 3.12 stdlib YAML 1.2 subset
parser (zero third-party dependencies).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

CANONICAL_ARTIFACTS: tuple[str, ...] = (
    "_bmad/config.yaml",
    "_bmad/workflows/marketing-skills-delivery.yaml",
    "_bmad-output/planning-artifacts/product-brief.md",
    "_bmad-output/planning-artifacts/prd.md",
    "_bmad-output/planning-artifacts/architecture.md",
    "_bmad-output/planning-artifacts/epics-and-stories.md",
    "_bmad-output/planning-artifacts/implementation-readiness-report.md",
    "_bmad-output/implementation-artifacts/sprint-status.yaml",
)

PLANNING_MARKDOWN_ARTIFACTS: tuple[str, ...] = (
    "_bmad-output/planning-artifacts/product-brief.md",
    "_bmad-output/planning-artifacts/prd.md",
    "_bmad-output/planning-artifacts/architecture.md",
    "_bmad-output/planning-artifacts/epics-and-stories.md",
    "_bmad-output/planning-artifacts/implementation-readiness-report.md",
)

CANONICAL_CHECKS: tuple[str, ...] = (
    "config_yaml",
    "workflow_yaml",
    "planning_artifacts",
    "sprint_status_yaml",
    "traceability",
    "gate_d_policy",
    "readiness_verdict",
)

VALID_SPRINT_STATUSES = frozenset({"done", "in-progress", "planned", "blocked"})
REQUIRED_FRS = frozenset(f"FR-{i:02d}" for i in range(1, 22))
REQUIRED_EPICS = frozenset(f"EPIC-{i:02d}" for i in range(1, 7))

# Regexes
GOAL_ID_RE = re.compile(r"\bGOAL-\d{2,}\b")
FR_ID_RE = re.compile(r"\bFR-\d{2,}\b")
NFR_ID_RE = re.compile(r"\bNFR-\d{2,}\b")
EPIC_ID_RE = re.compile(r"\bEPIC-\d{2,}\b")
STORY_ID_RE = re.compile(r"\bSTORY-\d{2,}\.\d+\b")

STRICT_EPIC_ID_RE = re.compile(r"^EPIC-[0-9]{2}$")
STRICT_STORY_ID_RE = re.compile(r"^STORY-[0-9]{2}\.[0-9]+$")
MILESTONE_RE = re.compile(r"^M[1-6]$")

GATE_D_MENTION_RE = re.compile(r"\bgate-d\b", re.IGNORECASE)
GATE_D_FALSE_RE = re.compile(r"send_executed\s*[:=]{1,2}\s*false\b", re.IGNORECASE)
GATE_D_DRAFTS_RE = re.compile(r"drafts[- ]only", re.IGNORECASE)
GATE_D_TAMPER_TRUE_RE = re.compile(
    r"""[`"']?send_executed[`"']?\s*[:=]{1,2}\s*[`"']?true\b""",
    re.IGNORECASE,
)

VERDICT_LINE_RE = re.compile(
    r"^[ \t]*(?:>[ \t]*)*(?:[-*+][ \t]+)?(?:#{1,6}[ \t]+)?[*_`]*?(?:Readiness[ \t]+)?"
    r"Verdict[*_`]*?[ \t]*:[*_` \t]*([^\r\n]+?)[ \t]*$",
    re.MULTILINE | re.IGNORECASE,
)

# YAML parser regexes
UNQUOTED_KEY_RE = re.compile(r"^([A-Za-z0-9_.-]+):(?:[ \t]+(.*)|[ \t]*)$")
BLOCK_SCALAR_HEADER_RE = re.compile(r"^([|>])([+-]?)([1-9]?)([+-]?)(?:[ \t]+(?:#.*)?)?$")
INT_RE = re.compile(r"^-?(?:0|[1-9][0-9]*)$")
FLOAT_RE = re.compile(r"^-?(?:0|[1-9][0-9]*)\.[0-9]+$")
PLAIN_COLON_RE = re.compile(r":[ \t]|:$")
LEADING_TAB_RE = re.compile(r"^[ ]*\t")


class YamlParseError(ValueError):
    """Raised when YAML input violates strict YAML 1.2 subset syntax."""


def _is_strict_int(val: Any) -> bool:
    return type(val) is int


def _strip_inline_comment(raw: str) -> str:
    """Strip an unquoted inline comment preceded by whitespace."""
    if raw.startswith("#"):
        return ""
    for i, ch in enumerate(raw):
        if ch == "#" and i > 0 and raw[i - 1] in (" ", "\t"):
            return raw[:i].rstrip(" \t")
    return raw.rstrip(" \t")


def _parse_double_quoted(raw: str, start: int, line_no: int) -> tuple[str, int]:
    """Parse a double-quoted YAML string starting at `raw[start] == '\"'`."""
    assert raw[start] == '"'
    i = start + 1
    out: list[str] = []
    n = len(raw)
    escapes = {
        '"': '"',
        "\\": "\\",
        "/": "/",
        "n": "\n",
        "r": "\r",
        "t": "\t",
        "b": "\b",
        "f": "\f",
    }
    while i < n:
        ch = raw[i]
        if ch == '"':
            return "".join(out), i + 1
        if ch == "\\":
            i += 1
            if i >= n:
                raise YamlParseError(f"line {line_no}: unclosed escape in double-quoted string")
            esc = raw[i]
            if esc == "0":
                raise YamlParseError(f"line {line_no}: NUL escape '\\0' is forbidden in YAML")
            if esc in escapes:
                out.append(escapes[esc])
                i += 1
            elif esc == "u":
                hex_part = raw[i + 1 : i + 5]
                if len(hex_part) != 4 or not re.fullmatch(r"[0-9A-Fa-f]{4}", hex_part):
                    raise YamlParseError(f"line {line_no}: invalid \\u escape in double-quoted string")
                cp = int(hex_part, 16)
                if cp == 0 or 0xD800 <= cp <= 0xDFFF:
                    raise YamlParseError(
                        f"line {line_no}: forbidden Unicode code point \\u{hex_part} in double-quoted string"
                    )
                out.append(chr(cp))
                i += 5
            else:
                raise YamlParseError(f"line {line_no}: unsupported escape '\\{esc}' in double-quoted string")
        else:
            out.append(ch)
            i += 1
    raise YamlParseError(f"line {line_no}: unclosed double-quoted string")


def _parse_single_quoted(raw: str, start: int, line_no: int) -> tuple[str, int]:
    """Parse a single-quoted YAML string starting at `raw[start] == \"'\"`."""
    assert raw[start] == "'"
    i = start + 1
    out: list[str] = []
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "'":
            if i + 1 < n and raw[i + 1] == "'":
                out.append("'")
                i += 2
            else:
                return "".join(out), i + 1
        else:
            out.append(ch)
            i += 1
    raise YamlParseError(f"line {line_no}: unclosed single-quoted string")


def _skip_ws(raw: str, pos: int) -> int:
    n = len(raw)
    while pos < n and raw[pos] in (" ", "\t"):
        pos += 1
    return pos


def _check_trailing_comment_or_end(raw: str, pos: int, line_no: int) -> None:
    pos = _skip_ws(raw, pos)
    if pos < len(raw) and raw[pos] != "#":
        raise YamlParseError(f"line {line_no}: unexpected trailing content {raw[pos:]!r}")


def _parse_plain_scalar(text: str, line_no: int) -> Any:
    """Convert an already comment-stripped plain scalar using YAML 1.2 Core Schema."""
    if not text:
        return None
    if text[0] in ('"', "'", "[", "{", "]", "}", ",", "&", "*", "!", "%", "@", "`"):
        raise YamlParseError(f"line {line_no}: invalid plain scalar starting with {text[0]!r}")
    if PLAIN_COLON_RE.search(text):
        raise YamlParseError(f"line {line_no}: unquoted ':' in plain scalar {text!r}")
    if text in ("true", "True", "TRUE"):
        return True
    if text in ("false", "False", "FALSE"):
        return False
    if text in ("null", "Null", "NULL", "~"):
        return None
    if INT_RE.fullmatch(text):
        return int(text)
    if FLOAT_RE.fullmatch(text):
        return float(text)
    return text


def _parse_flow_value(raw: str, pos: int, line_no: int, stop_chars: str) -> tuple[Any, int]:
    """Parse one value inside a flow sequence or mapping."""
    pos = _skip_ws(raw, pos)
    if pos >= len(raw):
        raise YamlParseError(f"line {line_no}: unexpected end of flow collection")
    ch = raw[pos]
    if ch == "#":
        raise YamlParseError(f"line {line_no}: unclosed flow collection (comment '#' before closing delimiter)")
    if ch == '"':
        return _parse_double_quoted(raw, pos, line_no)
    if ch == "'":
        return _parse_single_quoted(raw, pos, line_no)
    if ch == "[":
        return _parse_flow_sequence(raw, pos, line_no)
    if ch == "{":
        return _parse_flow_mapping(raw, pos, line_no)
    start = pos
    while pos < len(raw) and raw[pos] not in stop_chars:
        if raw[pos] in ('"', "'", "[", "{"):
            raise YamlParseError(f"line {line_no}: unexpected {raw[pos]!r} inside flow plain scalar")
        if raw[pos] == "#" and (pos == start or raw[pos - 1] in (" ", "\t")):
            # Comment to end-of-line comments out the remainder (including closing delimiter)
            token = raw[start:pos].strip(" \t")
            if not token:
                raise YamlParseError(f"line {line_no}: unclosed flow collection (comment '#' before closing delimiter)")
            return _parse_plain_scalar(token, line_no), len(raw)
        pos += 1
    token = raw[start:pos].strip(" \t")
    if not token:
        raise YamlParseError(f"line {line_no}: empty element in flow collection")
    return _parse_plain_scalar(token, line_no), pos


def _parse_flow_sequence(raw: str, start: int, line_no: int) -> tuple[list[Any], int]:
    """Parse `[a, b, ...]` starting at `raw[start] == '['`."""
    assert raw[start] == "["
    pos = _skip_ws(raw, start + 1)
    items: list[Any] = []
    if pos >= len(raw) or raw[pos] == "#":
        raise YamlParseError(f"line {line_no}: unclosed flow sequence '['")
    if raw[pos] == "]":
        return items, pos + 1
    while True:
        val, pos = _parse_flow_value(raw, pos, line_no, ",]")
        items.append(val)
        pos = _skip_ws(raw, pos)
        if pos >= len(raw) or raw[pos] == "#":
            raise YamlParseError(f"line {line_no}: unclosed flow sequence '['")
        if raw[pos] == "]":
            return items, pos + 1
        if raw[pos] != ",":
            raise YamlParseError(f"line {line_no}: expected ',' or ']' in flow sequence, got {raw[pos]!r}")
        pos = _skip_ws(raw, pos + 1)
        if pos >= len(raw) or raw[pos] == "#":
            raise YamlParseError(f"line {line_no}: unclosed flow sequence '[' after ','")
        if raw[pos] == "]":
            raise YamlParseError(f"line {line_no}: trailing comma in flow sequence")


def _parse_flow_mapping(raw: str, start: int, line_no: int) -> tuple[dict[str, Any], int]:
    """Parse `{k: v, ...}` starting at `raw[start] == '{'`."""
    assert raw[start] == "{"
    pos = _skip_ws(raw, start + 1)
    result: dict[str, Any] = {}
    if pos >= len(raw) or raw[pos] == "#":
        raise YamlParseError(f"line {line_no}: unclosed flow mapping '{{'")
    if raw[pos] == "}":
        return result, pos + 1
    while True:
        pos = _skip_ws(raw, pos)
        if pos >= len(raw) or raw[pos] == "#":
            raise YamlParseError(f"line {line_no}: unclosed flow mapping '{{'")
        if raw[pos] == '"':
            key, pos = _parse_double_quoted(raw, pos, line_no)
        elif raw[pos] == "'":
            key, pos = _parse_single_quoted(raw, pos, line_no)
        else:
            k_start = pos
            while pos < len(raw) and raw[pos] not in (":", ",", "}", "{", "[", "]"):
                if raw[pos] == "#" and (pos == k_start or raw[pos - 1] in (" ", "\t")):
                    raise YamlParseError(f"line {line_no}: unclosed flow mapping '{{'")
                pos += 1
            key = raw[k_start:pos].strip(" \t")
            if not key or not re.fullmatch(r"[A-Za-z0-9_.-]+", key):
                raise YamlParseError(f"line {line_no}: invalid key {key!r} in flow mapping")
        pos = _skip_ws(raw, pos)
        if pos >= len(raw) or raw[pos] == "#":
            raise YamlParseError(f"line {line_no}: unclosed flow mapping '{{'")
        if raw[pos] != ":":
            raise YamlParseError(f"line {line_no}: expected ':' after key {key!r} in flow mapping")
        pos += 1
        val, pos = _parse_flow_value(raw, pos, line_no, ",}")
        if key in result:
            raise YamlParseError(f"line {line_no}: duplicate key {key!r} in flow mapping")
        result[key] = val
        pos = _skip_ws(raw, pos)
        if pos >= len(raw) or raw[pos] == "#":
            raise YamlParseError(f"line {line_no}: unclosed flow mapping '{{'")
        if raw[pos] == "}":
            return result, pos + 1
        if raw[pos] != ",":
            raise YamlParseError(f"line {line_no}: expected ',' or '}}' in flow mapping, got {raw[pos]!r}")
        pos = _skip_ws(raw, pos + 1)
        if pos >= len(raw) or raw[pos] == "#":
            raise YamlParseError(f"line {line_no}: unclosed flow mapping '{{' after ','")
        if raw[pos] == "}":
            raise YamlParseError(f"line {line_no}: trailing comma in flow mapping")


def _parse_inline_value(raw: str, line_no: int) -> Any:
    """Parse an inline YAML value (quoted, flow collection, or plain scalar)."""
    s = raw.strip(" \t")
    if not s or s.startswith("#"):
        return None
    ch = s[0]
    if ch == '"':
        val, end = _parse_double_quoted(s, 0, line_no)
        _check_trailing_comment_or_end(s, end, line_no)
        return val
    if ch == "'":
        val, end = _parse_single_quoted(s, 0, line_no)
        _check_trailing_comment_or_end(s, end, line_no)
        return val
    if ch == "[":
        val, end = _parse_flow_sequence(s, 0, line_no)
        _check_trailing_comment_or_end(s, end, line_no)
        return val
    if ch == "{":
        val, end = _parse_flow_mapping(s, 0, line_no)
        _check_trailing_comment_or_end(s, end, line_no)
        return val
    stripped = _strip_inline_comment(s)
    return _parse_plain_scalar(stripped, line_no)


def _split_mapping_entry(content: str, line_no: int) -> tuple[str, str] | None:
    """If `content` is a YAML mapping entry `key: rest`, return `(key, rest)`."""
    if not content:
        return None
    if content[0] == '"':
        key, end = _parse_double_quoted(content, 0, line_no)
        if end < len(content) and content[end] == ":":
            after = content[end + 1 :]
            if after == "" or after[0] in (" ", "\t"):
                return key, after.lstrip(" \t")
        return None
    if content[0] == "'":
        key, end = _parse_single_quoted(content, 0, line_no)
        if end < len(content) and content[end] == ":":
            after = content[end + 1 :]
            if after == "" or after[0] in (" ", "\t"):
                return key, after.lstrip(" \t")
        return None
    m = UNQUOTED_KEY_RE.match(content)
    if m:
        return m.group(1), (m.group(2) or "").lstrip(" \t")
    return None


class _YamlParser:
    def __init__(self, raw_lines: list[tuple[int, str]]) -> None:
        self.lines = raw_lines
        self.n = len(raw_lines)
        self.pos = 0

    def _skip_blank_and_comments(self) -> None:
        while self.pos < self.n:
            _, line = self.lines[self.pos]
            stripped = line.lstrip(" ")
            if not stripped or stripped.startswith("#"):
                self.pos += 1
            else:
                break

    def _peek(self) -> tuple[int, int, str] | None:
        """Peek next non-blank/non-comment line as `(line_no, indent, content)`."""
        self._skip_blank_and_comments()
        if self.pos >= self.n:
            return None
        line_no, line = self.lines[self.pos]
        content = line.lstrip(" ")
        indent = len(line) - len(content)
        return line_no, indent, content

    def _parse_block_scalar(self, header: str, parent_indent: int, line_no: int) -> str:
        m = BLOCK_SCALAR_HEADER_RE.match(header)
        if not m:
            raise YamlParseError(f"line {line_no}: invalid block scalar header {header!r}")
        style = m.group(1)
        chomp_a, explicit_ind, chomp_b = m.group(2), m.group(3), m.group(4)
        if chomp_a and chomp_b:
            raise YamlParseError(f"line {line_no}: duplicate chomping indicator in {header!r}")
        chomp = chomp_a or chomp_b or ""
        explicit_indent = int(explicit_ind) if explicit_ind else 0

        collected: list[str] = []
        block_indent: int | None = parent_indent + explicit_indent if explicit_indent else None

        while self.pos < self.n:
            _, raw_line = self.lines[self.pos]
            if not raw_line.strip(" "):
                collected.append("")
                self.pos += 1
                continue
            stripped = raw_line.lstrip(" ")
            ind = len(raw_line) - len(stripped)
            if ind <= parent_indent:
                break
            if block_indent is None:
                block_indent = ind
            if ind < block_indent:
                break
            collected.append(raw_line[block_indent:])
            self.pos += 1

        trailing_blanks = 0
        while collected and collected[-1] == "":
            collected.pop()
            trailing_blanks += 1

        if style == "|":
            body = "\n".join(collected)
        else:
            # Folded scalar `>`
            out_parts: list[str] = []
            for idx_l, text_l in enumerate(collected):
                if idx_l == 0:
                    out_parts.append(text_l)
                elif text_l == "":
                    out_parts.append("\n")
                elif collected[idx_l - 1] == "":
                    out_parts.append(text_l)
                else:
                    out_parts.append(" " + text_l)
            body = "".join(out_parts)

        if not collected:
            return "\n" * trailing_blanks if chomp == "+" else ""
        if chomp == "-":
            return body
        if chomp == "+":
            return body + "\n" + ("\n" * trailing_blanks)
        return body + "\n"

    def _parse_value_for_key(self, rest: str, key_indent: int, line_no: int) -> Any:
        if not rest or rest.startswith("#"):
            nxt = self._peek()
            if nxt is None:
                return None
            _, next_indent, next_content = nxt
            if next_indent > key_indent:
                return self.parse_block(next_indent)
            if next_indent == key_indent and (next_content == "-" or next_content.startswith("- ")):
                return self.parse_sequence(next_indent)
            return None
        if BLOCK_SCALAR_HEADER_RE.match(rest):
            return self._parse_block_scalar(rest, key_indent, line_no)
        return _parse_inline_value(rest, line_no)

    def parse_block(self, expected_indent: int) -> Any:
        nxt = self._peek()
        if nxt is None:
            return None
        line_no, indent, content = nxt
        if indent != expected_indent:
            raise YamlParseError(
                f"line {line_no}: indentation mismatch (expected {expected_indent}, got {indent})"
            )
        if content == "-" or content.startswith("- "):
            return self.parse_sequence(expected_indent)
        if _split_mapping_entry(content, line_no) is not None:
            return self.parse_mapping(expected_indent)
        self.pos += 1
        return _parse_inline_value(content, line_no)

    def parse_mapping(
        self,
        expected_indent: int,
        initial: tuple[str, str, int] | None = None,
    ) -> dict[str, Any]:
        mapping: dict[str, Any] = {}
        if initial is not None:
            k0, rest0, ln0 = initial
            mapping[k0] = self._parse_value_for_key(rest0, expected_indent, ln0)

        while True:
            nxt = self._peek()
            if nxt is None:
                break
            line_no, indent, content = nxt
            if indent < expected_indent:
                break
            if indent > expected_indent:
                raise YamlParseError(
                    f"line {line_no}: unexpected indentation {indent} inside mapping at indent {expected_indent}"
                )
            if content == "-" or content.startswith("- "):
                break
            pair = _split_mapping_entry(content, line_no)
            if pair is None:
                raise YamlParseError(f"line {line_no}: expected 'key: value' mapping entry, got {content!r}")
            key, rest = pair
            if key in mapping:
                raise YamlParseError(f"line {line_no}: duplicate key {key!r} in mapping")
            self.pos += 1
            mapping[key] = self._parse_value_for_key(rest, expected_indent, line_no)
        return mapping

    def parse_sequence(self, expected_indent: int) -> list[Any]:
        items: list[Any] = []
        while True:
            nxt = self._peek()
            if nxt is None:
                break
            line_no, indent, content = nxt
            if indent < expected_indent:
                break
            if indent > expected_indent:
                raise YamlParseError(
                    f"line {line_no}: unexpected indentation {indent} inside sequence at indent {expected_indent}"
                )
            if not (content == "-" or content.startswith("- ")):
                break
            self.pos += 1
            if content == "-":
                child = self._peek()
                if child is not None and child[1] > expected_indent:
                    items.append(self.parse_block(child[1]))
                else:
                    items.append(None)
                continue

            after_dash = content[2:]
            extra_spaces = len(after_dash) - len(after_dash.lstrip(" "))
            item_content = after_dash.lstrip(" ")
            item_indent = expected_indent + 2 + extra_spaces

            if not item_content or item_content.startswith("#"):
                child = self._peek()
                if child is not None and child[1] > expected_indent:
                    items.append(self.parse_block(child[1]))
                else:
                    items.append(None)
            elif item_content == "-" or item_content.startswith("- "):
                # Nested sequence inline after `- `
                synthetic_line = (" " * item_indent) + item_content
                self.lines.insert(self.pos, (line_no, synthetic_line))
                self.n += 1
                items.append(self.parse_sequence(item_indent))
            elif BLOCK_SCALAR_HEADER_RE.match(item_content):
                items.append(self._parse_block_scalar(item_content, expected_indent, line_no))
            else:
                pair = _split_mapping_entry(item_content, line_no)
                if pair is not None:
                    key, rest = pair
                    items.append(self.parse_mapping(item_indent, initial=(key, rest, line_no)))
                else:
                    items.append(_parse_inline_value(item_content, line_no))
        return items


def parse_yaml_strict(text: str) -> Any:
    """Strictly parse a YAML 1.2 subset document using Python stdlib only."""
    if "\x00" in text:
        raise YamlParseError("embedded NUL byte in YAML input")
    if text.startswith("\ufeff"):
        text = text[1:]
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")

    raw_lines: list[tuple[int, str]] = []
    for idx, line in enumerate(normalized.split("\n"), start=1):
        if LEADING_TAB_RE.match(line):
            raise YamlParseError(f"line {idx}: tab indentation is forbidden in YAML")
        raw_lines.append((idx, line))

    # Strip optional single-document `---` start and `...` end markers
    doc_lines: list[tuple[int, str]] = []
    started = False
    ended = False
    for line_no, line in raw_lines:
        stripped = line.strip(" \t")
        if not stripped or stripped.startswith("#"):
            if not ended:
                doc_lines.append((line_no, line))
            continue
        if ended:
            raise YamlParseError(f"line {line_no}: unexpected content after document end marker '...'")
        if line == "---" or line.startswith("--- "):
            if started:
                raise YamlParseError(f"line {line_no}: multi-document YAML streams are not supported")
            trailing = line[3:].strip(" \t")
            if trailing and not trailing.startswith("#"):
                raise YamlParseError(f"line {line_no}: unexpected content on '---' marker line")
            started = True
            continue
        if line == "..." or line.startswith("... "):
            trailing = line[3:].strip(" \t")
            if trailing and not trailing.startswith("#"):
                raise YamlParseError(f"line {line_no}: unexpected content on '...' marker line")
            ended = True
            continue
        started = True
        doc_lines.append((line_no, line))

    parser = _YamlParser(doc_lines)
    first = parser._peek()
    if first is None:
        return None
    _, first_indent, _ = first
    result = parser.parse_block(first_indent)
    leftover = parser._peek()
    if leftover is not None:
        raise YamlParseError(f"line {leftover[0]}: unexpected trailing content {leftover[2]!r}")
    return result


# ---------------------------------------------------------------------------
# Path safety helpers (parity with scripts/validate_registry.py)
# ---------------------------------------------------------------------------


EXPECTED_CONFIG_ARTIFACT_PATHS: dict[str, str] = {
    "delivery_workflow": "_bmad/workflows/marketing-skills-delivery.yaml",
    "product_brief": "_bmad-output/planning-artifacts/product-brief.md",
    "prd": "_bmad-output/planning-artifacts/prd.md",
    "architecture": "_bmad-output/planning-artifacts/architecture.md",
    "epics_and_stories": "_bmad-output/planning-artifacts/epics-and-stories.md",
    "readiness_report": "_bmad-output/planning-artifacts/implementation-readiness-report.md",
    "sprint_status": "_bmad-output/implementation-artifacts/sprint-status.yaml",
}

EXPECTED_CONFIG_DIR_PATHS: dict[str, str] = {
    "bmad_root": "_bmad",
    "workflows_dir": "_bmad/workflows",
    "output_root": "_bmad-output",
    "planning_artifacts": "_bmad-output/planning-artifacts",
    "implementation_artifacts": "_bmad-output/implementation-artifacts",
}


def _check_symlink_component(root: Path, rel_path: Path) -> tuple[bool, OSError | None]:
    cur = root
    for part in rel_path.parts:
        cur = cur / part
        try:
            if cur.is_symlink():
                return True, None
        except OSError as exc:
            return False, exc
    return False, None


def _has_symlink_component(root: Path, rel_path: Path) -> bool:
    has_sym, err = _check_symlink_component(root, rel_path)
    return has_sym or err is not None


def _validate_safe_rel_path(
    root: Path,
    val: Any,
    label: str,
    *,
    require_exists: bool = False,
    require_file: bool = False,
    require_dir: bool = False,
    expected_canonical: str | None = None,
    allowed_prefixes: tuple[str, ...] | None = None,
) -> tuple[Path | None, str | None]:
    """Validate a configured relative path for lexical safety, containment, and symlink freedom."""
    if not isinstance(val, str) or not val.strip():
        return None, f"{label}: must be a non-empty string"
    if val != val.strip():
        return None, f"{label}: path must not have leading or trailing whitespace ({val!r})"
    if "\x00" in val or val.startswith(("/", "\\")) or "\\" in val:
        return None, f"{label}: unsafe relative path ({val!r})"
    rel_path = Path(val)
    if rel_path.is_absolute() or ".." in rel_path.parts or not rel_path.parts or rel_path.parts == (".",):
        return None, f"{label}: path traversal or invalid relative path rejected ({val!r})"
    has_sym, sym_err = _check_symlink_component(root, rel_path)
    if sym_err is not None:
        return None, f"{label}: unreadable path ({sym_err})"
    if has_sym:
        return None, f"{label}: symlink component rejected inside repository root ({val!r})"
    candidate = root / rel_path
    try:
        resolved = candidate.resolve(strict=False)
    except (ValueError, RuntimeError, OSError) as exc:
        return None, f"{label}: failed to resolve path {val!r} ({exc})"
    if not resolved.is_relative_to(root):
        return None, f"{label}: resolved path escapes repository root ({val!r})"

    norm_rel = rel_path.as_posix()
    if expected_canonical is not None and norm_rel != expected_canonical:
        return None, f"{label}: must match canonical path {expected_canonical!r}, got {val!r}"
    if allowed_prefixes is not None and not any(
        norm_rel == pref.rstrip("/") or norm_rel.startswith(pref) for pref in allowed_prefixes
    ):
        return None, f"{label}: path {val!r} must reside under {' or '.join(allowed_prefixes)}"

    if require_exists or require_file or require_dir:
        try:
            if not candidate.exists():
                return None, f"{label}: configured path does not exist ({val!r})"
            if require_file and not candidate.is_file():
                return None, f"{label}: configured path is not a regular file ({val!r})"
            if require_dir and not candidate.is_dir():
                return None, f"{label}: configured path is not a directory ({val!r})"
        except OSError as exc:
            return None, f"{label}: unreadable path {val!r} ({exc})"
    return candidate, None


def _scan_dir_for_symlinks(root: Path, rel_dir: str) -> list[str]:
    """Recursively scan `root / rel_dir` for any symlink (files or dirs) without following links."""
    errs: list[str] = []
    target = root / rel_dir
    try:
        if target.is_symlink():
            errs.append(f"{rel_dir}: directory is a symlink (forbidden)")
            return errs
        if not target.exists() or not target.is_dir():
            return errs
    except OSError as exc:
        errs.append(f"{rel_dir}: unreadable directory during symlink scan ({exc})")
        return errs

    def _on_walk_error(exc: OSError) -> None:
        errs.append(f"{rel_dir}: unreadable directory during symlink scan ({exc})")

    for dirpath, dirnames, filenames in os.walk(target, followlinks=False, onerror=_on_walk_error):
        dp = Path(dirpath)
        for dname in sorted(dirnames):
            cand = dp / dname
            try:
                if cand.is_symlink():
                    rel = cand.relative_to(root).as_posix()
                    errs.append(f"{rel}: unreferenced symlink directory rejected")
            except OSError as exc:
                errs.append(f"{rel_dir}: unreadable entry during symlink scan ({exc})")
        for fname in sorted(filenames):
            cand = dp / fname
            try:
                if cand.is_symlink():
                    rel = cand.relative_to(root).as_posix()
                    errs.append(f"{rel}: unreferenced symlink file rejected")
            except OSError as exc:
                errs.append(f"{rel_dir}: unreadable entry during symlink scan ({exc})")
    return errs


def _read_safe_artifact(root: Path, rel_str: str) -> tuple[str | None, str | None]:
    """Read a required UTF-8 artifact inside `root`, rejecting symlinks/escapes/empty files."""
    if "\x00" in rel_str or rel_str.startswith(("/", "\\")) or "\\" in rel_str:
        return None, f"{rel_str}: unsafe relative path"
    rel_path = Path(rel_str)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        return None, f"{rel_str}: path traversal rejected"
    has_sym, sym_err = _check_symlink_component(root, rel_path)
    if sym_err is not None:
        return None, f"{rel_str}: unreadable path ({sym_err})"
    if has_sym:
        return None, f"{rel_str}: symlink component rejected inside repository root"
    candidate = root / rel_path
    try:
        resolved = candidate.resolve(strict=False)
    except (ValueError, RuntimeError, OSError) as exc:
        return None, f"{rel_str}: failed to resolve path ({exc})"
    if not resolved.is_relative_to(root):
        return None, f"{rel_str}: resolved path escapes repository root"
    try:
        if not candidate.exists():
            return None, f"{rel_str}: missing required artifact"
        if not candidate.is_file():
            return None, f"{rel_str}: path is not a regular file"
        text = candidate.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as exc:
        return None, f"{rel_str}: unreadable UTF-8 file ({exc})"
    if "\x00" in text:
        return None, f"{rel_str}: embedded NUL byte in file"
    if not text.strip():
        return None, f"{rel_str}: empty file"
    return text, None


# ---------------------------------------------------------------------------
# Individual BMAD validators
# ---------------------------------------------------------------------------


def _validate_config_yaml(
    text: str,
    root: Path,
) -> tuple[list[str], list[str], dict[str, Any] | None]:
    """Return `(config_errors, gate_d_errors, parsed_dict)`."""
    errs: list[str] = []
    gd_errs: list[str] = []
    try:
        data = parse_yaml_strict(text)
    except YamlParseError as exc:
        return [f"_bmad/config.yaml: YamlParseError: {exc}"], [], None
    if not isinstance(data, dict):
        return ["_bmad/config.yaml: root YAML value must be a mapping"], [], None

    required_top = (
        "schema_version",
        "bmad_version",
        "project",
        "gate_d",
        "paths",
        "traceability",
        "verification_hooks",
    )
    for key in required_top:
        if key not in data:
            errs.append(f"_bmad/config.yaml: missing top-level key '{key}'")

    project = data.get("project")
    if not isinstance(project, dict):
        errs.append("_bmad/config.yaml: 'project' must be a mapping")
    else:
        if project.get("name") != "rig-marketing-skills":
            errs.append("_bmad/config.yaml: project.name must be 'rig-marketing-skills'")
        if project.get("target_repo") != "mrodgersjs-web/rig-marketing-skills":
            errs.append("_bmad/config.yaml: project.target_repo must be 'mrodgersjs-web/rig-marketing-skills'")
        if project.get("collision_guard_blocked_repo") != "mrodgersjs-web/marketing-skills":
            errs.append(
                "_bmad/config.yaml: project.collision_guard_blocked_repo must be 'mrodgersjs-web/marketing-skills'"
            )

    gate_d = data.get("gate_d")
    if not isinstance(gate_d, dict):
        gd_errs.append("_bmad/config.yaml: 'gate_d' must be a mapping")
    else:
        if gate_d.get("policy") != "strict":
            gd_errs.append("_bmad/config.yaml: gate_d.policy must be 'strict'")
        if gate_d.get("send_executed_default") is not False:
            gd_errs.append("_bmad/config.yaml: gate_d.send_executed_default must be strictly false")
        if gate_d.get("drafts_only_default") is not True:
            gd_errs.append("_bmad/config.yaml: gate_d.drafts_only_default must be strictly true")
        if gate_d.get("allow_bypass_flags") is not False:
            gd_errs.append("_bmad/config.yaml: gate_d.allow_bypass_flags must be strictly false")
        if gate_d.get("skip_equals_pass") is not False:
            gd_errs.append("_bmad/config.yaml: gate_d.skip_equals_pass must be strictly false")

    paths = data.get("paths")
    if not isinstance(paths, dict):
        errs.append("_bmad/config.yaml: 'paths' must be a mapping")
    else:
        for pkey, expected_rel in EXPECTED_CONFIG_ARTIFACT_PATHS.items():
            _, p_err = _validate_safe_rel_path(
                root,
                paths.get(pkey),
                f"_bmad/config.yaml: paths.{pkey}",
                require_exists=True,
                require_file=True,
                expected_canonical=expected_rel,
                allowed_prefixes=("_bmad/", "_bmad-output/"),
            )
            if p_err is not None:
                errs.append(p_err)
        for pkey, val in paths.items():
            if pkey in EXPECTED_CONFIG_ARTIFACT_PATHS:
                continue
            if pkey in EXPECTED_CONFIG_DIR_PATHS:
                _, p_err = _validate_safe_rel_path(
                    root,
                    val,
                    f"_bmad/config.yaml: paths.{pkey}",
                    require_exists=True,
                    require_dir=True,
                    expected_canonical=EXPECTED_CONFIG_DIR_PATHS[pkey],
                    allowed_prefixes=("_bmad/", "_bmad-output/"),
                )
            else:
                # Non-BMAD paths (e.g. ralph_root, path_contract): enforce lexical, containment,
                # and symlink safety without requiring external dirs on BMAD-only fixtures.
                _, p_err = _validate_safe_rel_path(
                    root,
                    val,
                    f"_bmad/config.yaml: paths.{pkey}",
                )
            if p_err is not None:
                errs.append(p_err)

    trace = data.get("traceability")
    if not isinstance(trace, dict):
        errs.append("_bmad/config.yaml: 'traceability' must be a mapping")
    else:
        for tkey in ("goal_pattern", "fr_pattern", "nfr_pattern", "epic_pattern", "story_pattern"):
            val = trace.get(tkey)
            if not isinstance(val, str) or not val.strip():
                errs.append(f"_bmad/config.yaml: traceability.{tkey} must be a non-empty string")
        min_fr = trace.get("min_fr_count")
        if not _is_strict_int(min_fr) or min_fr < 21:
            errs.append("_bmad/config.yaml: traceability.min_fr_count must be an integer >= 21")

    hooks = data.get("verification_hooks")
    if not isinstance(hooks, dict):
        errs.append("_bmad/config.yaml: 'verification_hooks' must be a mapping")
    else:
        expected_hooks = {
            "bmad_validator": "scripts/verify_bmad.py",
            "order_verifier": "scripts/verify_order.py",
            "ralph_loop": "scripts/ralph_loop.py",
        }
        for hkey, hval in expected_hooks.items():
            if hooks.get(hkey) != hval:
                errs.append(f"_bmad/config.yaml: verification_hooks.{hkey} must be '{hval}'")
        for hkey, hval in hooks.items():
            _, h_err = _validate_safe_rel_path(
                root,
                hval,
                f"_bmad/config.yaml: verification_hooks.{hkey}",
            )
            if h_err is not None:
                errs.append(h_err)

    return errs, gd_errs, data


def _validate_workflow_yaml(
    text: str,
    root: Path,
) -> tuple[list[str], list[str], dict[str, Any] | None]:
    errs: list[str] = []
    gd_errs: list[str] = []
    rel = "_bmad/workflows/marketing-skills-delivery.yaml"
    try:
        data = parse_yaml_strict(text)
    except YamlParseError as exc:
        return [f"{rel}: YamlParseError: {exc}"], [], None
    if not isinstance(data, dict):
        return [f"{rel}: root YAML value must be a mapping"], [], None

    for key in ("schema_version", "workflow_id", "name", "project", "gate_d", "phases", "verification_gates"):
        if key not in data:
            errs.append(f"{rel}: missing top-level key '{key}'")

    if data.get("project") != "rig-marketing-skills":
        errs.append(f"{rel}: project must be 'rig-marketing-skills'")

    gate_d = data.get("gate_d")
    if not isinstance(gate_d, dict):
        gd_errs.append(f"{rel}: 'gate_d' must be a mapping")
    else:
        if gate_d.get("policy") != "strict":
            gd_errs.append(f"{rel}: gate_d.policy must be 'strict'")
        if gate_d.get("send_executed") is not False:
            gd_errs.append(f"{rel}: gate_d.send_executed must be strictly false")
        if gate_d.get("drafts_only") is not True:
            gd_errs.append(f"{rel}: gate_d.drafts_only must be strictly true")

    phases = data.get("phases")
    if not isinstance(phases, list) or len(phases) < 4:
        errs.append(f"{rel}: 'phases' must be a list with at least 4 entries")
    else:
        for idx, phase in enumerate(phases):
            if not isinstance(phase, dict):
                errs.append(f"{rel}: phases[{idx}] must be a mapping")
                continue
            if not isinstance(phase.get("id"), str) or not phase["id"].strip():
                errs.append(f"{rel}: phases[{idx}].id must be a non-empty string")
            if not isinstance(phase.get("name"), str) or not phase["name"].strip():
                errs.append(f"{rel}: phases[{idx}].name must be a non-empty string")
            has_artifact = "artifact" in phase
            has_artifacts = "artifacts" in phase
            if not has_artifact and not has_artifacts:
                errs.append(f"{rel}: phases[{idx}] must declare 'artifact' or 'artifacts'")
            if has_artifact:
                _, a_err = _validate_safe_rel_path(
                    root,
                    phase.get("artifact"),
                    f"{rel}: phases[{idx}].artifact",
                    require_exists=True,
                    require_file=True,
                    allowed_prefixes=("_bmad/", "_bmad-output/"),
                )
                if a_err is not None:
                    errs.append(a_err)
            if has_artifacts:
                arts = phase.get("artifacts")
                if not isinstance(arts, list) or not arts:
                    errs.append(f"{rel}: phases[{idx}].artifacts must be a non-empty list")
                else:
                    for aidx, aval in enumerate(arts):
                        _, a_err = _validate_safe_rel_path(
                            root,
                            aval,
                            f"{rel}: phases[{idx}].artifacts[{aidx}]",
                            require_exists=True,
                            require_file=True,
                            allowed_prefixes=("_bmad/", "_bmad-output/"),
                        )
                        if a_err is not None:
                            errs.append(a_err)
            if "ralph_contract" in phase:
                _, rc_err = _validate_safe_rel_path(
                    root,
                    phase.get("ralph_contract"),
                    f"{rel}: phases[{idx}].ralph_contract",
                )
                if rc_err is not None:
                    errs.append(rc_err)

    gates = data.get("verification_gates")
    if not isinstance(gates, list) or not gates:
        errs.append(f"{rel}: 'verification_gates' must be a non-empty list")
    else:
        scripts_seen: set[str] = set()
        for idx, gate in enumerate(gates):
            if not isinstance(gate, dict):
                errs.append(f"{rel}: verification_gates[{idx}] must be a mapping")
                continue
            script = gate.get("script")
            _, s_err = _validate_safe_rel_path(
                root,
                script,
                f"{rel}: verification_gates[{idx}].script",
            )
            if s_err is not None:
                errs.append(s_err)
            elif isinstance(script, str):
                scripts_seen.add(script)
        for req_script in ("scripts/verify_bmad.py", "scripts/verify_order.py", "scripts/ralph_loop.py"):
            if req_script not in scripts_seen:
                errs.append(f"{rel}: verification_gates missing required script '{req_script}'")

    return errs, gd_errs, data


def _validate_sprint_status_yaml(
    text: str,
) -> tuple[list[str], list[str], set[str], set[str]]:
    """Return `(sprint_errors, gate_d_errors, epic_ids, story_ids)`."""
    errs: list[str] = []
    gd_errs: list[str] = []
    epic_ids: set[str] = set()
    story_ids: set[str] = set()
    rel = "_bmad-output/implementation-artifacts/sprint-status.yaml"

    try:
        data = parse_yaml_strict(text)
    except YamlParseError as exc:
        return [f"{rel}: YamlParseError: {exc}"], [], epic_ids, story_ids
    if not isinstance(data, dict):
        return [f"{rel}: root YAML value must be a mapping"], [], epic_ids, story_ids

    for key in ("schema_version", "project", "gate_d", "epics"):
        if key not in data:
            errs.append(f"{rel}: missing top-level key '{key}'")

    if data.get("project") != "rig-marketing-skills":
        errs.append(f"{rel}: project must be 'rig-marketing-skills'")

    gate_d = data.get("gate_d")
    if not isinstance(gate_d, dict):
        gd_errs.append(f"{rel}: 'gate_d' must be a mapping")
    else:
        if gate_d.get("policy") != "strict":
            gd_errs.append(f"{rel}: gate_d.policy must be 'strict'")
        if gate_d.get("send_executed") is not False:
            gd_errs.append(f"{rel}: gate_d.send_executed must be strictly false")
        if gate_d.get("drafts_only") is not True:
            gd_errs.append(f"{rel}: gate_d.drafts_only must be strictly true")

    epics = data.get("epics")
    if not isinstance(epics, list) or not epics:
        errs.append(f"{rel}: 'epics' must be a non-empty list")
        return errs, gd_errs, epic_ids, story_ids

    for idx, epic in enumerate(epics):
        if not isinstance(epic, dict):
            errs.append(f"{rel}: epics[{idx}] must be a mapping")
            continue
        eid = epic.get("id")
        if not isinstance(eid, str) or not STRICT_EPIC_ID_RE.fullmatch(eid):
            errs.append(f"{rel}: epics[{idx}].id invalid ({eid!r})")
            continue
        if eid in epic_ids:
            errs.append(f"{rel}: duplicate epic id '{eid}'")
        epic_ids.add(eid)

        milestone = epic.get("milestone")
        if not isinstance(milestone, str) or not MILESTONE_RE.fullmatch(milestone):
            errs.append(f"{rel}: {eid}: invalid milestone {milestone!r}")

        title = epic.get("title")
        if not isinstance(title, str) or not title.strip():
            errs.append(f"{rel}: {eid}: title must be a non-empty string")

        estatus = epic.get("status")
        if not isinstance(estatus, str) or estatus not in VALID_SPRINT_STATUSES:
            errs.append(
                f"{rel}: {eid}: invalid status {estatus!r} (expected one of {sorted(VALID_SPRINT_STATUSES)})"
            )

        stories = epic.get("stories")
        if not isinstance(stories, list) or not stories:
            errs.append(f"{rel}: {eid}: 'stories' must be a non-empty list")
            continue

        epic_num = eid.split("-", 1)[1]
        for sidx, story in enumerate(stories):
            if not isinstance(story, dict):
                errs.append(f"{rel}: {eid}.stories[{sidx}] must be a mapping")
                continue
            sid = story.get("id")
            if not isinstance(sid, str) or not STRICT_STORY_ID_RE.fullmatch(sid):
                errs.append(f"{rel}: {eid}.stories[{sidx}].id invalid ({sid!r})")
                continue
            if sid in story_ids:
                errs.append(f"{rel}: duplicate story id '{sid}'")
            story_ids.add(sid)

            story_epic_num = sid.split("-", 1)[1].split(".", 1)[0]
            if story_epic_num != epic_num:
                errs.append(
                    f"{rel}: story parenting error: {sid} belongs to EPIC-{story_epic_num}, not parent {eid}"
                )

            stitle = story.get("title")
            if not isinstance(stitle, str) or not stitle.strip():
                errs.append(f"{rel}: {sid}: title must be a non-empty string")

            sstatus = story.get("status")
            if not isinstance(sstatus, str) or sstatus not in VALID_SPRINT_STATUSES:
                errs.append(
                    f"{rel}: {sid}: invalid status {sstatus!r} (expected one of {sorted(VALID_SPRINT_STATUSES)})"
                )
            else:
                if estatus == "done" and sstatus != "done":
                    errs.append(
                        f"{rel}: epic/story consistency error: {eid} is 'done' while child {sid} is '{sstatus}'"
                    )
                if estatus == "planned" and sstatus != "planned":
                    errs.append(
                        f"{rel}: epic/story consistency error: {eid} is 'planned' while child {sid} is '{sstatus}'"
                    )

    return errs, gd_errs, epic_ids, story_ids


def _invalid_root_result(root: Path, reason: str) -> dict[str, Any]:
    return {
        "status": "FAIL",
        "artifacts_checked": list(CANONICAL_ARTIFACTS),
        "traceability_ok": False,
        "errors": [f"root: invalid repository root {str(root)!r}: {reason}"],
        "root": str(root),
        "checks": {name: False for name in CANONICAL_CHECKS},
        "summary": {
            "goals_defined": 0,
            "frs_defined": 0,
            "nfrs_defined": 0,
            "epics_defined": 0,
            "stories_defined": 0,
            "readiness_verdict": None,
        },
    }


def verify(root: Path) -> dict[str, Any]:
    """Run all deterministic BMAD Estate checks against `root`."""
    raw_root = str(root)
    if "\x00" in raw_root:
        return _invalid_root_result(root, "embedded NUL byte in path")
    try:
        resolved_root = root.resolve()
    except (ValueError, RuntimeError, OSError) as exc:
        return _invalid_root_result(root, str(exc))
    try:
        if not resolved_root.exists() or not resolved_root.is_dir():
            return _invalid_root_result(resolved_root, "directory does not exist")
        os.listdir(resolved_root)
    except OSError as exc:
        return _invalid_root_result(resolved_root, f"unreadable directory: {exc}")

    contents: dict[str, str] = {}
    read_errors: dict[str, str] = {}
    for rel in CANONICAL_ARTIFACTS:
        text, err = _read_safe_artifact(resolved_root, rel)
        if err is not None:
            read_errors[rel] = err
        elif text is not None:
            contents[rel] = text

    config_errs: list[str] = []
    workflow_errs: list[str] = []
    planning_errs: list[str] = []
    sprint_errs: list[str] = []
    trace_errs: list[str] = []
    gate_d_errs: list[str] = []
    verdict_errs: list[str] = []

    # 0. Recursive stray-symlink scan across _bmad/ and _bmad-output/
    bmad_symlink_errs = _scan_dir_for_symlinks(resolved_root, "_bmad")
    if bmad_symlink_errs:
        config_errs.extend(bmad_symlink_errs)
    bmad_output_symlink_errs = _scan_dir_for_symlinks(resolved_root, "_bmad-output")
    if bmad_output_symlink_errs:
        planning_errs.extend(bmad_output_symlink_errs)

    # 1. Config YAML
    cfg_rel = "_bmad/config.yaml"
    if cfg_rel in read_errors:
        config_errs.append(read_errors[cfg_rel])
    else:
        c_errs, c_gd_errs, _ = _validate_config_yaml(contents[cfg_rel], resolved_root)
        config_errs.extend(c_errs)
        gate_d_errs.extend(c_gd_errs)

    # 2. Workflow YAML
    wf_rel = "_bmad/workflows/marketing-skills-delivery.yaml"
    if wf_rel in read_errors:
        workflow_errs.append(read_errors[wf_rel])
    else:
        w_errs, w_gd_errs, _ = _validate_workflow_yaml(contents[wf_rel], resolved_root)
        workflow_errs.extend(w_errs)
        gate_d_errs.extend(w_gd_errs)

    # 3. Planning Markdown artifacts presence & Gate-D checks
    for md_rel in PLANNING_MARKDOWN_ARTIFACTS:
        if md_rel in read_errors:
            planning_errs.append(read_errors[md_rel])
            continue
        md_text = contents[md_rel]
        if not GATE_D_MENTION_RE.search(md_text):
            gate_d_errs.append(f"{md_rel}: missing Gate-D policy declaration")
        if not (GATE_D_FALSE_RE.search(md_text) or GATE_D_DRAFTS_RE.search(md_text)):
            gate_d_errs.append(f"{md_rel}: missing drafts-only or send_executed: false declaration")
        if GATE_D_TAMPER_TRUE_RE.search(md_text):
            gate_d_errs.append(f"{md_rel}: prohibited Gate-D tamper detected (send_executed set to true)")

    # 4. Sprint status YAML
    sprint_rel = "_bmad-output/implementation-artifacts/sprint-status.yaml"
    sprint_epics: set[str] = set()
    sprint_stories: set[str] = set()
    sprint_parsed_ok = False
    if sprint_rel in read_errors:
        sprint_errs.append(read_errors[sprint_rel])
    else:
        s_errs, s_gd_errs, sprint_epics, sprint_stories = _validate_sprint_status_yaml(contents[sprint_rel])
        sprint_errs.extend(s_errs)
        gate_d_errs.extend(s_gd_errs)
        sprint_parsed_ok = not any("YamlParseError" in e or "root YAML value" in e for e in s_errs)

    # 5. Cross-artifact traceability
    brief_text = contents.get("_bmad-output/planning-artifacts/product-brief.md")
    prd_text = contents.get("_bmad-output/planning-artifacts/prd.md")
    arch_text = contents.get("_bmad-output/planning-artifacts/architecture.md")
    epics_text = contents.get("_bmad-output/planning-artifacts/epics-and-stories.md")

    goals_defined = 0
    frs_defined = 0
    nfrs_defined = 0
    epics_defined = 0
    stories_defined = 0

    if brief_text is None or prd_text is None or arch_text is None or epics_text is None or not sprint_parsed_ok:
        trace_errs.append("traceability: one or more required traceability artifacts are missing or unparseable")
    else:
        brief_goals = set(GOAL_ID_RE.findall(brief_text))
        prd_goals = set(GOAL_ID_RE.findall(prd_text))
        goals_defined = len(brief_goals)
        if not brief_goals:
            trace_errs.append("traceability: product-brief.md defines zero GOAL-* identifiers")
        else:
            missing_goals = sorted(brief_goals - prd_goals)
            if missing_goals:
                trace_errs.append(f"traceability: GOAL IDs missing in prd.md: {', '.join(missing_goals)}")

        prd_frs = set(FR_ID_RE.findall(prd_text))
        arch_frs = set(FR_ID_RE.findall(arch_text))
        epics_frs = set(FR_ID_RE.findall(epics_text))
        frs_defined = len(prd_frs)

        if len(prd_frs) < 21:
            trace_errs.append(f"traceability: prd.md defines {len(prd_frs)} FRs (< 21 required)")
        missing_req_frs = sorted(REQUIRED_FRS - prd_frs)
        if missing_req_frs:
            trace_errs.append(f"traceability: required FRs missing in prd.md: {', '.join(missing_req_frs)}")

        missing_arch_frs = sorted(prd_frs - arch_frs)
        if missing_arch_frs:
            trace_errs.append(
                f"traceability: FRs defined in prd.md missing in architecture.md: {', '.join(missing_arch_frs)}"
            )
        missing_epics_frs = sorted(prd_frs - epics_frs)
        if missing_epics_frs:
            trace_errs.append(
                f"traceability: FRs defined in prd.md missing in epics-and-stories.md: {', '.join(missing_epics_frs)}"
            )

        prd_nfrs = set(NFR_ID_RE.findall(prd_text))
        arch_nfrs = set(NFR_ID_RE.findall(arch_text))
        nfrs_defined = len(prd_nfrs)
        if not prd_nfrs:
            trace_errs.append("traceability: prd.md defines zero NFR-* identifiers")
        else:
            missing_arch_nfrs = sorted(prd_nfrs - arch_nfrs)
            if missing_arch_nfrs:
                trace_errs.append(
                    f"traceability: NFRs defined in prd.md missing in architecture.md: {', '.join(missing_arch_nfrs)}"
                )

        doc_epics = set(EPIC_ID_RE.findall(epics_text))
        epics_defined = len(doc_epics)
        missing_req_epics = sorted(REQUIRED_EPICS - doc_epics)
        if missing_req_epics:
            trace_errs.append(
                f"traceability: required EPICs missing in epics-and-stories.md: {', '.join(missing_req_epics)}"
            )
        missing_sprint_epics = sorted(doc_epics - sprint_epics)
        if missing_sprint_epics:
            trace_errs.append(
                f"traceability: EPICs from epics-and-stories.md missing in sprint-status.yaml: "
                f"{', '.join(missing_sprint_epics)}"
            )
        extra_sprint_epics = sorted(sprint_epics - doc_epics)
        if extra_sprint_epics:
            trace_errs.append(
                f"traceability: EPICs in sprint-status.yaml not in epics-and-stories.md: "
                f"{', '.join(extra_sprint_epics)}"
            )

        doc_stories = set(STORY_ID_RE.findall(epics_text))
        stories_defined = len(doc_stories)
        if len(doc_stories) < 6:
            trace_errs.append(f"traceability: epics-and-stories.md defines {len(doc_stories)} stories (< 6 required)")
        missing_sprint_stories = sorted(doc_stories - sprint_stories)
        if missing_sprint_stories:
            trace_errs.append(
                f"traceability: STORY IDs from epics-and-stories.md missing in sprint-status.yaml: "
                f"{', '.join(missing_sprint_stories)}"
            )
        extra_sprint_stories = sorted(sprint_stories - doc_stories)
        if extra_sprint_stories:
            trace_errs.append(
                f"traceability: STORY IDs in sprint-status.yaml not in epics-and-stories.md: "
                f"{', '.join(extra_sprint_stories)}"
            )

    # 6. Readiness verdict
    readiness_rel = "_bmad-output/planning-artifacts/implementation-readiness-report.md"
    readiness_verdict_value: str | None = None
    readiness_text = contents.get(readiness_rel)
    if readiness_text is None:
        verdict_errs.append(f"{readiness_rel}: missing or unreadable readiness report")
    else:
        matches = [m.strip(" \t*_`") for m in VERDICT_LINE_RE.findall(readiness_text)]
        if not matches:
            verdict_errs.append(f"{readiness_rel}: missing 'Verdict: READY' line")
        elif len(matches) != 1:
            readiness_verdict_value = matches[0].upper() if matches[0] else None
            verdict_errs.append(
                f"{readiness_rel}: expected exactly 1 readiness verdict declaration, found {len(matches)}: {matches!r}"
            )
        else:
            readiness_verdict_value = matches[0].upper() if matches[0] else None
            if matches[0].upper() != "READY":
                verdict_errs.append(
                    f"{readiness_rel}: readiness verdict must be strictly 'READY', got {matches[0]!r}"
                )

    checks = {
        "config_yaml": len(config_errs) == 0,
        "workflow_yaml": len(workflow_errs) == 0,
        "planning_artifacts": len(planning_errs) == 0,
        "sprint_status_yaml": len(sprint_errs) == 0,
        "traceability": len(trace_errs) == 0,
        "gate_d_policy": len(gate_d_errs) == 0,
        "readiness_verdict": len(verdict_errs) == 0,
    }

    all_errors: list[str] = []
    for group in (
        config_errs,
        workflow_errs,
        planning_errs,
        sprint_errs,
        trace_errs,
        gate_d_errs,
        verdict_errs,
    ):
        all_errors.extend(group)

    traceability_ok = checks["traceability"]
    return {
        "status": "PASS" if len(all_errors) == 0 else "FAIL",
        "artifacts_checked": list(CANONICAL_ARTIFACTS),
        "traceability_ok": traceability_ok,
        "errors": all_errors,
        "root": str(resolved_root),
        "checks": checks,
        "summary": {
            "goals_defined": goals_defined,
            "frs_defined": frs_defined,
            "nfrs_defined": nfrs_defined,
            "epics_defined": epics_defined,
            "stories_defined": stories_defined,
            "readiness_verdict": readiness_verdict_value,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify BMAD Estate artifacts and traceability.")
    parser.add_argument("--json", action="store_true", help="Emit JSON result to stdout")
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory to verify",
    )
    args = parser.parse_args(argv)

    result = verify(args.root)
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"BMAD Estate verification: {result['status']} [{result['root']}]")
        for name, ok in result["checks"].items():
            mark = "OK" if ok else "FAIL"
            print(f"  [{mark}] {name}")
        for err in result["errors"]:
            print(f"  ERROR: {err}", file=sys.stderr)

    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Fail-closed pure-stdlib validator for the RIG 14-Product Catalog & 16-Vertical Engine.

Validates:
- Path safety, containment, and zero symlinks inside products/
- Draft 2020-12 JSON Schema compliance for all 14 product.json files
- 3-way catalog/disk/canonical parity and field parity
- Exclusions guard (31 excluded repos, zero overlap, minor-athlete PII leak guard)
- Product pack completeness and M3-ready playbooks.json invariants
- Skill slug verification against index.json + grokobot-marketing
- Exact 16-vertical / 48-package matrix in products/rig-company-os/verticals.json
- Product-specific legal & brand compliance locks (TransformFit, RecruitTrek,
  Rungaroo, RIG Studios, RIG Bots, RIG OSS Suite, RIG Company OS)
- Zero placeholders and zero fabricated testimonials across products/**
"""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
from pathlib import Path
from typing import Any

CANONICAL_14_PRODUCTS: tuple[str, ...] = (
    "rig-company-os",
    "rig-bots",
    "rig-factories",
    "rig-studios",
    "strategy-with-mike",
    "rig-web-design",
    "rig-career-services",
    "rig-local-developers",
    "denver-ai-class",
    "transformfit",
    "recruittrek",
    "rungaroo",
    "rig-studios-chrome-extension",
    "rig-oss-suite",
)

CANONICAL_16_VERTICALS: tuple[str, ...] = (
    "cpa-firms",
    "construction",
    "electrical-contractors",
    "home-services",
    "dental-medspa",
    "law-firms",
    "manufacturing",
    "consultancies",
    "software",
    "career-services",
    "rig-bots",
    "hire-mike",
    "free-website",
    "local-businesses",
    "web-design",
    "local-developers",
)

EXPECTED_VERTICAL_PRICES: dict[str, tuple[int, int, int]] = {
    "cpa-firms": (49, 950, 4950),
    "construction": (49, 950, 4950),
    "electrical-contractors": (49, 950, 4950),
    "home-services": (49, 950, 4950),
    "dental-medspa": (49, 950, 4950),
    "law-firms": (49, 950, 4950),
    "manufacturing": (49, 950, 4950),
    "consultancies": (49, 950, 4950),
    "software": (99, 1500, 7500),
    "career-services": (29, 450, 2500),
    "rig-bots": (49, 950, 4950),
    "hire-mike": (99, 1500, 7500),
    "free-website": (49, 950, 4950),
    "local-businesses": (49, 750, 3500),
    "web-design": (79, 1800, 5400),
    "local-developers": (79, 1250, 5500),
}

CANONICAL_24_BOTS: dict[str, tuple[str, ...]] = {
    "front_office_desk_companions": ("Callback", "Recall", "Leak", "Route"),
    "records_pipeline": ("Intake", "Check", "Schedule", "Conflict", "Draft", "Receipt"),
    "offers_and_proof": ("Scope", "Quote", "Evidence"),
    "finance_and_legal": ("Cost", "Cashflow", "Contract", "Compliance", "Privacy", "Risk"),
    "design_and_growth": ("Design", "Content", "Film", "Conversion", "Voice"),
}

CANONICAL_21_STUDIOS: dict[str, tuple[str, ...]] = {
    "Revenue": ("GTM Studio", "Sales Studio", "Partnerships Studio", "Customer Success Studio"),
    "Intelligence": ("Strategy Studio", "Research Studio", "OS Intelligence Studio", "Data Studio"),
    "Build": ("App Studio", "AI Engineering Studio", "Product Studio", "Security Studio"),
    "Brand & Content": ("Design Studio", "Content Studio", "Film Studio", "LinkedIn Studio", "Instagram Studio"),
    "Company": ("Finance Studio", "Legal Studio", "Recruiting Studio", "Operations Studio"),
}

CANONICAL_7_MIT_OSS_REPOS: tuple[str, ...] = (
    "rigforge",
    "proof-studio",
    "proof-gate-action",
    "rig-os-agency",
    "rig-capabilities",
    "rig-marketplace",
    "rig-free-agent-kit",
)

CANONICAL_7_BOTS: frozenset[str] = frozenset(
    {
        "grokobot-seo",
        "grokobot-ads",
        "grokobot-outbound",
        "grokobot-content",
        "grokobot-social",
        "grokobot-analytics",
        "grokobot-cro",
    }
)

CANONICAL_9_THEMES: frozenset[str] = frozenset(
    {
        "Ads",
        "Analytics",
        "Content",
        "Creative",
        "Outbound",
        "Product",
        "SEO",
        "Social",
        "Video",
    }
)

CANONICAL_RISK_CLASSES: frozenset[str] = frozenset(
    {"read", "draft", "send", "publish", "spend", "mutate"}
)
OUTWARD_RISK_CLASSES: frozenset[str] = frozenset({"send", "publish", "spend", "mutate"})

REQUIRED_CRITICAL_EXCLUSIONS: frozenset[str] = frozenset(
    {
        "craft-anything",
        "bench-rig",
        "marketing-skills",
        "rig-codex-teams",
        "Autonomous-Company",
        "bmad-estate",
        "rig-gtm-factory",
        "rig-product-os",
        "rig-skills",
        "rig-memory-os",
        "jacob-film-studio",
        "jacob-x-studio",
        "jacob-x-weekly",
        "alex-recruiting-rebuilt",
        "traject-jen-rodgers",
        "james-job-launch",
        "home-assistant-big-birch",
        "zelda-blood",
        "ocarina-blood",
        "birch-rig-boots",
    }
)

FORBIDDEN_LEAK_SLUGS: tuple[str, ...] = (
    "jacob-film-studio",
    "jacob-x-studio",
    "jacob-x-weekly",
    "alex-recruiting-rebuilt",
    "traject-jen-rodgers",
    "home-assistant-big-birch",
    "craft-anything",
    "bench-rig",
    "benchpep",
)

COMPLIANCE_CHECK_NAMES: tuple[str, ...] = (
    "path_safety",
    "schema_valid",
    "catalog_parity",
    "exclusions_guard",
    "product_files_complete",
    "skill_references_valid",
    "verticals_and_packages",
    "transformfit_privacy_compliance",
    "recruittrek_compliance",
    "rungaroo_ownership",
    "rig_studios_hard_limits",
    "rig_bots_24_canonical",
    "rig_oss_suite_ip_guard",
    "rig_company_os_doctrine",
    "no_placeholders_or_fake_testimonials",
)

TRANSFORMFIT_DISALLOWED_AD_SKILLS: frozenset[str] = frozenset(
    {"google-ads"}
)

_PIXEL_RE = re.compile(
    r"(?i)\b(?:meta\s+pixel|facebook\s+pixel|google\s+ads\s+pixel|tiktok\s+pixel|"
    r"linkedin\s+insight\s+tag|retargeting\s+pixel|third-party\s+ad\s+pixel)\b"
)
_NEGATION_RE = re.compile(
    r"(?i)\b(?:no|not|never|zero|prohibit\w*|forbid\w*|ban\w*|without|disallow\w*|"
    r"do\s+not|must\s+not|block\w*|false|avoid|refuse|prevent\w*)\b"
)
_CLAUSE_BOUNDARY_RE = re.compile(
    r"(?i)(?:[.;:!?\n—]|\b(?:but|however|instead|except)\b)"
)
_RUNGAROO_MISATTRIBUTION_RE = re.compile(
    r"(?i)(?:"
    r"\b(?:rig(?:'s)?|rodgers\s+intelligence(?:\s+group(?:\s+llc)?)?)\b[^.,;\n]{0,40}\btrademark\b"
    r"|\btrademark\b[^.,;\n]{0,40}\b(?:rig|rodgers\s+intelligence(?:\s+group(?:\s+llc)?)?)\b"
    r"|\b(?:owned|published|belongs|property)\s+(?:by|to|of)\s+(?:rig\b|rodgers\s+intelligence(?:\s+group(?:\s+llc)?)?\b)"
    r"|(?:\bcopyright\s+(?:©\s*)?|©\s*)(?:\d{4}\s+)?(?:rig\b|rodgers\s+intelligence(?:\s+group(?:\s+llc)?)?\b)"
    r"|\b(?:product\s+of\s+(?:rig\b|rodgers\s+intelligence(?:\s+group(?:\s+llc)?)?\b)|(?:rig|rodgers\s+intelligence(?:\s+group(?:\s+llc)?)?)\s+product\b)"
    r")"
)
_RECRUITTREK_IS_ARE_GUARANTEED_RE = re.compile(r"(?i)\b(?:is|are)\s+guaranteed\b")
_RECRUITTREK_POSITIVE_GUARANTEE_RE = re.compile(
    r"(?i)\b(?:is|are)\s+guaranteed\b"
    r"|\bguarantee(?:s|d)?\s+(?:a\s+|your\s+)?(?:scholarships?|admissions?|roster|playing\s+time|coach\s+repl(?:y|ies))\b"
)

_PLACEHOLDER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("TODO", re.compile(r"\bTODO\b")),
    ("FIXME", re.compile(r"\bFIXME\b")),
    ("TBD", re.compile(r"\bTBD\b")),
    ("XXX", re.compile(r"\bXXX\b")),
    ("Lorem ipsum", re.compile(r"(?i)\blorem\s+ipsum\b")),
    ("[INSERT...]", re.compile(r"(?i)\[insert\b[^\]]*\]")),
    ("<INSERT...>", re.compile(r"(?i)<insert\b[^>]*>")),
    ("{{template}}", re.compile(r"\{\{[^}]+\}\}")),
    ("John/Jane Doe", re.compile(r"(?i)\b(?:john|jane)\s+doe\b")),
    ("Acme Corp", re.compile(r"(?i)\bacme\s+corp\b")),
    ("example.com", re.compile(r"(?i)\bexample\.com\b")),
)
_PLACEHOLDER_WORD_RE = re.compile(r"(?i)\bplaceholder\b")

_FAKE_QUOTE_ATTR_RE = re.compile(
    r'["”]\s*[—–-]\s*[A-Z][a-z]+(?:\s+[A-Z]\.?(?:[a-z]+)?)?,\s*'
    r"(?:CEO|CFO|COO|CTO|Founder|Owner|Partner|Managing Partner|Manager|Director|VP|Client|Customer)"
)
_FAKE_REVIEW_RE = re.compile(
    r"(?i)\b(?:5-star\s+(?:review|testimonial)|verified\s+(?:client|customer|local\s+client|"
    r"agency|enterprise|executive)\s+(?:testimonial|review)|customer\s+testimonial\s*:)"
)


def _is_non_empty_str(val: Any) -> bool:
    return isinstance(val, str) and bool(val.strip())


def _get_str(obj: dict[str, Any], key: str) -> str | None:
    """Return obj[key] strictly when it is a str, otherwise None (never coerces non-strings)."""
    val = obj.get(key)
    return val if isinstance(val, str) else None


def _is_strict_int(val: Any) -> bool:
    return type(val) is int


def _is_strict_number(val: Any) -> bool:
    return type(val) in (int, float) and math.isfinite(val)


def _is_strict_bool(val: Any) -> bool:
    return type(val) is bool


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"Non-standard JSON constant not allowed: {token}")


def _compile_json_schema_regex(pattern: str) -> re.Pattern[str]:
    """Compile a JSON Schema (ECMA-262) regex pattern using \\Z for unescaped $."""
    out: list[str] = []
    in_char_class = False
    class_start = -1
    i = 0
    n = len(pattern)
    while i < n:
        ch = pattern[i]
        if ch == "\\":
            if i + 1 < n:
                out.append(pattern[i : i + 2])
                i += 2
            else:
                out.append(ch)
                i += 1
        elif in_char_class:
            out.append(ch)
            # A ']' immediately after '[' or '[^' is literal in regex character classes
            if ch == "]" and not (
                i == class_start + 1
                or (i == class_start + 2 and pattern[class_start + 1] == "^")
            ):
                in_char_class = False
            i += 1
        else:
            if ch == "[":
                in_char_class = True
                class_start = i
                out.append(ch)
            elif ch == "$":
                out.append(r"\Z")
            else:
                out.append(ch)
            i += 1
    return re.compile("".join(out))


def _extract_disclosure_text(guardrails: dict[str, Any], *, lowercase: bool = True) -> str:
    """Extract only string values from mandatory_disclosures and rules (never dict keys)."""
    parts: list[str] = []
    for key in ("mandatory_disclosures", "rules"):
        val = guardrails.get(key)
        if isinstance(val, list):
            for item in val:
                if isinstance(item, str):
                    parts.append(item)
    joined = "\n".join(parts)
    return joined.lower() if lowercase else joined


def _has_unnegated_match(text: str, target_re: re.Pattern[str]) -> bool:
    """Return True if any match of target_re lacks negation in its preceding clause."""
    for match in target_re.finditer(text):
        prefix = text[: match.start()]
        last_boundary = -1
        for bmatch in _CLAUSE_BOUNDARY_RE.finditer(prefix):
            last_boundary = bmatch.end()
        clause_prefix = prefix[last_boundary:] if last_boundary != -1 else prefix
        if not _NEGATION_RE.search(clause_prefix):
            return True
    return False


def _safe_resolve(path: Path) -> tuple[Path | None, str | None]:
    raw = str(path)
    if "\x00" in raw:
        return None, "Path contains embedded NUL byte"
    try:
        resolved = path.resolve(strict=True)
    except (ValueError, RuntimeError, OSError) as exc:
        return None, f"Cannot resolve path {raw!r}: {exc}"
    return resolved, None


def _has_symlink_component(base: Path, rel_path: Path) -> bool:
    current = base
    for part in rel_path.parts:
        current = current / part
        try:
            if current.is_symlink():
                return True
        except OSError:
            return True
    return False


def _check_safe_internal_path(
    root_resolved: Path, rel_path: Path, label: str, errors: list[str]
) -> Path | None:
    raw = str(rel_path)
    if "\x00" in raw:
        errors.append(f"{label}: path contains NUL byte")
        return None
    if rel_path.is_absolute() or ".." in rel_path.parts or "\\" in raw:
        errors.append(f"{label}: unsafe relative path {raw!r}")
        return None
    if _has_symlink_component(root_resolved, rel_path):
        errors.append(f"{label}: symlink detected inside repository at {raw!r}")
        return None
    candidate = root_resolved / rel_path
    try:
        resolved = candidate.resolve(strict=True)
    except (ValueError, RuntimeError, OSError) as exc:
        errors.append(f"{label}: missing or unreadable path {raw!r} ({exc})")
        return None
    if not resolved.is_relative_to(root_resolved):
        errors.append(f"{label}: path escapes repository root ({raw!r})")
        return None
    return resolved


def _load_json_safe(path: Path, label: str, errors: list[str]) -> Any | None:
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        errors.append(f"{label}: unable to read UTF-8 file ({exc})")
        return None
    try:
        return json.loads(raw, parse_constant=_reject_json_constant)
    except (json.JSONDecodeError, ValueError) as exc:
        errors.append(f"{label}: invalid JSON ({exc})")
        return None


def _resolve_json_pointer(root_schema: dict[str, Any], ref: str) -> Any | None:
    if not ref.startswith("#/"):
        return None
    parts = ref[2:].split("/")
    node: Any = root_schema
    for part in parts:
        key = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and key in node:
            node = node[key]
        else:
            return None
    return node


def _matches_json_type(instance: Any, expected: str) -> bool:
    if expected == "object":
        return isinstance(instance, dict)
    if expected == "array":
        return isinstance(instance, list)
    if expected == "string":
        return isinstance(instance, str)
    if expected == "integer":
        return _is_strict_int(instance)
    if expected == "number":
        return _is_strict_number(instance)
    if expected == "boolean":
        return _is_strict_bool(instance)
    if expected == "null":
        return instance is None
    return False


def validate_schema_instance(
    instance: Any,
    schema: dict[str, Any],
    label: str,
    root_schema: dict[str, Any],
    errors: list[str],
    _ref_stack: frozenset[str] | None = None,
) -> bool:
    """Pure-stdlib JSON Schema Draft 2020-12 subset validator."""
    if not isinstance(schema, dict):
        errors.append(f"{label}: invalid schema node (expected object)")
        return False
    if _ref_stack is None:
        _ref_stack = frozenset()
    before = len(errors)

    if "$ref" in schema:
        ref = schema["$ref"]
        if not isinstance(ref, str):
            errors.append(f"{label}: invalid $ref value {ref!r}")
            return False
        if ref in _ref_stack:
            errors.append(f"{label}: cyclic $ref {ref!r}")
            return False
        target = _resolve_json_pointer(root_schema, ref)
        if not isinstance(target, dict):
            errors.append(f"{label}: unresolved $ref {ref!r}")
            return False
        validate_schema_instance(
            instance, target, label, root_schema, errors, _ref_stack | {ref}
        )

    if "allOf" in schema and isinstance(schema["allOf"], list):
        for idx, sub in enumerate(schema["allOf"]):
            if isinstance(sub, dict):
                validate_schema_instance(
                    instance, sub, f"{label}.allOf[{idx}]", root_schema, errors, _ref_stack
                )

    if "anyOf" in schema and isinstance(schema["anyOf"], list):
        matched = False
        for sub in schema["anyOf"]:
            if isinstance(sub, dict):
                sub_errs: list[str] = []
                if validate_schema_instance(
                    instance, sub, label, root_schema, sub_errs, _ref_stack
                ):
                    matched = True
                    break
        if not matched:
            errors.append(f"{label}: value did not match anyOf schemas")

    if "oneOf" in schema and isinstance(schema["oneOf"], list):
        matches = 0
        for sub in schema["oneOf"]:
            if isinstance(sub, dict):
                sub_errs = []
                if validate_schema_instance(
                    instance, sub, label, root_schema, sub_errs, _ref_stack
                ):
                    matches += 1
        if matches != 1:
            errors.append(f"{label}: value matched {matches} of oneOf schemas (expected 1)")

    if "type" in schema:
        expected_type = schema["type"]
        if isinstance(expected_type, str):
            if not _matches_json_type(instance, expected_type):
                errors.append(
                    f"{label}: expected type {expected_type!r}, got {type(instance).__name__}"
                )
                return False
        elif isinstance(expected_type, list):
            if not any(
                isinstance(t, str) and _matches_json_type(instance, t) for t in expected_type
            ):
                errors.append(
                    f"{label}: expected one of types {expected_type!r}, got {type(instance).__name__}"
                )
                return False

    if "const" in schema:
        expected_const = schema["const"]
        if type(instance) is not type(expected_const) or instance != expected_const:
            errors.append(f"{label}: expected const {expected_const!r}, got {instance!r}")

    if "enum" in schema and isinstance(schema["enum"], list):
        if not any(
            type(instance) is type(opt) and instance == opt for opt in schema["enum"]
        ):
            errors.append(f"{label}: value {instance!r} not in enum {schema['enum']!r}")

    if isinstance(instance, str):
        if "minLength" in schema and _is_strict_int(schema["minLength"]):
            if len(instance) < schema["minLength"]:
                errors.append(
                    f"{label}: string length {len(instance)} < minLength {schema['minLength']}"
                )
        if "maxLength" in schema and _is_strict_int(schema["maxLength"]):
            if len(instance) > schema["maxLength"]:
                errors.append(
                    f"{label}: string length {len(instance)} > maxLength {schema['maxLength']}"
                )
        if "pattern" in schema and isinstance(schema["pattern"], str):
            try:
                compiled_pat = _compile_json_schema_regex(schema["pattern"])
            except re.error as exc:
                errors.append(
                    f"{label}: invalid regex pattern {schema['pattern']!r} ({exc})"
                )
            else:
                if compiled_pat.search(instance) is None:
                    errors.append(
                        f"{label}: string {instance!r} does not match pattern {schema['pattern']!r}"
                    )

    if _is_strict_number(instance):
        if "minimum" in schema and _is_strict_number(schema["minimum"]):
            if instance < schema["minimum"]:
                errors.append(f"{label}: value {instance} < minimum {schema['minimum']}")
        if "maximum" in schema and _is_strict_number(schema["maximum"]):
            if instance > schema["maximum"]:
                errors.append(f"{label}: value {instance} > maximum {schema['maximum']}")
        if "exclusiveMinimum" in schema and _is_strict_number(schema["exclusiveMinimum"]):
            if instance <= schema["exclusiveMinimum"]:
                errors.append(
                    f"{label}: value {instance} <= exclusiveMinimum {schema['exclusiveMinimum']}"
                )
        if "exclusiveMaximum" in schema and _is_strict_number(schema["exclusiveMaximum"]):
            if instance >= schema["exclusiveMaximum"]:
                errors.append(
                    f"{label}: value {instance} >= exclusiveMaximum {schema['exclusiveMaximum']}"
                )

    if isinstance(instance, list):
        if "minItems" in schema and _is_strict_int(schema["minItems"]):
            if len(instance) < schema["minItems"]:
                errors.append(
                    f"{label}: array length {len(instance)} < minItems {schema['minItems']}"
                )
        if "maxItems" in schema and _is_strict_int(schema["maxItems"]):
            if len(instance) > schema["maxItems"]:
                errors.append(
                    f"{label}: array length {len(instance)} > maxItems {schema['maxItems']}"
                )
        if schema.get("uniqueItems") is True:
            seen_items: set[str] = set()
            for item in instance:
                try:
                    key = json.dumps(
                        item, sort_keys=True, ensure_ascii=False, allow_nan=False
                    )
                except (TypeError, ValueError):
                    key = f"__repr__:{type(item).__name__}:{item!r}"
                if key in seen_items:
                    errors.append(f"{label}: duplicate item in uniqueItems array ({item!r})")
                    break
                seen_items.add(key)
        item_schema = schema.get("items")
        if isinstance(item_schema, dict):
            for idx, item in enumerate(instance):
                validate_schema_instance(
                    item, item_schema, f"{label}[{idx}]", root_schema, errors, _ref_stack
                )

    if isinstance(instance, dict):
        if "minProperties" in schema and _is_strict_int(schema["minProperties"]):
            if len(instance) < schema["minProperties"]:
                errors.append(
                    f"{label}: property count {len(instance)} < minProperties {schema['minProperties']}"
                )
        if "maxProperties" in schema and _is_strict_int(schema["maxProperties"]):
            if len(instance) > schema["maxProperties"]:
                errors.append(
                    f"{label}: property count {len(instance)} > maxProperties {schema['maxProperties']}"
                )
        req = schema.get("required")
        if isinstance(req, list):
            for req_key in req:
                if isinstance(req_key, str) and req_key not in instance:
                    errors.append(f"{label}: missing required key {req_key!r}")
        props = schema.get("properties")
        props_dict = props if isinstance(props, dict) else {}
        addl = schema.get("additionalProperties", True)
        for key, val in instance.items():
            if isinstance(key, str) and key in props_dict and isinstance(props_dict[key], dict):
                validate_schema_instance(
                    val, props_dict[key], f"{label}.{key}", root_schema, errors, _ref_stack
                )
            elif addl is False:
                errors.append(f"{label}: unexpected additional property {key!r}")
            elif isinstance(addl, dict):
                validate_schema_instance(
                    val, addl, f"{label}.{key}", root_schema, errors, _ref_stack
                )

    return len(errors) == before


def _invalid_root_result(root: Path | str, reason: str) -> dict[str, Any]:
    return {
        "status": "FAIL",
        "product_count": 0,
        "vertical_count": 0,
        "package_count": 0,
        "compliance_checks": {name: False for name in COMPLIANCE_CHECK_NAMES},
        "errors": [reason],
        "root": str(root),
    }


def _iter_strings_skipping_keys(obj: Any, skip_keys: frozenset[str], path: str = "") -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    if isinstance(obj, str):
        out.append((path, obj))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            out.extend(_iter_strings_skipping_keys(item, skip_keys, f"{path}[{idx}]"))
    elif isinstance(obj, dict):
        for k, v in obj.items():
            if k in skip_keys:
                continue
            child = f"{path}.{k}" if path else str(k)
            out.extend(_iter_strings_skipping_keys(v, skip_keys, child))
    return out


def _find_nested_true_checkout_enabled(obj: Any, path: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            child = f"{path}.{k}" if path else str(k)
            if k in ("checkoutEnabled", "checkout_enabled") and v is True:
                hits.append(child)
            hits.extend(_find_nested_true_checkout_enabled(v, child))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_find_nested_true_checkout_enabled(item, f"{path}[{idx}]"))
    return hits


def _find_non_empty_testimonial_keys(obj: Any, path: str = "") -> list[str]:
    hits: list[str] = []
    if isinstance(obj, dict):
        for k, v in obj.items():
            child = f"{path}.{k}" if path else str(k)
            if k in ("testimonials", "client_quotes"):
                if isinstance(v, (list, dict, str)) and len(v) > 0:
                    hits.append(child)
                elif v not in (None, False, 0, "", [], {}):
                    hits.append(child)
            hits.extend(_find_non_empty_testimonial_keys(v, child))
    elif isinstance(obj, list):
        for idx, item in enumerate(obj):
            hits.extend(_find_non_empty_testimonial_keys(item, f"{path}[{idx}]"))
    return hits


def _scan_text_for_placeholders_and_fakes(text: str, label: str, errors: list[str]) -> None:
    for pname, pat in _PLACEHOLDER_PATTERNS:
        if pat.search(text):
            errors.append(f"{label}: banned placeholder pattern {pname!r} detected")
    for lineno, line in enumerate(text.splitlines(), start=1):
        if _has_unnegated_match(line, _PLACEHOLDER_WORD_RE):
            errors.append(f"{label}:{lineno}: unnegated 'placeholder' token detected")
        if _FAKE_QUOTE_ATTR_RE.search(line):
            errors.append(f"{label}:{lineno}: fabricated customer quote attribution detected")
        if _has_unnegated_match(line, _FAKE_REVIEW_RE):
            errors.append(f"{label}:{lineno}: fabricated review/testimonial phrasing detected")


def _validate_playbooks(
    slug: str,
    pb_data: Any,
    allowed_skills: set[str],
    errors: list[str],
    skill_errors: list[str],
) -> None:
    label = f"products/{slug}/playbooks.json"
    if not isinstance(pb_data, dict):
        errors.append(f"{label}: root must be a JSON object")
        return
    if pb_data.get("schema_version") != "1.0.0":
        errors.append(f"{label}: schema_version must be '1.0.0'")
    if pb_data.get("product_slug") != slug:
        errors.append(f"{label}: product_slug {pb_data.get('product_slug')!r} != {slug!r}")

    gd = pb_data.get("gate_d_policy")
    if not isinstance(gd, dict):
        errors.append(f"{label}: missing gate_d_policy object")
    else:
        mode = gd.get("default_execution_mode")
        if not isinstance(mode, str) or mode not in ("read", "draft"):
            errors.append(f"{label}: gate_d_policy.default_execution_mode must be 'read' or 'draft'")
        if gd.get("send_executed_default") is not False:
            errors.append(f"{label}: gate_d_policy.send_executed_default must be strictly false")
        if gd.get("allow_bypass_flags") is not False:
            errors.append(f"{label}: gate_d_policy.allow_bypass_flags must be strictly false")
        if gd.get("approval_phrase_template") != "APPROVE <run_id>":
            errors.append(f"{label}: gate_d_policy.approval_phrase_template must be 'APPROVE <run_id>'")
        req_app = gd.get("require_typed_approval_for")
        if (
            not isinstance(req_app, list)
            or not all(isinstance(r, str) for r in req_app)
            or len(req_app) != len(OUTWARD_RISK_CLASSES)
            or set(req_app) != OUTWARD_RISK_CLASSES
        ):
            errors.append(
                f"{label}: gate_d_policy.require_typed_approval_for must equal {sorted(OUTWARD_RISK_CLASSES)}"
            )

    rec = pb_data.get("recommended_skills")
    dis = pb_data.get("disallowed_skills")
    rec_set: set[str] = set()
    dis_set: set[str] = set()
    if not isinstance(rec, list) or not rec or not all(_is_non_empty_str(s) for s in rec):
        errors.append(f"{label}: recommended_skills must be a non-empty list of strings")
    else:
        rec_set = set(rec)
        for s in rec:
            if s not in allowed_skills:
                skill_errors.append(f"{label}: unknown skill {s!r} in recommended_skills")

    if not isinstance(dis, list) or not all(_is_non_empty_str(s) for s in dis):
        errors.append(f"{label}: disallowed_skills must be a list of strings")
    else:
        dis_set = set(dis)
        if "feedback" not in dis_set:
            errors.append(f"{label}: disallowed_skills must include 'feedback'")
        for s in dis:
            if s not in allowed_skills:
                skill_errors.append(f"{label}: unknown skill {s!r} in disallowed_skills")

    overlap = rec_set & dis_set
    if overlap:
        errors.append(f"{label}: recommended_skills and disallowed_skills overlap: {sorted(overlap)}")

    checks = pb_data.get("preflight_compliance_checks")
    check_ids: set[str] = set()
    if not isinstance(checks, list) or not checks:
        errors.append(f"{label}: preflight_compliance_checks must be a non-empty list")
    else:
        for idx, chk in enumerate(checks):
            cl = f"{label}.preflight_compliance_checks[{idx}]"
            if not isinstance(chk, dict):
                errors.append(f"{cl}: must be an object")
                continue
            cid = chk.get("id")
            if not _is_non_empty_str(cid):
                errors.append(f"{cl}: missing non-empty id")
            elif cid in check_ids:
                errors.append(f"{cl}: duplicate compliance check id {cid!r}")
            else:
                check_ids.add(cid)
            if not _is_non_empty_str(chk.get("rule")):
                errors.append(f"{cl}: missing non-empty rule")
            rc_list = chk.get("applies_to_risk_classes")
            if not isinstance(rc_list, list) or not rc_list or not all(
                isinstance(r, str) and r in CANONICAL_RISK_CLASSES for r in rc_list
            ):
                errors.append(f"{cl}: invalid applies_to_risk_classes")

    playbooks = pb_data.get("playbooks")
    if not isinstance(playbooks, list) or len(playbooks) < 3:
        errors.append(f"{label}: playbooks must be a list of at least 3 playbooks")
        return

    seen_ids: set[str] = set()
    valid_verticals = set(CANONICAL_16_VERTICALS)
    for idx, pb in enumerate(playbooks):
        pl = f"{label}.playbooks[{idx}]"
        if not isinstance(pb, dict):
            errors.append(f"{pl}: must be an object")
            continue
        pid = pb.get("id")
        if not _is_non_empty_str(pid):
            errors.append(f"{pl}: missing non-empty id")
        elif pid in seen_ids:
            errors.append(f"{pl}: duplicate playbook id {pid!r}")
        else:
            seen_ids.add(pid)
        for field in ("name", "objective", "icp_segment"):
            if not _is_non_empty_str(pb.get(field)):
                errors.append(f"{pl}: missing non-empty {field!r}")
        for list_field in ("goal_keywords", "channels"):
            lv = pb.get(list_field)
            if not isinstance(lv, list) or not lv or not all(_is_non_empty_str(x) for x in lv):
                errors.append(f"{pl}: {list_field!r} must be a non-empty list of strings")

        pskills = pb.get("skills")
        if not isinstance(pskills, list) or not pskills or not all(_is_non_empty_str(s) for s in pskills):
            errors.append(f"{pl}: skills must be a non-empty list of strings")
        else:
            for s in pskills:
                if s not in allowed_skills:
                    skill_errors.append(f"{pl}: unknown skill {s!r}")
                if s in dis_set:
                    errors.append(f"{pl}: uses disallowed skill {s!r}")

        bot = pb.get("recommended_bot")
        if not isinstance(bot, str) or bot not in CANONICAL_7_BOTS:
            errors.append(f"{pl}: invalid recommended_bot {bot!r}")

        themes = pb.get("themes")
        if not isinstance(themes, list) or not themes or not all(
            isinstance(t, str) and t in CANONICAL_9_THEMES for t in themes
        ):
            errors.append(f"{pl}: themes must be a non-empty subset of canonical 9 themes")

        vscope = pb.get("vertical_scope")
        if not isinstance(vscope, list) or not vscope or not all(_is_non_empty_str(v) for v in vscope):
            errors.append(f"{pl}: vertical_scope must be a non-empty list of strings")
        elif slug == "rig-company-os" and vscope != ["all"]:
            if not all(v in valid_verticals for v in vscope):
                errors.append(f"{pl}: rig-company-os vertical_scope contains unknown vertical {vscope!r}")

        pgd = pb.get("gate_d")
        if not isinstance(pgd, dict):
            errors.append(f"{pl}: missing gate_d object")
        else:
            rc = pgd.get("risk_class")
            if not isinstance(rc, str) or rc not in CANONICAL_RISK_CLASSES:
                errors.append(f"{pl}: invalid gate_d.risk_class {rc!r}")
            else:
                expected_mode = "read" if rc == "read" else "draft"
                if pgd.get("default_execution_mode") != expected_mode:
                    errors.append(
                        f"{pl}: gate_d.default_execution_mode must be {expected_mode!r} for risk_class {rc!r}"
                    )
                expected_req = rc in OUTWARD_RISK_CLASSES
                if pgd.get("requires_approval") is not expected_req:
                    errors.append(
                        f"{pl}: gate_d.requires_approval must be {expected_req!r} for risk_class {rc!r}"
                    )
            if pgd.get("send_executed_default") is not False:
                errors.append(f"{pl}: gate_d.send_executed_default must be strictly false")
            if not _is_non_empty_str(pgd.get("approval_gate_reason")):
                errors.append(f"{pl}: missing gate_d.approval_gate_reason")

        ct = pb.get("campaign_template")
        if not isinstance(ct, dict):
            errors.append(f"{pl}: missing campaign_template object")
        else:
            for field in ("cadence", "primary_cta"):
                if not _is_non_empty_str(ct.get(field)):
                    errors.append(f"{pl}: campaign_template.{field} must be non-empty string")
            for lf in ("deliverables", "success_metrics", "steps"):
                lv = ct.get(lf)
                if not isinstance(lv, list) or not lv or not all(_is_non_empty_str(x) for x in lv):
                    errors.append(f"{pl}: campaign_template.{lf} must be a non-empty list of strings")

        cids = pb.get("compliance_check_ids")
        if not isinstance(cids, list) or not cids:
            errors.append(f"{pl}: compliance_check_ids must be non-empty")
        else:
            for cid in cids:
                if not isinstance(cid, str) or cid not in check_ids:
                    errors.append(f"{pl}: unknown compliance_check_id {cid!r}")


def validate_products(root: Path) -> dict[str, Any]:
    """Run all 15 deterministic validation checks against repository root."""
    if "\x00" in str(root):
        return _invalid_root_result(root, "Repository root path contains NUL byte")

    root_resolved, resolve_err = _safe_resolve(root)
    if resolve_err or root_resolved is None:
        return _invalid_root_result(root, resolve_err or "Cannot resolve repository root")
    if not root_resolved.is_dir():
        return _invalid_root_result(root_resolved, f"Repository root is not a directory: {root_resolved}")

    errors: list[str] = []
    checks: dict[str, bool] = {name: True for name in COMPLIANCE_CHECK_NAMES}

    def record(check_name: str, msg: str) -> None:
        checks[check_name] = False
        errors.append(f"[{check_name}] {msg}")

    # ------------------------------------------------------------------
    # Check 1: path_safety — inspect critical roots & walk products/ for symlinks
    # ------------------------------------------------------------------
    path_errs: list[str] = []
    products_dir = _check_safe_internal_path(root_resolved, Path("products"), "products/", path_errs)
    schema_path = _check_safe_internal_path(
        root_resolved, Path("products/schema/product.schema.json"), "product.schema.json", path_errs
    )
    catalog_path = _check_safe_internal_path(
        root_resolved, Path("products/catalog.json"), "catalog.json", path_errs
    )
    exclusions_path = _check_safe_internal_path(
        root_resolved, Path("products/exclusions.json"), "exclusions.json", path_errs
    )
    index_path = _check_safe_internal_path(root_resolved, Path("index.json"), "index.json", path_errs)

    if products_dir is not None and products_dir.is_dir():
        # Walk products/ without following symlinks to detect any symlink anywhere under products/
        stack = [products_dir]
        while stack:
            cur = stack.pop()
            try:
                entries = sorted(cur.iterdir(), key=lambda p: p.name)
            except OSError as exc:
                path_errs.append(f"Cannot list {cur}: {exc}")
                continue
            for entry in entries:
                if entry.is_symlink():
                    rel = entry.relative_to(root_resolved)
                    path_errs.append(f"Symlink forbidden inside products/: {rel}")
                    continue
                if entry.is_dir():
                    stack.append(entry)

    for pe in path_errs:
        record("path_safety", pe)

    # ------------------------------------------------------------------
    # Load index.json for Check 6 (skill_references_valid)
    # ------------------------------------------------------------------
    allowed_skills: set[str] = set()
    index_loaded = False
    if index_path is not None and index_path.is_file():
        idx_errs: list[str] = []
        index_data = _load_json_safe(index_path, "index.json", idx_errs)
        for ie in idx_errs:
            record("skill_references_valid", ie)
        if isinstance(index_data, dict) and isinstance(index_data.get("skills"), list):
            for s in index_data["skills"]:
                if isinstance(s, dict) and _is_non_empty_str(s.get("name")):
                    allowed_skills.add(s["name"])
            allowed_skills.add("grokobot-marketing")
            index_loaded = True
        else:
            record("skill_references_valid", "index.json missing valid skills list")
    else:
        record("skill_references_valid", "index.json is missing or unsafe")

    # ------------------------------------------------------------------
    # Check 2: schema_valid — load products/schema/product.schema.json
    # ------------------------------------------------------------------
    product_schema: dict[str, Any] | None = None
    if schema_path is not None and schema_path.is_file():
        sch_errs: list[str] = []
        raw_schema = _load_json_safe(schema_path, "products/schema/product.schema.json", sch_errs)
        for se in sch_errs:
            record("schema_valid", se)
        if isinstance(raw_schema, dict):
            if not _is_non_empty_str(raw_schema.get("$schema")):
                record("schema_valid", "product.schema.json missing $schema")
            if raw_schema.get("type") != "object":
                record("schema_valid", "product.schema.json top-level type must be 'object'")
            if not isinstance(raw_schema.get("required"), list) or not raw_schema["required"]:
                record("schema_valid", "product.schema.json missing non-empty required list")
            if not isinstance(raw_schema.get("properties"), dict) or not raw_schema["properties"]:
                record("schema_valid", "product.schema.json missing non-empty properties object")
            if checks["schema_valid"]:
                product_schema = raw_schema
        elif not sch_errs:
            record("schema_valid", "product.schema.json must be a JSON object")
    else:
        record("schema_valid", "products/schema/product.schema.json is missing or unsafe")

    # ------------------------------------------------------------------
    # Check 3: catalog_parity — load catalog.json and compare with disk & canonical 14
    # ------------------------------------------------------------------
    catalog_data: dict[str, Any] | None = None
    catalog_entries_by_slug: dict[str, dict[str, Any]] = {}
    product_count = 0

    if catalog_path is not None and catalog_path.is_file():
        cat_errs: list[str] = []
        raw_cat = _load_json_safe(catalog_path, "products/catalog.json", cat_errs)
        for ce in cat_errs:
            record("catalog_parity", ce)
        if isinstance(raw_cat, dict):
            catalog_data = raw_cat
            if raw_cat.get("schema_version") != "1.0.0":
                record("catalog_parity", "catalog.json schema_version must be '1.0.0'")
            if raw_cat.get("organization") != "Rodgers Intelligence Group LLC":
                record("catalog_parity", "catalog.json organization must be 'Rodgers Intelligence Group LLC'")
            ec = raw_cat.get("excluded_count")
            if not _is_strict_int(ec) or ec < 0:
                record("catalog_parity", f"catalog.json excluded_count must be strict non-negative int, got {ec!r}")
            prods = raw_cat.get("products")
            if not isinstance(prods, list):
                record("catalog_parity", "catalog.json products must be an array")
            else:
                for idx, entry in enumerate(prods):
                    el = f"catalog.json.products[{idx}]"
                    if not isinstance(entry, dict):
                        record("catalog_parity", f"{el} must be an object")
                        continue
                    slug = entry.get("slug")
                    if not _is_non_empty_str(slug):
                        record("catalog_parity", f"{el} missing non-empty slug")
                        continue
                    if slug in catalog_entries_by_slug:
                        record("catalog_parity", f"duplicate slug {slug!r} in catalog.json")
                        continue
                    for req_f in ("name", "category", "owner_entity", "commercial_status", "primary_url", "path"):
                        if not _is_non_empty_str(entry.get(req_f)):
                            record("catalog_parity", f"{el} ({slug}) missing non-empty {req_f!r}")
                    p_str = entry.get("path")
                    if isinstance(p_str, str):
                        if "\x00" in p_str or ".." in p_str.split("/") or p_str.startswith("/") or "\\" in p_str:
                            record("path_safety", f"{el} ({slug}) has unsafe path {p_str!r}")
                        if p_str != f"products/{slug}":
                            record("catalog_parity", f"{el} ({slug}) path must be 'products/{slug}', got {p_str!r}")
                    catalog_entries_by_slug[slug] = entry
                product_count = len(catalog_entries_by_slug)
        elif not cat_errs:
            record("catalog_parity", "catalog.json root must be a JSON object")
    else:
        record("catalog_parity", "products/catalog.json is missing or unsafe")

    disk_product_dirs: set[str] = set()
    if products_dir is not None and products_dir.is_dir():
        try:
            dir_entries = sorted(products_dir.iterdir(), key=lambda p: p.name)
        except OSError as exc:
            record("path_safety", f"Cannot list products/: {exc}")
            dir_entries = []
        for entry in dir_entries:
            if entry.name.startswith("."):
                continue
            if entry.is_symlink():
                continue
            if entry.is_dir():
                if entry.name != "schema":
                    disk_product_dirs.add(entry.name)
            else:
                if entry.name not in ("catalog.json", "exclusions.json"):
                    record("catalog_parity", f"Unexpected stray file inside products/: {entry.name}")

    canonical_set = set(CANONICAL_14_PRODUCTS)
    catalog_slugs = set(catalog_entries_by_slug.keys())

    if product_count != 14:
        record("catalog_parity", f"Expected 14 products in catalog.json, found {product_count}")
    if catalog_slugs != canonical_set:
        missing = sorted(canonical_set - catalog_slugs)
        extra = sorted(catalog_slugs - canonical_set)
        if missing:
            record("catalog_parity", f"catalog.json missing canonical slugs: {missing}")
        if extra:
            record("catalog_parity", f"catalog.json contains non-canonical slugs: {extra}")
    if disk_product_dirs != canonical_set:
        missing_d = sorted(canonical_set - disk_product_dirs)
        extra_d = sorted(disk_product_dirs - canonical_set)
        if missing_d:
            record("catalog_parity", f"products/ missing canonical directories: {missing_d}")
        if extra_d:
            record("catalog_parity", f"products/ contains unexpected directories: {extra_d}")

    # ------------------------------------------------------------------
    # Check 4: exclusions_guard
    # ------------------------------------------------------------------
    excluded_slugs: set[str] = set()
    if exclusions_path is not None and exclusions_path.is_file():
        ex_errs: list[str] = []
        raw_ex = _load_json_safe(exclusions_path, "products/exclusions.json", ex_errs)
        for ee in ex_errs:
            record("exclusions_guard", ee)
        if isinstance(raw_ex, dict):
            if raw_ex.get("schema_version") != "1.0.0":
                record("exclusions_guard", "exclusions.json schema_version must be '1.0.0'")
            if raw_ex.get("organization") != "Rodgers Intelligence Group LLC":
                record("exclusions_guard", "exclusions.json organization must be 'Rodgers Intelligence Group LLC'")
            ex_list = raw_ex.get("exclusions")
            if not isinstance(ex_list, list) or not ex_list:
                record("exclusions_guard", "exclusions.json must contain non-empty 'exclusions' array")
            else:
                for idx, item in enumerate(ex_list):
                    il = f"exclusions.json.exclusions[{idx}]"
                    if not isinstance(item, dict):
                        record("exclusions_guard", f"{il} must be an object")
                        continue
                    eslug = item.get("slug")
                    if not _is_non_empty_str(eslug):
                        record("exclusions_guard", f"{il} missing non-empty slug")
                    else:
                        if eslug in excluded_slugs:
                            record("exclusions_guard", f"{il} duplicate excluded slug {eslug!r}")
                        excluded_slugs.add(eslug)
                    for req_k in ("repo", "category", "reason"):
                        if not _is_non_empty_str(item.get(req_k)):
                            record("exclusions_guard", f"{il} missing non-empty {req_k!r}")
                    if item.get("never_market") is not True:
                        record("exclusions_guard", f"{il} ({eslug!r}) must set never_market: true")

                if isinstance(catalog_data, dict):
                    ec = catalog_data.get("excluded_count")
                    if not _is_strict_int(ec) or ec != len(ex_list):
                        record(
                            "exclusions_guard",
                            f"catalog.json excluded_count ({ec!r}) != len(exclusions) ({len(ex_list)})",
                        )

                missing_crit = sorted(REQUIRED_CRITICAL_EXCLUSIONS - excluded_slugs)
                if missing_crit:
                    record("exclusions_guard", f"exclusions.json missing critical entries: {missing_crit}")

                excluded_lower = {s.lower() for s in excluded_slugs}
                cat_overlap = {s for s in catalog_slugs if s.lower() in excluded_lower}
                disk_overlap = {s for s in disk_product_dirs if s.lower() in excluded_lower}
                if cat_overlap:
                    record("exclusions_guard", f"Excluded slug(s) found in catalog.json: {sorted(cat_overlap)}")
                if disk_overlap:
                    record("exclusions_guard", f"Excluded slug(s) found in products/: {sorted(disk_overlap)}")
        elif not ex_errs:
            record("exclusions_guard", "exclusions.json root must be a JSON object")
    else:
        record("exclusions_guard", "products/exclusions.json is missing or unsafe")

    # ------------------------------------------------------------------
    # Checks 2, 3 (field parity), 5, 6: Iterate all 14 product packs
    # ------------------------------------------------------------------
    loaded_products: dict[str, dict[str, Any]] = {}
    loaded_briefs: dict[str, str] = {}
    loaded_playbooks: dict[str, dict[str, Any]] = {}

    for slug in CANONICAL_14_PRODUCTS:
        pdir_rel = Path("products") / slug
        p_errs: list[str] = []
        pdir = _check_safe_internal_path(root_resolved, pdir_rel, f"products/{slug}", p_errs)
        if p_errs:
            for e in p_errs:
                if "symlink" in e.lower() or "escape" in e.lower() or "nul" in e.lower():
                    record("path_safety", e)
                else:
                    record("product_files_complete", e)
            continue
        if pdir is None or not pdir.is_dir():
            record("product_files_complete", f"products/{slug} is not a directory")
            continue

        # 1) product.json
        pj_errs: list[str] = []
        pj_path = _check_safe_internal_path(
            root_resolved, pdir_rel / "product.json", f"products/{slug}/product.json", pj_errs
        )
        for e in pj_errs:
            if "symlink" in e.lower() or "escape" in e.lower() or "nul" in e.lower():
                record("path_safety", e)
            else:
                record("product_files_complete", e)
        if pj_path is not None and pj_path.is_file():
            load_e: list[str] = []
            pdata = _load_json_safe(pj_path, f"products/{slug}/product.json", load_e)
            for e in load_e:
                record("product_files_complete", e)
            if isinstance(pdata, dict):
                loaded_products[slug] = pdata
                if pdata.get("slug") != slug:
                    record("product_files_complete", f"products/{slug}/product.json slug != {slug!r}")
                # Schema validation (Check 2)
                if product_schema is not None:
                    s_errs: list[str] = []
                    validate_schema_instance(
                        pdata, product_schema, f"products/{slug}/product.json", product_schema, s_errs
                    )
                    for e in s_errs:
                        record("schema_valid", e)
                # Catalog field parity (Check 3)
                cat_entry = catalog_entries_by_slug.get(slug)
                if cat_entry is not None:
                    for field in ("slug", "name", "category", "owner_entity", "commercial_status", "primary_url"):
                        if pdata.get(field) != cat_entry.get(field):
                            record(
                                "catalog_parity",
                                f"{slug}: catalog.json.{field} ({cat_entry.get(field)!r}) != "
                                f"product.json.{field} ({pdata.get(field)!r})",
                            )
                # Skill references in product.json (Check 6)
                rec_skills = pdata.get("recommended_skills")
                if not isinstance(rec_skills, list) or not rec_skills:
                    record("skill_references_valid", f"products/{slug}/product.json missing recommended_skills")
                else:
                    seen_rec: set[str] = set()
                    for sk in rec_skills:
                        if not _is_non_empty_str(sk):
                            record(
                                "skill_references_valid",
                                f"products/{slug}/product.json non-string recommended_skill {sk!r}",
                            )
                            continue
                        if sk in seen_rec:
                            record(
                                "skill_references_valid",
                                f"products/{slug}/product.json duplicate recommended_skill {sk!r}",
                            )
                        else:
                            seen_rec.add(sk)
                        if index_loaded:
                            if sk not in allowed_skills:
                                record(
                                    "skill_references_valid",
                                    f"products/{slug}/product.json unknown recommended_skill {sk!r}",
                                )
                            elif sk == "feedback":
                                record(
                                    "skill_references_valid",
                                    f"products/{slug}/product.json must not recommend 'feedback'",
                                )
            elif not load_e:
                record("product_files_complete", f"products/{slug}/product.json must be a JSON object")

        # 2) BRIEF.md
        br_errs: list[str] = []
        br_path = _check_safe_internal_path(
            root_resolved, pdir_rel / "BRIEF.md", f"products/{slug}/BRIEF.md", br_errs
        )
        for e in br_errs:
            if "symlink" in e.lower() or "escape" in e.lower() or "nul" in e.lower():
                record("path_safety", e)
            else:
                record("product_files_complete", e)
        if br_path is not None and br_path.is_file():
            try:
                btext = br_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                record("product_files_complete", f"products/{slug}/BRIEF.md unreadable ({exc})")
            else:
                loaded_briefs[slug] = btext
                if len(btext.strip()) < 100:
                    record("product_files_complete", f"products/{slug}/BRIEF.md is too short (<100 chars)")
                if not re.search(r"(?m)^#\s+\S", btext):
                    record("product_files_complete", f"products/{slug}/BRIEF.md missing top-level Markdown heading")

        # 3) playbooks.json
        pb_errs: list[str] = []
        pb_path = _check_safe_internal_path(
            root_resolved, pdir_rel / "playbooks.json", f"products/{slug}/playbooks.json", pb_errs
        )
        for e in pb_errs:
            if "symlink" in e.lower() or "escape" in e.lower() or "nul" in e.lower():
                record("path_safety", e)
            else:
                record("product_files_complete", e)
        if pb_path is not None and pb_path.is_file():
            load_e = []
            pb_data = _load_json_safe(pb_path, f"products/{slug}/playbooks.json", load_e)
            for e in load_e:
                record("product_files_complete", e)
            if isinstance(pb_data, dict):
                loaded_playbooks[slug] = pb_data
                p_val_errs: list[str] = []
                p_skill_errs: list[str] = []
                _validate_playbooks(slug, pb_data, allowed_skills if index_loaded else set(), p_val_errs, p_skill_errs)
                for e in p_val_errs:
                    record("product_files_complete", e)
                for e in p_skill_errs:
                    record("skill_references_valid", e)
            elif not load_e:
                record("product_files_complete", f"products/{slug}/playbooks.json must be a JSON object")

    # Cross-check product.json recommended_skills vs playbooks.json disallowed_skills across all 14 products (Check 6)
    for slug in CANONICAL_14_PRODUCTS:
        pdata = loaded_products.get(slug)
        pb_data = loaded_playbooks.get(slug)
        if isinstance(pdata, dict) and isinstance(pb_data, dict):
            p_rec = pdata.get("recommended_skills")
            pb_dis = pb_data.get("disallowed_skills")
            if isinstance(p_rec, list) and isinstance(pb_dis, list):
                p_rec_set = {s for s in p_rec if isinstance(s, str)}
                pb_dis_set = {s for s in pb_dis if isinstance(s, str)}
                cross_overlap = p_rec_set & pb_dis_set
                if cross_overlap:
                    record(
                        "skill_references_valid",
                        f"products/{slug}: product.json recommended_skills overlaps playbooks.json disallowed_skills: {sorted(cross_overlap)}",
                    )

    # Rungaroo E2E skill alignment check (Check 6)
    rungaroo_prod = loaded_products.get("rungaroo")
    if isinstance(rungaroo_prod, dict):
        r_raw = rungaroo_prod.get("recommended_skills")
        r_skills = {s for s in r_raw if isinstance(s, str)} if isinstance(r_raw, list) else set()
        for req_sk in ("post-to-video", "seo", "ai-story-shorts"):
            if req_sk not in r_skills:
                record("skill_references_valid", f"rungaroo recommended_skills missing {req_sk!r}")

    # ------------------------------------------------------------------
    # Check 7: verticals_and_packages (products/rig-company-os/verticals.json)
    # ------------------------------------------------------------------
    vertical_count = 0
    package_count = 0
    vert_data: dict[str, Any] | None = None
    v_path_errs: list[str] = []
    vert_path = _check_safe_internal_path(
        root_resolved,
        Path("products/rig-company-os/verticals.json"),
        "products/rig-company-os/verticals.json",
        v_path_errs,
    )
    for e in v_path_errs:
        if "symlink" in e.lower() or "escape" in e.lower() or "nul" in e.lower():
            record("path_safety", e)
        else:
            record("product_files_complete", e)
            record("verticals_and_packages", e)

    if vert_path is not None and vert_path.is_file():
        v_load_errs: list[str] = []
        raw_vert = _load_json_safe(vert_path, "products/rig-company-os/verticals.json", v_load_errs)
        for e in v_load_errs:
            record("product_files_complete", e)
            record("verticals_and_packages", e)
        if isinstance(raw_vert, dict):
            vert_data = raw_vert
            if raw_vert.get("schema_version") != "1.0.0":
                record("verticals_and_packages", "verticals.json schema_version must be '1.0.0'")
            if raw_vert.get("product_slug") != "rig-company-os":
                record("verticals_and_packages", "verticals.json product_slug must be 'rig-company-os'")
            if raw_vert.get("currency") != "USD":
                record("verticals_and_packages", "verticals.json currency must be 'USD'")
            if raw_vert.get("pricing_status") != "proposed":
                record("verticals_and_packages", "verticals.json pricing_status must be 'proposed'")
            plabel = _get_str(raw_vert, "pricing_label")
            if plabel is None or "proposed" not in plabel.lower() or "usd" not in plabel.lower():
                record("verticals_and_packages", "verticals.json pricing_label must be a string containing 'Proposed' and 'USD'")
            v_guarantee = _get_str(raw_vert, "guarantee")
            if v_guarantee is None or "Guarantee: No receipt, no invoice." not in v_guarantee:
                record("verticals_and_packages", "verticals.json guarantee must be a string containing 'Guarantee: No receipt, no invoice.'")
            v_demo = _get_str(raw_vert, "demonstration_label")
            if v_demo is None or "Demonstration, not a client result" not in v_demo:
                record("verticals_and_packages", "verticals.json demonstration_label must be a string containing 'Demonstration, not a client result'")
            ftpc = raw_vert.get("firm_to_partner_credit")
            if not isinstance(ftpc, dict) or not (
                _is_strict_int(ftpc.get("credit_percent"))
                and ftpc.get("credit_percent") == 100
                and _is_strict_int(ftpc.get("roll_forward_days"))
                and ftpc.get("roll_forward_days") == 60
            ):
                record("verticals_and_packages", "verticals.json firm_to_partner_credit must be 100% / 60 days (strict int)")
            vgd = raw_vert.get("gate_d")
            if not isinstance(vgd, dict) or vgd.get("send_executed") is not False:
                record("verticals_and_packages", "verticals.json gate_d.send_executed must be strictly false")

            vlist = raw_vert.get("verticals")
            if not isinstance(vlist, list):
                record("verticals_and_packages", "verticals.json missing verticals list")
            else:
                seen_v: set[str] = set()
                for idx, v in enumerate(vlist):
                    vl = f"verticals.json.verticals[{idx}]"
                    if not isinstance(v, dict):
                        record("verticals_and_packages", f"{vl} must be an object")
                        continue
                    vslug = v.get("slug")
                    if not _is_non_empty_str(vslug):
                        record("verticals_and_packages", f"{vl} missing non-empty slug")
                        continue
                    if vslug in seen_v:
                        record("verticals_and_packages", f"duplicate vertical slug {vslug!r}")
                        continue
                    seen_v.add(vslug)

                    for req_s in ("name", "named_reviewer_role", "written_exclusion"):
                        if not _is_non_empty_str(v.get(req_s)):
                            record("verticals_and_packages", f"{vslug}: missing non-empty {req_s!r}")
                    v_pl = _get_str(v, "pricing_label")
                    if v_pl is None or "proposed" not in v_pl.lower() or "usd" not in v_pl.lower():
                        record("verticals_and_packages", f"{vslug}: pricing_label must be a string containing 'Proposed' and 'USD'")
                    v_guar = _get_str(v, "guarantee")
                    if v_guar is None or "Guarantee: No receipt, no invoice." not in v_guar:
                        record("verticals_and_packages", f"{vslug}: guarantee must be a string containing 'Guarantee: No receipt, no invoice.'")

                    v_ftpc = v.get("firm_to_partner_credit")
                    if not isinstance(v_ftpc, dict) or not (
                        _is_strict_int(v_ftpc.get("credit_percent"))
                        and v_ftpc.get("credit_percent") == 100
                        and _is_strict_int(v_ftpc.get("roll_forward_days"))
                        and v_ftpc.get("roll_forward_days") == 60
                    ):
                        record("verticals_and_packages", f"{vslug}: firm_to_partner_credit must be 100% / 60 days")

                    if vslug == "cpa-firms":
                        if v.get("is_beachhead") is not True or not (
                            _is_strict_int(v.get("beachhead_rank")) and v.get("beachhead_rank") == 1
                        ):
                            record("verticals_and_packages", "cpa-firms must be Beachhead #1")
                    elif vslug == "construction":
                        if v.get("is_beachhead") is not True or not (
                            _is_strict_int(v.get("beachhead_rank")) and v.get("beachhead_rank") == 2
                        ):
                            record("verticals_and_packages", "construction must be Beachhead #2")

                    sr = v.get("sample_record")
                    if not isinstance(sr, dict):
                        record("verticals_and_packages", f"{vslug}: missing sample_record object")
                    else:
                        for srk in ("id", "exception_caught", "resolved_state"):
                            if not _is_non_empty_str(sr.get(srk)):
                                record("verticals_and_packages", f"{vslug}: sample_record.{srk} missing")
                        sr_demo = _get_str(sr, "demonstration_label")
                        if sr_demo is None or "Demonstration, not a client result" not in sr_demo:
                            record(
                                "verticals_and_packages",
                                f"{vslug}: sample_record.demonstration_label must be a string containing 'Demonstration, not a client result'",
                            )

                    pkgs = v.get("packages")
                    if not isinstance(pkgs, dict) or set(pkgs.keys()) != {"personal", "firm", "partner"}:
                        record(
                            "verticals_and_packages",
                            f"{vslug}: packages must have exact keys personal, firm, partner",
                        )
                    else:
                        tier_prices: list[int] = []
                        for tier_key in ("personal", "firm", "partner"):
                            pkg = pkgs.get(tier_key)
                            if not isinstance(pkg, dict):
                                record("verticals_and_packages", f"{vslug}.{tier_key} must be an object")
                                continue
                            if not _is_non_empty_str(pkg.get("name")):
                                record("verticals_and_packages", f"{vslug}.{tier_key} missing name")
                            if not _is_non_empty_str(pkg.get("written_exclusion")):
                                record("verticals_and_packages", f"{vslug}.{tier_key} missing written_exclusion")
                            pkg_pl = _get_str(pkg, "pricing_label")
                            if pkg_pl is None or "proposed" not in pkg_pl.lower():
                                record("verticals_and_packages", f"{vslug}.{tier_key} pricing_label must be a string containing 'Proposed'")
                            price = pkg.get("price_usd")
                            if not _is_strict_int(price) or price <= 0:
                                record(
                                    "verticals_and_packages",
                                    f"{vslug}.{tier_key} price_usd must be positive strict int, got {price!r}",
                                )
                            else:
                                package_count += 1
                                tier_prices.append(price)
                            if tier_key == "firm":
                                if not (
                                    _is_strict_int(pkg.get("credit_roll_forward_percent"))
                                    and pkg.get("credit_roll_forward_percent") == 100
                                    and _is_strict_int(pkg.get("credit_roll_forward_days"))
                                    and pkg.get("credit_roll_forward_days") == 60
                                ):
                                    record(
                                        "verticals_and_packages",
                                        f"{vslug}.firm missing 100% / 60-day credit roll-forward",
                                    )
                            if tier_key == "partner":
                                pkg_guar = _get_str(pkg, "guarantee")
                                if pkg_guar is None or "Guarantee: No receipt, no invoice." not in pkg_guar:
                                    record(
                                        "verticals_and_packages",
                                        f"{vslug}.partner guarantee must be a string containing 'Guarantee: No receipt, no invoice.'",
                                    )

                        if len(tier_prices) == 3:
                            if not (tier_prices[0] < tier_prices[1] < tier_prices[2]):
                                record(
                                    "verticals_and_packages",
                                    f"{vslug}: prices must ascend personal < firm < partner, got {tier_prices}",
                                )
                            expected = EXPECTED_VERTICAL_PRICES.get(vslug)
                            if expected is not None and tuple(tier_prices) != expected:
                                record(
                                    "verticals_and_packages",
                                    f"{vslug}: prices {tuple(tier_prices)} != authoritative {expected}",
                                )

                vertical_count = len(seen_v)
                canonical_vset = set(CANONICAL_16_VERTICALS)
                if seen_v != canonical_vset:
                    missing_v = sorted(canonical_vset - seen_v)
                    extra_v = sorted(seen_v - canonical_vset)
                    if missing_v:
                        record("verticals_and_packages", f"verticals.json missing verticals: {missing_v}")
                    if extra_v:
                        record("verticals_and_packages", f"verticals.json unexpected verticals: {extra_v}")
                if vertical_count != 16:
                    record("verticals_and_packages", f"Expected 16 verticals, got {vertical_count}")
                if package_count != 48:
                    record("verticals_and_packages", f"Expected 48 positive integer USD packages, got {package_count}")
                if "vertical_count" in raw_vert:
                    vc_declared = raw_vert.get("vertical_count")
                    if not _is_strict_int(vc_declared) or vc_declared != vertical_count:
                        record(
                            "verticals_and_packages",
                            f"verticals.json top-level vertical_count ({vc_declared!r}) != computed ({vertical_count})",
                        )
                if "package_count" in raw_vert:
                    pc_declared = raw_vert.get("package_count")
                    if not _is_strict_int(pc_declared) or pc_declared != package_count:
                        record(
                            "verticals_and_packages",
                            f"verticals.json top-level package_count ({pc_declared!r}) != computed ({package_count})",
                        )
        elif not v_load_errs:
            record("verticals_and_packages", "verticals.json root must be a JSON object")

    # ------------------------------------------------------------------
    # Check 8: transformfit_privacy_compliance
    # ------------------------------------------------------------------
    tf = loaded_products.get("transformfit")
    if not isinstance(tf, dict):
        record("transformfit_privacy_compliance", "products/transformfit/product.json not loaded")
    else:
        if tf.get("owner_entity") != "Rodgers Intelligence Group LLC":
            record("transformfit_privacy_compliance", "transformfit owner_entity must be Rodgers Intelligence Group LLC")
        tf_pricing = tf.get("pricing") if isinstance(tf.get("pricing"), dict) else {}
        if tf_pricing.get("checkoutEnabled") is not False:
            record("transformfit_privacy_compliance", "transformfit pricing.checkoutEnabled must be strictly false")
        cg = tf.get("compliance_guardrails") if isinstance(tf.get("compliance_guardrails"), dict) else {}
        if cg.get("allow_third_party_ad_pixels") is not False:
            record("transformfit_privacy_compliance", "transformfit allow_third_party_ad_pixels must be strictly false")
        if cg.get("zero_third_party_ad_trackers") is not True:
            record("transformfit_privacy_compliance", "transformfit zero_third_party_ad_trackers must be strictly true")
        if cg.get("non_medical_disclaimer_required") is not True:
            record("transformfit_privacy_compliance", "transformfit non_medical_disclaimer_required must be strictly true")
        if cg.get("gpc_dnt_honored") is not True:
            record("transformfit_privacy_compliance", "transformfit gpc_dnt_honored must be strictly true")
        if cg.get("no_camera_body_scans") is not True:
            record("transformfit_privacy_compliance", "transformfit no_camera_body_scans must be strictly true")

        # Extract ONLY string values from mandatory_disclosures and rules (never JSON key names)
        cg_text = _extract_disclosure_text(cg, lowercase=True)
        if "not medical advice" not in cg_text or "not a diagnosis" not in cg_text or (
            "not a promise" not in cg_text and "no guarantee" not in cg_text
        ):
            record(
                "transformfit_privacy_compliance",
                "transformfit compliance_guardrails missing non-medical disclaimer (not medical advice, not a diagnosis, not a promise)",
            )
        if "gpc" not in cg_text or "dnt" not in cg_text:
            record("transformfit_privacy_compliance", "transformfit compliance_guardrails disclosures/rules must reference GPC/DNT")

        meta = tf.get("metadata") if isinstance(tf.get("metadata"), dict) else {}
        voices = meta.get("voices")
        if (
            not isinstance(voices, list)
            or len(voices) != 4
            or not all(isinstance(v, dict) and isinstance(v.get("name"), str) for v in voices)
        ):
            record("transformfit_privacy_compliance", "transformfit metadata.voices must list 4 voice objects with string names")
        else:
            voice_names = {v["name"] for v in voices}
            if voice_names != {"Spark", "Iron", "Pulse", "Edge"}:
                record("transformfit_privacy_compliance", f"transformfit voices must be Spark/Iron/Pulse/Edge, got {sorted(voice_names)}")
        if not (_is_strict_int(meta.get("free_program_count")) and meta.get("free_program_count") == 20):
            record("transformfit_privacy_compliance", "transformfit metadata.free_program_count must be 20")

        # Enforce disallowed pixel-ad skills (google-ads) are never recommended and are explicitly disallowed
        tf_rec = tf.get("recommended_skills")
        if isinstance(tf_rec, list):
            bad_tf_rec = sorted({s for s in tf_rec if isinstance(s, str) and s in TRANSFORMFIT_DISALLOWED_AD_SKILLS})
            if bad_tf_rec:
                record(
                    "transformfit_privacy_compliance",
                    f"products/transformfit/product.json must not recommend disallowed pixel-ad skills: {bad_tf_rec}",
                )

        tf_pb = loaded_playbooks.get("transformfit")
        if not isinstance(tf_pb, dict):
            record("transformfit_privacy_compliance", "products/transformfit/playbooks.json not loaded")
        else:
            tf_pb_dis = tf_pb.get("disallowed_skills")
            tf_pb_dis_set = {s for s in tf_pb_dis if isinstance(s, str)} if isinstance(tf_pb_dis, list) else set()
            missing_dis = sorted(TRANSFORMFIT_DISALLOWED_AD_SKILLS - tf_pb_dis_set)
            if missing_dis:
                record(
                    "transformfit_privacy_compliance",
                    f"products/transformfit/playbooks.json disallowed_skills must include {missing_dis}",
                )
            tf_pb_rec = tf_pb.get("recommended_skills")
            if isinstance(tf_pb_rec, list):
                bad_pb_rec = sorted({s for s in tf_pb_rec if isinstance(s, str) and s in TRANSFORMFIT_DISALLOWED_AD_SKILLS})
                if bad_pb_rec:
                    record(
                        "transformfit_privacy_compliance",
                        f"products/transformfit/playbooks.json must not recommend pixel-ad skills: {bad_pb_rec}",
                    )
            tf_pbs = tf_pb.get("playbooks")
            if isinstance(tf_pbs, list):
                for idx, pb in enumerate(tf_pbs):
                    if isinstance(pb, dict) and isinstance(pb.get("skills"), list):
                        bad_psk = sorted({s for s in pb["skills"] if isinstance(s, str) and s in TRANSFORMFIT_DISALLOWED_AD_SKILLS})
                        if bad_psk:
                            record(
                                "transformfit_privacy_compliance",
                                f"products/transformfit/playbooks.json.playbooks[{idx}] must not use pixel-ad skills: {bad_psk}",
                            )

        # Scan TransformFit product.json, BRIEF.md, and playbooks.json for unnegated pixel instructions (preceding-clause negation only)
        for fpath, val in _iter_strings_skipping_keys(tf, frozenset({"prohibited_claims"})):
            if _has_unnegated_match(val, _PIXEL_RE):
                record(
                    "transformfit_privacy_compliance",
                    f"products/transformfit/product.json.{fpath}: unnegated third-party ad pixel reference",
                )
        tf_brief = loaded_briefs.get("transformfit", "")
        for lineno, line in enumerate(tf_brief.splitlines(), start=1):
            if _has_unnegated_match(line, _PIXEL_RE):
                record(
                    "transformfit_privacy_compliance",
                    f"products/transformfit/BRIEF.md:{lineno}: unnegated third-party ad pixel reference",
                )
        if isinstance(tf_pb, dict):
            for fpath, val in _iter_strings_skipping_keys(tf_pb, frozenset({"forbidden_patterns"})):
                if _has_unnegated_match(val, _PIXEL_RE):
                    record(
                        "transformfit_privacy_compliance",
                        f"products/transformfit/playbooks.json.{fpath}: unnegated third-party ad pixel instruction",
                    )

    # ------------------------------------------------------------------
    # Check 9: recruittrek_compliance
    # ------------------------------------------------------------------
    rt = loaded_products.get("recruittrek")
    if not isinstance(rt, dict):
        record("recruittrek_compliance", "products/recruittrek/product.json not loaded")
    else:
        if rt.get("owner_entity") != "Rodgers Intelligence Group LLC":
            record("recruittrek_compliance", "recruittrek owner_entity must be Rodgers Intelligence Group LLC")
        rt_pricing = rt.get("pricing") if isinstance(rt.get("pricing"), dict) else {}
        if rt_pricing.get("checkoutEnabled") is not False:
            record("recruittrek_compliance", "recruittrek pricing.checkoutEnabled must be strictly false")
        nested_true = _find_nested_true_checkout_enabled(rt)
        if nested_true:
            record("recruittrek_compliance", f"recruittrek contains checkoutEnabled=true at {nested_true}")

        rcg = rt.get("compliance_guardrails") if isinstance(rt.get("compliance_guardrails"), dict) else {}
        for flag in (
            "coppa_under_13_adult_buyer_required",
            "no_scholarship_or_admission_guarantee",
            "non_ncaa_naia_njcaa_affiliation",
            "educational_only_not_legal_or_representation",
            "auto_renewal_disclosure_required",
        ):
            if rcg.get(flag) is not True:
                record("recruittrek_compliance", f"recruittrek compliance_guardrails.{flag} must be strictly true")

        # Extract ONLY string values from mandatory_disclosures and rules (never JSON key names)
        rcg_text = _extract_disclosure_text(rcg, lowercase=True)
        if "coppa" not in rcg_text or "13" not in rcg_text:
            record("recruittrek_compliance", "recruittrek missing COPPA / under-13 disclosure text")
        has_negated_guarantee = (
            "no guarantee" in rcg_text
            or "zero guarantee" in rcg_text
            or "zero scholarship guarantee" in rcg_text
            or "not guaranteed" in rcg_text
            or (
                _RECRUITTREK_IS_ARE_GUARANTEED_RE.search(rcg_text) is not None
                and not _has_unnegated_match(rcg_text, _RECRUITTREK_IS_ARE_GUARANTEED_RE)
            )
        )
        if "scholarship" not in rcg_text or not has_negated_guarantee:
            record("recruittrek_compliance", "recruittrek missing zero-scholarship-guarantee disclosure text")
        if _has_unnegated_match(rcg_text, _RECRUITTREK_POSITIVE_GUARANTEE_RE):
            record("recruittrek_compliance", "recruittrek scholarship/outcome guarantee disclosure must be negated")
        for org in ("ncaa", "naia", "njcaa"):
            if org not in rcg_text:
                record("recruittrek_compliance", f"recruittrek missing non-affiliation mention of {org.upper()} in disclosures/rules")
        if "not affiliated" not in rcg_text:
            record("recruittrek_compliance", "recruittrek missing 'not affiliated' disclosure text")
        if "educational" not in rcg_text or "legal" not in rcg_text or "representation" not in rcg_text:
            record("recruittrek_compliance", "recruittrek missing educational-only / not legal or representation disclosure text")
        if "auto-renew" not in rcg_text and "renews automatically" not in rcg_text:
            record("recruittrek_compliance", "recruittrek missing Football Camp Finder auto-renewal disclosure text")
        for fpath, val in _iter_strings_skipping_keys(rt, frozenset({"prohibited_claims"})):
            if _has_unnegated_match(val, _RECRUITTREK_POSITIVE_GUARANTEE_RE):
                record(
                    "recruittrek_compliance",
                    f"products/recruittrek/product.json.{fpath}: unnegated scholarship/outcome guarantee claim",
                )
        rt_brief = loaded_briefs.get("recruittrek", "")
        for lineno, line in enumerate(rt_brief.splitlines(), start=1):
            if _has_unnegated_match(line, _RECRUITTREK_POSITIVE_GUARANTEE_RE):
                record(
                    "recruittrek_compliance",
                    f"products/recruittrek/BRIEF.md:{lineno}: unnegated scholarship/outcome guarantee claim",
                )
        rt_pb = loaded_playbooks.get("recruittrek")
        if isinstance(rt_pb, dict):
            for fpath, val in _iter_strings_skipping_keys(rt_pb, frozenset({"forbidden_patterns"})):
                if _has_unnegated_match(val, _RECRUITTREK_POSITIVE_GUARANTEE_RE):
                    record(
                        "recruittrek_compliance",
                        f"products/recruittrek/playbooks.json.{fpath}: unnegated scholarship/outcome guarantee claim",
                    )

    # ------------------------------------------------------------------
    # Check 10: rungaroo_ownership
    # ------------------------------------------------------------------
    rg = loaded_products.get("rungaroo")
    if not isinstance(rg, dict):
        record("rungaroo_ownership", "products/rungaroo/product.json not loaded")
    else:
        if rg.get("owner_entity") != "Loehr Impact Ventures LLC":
            record("rungaroo_ownership", "rungaroo owner_entity must be 'Loehr Impact Ventures LLC'")
        rg_cat = catalog_entries_by_slug.get("rungaroo")
        if rg_cat is None or rg_cat.get("owner_entity") != "Loehr Impact Ventures LLC":
            record("rungaroo_ownership", "catalog.json rungaroo owner_entity must be 'Loehr Impact Ventures LLC'")
        rg_cg = rg.get("compliance_guardrails") if isinstance(rg.get("compliance_guardrails"), dict) else {}
        if rg_cg.get("trademark_attribution_required") != "Loehr Impact Ventures LLC":
            record("rungaroo_ownership", "rungaroo trademark_attribution_required must be 'Loehr Impact Ventures LLC'")
        if "loehr impact ventures llc" not in _extract_disclosure_text(rg_cg, lowercase=True):
            record("rungaroo_ownership", "rungaroo compliance_guardrails disclosures/rules must mention Loehr Impact Ventures LLC")
        rg_pricing = rg.get("pricing") if isinstance(rg.get("pricing"), dict) else {}
        tiers = rg_pricing.get("tiers")
        first_tier = tiers[0] if isinstance(tiers, list) and len(tiers) > 0 and isinstance(tiers[0], dict) else None
        first_price = first_tier.get("price_usd") if first_tier is not None else None
        if first_tier is None or not (_is_strict_int(first_price) and first_price == 0):
            record("rungaroo_ownership", "rungaroo pricing must reflect free ($0 USD) PWA with strict integer price_usd=0")
        # Ensure product.json, BRIEF.md, and playbooks.json do not misattribute trademark/ownership to RIG
        for fpath, val in _iter_strings_skipping_keys(rg, frozenset({"prohibited_claims", "written_exclusions"})):
            if _has_unnegated_match(val, _RUNGAROO_MISATTRIBUTION_RE):
                record("rungaroo_ownership", f"products/rungaroo/product.json.{fpath}: trademark or ownership misattributed to RIG")
        rg_brief = loaded_briefs.get("rungaroo", "")
        for lineno, line in enumerate(rg_brief.splitlines(), start=1):
            if _has_unnegated_match(line, _RUNGAROO_MISATTRIBUTION_RE):
                record("rungaroo_ownership", f"products/rungaroo/BRIEF.md:{lineno}: trademark or ownership misattributed to RIG")
        rg_pb = loaded_playbooks.get("rungaroo")
        if isinstance(rg_pb, dict):
            for fpath, val in _iter_strings_skipping_keys(rg_pb, frozenset({"forbidden_patterns"})):
                if _has_unnegated_match(val, _RUNGAROO_MISATTRIBUTION_RE):
                    record("rungaroo_ownership", f"products/rungaroo/playbooks.json.{fpath}: trademark or ownership misattributed to RIG")

    # ------------------------------------------------------------------
    # Check 11: rig_studios_hard_limits
    # ------------------------------------------------------------------
    rs = loaded_products.get("rig-studios")
    if not isinstance(rs, dict):
        record("rig_studios_hard_limits", "products/rig-studios/product.json not loaded")
    else:
        rs_cg = rs.get("compliance_guardrails") if isinstance(rs.get("compliance_guardrails"), dict) else {}
        for flag in ("allow_publish", "allow_send", "allow_spend"):
            if rs_cg.get(flag) is not False:
                record("rig_studios_hard_limits", f"rig-studios compliance_guardrails.{flag} must be strictly false")
        hlims = rs_cg.get("hard_limits")
        expected_hl = {"Will not publish", "Will not send", "Will not spend"}
        if (
            not isinstance(hlims, list)
            or not all(isinstance(h, str) for h in hlims)
            or not expected_hl.issubset(set(hlims))
        ):
            record("rig_studios_hard_limits", f"rig-studios hard_limits must include {sorted(expected_hl)}")
        if rs_cg.get("legal_studio_not_legal_advice") is not True:
            record("rig_studios_hard_limits", "rig-studios legal_studio_not_legal_advice must be strictly true")

        rs_meta = rs.get("metadata") if isinstance(rs.get("metadata"), dict) else {}
        studios_obj = rs_meta.get("studios")
        if not isinstance(studios_obj, dict) or set(studios_obj.keys()) != set(CANONICAL_21_STUDIOS.keys()):
            record("rig_studios_hard_limits", "rig-studios metadata.studios must have the exact 5 canonical groups")
        else:
            all_studios: list[str] = []
            for grp, expected_names in CANONICAL_21_STUDIOS.items():
                actual = studios_obj.get(grp)
                if (
                    not isinstance(actual, list)
                    or not all(isinstance(s, str) for s in actual)
                    or len(actual) != len(expected_names)
                    or set(actual) != set(expected_names)
                ):
                    record(
                        "rig_studios_hard_limits",
                        f"rig-studios group {grp!r} mismatch: expected {list(expected_names)}, got {actual!r}",
                    )
                else:
                    all_studios.extend(actual)
            if len(set(all_studios)) != 21:
                record("rig_studios_hard_limits", f"rig-studios must have 21 unique studios, found {len(set(all_studios))}")

    # ------------------------------------------------------------------
    # Check 12: rig_bots_24_canonical
    # ------------------------------------------------------------------
    rb = loaded_products.get("rig-bots")
    if not isinstance(rb, dict):
        record("rig_bots_24_canonical", "products/rig-bots/product.json not loaded")
    else:
        rb_gd = rb.get("gate_d_policy") if isinstance(rb.get("gate_d_policy"), dict) else {}
        if rb_gd.get("send_executed") is not False:
            record("rig_bots_24_canonical", "rig-bots gate_d_policy.send_executed must be strictly false")
        excls = rb.get("written_exclusions") if isinstance(rb.get("written_exclusions"), list) else []
        if not any(isinstance(x, str) and "autonomous messages" in x.lower() for x in excls):
            record("rig_bots_24_canonical", "rig-bots written_exclusions must include 'Autonomous messages'")
        rb_meta = rb.get("metadata") if isinstance(rb.get("metadata"), dict) else {}
        bots_obj = rb_meta.get("bots")
        if not isinstance(bots_obj, dict) or set(bots_obj.keys()) != set(CANONICAL_24_BOTS.keys()):
            record("rig_bots_24_canonical", "rig-bots metadata.bots must contain all 5 canonical clusters")
        else:
            found_bots: list[str] = []
            for cluster, expected_names in CANONICAL_24_BOTS.items():
                entries = bots_obj.get(cluster)
                if not isinstance(entries, list):
                    record("rig_bots_24_canonical", f"rig-bots cluster {cluster!r} must be a list")
                    continue
                names = [
                    e.get("name") if isinstance(e, dict) else e
                    for e in entries
                ]
                if (
                    not all(isinstance(n, str) for n in names)
                    or len(names) != len(expected_names)
                    or set(names) != set(expected_names)
                ):
                    record(
                        "rig_bots_24_canonical",
                        f"rig-bots cluster {cluster!r} mismatch: expected {list(expected_names)}, got {names!r}",
                    )
                else:
                    found_bots.extend(names)
            if len(set(found_bots)) != 24:
                record("rig_bots_24_canonical", f"rig-bots must have 24 unique canonical bots, found {len(set(found_bots))}")

    # ------------------------------------------------------------------
    # Check 13: rig_oss_suite_ip_guard
    # ------------------------------------------------------------------
    oss = loaded_products.get("rig-oss-suite")
    if not isinstance(oss, dict):
        record("rig_oss_suite_ip_guard", "products/rig-oss-suite/product.json not loaded")
    else:
        oss_cg = oss.get("compliance_guardrails") if isinstance(oss.get("compliance_guardrails"), dict) else {}
        if oss_cg.get("no_patent_enabling_claims") is not True:
            record("rig_oss_suite_ip_guard", "rig-oss-suite no_patent_enabling_claims must be strictly true")
        oss_cg_text = _extract_disclosure_text(oss_cg, lowercase=False)
        for pid in ("RIG-DE-001", "RIG-LAT-002", "RIG-PHR-003"):
            if pid not in oss_cg_text:
                record("rig_oss_suite_ip_guard", f"rig-oss-suite compliance_guardrails disclosures/rules missing patent family {pid}")
        oss_meta = oss.get("metadata") if isinstance(oss.get("metadata"), dict) else {}
        mit_repos = oss_meta.get("mit_oss_repos")
        if (
            not isinstance(mit_repos, list)
            or len(mit_repos) != len(CANONICAL_7_MIT_OSS_REPOS)
            or not all(isinstance(r, dict) and isinstance(r.get("name"), str) for r in mit_repos)
        ):
            record(
                "rig_oss_suite_ip_guard",
                f"rig-oss-suite metadata.mit_oss_repos must contain exactly {len(CANONICAL_7_MIT_OSS_REPOS)} repo objects with string names",
            )
        else:
            repo_names = {r["name"] for r in mit_repos}
            if repo_names != set(CANONICAL_7_MIT_OSS_REPOS):
                record(
                    "rig_oss_suite_ip_guard",
                    f"rig-oss-suite metadata.mit_oss_repos must match exact 7 repos, got {sorted(repo_names)}",
                )
        patents = oss_meta.get("patent_families_teaser")
        if (
            not isinstance(patents, list)
            or len(patents) != 3
            or not all(isinstance(p, dict) and isinstance(p.get("id"), str) for p in patents)
        ):
            record("rig_oss_suite_ip_guard", "rig-oss-suite metadata.patent_families_teaser must list 3 patent teaser objects with string ids")
        else:
            patent_ids = {p["id"] for p in patents}
            if patent_ids != {"RIG-DE-001", "RIG-LAT-002", "RIG-PHR-003"}:
                record(
                    "rig_oss_suite_ip_guard",
                    f"rig-oss-suite metadata.patent_families_teaser ids mismatch, got {sorted(patent_ids)}",
                )
        teaser = oss_meta.get("private_flagship_teaser")
        if not isinstance(teaser, dict) or teaser.get("name") != "doneseal" or teaser.get("visibility") != "private":
            record("rig_oss_suite_ip_guard", "rig-oss-suite must mark doneseal as private_flagship_teaser")
        else:
            teaser_status = _get_str(teaser, "release_status")
            if teaser_status is None or "not yet published" not in teaser_status.lower():
                record("rig_oss_suite_ip_guard", "rig-oss-suite doneseal release_status must be a string stating 'Not yet published'")

    # ------------------------------------------------------------------
    # Check 14: rig_company_os_doctrine (global send_executed=false + Company OS rules)
    # ------------------------------------------------------------------
    for slug, pdata in loaded_products.items():
        gd = pdata.get("gate_d_policy")
        if not isinstance(gd, dict):
            record("rig_company_os_doctrine", f"products/{slug}/product.json missing gate_d_policy")
        else:
            if gd.get("send_executed") is not False:
                record("rig_company_os_doctrine", f"products/{slug}/product.json gate_d_policy.send_executed must be false")
            if gd.get("allow_bypass") is not False:
                record("rig_company_os_doctrine", f"products/{slug}/product.json gate_d_policy.allow_bypass must be false")
            if gd.get("mode") != "strict_drafts_only":
                record("rig_company_os_doctrine", f"products/{slug}/product.json gate_d_policy.mode must be 'strict_drafts_only'")

    cos = loaded_products.get("rig-company-os")
    if not isinstance(cos, dict):
        record("rig_company_os_doctrine", "products/rig-company-os/product.json not loaded")
    else:
        cos_pricing = cos.get("pricing") if isinstance(cos.get("pricing"), dict) else {}
        cos_guar = _get_str(cos_pricing, "guarantee")
        if cos_guar is None or "Guarantee: No receipt, no invoice." not in cos_guar:
            record("rig_company_os_doctrine", "rig-company-os pricing.guarantee must be a string containing 'Guarantee: No receipt, no invoice.'")
        cos_rollover = _get_str(cos_pricing, "credit_rollover")
        if cos_rollover is None or "60 days" not in cos_rollover or "100%" not in cos_rollover:
            record("rig_company_os_doctrine", "rig-company-os pricing.credit_rollover must be a string containing 100% / 60 days rollover")
        cos_meta = cos.get("metadata") if isinstance(cos.get("metadata"), dict) else {}
        ftpc = cos_meta.get("firm_to_partner_credit")
        if not isinstance(ftpc, dict) or not (
            _is_strict_int(ftpc.get("credit_percent"))
            and ftpc.get("credit_percent") == 100
            and _is_strict_int(ftpc.get("roll_forward_days"))
            and ftpc.get("roll_forward_days") == 60
        ):
            record("rig_company_os_doctrine", "rig-company-os metadata.firm_to_partner_credit must be 100% / 60 days")
        if cos_meta.get("verticals_file") != "products/rig-company-os/verticals.json":
            record("rig_company_os_doctrine", "rig-company-os metadata.verticals_file must point to products/rig-company-os/verticals.json")
        cos_val_text = "\n".join(val for _, val in _iter_strings_skipping_keys(cos, frozenset({"prohibited_claims"})))
        if "Proposed USD" not in cos_val_text:
            record("rig_company_os_doctrine", "rig-company-os missing 'Proposed USD' label")
        if "Demonstration, not a client result" not in cos_val_text:
            record("rig_company_os_doctrine", "rig-company-os missing 'Demonstration, not a client result' label")
        q_states = cos_meta.get("queue_states")
        if not isinstance(q_states, list) or q_states != ["Needs review", "Drafting", "Held", "Recorded"]:
            record("rig_company_os_doctrine", "rig-company-os metadata.queue_states mismatch")
        s_mods = cos_meta.get("starter_modules")
        if not isinstance(s_mods, list) or s_mods != ["Intake", "Approvals", "Evidence"]:
            record("rig_company_os_doctrine", "rig-company-os metadata.starter_modules mismatch")
        exp_mods = cos_meta.get("expansion_modules")
        if (
            not isinstance(exp_mods, list)
            or len(exp_mods) != 7
            or not all(_is_non_empty_str(m) for m in exp_mods)
            or len(set(exp_mods)) != 7
        ):
            record("rig_company_os_doctrine", "rig-company-os metadata.expansion_modules must list 7 unique non-empty module strings")

    # ------------------------------------------------------------------
    # Check 4 (PII / third-party leak scan) & Check 15 (placeholders & fake testimonials)
    # ------------------------------------------------------------------
    if products_dir is not None and products_dir.is_dir():
        for file_path in sorted(products_dir.rglob("*")):
            if file_path.is_symlink() or not file_path.is_file():
                continue
            rel = file_path.relative_to(root_resolved)
            rel_str = rel.as_posix()
            if rel_str == "products/schema/product.schema.json":
                continue
            if file_path.suffix not in (".json", ".md"):
                continue
            try:
                content = file_path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                record("product_files_complete", f"{rel_str}: unreadable or invalid UTF-8 file ({exc})")
                record("no_placeholders_or_fake_testimonials", f"{rel_str}: unreadable or invalid UTF-8 file ({exc})")
                continue

            # Check 4 PII / third-party leak scan across catalog.json and all product packs (not exclusions.json itself)
            if rel_str != "products/exclusions.json":
                lower_content = content.lower()
                for leak in FORBIDDEN_LEAK_SLUGS:
                    if leak in lower_content:
                        record("exclusions_guard", f"{rel_str}: forbidden excluded/PII slug {leak!r} leaked")

            # Check 15 placeholder & fabricated testimonial scan
            if file_path.suffix == ".json":
                try:
                    parsed = json.loads(content, parse_constant=_reject_json_constant)
                except (json.JSONDecodeError, ValueError):
                    parsed = None
                if parsed is not None:
                    t_hits = _find_non_empty_testimonial_keys(parsed)
                    for hit in t_hits:
                        record("no_placeholders_or_fake_testimonials", f"{rel_str}: non-empty testimonial key at {hit}")
                    scan_errs: list[str] = []
                    for fpath, sval in _iter_strings_skipping_keys(parsed, frozenset({"forbidden_patterns"})):
                        _scan_text_for_placeholders_and_fakes(sval, f"{rel_str}.{fpath}", scan_errs)
                    for se in scan_errs:
                        record("no_placeholders_or_fake_testimonials", se)
                else:
                    scan_errs = []
                    _scan_text_for_placeholders_and_fakes(content, rel_str, scan_errs)
                    for se in scan_errs:
                        record("no_placeholders_or_fake_testimonials", se)
            else:
                scan_errs = []
                _scan_text_for_placeholders_and_fakes(content, rel_str, scan_errs)
                for se in scan_errs:
                    record("no_placeholders_or_fake_testimonials", se)

    status = "PASS" if (not errors and all(checks.values())) else "FAIL"
    return {
        "status": status,
        "product_count": product_count,
        "vertical_count": vertical_count,
        "package_count": package_count,
        "compliance_checks": checks,
        "errors": errors,
        "root": str(root_resolved),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate RIG 14-product catalog, 16-vertical/48-package matrix, and compliance locks."
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit machine-readable JSON to stdout (with zero stderr output).",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Repository root directory (default: parent of scripts/).",
    )
    args = parser.parse_args(argv)

    result = validate_products(args.root)
    if args.json:
        sys.stdout.write(json.dumps(result, indent=2) + "\n")
    else:
        print(
            f"RIG Product Catalog Validation: {result['status']} "
            f"(products={result['product_count']}, verticals={result['vertical_count']}, "
            f"packages={result['package_count']})"
        )
        for name, ok in result["compliance_checks"].items():
            print(f"  [{'PASS' if ok else 'FAIL'}] {name}")
        for err in result["errors"]:
            sys.stderr.write(f"ERROR: {err}\n")

    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())

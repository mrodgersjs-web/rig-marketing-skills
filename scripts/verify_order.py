#!/usr/bin/env python3
"""Deterministic pure-stdlib Ralph Loop Pro & PATH_CONTRACT verifier.

Enforces all 7 Ralph Loop Pro invariants against a repository root:
  (a) path_contract: PATH_CONTRACT.json schema, strict ordering, safe paths
  (b) layer_order_and_checks: CONTEXT.md & check.md (line 1 strictly `pass`)
  (c) hash_chain: genuine SHA-256 recomputation of every layer's output.json
      chained via prev_hash from "genesis" (fails closed if output.json missing)
  (d) gate_d: strict boolean gate_d.send_executed is False & DRAFT_ONLY status
  (e) prd_integrity: ralph/PRD.md SHA-256 triple-matched against ralph/PRD.sha256
      and PATH_CONTRACT.json["prd_sha256"]
  (f) ralph_files: append-only timestamped progress.txt & prompt.md guardrails
  (g) agents_and_aliases: AGENTS.md < max lines & 1-line CLAUDE.md/GEMINI.md
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any

SHA256_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
LAYER_ID_RE = re.compile(r"^[0-9]{2}_[a-z0-9]+(?:_[a-z0-9]+)*$")
CHECK_PASS_LINE_RE = re.compile(r"^pass(?:$|[\s:;\-\u2014])")
PROGRESS_LINE_RE = re.compile(r"^\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\] (.+)$")

CANONICAL_CHECKS: tuple[str, ...] = (
    "path_contract",
    "layer_order_and_checks",
    "hash_chain",
    "gate_d",
    "prd_integrity",
    "ralph_files",
    "agents_and_aliases",
)

REQUIRED_PROMPT_GUARDRAILS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("one task per iteration", ("one task per iteration",)),
    ("never rewrite prd.md", ("never rewrite prd.md",)),
    ("Gate-D", ("gate-d",)),
    ("send_executed=false", ("send_executed=false",)),
    ("unittest", ("unittest",)),
    ("human approval gate (APPROVE <run_id> or SEAL_APPROVE)", ("approve <run_id>", "seal_approve")),
)


def _is_strict_int(val: Any) -> bool:
    return type(val) is int


def _reject_json_constant(token: str) -> Any:
    raise ValueError(f"non-standard JSON constant rejected: {token}")


def load_json_strict(text: str) -> Any:
    return json.loads(text, parse_constant=_reject_json_constant)


def canonical_json_bytes(obj: dict[str, Any]) -> bytes:
    """Canonical UTF-8 JSON bytes (sorted keys, compact separators, no NaN/Infinity)."""
    return json.dumps(
        obj,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    ).encode("utf-8")


def compute_payload_hash(output_data: dict[str, Any]) -> str:
    """Recompute SHA-256 over output_data excluding 'payload_hash'."""
    body = {k: v for k, v in output_data.items() if k != "payload_hash"}
    return hashlib.sha256(canonical_json_bytes(body)).hexdigest()


def compute_chain_hash(output_data: dict[str, Any]) -> str:
    """Compute canonical SHA-256 over the full output.json object (including payload_hash) for prev_hash chaining."""
    return hashlib.sha256(canonical_json_bytes(output_data)).hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: Path) -> str:
    return sha256_bytes(path.read_bytes())


# ---------------------------------------------------------------------------
# Path safety helpers
# ---------------------------------------------------------------------------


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


def _scan_ralph_symlinks(root: Path) -> list[str]:
    """Recursively scan `root / 'ralph'` for any symlink (files or dirs) without following links."""
    errs: list[str] = []
    ralph_dir = root / "ralph"
    try:
        if ralph_dir.is_symlink():
            errs.append("ralph_files: 'ralph' directory is a symlink (forbidden)")
            return errs
        if not ralph_dir.exists() or not ralph_dir.is_dir():
            return errs
    except OSError as exc:
        errs.append(f"ralph_files: unreadable directory during symlink scan ({exc})")
        return errs

    def _on_walk_error(exc: OSError) -> None:
        errs.append(f"ralph_files: unreadable directory during symlink scan ({exc})")

    for dirpath, dirnames, filenames in os.walk(ralph_dir, followlinks=False, onerror=_on_walk_error):
        dp = Path(dirpath)
        for dname in sorted(dirnames):
            cand = dp / dname
            try:
                if cand.is_symlink():
                    rel = cand.relative_to(root).as_posix()
                    errs.append(f"ralph_files: symlink directory rejected inside ralph/ ({rel!r})")
            except OSError as exc:
                errs.append(f"ralph_files: unreadable entry during symlink scan ({exc})")
        for fname in sorted(filenames):
            cand = dp / fname
            try:
                if cand.is_symlink():
                    rel = cand.relative_to(root).as_posix()
                    errs.append(f"ralph_files: symlink file rejected inside ralph/ ({rel!r})")
            except OSError as exc:
                errs.append(f"ralph_files: unreadable entry during symlink scan ({exc})")
    return errs


def _resolve_safe_rel(root: Path, rel_str: Any, label: str) -> tuple[Path | None, str | None]:
    if not isinstance(rel_str, str) or not rel_str.strip():
        return None, f"{label}: path must be a non-empty string"
    if "\x00" in rel_str or rel_str.startswith(("/", "\\")) or "\\" in rel_str:
        return None, f"{label}: unsafe path {rel_str!r}"
    rel_path = Path(rel_str)
    if rel_path.is_absolute() or ".." in rel_path.parts:
        return None, f"{label}: path traversal rejected ({rel_str!r})"
    has_sym, sym_err = _check_symlink_component(root, rel_path)
    if sym_err is not None:
        return None, f"{label}: unreadable path '{rel_str}' ({sym_err})"
    if has_sym:
        return None, f"{label}: symlink component rejected ({rel_str!r})"
    candidate = root / rel_path
    try:
        resolved = candidate.resolve(strict=False)
    except (ValueError, RuntimeError, OSError) as exc:
        return None, f"{label}: failed to resolve path {rel_str!r} ({exc})"
    if not resolved.is_relative_to(root):
        return None, f"{label}: resolved path escapes repository root ({rel_str!r})"
    return candidate, None


def _read_safe_bytes(root: Path, rel_str: Any, label: str) -> tuple[bytes | None, str | None]:
    candidate, err = _resolve_safe_rel(root, rel_str, label)
    if err is not None or candidate is None:
        return None, err
    try:
        if not candidate.exists():
            return None, f"{label}: missing file '{rel_str}'"
        if not candidate.is_file():
            return None, f"{label}: '{rel_str}' is not a regular file"
        return candidate.read_bytes(), None
    except OSError as exc:
        return None, f"{label}: unreadable file '{rel_str}' ({exc})"


def _read_safe_text(root: Path, rel_str: Any, label: str) -> tuple[str | None, str | None]:
    raw, err = _read_safe_bytes(root, rel_str, label)
    if err is not None or raw is None:
        return None, err
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return None, f"{label}: invalid UTF-8 in '{rel_str}' ({exc})"
    if "\x00" in text:
        return None, f"{label}: embedded NUL byte in '{rel_str}'"
    return text, None


def check_prompt_guardrails(text: str, rel_label: str = "ralph/prompt.md") -> list[str]:
    """Validate that `ralph/prompt.md` contains all mandatory Ralph Loop Pro guardrails."""
    errs: list[str] = []
    if not text.strip():
        return [f"{rel_label}: empty file"]
    lowered = text.lower()
    for desc, variants in REQUIRED_PROMPT_GUARDRAILS:
        if not any(v in lowered for v in variants):
            errs.append(f"{rel_label}: missing required guardrail '{desc}'")
    return errs


def _invalid_root_result(root: Path, reason: str) -> dict[str, Any]:
    return {
        "status": "FAIL",
        "ok": False,
        "root": str(root),
        "layer_count": 0,
        "layers_verified": [],
        "genesis_hash": "genesis",
        "final_hash": None,
        "prd_sha256": None,
        "prd_integrity_ok": False,
        "hash_chain_ok": False,
        "gate_d_ok": False,
        "agents_md_lines": 0,
        "agents_md_max_lines": 60,
        "checks": {name: False for name in CANONICAL_CHECKS},
        "chain": [],
        "errors": [f"root: invalid repository root {str(root)!r}: {reason}"],
    }


def verify(root: Path) -> dict[str, Any]:
    """Run all 7 Ralph Loop Pro & PATH_CONTRACT verification checks against `root`."""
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

    contract_errs: list[str] = []
    layer_check_errs: list[str] = []
    chain_errs: list[str] = []
    gate_d_errs: list[str] = []
    prd_errs: list[str] = []
    ralph_file_errs: list[str] = []
    agents_errs: list[str] = []

    layers_verified: list[str] = []
    chain_records: list[dict[str, Any]] = []
    genesis_hash = "genesis"
    final_hash: str | None = None
    actual_prd_sha256: str | None = None
    agents_md_lines = 0
    agents_md_max_lines = 60

    # (a) Load and validate PATH_CONTRACT.json
    contract: dict[str, Any] | None = None
    contract_text, err = _read_safe_text(resolved_root, "PATH_CONTRACT.json", "path_contract")
    if err is not None or contract_text is None:
        contract_errs.append(err or "path_contract: missing PATH_CONTRACT.json")
    else:
        try:
            parsed = load_json_strict(contract_text)
        except ValueError as exc:
            contract_errs.append(f"path_contract: invalid JSON in PATH_CONTRACT.json ({exc})")
            parsed = None
        if parsed is not None:
            if not isinstance(parsed, dict):
                contract_errs.append("path_contract: PATH_CONTRACT.json root must be a JSON object")
            else:
                contract = parsed

    layers_spec: list[dict[str, Any]] = []
    alias_files: list[str] = ["CLAUDE.md", "GEMINI.md"]
    prd_path = "ralph/PRD.md"
    prd_sha256_path = "ralph/PRD.sha256"
    contract_prd_sha256: str | None = None
    progress_path = "ralph/progress.txt"
    prompt_path = "ralph/prompt.md"

    if contract is not None:
        if not isinstance(contract.get("schema_version"), str) or not contract["schema_version"].strip():
            contract_errs.append("path_contract: schema_version must be a non-empty string")
        if not isinstance(contract.get("version"), str) or not contract["version"].strip():
            contract_errs.append("path_contract: version must be a non-empty string")
        if contract.get("strict_order") is not True:
            contract_errs.append("path_contract: strict_order must be strictly true")
        if contract.get("block_on_failed_check") is not True:
            contract_errs.append("path_contract: block_on_failed_check must be strictly true")

        gh = contract.get("genesis_hash")
        if gh != "genesis":
            contract_errs.append(f"path_contract: genesis_hash must be 'genesis', got {gh!r}")
        else:
            genesis_hash = gh

        raw_max_lines = contract.get("agents_md_max_lines")
        if not _is_strict_int(raw_max_lines) or not (1 <= raw_max_lines <= 60):
            contract_errs.append("path_contract: agents_md_max_lines must be an integer in 1..60")
        else:
            agents_md_max_lines = raw_max_lines

        raw_aliases = contract.get("alias_files")
        if not isinstance(raw_aliases, list) or not all(isinstance(a, str) for a in raw_aliases):
            contract_errs.append("path_contract: alias_files must be a list of strings")
        else:
            if "CLAUDE.md" not in raw_aliases or "GEMINI.md" not in raw_aliases:
                contract_errs.append("path_contract: alias_files must include 'CLAUDE.md' and 'GEMINI.md'")
            alias_files = list(raw_aliases)
            for af in alias_files:
                _, a_err = _resolve_safe_rel(resolved_root, af, f"path_contract.alias_files[{af!r}]")
                if a_err is not None:
                    contract_errs.append(a_err)

        for field_name in ("prd_path", "prd_sha256_path", "progress_path", "prompt_path"):
            val = contract.get(field_name)
            _, p_err = _resolve_safe_rel(resolved_root, val, f"path_contract.{field_name}")
            if p_err is not None:
                contract_errs.append(p_err)
        if isinstance(contract.get("prd_path"), str):
            prd_path = contract["prd_path"]
        if isinstance(contract.get("prd_sha256_path"), str):
            prd_sha256_path = contract["prd_sha256_path"]
        if isinstance(contract.get("progress_path"), str):
            progress_path = contract["progress_path"]
        if isinstance(contract.get("prompt_path"), str):
            prompt_path = contract["prompt_path"]

        c_sha = contract.get("prd_sha256")
        if not isinstance(c_sha, str) or not SHA256_HEX_RE.fullmatch(c_sha):
            contract_errs.append("path_contract: prd_sha256 must be a 64-character lowercase hex SHA-256")
        else:
            contract_prd_sha256 = c_sha

        raw_layers = contract.get("layers")
        if not isinstance(raw_layers, list) or not raw_layers:
            contract_errs.append("path_contract: layers must be a non-empty list")
        else:
            seen_ids: set[str] = set()
            for idx, item in enumerate(raw_layers):
                if not isinstance(item, dict):
                    contract_errs.append(f"path_contract: layers[{idx}] must be an object")
                    continue
                lid = item.get("id")
                if not isinstance(lid, str) or not LAYER_ID_RE.fullmatch(lid):
                    contract_errs.append(f"path_contract: layers[{idx}].id invalid ({lid!r})")
                elif lid in seen_ids:
                    contract_errs.append(f"path_contract: duplicate layer id '{lid}'")
                else:
                    seen_ids.add(lid)
                    if int(lid[:2]) != idx:
                        contract_errs.append(
                            f"path_contract: layers[{idx}].id numeric prefix {int(lid[:2]):02d} "
                            f"does not match order {idx:02d} ({lid!r})"
                        )

                order = item.get("order")
                if not _is_strict_int(order) or order != idx:
                    contract_errs.append(
                        f"path_contract: layers[{idx}].order must be strict integer {idx}, got {order!r}"
                    )

                for str_field in ("title", "mode", "job"):
                    sv = item.get(str_field)
                    if not isinstance(sv, str) or not sv.strip():
                        contract_errs.append(f"path_contract: layers[{idx}].{str_field} must be non-empty string")

                for path_field in ("contract", "output", "check"):
                    pv = item.get(path_field)
                    _, pv_err = _resolve_safe_rel(resolved_root, pv, f"path_contract.layers[{idx}].{path_field}")
                    if pv_err is not None:
                        contract_errs.append(pv_err)

                layers_spec.append(item)

    # (b), (c), (d) Layer order, checks, cryptographic hash chain, and Gate-D
    if not layers_spec:
        layer_check_errs.append("layers: no valid layers found in PATH_CONTRACT.json")
        chain_errs.append("hash_chain: cannot verify hash chain without valid layers")
        gate_d_errs.append("gate_d: cannot verify Gate-D without valid layers")
    else:
        expected_prev = genesis_hash
        for idx, layer in enumerate(layers_spec):
            lid = layer.get("id", f"<layer-{idx}>")
            contract_rel = layer.get("contract")
            check_rel = layer.get("check")
            output_rel = layer.get("output")

            # CONTEXT.md
            ctx_text, ctx_err = _read_safe_text(resolved_root, contract_rel, f"layer[{lid}].contract")
            if ctx_err is not None or ctx_text is None:
                layer_check_errs.append(ctx_err or f"layer[{lid}]: missing CONTEXT.md")
            elif not ctx_text.strip():
                layer_check_errs.append(f"layer[{lid}]: empty CONTEXT.md")

            # check.md
            chk_text, chk_err = _read_safe_text(resolved_root, check_rel, f"layer[{lid}].check")
            if chk_err is not None or chk_text is None:
                layer_check_errs.append(chk_err or f"layer[{lid}]: missing check.md")
            else:
                chk_lines = chk_text.splitlines()
                if not chk_lines or not CHECK_PASS_LINE_RE.match(chk_lines[0]):
                    first_repr = chk_lines[0] if chk_lines else ""
                    layer_check_errs.append(
                        f"layer[{lid}]: check.md line 1 must strictly start with lowercase 'pass', got {first_repr!r}"
                    )

            # output.json (NEVER skip if missing!)
            out_text, out_err = _read_safe_text(resolved_root, output_rel, f"layer[{lid}].output")
            if out_err is not None or out_text is None:
                msg = out_err or f"layer[{lid}]: missing output.json"
                chain_errs.append(msg)
                gate_d_errs.append(f"layer[{lid}]: missing output.json prevents Gate-D verification")
                expected_prev = f"<missing:{lid}>"
                continue

            try:
                out_data = load_json_strict(out_text)
            except ValueError as exc:
                chain_errs.append(f"layer[{lid}]: invalid JSON in output.json ({exc})")
                gate_d_errs.append(f"layer[{lid}]: invalid JSON in output.json prevents Gate-D verification")
                expected_prev = f"<invalid-json:{lid}>"
                continue

            if not isinstance(out_data, dict):
                chain_errs.append(f"layer[{lid}]: output.json root must be a JSON object")
                gate_d_errs.append(f"layer[{lid}]: output.json root must be an object for Gate-D")
                expected_prev = f"<non-dict:{lid}>"
                continue

            # Schema & ordering checks on output.json
            if out_data.get("layer") != lid:
                chain_errs.append(
                    f"layer[{lid}]: output.json 'layer' mismatch (expected {lid!r}, got {out_data.get('layer')!r})"
                )
            out_order = out_data.get("order")
            if not _is_strict_int(out_order) or out_order != idx:
                chain_errs.append(
                    f"layer[{lid}]: output.json 'order' must be strict integer {idx}, got {out_order!r}"
                )
            if out_data.get("status") != "PASS":
                chain_errs.append(
                    f"layer[{lid}]: output.json 'status' must be 'PASS', got {out_data.get('status')!r}"
                )
            summary = out_data.get("summary")
            if not isinstance(summary, str) or not summary.strip():
                chain_errs.append(f"layer[{lid}]: output.json 'summary' must be a non-empty string")

            # (d) Gate-D invariant (strict boolean False)
            gd = out_data.get("gate_d")
            if not isinstance(gd, dict):
                gate_d_errs.append(f"layer[{lid}]: output.json missing 'gate_d' object")
            else:
                if gd.get("status") != "DRAFT_ONLY_AWAITING_APPROVAL":
                    gate_d_errs.append(
                        f"layer[{lid}]: gate_d.status must be 'DRAFT_ONLY_AWAITING_APPROVAL', "
                        f"got {gd.get('status')!r}"
                    )
                se = gd.get("send_executed")
                if not (type(se) is bool and se is False):
                    gate_d_errs.append(
                        f"layer[{lid}]: gate_d.send_executed must be strictly boolean false, "
                        f"got {se!r} ({type(se).__name__})"
                    )

            # (c) Cryptographic hash chain verification (recompute!)
            actual_prev = out_data.get("prev_hash")
            if actual_prev != expected_prev:
                chain_errs.append(
                    f"layer[{lid}]: prev_hash mismatch (expected {expected_prev!r}, got {actual_prev!r})"
                )

            declared_hash = out_data.get("payload_hash")
            recomputed_hash = compute_payload_hash(out_data)
            if not isinstance(declared_hash, str) or not SHA256_HEX_RE.fullmatch(declared_hash):
                chain_errs.append(
                    f"layer[{lid}]: output.json 'payload_hash' must be a 64-char lowercase hex SHA-256"
                )
            elif declared_hash != recomputed_hash:
                chain_errs.append(
                    f"layer[{lid}]: payload_hash tamper detected "
                    f"(declared {declared_hash}, recomputed {recomputed_hash})"
                )

            # Advance chain using full canonical SHA-256 of output_data (including payload_hash)
            recomputed_chain_hash = compute_chain_hash(out_data)
            expected_prev = recomputed_chain_hash
            final_hash = recomputed_chain_hash
            layers_verified.append(str(lid))
            chain_records.append(
                {
                    "order": idx,
                    "layer": str(lid),
                    "prev_hash": actual_prev,
                    "payload_hash": recomputed_hash,
                    "chain_hash": recomputed_chain_hash,
                }
            )

    # (e) PRD.md SHA-256 triple-match integrity
    prd_raw, prd_read_err = _read_safe_bytes(resolved_root, prd_path, "prd_integrity.prd")
    if prd_read_err is not None or prd_raw is None:
        prd_errs.append(prd_read_err or "prd_integrity: missing PRD.md")
    elif not prd_raw.strip():
        prd_errs.append(f"prd_integrity: '{prd_path}' is empty")
    else:
        actual_prd_sha256 = sha256_bytes(prd_raw)
        if contract_prd_sha256 is None:
            prd_errs.append("prd_integrity: PATH_CONTRACT.json missing valid prd_sha256")
        elif actual_prd_sha256 != contract_prd_sha256:
            prd_errs.append(
                f"prd_integrity: '{prd_path}' SHA-256 ({actual_prd_sha256}) does not match "
                f"PATH_CONTRACT.json prd_sha256 ({contract_prd_sha256})"
            )

    sha_text, sha_read_err = _read_safe_text(resolved_root, prd_sha256_path, "prd_integrity.prd_sha256")
    if sha_read_err is not None or sha_text is None:
        prd_errs.append(sha_read_err or "prd_integrity: missing ralph/PRD.sha256")
    else:
        non_empty_sha_lines = [ln.strip() for ln in sha_text.splitlines() if ln.strip()]
        if len(non_empty_sha_lines) != 1:
            prd_errs.append(
                f"prd_integrity: '{prd_sha256_path}' must contain exactly 1 non-empty line, "
                f"got {len(non_empty_sha_lines)}"
            )
        else:
            parts = non_empty_sha_lines[0].split()
            if len(parts) not in (1, 2):
                prd_errs.append(f"prd_integrity: invalid format in '{prd_sha256_path}'")
            else:
                file_digest = parts[0]
                if not SHA256_HEX_RE.fullmatch(file_digest):
                    prd_errs.append(f"prd_integrity: invalid SHA-256 digest in '{prd_sha256_path}'")
                else:
                    if len(parts) == 2 and parts[1] not in (prd_path, Path(prd_path).name):
                        prd_errs.append(
                            f"prd_integrity: unexpected filename {parts[1]!r} in '{prd_sha256_path}' "
                            f"(expected {prd_path!r} or {Path(prd_path).name!r})"
                        )
                    if actual_prd_sha256 is not None and file_digest != actual_prd_sha256:
                        prd_errs.append(
                            f"prd_integrity: '{prd_sha256_path}' digest ({file_digest}) does not match "
                            f"actual '{prd_path}' SHA-256 ({actual_prd_sha256})"
                        )
                    if contract_prd_sha256 is not None and file_digest != contract_prd_sha256:
                        prd_errs.append(
                            f"prd_integrity: '{prd_sha256_path}' digest ({file_digest}) does not match "
                            f"PATH_CONTRACT.json prd_sha256 ({contract_prd_sha256})"
                        )

    # (f) ralph/progress.txt and ralph/prompt.md
    prog_text, prog_err = _read_safe_text(resolved_root, progress_path, "ralph_files.progress")
    if prog_err is not None or prog_text is None:
        ralph_file_errs.append(prog_err or "ralph_files: missing ralph/progress.txt")
    else:
        prog_lines = [ln for ln in prog_text.splitlines() if ln.strip()]
        if not prog_lines:
            ralph_file_errs.append(f"ralph_files: '{progress_path}' must contain at least 1 timestamped entry")
        else:
            for lno, line in enumerate(prog_lines, start=1):
                m = PROGRESS_LINE_RE.match(line)
                if not m:
                    ralph_file_errs.append(
                        f"ralph_files: '{progress_path}' entry {lno} invalid format (expected '[YYYY-MM-DD HH:MM] <msg>')"
                    )
                    continue
                ts_str, msg = m.group(1), m.group(2)
                try:
                    datetime.datetime.strptime(ts_str, "%Y-%m-%d %H:%M")
                except ValueError:
                    ralph_file_errs.append(
                        f"ralph_files: '{progress_path}' entry {lno} has invalid timestamp {ts_str!r}"
                    )
                if not msg.strip():
                    ralph_file_errs.append(f"ralph_files: '{progress_path}' entry {lno} has empty message")

    prompt_text, prompt_err = _read_safe_text(resolved_root, prompt_path, "ralph_files.prompt")
    if prompt_err is not None or prompt_text is None:
        ralph_file_errs.append(prompt_err or "ralph_files: missing ralph/prompt.md")
    else:
        ralph_file_errs.extend(check_prompt_guardrails(prompt_text, prompt_path))

    # Recursive symlink scan over ralph/ (catches unreferenced symlinks anywhere inside ralph/)
    ralph_symlink_errs = _scan_ralph_symlinks(resolved_root)
    if ralph_symlink_errs:
        ralph_file_errs.extend(ralph_symlink_errs)

    # (g) AGENTS.md (< agents_md_max_lines) & 1-line CLAUDE.md / GEMINI.md aliases
    agents_text, agents_err = _read_safe_text(resolved_root, "AGENTS.md", "agents_and_aliases.AGENTS.md")
    if agents_err is not None or agents_text is None:
        agents_errs.append(agents_err or "agents_and_aliases: missing AGENTS.md")
    else:
        ag_lines = agents_text.splitlines()
        agents_md_lines = max(len(ag_lines), agents_text.count("\n"))
        if not ag_lines or not agents_text.strip():
            agents_errs.append("agents_and_aliases: AGENTS.md must not be empty")
        elif agents_md_lines >= agents_md_max_lines:
            agents_errs.append(
                f"agents_and_aliases: AGENTS.md has {agents_md_lines} lines (must be < {agents_md_max_lines})"
            )

    for alias_rel in alias_files:
        al_text, al_err = _read_safe_text(resolved_root, alias_rel, f"agents_and_aliases.{alias_rel}")
        if al_err is not None or al_text is None:
            agents_errs.append(al_err or f"agents_and_aliases: missing {alias_rel}")
            continue
        al_lines = al_text.splitlines()
        if len(al_lines) != 1 or al_text.count("\n") > 1 or not al_lines[0].strip():
            agents_errs.append(f"agents_and_aliases: {alias_rel} must be strictly 1 non-empty line")
        elif "AGENTS.md" not in al_lines[0]:
            agents_errs.append(f"agents_and_aliases: {alias_rel} must reference 'AGENTS.md'")

    checks = {
        "path_contract": len(contract_errs) == 0,
        "layer_order_and_checks": len(layer_check_errs) == 0 and len(ralph_symlink_errs) == 0,
        "hash_chain": len(chain_errs) == 0,
        "gate_d": len(gate_d_errs) == 0,
        "prd_integrity": len(prd_errs) == 0,
        "ralph_files": len(ralph_file_errs) == 0,
        "agents_and_aliases": len(agents_errs) == 0,
    }

    all_errors: list[str] = []
    for group in (
        contract_errs,
        layer_check_errs,
        chain_errs,
        gate_d_errs,
        prd_errs,
        ralph_file_errs,
        agents_errs,
    ):
        all_errors.extend(group)

    ok = len(all_errors) == 0
    return {
        "status": "PASS" if ok else "FAIL",
        "ok": ok,
        "root": str(resolved_root),
        "layer_count": len(layers_spec),
        "layers_verified": layers_verified,
        "genesis_hash": genesis_hash,
        "final_hash": final_hash,
        "prd_sha256": actual_prd_sha256,
        "prd_integrity_ok": checks["prd_integrity"],
        "hash_chain_ok": checks["hash_chain"],
        "gate_d_ok": checks["gate_d"],
        "agents_md_lines": agents_md_lines,
        "agents_md_max_lines": agents_md_max_lines,
        "checks": checks,
        "chain": chain_records,
        "errors": all_errors,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify Ralph Loop Pro order, hash chain, PRD integrity, and Gate-D.")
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
        print(f"Ralph Loop Pro order verification: {result['status']} ({result['layer_count']} layers) [{result['root']}]")
        for name, ok in result["checks"].items():
            mark = "OK" if ok else "FAIL"
            print(f"  [{mark}] {name}")
        for err in result["errors"]:
            print(f"  ERROR: {err}", file=sys.stderr)

    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

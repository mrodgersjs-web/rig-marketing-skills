#!/usr/bin/env python3
"""Deterministic pure-stdlib Ralph Loop Pro queue manager & verifier.

Modes (mutually exclusive):
  --status       Inspect PRD tasks, progress entries, hash-chain & Gate-D state
  --next         Return the next pending PRD task deterministically
  --verify       Run BOTH verify_order.verify() AND verify_bmad.verify() AND
                 ralph/prompt.md guardrails (fails closed if any check fails)
  --record-step  Append a new sequential (or tip) hash-chained layer output and
                 append ONE timestamped line to ralph/progress.txt (supports
                 isolated --out-root without mutating --root)
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import stat
import sys
from pathlib import Path
from typing import Any

# Ensure sibling scripts (`verify_order`, `verify_bmad`) are importable from any CWD.
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

import verify_bmad  # noqa: E402
import verify_order  # noqa: E402

TASK_HEADING_RE = re.compile(r"^##\s+(T[0-9]{2}):\s*(.+?)\s*$")
TASK_ID_RE = re.compile(r"^T[0-9]{2}$")
DONE_TOKEN_RE = re.compile(r"\[DONE:(T[0-9]{2})\]")
MILESTONE_LINE_RE = re.compile(r"^-\s+\*\*Milestone:\*\*\s*(.+?)\s*$")
LAYER_LINE_RE = re.compile(r"^-\s+\*\*Layer:\*\*\s*(.+?)\s*$")
VERIFY_LINE_RE = re.compile(r"^-\s+\*\*Verify:\*\*\s*`?(.+?)`?\s*$")
GATE_D_LINE_RE = re.compile(r"^-\s+\*\*Gate-D:\*\*\s*(.+?)\s*$")


def parse_prd_tasks(prd_text: str) -> list[dict[str, str]]:
    """Parse structured `## Txx: <title>` task sections from `ralph/PRD.md`."""
    tasks: list[dict[str, str]] = []
    current: dict[str, str] | None = None
    for raw_line in prd_text.splitlines():
        line = raw_line.strip()
        m_head = TASK_HEADING_RE.match(line)
        if m_head:
            if current is not None:
                tasks.append(current)
            current = {
                "id": m_head.group(1),
                "title": m_head.group(2),
                "milestone": "",
                "layer": "",
                "verify_cmd": "",
                "gate_d": "",
            }
            continue
        if current is None:
            continue
        m_ms = MILESTONE_LINE_RE.match(line)
        if m_ms:
            current["milestone"] = m_ms.group(1)
            continue
        m_ly = LAYER_LINE_RE.match(line)
        if m_ly:
            current["layer"] = m_ly.group(1)
            continue
        m_vf = VERIFY_LINE_RE.match(line)
        if m_vf:
            current["verify_cmd"] = m_vf.group(1)
            continue
        m_gd = GATE_D_LINE_RE.match(line)
        if m_gd:
            current["gate_d"] = m_gd.group(1)
            continue
    if current is not None:
        tasks.append(current)
    return tasks


def parse_progress_log(progress_text: str) -> tuple[list[str], list[str]]:
    """Return `(non_empty_entries, ordered_unique_done_task_ids)`."""
    entries = [ln for ln in progress_text.splitlines() if ln.strip()]
    completed: list[str] = []
    seen: set[str] = set()
    for entry in entries:
        for tid in DONE_TOKEN_RE.findall(entry):
            if tid not in seen:
                seen.add(tid)
                completed.append(tid)
    return entries, completed


def _assert_no_symlinks_tree(path: Path) -> None:
    """Pre-scan a file or directory tree for symlinks before creating or writing anything."""
    if path.is_symlink():
        raise ValueError(f"symlink rejected during bootstrap copy: {path}")
    if not path.exists():
        return
    if path.is_dir():
        def _on_walk_error(exc: OSError) -> None:
            raise OSError(f"unreadable directory during symlink scan: {exc}") from exc

        for dirpath, dirnames, filenames in os.walk(path, followlinks=False, onerror=_on_walk_error):
            dp = Path(dirpath)
            for dname in sorted(dirnames):
                cand = dp / dname
                if cand.is_symlink():
                    raise ValueError(f"symlink rejected during bootstrap copy: {cand}")
            for fname in sorted(filenames):
                cand = dp / fname
                if cand.is_symlink():
                    raise ValueError(f"symlink rejected during bootstrap copy: {cand}")


def _copy_tree_hard_no_symlinks(src: Path, dst: Path) -> None:
    """Hard-copy a directory tree (`symlinks=False`), refusing any symlink inside `src` or at `dst`."""
    if src.is_symlink():
        raise ValueError(f"symlink rejected during bootstrap copy: {src}")
    if dst.is_symlink():
        raise ValueError(f"symlink rejected at destination during bootstrap copy: {dst}")
    if src.is_file():
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst, follow_symlinks=False)
        return
    dst.mkdir(parents=True, exist_ok=True)
    for child in sorted(src.iterdir()):
        if child.is_symlink():
            raise ValueError(f"symlink rejected during bootstrap copy: {child}")
        target = dst / child.name
        if target.is_symlink():
            raise ValueError(f"symlink rejected at destination during bootstrap copy: {target}")
        if child.is_dir():
            _copy_tree_hard_no_symlinks(child, target)
        elif child.is_file():
            shutil.copy2(child, target, follow_symlinks=False)


def _assert_no_type_collisions(src: Path, dst: Path) -> None:
    """Recursively verify that no existing path in `dst` collides in type or write permissions with `src`."""
    if dst.is_symlink():
        raise ValueError(f"symlink rejected at destination during bootstrap pre-check: {dst}")
    if not dst.exists():
        return
    if src.is_file():
        if not dst.is_file():
            raise OSError(f"out_root collision: expected file, found non-file at {dst}")
        if not os.access(dst, os.W_OK):
            raise PermissionError(f"Destination file is not writable: {dst}")
        return
    if src.is_dir():
        if not dst.is_dir():
            raise OSError(f"out_root collision: expected directory, found non-directory at {dst}")
        if not os.access(dst, os.W_OK | os.X_OK):
            raise PermissionError(f"Destination directory is not writable: {dst}")
        for child in sorted(src.iterdir()):
            _assert_no_type_collisions(child, dst / child.name)


_BOOTSTRAP_REQUIRED_FILES = ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "PATH_CONTRACT.json")
_BOOTSTRAP_DIR_NAMES = ("ralph", "_bmad", "_bmad-output")


def _validate_out_root_disjoint(source_root: Path, out_root: Path) -> str | None:
    """Verify `--out-root` does not overlap `--root` or any bootstrap destination."""
    resolved_src = source_root.resolve()
    resolved_out = out_root.resolve()
    if resolved_out == resolved_src:
        return None
    if resolved_out.is_relative_to(resolved_src):
        return (
            f"record_step: --out-root must not be inside --root "
            f"(would mutate source or self-copy): {out_root}"
        )
    for dirname in _BOOTSTRAP_DIR_NAMES:
        src_d = resolved_src / dirname
        dst_d = resolved_out / dirname
        if dst_d == resolved_src or resolved_src.is_relative_to(dst_d) or dst_d.is_relative_to(src_d):
            return f"record_step: --out-root destination '{dirname}' overlaps --root: {out_root}"
    for fname in _BOOTSTRAP_REQUIRED_FILES:
        dst_f = resolved_out / fname
        if dst_f == resolved_src or resolved_src.is_relative_to(dst_f):
            return f"record_step: --out-root destination '{fname}' overlaps --root: {out_root}"
    return None


def _bootstrap_out_root(source_root: Path, out_root: Path) -> None:
    """Copy governance files from `source_root` into isolated `out_root` with zero symlinks."""
    overlap_err = _validate_out_root_disjoint(source_root, out_root)
    if overlap_err is not None:
        raise ValueError(overlap_err)
    if source_root.resolve() == out_root.resolve():
        raise ValueError(f"record_step: --out-root must be distinct from --root during bootstrap: {out_root}")

    required_files = _BOOTSTRAP_REQUIRED_FILES
    dir_names = _BOOTSTRAP_DIR_NAMES

    # Pre-scan EVERY file and directory to be copied BEFORE creating out_root or writing a byte
    for fname in required_files:
        src_f = source_root / fname
        if src_f.is_symlink():
            raise ValueError(f"symlink rejected in source root: {fname}")
    for dirname in dir_names:
        _assert_no_symlinks_tree(source_root / dirname)

    if out_root.is_symlink():
        raise ValueError(f"out_root must not be a symlink: {out_root}")
    if out_root.exists():
        if not out_root.is_dir():
            raise OSError(f"out_root exists and is not a directory: {out_root}")
        if not os.access(out_root, os.W_OK | os.X_OK):
            raise PermissionError(f"out_root directory is not writable: {out_root}")
        _assert_no_symlinks_tree(out_root)
        for fname in required_files:
            src_f = source_root / fname
            if src_f.is_file():
                _assert_no_type_collisions(src_f, out_root / fname)
        for dirname in dir_names:
            src_d = source_root / dirname
            if src_d.exists():
                _assert_no_type_collisions(src_d, out_root / dirname)
    else:
        anc = out_root.parent
        while not anc.exists() and anc.parent != anc:
            anc = anc.parent
        if not anc.exists() or not anc.is_dir() or not os.access(anc, os.W_OK | os.X_OK):
            raise PermissionError(f"out_root parent directory is not writable: {anc}")

    first_created: Path | None = None
    if not out_root.exists():
        cur = out_root
        while not cur.exists() and cur.parent != cur:
            first_created = cur
            cur = cur.parent

    try:
        out_root.mkdir(parents=True, exist_ok=True)
        for fname in required_files:
            src_f = source_root / fname
            if src_f.is_file():
                shutil.copy2(src_f, out_root / fname, follow_symlinks=False)

        for dirname in dir_names:
            src_d = source_root / dirname
            if src_d.exists():
                _copy_tree_hard_no_symlinks(src_d, out_root / dirname)
    except Exception:
        if first_created is not None and first_created.exists():
            shutil.rmtree(first_created, ignore_errors=True)
        raise


def _validate_layer_ordering(
    layers: list[dict[str, Any]],
    layer_id: str,
) -> tuple[bool, int | None, str | None]:
    """Validate `--layer` against existing `layers` for interior overwrite or non-sequential prefix."""
    existing_idx: int | None = None
    for idx, layer in enumerate(layers):
        if layer["id"] == layer_id:
            existing_idx = idx
            break

    if existing_idx is not None:
        if existing_idx < len(layers) - 1:
            return (
                False,
                existing_idx,
                f"record_step: refusing to overwrite interior layer '{layer_id}' "
                f"(order {existing_idx} < tip {len(layers) - 1})",
            )
        return False, existing_idx, None

    expected_prefix = len(layers)
    actual_prefix = int(layer_id[:2])
    if actual_prefix != expected_prefix:
        return (
            True,
            None,
            f"record_step: non-sequential layer prefix in '{layer_id}' "
            f"(expected prefix {expected_prefix:02d}_*, got {actual_prefix:02d}_*)",
        )
    return True, None, None


def _read_prd_and_progress(root: Path) -> tuple[list[dict[str, str]], list[str], list[str], list[str]]:
    """Safely read PRD tasks and progress log from `root`, returning `(tasks, entries, completed, errs)`."""
    errs: list[str] = []
    tasks: list[dict[str, str]] = []
    entries: list[str] = []
    completed: list[str] = []

    contract_text, c_err = verify_order._read_safe_text(root, "PATH_CONTRACT.json", "path_contract")
    prd_rel = "ralph/PRD.md"
    prog_rel = "ralph/progress.txt"
    if c_err is None and contract_text is not None:
        try:
            contract = verify_order.load_json_strict(contract_text)
            if isinstance(contract, dict):
                if isinstance(contract.get("prd_path"), str):
                    prd_rel = contract["prd_path"]
                if isinstance(contract.get("progress_path"), str):
                    prog_rel = contract["progress_path"]
        except ValueError:
            pass

    prd_text, p_err = verify_order._read_safe_text(root, prd_rel, "ralph_loop.prd")
    if p_err is None and prd_text is not None:
        tasks = parse_prd_tasks(prd_text)
        if not tasks:
            errs.append(f"{prd_rel}: no structured '## Txx:' tasks found")

    prog_text, g_err = verify_order._read_safe_text(root, prog_rel, "ralph_loop.progress")
    if g_err is None and prog_text is not None:
        entries, completed = parse_progress_log(prog_text)

    return tasks, entries, completed, errs


def _build_base_report(
    root: Path,
    mode: str,
    include_bmad: bool = False,
) -> dict[str, Any]:
    raw_root = str(root)
    if "\x00" in raw_root:
        return {
            "status": "FAIL",
            "ok": False,
            "mode": mode,
            "root": raw_root,
            "prd_task_count": 0,
            "completed_tasks": [],
            "pending_tasks": [],
            "next_task": None,
            "progress_entry_count": 0,
            "layer_count": 0,
            "hash_chain_valid": False,
            "prd_integrity_valid": False,
            "gate_d_invariant_ok": False,
            "bmad_ok": False if include_bmad else None,
            "gate_d": {
                "status": "DRAFT_ONLY_AWAITING_APPROVAL",
                "send_executed": False,
            },
            "errors": [f"root: invalid repository root {raw_root!r}: embedded NUL byte in path"],
        }

    try:
        resolved_root = root.resolve()
    except (ValueError, RuntimeError, OSError) as exc:
        return {
            "status": "FAIL",
            "ok": False,
            "mode": mode,
            "root": raw_root,
            "prd_task_count": 0,
            "completed_tasks": [],
            "pending_tasks": [],
            "next_task": None,
            "progress_entry_count": 0,
            "layer_count": 0,
            "hash_chain_valid": False,
            "prd_integrity_valid": False,
            "gate_d_invariant_ok": False,
            "bmad_ok": False if include_bmad else None,
            "gate_d": {
                "status": "DRAFT_ONLY_AWAITING_APPROVAL",
                "send_executed": False,
            },
            "errors": [f"root: invalid repository root {raw_root!r}: {exc}"],
        }

    order_res = verify_order.verify(resolved_root)
    all_errors: list[str] = list(order_res["errors"])

    bmad_ok: bool | None = None
    bmad_res: dict[str, Any] | None = None
    if include_bmad:
        bmad_res = verify_bmad.verify(resolved_root)
        bmad_ok = bmad_res["status"] == "PASS"
        if not bmad_ok:
            for berr in bmad_res["errors"]:
                all_errors.append(f"bmad: {berr}")

    tasks, entries, completed, parse_errs = _read_prd_and_progress(resolved_root)
    all_errors.extend(parse_errs)

    completed_set = set(completed)
    pending_tasks = [t for t in tasks if t["id"] not in completed_set]
    next_task = pending_tasks[0] if pending_tasks else None

    ok = len(all_errors) == 0
    report: dict[str, Any] = {
        "status": "PASS" if ok else "FAIL",
        "ok": ok,
        "mode": mode,
        "root": str(resolved_root),
        "prd_task_count": len(tasks),
        "completed_tasks": completed,
        "pending_tasks": [t["id"] for t in pending_tasks],
        "next_task": next_task,
        "progress_entry_count": len(entries),
        "layer_count": order_res["layer_count"],
        "layers_verified": order_res["layers_verified"],
        "final_hash": order_res["final_hash"],
        "prd_sha256": order_res["prd_sha256"],
        "hash_chain_valid": order_res["hash_chain_ok"],
        "prd_integrity_valid": order_res["prd_integrity_ok"],
        "gate_d_invariant_ok": order_res["gate_d_ok"],
        "gate_d": {
            "status": "DRAFT_ONLY_AWAITING_APPROVAL",
            "send_executed": False,
        },
        "errors": all_errors,
    }
    if include_bmad and bmad_res is not None:
        report["bmad_ok"] = bmad_ok
        report["bmad_status"] = bmad_res["status"]
        report["bmad_traceability_ok"] = bmad_res["traceability_ok"]
    return report


def _is_valid_single_line(val: Any) -> bool:
    """Return True iff `val` is a non-empty single-line string without NUL or Unicode/ASCII line breaks."""
    return isinstance(val, str) and bool(val.strip()) and "\x00" not in val and val.splitlines() == [val]


def _validate_out_root_ancestors(out_root: Path) -> str | None:
    """Walk every component of `out_root` before `.resolve()` and reject missing-then-'..', dangling/non-dir symlinks, or symlink target."""
    try:
        out_abs = out_root if out_root.is_absolute() else (Path.cwd() / out_root)
        cur = Path(out_abs.anchor) if out_abs.anchor else Path(".")
        all_parts = list(out_abs.parts[1:] if out_abs.anchor else out_abs.parts)
        while len(all_parts) > 1 and all_parts[-1] == ".":
            all_parts.pop()

        if not all_parts:
            lst = os.lstat(cur)
            if stat.S_ISLNK(lst.st_mode):
                return f"record_step: --out-root must not be a symlink: {out_root}"
            if not stat.S_ISDIR(lst.st_mode):
                return f"record_step: --out-root exists as a non-directory: {out_root}"
            return None

        seen_missing = False
        last_idx = len(all_parts) - 1
        for idx, part in enumerate(all_parts):
            if part == ".":
                continue
            if part == "..":
                if seen_missing:
                    return (
                        f"record_step: --out-root contains '..' after non-existent path component: "
                        f"{out_root}"
                    )
                cur = Path(os.path.realpath(cur)).parent
                if idx == last_idx:
                    lst = os.lstat(cur)
                    if stat.S_ISLNK(lst.st_mode):
                        return f"record_step: --out-root must not be a symlink: {out_root}"
                    if not stat.S_ISDIR(lst.st_mode):
                        return f"record_step: --out-root exists as a non-directory: {out_root}"
                continue

            if seen_missing:
                continue

            cur = cur / part
            try:
                lst = os.lstat(cur)
            except FileNotFoundError:
                seen_missing = True
                continue

            if idx == last_idx:
                if stat.S_ISLNK(lst.st_mode):
                    return f"record_step: --out-root must not be a symlink: {out_root}"
                if not stat.S_ISDIR(lst.st_mode):
                    return f"record_step: --out-root exists as a non-directory: {out_root}"
            else:
                if stat.S_ISLNK(lst.st_mode):
                    try:
                        st = os.stat(cur)
                    except OSError as exc:
                        return (
                            f"record_step: --out-root ancestor is a dangling or inaccessible symlink: "
                            f"{cur} ({exc})"
                        )
                    if not stat.S_ISDIR(st.st_mode):
                        return (
                            f"record_step: --out-root ancestor symlink does not point to a directory: "
                            f"{cur}"
                        )
                    cur = Path(os.path.realpath(cur))
                elif not stat.S_ISDIR(lst.st_mode):
                    return f"record_step: --out-root ancestor exists as a non-directory: {cur}"

        return None
    except OSError as exc:
        return f"record_step: unable to inspect --out-root ancestors ({exc})"


def record_step(
    source_root: Path,
    layer_id: str,
    summary: str,
    task_id: str | None = None,
    title: str | None = None,
    mode_tag: str = "A1",
    out_root: Path | None = None,
) -> dict[str, Any]:
    """Fail-closed hash-chained layer recorder with append-only progress log."""
    errors: list[str] = []

    # 1. Validate inputs strictly before touching anything
    if not isinstance(layer_id, str) or not verify_order.LAYER_ID_RE.fullmatch(layer_id):
        errors.append(
            f"record_step: invalid --layer {layer_id!r} (must match ^[0-9]{{2}}_[a-z0-9]+(?:_[a-z0-9]+)*$)"
        )
    if not _is_valid_single_line(summary):
        errors.append(
            "record_step: --summary must be a non-empty single-line string without line-break characters or NUL bytes"
        )
    if task_id is not None and (not isinstance(task_id, str) or not TASK_ID_RE.fullmatch(task_id)):
        errors.append(f"record_step: invalid --task {task_id!r} (expected format Txx)")
    if title is not None and not _is_valid_single_line(title):
        errors.append(
            "record_step: --title must be a non-empty single-line string without line-break characters or NUL bytes"
        )
    if not _is_valid_single_line(mode_tag):
        errors.append(
            f"record_step: invalid --mode {mode_tag!r} "
            "(must be a non-empty single-line string without line-break characters or NUL bytes)"
        )

    if "\x00" in str(source_root):
        errors.append("record_step: embedded NUL byte in --root")
    if out_root is not None:
        if "\x00" in str(out_root):
            errors.append("record_step: embedded NUL byte in --out-root")
        else:
            try:
                is_out_symlink = out_root.is_symlink()
            except OSError as exc:
                errors.append(f"record_step: invalid --out-root ({exc})")
            else:
                if is_out_symlink:
                    errors.append(f"record_step: --out-root must not be a symlink: {out_root}")

    if errors:
        return {
            "status": "FAIL",
            "ok": False,
            "mode": "record-step",
            "root": str(source_root),
            "target_root": str(out_root or source_root),
            "recorded": False,
            "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
            "errors": errors,
        }

    try:
        resolved_source = source_root.resolve()
    except (ValueError, RuntimeError, OSError) as exc:
        return {
            "status": "FAIL",
            "ok": False,
            "mode": "record-step",
            "root": str(source_root),
            "target_root": str(out_root or source_root),
            "recorded": False,
            "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
            "errors": [f"record_step: invalid --root ({exc})"],
        }

    # 2. Pre-write integrity verification on source_root (ZERO writes on failure)
    source_check = verify_order.verify(resolved_source)
    if source_check["status"] != "PASS":
        return {
            "status": "FAIL",
            "ok": False,
            "mode": "record-step",
            "root": str(resolved_source),
            "target_root": str(out_root or resolved_source),
            "recorded": False,
            "hash_chain_valid": source_check["hash_chain_ok"],
            "prd_integrity_valid": source_check["prd_integrity_ok"],
            "gate_d_invariant_ok": source_check["gate_d_ok"],
            "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
            "errors": ["record_step: pre-write source verification failed (zero writes performed)"]
            + source_check["errors"],
        }

    # Validate --task exists in PRD.md before any bootstrap or write
    src_tasks, _, _, _ = _read_prd_and_progress(resolved_source)
    known_task_ids = {t["id"] for t in src_tasks}
    if task_id is not None and task_id not in known_task_ids:
        return {
            "status": "FAIL",
            "ok": False,
            "mode": "record-step",
            "root": str(resolved_source),
            "target_root": str(out_root or resolved_source),
            "recorded": False,
            "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
            "errors": [f"record_step: unknown --task {task_id!r} not defined in ralph/PRD.md"],
        }

    # 3. Resolve target_root (--out-root or --root)
    if out_root is None:
        target_root = resolved_source
    else:
        anc_err = _validate_out_root_ancestors(out_root)
        if anc_err is not None:
            return {
                "status": "FAIL",
                "ok": False,
                "mode": "record-step",
                "root": str(resolved_source),
                "target_root": str(out_root),
                "recorded": False,
                "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
                "errors": [anc_err],
            }
        try:
            target_root = out_root.resolve()
        except (ValueError, RuntimeError, OSError) as exc:
            return {
                "status": "FAIL",
                "ok": False,
                "mode": "record-step",
                "root": str(resolved_source),
                "target_root": str(out_root),
                "recorded": False,
                "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
                "errors": [f"record_step: invalid --out-root ({exc})"],
            }

        if target_root != resolved_source:
            overlap_err = _validate_out_root_disjoint(resolved_source, target_root)
            if overlap_err is not None:
                return {
                    "status": "FAIL",
                    "ok": False,
                    "mode": "record-step",
                    "root": str(resolved_source),
                    "target_root": str(target_root),
                    "recorded": False,
                    "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
                    "errors": [overlap_err],
                }
            target_contract_path = target_root / "PATH_CONTRACT.json"
            try:
                if target_contract_path.is_symlink():
                    return {
                        "status": "FAIL",
                        "ok": False,
                        "mode": "record-step",
                        "root": str(resolved_source),
                        "target_root": str(target_root),
                        "recorded": False,
                        "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
                        "errors": [
                            f"record_step: symlink rejected at {target_contract_path} (zero writes performed)"
                        ],
                    }
                target_has_contract = target_contract_path.exists()
            except OSError as exc:
                return {
                    "status": "FAIL",
                    "ok": False,
                    "mode": "record-step",
                    "root": str(resolved_source),
                    "target_root": str(target_root),
                    "recorded": False,
                    "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
                    "errors": [f"record_step: cannot access --out-root ({exc})"],
                }
            if not target_has_contract:
                # Validate --layer ordering against source PATH_CONTRACT.json BEFORE bootstrapping out_root
                try:
                    src_contract = verify_order.load_json_strict(
                        (resolved_source / "PATH_CONTRACT.json").read_text(encoding="utf-8")
                    )
                except (OSError, UnicodeDecodeError, ValueError) as exc:
                    return {
                        "status": "FAIL",
                        "ok": False,
                        "mode": "record-step",
                        "root": str(resolved_source),
                        "target_root": str(target_root),
                        "recorded": False,
                        "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
                        "errors": [f"record_step: failed to read source PATH_CONTRACT.json ({exc})"],
                    }
                _, _, pre_order_err = _validate_layer_ordering(src_contract["layers"], layer_id)
                if pre_order_err is not None:
                    return {
                        "status": "FAIL",
                        "ok": False,
                        "mode": "record-step",
                        "root": str(resolved_source),
                        "target_root": str(target_root),
                        "recorded": False,
                        "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
                        "errors": [pre_order_err],
                    }
                try:
                    _bootstrap_out_root(resolved_source, target_root)
                except (OSError, ValueError) as exc:
                    return {
                        "status": "FAIL",
                        "ok": False,
                        "mode": "record-step",
                        "root": str(resolved_source),
                        "target_root": str(target_root),
                        "recorded": False,
                        "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
                        "errors": [f"record_step: failed to bootstrap --out-root ({exc})"],
                    }

    # Always verify target_root BEFORE any write (catches tampered pre-existing out_root)
    target_check = verify_order.verify(target_root)
    if target_check["status"] != "PASS":
        return {
            "status": "FAIL",
            "ok": False,
            "mode": "record-step",
            "root": str(resolved_source),
            "target_root": str(target_root),
            "recorded": False,
            "hash_chain_valid": target_check["hash_chain_ok"],
            "prd_integrity_valid": target_check["prd_integrity_ok"],
            "gate_d_invariant_ok": target_check["gate_d_ok"],
            "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
            "errors": ["record_step: pre-write target verification failed (zero writes performed)"]
            + target_check["errors"],
        }

    # 4. Inspect PATH_CONTRACT.json layers and enforce strict ordering rules
    contract_file = target_root / "PATH_CONTRACT.json"
    contract = verify_order.load_json_strict(contract_file.read_text(encoding="utf-8"))
    layers: list[dict[str, Any]] = contract["layers"]
    is_new_layer, existing_idx, order_err = _validate_layer_ordering(layers, layer_id)
    if order_err is not None:
        return {
            "status": "FAIL",
            "ok": False,
            "mode": "record-step",
            "root": str(resolved_source),
            "target_root": str(target_root),
            "recorded": False,
            "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
            "errors": [order_err],
        }

    if not is_new_layer:
        assert existing_idx is not None
        order_idx = existing_idx
        if order_idx == 0:
            prev_hash = contract["genesis_hash"]
        else:
            prev_hash = target_check["chain"][order_idx - 1]["chain_hash"]
    else:
        order_idx = len(layers)
        prev_hash = target_check["final_hash"] or contract["genesis_hash"]

    # 5. Prepare deterministic layer files (NEVER touching PRD.md or PRD.sha256)
    now_utc = datetime.datetime.now(datetime.timezone.utc)
    recorded_at = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    progress_ts = now_utc.strftime("%Y-%m-%d %H:%M")

    layer_rel_dir = f"ralph/layers/{layer_id}"
    context_rel = f"{layer_rel_dir}/CONTEXT.md"
    output_rel = f"{layer_rel_dir}/out/output.json"
    check_rel = f"{layer_rel_dir}/out/check.md"

    layers_root_dir = target_root / "ralph/layers"
    layer_dir = target_root / layer_rel_dir
    out_dir = layer_dir / "out"
    context_file = target_root / context_rel
    output_file = target_root / output_rel
    check_file = target_root / check_rel
    progress_file = target_root / contract["progress_path"]

    def _fail_record(err_msg: str) -> dict[str, Any]:
        return {
            "status": "FAIL",
            "ok": False,
            "mode": "record-step",
            "root": str(resolved_source),
            "target_root": str(target_root),
            "recorded": False,
            "hash_chain_valid": target_check["hash_chain_ok"],
            "prd_integrity_valid": target_check["prd_integrity_ok"],
            "gate_d_invariant_ok": target_check["gate_d_ok"],
            "gate_d": {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": False},
            "errors": [err_msg],
        }

    # Preflight all planned directories, files, symlinks, and writability BEFORE mutating a single byte
    try:
        for planned_dir in (layers_root_dir, layer_dir, out_dir):
            if planned_dir.is_symlink():
                return _fail_record(f"record_step: symlink forbidden at planned directory {planned_dir}")
            if planned_dir.exists() and not planned_dir.is_dir():
                return _fail_record(
                    f"record_step: planned directory collides with non-directory {planned_dir}"
                )
        for planned_file in (context_file, output_file, check_file, contract_file, progress_file):
            if planned_file.is_symlink():
                return _fail_record(f"record_step: symlink forbidden at planned file {planned_file}")
            if planned_file.exists() and not planned_file.is_file():
                return _fail_record(
                    f"record_step: planned file collides with non-file {planned_file}"
                )
        if context_file.exists():
            ctx_text, ctx_err = verify_order._read_safe_text(
                target_root, context_rel, f"layer[{layer_id}].contract"
            )
            if ctx_err is not None or not (ctx_text or "").strip():
                return _fail_record(
                    f"record_step: pre-existing {context_rel} is invalid or empty "
                    f"({ctx_err or 'empty file'}) (zero writes performed)"
                )
        if is_new_layer and contract_file.exists() and not os.access(contract_file, os.W_OK):
            return _fail_record(f"record_step: PATH_CONTRACT.json is not writable: {contract_file}")
        if progress_file.exists():
            if not os.access(progress_file, os.W_OK):
                return _fail_record(f"record_step: progress file is not writable: {progress_file}")
        elif not os.access(progress_file.parent, os.W_OK):
            return _fail_record(f"record_step: progress directory is not writable: {progress_file.parent}")
        for check_dir in (layers_root_dir, layer_dir, out_dir):
            if check_dir.exists() and not os.access(check_dir, os.W_OK | os.X_OK):
                return _fail_record(f"record_step: planned directory is not writable: {check_dir}")
        for check_f in (output_file, check_file):
            if check_f.exists() and not os.access(check_f, os.W_OK):
                return _fail_record(f"record_step: planned file is not writable: {check_f}")
        original_contract_bytes = contract_file.read_bytes()
    except OSError as exc:
        return _fail_record(f"record_step: preflight failed ({exc})")

    layer_title = title.strip() if isinstance(title, str) and title.strip() else layer_id.replace("_", " ").title()
    contract_mutated = False
    try:
        out_dir.mkdir(parents=True, exist_ok=True)

        if not context_file.exists():
            context_body = (
                f"# {layer_id} — {layer_title}\n\n"
                f"## Job\n{summary.strip()}\n\n"
                f"## Inputs\n- `PATH_CONTRACT.json`\n- Previous layer hash: `{prev_hash}`\n\n"
                f"## Outputs\n- `{output_rel}`\n- `{check_rel}`\n\n"
                f"## Check\n`PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_order.py --json`\n\n"
                f"## Human Gate\nGate-D drafts-only invariant (`gate_d.send_executed = false`, "
                f"`DRAFT_ONLY_AWAITING_APPROVAL`).\n"
            )
            context_file.write_text(context_body, encoding="utf-8")

        output_body: dict[str, Any] = {
            "gate_d": {
                "send_executed": False,
                "status": "DRAFT_ONLY_AWAITING_APPROVAL",
            },
            "layer": layer_id,
            "mode": mode_tag.strip(),
            "order": order_idx,
            "prev_hash": prev_hash,
            "recorded_at": recorded_at,
            "status": "PASS",
            "summary": summary.strip(),
        }
        if task_id is not None:
            output_body["task"] = task_id

        payload_hash = verify_order.compute_payload_hash(output_body)
        output_body["payload_hash"] = payload_hash
        chain_hash = verify_order.compute_chain_hash(output_body)

        output_file.write_text(json.dumps(output_body, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        check_body = (
            f"pass\n"
            f"# {layer_id} Check\n"
            f"- order: {order_idx}\n"
            f"- payload_hash: `{payload_hash[:16]}`\n"
            f"- chain_hash: `{chain_hash[:16]}`\n"
            f"- prev_hash: `{prev_hash[:16]}`\n"
            f"- send_executed: false\n"
        )
        check_file.write_text(check_body, encoding="utf-8")

        if is_new_layer:
            layers.append(
                {
                    "order": order_idx,
                    "id": layer_id,
                    "title": layer_title,
                    "mode": mode_tag.strip(),
                    "job": summary.strip(),
                    "contract": context_rel,
                    "output": output_rel,
                    "check": check_rel,
                }
            )
            contract_file.write_text(json.dumps(contract, indent=2) + "\n", encoding="utf-8")
            contract_mutated = True

        # Strictly append ONE timestamped line to ralph/progress.txt (never truncate!)
        task_prefix = f"[DONE:{task_id}] " if task_id is not None else ""
        new_line = f"[{progress_ts}] [LAYER:{layer_id}] {task_prefix}{summary.strip()}\n"
        existing_raw = progress_file.read_bytes() if progress_file.exists() else b""
        needs_leading_nl = bool(existing_raw) and not existing_raw.endswith(b"\n")
        with progress_file.open("a", encoding="utf-8") as fh:
            if needs_leading_nl:
                fh.write("\n")
            fh.write(new_line)
    except OSError as exc:
        if contract_mutated:
            try:
                contract_file.write_bytes(original_contract_bytes)
            except OSError:
                pass
        return _fail_record(f"record_step: write failed ({exc})")

    # 6. Post-write self-check
    post_check = verify_order.verify(target_root)
    ok = post_check["status"] == "PASS"
    return {
        "status": "PASS" if ok else "FAIL",
        "ok": ok,
        "mode": "record-step",
        "root": str(resolved_source),
        "target_root": str(target_root),
        "recorded": ok,
        "layer": layer_id,
        "order": order_idx,
        "prev_hash": prev_hash,
        "payload_hash": payload_hash,
        "chain_hash": chain_hash,
        "layer_count": post_check["layer_count"],
        "hash_chain_valid": post_check["hash_chain_ok"],
        "prd_integrity_valid": post_check["prd_integrity_ok"],
        "gate_d_invariant_ok": post_check["gate_d_ok"],
        "gate_d": {
            "status": "DRAFT_ONLY_AWAITING_APPROVAL",
            "send_executed": False,
        },
        "errors": post_check["errors"],
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ralph Loop Pro queue manager and combined verifier.")
    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--status", action="store_true", help="Report PRD task and hash-chain status")
    mode_group.add_argument("--next", action="store_true", help="Report next pending PRD task")
    mode_group.add_argument(
        "--verify",
        action="store_true",
        help="Verify BOTH Ralph Loop Pro (verify_order.py) AND BMAD Estate (verify_bmad.py)",
    )
    mode_group.add_argument("--record-step", action="store_true", help="Record a new hash-chained layer step")

    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parent.parent,
        help="Source repository root directory",
    )
    parser.add_argument("--out-root", type=Path, default=None, help="Isolated output root for --record-step")
    parser.add_argument("--layer", type=str, default=None, help="Layer ID (e.g. 03_grokobot_runtime)")
    parser.add_argument("--summary", type=str, default=None, help="Single-line summary for --record-step")
    parser.add_argument("--task", type=str, default=None, help="Optional PRD task ID (e.g. T02)")
    parser.add_argument("--title", type=str, default=None, help="Optional human title for new layer")
    parser.add_argument("--mode", type=str, default="A1", help="Layer mode tag (default: A1)")
    parser.add_argument("--json", action="store_true", help="Emit JSON result to stdout")

    args = parser.parse_args(argv)

    if args.status:
        result = _build_base_report(args.root, mode="status", include_bmad=False)
    elif args.next:
        result = _build_base_report(args.root, mode="next", include_bmad=False)
    elif args.verify:
        result = _build_base_report(args.root, mode="verify", include_bmad=True)
    else:
        result = record_step(
            source_root=args.root,
            layer_id=args.layer or "",
            summary=args.summary or "",
            task_id=args.task,
            title=args.title,
            mode_tag=args.mode,
            out_root=args.out_root,
        )

    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"Ralph Loop Pro ({result['mode']}): {result['status']} [{result.get('target_root', result['root'])}]")
        if args.next and result.get("next_task"):
            nt = result["next_task"]
            print(f"  Next task: {nt['id']} — {nt['title']} (layer: {nt['layer']})")
        elif args.status or args.verify:
            print(
                f"  Tasks: {len(result.get('completed_tasks', []))}/{result.get('prd_task_count', 0)} complete, "
                f"layers: {result.get('layer_count', 0)}, "
                f"hash_chain_valid={result.get('hash_chain_valid')}, "
                f"gate_d_invariant_ok={result.get('gate_d_invariant_ok')}"
            )
            if args.verify:
                print(f"  BMAD Estate: {result.get('bmad_status')} (traceability_ok={result.get('bmad_traceability_ok')})")
        elif args.record_step and result.get("recorded"):
            print(
                f"  Recorded layer {result['layer']} (order={result['order']}, "
                f"payload_hash={result['payload_hash'][:16]}..., "
                f"chain_hash={result['chain_hash'][:16]}...)"
            )
        for err in result.get("errors", []):
            print(f"  ERROR: {err}", file=sys.stderr)

    return 0 if result["status"] == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())

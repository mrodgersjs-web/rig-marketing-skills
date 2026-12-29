#!/usr/bin/env python3
"""Unified multi-harness installer, verifier, and uninstaller for rig-marketing-skills.

Pure Python 3.12 stdlib only (no PyYAML, no third-party dependencies).
Targets:
  - antigravity: ~/.gemini/config/skills/ (+ ~/.gemini/antigravity/skills/ if parent exists)
  - aside:       $ASIDE_SKILLS_DIR or ~/.aside/u/*/skills (or skills/user) or ~/.aside/u/default/skills
                 (STRICT hard-copy only, ZERO symlinks permitted anywhere in tree)
  - claude-code: ~/.claude/skills/ + ~/.claude/commands/
  - agentsroom:  ~/.agentsroom/libraries/rig-marketing-skills.json
  - cloud-room:  expands to BOTH claude-code AND agentsroom
  - codex:       ~/.codex/skills/ + ~/.agents/skills/ + ~/.codex/agents/*.toml
                 + ~/.codex/commands/*.md + managed block in ~/.codex/AGENTS.md
  - all:         antigravity + aside + claude-code + agentsroom + codex

Modes:
  - slim (default for --dry-run/--apply): installs grokobot-marketing router skill
    (SKILL.md + run.py) + generated routing-metadata.json (25 skills, 14 products,
    16 verticals / 48 packages, 7 bots) + harness-native adapter assets.
  - full: installs all 25 skills (skills/<slug>/**) + routing-metadata.json +
    harness-native adapter assets via strict hard copy (symlinks=False).
"""

from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import shutil
import sys
import tomllib
from pathlib import Path
from typing import Any

# Sibling import for strict stdlib SKILL.md frontmatter parser
_SCRIPTS_DIR = Path(__file__).resolve().parent
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from validate_registry import FrontmatterError, parse_frontmatter  # noqa: E402

SCHEMA_VERSION = "1.0.0"
PACK_NAME = "rig-marketing-skills"
PACK_VERSION = "1.0.0"
LEDGER_FILENAME = ".rig-marketing-skills-ledger.json"

MANAGED_START = "<!-- RIG-MARKETING-SKILLS:START -->"
MANAGED_END = "<!-- RIG-MARKETING-SKILLS:END -->"

ALL_CONCRETE_TARGETS = ("antigravity", "aside", "claude-code", "agentsroom", "codex")
TARGET_CHOICES = ("antigravity", "aside", "claude-code", "agentsroom", "cloud-room", "codex", "all")
MODE_CHOICES = ("slim", "full")

ROUTING_META_REL = "grokobot-marketing/routing-metadata.json"
ASIDE_ROUTINE_REL = "grokobot-marketing/ROUTINE.md"
ASIDE_MANIFEST_REL = "grokobot-marketing/aside-manifest.json"


class InstallerError(Exception):
    """Raised on validation, path safety, or harness errors."""


class _SilentArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that raises InstallerError instead of printing to stderr."""

    def error(self, message: str) -> None:  # pragma: no cover - tested via CLI
        raise InstallerError(message)


def _utc_now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    if path.is_symlink():
        raise InstallerError(f"Refusing to hash symlink: {path}")
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _reject_nul(value: str, label: str) -> None:
    if "\x00" in value:
        raise InstallerError(f"{label} contains forbidden NUL byte")


def _load_json_strict(path: Path) -> Any:
    if path.is_symlink():
        raise InstallerError(f"Refusing to read symlinked JSON file: {path}")
    if not path.is_file():
        raise InstallerError(f"Required JSON file missing: {path}")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise InstallerError(f"Failed reading {path}: {exc}") from exc

    def _reject_constants(tok: str) -> Any:
        raise ValueError(f"Invalid JSON constant: {tok}")

    try:
        return json.loads(text, parse_constant=_reject_constants)
    except ValueError as exc:
        raise InstallerError(f"Invalid JSON in {path}: {exc}") from exc


def _dump_json_strict(obj: Any) -> str:
    return json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def _validate_rel_path(rel: str) -> Path:
    if not isinstance(rel, str) or not rel or "\x00" in rel:
        raise InstallerError(f"Invalid relative path in ledger: {rel!r}")
    p = Path(rel)
    if p.is_absolute():
        raise InstallerError(f"Absolute path forbidden in ledger: {rel!r}")
    if any(part in ("..", "") for part in p.parts):
        raise InstallerError(f"Path traversal forbidden in ledger: {rel!r}")
    return p


def _assert_no_symlink_components(path: Path, stop_at: Path) -> None:
    """Assert neither path nor any intermediate component below stop_at is a symlink.

    Does NOT inspect stop_at itself or its OS ancestors (e.g., /var -> /private/var).
    """
    try:
        rel = path.relative_to(stop_at)
    except ValueError:
        if os.path.islink(path):
            raise InstallerError(f"Symlink forbidden at path: {path}")
        return
    cur = stop_at
    for part in rel.parts:
        cur = cur / part
        if os.path.islink(cur):
            raise InstallerError(f"Symlink component forbidden: {cur}")


def _scan_tree_for_symlinks(root: Path, label: str) -> list[str]:
    """Return list of symlink paths found at or anywhere inside root (including dangling links)."""
    found: list[str] = []
    if os.path.islink(root):
        found.append(f"{label}: symlink detected at root {root}")
        return found
    if not root.exists():
        return found
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in sorted(dirnames):
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                found.append(f"{label}: symlink directory detected at {full}")
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                found.append(f"{label}: symlink file detected at {full}")
    return found


def _safe_mkdir(path: Path, stop_at: Path) -> None:
    _assert_no_symlink_components(path, stop_at)
    path.mkdir(parents=True, exist_ok=True)
    if os.path.islink(path):
        raise InstallerError(f"Directory is a symlink: {path}")


def _safe_write_bytes(dst: Path, data: bytes, stop_at: Path, executable: bool = False) -> str:
    _assert_no_symlink_components(dst, stop_at)
    _safe_mkdir(dst.parent, stop_at)
    if os.path.islink(dst):
        raise InstallerError(f"Refusing to overwrite symlink: {dst}")
    dst.write_bytes(data)
    if executable:
        dst.chmod(0o755)
    return _sha256_bytes(data)


def _safe_copy_file(src: Path, dst: Path, stop_at: Path) -> str:
    if os.path.islink(src):
        raise InstallerError(f"Source file is a symlink (forbidden): {src}")
    if not src.is_file():
        raise InstallerError(f"Source file missing or non-regular: {src}")
    _assert_no_symlink_components(dst, stop_at)
    _safe_mkdir(dst.parent, stop_at)
    if os.path.islink(dst):
        raise InstallerError(f"Refusing to overwrite symlink: {dst}")
    data = src.read_bytes()
    dst.write_bytes(data)
    st_mode = os.lstat(src).st_mode & 0o777
    os.chmod(dst, st_mode)
    return _sha256_bytes(data)


def _prune_empty_dirs(start_dir: Path, stop_at: Path) -> None:
    cur = start_dir
    while cur != stop_at:
        try:
            cur.relative_to(stop_at)
        except ValueError:
            break
        if os.path.islink(cur) or not cur.is_dir():
            break
        try:
            next(cur.iterdir())
            break  # non-empty
        except StopIteration:
            cur.rmdir()
            cur = cur.parent


def _load_repo_metadata(repo_root: Path) -> dict[str, Any]:
    index_data = _load_json_strict(repo_root / "index.json")
    copy_data = _load_json_strict(repo_root / "catalog-copy.json")
    skill_map = _load_json_strict(repo_root / "grokobot/skill_map.json")
    roster = _load_json_strict(repo_root / "grokobot/bots/roster.json")
    catalog = _load_json_strict(repo_root / "products/catalog.json")
    verticals = _load_json_strict(repo_root / "products/rig-company-os/verticals.json")
    exclusions = _load_json_strict(repo_root / "products/exclusions.json")

    all_slugs = sorted(s["name"] for s in index_data["skills"])
    if len(all_slugs) != 25:
        raise InstallerError(f"Expected 25 skills in index.json, found {len(all_slugs)}")
    if "grokobot-marketing" not in all_slugs:
        raise InstallerError("Canonical skill 'grokobot-marketing' missing from index.json")

    return {
        "index": index_data,
        "copy": copy_data,
        "skill_map": skill_map,
        "roster": roster,
        "catalog": catalog,
        "verticals": verticals,
        "exclusions": exclusions,
        "all_slugs": all_slugs,
    }


def _build_routing_metadata_bytes(meta: dict[str, Any], mode: str, repo_root: Path) -> bytes:
    skill_map_by_slug = {s["slug"]: s for s in meta["skill_map"]["skills"]}
    copy_data = meta["copy"]
    verticals_list = meta["verticals"]["verticals"]
    package_count = sum(len(v["packages"]) for v in verticals_list)

    skills_summary = []
    for slug in meta["all_slugs"]:
        sm = skill_map_by_slug[slug]
        cc = copy_data[slug]
        skills_summary.append(
            {
                "slug": slug,
                "title": cc["title"],
                "portability_tier": sm["portability_tier"],
                "archetype": sm["archetype"],
                "gate_d_risk_class": sm["gate_d_risk_class"],
                "default_action": sm["default_action"],
                "default_bot": sm["default_bot"],
                "themes": cc["themes"],
                "disallowed_products": sm["disallowed_products"],
            }
        )

    bots_summary = [
        {
            "bot_id": b["bot_id"],
            "name": b["name"],
            "themes": b["themes"],
            "assigned_skills": b["assigned_skills"],
            "compatible_products": b["compatible_products"],
            "spec_path": b["spec_path"],
        }
        for b in meta["roster"]["bots"]
    ]

    products_summary = [
        {
            "slug": p["slug"],
            "name": p["name"],
            "category": p["category"],
            "owner_entity": p["owner_entity"],
            "commercial_status": p["commercial_status"],
            "primary_url": p["primary_url"],
        }
        for p in meta["catalog"]["products"]
    ]

    payload = {
        "schema_version": SCHEMA_VERSION,
        "pack": PACK_NAME,
        "version": PACK_VERSION,
        "mode": mode,
        "source_root": str(repo_root),
        "cli_entrypoint": "bin/grokobot-marketing",
        "counts": {
            "skills": len(skills_summary),
            "bots": len(bots_summary),
            "products": len(products_summary),
            "verticals": len(verticals_list),
            "packages": package_count,
            "exclusions": len(meta["exclusions"]["exclusions"]),
        },
        "gate_d": {
            "default_mode": "strict_drafts_only",
            "send_executed": False,
            "approval_phrase_format": "APPROVE <run_id>",
            "allow_bypass": False,
        },
        "skills": skills_summary,
        "bots": bots_summary,
        "products": products_summary,
        "verticals": {
            "product_slug": "rig-company-os",
            "vertical_count": len(verticals_list),
            "package_count": package_count,
            "beachheads": ["cpa-firms", "construction"],
            "slugs": [v["slug"] for v in verticals_list],
        },
    }
    return _dump_json_strict(payload).encode("utf-8")


def _expected_skills_for_mode(meta: dict[str, Any], mode: str) -> list[str]:
    if mode == "slim":
        return ["grokobot-marketing"]
    if mode == "full":
        return list(meta["all_slugs"])
    raise InstallerError(f"Unsupported mode: {mode!r}")


def _collect_source_skill_files(repo_root: Path, slugs: list[str]) -> list[tuple[str, Path]]:
    """Collect (relative_path_under_skills, src_path) for every file to install.

    Aborts if any symlink exists anywhere in the source skill directories.
    """
    collected: list[tuple[str, Path]] = []
    skills_root = repo_root / "skills"
    for slug in slugs:
        sdir = skills_root / slug
        if os.path.islink(sdir) or not sdir.is_dir():
            raise InstallerError(f"Source skill directory invalid or symlinked: {sdir}")
        symlinks = _scan_tree_for_symlinks(sdir, f"source skills/{slug}")
        if symlinks:
            raise InstallerError("; ".join(symlinks))
        for dirpath, dirnames, filenames in os.walk(sdir, followlinks=False):
            dirnames.sort()
            filenames.sort()
            for fname in filenames:
                if fname.endswith(".pyc") or "__pycache__" in Path(dirpath).parts:
                    continue
                full = Path(dirpath) / fname
                rel = full.relative_to(skills_root).as_posix()
                collected.append((rel, full))
    return collected


def _verify_skill_md(skill_md: Path, expected_slug: str) -> list[str]:
    errors: list[str] = []
    if os.path.islink(skill_md):
        return [f"SKILL.md is a symlink: {skill_md}"]
    if not skill_md.is_file():
        return [f"Missing SKILL.md for '{expected_slug}': {skill_md}"]
    try:
        text = skill_md.read_text(encoding="utf-8")
        fm = parse_frontmatter(text)
    except (OSError, FrontmatterError) as exc:
        return [f"Invalid frontmatter in {skill_md}: {exc}"]
    name = fm.get("name")
    desc = fm.get("description")
    if name != expected_slug:
        errors.append(f"{skill_md}: frontmatter name {name!r} != {expected_slug!r}")
    if not isinstance(desc, str) or not desc.strip():
        errors.append(f"{skill_md}: frontmatter description must be a non-empty string")
    elif len(desc) > 1024:
        errors.append(f"{skill_md}: frontmatter description length {len(desc)} > 1024")
    return errors


def _build_codex_managed_block(repo_root: Path, mode: str) -> str:
    return (
        f"{MANAGED_START}\n"
        f"## RIG Grokobot Marketing Skills (`rig-marketing-skills`)\n\n"
        f"- **Source Repository**: `{repo_root}` (`mode: {mode}`)\n"
        f"- **CLI Entrypoint**: `bin/grokobot-marketing` (25 skills, 14 RIG products, 16 verticals / 48 Proposed USD packages, 7 specialist Grokobots)\n"
        f"- **Gate-D Governance**: Strict drafts-only (`send_executed: false`). Never pass `--yes`, `--force`, or bypass env vars; every outward action requires exact typed `APPROVE <run_id>`.\n"
        f"- **Uninstall / Verify**: `bin/install-harnesses.sh --target codex --verify --json`\n"
        f"{MANAGED_END}"
    )


def _upsert_managed_block(existing: str | None, block: str) -> tuple[str, bool]:
    """Insert or replace the bounded managed block while preserving all user content verbatim."""
    if existing is None:
        return block + "\n", True

    start_count = existing.count(MANAGED_START)
    end_count = existing.count(MANAGED_END)
    if start_count == 0 and end_count == 0:
        if not existing:
            return block + "\n", False
        sep = "\n\n" if not existing.endswith("\n") else ("\n" if not existing.endswith("\n\n") else "")
        return existing + sep + block + "\n", False

    if start_count != 1 or end_count != 1:
        raise InstallerError(
            f"Corrupt AGENTS.md managed markers (found {start_count} START, {end_count} END)"
        )
    s_idx = existing.index(MANAGED_START)
    e_idx = existing.index(MANAGED_END)
    if e_idx < s_idx:
        raise InstallerError("Corrupt AGENTS.md managed markers (END precedes START)")
    end_after = e_idx + len(MANAGED_END)
    updated = existing[:s_idx] + block + existing[end_after:]
    if not updated.endswith("\n"):
        updated += "\n"
    return updated, False


def _remove_managed_block(existing: str) -> tuple[str, bool]:
    """Remove only the bounded managed block, preserving surrounding user content cleanly."""
    start_count = existing.count(MANAGED_START)
    end_count = existing.count(MANAGED_END)
    if start_count == 0 and end_count == 0:
        return existing, False
    if start_count != 1 or end_count != 1:
        raise InstallerError(
            f"Corrupt AGENTS.md managed markers (found {start_count} START, {end_count} END)"
        )
    s_idx = existing.index(MANAGED_START)
    e_idx = existing.index(MANAGED_END)
    if e_idx < s_idx:
        raise InstallerError("Corrupt AGENTS.md managed markers (END precedes START)")

    before = existing[:s_idx]
    after = existing[e_idx + len(MANAGED_END) :]

    # Trim separator newlines added immediately around the block without altering user lines
    if after.startswith("\r\n"):
        after = after[2:]
    elif after.startswith("\n"):
        after = after[1:]

    if before and after:
        # Preserve clean single blank-line boundary if both sides had content
        cleaned = before.rstrip("\n") + "\n\n" + after.lstrip("\n")
    elif before:
        cleaned = before.rstrip("\n") + "\n"
    elif after:
        cleaned = after.lstrip("\n")
    else:
        cleaned = ""
    return cleaned, True


def _verify_managed_block(agents_md: Path, entry: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if os.path.islink(agents_md):
        return [f"AGENTS.md is a symlink: {agents_md}"]
    if not agents_md.is_file():
        return [f"Missing managed AGENTS.md: {agents_md}"]
    try:
        text = agents_md.read_text(encoding="utf-8")
    except OSError as exc:
        return [f"Failed reading {agents_md}: {exc}"]
    start_marker = entry.get("start_marker", MANAGED_START)
    end_marker = entry.get("end_marker", MANAGED_END)
    sc = text.count(start_marker)
    ec = text.count(end_marker)
    if sc != 1 or ec != 1:
        return [f"{agents_md}: expected exactly 1 managed block (found {sc} START, {ec} END)"]
    s_idx = text.index(start_marker)
    e_idx = text.index(end_marker)
    if e_idx < s_idx:
        return [f"{agents_md}: managed block END precedes START"]
    block = text[s_idx : e_idx + len(end_marker)]
    actual_sha = _sha256_bytes(block.encode("utf-8"))
    if actual_sha != entry.get("block_sha256"):
        errors.append(
            f"{agents_md}: managed block SHA-256 mismatch (expected {entry.get('block_sha256')}, got {actual_sha})"
        )
    return errors


def _resolve_antigravity_dirs(home: Path) -> list[Path]:
    dirs = [home / ".gemini" / "config" / "skills"]
    legacy_parent = home / ".gemini" / "antigravity"
    if legacy_parent.is_dir() and not os.path.islink(legacy_parent):
        dirs.append(legacy_parent / "skills")
    return dirs


def _resolve_aside_dirs(home: Path) -> tuple[list[Path], Path]:
    """Return (list_of_aside_skill_dirs, symlink_check_stop_boundary)."""
    env_override = os.environ.get("ASIDE_SKILLS_DIR", "")
    if env_override:
        _reject_nul(env_override, "ASIDE_SKILLS_DIR")
        override_path = Path(env_override)
        if os.path.islink(override_path):
            raise InstallerError(f"aside: ASIDE_SKILLS_DIR is a symlink: {override_path}")
        return [override_path], override_path.parent

    aside_base = home / ".aside"
    users_dir = aside_base / "u"
    if os.path.islink(aside_base):
        raise InstallerError(f"aside: symlink detected at {aside_base}")
    if os.path.islink(users_dir):
        raise InstallerError(f"aside: symlink detected at {users_dir}")

    if users_dir.is_dir():
        profiles = sorted(users_dir.iterdir(), key=lambda p: p.name)
        targets: list[Path] = []
        for prof in profiles:
            if os.path.islink(prof):
                raise InstallerError(f"aside: symlink detected at profile {prof}")
            if not prof.is_dir():
                continue
            skills_dir = prof / "skills"
            if os.path.islink(skills_dir):
                raise InstallerError(f"aside: symlink detected at {skills_dir}")
            user_sub = skills_dir / "user"
            if os.path.islink(user_sub):
                raise InstallerError(f"aside: symlink detected at {user_sub}")
            if user_sub.is_dir():
                targets.append(user_sub)
            else:
                targets.append(skills_dir)
        if targets:
            return targets, home

    return [users_dir / "default" / "skills"], home


def _cleanup_stale_ledger_files(install_root: Path, home: Path, new_files: set[str], new_extra: set[str]) -> None:
    """Remove files owned by a previous install ledger that are not in the new install set."""
    ledger_path = install_root / LEDGER_FILENAME
    if not ledger_path.is_file() or os.path.islink(ledger_path):
        return
    try:
        old = _load_json_strict(ledger_path)
    except InstallerError:
        return
    if not isinstance(old, dict) or old.get("pack") != PACK_NAME:
        return

    old_files = old.get("files", {})
    if isinstance(old_files, dict):
        for rel in sorted(old_files):
            if rel in new_files:
                continue
            try:
                rel_p = _validate_rel_path(rel)
            except InstallerError:
                continue
            target_f = install_root / rel_p
            if not os.path.islink(target_f) and target_f.is_file():
                target_f.unlink()
                _prune_empty_dirs(target_f.parent, install_root)

    old_extra = old.get("extra_files", {})
    if isinstance(old_extra, dict):
        for rel in sorted(old_extra):
            if rel in new_extra:
                continue
            try:
                rel_p = _validate_rel_path(rel)
            except InstallerError:
                continue
            target_f = home / rel_p
            if not os.path.islink(target_f) and target_f.is_file():
                target_f.unlink()
                _prune_empty_dirs(target_f.parent, home)


def _install_skill_tree(
    repo_root: Path,
    meta: dict[str, Any],
    install_root: Path,
    stop_at: Path,
    mode: str,
    dry_run: bool,
) -> tuple[list[str], dict[str, str]]:
    """Install skills (slim or full) + routing-metadata.json into install_root."""
    slugs = _expected_skills_for_mode(meta, mode)
    src_files = _collect_source_skill_files(repo_root, slugs)
    routing_bytes = _build_routing_metadata_bytes(meta, mode, repo_root)

    files_map: dict[str, str] = {}
    if dry_run:
        for rel, src in src_files:
            files_map[rel] = _sha256_file(src)
        files_map[ROUTING_META_REL] = _sha256_bytes(routing_bytes)
        return slugs, files_map

    _safe_mkdir(install_root, stop_at)
    for rel, src in src_files:
        dst = install_root / _validate_rel_path(rel)
        files_map[rel] = _safe_copy_file(src, dst, stop_at)
    files_map[ROUTING_META_REL] = _safe_write_bytes(
        install_root / _validate_rel_path(ROUTING_META_REL),
        routing_bytes,
        stop_at,
    )
    return slugs, files_map


def _write_ledger(
    install_root: Path,
    stop_at: Path,
    target: str,
    mode: str,
    repo_root: Path,
    skills: list[str],
    files_map: dict[str, str],
    extra_files: dict[str, str],
    managed_blocks: list[dict[str, Any]],
) -> dict[str, Any]:
    ledger = {
        "schema_version": SCHEMA_VERSION,
        "pack": PACK_NAME,
        "version": PACK_VERSION,
        "target": target,
        "mode": mode,
        "installed_at": _utc_now(),
        "source_root": str(repo_root),
        "install_root": str(install_root),
        "symlinks_allowed": False,
        "skill_count": len(skills),
        "skills": skills,
        "files": dict(sorted(files_map.items())),
        "extra_files": dict(sorted(extra_files.items())),
        "managed_blocks": managed_blocks,
        "gate_d": {
            "default_mode": "strict_drafts_only",
            "send_executed": False,
        },
    }
    ledger_bytes = _dump_json_strict(ledger).encode("utf-8")
    _safe_write_bytes(install_root / LEDGER_FILENAME, ledger_bytes, stop_at)
    return ledger


def _apply_or_dry_run_target(
    target: str,
    repo_root: Path,
    home: Path,
    meta: dict[str, Any],
    mode: str,
    dry_run: bool,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "target": target,
        "mode": mode,
        "action": "dry-run" if dry_run else "apply",
        "status": "PASS",
        "install_roots": [],
        "file_count": 0,
        "extra_file_count": 0,
        "symlinks_allowed": False,
        "errors": [],
    }

    if target == "antigravity":
        dirs = _resolve_antigravity_dirs(home)
        for d in dirs:
            slugs, files_map = _install_skill_tree(repo_root, meta, d, home, mode, dry_run)
            if not dry_run:
                _cleanup_stale_ledger_files(d, home, set(files_map), set())
                _write_ledger(d, home, "antigravity", mode, repo_root, slugs, files_map, {}, [])
            result["install_roots"].append(str(d))
            result["file_count"] += len(files_map)
        return result

    if target == "aside":
        dirs, stop_at = _resolve_aside_dirs(home)
        routine_src = repo_root / "adapters/aside/ROUTINE.md"
        manifest_src = repo_root / "adapters/aside/manifest.json"
        if not routine_src.is_file() or os.path.islink(routine_src):
            raise InstallerError(f"Missing or symlinked Aside ROUTINE.md: {routine_src}")
        if not manifest_src.is_file() or os.path.islink(manifest_src):
            raise InstallerError(f"Missing or symlinked Aside manifest.json: {manifest_src}")

        for d in dirs:
            _assert_no_symlink_components(d, stop_at)
            if d.exists():
                symlinks = _scan_tree_for_symlinks(d, "aside")
                if symlinks:
                    raise InstallerError("; ".join(symlinks))

            slugs, files_map = _install_skill_tree(repo_root, meta, d, stop_at, mode, dry_run)
            if dry_run:
                files_map[ASIDE_ROUTINE_REL] = _sha256_file(routine_src)
                files_map[ASIDE_MANIFEST_REL] = _sha256_file(manifest_src)
            else:
                files_map[ASIDE_ROUTINE_REL] = _safe_copy_file(
                    routine_src, d / _validate_rel_path(ASIDE_ROUTINE_REL), stop_at
                )
                files_map[ASIDE_MANIFEST_REL] = _safe_copy_file(
                    manifest_src, d / _validate_rel_path(ASIDE_MANIFEST_REL), stop_at
                )
                _cleanup_stale_ledger_files(d, home, set(files_map), set())
                _write_ledger(d, stop_at, "aside", mode, repo_root, slugs, files_map, {}, [])
                # Post-copy zero-symlink verification
                post_symlinks = _scan_tree_for_symlinks(d, "aside")
                if post_symlinks:
                    raise InstallerError("; ".join(post_symlinks))
            result["install_roots"].append(str(d))
            result["file_count"] += len(files_map)
        return result

    if target == "claude-code":
        skills_dir = home / ".claude" / "skills"
        cmds_src_dir = repo_root / "adapters/claude-code/commands"
        cmd_files = sorted(p for p in cmds_src_dir.glob("*.md") if p.is_file())
        if not cmd_files:
            raise InstallerError(f"No Claude Code commands found under {cmds_src_dir}")

        slugs, files_map = _install_skill_tree(repo_root, meta, skills_dir, home, mode, dry_run)
        extra_files: dict[str, str] = {}
        for src in cmd_files:
            rel_home = f".claude/commands/{src.name}"
            if dry_run:
                extra_files[rel_home] = _sha256_file(src)
            else:
                extra_files[rel_home] = _safe_copy_file(src, home / rel_home, home)
        if not dry_run:
            _cleanup_stale_ledger_files(skills_dir, home, set(files_map), set(extra_files))
            _write_ledger(skills_dir, home, "claude-code", mode, repo_root, slugs, files_map, extra_files, [])
        result["install_roots"].append(str(skills_dir))
        result["file_count"] = len(files_map)
        result["extra_file_count"] = len(extra_files)
        return result

    if target == "agentsroom":
        lib_dir = home / ".agentsroom" / "libraries"
        src_lib = repo_root / "adapters/agentsroom/agentsroom-library.json"
        lib_data = _load_json_strict(src_lib)
        hydrated = dict(lib_data)
        hydrated["installed_from"] = str(repo_root)
        hydrated["mode"] = mode
        hydrated["installed_at"] = _utc_now()
        hydrated_bytes = _dump_json_strict(hydrated).encode("utf-8")

        files_map = {"rig-marketing-skills.json": _sha256_bytes(hydrated_bytes)}
        skills_in_lib = sorted(s["slug"] for s in lib_data.get("skills", []))
        if not dry_run:
            _safe_write_bytes(lib_dir / "rig-marketing-skills.json", hydrated_bytes, home)
            _cleanup_stale_ledger_files(lib_dir, home, set(files_map), set())
            _write_ledger(lib_dir, home, "agentsroom", mode, repo_root, skills_in_lib, files_map, {}, [])
        result["install_roots"].append(str(lib_dir))
        result["file_count"] = len(files_map)
        return result

    if target == "codex":
        codex_skills_dir = home / ".codex" / "skills"
        agents_skills_dir = home / ".agents" / "skills"
        codex_agents_dir = repo_root / "adapters/codex/agents"
        cmds_src_dir = repo_root / "adapters/claude-code/commands"

        toml_files = sorted(p for p in codex_agents_dir.glob("*.toml") if p.is_file())
        if len(toml_files) != 7:
            raise InstallerError(f"Expected 7 Codex agent TOMLs under {codex_agents_dir}, found {len(toml_files)}")
        for tf in toml_files:
            try:
                tomllib.loads(tf.read_text(encoding="utf-8"))
            except (OSError, tomllib.TOMLDecodeError) as exc:
                raise InstallerError(f"Invalid TOML in {tf}: {exc}") from exc

        cmd_files = sorted(p for p in cmds_src_dir.glob("*.md") if p.is_file())
        if not cmd_files:
            raise InstallerError(f"No slash commands found under {cmds_src_dir}")

        # Primary ~/.codex/skills
        slugs, files_map = _install_skill_tree(repo_root, meta, codex_skills_dir, home, mode, dry_run)
        # Mirror ~/.agents/skills
        _, mirror_map = _install_skill_tree(repo_root, meta, agents_skills_dir, home, mode, dry_run)

        extra_files: dict[str, str] = {}
        for rel, digest in mirror_map.items():
            extra_files[f".agents/skills/{rel}"] = digest
        for tf in toml_files:
            rel_home = f".codex/agents/{tf.name}"
            if dry_run:
                extra_files[rel_home] = _sha256_file(tf)
            else:
                extra_files[rel_home] = _safe_copy_file(tf, home / rel_home, home)
        for cf in cmd_files:
            rel_home = f".codex/commands/{cf.name}"
            if dry_run:
                extra_files[rel_home] = _sha256_file(cf)
            else:
                extra_files[rel_home] = _safe_copy_file(cf, home / rel_home, home)

        # Managed block in ~/.codex/AGENTS.md
        agents_md_path = home / ".codex" / "AGENTS.md"
        if os.path.islink(agents_md_path):
            raise InstallerError(f"Refusing to edit symlinked AGENTS.md: {agents_md_path}")
        existing_text = agents_md_path.read_text(encoding="utf-8") if agents_md_path.is_file() else None
        block = _build_codex_managed_block(repo_root, mode)
        new_agents_text, created_now = _upsert_managed_block(existing_text, block)

        # Preserve original created_file flag across repeated --apply runs
        created_file = created_now
        prev_ledger_path = codex_skills_dir / LEDGER_FILENAME
        if prev_ledger_path.is_file() and not os.path.islink(prev_ledger_path):
            try:
                prev_ledger = _load_json_strict(prev_ledger_path)
                for mb in prev_ledger.get("managed_blocks", []):
                    if mb.get("path") == ".codex/AGENTS.md" and isinstance(mb.get("created_file"), bool):
                        created_file = mb["created_file"]
            except InstallerError:
                pass

        managed_blocks = [
            {
                "path": ".codex/AGENTS.md",
                "start_marker": MANAGED_START,
                "end_marker": MANAGED_END,
                "block_sha256": _sha256_bytes(block.encode("utf-8")),
                "created_file": created_file,
            }
        ]

        if not dry_run:
            _safe_write_bytes(agents_md_path, new_agents_text.encode("utf-8"), home)
            _cleanup_stale_ledger_files(codex_skills_dir, home, set(files_map), set(extra_files))
            _write_ledger(
                codex_skills_dir,
                home,
                "codex",
                mode,
                repo_root,
                slugs,
                files_map,
                extra_files,
                managed_blocks,
            )
        result["install_roots"].extend([str(codex_skills_dir), str(agents_skills_dir)])
        result["file_count"] = len(files_map)
        result["extra_file_count"] = len(extra_files)
        result["managed_blocks"] = [".codex/AGENTS.md"]
        return result

    raise InstallerError(f"Unknown target: {target!r}")


def _verify_ledger_common(
    install_root: Path,
    home: Path,
    expected_target: str,
    explicit_mode: str | None,
    meta: dict[str, Any],
    verify_skills: bool = True,
) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    ledger_path = install_root / LEDGER_FILENAME
    if os.path.islink(ledger_path):
        return None, [f"{expected_target}: ledger is a symlink: {ledger_path}"]
    if not ledger_path.is_file():
        return None, [f"{expected_target}: missing install ledger {ledger_path}"]
    try:
        ledger = _load_json_strict(ledger_path)
    except InstallerError as exc:
        return None, [f"{expected_target}: corrupt ledger: {exc}"]

    if not isinstance(ledger, dict):
        return None, [f"{expected_target}: ledger root must be an object"]
    if ledger.get("pack") != PACK_NAME:
        errors.append(f"{expected_target}: unexpected ledger pack {ledger.get('pack')!r}")
    if ledger.get("target") != expected_target:
        errors.append(f"{expected_target}: ledger target {ledger.get('target')!r} != {expected_target!r}")

    ledger_mode = ledger.get("mode")
    if ledger_mode not in MODE_CHOICES:
        errors.append(f"{expected_target}: invalid ledger mode {ledger_mode!r}")
    elif explicit_mode is not None and ledger_mode != explicit_mode:
        errors.append(
            f"{expected_target}: mode mismatch (ledger has {ledger_mode!r}, requested --mode {explicit_mode!r})"
        )

    gate_d = ledger.get("gate_d")
    if not isinstance(gate_d, dict) or gate_d.get("send_executed") is not False:
        errors.append(f"{expected_target}: ledger gate_d.send_executed must be false")

    # Verify files checksums
    files_map = ledger.get("files")
    if not isinstance(files_map, dict) or not files_map:
        errors.append(f"{expected_target}: ledger files map missing or empty")
    else:
        for rel, expected_sha in sorted(files_map.items()):
            try:
                rel_p = _validate_rel_path(rel)
            except InstallerError as exc:
                errors.append(f"{expected_target}: {exc}")
                continue
            fpath = install_root / rel_p
            if os.path.islink(fpath):
                errors.append(f"{expected_target}: installed file is a symlink: {fpath}")
                continue
            if not fpath.is_file():
                errors.append(f"{expected_target}: missing installed file: {fpath}")
                continue
            actual_sha = _sha256_file(fpath)
            if actual_sha != expected_sha:
                errors.append(
                    f"{expected_target}: SHA-256 mismatch for {rel} (expected {expected_sha}, got {actual_sha})"
                )

    # Verify extra_files checksums
    extra_map = ledger.get("extra_files", {})
    if not isinstance(extra_map, dict):
        errors.append(f"{expected_target}: ledger extra_files must be an object")
    else:
        for rel, expected_sha in sorted(extra_map.items()):
            try:
                rel_p = _validate_rel_path(rel)
            except InstallerError as exc:
                errors.append(f"{expected_target}: {exc}")
                continue
            fpath = home / rel_p
            if os.path.islink(fpath):
                errors.append(f"{expected_target}: installed extra file is a symlink: {fpath}")
                continue
            if not fpath.is_file():
                errors.append(f"{expected_target}: missing installed extra file: {fpath}")
                continue
            actual_sha = _sha256_file(fpath)
            if actual_sha != expected_sha:
                errors.append(
                    f"{expected_target}: SHA-256 mismatch for extra file {rel} (expected {expected_sha}, got {actual_sha})"
                )

    # Verify expected skills and SKILL.md frontmatter
    if verify_skills and ledger_mode in MODE_CHOICES:
        expected_skills = _expected_skills_for_mode(meta, ledger_mode)
        recorded_skills = ledger.get("skills")
        if recorded_skills != expected_skills:
            errors.append(
                f"{expected_target}: recorded skills count/set mismatch for mode '{ledger_mode}' "
                f"(expected {len(expected_skills)}, got {len(recorded_skills) if isinstance(recorded_skills, list) else 'invalid'})"
            )
        for slug in expected_skills:
            errors.extend(_verify_skill_md(install_root / slug / "SKILL.md", slug))
        # Verify routing-metadata.json
        rm_path = install_root / _validate_rel_path(ROUTING_META_REL)
        if not rm_path.is_file() or os.path.islink(rm_path):
            errors.append(f"{expected_target}: missing or symlinked routing-metadata.json at {rm_path}")
        else:
            try:
                rm_data = _load_json_strict(rm_path)
                counts = rm_data.get("counts", {})
                if counts.get("skills") != 25 or counts.get("products") != 14 or counts.get("bots") != 7:
                    errors.append(f"{expected_target}: routing-metadata.json counts mismatch: {counts}")
                if rm_data.get("gate_d", {}).get("send_executed") is not False:
                    errors.append(f"{expected_target}: routing-metadata.json gate_d.send_executed must be false")
            except InstallerError as exc:
                errors.append(f"{expected_target}: invalid routing-metadata.json: {exc}")

    return ledger, errors


def _verify_target(
    target: str,
    home: Path,
    meta: dict[str, Any],
    explicit_mode: str | None,
) -> dict[str, Any]:
    errors: list[str] = []
    verified_roots: list[str] = []
    detected_mode: str | None = explicit_mode

    if target == "antigravity":
        for d in _resolve_antigravity_dirs(home):
            verified_roots.append(str(d))
            ledger, errs = _verify_ledger_common(d, home, "antigravity", explicit_mode, meta, verify_skills=True)
            if ledger and detected_mode is None:
                detected_mode = ledger.get("mode")
            errors.extend(errs)

    elif target == "aside":
        try:
            dirs, stop_at = _resolve_aside_dirs(home)
        except InstallerError as exc:
            return {
                "target": "aside",
                "action": "verify",
                "mode": explicit_mode,
                "status": "FAIL",
                "install_roots": [],
                "symlinks_allowed": False,
                "errors": [str(exc)],
            }
        for d in dirs:
            verified_roots.append(str(d))
            try:
                _assert_no_symlink_components(d, stop_at)
            except InstallerError as exc:
                errors.append(f"aside: {exc}")
            errors.extend(_scan_tree_for_symlinks(d, "aside"))
            ledger, errs = _verify_ledger_common(d, home, "aside", explicit_mode, meta, verify_skills=True)
            if ledger and detected_mode is None:
                detected_mode = ledger.get("mode")
            errors.extend(errs)
            # Also verify installed ROUTINE.md frontmatter & manifest.json
            routine_p = d / _validate_rel_path(ASIDE_ROUTINE_REL)
            if routine_p.is_file() and not os.path.islink(routine_p):
                try:
                    rfm = parse_frontmatter(routine_p.read_text(encoding="utf-8"))
                    if rfm.get("name") != "rig-marketing-routine":
                        errors.append(f"aside: ROUTINE.md unexpected name {rfm.get('name')!r}")
                except (OSError, FrontmatterError) as exc:
                    errors.append(f"aside: invalid ROUTINE.md frontmatter: {exc}")
            else:
                errors.append(f"aside: missing ROUTINE.md at {routine_p}")
            manifest_p = d / _validate_rel_path(ASIDE_MANIFEST_REL)
            if manifest_p.is_file() and not os.path.islink(manifest_p):
                try:
                    mdata = _load_json_strict(manifest_p)
                    if mdata.get("symlinks_allowed") is not False:
                        errors.append("aside: aside-manifest.json symlinks_allowed must be false")
                except InstallerError as exc:
                    errors.append(f"aside: invalid aside-manifest.json: {exc}")
            else:
                errors.append(f"aside: missing aside-manifest.json at {manifest_p}")

    elif target == "claude-code":
        skills_dir = home / ".claude" / "skills"
        verified_roots.append(str(skills_dir))
        ledger, errs = _verify_ledger_common(skills_dir, home, "claude-code", explicit_mode, meta, verify_skills=True)
        if ledger and detected_mode is None:
            detected_mode = ledger.get("mode")
        errors.extend(errs)
        if ledger:
            cmd_entries = [k for k in ledger.get("extra_files", {}) if k.startswith(".claude/commands/")]
            if not cmd_entries:
                errors.append("claude-code: no slash commands recorded in ledger extra_files")

    elif target == "agentsroom":
        lib_dir = home / ".agentsroom" / "libraries"
        verified_roots.append(str(lib_dir))
        ledger, errs = _verify_ledger_common(lib_dir, home, "agentsroom", explicit_mode, meta, verify_skills=False)
        if ledger and detected_mode is None:
            detected_mode = ledger.get("mode")
        errors.extend(errs)
        lib_file = lib_dir / "rig-marketing-skills.json"
        if lib_file.is_file() and not os.path.islink(lib_file):
            try:
                ldata = _load_json_strict(lib_file)
                if ldata.get("skill_count") != 25 or len(ldata.get("skills", [])) != 25:
                    errors.append("agentsroom: library must contain 25 skills")
                if ldata.get("bot_count") != 7 or len(ldata.get("bots", [])) != 7:
                    errors.append("agentsroom: library must contain 7 bots")
                if ldata.get("product_count") != 14 or len(ldata.get("products", [])) != 14:
                    errors.append("agentsroom: library must contain 14 products")
                if ldata.get("vertical_count") != 16 or ldata.get("package_count") != 48:
                    errors.append("agentsroom: library must contain 16 verticals / 48 packages")
                gd = ldata.get("gate_d", {})
                if gd.get("send_executed_default") is not False or gd.get("allow_bypass") is not False:
                    errors.append("agentsroom: invalid gate_d policy in library JSON")
            except InstallerError as exc:
                errors.append(f"agentsroom: invalid library JSON: {exc}")
        else:
            errors.append(f"agentsroom: missing library JSON at {lib_file}")

    elif target == "codex":
        skills_dir = home / ".codex" / "skills"
        agents_skills_dir = home / ".agents" / "skills"
        verified_roots.extend([str(skills_dir), str(agents_skills_dir)])
        ledger, errs = _verify_ledger_common(skills_dir, home, "codex", explicit_mode, meta, verify_skills=True)
        if ledger and detected_mode is None:
            detected_mode = ledger.get("mode")
        errors.extend(errs)
        if ledger:
            lmode = ledger.get("mode")
            if lmode in MODE_CHOICES:
                for slug in _expected_skills_for_mode(meta, lmode):
                    errors.extend(_verify_skill_md(agents_skills_dir / slug / "SKILL.md", slug))
            # Verify all 7 installed Codex TOMLs
            toml_entries = sorted(
                k for k in ledger.get("extra_files", {}) if k.startswith(".codex/agents/") and k.endswith(".toml")
            )
            if len(toml_entries) != 7:
                errors.append(f"codex: expected 7 agent TOMLs in ledger, found {len(toml_entries)}")
            for rel in toml_entries:
                tpath = home / rel
                if tpath.is_file() and not os.path.islink(tpath):
                    try:
                        tdata = tomllib.loads(tpath.read_text(encoding="utf-8"))
                        if tdata.get("gate_d", {}).get("send_executed") is not False:
                            errors.append(f"codex: {rel} gate_d.send_executed must be false")
                    except (OSError, tomllib.TOMLDecodeError) as exc:
                        errors.append(f"codex: invalid TOML {rel}: {exc}")
            # Verify managed block in ~/.codex/AGENTS.md
            mblocks = ledger.get("managed_blocks", [])
            if not mblocks:
                errors.append("codex: missing managed_blocks entry for .codex/AGENTS.md")
            for mb in mblocks:
                mb_rel = mb.get("path", "")
                try:
                    mb_p = home / _validate_rel_path(mb_rel)
                except InstallerError as exc:
                    errors.append(f"codex: {exc}")
                    continue
                errors.extend(_verify_managed_block(mb_p, mb))

    return {
        "target": target,
        "action": "verify",
        "mode": detected_mode,
        "status": "PASS" if not errors else "FAIL",
        "install_roots": verified_roots,
        "symlinks_allowed": False,
        "errors": errors,
    }


def _uninstall_from_root(install_root: Path, home: Path, stop_at: Path) -> tuple[int, bool, list[str]]:
    ledger_path = install_root / LEDGER_FILENAME
    if os.path.islink(ledger_path):
        return 0, False, [f"Refusing to read symlinked ledger: {ledger_path}"]
    if not ledger_path.is_file():
        return 0, True, []

    ledger = _load_json_strict(ledger_path)
    if not isinstance(ledger, dict) or ledger.get("pack") != PACK_NAME:
        return 0, False, [f"Ledger at {ledger_path} does not belong to {PACK_NAME}"]

    removed = 0
    errors: list[str] = []

    # Remove primary files
    for rel in sorted(ledger.get("files", {})):
        try:
            rel_p = _validate_rel_path(rel)
        except InstallerError as exc:
            errors.append(str(exc))
            continue
        fpath = install_root / rel_p
        if os.path.islink(fpath):
            errors.append(f"Refusing to unlink symlink during uninstall: {fpath}")
            continue
        if fpath.is_file():
            fpath.unlink()
            removed += 1
            _prune_empty_dirs(fpath.parent, install_root)

    # Remove extra_files
    for rel in sorted(ledger.get("extra_files", {})):
        try:
            rel_p = _validate_rel_path(rel)
        except InstallerError as exc:
            errors.append(str(exc))
            continue
        fpath = home / rel_p
        if os.path.islink(fpath):
            errors.append(f"Refusing to unlink symlink during uninstall: {fpath}")
            continue
        if fpath.is_file():
            fpath.unlink()
            removed += 1
            _prune_empty_dirs(fpath.parent, home)

    # Strip managed blocks
    for mb in ledger.get("managed_blocks", []):
        mb_rel = mb.get("path", "")
        try:
            mb_p = home / _validate_rel_path(mb_rel)
        except InstallerError as exc:
            errors.append(str(exc))
            continue
        if os.path.islink(mb_p):
            errors.append(f"Refusing to edit symlinked managed file: {mb_p}")
            continue
        if mb_p.is_file():
            text = mb_p.read_text(encoding="utf-8")
            cleaned, changed = _remove_managed_block(text)
            if changed:
                if mb.get("created_file") is True and not cleaned.strip():
                    mb_p.unlink()
                    _prune_empty_dirs(mb_p.parent, home)
                else:
                    mb_p.write_text(cleaned, encoding="utf-8")
                removed += 1

    # Remove ledger itself and prune empty install_root dirs up to stop_at
    ledger_path.unlink()
    removed += 1
    _prune_empty_dirs(install_root, stop_at)
    return removed, False, errors


def _uninstall_target(target: str, home: Path) -> dict[str, Any]:
    removed_total = 0
    all_absent = True
    errors: list[str] = []
    roots: list[str] = []

    if target == "antigravity":
        for d in _resolve_antigravity_dirs(home):
            roots.append(str(d))
            rem, absent, errs = _uninstall_from_root(d, home, home)
            removed_total += rem
            all_absent = all_absent and absent
            errors.extend(errs)

    elif target == "aside":
        dirs, stop_at = _resolve_aside_dirs(home)
        for d in dirs:
            roots.append(str(d))
            rem, absent, errs = _uninstall_from_root(d, home, stop_at)
            removed_total += rem
            all_absent = all_absent and absent
            errors.extend(errs)

    elif target == "claude-code":
        d = home / ".claude" / "skills"
        roots.append(str(d))
        rem, absent, errs = _uninstall_from_root(d, home, home)
        removed_total += rem
        all_absent = all_absent and absent
        errors.extend(errs)

    elif target == "agentsroom":
        d = home / ".agentsroom" / "libraries"
        roots.append(str(d))
        rem, absent, errs = _uninstall_from_root(d, home, home)
        removed_total += rem
        all_absent = all_absent and absent
        errors.extend(errs)

    elif target == "codex":
        d = home / ".codex" / "skills"
        roots.append(str(d))
        rem, absent, errs = _uninstall_from_root(d, home, home)
        removed_total += rem
        all_absent = all_absent and absent
        errors.extend(errs)

    return {
        "target": target,
        "action": "uninstall",
        "status": "PASS" if not errors else "FAIL",
        "install_roots": roots,
        "removed_count": removed_total,
        "already_absent": all_absent,
        "errors": errors,
    }


def _expand_targets(target: str) -> list[str]:
    if target == "all":
        return list(ALL_CONCRETE_TARGETS)
    if target == "cloud-room":
        return ["claude-code", "agentsroom"]
    return [target]


def _build_parser() -> _SilentArgumentParser:
    parser = _SilentArgumentParser(
        prog="install-harnesses.sh",
        description="Unified multi-harness installer for rig-marketing-skills (Antigravity, Aside, Cloud Room, Codex).",
    )
    parser.add_argument(
        "--target",
        choices=TARGET_CHOICES,
        default="all",
        help="Target harness to operate on (default: all; cloud-room expands to claude-code + agentsroom).",
    )
    parser.add_argument(
        "--mode",
        choices=MODE_CHOICES,
        default=None,
        help="Install mode: slim (default for dry-run/apply) or full (all 25 skills).",
    )
    action_group = parser.add_mutually_exclusive_group()
    action_group.add_argument("--dry-run", action="store_true", help="Preview changes without modifying disk (default).")
    action_group.add_argument("--apply", action="store_true", help="Install/sync files and write SHA-256 ledgers.")
    action_group.add_argument("--verify", action="store_true", help="Verify ledgers, checksums, frontmatter, and invariants.")
    action_group.add_argument("--uninstall", action="store_true", help="Remove installed files and managed blocks cleanly.")
    parser.add_argument(
        "--home",
        default=None,
        help="Override home directory (default: $HOME).",
    )
    parser.add_argument(
        "--root",
        default=None,
        help="Override repository root directory.",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Emit strict RFC 8259 JSON to stdout with empty stderr.",
    )
    return parser


def _emit(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        sys.stdout.write(_dump_json_strict(payload))
        return
    status = payload.get("status", "FAIL")
    action = payload.get("action", "unknown")
    sys.stdout.write(f"[{status}] rig-marketing-skills installer ({action}, target={payload.get('requested_target')})\n")
    for res in payload.get("results", []):
        sys.stdout.write(
            f"  - {res['target']}: {res['status']} (roots={res.get('install_roots', [])})\n"
        )
        for err in res.get("errors", []):
            sys.stdout.write(f"      ERROR: {err}\n")
    for err in payload.get("errors", []):
        sys.stdout.write(f"  ERROR: {err}\n")


def main(argv: list[str] | None = None) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    wants_json = "--json" in raw_argv

    parser = _build_parser()
    try:
        args = parser.parse_args(raw_argv)
    except InstallerError as exc:
        payload = {
            "status": "FAIL",
            "pack": PACK_NAME,
            "action": "parse",
            "requested_target": None,
            "targets": [],
            "results": [],
            "errors": [str(exc)],
            "gate_d": {"default_mode": "strict_drafts_only", "send_executed": False},
        }
        _emit(payload, wants_json)
        return 1

    action = "dry-run"
    if args.apply:
        action = "apply"
    elif args.verify:
        action = "verify"
    elif args.uninstall:
        action = "uninstall"

    explicit_mode: str | None = args.mode
    effective_mode = explicit_mode if explicit_mode is not None else "slim"

    try:
        home_raw = args.home if args.home is not None else os.environ.get("HOME", "")
        if not home_raw:
            raise InstallerError("Home directory not set (--home or $HOME required)")
        _reject_nul(home_raw, "--home")
        home = Path(home_raw)

        root_raw = args.root if args.root is not None else str(Path(__file__).resolve().parent.parent)
        _reject_nul(root_raw, "--root")
        repo_root = Path(root_raw).resolve()
        if not repo_root.is_dir():
            raise InstallerError(f"Repository root does not exist: {repo_root}")

        meta = _load_repo_metadata(repo_root)
        targets = _expand_targets(args.target)
    except InstallerError as exc:
        payload = {
            "status": "FAIL",
            "pack": PACK_NAME,
            "action": action,
            "requested_target": args.target,
            "mode": effective_mode if action in ("dry-run", "apply") else explicit_mode,
            "targets": [],
            "results": [],
            "errors": [str(exc)],
            "gate_d": {"default_mode": "strict_drafts_only", "send_executed": False},
        }
        _emit(payload, args.json)
        return 1

    results: list[dict[str, Any]] = []
    top_errors: list[str] = []

    for tgt in targets:
        try:
            if action in ("dry-run", "apply"):
                res = _apply_or_dry_run_target(
                    tgt, repo_root, home, meta, effective_mode, dry_run=(action == "dry-run")
                )
            elif action == "verify":
                res = _verify_target(tgt, home, meta, explicit_mode)
            else:
                res = _uninstall_target(tgt, home)
        except InstallerError as exc:
            res = {
                "target": tgt,
                "action": action,
                "mode": effective_mode if action in ("dry-run", "apply") else explicit_mode,
                "status": "FAIL",
                "install_roots": [],
                "errors": [str(exc)],
            }
        results.append(res)
        if res["status"] != "PASS":
            top_errors.extend(res.get("errors", []))

    overall_ok = all(r["status"] == "PASS" for r in results) and not top_errors
    payload = {
        "status": "PASS" if overall_ok else "FAIL",
        "schema_version": SCHEMA_VERSION,
        "pack": PACK_NAME,
        "version": PACK_VERSION,
        "action": action,
        "requested_target": args.target,
        "targets": targets,
        "mode": effective_mode if action in ("dry-run", "apply") else explicit_mode,
        "home": str(home),
        "source_root": str(repo_root),
        "results": results,
        "errors": top_errors,
        "gate_d": {
            "default_mode": "strict_drafts_only",
            "send_executed": False,
        },
    }
    _emit(payload, args.json)
    return 0 if overall_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

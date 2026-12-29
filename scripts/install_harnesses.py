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
  - slim (default for --dry-run/--apply): installs lightweight SKILL.md for all 25
    skills + grokobot-marketing/run.py + generated routing-metadata.json (25 skills,
    14 products, 16 verticals / 48 packages, 7 bots) + harness-native adapter assets.
  - full: installs complete skill trees for all 25 skills (skills/<slug>/**) +
    routing-metadata.json + harness-native adapter assets via strict hard copy (symlinks=False).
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
from typing import Any, Iterable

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
GROKOBOT_RUN_REL = "grokobot-marketing/run.py"
ASIDE_ROUTINE_REL = "grokobot-marketing/ROUTINE.md"
ASIDE_MANIFEST_REL = "grokobot-marketing/aside-manifest.json"

TARGET_EXTRA_PREFIXES: dict[str, tuple[str, ...]] = {
    "antigravity": (),
    "aside": (),
    "claude-code": (".claude/commands/",),
    "agentsroom": (),
    "codex": (".agents/skills/", ".codex/agents/", ".codex/commands/"),
}

TARGET_MANAGED_BLOCK_PATHS: dict[str, frozenset[str]] = {
    "antigravity": frozenset(),
    "aside": frozenset(),
    "claude-code": frozenset(),
    "agentsroom": frozenset(),
    "codex": frozenset({".codex/AGENTS.md"}),
}

_OS_SYSTEM_ANCESTOR_DIRS: frozenset[Path] = frozenset(
    {Path("/"), Path("/var"), Path("/tmp"), Path("/etc"), Path("/private")}
)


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
    try:
        with path.open("rb") as fh:
            while True:
                chunk = fh.read(65536)
                if not chunk:
                    break
                h.update(chunk)
    except OSError as exc:
        raise InstallerError(f"Failed hashing {path}: {exc}") from exc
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
    except (OSError, UnicodeError) as exc:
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
    if rel.startswith("/") or any(seg in ("", ".", "..") for seg in rel.split("/")):
        raise InstallerError(f"Path traversal forbidden in ledger: {rel!r}")
    p = Path(rel)
    if p.is_absolute() or not p.parts:
        raise InstallerError(f"Absolute or empty path forbidden in ledger: {rel!r}")
    if any(part in ("..", ".", "") for part in p.parts):
        raise InstallerError(f"Path traversal forbidden in ledger: {rel!r}")
    return p


def _validate_ledger_file_rel(rel: str) -> Path:
    """Validate a ledger['files'] relative path and forbid self-referencing the ledger file itself."""
    rel_p = _validate_rel_path(rel)
    if rel == LEDGER_FILENAME or rel_p.parts == (LEDGER_FILENAME,):
        raise InstallerError(f"Self-referencing ledger file entry forbidden in ledger files: {rel!r}")
    return rel_p


def _assert_no_symlink_components(path: Path, stop_at: Path) -> None:
    """Assert neither path nor any intermediate component below stop_at is a symlink.

    Does NOT inspect stop_at itself or its OS ancestors (e.g., /var -> /private/var).
    """
    if ".." in path.parts:
        raise InstallerError(f"Path traversal ('..') forbidden in path: {path}")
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


def _assert_ancestors_not_files(path: Path, stop_at: Path) -> None:
    """Assert neither path nor any existing ancestor component is a non-directory."""
    if ".." in path.parts:
        raise InstallerError(f"Path traversal ('..') forbidden in path: {path}")
    try:
        rel = path.relative_to(stop_at)
        cur = stop_at
        parts = rel.parts
    except ValueError:
        check_path = path if path.is_absolute() else (Path.cwd() / path)
        cur = Path(check_path.anchor) if check_path.anchor else Path("/")
        parts = check_path.parts[1:] if check_path.anchor else check_path.parts
    for part in parts:
        cur = cur / part
        try:
            if os.path.islink(cur):
                if cur.exists() and cur.is_dir():
                    continue
                raise InstallerError(
                    f"Planned directory component is a dangling symlink or symlink to non-directory: {cur}"
                )
            if cur.exists() and not cur.is_dir():
                raise InstallerError(f"Planned directory component exists as a non-directory: {cur}")
        except OSError as exc:
            raise InstallerError(f"Unable to inspect planned directory component {cur}: {exc}") from exc


def _assert_writable_path(path: Path, *, is_dir: bool = False) -> None:
    """Assert an existing path is writable (and searchable if directory), or its nearest existing ancestor is."""
    try:
        if path.exists():
            if is_dir or path.is_dir():
                if not os.access(path, os.W_OK | os.X_OK):
                    raise InstallerError(f"Destination path is not writable: {path}")
            else:
                if not os.access(path, os.W_OK):
                    raise InstallerError(f"Destination path is not writable: {path}")
            return
        cur = path.parent
        while not cur.exists() and cur.parent != cur:
            cur = cur.parent
        if not cur.exists() or not cur.is_dir() or not os.access(cur, os.W_OK | os.X_OK):
            raise InstallerError(f"Destination path is not writable: {path}")
    except InstallerError:
        raise
    except OSError as exc:
        raise InstallerError(f"Unable to check write permissions for {path}: {exc}") from exc


def _assert_planned_destinations_safe(
    base_dir: Path,
    rel_paths: Iterable[str],
    stop_at: Path,
) -> None:
    """Preflight EVERY planned destination path, its ancestors, and write permissions before dry-run or apply writes."""
    _assert_no_symlink_components(base_dir, stop_at)
    _assert_ancestors_not_files(base_dir, stop_at)
    if base_dir != stop_at:
        _assert_writable_path(base_dir, is_dir=True)
    checked_parents: set[Path] = set()
    for rel in sorted(rel_paths):
        dst = base_dir / _validate_rel_path(rel)
        _assert_no_symlink_components(dst, stop_at)
        parent = dst.parent
        if parent not in checked_parents:
            if parent != base_dir:
                _assert_ancestors_not_files(parent, stop_at)
            _assert_writable_path(parent, is_dir=True)
            checked_parents.add(parent)
        if not os.path.islink(dst) and dst.is_dir():
            raise InstallerError(f"Planned destination file exists as a directory: {dst}")
        _assert_writable_path(dst, is_dir=False)


def _assert_safe_confined_path(path: Path, base_dir: Path, stop_at: Path) -> None:
    """Assert path has no symlink components below stop_at/base_dir and resolves strictly under base_dir."""
    _assert_no_symlink_components(path, stop_at)
    _assert_no_symlink_components(path, base_dir)
    if os.path.islink(path):
        raise InstallerError(f"Symlink forbidden at path: {path}")
    try:
        resolved_base = base_dir.resolve()
        resolved_path = path.resolve()
    except OSError as exc:
        raise InstallerError(f"Failed resolving path {path}: {exc}") from exc
    if resolved_path == resolved_base or not resolved_path.is_relative_to(resolved_base):
        raise InstallerError(f"Path escapes confinement root {base_dir}: {path}")


def _scan_tree_for_symlinks(root: Path, label: str) -> list[str]:
    """Return list of symlink paths found at or anywhere inside root (including dangling links)."""
    found: list[str] = []
    try:
        if os.path.islink(root):
            found.append(f"{label}: symlink detected at root {root}")
            return found
        if not root.exists():
            return found
    except OSError as exc:
        found.append(f"{label}: unreadable directory during symlink scan ({exc})")
        return found

    def _on_walk_error(exc: OSError) -> None:
        found.append(f"{label}: unreadable directory during symlink scan ({exc})")

    for dirpath, dirnames, filenames in os.walk(root, followlinks=False, onerror=_on_walk_error):
        for name in sorted(dirnames):
            full = os.path.join(dirpath, name)
            try:
                if os.path.islink(full):
                    found.append(f"{label}: symlink directory detected at {full}")
            except OSError as exc:
                found.append(f"{label}: unreadable entry during symlink scan ({exc})")
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            try:
                if os.path.islink(full):
                    found.append(f"{label}: symlink file detected at {full}")
            except OSError as exc:
                found.append(f"{label}: unreadable entry during symlink scan ({exc})")
    return found


def _safe_mkdir(path: Path, stop_at: Path) -> None:
    if ".." in path.parts:
        raise InstallerError(f"Path traversal ('..') forbidden in directory path: {path}")
    _assert_no_symlink_components(path, stop_at)
    try:
        path.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise InstallerError(f"Failed creating directory {path}: {exc}") from exc
    if os.path.islink(path):
        raise InstallerError(f"Directory is a symlink: {path}")


def _safe_write_bytes(dst: Path, data: bytes, stop_at: Path, executable: bool = False) -> str:
    _assert_no_symlink_components(dst, stop_at)
    _safe_mkdir(dst.parent, stop_at)
    if os.path.islink(dst):
        raise InstallerError(f"Refusing to overwrite symlink: {dst}")
    try:
        dst.write_bytes(data)
        if executable:
            dst.chmod(0o755)
    except OSError as exc:
        raise InstallerError(f"Failed writing {dst}: {exc}") from exc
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
    try:
        data = src.read_bytes()
        dst.write_bytes(data)
        st_mode = os.lstat(src).st_mode & 0o777
        os.chmod(dst, st_mode)
    except OSError as exc:
        raise InstallerError(f"Failed copying {src} -> {dst}: {exc}") from exc
    return _sha256_bytes(data)


def _prune_empty_dirs(start_dir: Path, stop_at: Path) -> None:
    cur = start_dir
    try:
        resolved_stop = stop_at.resolve()
    except OSError:
        return
    while cur != stop_at:
        try:
            cur.relative_to(stop_at)
        except ValueError:
            break
        try:
            _assert_no_symlink_components(cur, stop_at)
        except InstallerError:
            break
        if os.path.islink(cur) or not cur.is_dir():
            break
        try:
            if not cur.resolve().is_relative_to(resolved_stop):
                break
            next(cur.iterdir())
            break  # non-empty
        except StopIteration:
            try:
                cur.rmdir()
            except OSError:
                break
            cur = cur.parent
        except OSError:
            break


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
    if mode in MODE_CHOICES:
        return list(meta["all_slugs"])
    raise InstallerError(f"Unsupported mode: {mode!r}")


def _collect_source_skill_files(
    repo_root: Path,
    slugs: list[str],
    mode: str = "full",
) -> list[tuple[str, Path]]:
    """Collect (relative_path_under_skills, src_path) for every file to install.

    In 'slim' mode, installs lightweight SKILL.md for every skill slug plus
    grokobot-marketing/run.py so all 25 skills are natively discoverable with a
    minimal footprint. In 'full' mode, installs every non-bytecode file under
    skills/<slug>/**. Aborts if any symlink exists anywhere in the source skill
    directories.
    """
    if mode not in MODE_CHOICES:
        raise InstallerError(f"Unsupported mode: {mode!r}")
    collected: list[tuple[str, Path]] = []
    skills_root = repo_root / "skills"
    for slug in slugs:
        sdir = skills_root / slug
        if os.path.islink(sdir) or not sdir.is_dir():
            raise InstallerError(f"Source skill directory invalid or symlinked: {sdir}")
        symlinks = _scan_tree_for_symlinks(sdir, f"source skills/{slug}")
        if symlinks:
            raise InstallerError("; ".join(symlinks))
        if mode == "slim":
            skill_md = sdir / "SKILL.md"
            if os.path.islink(skill_md) or not skill_md.is_file():
                raise InstallerError(f"Source SKILL.md missing or symlinked: {skill_md}")
            collected.append((f"{slug}/SKILL.md", skill_md))
            if slug == "grokobot-marketing":
                run_py = sdir / "run.py"
                if os.path.islink(run_py) or not run_py.is_file():
                    raise InstallerError(f"Source grokobot-marketing/run.py missing or symlinked: {run_py}")
                collected.append((f"{slug}/run.py", run_py))
            continue
        def _on_source_walk_error(exc: OSError) -> None:
            raise InstallerError(f"Unreadable source skill directory: {exc}") from exc

        for dirpath, dirnames, filenames in os.walk(sdir, followlinks=False, onerror=_on_source_walk_error):
            dirnames.sort()
            filenames.sort()
            for fname in filenames:
                if fname.endswith(".pyc") or "__pycache__" in Path(dirpath).parts:
                    continue
                full = Path(dirpath) / fname
                rel = full.relative_to(skills_root).as_posix()
                collected.append((rel, full))
    return collected


def _verify_skill_md(
    skill_md: Path,
    expected_slug: str,
    base_dir: Path,
    stop_at: Path,
) -> list[str]:
    errors: list[str] = []
    try:
        _assert_safe_confined_path(skill_md, base_dir, stop_at)
    except InstallerError as exc:
        return [str(exc)]
    if not skill_md.is_file():
        return [f"Missing SKILL.md for '{expected_slug}': {skill_md}"]
    try:
        text = skill_md.read_text(encoding="utf-8")
        fm = parse_frontmatter(text)
    except (OSError, UnicodeError, FrontmatterError) as exc:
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


def _verify_managed_block(agents_md: Path, entry: dict[str, Any], home: Path) -> list[str]:
    errors: list[str] = []
    try:
        _assert_safe_confined_path(agents_md, home, home)
    except InstallerError as exc:
        return [str(exc)]
    if not agents_md.is_file():
        return [f"Missing managed AGENTS.md: {agents_md}"]
    try:
        text = agents_md.read_text(encoding="utf-8")
    except (OSError, UnicodeError) as exc:
        return [f"Failed reading {agents_md}: {exc}"]
    start_marker = entry.get("start_marker")
    end_marker = entry.get("end_marker")
    expected_sha = entry.get("block_sha256")
    if start_marker != MANAGED_START:
        return [
            f"{agents_md}: invalid managed block start_marker (expected {MANAGED_START!r}, got {start_marker!r})"
        ]
    if end_marker != MANAGED_END:
        return [
            f"{agents_md}: invalid managed block end_marker (expected {MANAGED_END!r}, got {end_marker!r})"
        ]
    if not isinstance(expected_sha, str) or not expected_sha:
        return [f"{agents_md}: invalid managed block block_sha256"]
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
    if actual_sha != expected_sha:
        errors.append(
            f"{agents_md}: managed block SHA-256 mismatch (expected {expected_sha}, got {actual_sha})"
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
    if "ASIDE_SKILLS_DIR" in os.environ:
        env_override = os.environ["ASIDE_SKILLS_DIR"]
        _reject_nul(env_override, "ASIDE_SKILLS_DIR")
        if not env_override.strip():
            raise InstallerError("aside: ASIDE_SKILLS_DIR must not be empty or whitespace-only")
        override_path = Path(env_override)
        if ".." in override_path.parts:
            raise InstallerError(f"aside: ASIDE_SKILLS_DIR must not contain '..' path segments: {override_path}")
        if os.path.islink(override_path):
            raise InstallerError(f"aside: ASIDE_SKILLS_DIR is a symlink: {override_path}")
        try:
            override_path.relative_to(home)
            stop_at = home
        except ValueError:
            check_path = override_path if override_path.is_absolute() else (Path.cwd() / override_path)
            cur = Path(check_path.anchor) if check_path.anchor else Path("/")
            for part in (check_path.parts[1:] if check_path.anchor else check_path.parts):
                cur = cur / part
                if cur not in _OS_SYSTEM_ANCESTOR_DIRS and os.path.islink(cur):
                    raise InstallerError(
                        f"aside: ASIDE_SKILLS_DIR ancestor component is a symlink: {cur}"
                    )
                if not os.path.islink(cur) and cur.exists() and not cur.is_dir():
                    raise InstallerError(
                        f"aside: Planned directory component exists as a non-directory: {cur}"
                    )
            stop_at = override_path.parent
        _assert_no_symlink_components(override_path, stop_at)
        _assert_ancestors_not_files(override_path, stop_at)
        return [override_path], stop_at

    aside_base = home / ".aside"
    users_dir = aside_base / "u"
    if os.path.islink(aside_base):
        raise InstallerError(f"aside: symlink detected at {aside_base}")
    if os.path.islink(users_dir):
        raise InstallerError(f"aside: symlink detected at {users_dir}")
    _assert_ancestors_not_files(users_dir, home)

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
            if skills_dir.exists() and not skills_dir.is_dir():
                raise InstallerError(
                    f"aside: Planned directory component exists as a non-directory: {skills_dir}"
                )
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


def _plan_stale_ledger_cleanup(
    install_root: Path,
    home: Path,
    stop_at: Path,
    target: str,
    new_files: set[str],
    new_extra: set[str],
) -> tuple[list[Path], list[Path]]:
    """Validate all stale files from a previous ledger BEFORE mutating disk.

    Raises InstallerError on any symlink component, path traversal, prefix escape,
    or malformed ledger structure so external files can never be deleted.
    """
    if install_root.exists() or os.path.islink(install_root):
        _assert_no_symlink_components(install_root, stop_at)
    ledger_path = install_root / LEDGER_FILENAME
    _assert_no_symlink_components(ledger_path, stop_at)
    if os.path.islink(ledger_path):
        raise InstallerError(f"{target}: refusing to read symlinked ledger: {ledger_path}")
    if not ledger_path.is_file():
        return [], []

    old = _load_json_strict(ledger_path)
    if not isinstance(old, dict) or old.get("pack") != PACK_NAME:
        raise InstallerError(f"{target}: existing ledger at {ledger_path} is invalid or foreign")

    if "files" not in old or not isinstance(old["files"], dict):
        raise InstallerError(f"{target}: existing ledger files field missing or not an object")
    old_files = old["files"]

    stale_files: list[Path] = []
    for rel in sorted(old_files.keys(), key=str):
        if not isinstance(rel, str):
            raise InstallerError(f"{target}: invalid non-string file path in ledger: {rel!r}")
        rel_p = _validate_ledger_file_rel(rel)
        if rel in new_files:
            continue
        target_f = install_root / rel_p
        _assert_safe_confined_path(target_f, install_root, stop_at)
        if target_f.is_file():
            _assert_writable_path(target_f.parent, is_dir=True)
            stale_files.append(target_f)

    if "extra_files" not in old or not isinstance(old["extra_files"], dict):
        raise InstallerError(f"{target}: existing ledger extra_files field missing or not an object")
    old_extra = old["extra_files"]

    if "managed_blocks" not in old or not isinstance(old["managed_blocks"], list):
        raise InstallerError(f"{target}: existing ledger managed_blocks field missing or not a list")

    allowed_prefixes = TARGET_EXTRA_PREFIXES[target]
    stale_extra: list[Path] = []
    for rel in sorted(old_extra.keys(), key=str):
        if not isinstance(rel, str):
            raise InstallerError(f"{target}: invalid non-string extra_file path in ledger: {rel!r}")
        if rel in new_extra:
            continue
        rel_p = _validate_rel_path(rel)
        if not allowed_prefixes or not any(rel.startswith(pfx) for pfx in allowed_prefixes):
            raise InstallerError(
                f"{target}: stale extra_file outside allowed prefixes {allowed_prefixes}: {rel!r}"
            )
        target_f = home / rel_p
        _assert_safe_confined_path(target_f, home, home)
        if target_f.is_file():
            _assert_writable_path(target_f.parent, is_dir=True)
            stale_extra.append(target_f)

    return stale_files, stale_extra


def _execute_stale_ledger_cleanup(
    stale_files: list[Path],
    stale_extra: list[Path],
    install_root: Path,
    home: Path,
) -> None:
    for target_f in stale_files:
        if os.path.islink(target_f):
            raise InstallerError(f"Refusing to unlink symlink during stale cleanup: {target_f}")
        if target_f.is_file():
            try:
                target_f.unlink()
            except OSError as exc:
                raise InstallerError(f"Failed removing stale file {target_f}: {exc}") from exc
            _prune_empty_dirs(target_f.parent, install_root)

    for target_f in stale_extra:
        if os.path.islink(target_f):
            raise InstallerError(f"Refusing to unlink symlink during stale cleanup: {target_f}")
        if target_f.is_file():
            try:
                target_f.unlink()
            except OSError as exc:
                raise InstallerError(f"Failed removing stale extra file {target_f}: {exc}") from exc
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
    src_files = _collect_source_skill_files(repo_root, slugs, mode=mode)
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
        planned_slugs = _expected_skills_for_mode(meta, mode)
        planned_files = {rel for rel, _ in _collect_source_skill_files(repo_root, planned_slugs, mode=mode)} | {ROUTING_META_REL}
        cleanup_plans: dict[Path, tuple[list[Path], list[Path]]] = {}
        for d in dirs:
            _assert_planned_destinations_safe(d, planned_files | {LEDGER_FILENAME}, home)
            cleanup_plans[d] = _plan_stale_ledger_cleanup(d, home, home, "antigravity", planned_files, set())
        for d in dirs:
            stale_files, stale_extra = cleanup_plans[d]
            slugs, files_map = _install_skill_tree(repo_root, meta, d, home, mode, dry_run)
            if not dry_run:
                _execute_stale_ledger_cleanup(stale_files, stale_extra, d, home)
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

        planned_slugs = _expected_skills_for_mode(meta, mode)
        planned_files = (
            {rel for rel, _ in _collect_source_skill_files(repo_root, planned_slugs, mode=mode)}
            | {ROUTING_META_REL, ASIDE_ROUTINE_REL, ASIDE_MANIFEST_REL}
        )

        cleanup_plans: dict[Path, tuple[list[Path], list[Path]]] = {}
        for d in dirs:
            _assert_planned_destinations_safe(d, planned_files | {LEDGER_FILENAME}, stop_at)
            if d.exists():
                symlinks = _scan_tree_for_symlinks(d, "aside")
                if symlinks:
                    raise InstallerError("; ".join(symlinks))
            cleanup_plans[d] = _plan_stale_ledger_cleanup(d, home, stop_at, "aside", planned_files, set())

        for d in dirs:
            stale_files, stale_extra = cleanup_plans[d]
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
                _execute_stale_ledger_cleanup(stale_files, stale_extra, d, home)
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
        cmds_dst_dir = home / ".claude" / "commands"
        _assert_no_symlink_components(skills_dir, home)
        _assert_no_symlink_components(cmds_dst_dir, home)
        cmds_src_dir = repo_root / "adapters/claude-code/commands"
        cmd_files = sorted(p for p in cmds_src_dir.glob("*.md") if p.is_file())
        if not cmd_files:
            raise InstallerError(f"No Claude Code commands found under {cmds_src_dir}")

        planned_slugs = _expected_skills_for_mode(meta, mode)
        planned_files = {rel for rel, _ in _collect_source_skill_files(repo_root, planned_slugs, mode=mode)} | {ROUTING_META_REL}
        planned_extra = {f".claude/commands/{p.name}" for p in cmd_files}
        _assert_planned_destinations_safe(skills_dir, planned_files | {LEDGER_FILENAME}, home)
        _assert_planned_destinations_safe(home, planned_extra, home)
        stale_files, stale_extra = _plan_stale_ledger_cleanup(
            skills_dir, home, home, "claude-code", planned_files, planned_extra
        )

        slugs, files_map = _install_skill_tree(repo_root, meta, skills_dir, home, mode, dry_run)
        extra_files: dict[str, str] = {}
        for src in cmd_files:
            rel_home = f".claude/commands/{src.name}"
            if dry_run:
                extra_files[rel_home] = _sha256_file(src)
            else:
                extra_files[rel_home] = _safe_copy_file(src, home / rel_home, home)
        if not dry_run:
            _execute_stale_ledger_cleanup(stale_files, stale_extra, skills_dir, home)
            _write_ledger(skills_dir, home, "claude-code", mode, repo_root, slugs, files_map, extra_files, [])
        result["install_roots"].append(str(skills_dir))
        result["file_count"] = len(files_map)
        result["extra_file_count"] = len(extra_files)
        return result

    if target == "agentsroom":
        lib_dir = home / ".agentsroom" / "libraries"
        _assert_planned_destinations_safe(lib_dir, {"rig-marketing-skills.json", LEDGER_FILENAME}, home)
        src_lib = repo_root / "adapters/agentsroom/agentsroom-library.json"
        lib_data = _load_json_strict(src_lib)
        hydrated = dict(lib_data)
        hydrated["installed_from"] = str(repo_root)
        hydrated["mode"] = mode
        hydrated["installed_at"] = _utc_now()
        hydrated_bytes = _dump_json_strict(hydrated).encode("utf-8")

        files_map = {"rig-marketing-skills.json": _sha256_bytes(hydrated_bytes)}
        skills_in_lib = sorted(s["slug"] for s in lib_data.get("skills", []))
        stale_files, stale_extra = _plan_stale_ledger_cleanup(
            lib_dir, home, home, "agentsroom", set(files_map), set()
        )
        if not dry_run:
            _safe_write_bytes(lib_dir / "rig-marketing-skills.json", hydrated_bytes, home)
            _execute_stale_ledger_cleanup(stale_files, stale_extra, lib_dir, home)
            _write_ledger(lib_dir, home, "agentsroom", mode, repo_root, skills_in_lib, files_map, {}, [])
        result["install_roots"].append(str(lib_dir))
        result["file_count"] = len(files_map)
        return result

    if target == "codex":
        codex_skills_dir = home / ".codex" / "skills"
        agents_skills_dir = home / ".agents" / "skills"
        codex_agents_dst = home / ".codex" / "agents"
        codex_cmds_dst = home / ".codex" / "commands"
        _assert_no_symlink_components(codex_skills_dir, home)
        _assert_no_symlink_components(agents_skills_dir, home)
        _assert_no_symlink_components(codex_agents_dst, home)
        _assert_no_symlink_components(codex_cmds_dst, home)
        codex_agents_dir = repo_root / "adapters/codex/agents"
        cmds_src_dir = repo_root / "adapters/claude-code/commands"

        toml_files = sorted(p for p in codex_agents_dir.glob("*.toml") if p.is_file())
        if len(toml_files) != 7:
            raise InstallerError(f"Expected 7 Codex agent TOMLs under {codex_agents_dir}, found {len(toml_files)}")
        for tf in toml_files:
            try:
                tomllib.loads(tf.read_text(encoding="utf-8"))
            except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
                raise InstallerError(f"Invalid TOML in {tf}: {exc}") from exc

        cmd_files = sorted(p for p in cmds_src_dir.glob("*.md") if p.is_file())
        if not cmd_files:
            raise InstallerError(f"No slash commands found under {cmds_src_dir}")

        # Validate AGENTS.md & stale ledger BEFORE mutating disk
        agents_md_path = home / ".codex" / "AGENTS.md"
        _assert_safe_confined_path(agents_md_path, home, home)
        _assert_ancestors_not_files(agents_md_path.parent, home)
        if agents_md_path.exists() and not agents_md_path.is_file():
            raise InstallerError(f"codex: {agents_md_path} exists and is not a regular file")
        _assert_writable_path(agents_md_path, is_dir=False)
        if not agents_md_path.exists():
            _assert_writable_path(agents_md_path.parent, is_dir=True)
        if agents_md_path.is_file():
            try:
                existing_text: str | None = agents_md_path.read_text(encoding="utf-8")
            except (OSError, UnicodeError) as exc:
                raise InstallerError(f"Failed reading {agents_md_path}: {exc}") from exc
        else:
            existing_text = None
        block = _build_codex_managed_block(repo_root, mode)
        new_agents_text, created_now = _upsert_managed_block(existing_text, block)

        planned_slugs = _expected_skills_for_mode(meta, mode)
        planned_files = {rel for rel, _ in _collect_source_skill_files(repo_root, planned_slugs, mode=mode)} | {ROUTING_META_REL}
        planned_extra = (
            {f".agents/skills/{rel}" for rel in planned_files}
            | {f".codex/agents/{tf.name}" for tf in toml_files}
            | {f".codex/commands/{cf.name}" for cf in cmd_files}
        )
        _assert_planned_destinations_safe(codex_skills_dir, planned_files | {LEDGER_FILENAME}, home)
        _assert_planned_destinations_safe(agents_skills_dir, planned_files, home)
        _assert_planned_destinations_safe(home, planned_extra, home)
        stale_files, stale_extra = _plan_stale_ledger_cleanup(
            codex_skills_dir, home, home, "codex", planned_files, planned_extra
        )

        # Preserve original created_file flag across repeated --apply runs (never follow symlinked .codex/skills)
        created_file = created_now
        prev_ledger_path = codex_skills_dir / LEDGER_FILENAME
        if prev_ledger_path.is_file() and not os.path.islink(prev_ledger_path):
            try:
                prev_ledger = _load_json_strict(prev_ledger_path)
                if isinstance(prev_ledger, dict):
                    prev_mblocks = prev_ledger.get("managed_blocks", [])
                    if isinstance(prev_mblocks, list):
                        for mb in prev_mblocks:
                            if (
                                isinstance(mb, dict)
                                and mb.get("path") == ".codex/AGENTS.md"
                                and isinstance(mb.get("created_file"), bool)
                            ):
                                created_file = mb["created_file"]
            except InstallerError:
                pass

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
            _execute_stale_ledger_cleanup(stale_files, stale_extra, codex_skills_dir, home)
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
    repo_root: Path,
    home: Path,
    stop_at: Path,
    expected_target: str,
    explicit_mode: str | None,
    meta: dict[str, Any],
    verify_skills: bool = True,
) -> tuple[dict[str, Any] | None, list[str]]:
    errors: list[str] = []
    try:
        _assert_no_symlink_components(install_root, stop_at)
    except InstallerError as exc:
        return None, [f"{expected_target}: {exc}"]
    ledger_path = install_root / LEDGER_FILENAME
    try:
        _assert_safe_confined_path(ledger_path, install_root, stop_at)
    except InstallerError as exc:
        return None, [f"{expected_target}: {exc}"]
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
    if ledger.get("symlinks_allowed") is not False:
        errors.append(f"{expected_target}: ledger symlinks_allowed must be strictly false")
    expected_skill_count = len(meta["all_slugs"])
    if type(ledger.get("skill_count")) is not int or ledger.get("skill_count") != expected_skill_count:
        errors.append(
            f"{expected_target}: ledger skill_count must be {expected_skill_count} (got {ledger.get('skill_count')!r})"
        )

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

    # Verify files checksums with full intermediate symlink + confinement enforcement
    files_map = ledger.get("files")
    if not isinstance(files_map, dict) or not files_map:
        errors.append(f"{expected_target}: ledger files map missing or empty")
    else:
        for rel, expected_sha in sorted(files_map.items(), key=lambda kv: str(kv[0])):
            if not isinstance(rel, str) or not isinstance(expected_sha, str):
                errors.append(f"{expected_target}: ledger files entry must map str -> str: {rel!r}")
                continue
            try:
                rel_p = _validate_ledger_file_rel(rel)
            except InstallerError as exc:
                errors.append(f"{expected_target}: {exc}")
                continue
            fpath = install_root / rel_p
            try:
                _assert_safe_confined_path(fpath, install_root, stop_at)
            except InstallerError as exc:
                errors.append(f"{expected_target}: {exc}")
                continue
            if not fpath.is_file():
                errors.append(f"{expected_target}: missing installed file: {fpath}")
                continue
            try:
                actual_sha = _sha256_file(fpath)
            except InstallerError as exc:
                errors.append(f"{expected_target}: {exc}")
                continue
            if actual_sha != expected_sha:
                errors.append(
                    f"{expected_target}: SHA-256 mismatch for {rel} (expected {expected_sha}, got {actual_sha})"
                )

    # Verify extra_files checksums with target-owned prefix + symlink + confinement enforcement
    if "extra_files" not in ledger or not isinstance(ledger["extra_files"], dict):
        errors.append(f"{expected_target}: ledger extra_files missing or not an object")
    else:
        extra_map = ledger["extra_files"]
        allowed_prefixes = TARGET_EXTRA_PREFIXES.get(expected_target, ())
        if extra_map and not allowed_prefixes:
            errors.append(f"{expected_target}: extra_files not permitted for target '{expected_target}'")
        for rel, expected_sha in sorted(extra_map.items(), key=lambda kv: str(kv[0])):
            if not isinstance(rel, str) or not isinstance(expected_sha, str):
                errors.append(f"{expected_target}: ledger extra_files entry must map str -> str: {rel!r}")
                continue
            try:
                rel_p = _validate_rel_path(rel)
            except InstallerError as exc:
                errors.append(f"{expected_target}: {exc}")
                continue
            if not allowed_prefixes:
                continue
            if not any(rel.startswith(pfx) for pfx in allowed_prefixes):
                errors.append(
                    f"{expected_target}: extra_file path outside allowed prefixes {allowed_prefixes}: {rel!r}"
                )
                continue
            fpath = home / rel_p
            try:
                _assert_safe_confined_path(fpath, home, home)
            except InstallerError as exc:
                errors.append(f"{expected_target}: {exc}")
                continue
            if not fpath.is_file():
                errors.append(f"{expected_target}: missing installed extra file: {fpath}")
                continue
            try:
                actual_sha = _sha256_file(fpath)
            except InstallerError as exc:
                errors.append(f"{expected_target}: {exc}")
                continue
            if actual_sha != expected_sha:
                errors.append(
                    f"{expected_target}: SHA-256 mismatch for extra file {rel} (expected {expected_sha}, got {actual_sha})"
                )

    # Verify managed_blocks structure & target ownership
    allowed_mb = TARGET_MANAGED_BLOCK_PATHS.get(expected_target, frozenset())
    if "managed_blocks" not in ledger or not isinstance(ledger["managed_blocks"], list):
        errors.append(f"{expected_target}: ledger managed_blocks missing or not a list")
    else:
        mblocks = ledger["managed_blocks"]
        if mblocks and not allowed_mb:
            errors.append(f"{expected_target}: managed_blocks not permitted for target '{expected_target}'")
        seen_mb_paths: set[str] = set()
        for mb in mblocks:
            if not isinstance(mb, dict):
                errors.append(f"{expected_target}: managed_blocks entry must be an object")
                continue
            mb_rel = mb.get("path")
            if not isinstance(mb_rel, str):
                errors.append(f"{expected_target}: managed_blocks entry path must be a string")
                continue
            if mb_rel in seen_mb_paths:
                errors.append(f"{expected_target}: duplicate managed_blocks entry for path {mb_rel!r}")
                continue
            seen_mb_paths.add(mb_rel)
            if allowed_mb and mb_rel not in allowed_mb:
                errors.append(
                    f"{expected_target}: managed_blocks path not permitted for target '{expected_target}': {mb_rel!r}"
                )
            if not isinstance(mb.get("created_file"), bool):
                errors.append(f"{expected_target}: managed_blocks created_file must be a boolean")

    # Verify expected skills and SKILL.md frontmatter
    if verify_skills and ledger_mode in MODE_CHOICES:
        expected_skills = _expected_skills_for_mode(meta, ledger_mode)
        recorded_skills = ledger.get("skills")
        if (
            not isinstance(recorded_skills, list)
            or not all(isinstance(s, str) for s in recorded_skills)
            or recorded_skills != expected_skills
        ):
            errors.append(
                f"{expected_target}: recorded skills count/set mismatch for mode '{ledger_mode}' "
                f"(expected {len(expected_skills)}, got {len(recorded_skills) if isinstance(recorded_skills, list) else 'invalid'})"
            )
        files_map_recorded = ledger.get("files") if isinstance(ledger.get("files"), dict) else {}
        for slug in expected_skills:
            skill_rel = f"{slug}/SKILL.md"
            if skill_rel not in files_map_recorded:
                errors.append(f"{expected_target}: ledger files missing required entry '{skill_rel}'")
            errors.extend(_verify_skill_md(install_root / slug / "SKILL.md", slug, install_root, stop_at))
        if ROUTING_META_REL not in files_map_recorded:
            errors.append(f"{expected_target}: ledger files missing required entry '{ROUTING_META_REL}'")
        if GROKOBOT_RUN_REL not in files_map_recorded:
            errors.append(f"{expected_target}: ledger files missing required entry '{GROKOBOT_RUN_REL}'")
        try:
            expected_mode_files = _collect_source_skill_files(repo_root, expected_skills, mode=ledger_mode)
        except InstallerError as exc:
            errors.append(f"{expected_target}: {exc}")
        else:
            expected_files_set = {rel for rel, _ in expected_mode_files} | {ROUTING_META_REL}
            if expected_target == "aside":
                expected_files_set |= {ASIDE_ROUTINE_REL, ASIDE_MANIFEST_REL}
            if ledger_mode == "full":
                for rel, _ in expected_mode_files:
                    if rel not in files_map_recorded:
                        errors.append(
                            f"{expected_target}: full-mode ledger files missing required entry '{rel}'"
                        )
            unexpected_files = sorted(k for k in files_map_recorded if k not in expected_files_set)
            if unexpected_files:
                errors.append(
                    f"{expected_target}: unexpected non-canonical file(s) in ledger files: "
                    f"{', '.join(str(k) for k in unexpected_files)}"
                )
        run_py_path = install_root / _validate_rel_path(GROKOBOT_RUN_REL)
        try:
            _assert_safe_confined_path(run_py_path, install_root, stop_at)
        except InstallerError as exc:
            errors.append(f"{expected_target}: {exc}")
        else:
            if not run_py_path.is_file():
                errors.append(f"{expected_target}: missing {GROKOBOT_RUN_REL} at {run_py_path}")
        # Verify routing-metadata.json
        rm_path = install_root / _validate_rel_path(ROUTING_META_REL)
        try:
            _assert_safe_confined_path(rm_path, install_root, stop_at)
        except InstallerError as exc:
            errors.append(f"{expected_target}: {exc}")
        else:
            if not rm_path.is_file():
                errors.append(f"{expected_target}: missing routing-metadata.json at {rm_path}")
            else:
                try:
                    rm_data = _load_json_strict(rm_path)
                    if not isinstance(rm_data, dict):
                        errors.append(f"{expected_target}: routing-metadata.json root must be an object")
                    else:
                        counts = rm_data.get("counts")
                        if (
                            not isinstance(counts, dict)
                            or counts.get("skills") != 25
                            or counts.get("products") != 14
                            or counts.get("bots") != 7
                        ):
                            errors.append(f"{expected_target}: routing-metadata.json counts mismatch: {counts}")
                        rm_gd = rm_data.get("gate_d")
                        if not isinstance(rm_gd, dict) or rm_gd.get("send_executed") is not False:
                            errors.append(
                                f"{expected_target}: routing-metadata.json gate_d.send_executed must be false"
                            )
                except InstallerError as exc:
                    errors.append(f"{expected_target}: invalid routing-metadata.json: {exc}")

    return ledger, errors


def _verify_target(
    target: str,
    repo_root: Path,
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
            ledger, errs = _verify_ledger_common(
                d, repo_root, home, home, "antigravity", explicit_mode, meta, verify_skills=True
            )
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
            ledger, errs = _verify_ledger_common(
                d, repo_root, home, stop_at, "aside", explicit_mode, meta, verify_skills=True
            )
            if ledger and detected_mode is None:
                detected_mode = ledger.get("mode")
            errors.extend(errs)
            if ledger:
                aside_files = ledger.get("files") if isinstance(ledger.get("files"), dict) else {}
                if ASIDE_ROUTINE_REL not in aside_files:
                    errors.append(f"aside: ledger files missing required entry '{ASIDE_ROUTINE_REL}'")
                if ASIDE_MANIFEST_REL not in aside_files:
                    errors.append(f"aside: ledger files missing required entry '{ASIDE_MANIFEST_REL}'")
            # Also verify installed ROUTINE.md frontmatter & manifest.json
            routine_p = d / _validate_rel_path(ASIDE_ROUTINE_REL)
            try:
                _assert_safe_confined_path(routine_p, d, stop_at)
            except InstallerError as exc:
                errors.append(f"aside: {exc}")
            else:
                if routine_p.is_file():
                    try:
                        rfm = parse_frontmatter(routine_p.read_text(encoding="utf-8"))
                        if rfm.get("name") != "rig-marketing-routine":
                            errors.append(f"aside: ROUTINE.md unexpected name {rfm.get('name')!r}")
                    except (OSError, UnicodeError, FrontmatterError) as exc:
                        errors.append(f"aside: invalid ROUTINE.md frontmatter: {exc}")
                else:
                    errors.append(f"aside: missing ROUTINE.md at {routine_p}")
            manifest_p = d / _validate_rel_path(ASIDE_MANIFEST_REL)
            try:
                _assert_safe_confined_path(manifest_p, d, stop_at)
            except InstallerError as exc:
                errors.append(f"aside: {exc}")
            else:
                if manifest_p.is_file():
                    try:
                        mdata = _load_json_strict(manifest_p)
                        if not isinstance(mdata, dict) or mdata.get("symlinks_allowed") is not False:
                            errors.append("aside: aside-manifest.json symlinks_allowed must be false")
                    except InstallerError as exc:
                        errors.append(f"aside: invalid aside-manifest.json: {exc}")
                else:
                    errors.append(f"aside: missing aside-manifest.json at {manifest_p}")

    elif target == "claude-code":
        skills_dir = home / ".claude" / "skills"
        verified_roots.append(str(skills_dir))
        ledger, errs = _verify_ledger_common(
            skills_dir, repo_root, home, home, "claude-code", explicit_mode, meta, verify_skills=True
        )
        if ledger and detected_mode is None:
            detected_mode = ledger.get("mode")
        errors.extend(errs)
        if ledger:
            extra_files = ledger.get("extra_files")
            if not isinstance(extra_files, dict):
                errors.append("claude-code: ledger extra_files missing or not an object")
            else:
                cmd_entries = sorted(
                    k
                    for k in extra_files
                    if isinstance(k, str) and k.startswith(".claude/commands/")
                )
                if not cmd_entries:
                    errors.append("claude-code: no slash commands recorded in ledger extra_files")
                cmds_src_dir = repo_root / "adapters/claude-code/commands"
                expected_cmd_names = sorted(
                    p.name for p in cmds_src_dir.glob("*.md") if p.is_file()
                )
                if not expected_cmd_names:
                    errors.append(f"claude-code: no canonical slash commands found in {cmds_src_dir}")
                else:
                    expected_cmd_keys = [f".claude/commands/{cname}" for cname in expected_cmd_names]
                    for expected_key in expected_cmd_keys:
                        if expected_key not in extra_files:
                            errors.append(
                                f"claude-code: missing required slash command in ledger extra_files: {expected_key}"
                            )
                    if cmd_entries != expected_cmd_keys:
                        unexpected_cmds = sorted(set(cmd_entries) - set(expected_cmd_keys))
                        if unexpected_cmds:
                            errors.append(
                                f"claude-code: unexpected non-canonical slash command(s) in ledger extra_files: {', '.join(unexpected_cmds)}"
                            )
                    unexpected_extra = sorted(
                        str(k) for k in extra_files if k not in set(expected_cmd_keys) and k not in set(cmd_entries)
                    )
                    if unexpected_extra:
                        errors.append(
                            f"claude-code: unexpected non-canonical entry(ies) in ledger extra_files: {', '.join(unexpected_extra)}"
                        )

    elif target == "agentsroom":
        lib_dir = home / ".agentsroom" / "libraries"
        verified_roots.append(str(lib_dir))
        ledger, errs = _verify_ledger_common(
            lib_dir, repo_root, home, home, "agentsroom", explicit_mode, meta, verify_skills=False
        )
        if ledger and detected_mode is None:
            detected_mode = ledger.get("mode")
        errors.extend(errs)
        if ledger:
            if ledger.get("skills") != meta["all_slugs"]:
                errors.append("agentsroom: ledger skills list mismatch with canonical 25 skills")
            ar_files = ledger.get("files") if isinstance(ledger.get("files"), dict) else {}
            if "rig-marketing-skills.json" not in ar_files:
                errors.append("agentsroom: ledger files missing required entry 'rig-marketing-skills.json'")
            unexpected_ar_files = sorted(str(k) for k in ar_files if k != "rig-marketing-skills.json")
            if unexpected_ar_files:
                errors.append(
                    f"agentsroom: unexpected non-canonical file(s) in ledger files: {', '.join(unexpected_ar_files)}"
                )
        lib_file = lib_dir / "rig-marketing-skills.json"
        try:
            _assert_safe_confined_path(lib_file, lib_dir, home)
        except InstallerError as exc:
            errors.append(f"agentsroom: {exc}")
        else:
            if lib_file.is_file():
                try:
                    ldata = _load_json_strict(lib_file)
                    if not isinstance(ldata, dict):
                        errors.append("agentsroom: library JSON root must be an object")
                    else:
                        lskills = ldata.get("skills")
                        lbots = ldata.get("bots")
                        lprods = ldata.get("products")
                        if ldata.get("skill_count") != 25 or not isinstance(lskills, list) or len(lskills) != 25:
                            errors.append("agentsroom: library must contain 25 skills")
                        else:
                            actual_lib_slugs = sorted(
                                s.get("slug")
                                for s in lskills
                                if isinstance(s, dict) and isinstance(s.get("slug"), str)
                            )
                            if actual_lib_slugs != meta["all_slugs"]:
                                errors.append(
                                    "agentsroom: library skills list mismatch with canonical 25 skills"
                                )
                        expected_bot_ids = sorted(b["bot_id"] for b in meta["roster"]["bots"])
                        if ldata.get("bot_count") != 7 or not isinstance(lbots, list) or len(lbots) != 7:
                            errors.append("agentsroom: library must contain 7 bots")
                        else:
                            actual_bot_ids = sorted(
                                b.get("bot_id")
                                for b in lbots
                                if isinstance(b, dict) and isinstance(b.get("bot_id"), str)
                            )
                            if actual_bot_ids != expected_bot_ids:
                                errors.append(
                                    "agentsroom: library bots list mismatch with canonical 7 bots"
                                )
                        expected_product_slugs = sorted(p["slug"] for p in meta["catalog"]["products"])
                        if ldata.get("product_count") != 14 or not isinstance(lprods, list) or len(lprods) != 14:
                            errors.append("agentsroom: library must contain 14 products")
                        else:
                            actual_product_slugs = sorted(
                                p.get("slug")
                                for p in lprods
                                if isinstance(p, dict) and isinstance(p.get("slug"), str)
                            )
                            if actual_product_slugs != expected_product_slugs:
                                errors.append(
                                    "agentsroom: library products list mismatch with canonical 14 products"
                                )
                        if ldata.get("vertical_count") != 16 or ldata.get("package_count") != 48:
                            errors.append("agentsroom: library must contain 16 verticals / 48 packages")
                        gd = ldata.get("gate_d")
                        if (
                            not isinstance(gd, dict)
                            or gd.get("send_executed_default") is not False
                            or gd.get("allow_bypass") is not False
                        ):
                            errors.append("agentsroom: invalid gate_d policy in library JSON")
                except InstallerError as exc:
                    errors.append(f"agentsroom: invalid library JSON: {exc}")
            else:
                errors.append(f"agentsroom: missing library JSON at {lib_file}")

    elif target == "codex":
        skills_dir = home / ".codex" / "skills"
        agents_skills_dir = home / ".agents" / "skills"
        verified_roots.extend([str(skills_dir), str(agents_skills_dir)])
        ledger, errs = _verify_ledger_common(
            skills_dir, repo_root, home, home, "codex", explicit_mode, meta, verify_skills=True
        )
        if ledger and detected_mode is None:
            detected_mode = ledger.get("mode")
        errors.extend(errs)
        if ledger:
            lmode = ledger.get("mode")
            if lmode in MODE_CHOICES:
                for slug in _expected_skills_for_mode(meta, lmode):
                    errors.extend(
                        _verify_skill_md(agents_skills_dir / slug / "SKILL.md", slug, agents_skills_dir, home)
                    )
            extra_files = ledger.get("extra_files")
            if not isinstance(extra_files, dict):
                errors.append("codex: ledger extra_files missing or not an object")
            else:
                # Verify .agents/skills/ mirror parity for every file recorded in ledger["files"]
                files_map = ledger.get("files")
                if isinstance(files_map, dict):
                    for rel, expected_sha in sorted(files_map.items(), key=lambda kv: str(kv[0])):
                        if not isinstance(rel, str):
                            continue
                        mirror_key = f".agents/skills/{rel}"
                        if mirror_key not in extra_files:
                            errors.append(
                                f"codex: missing .agents/skills mirror entry in ledger extra_files: {mirror_key}"
                            )
                        elif isinstance(expected_sha, str) and extra_files[mirror_key] != expected_sha:
                            errors.append(
                                f"codex: .agents/skills mirror SHA-256 mismatch in ledger for {rel}"
                            )

                # Verify all 7 canonical installed Codex TOMLs with strict path & symlink confinement
                agents_dir = home / ".codex" / "agents"
                codex_agents_src_dir = repo_root / "adapters/codex/agents"
                expected_toml_names = sorted(
                    p.name for p in codex_agents_src_dir.glob("*.toml") if p.is_file()
                )
                toml_entries = sorted(
                    k
                    for k in extra_files
                    if isinstance(k, str) and k.startswith(".codex/agents/") and k.endswith(".toml")
                )
                if len(toml_entries) != len(expected_toml_names) or len(toml_entries) != 7:
                    errors.append(
                        f"codex: expected {len(expected_toml_names)} canonical agent TOMLs in ledger, found {len(toml_entries)}"
                    )
                for tname in expected_toml_names:
                    expected_key = f".codex/agents/{tname}"
                    if expected_key not in extra_files:
                        errors.append(
                            f"codex: missing required agent TOML in ledger extra_files: {expected_key}"
                        )
                for rel in toml_entries:
                    try:
                        rel_p = _validate_rel_path(rel)
                    except InstallerError:
                        # Already reported by _verify_ledger_common; NEVER open escaped path
                        continue
                    tpath = home / rel_p
                    try:
                        _assert_safe_confined_path(tpath, agents_dir, home)
                    except InstallerError as exc:
                        errors.append(f"codex: {exc}")
                        continue
                    if tpath.is_file():
                        try:
                            tdata = tomllib.loads(tpath.read_text(encoding="utf-8"))
                            if not isinstance(tdata, dict):
                                errors.append(f"codex: {rel} TOML root must be a table")
                            else:
                                tgd = tdata.get("gate_d")
                                if not isinstance(tgd, dict) or tgd.get("send_executed") is not False:
                                    errors.append(f"codex: {rel} gate_d.send_executed must be false")
                        except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
                            errors.append(f"codex: invalid TOML {rel}: {exc}")

                # Verify .codex/commands/ exact canonical parity with claude-code slash commands
                cmd_entries = sorted(
                    k
                    for k in extra_files
                    if isinstance(k, str) and k.startswith(".codex/commands/")
                )
                if not cmd_entries:
                    errors.append("codex: no slash commands recorded in ledger extra_files")
                cmds_src_dir = repo_root / "adapters/claude-code/commands"
                expected_cmd_names = sorted(
                    p.name for p in cmds_src_dir.glob("*.md") if p.is_file()
                )
                if not expected_cmd_names:
                    errors.append(f"codex: no canonical slash commands found in {cmds_src_dir}")
                else:
                    expected_cmd_keys = [f".codex/commands/{cname}" for cname in expected_cmd_names]
                    for expected_key in expected_cmd_keys:
                        if expected_key not in extra_files:
                            errors.append(
                                f"codex: missing required slash command in ledger extra_files: {expected_key}"
                            )
                    if cmd_entries != expected_cmd_keys:
                        unexpected_cmds = sorted(set(cmd_entries) - set(expected_cmd_keys))
                        if unexpected_cmds:
                            errors.append(
                                f"codex: unexpected non-canonical slash command(s) in ledger extra_files: {', '.join(unexpected_cmds)}"
                            )

                # Enforce exact canonical key-set equality on codex ledger["extra_files"]
                if lmode in MODE_CHOICES and expected_toml_names and expected_cmd_names:
                    try:
                        expected_codex_files_set = {
                            rel
                            for rel, _ in _collect_source_skill_files(
                                repo_root, _expected_skills_for_mode(meta, lmode), mode=lmode
                            )
                        } | {ROUTING_META_REL}
                    except InstallerError:
                        expected_codex_files_set = None
                    if expected_codex_files_set is not None:
                        expected_extra_set = (
                            {f".agents/skills/{rel}" for rel in expected_codex_files_set}
                            | {f".codex/agents/{tname}" for tname in expected_toml_names}
                            | {f".codex/commands/{cname}" for cname in expected_cmd_names}
                        )
                        unexpected_extra = sorted(
                            str(k) for k in extra_files if k not in expected_extra_set
                        )
                        if unexpected_extra:
                            errors.append(
                                f"codex: unexpected non-canonical entry(ies) in ledger extra_files: {', '.join(unexpected_extra)}"
                            )

            # Verify managed block in ~/.codex/AGENTS.md
            mblocks = ledger.get("managed_blocks")
            if not isinstance(mblocks, list):
                errors.append("codex: ledger managed_blocks missing or not a list")
            else:
                if not mblocks:
                    errors.append("codex: missing managed_blocks entry for .codex/AGENTS.md")
                for mb in mblocks:
                    if not isinstance(mb, dict):
                        continue
                    mb_rel = mb.get("path")
                    if not isinstance(mb_rel, str) or mb_rel not in TARGET_MANAGED_BLOCK_PATHS["codex"]:
                        continue
                    try:
                        mb_p = home / _validate_rel_path(mb_rel)
                        _assert_safe_confined_path(mb_p, home, home)
                    except InstallerError as exc:
                        errors.append(f"codex: {exc}")
                        continue
                    errors.extend(_verify_managed_block(mb_p, mb, home))

    return {
        "target": target,
        "action": "verify",
        "mode": detected_mode,
        "status": "PASS" if not errors else "FAIL",
        "install_roots": verified_roots,
        "symlinks_allowed": False,
        "errors": errors,
    }


def _plan_uninstall_from_root(
    install_root: Path,
    home: Path,
    stop_at: Path,
    target: str,
) -> tuple[dict[str, Any] | None, bool, list[str]]:
    """Phase 1 (read-only): Validate ALL ledger fields, paths, symlinks, confinement, and AGENTS.md markers."""
    try:
        _assert_no_symlink_components(install_root, stop_at)
    except InstallerError as exc:
        return None, False, [f"{target}: {exc}"]

    ledger_path = install_root / LEDGER_FILENAME
    try:
        _assert_safe_confined_path(ledger_path, install_root, stop_at)
    except InstallerError as exc:
        return None, False, [f"{target}: {exc}"]
    if not ledger_path.is_file():
        return None, True, []

    try:
        ledger = _load_json_strict(ledger_path)
    except InstallerError as exc:
        return None, False, [f"{target}: {exc}"]

    if not isinstance(ledger, dict) or ledger.get("pack") != PACK_NAME:
        return None, False, [f"Ledger at {ledger_path} does not belong to {PACK_NAME}"]

    errors: list[str] = []
    if ledger.get("target") != target:
        errors.append(f"{target}: ledger target {ledger.get('target')!r} != {target!r}")

    files_to_unlink: list[Path] = []
    extra_to_unlink: list[Path] = []
    managed_ops: list[tuple[Path, str, bool]] = []

    files_map = ledger.get("files")
    if not isinstance(files_map, dict):
        errors.append(f"{target}: ledger files must be an object")
    else:
        for rel in sorted(files_map.keys(), key=str):
            if not isinstance(rel, str):
                errors.append(f"{target}: invalid non-string file path in ledger: {rel!r}")
                continue
            try:
                rel_p = _validate_ledger_file_rel(rel)
                fpath = install_root / rel_p
                _assert_safe_confined_path(fpath, install_root, stop_at)
            except InstallerError as exc:
                errors.append(f"{target}: {exc}")
                continue
            if fpath.is_file():
                files_to_unlink.append(fpath)

    if "extra_files" not in ledger or not isinstance(ledger["extra_files"], dict):
        errors.append(f"{target}: ledger extra_files missing or not an object")
    else:
        extra_map = ledger["extra_files"]
        allowed_prefixes = TARGET_EXTRA_PREFIXES[target]
        if extra_map and not allowed_prefixes:
            errors.append(f"{target}: extra_files not permitted for target '{target}'")
        else:
            for rel in sorted(extra_map.keys(), key=str):
                if not isinstance(rel, str):
                    errors.append(f"{target}: invalid non-string extra_file path in ledger: {rel!r}")
                    continue
                try:
                    rel_p = _validate_rel_path(rel)
                    if not any(rel.startswith(pfx) for pfx in allowed_prefixes):
                        raise InstallerError(
                            f"extra_file path outside allowed prefixes {allowed_prefixes}: {rel!r}"
                        )
                    fpath = home / rel_p
                    _assert_safe_confined_path(fpath, home, home)
                except InstallerError as exc:
                    errors.append(f"{target}: {exc}")
                    continue
                if fpath.is_file():
                    extra_to_unlink.append(fpath)

    if "managed_blocks" not in ledger or not isinstance(ledger["managed_blocks"], list):
        errors.append(f"{target}: ledger managed_blocks missing or not a list")
    else:
        mblocks = ledger["managed_blocks"]
        allowed_mb = TARGET_MANAGED_BLOCK_PATHS[target]
        if mblocks and not allowed_mb:
            errors.append(f"{target}: managed_blocks not permitted for target '{target}'")
        else:
            seen_mb_paths: set[str] = set()
            for mb in mblocks:
                if not isinstance(mb, dict):
                    errors.append(f"{target}: managed_blocks entry must be an object")
                    continue
                mb_rel = mb.get("path")
                if not isinstance(mb_rel, str):
                    errors.append(f"{target}: managed_blocks entry path must be a string")
                    continue
                if mb_rel in seen_mb_paths:
                    errors.append(f"{target}: duplicate managed_blocks entry for path {mb_rel!r}")
                    continue
                seen_mb_paths.add(mb_rel)
                if mb_rel not in allowed_mb:
                    errors.append(
                        f"{target}: managed_blocks path not permitted for target '{target}': {mb_rel!r}"
                    )
                    continue
                created_flag = mb.get("created_file", False)
                if not isinstance(created_flag, bool):
                    errors.append(f"{target}: managed_blocks created_file must be a boolean")
                    continue
                try:
                    mb_p = home / _validate_rel_path(mb_rel)
                    _assert_safe_confined_path(mb_p, home, home)
                except InstallerError as exc:
                    errors.append(f"{target}: {exc}")
                    continue
                if mb_p.is_file():
                    try:
                        text = mb_p.read_text(encoding="utf-8")
                        cleaned, changed = _remove_managed_block(text)
                    except (InstallerError, OSError, UnicodeError) as exc:
                        errors.append(f"{target}: {exc}")
                        continue
                    if changed:
                        delete_file = created_flag is True and not cleaned.strip()
                        managed_ops.append((mb_p, cleaned, delete_file))

    # Phase 1 write-permission preflight: verify every unlink parent directory and every
    # in-place managed file is writable BEFORE Phase 2 deletes or rewrites a single byte.
    checked_unlink_parents: set[Path] = set()
    for p in [*files_to_unlink, *extra_to_unlink, ledger_path]:
        parent = p.parent
        if parent not in checked_unlink_parents:
            checked_unlink_parents.add(parent)
            try:
                if not os.access(parent, os.W_OK | os.X_OK):
                    errors.append(f"{target}: parent directory is not writable for removal: {parent}")
            except OSError as exc:
                errors.append(f"{target}: unable to check write permissions for {parent}: {exc}")

    for mb_p, _cleaned, delete_file in managed_ops:
        try:
            if delete_file:
                if not os.access(mb_p.parent, os.W_OK | os.X_OK):
                    errors.append(
                        f"{target}: parent directory is not writable to remove managed file: {mb_p.parent}"
                    )
            else:
                if not os.access(mb_p, os.W_OK):
                    errors.append(f"{target}: managed file is not writable: {mb_p}")
        except OSError as exc:
            errors.append(f"{target}: unable to check write permissions for {mb_p}: {exc}")

    if errors:
        return None, False, errors

    plan: dict[str, Any] = {
        "install_root": install_root,
        "home": home,
        "stop_at": stop_at,
        "target": target,
        "ledger_path": ledger_path,
        "files_to_unlink": files_to_unlink,
        "extra_to_unlink": extra_to_unlink,
        "managed_ops": managed_ops,
    }
    return plan, False, []


def _execute_uninstall_plan(plan: dict[str, Any]) -> tuple[int, list[str]]:
    """Phase 2: Execute validated removals & managed-block cleanup for a single root."""
    install_root: Path = plan["install_root"]
    home: Path = plan["home"]
    stop_at: Path = plan["stop_at"]
    target: str = plan["target"]
    ledger_path: Path = plan["ledger_path"]
    files_to_unlink: list[Path] = plan["files_to_unlink"]
    extra_to_unlink: list[Path] = plan["extra_to_unlink"]
    managed_ops: list[tuple[Path, str, bool]] = plan["managed_ops"]

    errors: list[str] = []
    removed = 0
    for fpath in files_to_unlink:
        try:
            fpath.unlink()
            removed += 1
            _prune_empty_dirs(fpath.parent, install_root)
        except OSError as exc:
            errors.append(f"{target}: failed removing {fpath}: {exc}")

    for fpath in extra_to_unlink:
        try:
            fpath.unlink()
            removed += 1
            _prune_empty_dirs(fpath.parent, home)
        except OSError as exc:
            errors.append(f"{target}: failed removing {fpath}: {exc}")

    for mb_p, cleaned, delete_file in managed_ops:
        try:
            if delete_file:
                mb_p.unlink()
                _prune_empty_dirs(mb_p.parent, home)
            else:
                mb_p.write_text(cleaned, encoding="utf-8")
            removed += 1
        except OSError as exc:
            errors.append(f"{target}: failed updating managed file {mb_p}: {exc}")

    # Only remove ledger when zero errors occurred
    if not errors:
        try:
            ledger_path.unlink()
            removed += 1
            _prune_empty_dirs(install_root, stop_at)
        except OSError as exc:
            errors.append(f"{target}: failed removing ledger {ledger_path}: {exc}")

    return removed, errors


def _uninstall_from_root(
    install_root: Path,
    home: Path,
    stop_at: Path,
    target: str,
) -> tuple[int, bool, list[str]]:
    plan, absent, errors = _plan_uninstall_from_root(install_root, home, stop_at, target)
    if absent or errors or plan is None:
        return 0, absent, errors
    removed, exec_errors = _execute_uninstall_plan(plan)
    return removed, False, exec_errors


def _uninstall_target(target: str, home: Path) -> dict[str, Any]:
    removed_total = 0
    all_absent = True
    errors: list[str] = []
    roots: list[str] = []

    if target == "antigravity":
        root_specs = [(d, home) for d in _resolve_antigravity_dirs(home)]
    elif target == "aside":
        dirs, stop_at = _resolve_aside_dirs(home)
        root_specs = [(d, stop_at) for d in dirs]
    elif target == "claude-code":
        root_specs = [(home / ".claude" / "skills", home)]
    elif target == "agentsroom":
        root_specs = [(home / ".agentsroom" / "libraries", home)]
    elif target == "codex":
        root_specs = [(home / ".codex" / "skills", home)]
    else:
        root_specs = []

    # Phase 1: Validate ALL roots before executing ANY deletions across multi-root targets
    plans: list[dict[str, Any]] = []
    for d, stop_at in root_specs:
        roots.append(str(d))
        plan, absent, errs = _plan_uninstall_from_root(d, home, stop_at, target)
        all_absent = all_absent and absent
        errors.extend(errs)
        if plan is not None:
            plans.append(plan)

    # Phase 2: Execute deletions ONLY if every root passed Phase 1 with zero errors
    if not errors:
        for plan in plans:
            rem, exec_errs = _execute_uninstall_plan(plan)
            removed_total += rem
            errors.extend(exec_errs)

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
        help="Install mode: slim (default for dry-run/apply; lightweight SKILL.md for all 25 skills) or full (complete skills/<slug>/** trees).",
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
        if not home_raw or not home_raw.strip():
            raise InstallerError("Home directory not set or whitespace-only (--home or $HOME required)")
        _reject_nul(home_raw, "--home")
        home = Path(home_raw)
        home_abs = home if home.is_absolute() else (Path.cwd() / home)
        _assert_ancestors_not_files(home_abs, Path(home_abs.anchor))
        if os.path.islink(home) and not home.exists():
            raise InstallerError(f"Home path is a dangling symlink: {home}")
        if home.exists() and not home.is_dir():
            raise InstallerError(f"Home path exists and is not a directory: {home}")

        root_raw = args.root if args.root is not None else str(Path(__file__).resolve().parent.parent)
        if not root_raw or not root_raw.strip():
            raise InstallerError("Repository root must not be empty or whitespace-only")
        _reject_nul(root_raw, "--root")
        repo_root = Path(root_raw).resolve()
        if not repo_root.is_dir():
            raise InstallerError(f"Repository root does not exist: {repo_root}")

        meta = _load_repo_metadata(repo_root)
        targets = _expand_targets(args.target)
    except (InstallerError, OSError, UnicodeError, ValueError) as exc:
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
                res = _verify_target(tgt, repo_root, home, meta, explicit_mode)
            else:
                res = _uninstall_target(tgt, home)
        except (InstallerError, OSError, UnicodeError, ValueError) as exc:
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

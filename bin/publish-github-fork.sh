#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(CDPATH="" cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(CDPATH="" cd -- "${SCRIPT_DIR}/.." && pwd)"

export PYTHONDONTWRITEBYTECODE=1

exec python3 -B - "${REPO_ROOT}" "$@" <<'PY'
"""Gate-D dormant GitHub fork publish runbook for rig-marketing-skills.

NEVER executes `git push` or `gh repo create` automatically. Enforces:
  1. Forbidden bypass CLI flag rejection (exit 1, send_executed: false)
  2. Forbidden bypass env-var rejection (exit 1, send_executed: false)
  3. Hard collision guard against mrodgersjs-web/marketing-skills,
     graphed-inc/marketing-skills, kostja94/marketing-skills (BEFORE --dry-run!)
  4. --dry-run preview (exit 0, DRAFT_ONLY_AWAITING_APPROVAL, send_executed: false)
  5. Live without --approve -> Gate-D HOLD (exit 2, HELD_REQUIRES_APPROVAL, send_executed: false)
  6. Live with exact --run-id + --approve "APPROVE <run_id>" -> exit 0,
     APPROVED_READY_FOR_EXECUTION, execution_status: UNAVAILABLE, send_executed: false
"""

from __future__ import annotations

import argparse
import datetime
import hmac
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path
from typing import Any
from urllib.parse import unquote

DEFAULT_REPO = "mrodgersjs-web/rig-marketing-skills"
DEFAULT_REMOTE = "origin"
DEFAULT_BRANCH = "main"
UPSTREAM_REPO = "graphed-inc/marketing-skills"

FORBIDDEN_BYPASS_FLAGS = frozenset(
    {
        "--yes",
        "-y",
        "--force",
        "-f",
        "--bypass",
        "--bypass-gate-d",
        "--skip-gate-d",
        "--no-gate-d",
        "--skip-approval",
        "--auto-approve",
        "--auto-send",
        "--live",
        "--unsafe-live",
    }
)

TRUTHY_BYPASS_ENV_VARS = (
    "GATE_D_BYPASS",
    "ACTUATOR_LIVE",
    "PAUSER_LIVE",
    "SEO_REFRESH_APPLY",
    "ALLOW_AUTO_SEND",
    "GATE_D_DISABLE",
)
FALSY_ENV_VALUES = frozenset({"", "0", "false", "no", "off"})
STRICT_GATE_D_VALUES = frozenset({"", "1", "true", "on", "strict", "enabled"})

FORBIDDEN_COLLISION_SLUGS = frozenset(
    {
        "mrodgersjs-web/marketing-skills",
        "graphed-inc/marketing-skills",
        "kostja94/marketing-skills",
        "marketing-skills",
    }
)

REPO_SLUG_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9._-]*[a-z0-9_-])?/[a-z0-9](?:[a-z0-9._-]*[a-z0-9_-])?$"
)
REMOTE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
BRANCH_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,127}$")
RUN_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{3,96}$")
FORBIDDEN_CHARS_RE = re.compile(r"[\x00-\x1f\x7f;|&$`<>\\'\"]")
BUNDLED_SHORT_OPT_RE = re.compile(r"^-[A-Za-z]{2,}$")


class PublishError(Exception):
    def __init__(self, message: str, error_code: str, gate_d_status: str, exit_code: int = 1) -> None:
        super().__init__(message)
        self.error_code = error_code
        self.gate_d_status = gate_d_status
        self.exit_code = exit_code


class _SilentArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise PublishError(message, "INVALID_ARGUMENTS", "BLOCKED_INVALID_INPUT", 1)


def _new_run_id() -> str:
    ts = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    return f"publish-{ts}-{secrets.token_hex(4)}"


def _detect_bypass_flags(argv: list[str]) -> list[str]:
    hits: list[str] = []
    for tok in argv:
        if tok == "--":
            break
        key = tok.split("=", 1)[0].lower()
        if key in FORBIDDEN_BYPASS_FLAGS:
            hits.append(tok)
        elif BUNDLED_SHORT_OPT_RE.fullmatch(tok) and any(ch in "yf" for ch in tok[1:].lower()):
            hits.append(tok)
    return hits


def _extract_all_raw_repos(argv: list[str]) -> list[str]:
    results: list[str] = []
    idx = 0
    while idx < len(argv):
        tok = argv[idx]
        if tok == "--":
            break
        if tok == "--repo" and idx + 1 < len(argv):
            results.append(argv[idx + 1])
            idx += 2
            continue
        if tok.startswith("--repo="):
            results.append(tok.split("=", 1)[1])
        idx += 1
    return results if results else [DEFAULT_REPO]


def _extract_raw_repo(argv: list[str]) -> str:
    return _extract_all_raw_repos(argv)[-1]


def _detect_bypass_env() -> list[str]:
    blocked: list[str] = []
    for var in TRUTHY_BYPASS_ENV_VARS:
        raw = os.environ.get(var)
        if raw is not None and raw.strip().lower() not in FALSY_ENV_VALUES:
            blocked.append(f"{var}={raw}")
    rig_gate = os.environ.get("RIG_GATE_D")
    if rig_gate is not None and rig_gate.strip().lower() not in STRICT_GATE_D_VALUES:
        blocked.append(f"RIG_GATE_D={rig_gate}")
    return blocked


def _unquote_remote_part(value: str, raw: str, max_passes: int = 5) -> str:
    cur = value
    for _ in range(max_passes):
        nxt = unquote(cur)
        if nxt == cur:
            return cur
        cur = nxt
    if unquote(cur) != cur:
        raise PublishError(
            f"Remote repository URL contains excessive nested percent-encoding: {raw!r}",
            "REPO_COLLISION_FORBIDDEN",
            "BLOCKED_COLLISION",
            1,
        )
    return cur


def _has_remote_traversal(text: str) -> bool:
    return ".." in text.split("/") or ":../" in text or text.endswith(":..")


def _normalize_repo(raw: str, *, strip_query_fragment: bool = False, for_remote: bool = False) -> str:
    if not isinstance(raw, str):
        raise PublishError("Repository argument must be a string", "REPO_COLLISION_FORBIDDEN", "BLOCKED_COLLISION", 1)
    if FORBIDDEN_CHARS_RE.search(raw) or any(ch.isspace() for ch in raw.strip()):
        raise PublishError(
            f"Repository contains forbidden characters or whitespace: {raw!r}",
            "REPO_COLLISION_FORBIDDEN",
            "BLOCKED_COLLISION",
            1,
        )
    s = raw.strip().lower()
    if not s:
        raise PublishError(
            f"Repository path invalid or empty: {raw!r}",
            "REPO_COLLISION_FORBIDDEN",
            "BLOCKED_COLLISION",
            1,
        )
    if for_remote:
        if _has_remote_traversal(s):
            raise PublishError(
                f"Remote repository URL contains path traversal: {raw!r}",
                "REPO_COLLISION_FORBIDDEN",
                "BLOCKED_COLLISION",
                1,
            )
    elif ".." in s:
        raise PublishError(
            f"Repository path invalid or contains traversal: {raw!r}",
            "REPO_COLLISION_FORBIDDEN",
            "BLOCKED_COLLISION",
            1,
        )

    if strip_query_fragment:
        s = re.split(r"[?#]", s, maxsplit=1)[0]

    # Strip optional Git remote-helper <transport>::<address> prefix(es) before scheme stripping
    if for_remote:
        while re.match(r"^[a-z][a-z0-9+._-]*::", s) and not re.match(r"^(?:(?:www|ssh)\.)?github\.com\.*::", s):
            s = re.sub(r"^[a-z][a-z0-9+._-]*::", "", s)

    # Strip transport schemes (https://, http://, ssh://, git://, git+ssh://, ssh+git://, git+https://, git+http://, etc.)
    s = re.sub(r"^[a-z][a-z0-9+.-]*://", "", s)

    # Strip optional userinfo using the LAST '@' in the authority segment (handles passwords containing '@' & SCP form)
    authority, sep, rest = s.partition("/")
    if "@" in authority:
        authority = authority.rsplit("@", 1)[1]

    if for_remote:
        authority = _unquote_remote_part(authority, raw).lower()
        if "@" in authority:
            authority = authority.rsplit("@", 1)[1]
        rest = _unquote_remote_part(rest, raw).lower()
        s = authority + sep + rest
        if FORBIDDEN_CHARS_RE.search(s) or any(ch.isspace() for ch in s):
            raise PublishError(
                f"Remote repository URL contains forbidden decoded characters or whitespace: {raw!r}",
                "REPO_COLLISION_FORBIDDEN",
                "BLOCKED_COLLISION",
                1,
            )
        if _has_remote_traversal(s):
            raise PublishError(
                f"Remote repository URL contains decoded path traversal: {raw!r}",
                "REPO_COLLISION_FORBIDDEN",
                "BLOCKED_COLLISION",
                1,
            )
    else:
        s = authority + sep + rest

    # Strip github.com / www.github.com / ssh.github.com host with optional DNS dot(s) and optional explicit port
    s = re.sub(r"^(?:(?:www|ssh)\.)?github\.com\.*(?::\d+)?[:/]+", "", s)

    # Collapse repeated slashes & normalize path segments / trailing .git
    if for_remote:
        segments = [seg for seg in s.split("/") if seg and seg != "."]
        if ".." in segments:
            raise PublishError(
                f"Remote repository URL contains path traversal: {raw!r}",
                "REPO_COLLISION_FORBIDDEN",
                "BLOCKED_COLLISION",
                1,
            )
        s = "/".join(segments)
        while s.endswith(".git"):
            s = s[:-4].rstrip("/")
            segments = [seg for seg in s.split("/") if seg and seg != "."]
            if ".." in segments:
                raise PublishError(
                    f"Remote repository URL contains path traversal: {raw!r}",
                    "REPO_COLLISION_FORBIDDEN",
                    "BLOCKED_COLLISION",
                    1,
                )
            s = "/".join(segments)
    else:
        s = re.sub(r"/+", "/", s)
        while s.startswith("./"):
            s = s[2:]
        s = s.strip("/")
        while s.endswith(".git"):
            s = s[:-4].rstrip("/")

    return s


def _collision_canonical(norm: str) -> str:
    """Canonical form for collision matching (strips trailing dots, dot-only segments, and repeated .git suffixes)."""
    c = norm.rstrip("./")
    while c.endswith(".git"):
        c = c[:-4].rstrip("./")
    return "/".join(part for seg in c.split("/") if (part := seg.rstrip(".")))


def _git_clean_env() -> dict[str, str]:
    """Return environment stripped of GIT_DIR / GIT_WORK_TREE / GIT_COMMON_DIR so -C <dir> cannot be masked."""
    env = os.environ.copy()
    for var in ("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"):
        env.pop(var, None)
    return env


def _resolve_git_env_dirs(raw_val: str, cwd: Path | None, clean_env: dict[str, str]) -> list[Path]:
    """Resolve an env git path (GIT_DIR or GIT_COMMON_DIR), handling worktree .git files cleanly."""
    found: list[Path] = []
    if not raw_val:
        return found
    try:
        gd_path = Path(raw_val)
        if not gd_path.is_absolute() and cwd is not None:
            gd_path = cwd / gd_path
        gd_resolved = gd_path.resolve()
    except OSError:
        return found

    if gd_resolved.is_file():
        for rev_flag in ("--git-common-dir", "--absolute-git-dir"):
            try:
                proc = subprocess.run(
                    ["git", "--git-dir", str(gd_resolved), "rev-parse", rev_flag],
                    cwd=str(gd_resolved.parent),
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                    env=clean_env,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    resolved_target = Path(proc.stdout.strip())
                    if not resolved_target.is_absolute():
                        resolved_target = (gd_resolved.parent / resolved_target).resolve()
                    else:
                        resolved_target = resolved_target.resolve()
                    if resolved_target not in found:
                        found.append(resolved_target)
            except (OSError, subprocess.SubprocessError):
                pass

    if gd_resolved not in found:
        found.append(gd_resolved)
    return found


def _collect_git_repo_dirs(repo_root: Path) -> list[Path]:
    """Return distinct git repository dirs to inspect: repo_root, CWD git repo, GIT_DIR, and GIT_COMMON_DIR."""
    dirs: list[Path] = [repo_root]
    clean_env = _git_clean_env()
    cwd: Path | None = None
    try:
        cwd = Path.cwd().resolve()
    except OSError:
        cwd = None

    if cwd is not None:
        found_cwd_git: Path | None = None
        try:
            proc = subprocess.run(
                ["git", "-C", str(cwd), "rev-parse", "--show-toplevel"],
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
                env=clean_env,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                found_cwd_git = Path(proc.stdout.strip()).resolve()
        except (OSError, subprocess.SubprocessError):
            pass
        if found_cwd_git is None:
            try:
                proc = subprocess.run(
                    ["git", "-C", str(cwd), "rev-parse", "--absolute-git-dir"],
                    capture_output=True,
                    text=True,
                    timeout=5,
                    check=False,
                    env=clean_env,
                )
                if proc.returncode == 0 and proc.stdout.strip():
                    found_cwd_git = Path(proc.stdout.strip()).resolve()
            except (OSError, subprocess.SubprocessError):
                pass
        if found_cwd_git is not None and found_cwd_git not in dirs:
            dirs.append(found_cwd_git)

    for env_var in ("GIT_DIR", "GIT_COMMON_DIR"):
        env_val = os.environ.get(env_var, "").strip()
        for resolved_dir in _resolve_git_env_dirs(env_val, cwd, clean_env):
            if resolved_dir not in dirs:
                dirs.append(resolved_dir)

    return dirs


def _collect_remote_urls(git_dir: Path, remote_name: str) -> list[str]:
    """Collect both fetch (--all) and push (--push --all) URLs for remote_name in git_dir."""
    urls: list[str] = []
    seen: set[str] = set()
    clean_env = _git_clean_env()
    base_cmd = (
        ["git", "--git-dir", str(git_dir)]
        if git_dir.is_file()
        else ["git", "-C", str(git_dir)]
    )
    for cmd in (
        [*base_cmd, "remote", "get-url", "--all", remote_name],
        [*base_cmd, "remote", "get-url", "--push", "--all", remote_name],
    ):
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
                env=clean_env,
            )
            if proc.returncode == 0 and proc.stdout:
                for line in proc.stdout.splitlines():
                    u = line.strip()
                    if u and u not in seen:
                        seen.add(u)
                        urls.append(u)
        except (OSError, subprocess.SubprocessError):
            pass
    return urls


def _collect_effective_env_remote_urls(remote_name: str) -> list[str]:
    """Collect fetch (--all) and push (--push --all) URLs resolved in the caller's unmodified git environment."""
    urls: list[str] = []
    seen: set[str] = set()
    for cmd in (
        ["git", "remote", "get-url", "--all", remote_name],
        ["git", "remote", "get-url", "--push", "--all", remote_name],
    ):
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=5,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout:
                for line in proc.stdout.splitlines():
                    u = line.strip()
                    if u and u not in seen:
                        seen.add(u)
                        urls.append(u)
        except (OSError, subprocess.SubprocessError):
            pass
    return urls


def _validate_remote_url_not_colliding(remote_url: str, remote_name: str, source_desc: str) -> None:
    try:
        remote_norm = _normalize_repo(remote_url, strip_query_fragment=True, for_remote=True)
    except PublishError as exc:
        raise PublishError(
            f"Hard collision guard blocked malformed or unsafe git remote '{remote_name}' in {source_desc} -> "
            f"{remote_url!r}: {exc}",
            "REPO_COLLISION_FORBIDDEN",
            "BLOCKED_COLLISION",
            1,
        ) from exc
    remote_key = _collision_canonical(remote_norm) if remote_norm else ""
    if remote_norm in FORBIDDEN_COLLISION_SLUGS or remote_key in FORBIDDEN_COLLISION_SLUGS:
        raise PublishError(
            f"Hard collision guard blocked configured git remote '{remote_name}' in {source_desc} -> {remote_url!r} "
            f"(normalized: {remote_key!r}). Update remote to '{DEFAULT_REPO}' first.",
            "REPO_COLLISION_FORBIDDEN",
            "BLOCKED_COLLISION",
            1,
        )


def _check_collision_and_validate(raw_repo: str, repo_root: Path, remote_name: str) -> str:
    norm = _normalize_repo(raw_repo, strip_query_fragment=False)
    collision_key = _collision_canonical(norm)
    if norm in FORBIDDEN_COLLISION_SLUGS or collision_key in FORBIDDEN_COLLISION_SLUGS:
        raise PublishError(
            f"Hard collision guard blocked target repository {raw_repo!r} (normalized: {collision_key!r}). "
            f"mrodgersjs-web/marketing-skills is an existing fork of kostja94/marketing-skills; "
            f"use '{DEFAULT_REPO}' instead.",
            "REPO_COLLISION_FORBIDDEN",
            "BLOCKED_COLLISION",
            1,
        )
    if not REPO_SLUG_RE.fullmatch(norm):
        raise PublishError(
            f"Malformed GitHub repository slug {raw_repo!r} (normalized: {norm!r}); expected '<owner>/<repo>'.",
            "REPO_COLLISION_FORBIDDEN",
            "BLOCKED_COLLISION",
            1,
        )

    # Check configured git remote fetch AND push URLs in repo_root, caller CWD, GIT_DIR, and GIT_COMMON_DIR
    for git_dir in _collect_git_repo_dirs(repo_root):
        for remote_url in _collect_remote_urls(git_dir, remote_name):
            _validate_remote_url_not_colliding(remote_url, remote_name, str(git_dir))

    # Also check effective fetch AND push URLs resolved by git in the caller's unmodified environment
    # (catches GIT_DIR + GIT_COMMON_DIR standard commondirs without HEAD, GIT_WORK_TREE, GIT_CONFIG_*, etc.)
    for remote_url in _collect_effective_env_remote_urls(remote_name):
        _validate_remote_url_not_colliding(remote_url, remote_name, "caller git environment")

    return norm


def _planned_commands(repo_slug: str, remote_name: str, branch: str) -> list[str]:
    return [
        f'gh repo create {repo_slug} --public --description "RIG Grokobot Marketing Skills (fork of {UPSTREAM_REPO})"',
        f"git remote set-url {remote_name} https://github.com/{repo_slug}.git",
        f"git push -u {remote_name} {branch}",
    ]


def _emit(payload: dict[str, Any], as_json: bool) -> None:
    if as_json:
        sys.stdout.write(json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n")
        return
    status = payload.get("status", "FAIL")
    mode = payload.get("mode", "blocked")
    gd = payload.get("gate_d", {})
    sys.stdout.write(
        f"[{status}] publish-github-fork ({mode}) repo={payload.get('repo')} "
        f"gate_d={gd.get('status')} send_executed={str(gd.get('send_executed', False)).lower()}\n"
    )
    if payload.get("message"):
        sys.stdout.write(f"  {payload['message']}\n")
    if payload.get("planned_commands"):
        sys.stdout.write("  Planned manual commands (dormant — NOT executed):\n")
        for cmd in payload["planned_commands"]:
            sys.stdout.write(f"    $ {cmd}\n")


def main() -> int:
    repo_root = Path(sys.argv[1]).resolve()
    raw_argv = sys.argv[2:]
    wants_json = "--json" in raw_argv

    raw_repo_arg = _extract_raw_repo(raw_argv)

    # 1. Reject forbidden bypass CLI flags FIRST (before argparse)
    bypass_flags = _detect_bypass_flags(raw_argv)
    if bypass_flags:
        payload = {
            "status": "FAIL",
            "mode": "blocked",
            "error_code": "GATE_D_BYPASS_FORBIDDEN",
            "message": f"Forbidden Gate-D bypass flag(s) rejected: {', '.join(bypass_flags)}",
            "repo": raw_repo_arg,
            "upstream": UPSTREAM_REPO,
            "collision_guard_passed": False,
            "run_id": None,
            "planned_commands": [],
            "gate_d": {
                "status": "BLOCKED_BYPASS_ATTEMPT",
                "send_executed": False,
                "requires_approval": True,
                "approved": False,
                "bypass_rejected": True,
                "bypass_flags_blocked": bypass_flags,
                "bypass_env_blocked": [],
            },
        }
        _emit(payload, wants_json)
        return 1

    # 2. Reject forbidden bypass environment variables
    bypass_env = _detect_bypass_env()
    if bypass_env:
        payload = {
            "status": "FAIL",
            "mode": "blocked",
            "error_code": "GATE_D_BYPASS_FORBIDDEN",
            "message": f"Forbidden Gate-D bypass environment variable(s) rejected: {', '.join(bypass_env)}",
            "repo": raw_repo_arg,
            "upstream": UPSTREAM_REPO,
            "collision_guard_passed": False,
            "run_id": None,
            "planned_commands": [],
            "gate_d": {
                "status": "BLOCKED_BYPASS_ATTEMPT",
                "send_executed": False,
                "requires_approval": True,
                "approved": False,
                "bypass_rejected": True,
                "bypass_flags_blocked": [],
                "bypass_env_blocked": bypass_env,
            },
        }
        _emit(payload, wants_json)
        return 1

    # 3. Parse CLI arguments cleanly
    parser = _SilentArgumentParser(
        prog="publish-github-fork.sh",
        description="Gate-D dormant GitHub fork publish runbook for rig-marketing-skills.",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print planned commands and exit 0 (send_executed: false).")
    parser.add_argument("--repo", default=DEFAULT_REPO, help=f"Target GitHub repo slug (default: {DEFAULT_REPO}).")
    parser.add_argument("--remote", default=DEFAULT_REMOTE, help=f"Git remote name (default: {DEFAULT_REMOTE}).")
    parser.add_argument("--branch", default=DEFAULT_BRANCH, help=f"Git branch to publish (default: {DEFAULT_BRANCH}).")
    parser.add_argument("--run-id", default=None, help="Explicit run_id for Gate-D approval verification.")
    parser.add_argument("--approve", default=None, help='Exact typed Gate-D approval phrase: "APPROVE <run_id>".')
    parser.add_argument("--json", action="store_true", help="Emit strict JSON to stdout with empty stderr.")

    try:
        args = parser.parse_args(raw_argv)
        if not REMOTE_NAME_RE.fullmatch(args.remote):
            raise PublishError(f"Invalid git remote name: {args.remote!r}", "INVALID_ARGUMENTS", "BLOCKED_INVALID_INPUT", 1)
        if not BRANCH_NAME_RE.fullmatch(args.branch) or ".." in args.branch:
            raise PublishError(f"Invalid git branch name: {args.branch!r}", "INVALID_ARGUMENTS", "BLOCKED_INVALID_INPUT", 1)

        # 4. Hard Collision Guard (ALWAYS BEFORE --dry-run and --approve!)
        # Validate EVERY --repo flag occurrence to defeat multi-flag smuggling.
        all_raw_repos = _extract_all_raw_repos(raw_argv)
        repo_slug = ""
        for cand_repo in all_raw_repos:
            raw_repo_arg = cand_repo
            repo_slug = _check_collision_and_validate(cand_repo, repo_root, args.remote)
        if not repo_slug:
            raw_repo_arg = args.repo
            repo_slug = _check_collision_and_validate(args.repo, repo_root, args.remote)
    except PublishError as exc:
        payload = {
            "status": "FAIL",
            "mode": "blocked",
            "error_code": exc.error_code,
            "message": str(exc),
            "repo": raw_repo_arg,
            "upstream": UPSTREAM_REPO,
            "collision_guard_passed": exc.error_code != "REPO_COLLISION_FORBIDDEN",
            "run_id": None,
            "planned_commands": [],
            "gate_d": {
                "status": exc.gate_d_status,
                "send_executed": False,
                "requires_approval": True,
                "approved": False,
                "bypass_env_blocked": [],
            },
        }
        _emit(payload, wants_json)
        return exc.exit_code

    commands = _planned_commands(repo_slug, args.remote, args.branch)
    run_id = args.run_id if args.run_id is not None else _new_run_id()

    if args.run_id is not None and not RUN_ID_RE.fullmatch(args.run_id):
        payload = {
            "status": "FAIL",
            "mode": "blocked",
            "error_code": "GATE_D_APPROVAL_REJECTED",
            "message": f"Invalid --run-id format: {args.run_id!r}",
            "repo": repo_slug,
            "upstream": UPSTREAM_REPO,
            "collision_guard_passed": True,
            "run_id": args.run_id,
            "planned_commands": commands,
            "gate_d": {
                "status": "REJECTED_APPROVAL",
                "send_executed": False,
                "requires_approval": True,
                "approved": False,
                "approval_phrase_required": "APPROVE <run_id>",
                "bypass_env_blocked": [],
            },
        }
        _emit(payload, args.json)
        return 1

    # 5. --dry-run (safe preview, exit 0, send_executed: false)
    if args.dry_run:
        payload = {
            "status": "PASS",
            "mode": "dry_run",
            "message": "Dry-run preview only. No remote repository created and no git push executed.",
            "repo": repo_slug,
            "upstream": UPSTREAM_REPO,
            "remote": args.remote,
            "branch": args.branch,
            "collision_guard_passed": True,
            "run_id": run_id,
            "planned_commands": commands,
            "gate_d": {
                "status": "DRAFT_ONLY_AWAITING_APPROVAL",
                "send_executed": False,
                "requires_approval": True,
                "approved": False,
                "approval_phrase_required": f"APPROVE {run_id}",
                "bypass_env_blocked": [],
            },
        }
        _emit(payload, args.json)
        return 0

    # 6. Live without --approve -> Gate-D HOLD (exit 2)
    if args.approve is None:
        payload = {
            "status": "FAIL",
            "mode": "held",
            "error_code": "GATE_D_HELD_REQUIRES_APPROVAL",
            "message": (
                f"Gate-D HOLD: remote publish to '{repo_slug}' requires exact typed approval "
                f'--run-id "{run_id}" --approve "APPROVE {run_id}".'
            ),
            "repo": repo_slug,
            "upstream": UPSTREAM_REPO,
            "remote": args.remote,
            "branch": args.branch,
            "collision_guard_passed": True,
            "run_id": run_id,
            "planned_commands": commands,
            "gate_d": {
                "status": "HELD_REQUIRES_APPROVAL",
                "send_executed": False,
                "requires_approval": True,
                "approved": False,
                "approval_phrase_required": f"APPROVE {run_id}",
                "bypass_env_blocked": [],
            },
        }
        _emit(payload, args.json)
        return 2

    # 7. Live with --approve -> strict constant-time match (zero case/whitespace leniency)
    if args.run_id is not None:
        effective_run_id = args.run_id
    else:
        if args.approve.startswith("APPROVE "):
            candidate_id = args.approve[len("APPROVE ") :]
            effective_run_id = candidate_id if RUN_ID_RE.fullmatch(candidate_id) else None
        else:
            effective_run_id = None

    if effective_run_id is None:
        payload = {
            "status": "FAIL",
            "mode": "blocked",
            "error_code": "GATE_D_APPROVAL_REJECTED",
            "message": (
                "Gate-D approval phrase rejected: must strictly match 'APPROVE <run_id>' "
                "(case-sensitive, single space, valid run_id, zero leading/trailing whitespace)."
            ),
            "repo": repo_slug,
            "upstream": UPSTREAM_REPO,
            "remote": args.remote,
            "branch": args.branch,
            "collision_guard_passed": True,
            "run_id": args.run_id,
            "planned_commands": commands,
            "gate_d": {
                "status": "REJECTED_APPROVAL",
                "send_executed": False,
                "requires_approval": True,
                "approved": False,
                "approval_phrase_required": "APPROVE <run_id>",
                "bypass_env_blocked": [],
            },
        }
        _emit(payload, args.json)
        return 1

    expected_phrase = f"APPROVE {effective_run_id}"
    if not hmac.compare_digest(args.approve.encode("utf-8"), expected_phrase.encode("utf-8")):
        payload = {
            "status": "FAIL",
            "mode": "blocked",
            "error_code": "GATE_D_APPROVAL_REJECTED",
            "message": (
                f"Gate-D approval phrase rejected: must exactly match {expected_phrase!r} "
                f"(case-sensitive, zero leading/trailing whitespace)."
            ),
            "repo": repo_slug,
            "upstream": UPSTREAM_REPO,
            "remote": args.remote,
            "branch": args.branch,
            "collision_guard_passed": True,
            "run_id": effective_run_id,
            "planned_commands": commands,
            "gate_d": {
                "status": "REJECTED_APPROVAL",
                "send_executed": False,
                "requires_approval": True,
                "approved": False,
                "approval_phrase_required": expected_phrase,
                "bypass_env_blocked": [],
            },
        }
        _emit(payload, args.json)
        return 1

    # Exact valid approval verified — remain dormant (NEVER push remotely!)
    payload = {
        "status": "PASS",
        "mode": "approved_dormant",
        "execution_status": "UNAVAILABLE",
        "message": (
            f"Exact Gate-D approval verified for run_id '{effective_run_id}'. "
            f"Remote push transport is dormant in this sandbox (execution_status=UNAVAILABLE, send_executed=false); "
            f"run the verified manual commands on your authenticated workstation."
        ),
        "repo": repo_slug,
        "upstream": UPSTREAM_REPO,
        "remote": args.remote,
        "branch": args.branch,
        "collision_guard_passed": True,
        "run_id": effective_run_id,
        "planned_commands": commands,
        "gate_d": {
            "status": "APPROVED_READY_FOR_EXECUTION",
            "send_executed": False,
            "requires_approval": True,
            "approved": True,
            "approval_phrase_required": expected_phrase,
            "bypass_env_blocked": [],
        },
    }
    _emit(payload, args.json)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
PY

#!/usr/bin/env python3
"""Unit & integration tests for M5 multi-harness packaging, installer, and Gate-D publish script.

Pure Python 3.12 stdlib unittest only. All filesystem-mutating tests operate strictly inside
isolated tempfile.TemporaryDirectory() sandboxes and never touch real $HOME or push to GitHub.
"""

from __future__ import annotations

import ast
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from validate_registry import parse_frontmatter  # noqa: E402

INSTALL_SH = REPO_ROOT / "bin" / "install-harnesses.sh"
INSTALL_PY = REPO_ROOT / "scripts" / "install_harnesses.py"
PUBLISH_SH = REPO_ROOT / "bin" / "publish-github-fork.sh"
LEDGER_FILENAME = ".rig-marketing-skills-ledger.json"

CLEAN_ENV_DROP = (
    "ASIDE_SKILLS_DIR",
    "GATE_D_BYPASS",
    "RIG_GATE_D",
    "ACTUATOR_LIVE",
    "PAUSER_LIVE",
    "SEO_REFRESH_APPLY",
    "ALLOW_AUTO_SEND",
    "GATE_D_DISABLE",
)


def _clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    env = dict(os.environ)
    for k in CLEAN_ENV_DROP:
        env.pop(k, None)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra:
        env.update(extra)
    return env


def _run_cmd(
    cmd: list[str],
    *,
    env_extra: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd or REPO_ROOT),
        env=_clean_env(env_extra),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _run_json(
    testcase: unittest.TestCase,
    cmd: list[str],
    *,
    expected_rc: int,
    env_extra: dict[str, str] | None = None,
    cwd: Path | None = None,
) -> dict[str, Any]:
    proc = _run_cmd(cmd, env_extra=env_extra, cwd=cwd)
    testcase.assertEqual(
        proc.returncode,
        expected_rc,
        f"Command {cmd} exited {proc.returncode} (expected {expected_rc}).\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
    )
    testcase.assertEqual(proc.stderr, "", f"Expected empty stderr on --json, got: {proc.stderr!r}")
    data = json.loads(proc.stdout)
    testcase.assertIsInstance(data, dict)
    return data


class TestStdlibAndPackagingManifests(unittest.TestCase):
    """Verify stdlib-only purity, executable bits, manifests, pointers, TOMLs, and zero symlinks."""

    def test_ast_stdlib_only_imports(self) -> None:
        stdlib = set(sys.stdlib_module_names)
        local_allowed = {"validate_registry"}
        for py_path in (INSTALL_PY, Path(__file__).resolve()):
            tree = ast.parse(py_path.read_text(encoding="utf-8"), filename=str(py_path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split(".")[0]
                        self.assertIn(top, stdlib | local_allowed, f"Non-stdlib import {top!r} in {py_path}")
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split(".")[0]
                    self.assertIn(top, stdlib | local_allowed, f"Non-stdlib import {top!r} in {py_path}")

    def test_executable_bits_on_m5_scripts(self) -> None:
        for script in (INSTALL_SH, INSTALL_PY, PUBLISH_SH):
            self.assertTrue(script.is_file(), f"Missing script: {script}")
            mode = script.stat().st_mode
            self.assertTrue(mode & stat.S_IXUSR, f"Script not executable: {script}")

    def test_zero_symlinks_anywhere_in_repo(self) -> None:
        found: list[str] = []
        for dirpath, dirnames, filenames in os.walk(REPO_ROOT, followlinks=False):
            if ".git" in dirnames:
                dirnames.remove(".git")
            for name in dirnames + filenames:
                full = os.path.join(dirpath, name)
                if os.path.islink(full):
                    found.append(full)
        self.assertEqual(found, [], f"Symlinks found inside repo: {found}")

    def test_antigravity_manifest_and_no_root_plugin_json(self) -> None:
        self.assertFalse((REPO_ROOT / "plugin.json").exists(), "Root plugin.json MUST remain absent")
        p = REPO_ROOT / ".antigravity-plugin" / "plugin.json"
        data = json.loads(p.read_text(encoding="utf-8"))
        self.assertEqual(data["$schema"], "https://antigravity.google/schemas/v1/plugin.json")
        self.assertEqual(data["name"], "rig-marketing-skills")
        self.assertEqual(data["skills"], "./skills/")
        self.assertEqual(data["rules"], "./AGENTS.md")
        self.assertEqual(data["entry_alias"], "./GEMINI.md")
        self.assertEqual(data["license"], "MIT")
        self.assertEqual(data["repository"], "https://github.com/mrodgersjs-web/rig-marketing-skills")
        self.assertIs(data["gate_d"]["send_executed_default"], False)
        self.assertIs(data["gate_d"]["allow_bypass"], False)

        adapter_m = json.loads((REPO_ROOT / "adapters/antigravity/manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(adapter_m["harness"], "antigravity")
        self.assertEqual(adapter_m["skill_count"], 25)
        self.assertTrue((REPO_ROOT / "adapters/antigravity/README.md").is_file())

    def test_claude_and_codex_manifests_re_namespaced(self) -> None:
        claude_p = json.loads((REPO_ROOT / ".claude-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(claude_p["name"], "rig-marketing-skills")
        self.assertEqual(claude_p["skills"], "./skills/")
        self.assertEqual(claude_p["repository"], "https://github.com/mrodgersjs-web/rig-marketing-skills")

        claude_mkt = json.loads((REPO_ROOT / ".claude-plugin/marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(claude_mkt["name"], "rig-marketing-skills")
        plugin_names = [p["name"] for p in claude_mkt["plugins"]]
        self.assertIn("rig-marketing-skills", plugin_names)
        self.assertNotIn("marketing-skills", plugin_names)
        self.assertNotIn("graphed", plugin_names)

        codex_p = json.loads((REPO_ROOT / ".codex-plugin/plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(codex_p["name"], "rig-marketing-skills")
        self.assertEqual(codex_p["skills"], "./skills/")
        self.assertEqual(codex_p["repository"], "https://github.com/mrodgersjs-web/rig-marketing-skills")

        agents_mkt = json.loads((REPO_ROOT / ".agents/plugins/marketplace.json").read_text(encoding="utf-8"))
        self.assertEqual(agents_mkt["name"], "rig-marketing-skills")
        agents_plugin_names = [p["name"] for p in agents_mkt["plugins"]]
        self.assertIn("rig-marketing-skills", agents_plugin_names)
        self.assertNotIn("marketing-skills", agents_plugin_names)
        self.assertNotIn("graphed", agents_plugin_names)

    def test_workspace_skill_pointers_25_exact_frontmatter(self) -> None:
        index_data = json.loads((REPO_ROOT / "index.json").read_text(encoding="utf-8"))
        expected_slugs = sorted(s["name"] for s in index_data["skills"])
        self.assertEqual(len(expected_slugs), 25)

        for ptr_root in (REPO_ROOT / ".agents/skills", REPO_ROOT / ".claude/skills"):
            self.assertTrue((ptr_root / "README.md").is_file())
            found_slugs = sorted(p.name for p in ptr_root.iterdir() if p.is_dir())
            self.assertEqual(found_slugs, expected_slugs)
            for slug in expected_slugs:
                ptr_md = ptr_root / slug / "SKILL.md"
                src_md = REPO_ROOT / "skills" / slug / "SKILL.md"
                self.assertFalse(ptr_md.is_symlink())
                ptr_text = ptr_md.read_text(encoding="utf-8")
                self.assertEqual(
                    parse_frontmatter(ptr_text),
                    parse_frontmatter(src_md.read_text(encoding="utf-8")),
                )
                # Every relative markdown link must resolve to canonical skills/<slug>/SKILL.md (never self-loop)
                md_links = re.findall(r"\[[^\]]+\]\(([^)]+)\)", ptr_text)
                self.assertTrue(md_links, f"Expected canonical link in {ptr_md}")
                for rel_link in md_links:
                    resolved = (ptr_md.parent / rel_link).resolve()
                    self.assertNotEqual(resolved, ptr_md.resolve(), f"Self-looping pointer link in {ptr_md}: {rel_link}")
                    self.assertEqual(resolved, src_md.resolve(), f"Broken pointer link in {ptr_md}: {rel_link}")
                self.assertIn(f"../../../skills/{slug}/SKILL.md", ptr_text)
                self.assertNotIn(f"../../skills/{slug}/SKILL.md", ptr_text.replace(f"../../../skills/{slug}/SKILL.md", ""))

    def test_aside_adapter_manifest_and_routine(self) -> None:
        m = json.loads((REPO_ROOT / "adapters/aside/manifest.json").read_text(encoding="utf-8"))
        self.assertEqual(m["harness"], "aside")
        self.assertIs(m["symlinks_allowed"], False)
        self.assertEqual(m["copy_mode"], "hard_copy_only")
        self.assertEqual(m["skill_count"], 25)
        self.assertEqual(m["product_count"], 14)
        self.assertEqual(m["bot_count"], 7)
        self.assertIs(m["gate_d"]["send_executed_default"], False)
        self.assertIs(m["gate_d"]["allow_bypass"], False)

        routine_text = (REPO_ROOT / "adapters/aside/ROUTINE.md").read_text(encoding="utf-8")
        fm = parse_frontmatter(routine_text)
        self.assertEqual(fm["name"], "rig-marketing-routine")
        self.assertTrue(1 <= len(fm["description"]) <= 1024)
        self.assertIn("bin/grokobot-marketing", routine_text)

    def test_claude_code_commands_and_agentsroom_library_parity(self) -> None:
        cmds = sorted((REPO_ROOT / "adapters/claude-code/commands").glob("*.md"))
        self.assertGreaterEqual(len(cmds), 6)
        for cmd_md in cmds:
            fm = parse_frontmatter(cmd_md.read_text(encoding="utf-8"))
            self.assertTrue(isinstance(fm.get("description"), str) and fm["description"].strip())

        lib = json.loads((REPO_ROOT / "adapters/agentsroom/agentsroom-library.json").read_text(encoding="utf-8"))
        index_data = json.loads((REPO_ROOT / "index.json").read_text(encoding="utf-8"))
        roster = json.loads((REPO_ROOT / "grokobot/bots/roster.json").read_text(encoding="utf-8"))
        catalog = json.loads((REPO_ROOT / "products/catalog.json").read_text(encoding="utf-8"))
        verticals = json.loads((REPO_ROOT / "products/rig-company-os/verticals.json").read_text(encoding="utf-8"))
        exclusions = json.loads((REPO_ROOT / "products/exclusions.json").read_text(encoding="utf-8"))

        self.assertEqual(lib["skill_count"], 25)
        self.assertEqual({s["slug"] for s in lib["skills"]}, {s["name"] for s in index_data["skills"]})
        self.assertEqual(lib["bot_count"], 7)
        self.assertEqual([b["bot_id"] for b in lib["bots"]], [b["bot_id"] for b in roster["bots"]])
        self.assertEqual(lib["product_count"], 14)
        self.assertEqual([p["slug"] for p in lib["products"]], [p["slug"] for p in catalog["products"]])
        self.assertEqual(lib["vertical_count"], len(verticals["verticals"]))
        self.assertEqual(lib["package_count"], 48)
        self.assertEqual(lib["excluded_count"], len(exclusions["exclusions"]))
        self.assertIs(lib["gate_d"]["send_executed_default"], False)
        self.assertIs(lib["gate_d"]["allow_bypass"], False)
        self.assertTrue((REPO_ROOT / "adapters/agentsroom/README.md").is_file())

    def test_codex_7_agent_tomls_exact_parity(self) -> None:
        roster = json.loads((REPO_ROOT / "grokobot/bots/roster.json").read_text(encoding="utf-8"))
        toml_files = sorted((REPO_ROOT / "adapters/codex/agents").glob("*.toml"))
        self.assertEqual(len(toml_files), 7)
        expected_ids = sorted(b["bot_id"] for b in roster["bots"])
        self.assertEqual([p.stem for p in toml_files], expected_ids)

        roster_by_id = {b["bot_id"]: b for b in roster["bots"]}
        for tf in toml_files:
            parsed = tomllib.loads(tf.read_text(encoding="utf-8"))
            bot = roster_by_id[tf.stem]
            self.assertEqual(parsed["name"], bot["bot_id"])
            self.assertEqual(parsed["display_name"], bot["name"])
            self.assertEqual(parsed["spec_path"], bot["spec_path"])
            self.assertEqual(parsed["themes"], bot["themes"])
            self.assertEqual(parsed["skills"], bot["assigned_skills"])
            self.assertEqual(parsed["compatible_products"], bot["compatible_products"])
            self.assertIs(parsed["gate_d"]["send_executed"], False)
            self.assertIs(parsed["gate_d"]["allow_bypass"], False)
            self.assertIs(parsed["gate_d"]["require_typed_approval"], True)
            if bot["bot_id"] == "grokobot-ads":
                self.assertEqual(len(parsed["compatible_products"]), 14)
                self.assertIn("transformfit", parsed["compatible_products"])
                self.assertEqual(parsed["restricted_product_skills"]["transformfit"], ["google-ads"])
            if bot["bot_id"] == "grokobot-analytics":
                self.assertEqual(parsed["gate_d"]["default_action"], "read")


class TestUnifiedHarnessInstaller(unittest.TestCase):
    """Test bin/install-harnesses.sh across all targets, modes, verifiers, and adversarial tamper/symlink cases."""

    def test_dry_run_makes_zero_writes_slim_and_full(self) -> None:
        for mode in ("slim", "full"):
            with tempfile.TemporaryDirectory() as td:
                home = Path(td)
                data = _run_json(
                    self,
                    [str(INSTALL_SH), "--target", "all", "--mode", mode, "--dry-run", "--home", str(home), "--json"],
                    expected_rc=0,
                )
                self.assertEqual(data["status"], "PASS")
                self.assertEqual(data["action"], "dry-run")
                self.assertEqual(data["mode"], mode)
                self.assertEqual(list(home.iterdir()), [], f"--dry-run ({mode}) mutated home directory!")
                self.assertIs(data["gate_d"]["send_executed"], False)

    def test_default_action_is_safe_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            data = _run_json(
                self,
                [str(INSTALL_SH), "--target", "antigravity", "--home", str(home), "--json"],
                expected_rc=0,
            )
            self.assertEqual(data["action"], "dry-run")
            self.assertEqual(list(home.iterdir()), [])

    def test_all_targets_slim_apply_verify_uninstall_idempotent(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            # Apply all in default slim mode
            applied = _run_json(
                self,
                [str(INSTALL_SH), "--target", "all", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            self.assertEqual(applied["status"], "PASS")
            self.assertEqual(applied["mode"], "slim")
            self.assertEqual(applied["targets"], ["antigravity", "aside", "claude-code", "agentsroom", "codex"])
            # Legacy antigravity dir must NOT be created when absent
            self.assertFalse((home / ".gemini" / "antigravity").exists())
            # routing-metadata.json present with exact counts
            rm = json.loads((home / ".gemini/config/skills/grokobot-marketing/routing-metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(rm["counts"], {"skills": 25, "bots": 7, "products": 14, "verticals": 16, "packages": 48, "exclusions": 31})

            # Verify slim installed all 25 lightweight SKILL.md + grokobot-marketing/run.py without full-only heavy assets
            ag_root = home / ".gemini/config/skills"
            ag_ledger = json.loads((ag_root / LEDGER_FILENAME).read_text(encoding="utf-8"))
            self.assertEqual(ag_ledger["skill_count"], 25)
            self.assertEqual(ag_ledger["mode"], "slim")
            self.assertTrue((ag_root / "seo/SKILL.md").is_file())
            self.assertTrue((ag_root / "grokobot-marketing/run.py").is_file())
            self.assertTrue((ag_root / "grokobot-marketing/routing-metadata.json").is_file())
            self.assertFalse((ag_root / "static-ads/generate.sh").exists())

            # Verify without --mode (auto-reads ledger mode = slim)
            verified = _run_json(
                self,
                [str(INSTALL_SH), "--target", "all", "--verify", "--home", str(home), "--json"],
                expected_rc=0,
            )
            self.assertEqual(verified["status"], "PASS")

            # Explicit mode mismatch MUST fail verify
            mismatch = _run_json(
                self,
                [str(INSTALL_SH), "--target", "antigravity", "--mode", "full", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(mismatch["status"], "FAIL")
            self.assertTrue(any("mode mismatch" in e for e in mismatch["errors"]))

            # Uninstall all
            uninstalled = _run_json(
                self,
                [str(INSTALL_SH), "--target", "all", "--uninstall", "--home", str(home), "--json"],
                expected_rc=0,
            )
            self.assertEqual(uninstalled["status"], "PASS")
            # Repeat uninstall is idempotent
            repeat = _run_json(
                self,
                [str(INSTALL_SH), "--target", "all", "--uninstall", "--home", str(home), "--json"],
                expected_rc=0,
            )
            self.assertEqual(repeat["status"], "PASS")
            for r in repeat["results"]:
                self.assertTrue(r["already_absent"])
                self.assertEqual(r["removed_count"], 0)

    def test_antigravity_optional_legacy_mirror(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            (home / ".gemini" / "antigravity").mkdir(parents=True)
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "antigravity", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            self.assertTrue((home / ".gemini/config/skills" / LEDGER_FILENAME).is_file())
            self.assertTrue((home / ".gemini/antigravity/skills" / LEDGER_FILENAME).is_file())
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "antigravity", "--verify", "--home", str(home), "--json"],
                expected_rc=0,
            )
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "antigravity", "--uninstall", "--home", str(home), "--json"],
                expected_rc=0,
            )
            self.assertFalse((home / ".gemini/config/skills" / LEDGER_FILENAME).exists())
            self.assertFalse((home / ".gemini/antigravity/skills" / LEDGER_FILENAME).exists())

    def test_cloud_room_expands_to_claude_code_and_agentsroom(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            # Add unrelated user skill & command to verify uninstall preserves them
            user_skill = home / ".claude/skills/my-custom-skill/SKILL.md"
            user_skill.parent.mkdir(parents=True)
            user_skill.write_text("# My Custom Skill\n", encoding="utf-8")
            user_cmd = home / ".claude/commands/my-cmd.md"
            user_cmd.parent.mkdir(parents=True)
            user_cmd.write_text("# My Cmd\n", encoding="utf-8")

            applied = _run_json(
                self,
                [str(INSTALL_SH), "--target", "cloud-room", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            self.assertEqual(applied["targets"], ["claude-code", "agentsroom"])
            self.assertTrue((home / ".claude/skills/grokobot-marketing/SKILL.md").is_file())
            self.assertTrue((home / ".claude/commands/rig-marketing.md").is_file())
            self.assertTrue((home / ".agentsroom/libraries/rig-marketing-skills.json").is_file())

            _run_json(
                self,
                [str(INSTALL_SH), "--target", "cloud-room", "--verify", "--home", str(home), "--json"],
                expected_rc=0,
            )
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "cloud-room", "--uninstall", "--home", str(home), "--json"],
                expected_rc=0,
            )
            self.assertFalse((home / ".claude/skills/grokobot-marketing").exists())
            self.assertFalse((home / ".agentsroom/libraries/rig-marketing-skills.json").exists())
            # Unrelated user files preserved verbatim!
            self.assertEqual(user_skill.read_text(encoding="utf-8"), "# My Custom Skill\n")
            self.assertEqual(user_cmd.read_text(encoding="utf-8"), "# My Cmd\n")

    def test_aside_profile_resolution_variants_and_full_mode(self) -> None:
        # 1. Existing profile ~/.aside/u/alice/skills AND ~/.aside/u/bob/skills/user
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            (home / ".aside/u/alice/skills").mkdir(parents=True)
            (home / ".aside/u/bob/skills/user").mkdir(parents=True)

            applied = _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--mode", "full", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            self.assertEqual(applied["status"], "PASS")
            alice_root = home / ".aside/u/alice/skills"
            bob_root = home / ".aside/u/bob/skills/user"
            for root in (alice_root, bob_root):
                ledger = json.loads((root / LEDGER_FILENAME).read_text(encoding="utf-8"))
                self.assertEqual(ledger["skill_count"], 25)
                self.assertEqual(ledger["mode"], "full")
                self.assertTrue((root / "grokobot-marketing/ROUTINE.md").is_file())
                self.assertTrue((root / "seo/SKILL.md").is_file())
                # Verify zero symlinks
                for dp, dns, fns in os.walk(root, followlinks=False):
                    for n in dns + fns:
                        self.assertFalse(os.path.islink(os.path.join(dp, n)))

            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--mode", "full", "--verify", "--home", str(home), "--json"],
                expected_rc=0,
            )
            # Downgrade full -> slim retains all 25 lightweight SKILL.md while pruning full-only heavy assets
            full_bytes = sum(
                p.stat().st_size for p in alice_root.rglob("*") if p.is_file() and not p.is_symlink()
            )
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--mode", "slim", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            slim_ledger = json.loads((alice_root / LEDGER_FILENAME).read_text(encoding="utf-8"))
            self.assertEqual(slim_ledger["mode"], "slim")
            self.assertEqual(slim_ledger["skill_count"], 25)
            self.assertTrue((alice_root / "seo/SKILL.md").is_file())
            self.assertFalse((alice_root / "seo/thumbnails").exists())
            self.assertFalse((alice_root / "seo/manifest.yaml").exists())
            self.assertFalse((alice_root / "static-ads/generate.sh").exists())
            slim_bytes = sum(
                p.stat().st_size for p in alice_root.rglob("*") if p.is_file() and not p.is_symlink()
            )
            self.assertLess(slim_bytes, full_bytes)
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--mode", "slim", "--verify", "--home", str(home), "--json"],
                expected_rc=0,
            )

        # 2. ASIDE_SKILLS_DIR env override
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "home"
            custom = Path(td) / "custom-aside-skills"
            home.mkdir()
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
                env_extra={"ASIDE_SKILLS_DIR": str(custom)},
            )
            self.assertTrue((custom / LEDGER_FILENAME).is_file())
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--verify", "--home", str(home), "--json"],
                expected_rc=0,
                env_extra={"ASIDE_SKILLS_DIR": str(custom)},
            )

    def test_aside_zero_symlink_adversarial_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            aside_root = home / ".aside/u/default/skills"
            decoy_file = home / "decoy.txt"
            decoy_file.write_text("decoy\n", encoding="utf-8")
            decoy_dir = home / "decoy_dir"
            decoy_dir.mkdir()

            # Case 1: Top-level file symlink
            top_link = aside_root / "evil-link.txt"
            top_link.symlink_to(decoy_file)
            res = _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue(any("symlink" in e.lower() for e in res["errors"]))
            top_link.unlink()

            # Case 2: Nested file symlink
            nested_link = aside_root / "grokobot-marketing/nested-link.txt"
            nested_link.symlink_to(decoy_file)
            res = _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue(any("symlink" in e.lower() for e in res["errors"]))
            nested_link.unlink()

            # Case 3: Nested directory symlink
            dir_link = aside_root / "linked-dir"
            dir_link.symlink_to(decoy_dir, target_is_directory=True)
            res = _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue(any("symlink" in e.lower() for e in res["errors"]))
            dir_link.unlink()

            # Case 4: Dangling symlink
            dangling = aside_root / "grokobot-marketing/dangling-link"
            dangling.symlink_to(home / "does-not-exist")
            res = _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue(any("symlink" in e.lower() for e in res["errors"]))
            dangling.unlink()

            # Clean tree passes again
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--verify", "--home", str(home), "--json"],
                expected_rc=0,
            )

            # Case 5: Symlinked ASIDE_SKILLS_DIR override rejected
            sym_override = home / "sym-override"
            sym_override.symlink_to(decoy_dir, target_is_directory=True)
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--apply", "--home", str(home), "--json"],
                expected_rc=1,
                env_extra={"ASIDE_SKILLS_DIR": str(sym_override)},
            )

    def test_codex_full_mode_and_agents_md_non_clobber_idempotency(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            agents_md = home / ".codex/AGENTS.md"
            agents_md.parent.mkdir(parents=True)
            user_header = "# User Codex Rules\n\nKeep these exact instructions intact.\n"
            agents_md.write_text(user_header, encoding="utf-8")

            # Apply full mode
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--mode", "full", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            # Repeat apply -> zero duplicate markers!
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--mode", "full", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            text = agents_md.read_text(encoding="utf-8")
            self.assertTrue(text.startswith(user_header))
            self.assertEqual(text.count("<!-- RIG-MARKETING-SKILLS:START -->"), 1)
            self.assertEqual(text.count("<!-- RIG-MARKETING-SKILLS:END -->"), 1)

            # Verify full mode (25 skills in both .codex/skills and .agents/skills, 7 TOMLs, managed block)
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--mode", "full", "--verify", "--home", str(home), "--json"],
                expected_rc=0,
            )
            self.assertEqual(len(list((home / ".codex/agents").glob("*.toml"))), 7)
            self.assertTrue((home / ".agents/skills/seo/SKILL.md").is_file())

            # Append a user footer AFTER managed block; verify still passes (only managed block hashed)
            user_footer = "\n## User Footer\nDo not delete me.\n"
            agents_md.write_text(text + user_footer, encoding="utf-8")
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--verify", "--home", str(home), "--json"],
                expected_rc=0,
            )

            # Tamper INSIDE managed block -> verify MUST fail!
            before_tamper = agents_md.read_text(encoding="utf-8")
            tampered = before_tamper.replace("Strict drafts-only", "TAMPERED")
            self.assertNotEqual(tampered, before_tamper)
            agents_md.write_text(tampered, encoding="utf-8")
            bad = _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue(any("SHA-256 mismatch" in e for e in bad["errors"]))

            # Restore and uninstall -> strips ONLY managed block, preserves BOTH header and footer!
            agents_md.write_text(text + user_footer, encoding="utf-8")
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--uninstall", "--home", str(home), "--json"],
                expected_rc=0,
            )
            remaining = agents_md.read_text(encoding="utf-8")
            self.assertNotIn("RIG-MARKETING-SKILLS:START", remaining)
            self.assertIn("Keep these exact instructions intact.", remaining)
            self.assertIn("Do not delete me.", remaining)

        # Fresh AGENTS.md created by installer is deleted on uninstall
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            self.assertTrue((home / ".codex/AGENTS.md").is_file())
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--uninstall", "--home", str(home), "--json"],
                expected_rc=0,
            )
            self.assertFalse((home / ".codex/AGENTS.md").exists())

    def test_ledger_tamper_and_missing_file_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            # 1. Tamper installed SKILL.md
            skill_md = home / ".claude/skills/grokobot-marketing/SKILL.md"
            orig = skill_md.read_text(encoding="utf-8")
            skill_md.write_text(orig + "\n<!-- tampered -->\n", encoding="utf-8")
            res = _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue(any("SHA-256 mismatch" in e for e in res["errors"]))
            skill_md.write_text(orig, encoding="utf-8")

            # 2. Tamper extra_file (slash command)
            cmd_md = home / ".claude/commands/rig-marketing.md"
            orig_cmd = cmd_md.read_text(encoding="utf-8")
            cmd_md.write_text(orig_cmd + "\nTAMPER\n", encoding="utf-8")
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            cmd_md.write_text(orig_cmd, encoding="utf-8")

            # 3. Delete installed file
            cmd_md.unlink()
            res = _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue(any("missing installed extra file" in e for e in res["errors"]))

    def test_intermediate_directory_symlink_attack_rejected_all_targets(self) -> None:
        # 1. claude-code: intermediate symlink on files AND extra_files
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            home = base / "home"
            victim_skills = base / "external_victim_skills"
            victim_cmds = base / "external_victim_cmds"
            home.mkdir()
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--mode", "slim", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            skill_dir = home / ".claude/skills/grokobot-marketing"
            shutil.copytree(skill_dir, victim_skills)
            shutil.rmtree(skill_dir)
            skill_dir.symlink_to(victim_skills, target_is_directory=True)

            # --verify MUST fail
            v = _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue(any("symlink" in e.lower() for e in v["errors"]))

            # --uninstall MUST fail, preserve external victim files AND preserve ledger
            u = _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--uninstall", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue(any("symlink" in e.lower() for e in u["errors"]))
            self.assertTrue((victim_skills / "SKILL.md").is_file())
            self.assertTrue((victim_skills / "run.py").is_file())
            self.assertTrue((home / ".claude/skills" / LEDGER_FILENAME).is_file())

            # re---apply MUST fail without touching external victim
            a = _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--mode", "slim", "--apply", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(a["status"], "FAIL")
            self.assertTrue((victim_skills / "SKILL.md").is_file())

            # Restore skill_dir and symlink extra_files dir (.claude/commands)
            skill_dir.unlink()
            shutil.copytree(victim_skills, skill_dir)
            cmds_dir = home / ".claude/commands"
            shutil.copytree(cmds_dir, victim_cmds)
            shutil.rmtree(cmds_dir)
            cmds_dir.symlink_to(victim_cmds, target_is_directory=True)

            _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--uninstall", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue((victim_cmds / "rig-marketing.md").is_file())
            self.assertTrue((home / ".claude/skills" / LEDGER_FILENAME).is_file())
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--apply", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue((victim_cmds / "rig-marketing.md").is_file())

        # 2. aside: intermediate symlink under skills root during uninstall & stale downgrade re-apply
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            home = base / "home"
            victim = base / "aside_victim"
            home.mkdir()
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--mode", "full", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            seo_dir = home / ".aside/u/default/skills/seo"
            shutil.copytree(seo_dir, victim)
            shutil.rmtree(seo_dir)
            seo_dir.symlink_to(victim, target_is_directory=True)

            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--uninstall", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue((victim / "SKILL.md").is_file())
            self.assertTrue((home / ".aside/u/default/skills" / LEDGER_FILENAME).is_file())
            # Mode downgrade full -> slim must NOT delete victim files via stale cleanup
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--mode", "slim", "--apply", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue((victim / "SKILL.md").is_file())

        # 3. codex: intermediate symlink on .codex/agents (extra_files) AND managed_blocks confinement
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            home = base / "home"
            victim_agents = base / "codex_agents_victim"
            home.mkdir()
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--mode", "slim", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            agents_dir = home / ".codex/agents"
            shutil.copytree(agents_dir, victim_agents)
            shutil.rmtree(agents_dir)
            agents_dir.symlink_to(victim_agents, target_is_directory=True)

            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--uninstall", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(len(list(victim_agents.glob("*.toml"))), 7)
            self.assertTrue((home / ".codex/skills" / LEDGER_FILENAME).is_file())
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--mode", "slim", "--apply", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(len(list(victim_agents.glob("*.toml"))), 7)

            # Restore agents_dir; test tampered managed_blocks targeting arbitrary file under --home (.bashrc)
            agents_dir.unlink()
            shutil.copytree(victim_agents, agents_dir)
            bashrc = home / ".bashrc"
            bashrc.write_text("# user bashrc\n", encoding="utf-8")
            ledger_p = home / ".codex/skills" / LEDGER_FILENAME
            ldata = json.loads(ledger_p.read_text(encoding="utf-8"))
            ldata["managed_blocks"].append(
                {
                    "path": ".bashrc",
                    "start_marker": "<!-- RIG-MARKETING-SKILLS:START -->",
                    "end_marker": "<!-- RIG-MARKETING-SKILLS:END -->",
                    "block_sha256": "deadbeef",
                    "created_file": True,
                }
            )
            ledger_p.write_text(json.dumps(ldata, indent=2), encoding="utf-8")
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--uninstall", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(bashrc.read_text(encoding="utf-8"), "# user bashrc\n")
            self.assertTrue(ledger_p.is_file())

    def test_codex_verify_blocks_toml_traversal_and_missing_commands(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            home = base / "home"
            home.mkdir()
            outside_toml = base / "outside.toml"
            outside_toml.write_text("NOT VALID TOML [[[[[\n", encoding="utf-8")

            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--mode", "slim", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            ledger_p = home / ".codex/skills" / LEDGER_FILENAME
            ldata = json.loads(ledger_p.read_text(encoding="utf-8"))
            ldata["extra_files"][".codex/agents/../../../outside.toml"] = "deadbeef"
            ledger_p.write_text(json.dumps(ldata, indent=2), encoding="utf-8")

            res = _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue(any("traversal" in e.lower() for e in res["errors"]))
            # Must NEVER open or leak parse error from outside.toml
            self.assertFalse(any("invalid toml" in e.lower() for e in res["errors"]), f"Leaked outside TOML read: {res['errors']}")

            # Missing .codex/commands/ entries in ledger MUST fail verify
            ldata2 = json.loads(ledger_p.read_text(encoding="utf-8"))
            ldata2["extra_files"] = {
                k: v for k, v in ldata2["extra_files"].items() if not k.startswith(".codex/commands/") and ".." not in k
            }
            ledger_p.write_text(json.dumps(ldata2, indent=2), encoding="utf-8")
            res2 = _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertTrue(any("no slash commands" in e.lower() for e in res2["errors"]))

    def test_aside_skills_dir_under_home_parent_symlink_and_blank_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            home = base / "home"
            outside = base / "outside_target"
            home.mkdir()
            outside.mkdir()
            sym_parent = home / "sym_parent"
            sym_parent.symlink_to(outside, target_is_directory=True)
            override_dir = sym_parent / "skills"

            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--apply", "--home", str(home), "--json"],
                expected_rc=1,
                env_extra={"ASIDE_SKILLS_DIR": str(override_dir)},
            )
            self.assertFalse((outside / "skills").exists(), "Aside wrote through symlinked parent inside --home!")

            _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
                env_extra={"ASIDE_SKILLS_DIR": str(override_dir)},
            )

            # Empty/whitespace ASIDE_SKILLS_DIR rejected
            for bad_val in ("", "   "):
                _run_json(
                    self,
                    [str(INSTALL_SH), "--target", "aside", "--apply", "--home", str(home), "--json"],
                    expected_rc=1,
                    env_extra={"ASIDE_SKILLS_DIR": bad_val},
                )

    def test_malformed_ledger_metadata_types_and_nonutf8_agents_md_clean_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "all", "--mode", "slim", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )

            codex_ledger = home / ".codex/skills" / LEDGER_FILENAME
            orig_codex_ledger = codex_ledger.read_text(encoding="utf-8")

            bad_mutations: list[dict[str, Any]] = [
                {"files": None},
                {"files": ["not-a-dict"]},
                {"files": {".": "abc"}},
                {"files": {"./": "abc"}},
                {"extra_files": None},
                {"extra_files": 123},
                {"managed_blocks": "bad"},
                {"managed_blocks": ["not-a-dict"]},
            ]
            for mut in bad_mutations:
                data = json.loads(orig_codex_ledger)
                data.update(mut)
                codex_ledger.write_text(json.dumps(data, indent=2), encoding="utf-8")
                v = _run_json(
                    self,
                    [str(INSTALL_SH), "--target", "codex", "--verify", "--home", str(home), "--json"],
                    expected_rc=1,
                )
                self.assertEqual(v["status"], "FAIL")
                u = _run_json(
                    self,
                    [str(INSTALL_SH), "--target", "codex", "--uninstall", "--home", str(home), "--json"],
                    expected_rc=1,
                )
                self.assertEqual(u["status"], "FAIL")
                self.assertTrue(codex_ledger.is_file(), f"Ledger deleted on failed uninstall for mutation {mut}")

            # Restore codex ledger; test non-UTF-8 ~/.codex/AGENTS.md on verify, apply, uninstall (clean JSON, empty stderr)
            codex_ledger.write_text(orig_codex_ledger, encoding="utf-8")
            agents_md = home / ".codex/AGENTS.md"
            agents_md.write_bytes(b"\xff\xfe\x00\x80invalid-utf8")
            for flag in ("--verify", "--apply", "--uninstall"):
                res = _run_json(
                    self,
                    [str(INSTALL_SH), "--target", "codex", flag, "--home", str(home), "--json"],
                    expected_rc=1,
                )
                self.assertEqual(res["status"], "FAIL")

            # AgentsRoom library JSON with gate_d: null -> clean JSON failure, empty stderr
            ar_lib = home / ".agentsroom/libraries/rig-marketing-skills.json"
            ar_data = json.loads(ar_lib.read_text(encoding="utf-8"))
            ar_data["gate_d"] = None
            ar_lib.write_text(json.dumps(ar_data, indent=2), encoding="utf-8")
            res_ar = _run_json(
                self,
                [str(INSTALL_SH), "--target", "agentsroom", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(res_ar["status"], "FAIL")

    def test_failed_uninstall_is_atomic_and_preserves_ledger_on_corrupt_agents_md(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--mode", "slim", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            agents_md = home / ".codex/AGENTS.md"
            # Corrupt markers (duplicate START)
            agents_md.write_text(
                "<!-- RIG-MARKETING-SKILLS:START -->\nfoo\n<!-- RIG-MARKETING-SKILLS:START -->\n<!-- RIG-MARKETING-SKILLS:END -->\n",
                encoding="utf-8",
            )
            res = _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--uninstall", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(res["status"], "FAIL")
            self.assertTrue(any("corrupt agents.md" in e.lower() for e in res["errors"]))
            # Atomic validate-before-mutate: ledger AND installed files MUST remain intact
            self.assertTrue((home / ".codex/skills" / LEDGER_FILENAME).is_file())
            self.assertTrue((home / ".codex/skills/grokobot-marketing/SKILL.md").is_file())
            self.assertEqual(len(list((home / ".codex/agents").glob("*.toml"))), 7)

    def test_omitted_ledger_keys_and_codex_mirror_parity_fail_closed(self) -> None:
        # 1. Codex: omitting managed_blocks or extra_files (even after deleting AGENTS.md/agents/commands) MUST fail verify & uninstall
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--mode", "slim", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            ledger_p = home / ".codex/skills" / LEDGER_FILENAME
            orig_ledger = ledger_p.read_text(encoding="utf-8")

            # 1a. Drop .agents/skills/* mirror entries from extra_files + tamper mirror run.py -> verify MUST fail
            dropped_mirror = json.loads(orig_ledger)
            dropped_mirror["extra_files"] = {
                k: v for k, v in dropped_mirror["extra_files"].items() if not k.startswith(".agents/skills/")
            }
            ledger_p.write_text(json.dumps(dropped_mirror, indent=2), encoding="utf-8")
            mirror_run = home / ".agents/skills/grokobot-marketing/run.py"
            if mirror_run.is_file():
                mirror_run.write_text("# TAMPERED\n", encoding="utf-8")
            res_mirror = _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(res_mirror["status"], "FAIL")
            self.assertTrue(any(".agents/skills mirror" in e.lower() for e in res_mirror["errors"]))

            # 1b. Omit managed_blocks & delete AGENTS.md -> verify & uninstall MUST fail preserving ledger
            no_mb = json.loads(orig_ledger)
            del no_mb["managed_blocks"]
            ledger_p.write_text(json.dumps(no_mb, indent=2), encoding="utf-8")
            (home / ".codex/AGENTS.md").unlink()
            res_no_mb_v = _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(res_no_mb_v["status"], "FAIL")
            res_no_mb_u = _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--uninstall", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(res_no_mb_u["status"], "FAIL")
            self.assertTrue(ledger_p.is_file())

            # 1c. Omit extra_files & delete agents/commands -> verify & uninstall MUST fail preserving ledger
            no_ef = json.loads(orig_ledger)
            del no_ef["extra_files"]
            ledger_p.write_text(json.dumps(no_ef, indent=2), encoding="utf-8")
            shutil.rmtree(home / ".codex/agents")
            shutil.rmtree(home / ".codex/commands")
            res_no_ef_v = _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(res_no_ef_v["status"], "FAIL")
            res_no_ef_u = _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--uninstall", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(res_no_ef_u["status"], "FAIL")
            self.assertTrue(ledger_p.is_file())

        # 2. Claude Code: omitting extra_files & deleting .claude/commands -> verify & uninstall MUST fail preserving ledger
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--mode", "slim", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            cl_ledger = home / ".claude/skills" / LEDGER_FILENAME
            cl_data = json.loads(cl_ledger.read_text(encoding="utf-8"))
            del cl_data["extra_files"]
            cl_ledger.write_text(json.dumps(cl_data, indent=2), encoding="utf-8")
            shutil.rmtree(home / ".claude/commands")

            res_cl_v = _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(res_cl_v["status"], "FAIL")
            res_cl_u = _run_json(
                self,
                [str(INSTALL_SH), "--target", "claude-code", "--uninstall", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(res_cl_u["status"], "FAIL")
            self.assertTrue(cl_ledger.is_file())

    def test_ledger_stripped_grokobot_run_py_fails_verify(self) -> None:
        # Stripping grokobot-marketing/run.py from ledger JSON AND deleting it on disk MUST fail --verify (exit 1).
        for target, ledger_rel, run_rel in (
            ("antigravity", ".gemini/config/skills", "grokobot-marketing/run.py"),
            ("codex", ".codex/skills", "grokobot-marketing/run.py"),
        ):
            with self.subTest(target=target), tempfile.TemporaryDirectory() as td:
                home = Path(td)
                _run_json(
                    self,
                    [str(INSTALL_SH), "--target", target, "--mode", "slim", "--apply", "--home", str(home), "--json"],
                    expected_rc=0,
                )
                skills_root = home / ledger_rel
                ledger_p = skills_root / LEDGER_FILENAME
                data = json.loads(ledger_p.read_text(encoding="utf-8"))
                self.assertIn(run_rel, data["files"])
                del data["files"][run_rel]
                if target == "codex" and isinstance(data.get("extra_files"), dict):
                    data["extra_files"].pop(f".agents/skills/{run_rel}", None)
                    mirror_run = home / ".agents/skills" / run_rel
                    if mirror_run.is_file():
                        mirror_run.unlink()
                ledger_p.write_text(json.dumps(data, indent=2), encoding="utf-8")
                (skills_root / run_rel).unlink()

                res = _run_json(
                    self,
                    [str(INSTALL_SH), "--target", target, "--verify", "--home", str(home), "--json"],
                    expected_rc=1,
                )
                self.assertEqual(res["status"], "FAIL")
                self.assertTrue(
                    any("grokobot-marketing/run.py" in e for e in res["errors"]),
                    f"expected grokobot-marketing/run.py error, got: {res['errors']}",
                )

    def test_aside_skills_dir_dotdot_traversal_rejected_before_mkdir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            home = base / "home"
            outside = base / "outside"
            home.mkdir()
            outside.mkdir()
            (home / "sym_parent").symlink_to(outside, target_is_directory=True)
            dotdot_override = f"{home}/nonexistent/../sym_parent/skills"

            res = _run_json(
                self,
                [str(INSTALL_SH), "--target", "aside", "--mode", "slim", "--apply", "--home", str(home), "--json"],
                expected_rc=1,
                env_extra={"ASIDE_SKILLS_DIR": dotdot_override},
            )
            self.assertEqual(res["status"], "FAIL")
            self.assertFalse((home / "nonexistent").exists(), "Created nonexistent parent before rejecting '..'!")
            self.assertEqual(list(outside.iterdir()), [], "Mutated outside directory through symlink via '..'!")

    def test_codex_duplicate_managed_blocks_rejected_atomically(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td)
            _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--mode", "slim", "--apply", "--home", str(home), "--json"],
                expected_rc=0,
            )
            ledger_p = home / ".codex/skills" / LEDGER_FILENAME
            ldata = json.loads(ledger_p.read_text(encoding="utf-8"))
            ldata["managed_blocks"] = [ldata["managed_blocks"][0], dict(ldata["managed_blocks"][0])]
            ledger_p.write_text(json.dumps(ldata, indent=2), encoding="utf-8")

            res_v = _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--verify", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(res_v["status"], "FAIL")
            self.assertTrue(any("duplicate managed_blocks" in e.lower() for e in res_v["errors"]))

            res_u = _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--uninstall", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(res_u["status"], "FAIL")
            self.assertTrue(any("duplicate managed_blocks" in e.lower() for e in res_u["errors"]))
            # Atomic: skills, AGENTS.md, and ledger MUST all remain intact
            self.assertTrue(ledger_p.is_file())
            self.assertTrue((home / ".codex/AGENTS.md").is_file())
            self.assertTrue((home / ".codex/skills/grokobot-marketing/SKILL.md").is_file())

    def test_codex_dry_run_rejects_symlinked_codex_skills_dir(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            home = base / "home"
            outside = base / "outside"
            home.mkdir()
            outside.mkdir()
            (home / ".codex").mkdir()
            (home / ".codex/skills").symlink_to(outside, target_is_directory=True)

            res = _run_json(
                self,
                [str(INSTALL_SH), "--target", "codex", "--mode", "slim", "--dry-run", "--home", str(home), "--json"],
                expected_rc=1,
            )
            self.assertEqual(res["status"], "FAIL")
            self.assertTrue(any("symlink" in e.lower() for e in res["errors"]))


class TestGateDPublishGithubFork(unittest.TestCase):
    """Test bin/publish-github-fork.sh collision guard, bypass rejection, Gate-D hold, and dormant approval."""

    def test_dry_run_exits_0_and_dormant(self) -> None:
        data = _run_json(self, [str(PUBLISH_SH), "--dry-run", "--json"], expected_rc=0)
        self.assertEqual(data["status"], "PASS")
        self.assertEqual(data["mode"], "dry_run")
        self.assertEqual(data["repo"], "mrodgersjs-web/rig-marketing-skills")
        self.assertTrue(data["collision_guard_passed"])
        self.assertEqual(data["gate_d"]["status"], "DRAFT_ONLY_AWAITING_APPROVAL")
        self.assertIs(data["gate_d"]["send_executed"], False)
        self.assertTrue(len(data["planned_commands"]) >= 3)

    def test_live_without_approve_holds_exit_2(self) -> None:
        data = _run_json(self, [str(PUBLISH_SH), "--json"], expected_rc=2)
        self.assertEqual(data["status"], "FAIL")
        self.assertEqual(data["mode"], "held")
        self.assertEqual(data["gate_d"]["status"], "HELD_REQUIRES_APPROVAL")
        self.assertIs(data["gate_d"]["send_executed"], False)
        self.assertTrue(data["gate_d"]["approval_phrase_required"].startswith("APPROVE "))

    def test_hard_collision_guard_blocks_all_variants(self) -> None:
        forbidden_variants = [
            "mrodgersjs-web/marketing-skills",
            "MRODGERSJS-WEB/MARKETING-SKILLS",
            "mrodgersjs-web/marketing-skills.git",
            "mrodgersjs-web/marketing-skills/",
            "https://github.com/mrodgersjs-web/marketing-skills",
            "https://github.com/mrodgersjs-web/marketing-skills.git",
            "https://github.com/mrodgersjs-web/marketing-skills/",
            "http://github.com/mrodgersjs-web/marketing-skills",
            "git@github.com:mrodgersjs-web/marketing-skills.git",
            "ssh://git@github.com/mrodgersjs-web/marketing-skills.git",
            "github.com/mrodgersjs-web/marketing-skills",
            "mrodgersjs-web//marketing-skills",
            "marketing-skills",
            "graphed-inc/marketing-skills",
            "kostja94/marketing-skills",
        ]
        for variant in forbidden_variants:
            # Must block EVEN with --dry-run!
            res = _run_json(
                self,
                [str(PUBLISH_SH), "--dry-run", "--repo", variant, "--json"],
                expected_rc=1,
            )
            self.assertEqual(res["error_code"], "REPO_COLLISION_FORBIDDEN", f"Failed to block {variant!r}")
            self.assertIs(res["collision_guard_passed"], False)
            self.assertEqual(res["gate_d"]["status"], "BLOCKED_COLLISION")
            self.assertIs(res["gate_d"]["send_executed"], False)

            # Must block EVEN with --approve!
            res2 = _run_json(
                self,
                [str(PUBLISH_SH), "--repo", variant, "--run-id", "run-test-001", "--approve", "APPROVE run-test-001", "--json"],
                expected_rc=1,
            )
            self.assertEqual(res2["error_code"], "REPO_COLLISION_FORBIDDEN")
            self.assertIs(res2["gate_d"]["send_executed"], False)

    def test_bypass_flags_and_env_vars_rejected(self) -> None:
        for flag in ("--yes", "-y", "--force", "-f", "--bypass-gate-d", "--skip-gate-d", "--no-gate-d", "--auto-approve", "--live"):
            res = _run_json(
                self,
                [str(PUBLISH_SH), "--dry-run", flag, "--json"],
                expected_rc=1,
            )
            self.assertEqual(res["error_code"], "GATE_D_BYPASS_FORBIDDEN", f"Flag {flag!r} not rejected")
            self.assertEqual(res["gate_d"]["status"], "BLOCKED_BYPASS_ATTEMPT")
            self.assertIs(res["gate_d"]["send_executed"], False)

        for k, v in (
            ("GATE_D_BYPASS", "1"),
            ("RIG_GATE_D", "off"),
            ("ACTUATOR_LIVE", "true"),
            ("PAUSER_LIVE", "1"),
            ("ALLOW_AUTO_SEND", "yes"),
        ):
            res = _run_json(
                self,
                [str(PUBLISH_SH), "--dry-run", "--json"],
                expected_rc=1,
                env_extra={k: v},
            )
            self.assertEqual(res["error_code"], "GATE_D_BYPASS_FORBIDDEN", f"Env {k}={v} not rejected")
            self.assertIs(res["gate_d"]["send_executed"], False)

    def test_approve_strict_match_and_dormant_execution(self) -> None:
        # Reject mismatched, lowercase, padded, double-space
        bad_cases = [
            (["--run-id", "run-abc-01", "--approve", "APPROVE run-wrong-02"], "mismatch"),
            (["--run-id", "run-abc-01", "--approve", "approve run-abc-01"], "lowercase"),
            (["--run-id", "run-abc-01", "--approve", "APPROVE run-abc-01 "], "trailing space"),
            (["--run-id", "run-abc-01", "--approve", " APPROVE run-abc-01"], "leading space"),
            (["--approve", "approve run-abc-01"], "standalone lowercase"),
            (["--approve", "APPROVE  run-abc-01"], "double space"),
            (["--approve", "YES"], "non-approve phrase"),
        ]
        for extra_args, label in bad_cases:
            res = _run_json(self, [str(PUBLISH_SH), *extra_args, "--json"], expected_rc=1)
            self.assertEqual(res["gate_d"]["status"], "REJECTED_APPROVAL", f"Failed to reject {label}")
            self.assertIs(res["gate_d"]["send_executed"], False)

        # Accept exact --run-id + --approve (still dormant: send_executed=false, execution_status=UNAVAILABLE)
        ok = _run_json(
            self,
            [str(PUBLISH_SH), "--run-id", "publish-test-001", "--approve", "APPROVE publish-test-001", "--json"],
            expected_rc=0,
        )
        self.assertEqual(ok["status"], "PASS")
        self.assertEqual(ok["mode"], "approved_dormant")
        self.assertEqual(ok["execution_status"], "UNAVAILABLE")
        self.assertIs(ok["gate_d"]["approved"], True)
        self.assertIs(ok["gate_d"]["send_executed"], False)

        # Also accept standalone exact --approve "APPROVE <valid_run_id>"
        ok2 = _run_json(
            self,
            [str(PUBLISH_SH), "--approve", "APPROVE publish-test-002", "--json"],
            expected_rc=0,
        )
        self.assertEqual(ok2["status"], "PASS")
        self.assertEqual(ok2["run_id"], "publish-test-002")
        self.assertIs(ok2["gate_d"]["approved"], True)
        self.assertIs(ok2["gate_d"]["send_executed"], False)

    def test_publish_hardening_trailing_dot_eq_flag_bundled_short_and_cwd_pushurl_remotes(self) -> None:
        # 1. Trailing dot collision guard bypass MUST be blocked with REPO_COLLISION_FORBIDDEN
        res_dot = _run_json(
            self,
            [str(PUBLISH_SH), "--dry-run", "--repo", "mrodgersjs-web/marketing-skills.", "--json"],
            expected_rc=1,
        )
        self.assertEqual(res_dot["error_code"], "REPO_COLLISION_FORBIDDEN")
        self.assertIs(res_dot["collision_guard_passed"], False)
        self.assertIs(res_dot["gate_d"]["send_executed"], False)

        # 2. --repo=<value> equals-syntax MUST accurately report rejected repo in JSON payload
        res_eq = _run_json(
            self,
            [str(PUBLISH_SH), "--dry-run", "--repo=mrodgersjs-web/marketing-skills", "--json"],
            expected_rc=1,
        )
        self.assertEqual(res_eq["error_code"], "REPO_COLLISION_FORBIDDEN")
        self.assertEqual(res_eq["repo"], "mrodgersjs-web/marketing-skills")
        self.assertIs(res_eq["collision_guard_passed"], False)

        # 3. Bundled short bypass flags (-yf, -fy, -YF) MUST be rejected as GATE_D_BYPASS_FORBIDDEN
        for bundled in ("-yf", "-fy", "-YF"):
            res_b = _run_json(
                self,
                [str(PUBLISH_SH), "--dry-run", bundled, "--json"],
                expected_rc=1,
            )
            self.assertEqual(res_b["error_code"], "GATE_D_BYPASS_FORBIDDEN", f"Failed classifying {bundled}")
            self.assertEqual(res_b["gate_d"]["status"], "BLOCKED_BYPASS_ATTEMPT")
            self.assertIs(res_b["gate_d"]["send_executed"], False)

        # 4. CWD git repo with colliding origin (standard, explicit port :22/:443, query ?tab=readme)
        colliding_remote_urls = [
            "https://github.com/mrodgersjs-web/marketing-skills.git",
            "git@github.com:mrodgersjs-web/marketing-skills.git",
            "ssh://git@github.com:22/mrodgersjs-web/marketing-skills.git",
            "https://github.com:443/mrodgersjs-web/marketing-skills.git",
            "https://github.com/mrodgersjs-web/marketing-skills?tab=readme",
        ]
        for remote_url in colliding_remote_urls:
            with tempfile.TemporaryDirectory() as td:
                tmp_repo = Path(td)
                subprocess.run(["git", "init", "-q", str(tmp_repo)], check=True)
                subprocess.run(["git", "-C", str(tmp_repo), "remote", "add", "origin", remote_url], check=True)
                res_r = _run_json(
                    self,
                    [str(PUBLISH_SH), "--dry-run", "--json"],
                    expected_rc=1,
                    cwd=tmp_repo,
                )
                self.assertEqual(res_r["error_code"], "REPO_COLLISION_FORBIDDEN", f"Missed remote {remote_url!r}")
                self.assertIs(res_r["collision_guard_passed"], False)
                self.assertIs(res_r["gate_d"]["send_executed"], False)

        # 5. Safe fetch URL + colliding remote.origin.pushurl MUST be blocked
        with tempfile.TemporaryDirectory() as td:
            tmp_repo = Path(td)
            subprocess.run(["git", "init", "-q", str(tmp_repo)], check=True)
            subprocess.run(
                ["git", "-C", str(tmp_repo), "remote", "add", "origin", "https://github.com/mrodgersjs-web/rig-marketing-skills.git"],
                check=True,
            )
            subprocess.run(
                ["git", "-C", str(tmp_repo), "remote", "set-url", "--push", "origin", "https://github.com/mrodgersjs-web/marketing-skills.git"],
                check=True,
            )
            res_push = _run_json(
                self,
                [str(PUBLISH_SH), "--dry-run", "--json"],
                expected_rc=1,
                cwd=tmp_repo,
            )
            self.assertEqual(res_push["error_code"], "REPO_COLLISION_FORBIDDEN")
            self.assertIs(res_push["collision_guard_passed"], False)
            self.assertIs(res_push["gate_d"]["send_executed"], False)

    def test_publish_remote_url_normalization_and_duplicate_repo_last_wins(self) -> None:
        # 1. CWD remote URL variants that previously bypassed or failed open MUST all fail closed
        adversarial_remotes = [
            "https://github.com/mrodgersjs-web/marketing-skills..git",
            "https://github.com./mrodgersjs-web/marketing-skills.git",
            "git@github.com.:mrodgersjs-web/marketing-skills.git",
            "ssh://git@ssh.github.com:443/mrodgersjs-web/marketing-skills.git",
            "git+ssh://git@github.com/mrodgersjs-web/marketing-skills.git",
            "ssh+git://git@github.com/mrodgersjs-web/marketing-skills.git",
            "https://user:p@ss@github.com/mrodgersjs-web/marketing-skills.git",
        ]
        for remote_url in adversarial_remotes:
            with tempfile.TemporaryDirectory() as td:
                tmp_repo = Path(td)
                subprocess.run(["git", "init", "-q", str(tmp_repo)], check=True)
                subprocess.run(["git", "-C", str(tmp_repo), "remote", "add", "origin", remote_url], check=True)
                for args in (
                    ["--dry-run", "--json"],
                    ["--run-id", "run-adv-001", "--approve", "APPROVE run-adv-001", "--json"],
                ):
                    res = _run_json(
                        self,
                        [str(PUBLISH_SH), *args],
                        expected_rc=1,
                        cwd=tmp_repo,
                    )
                    self.assertEqual(
                        res["error_code"],
                        "REPO_COLLISION_FORBIDDEN",
                        f"Remote {remote_url!r} bypassed guard with args {args}: {res}",
                    )
                    self.assertIs(res["collision_guard_passed"], False)
                    self.assertIs(res["gate_d"]["send_executed"], False)

        # 2. Duplicate --repo flags MUST report last-wins value matching argparse
        res_dup = _run_json(
            self,
            [
                str(PUBLISH_SH),
                "--dry-run",
                "--repo",
                "safe/repo",
                "--repo",
                "mrodgersjs-web/marketing-skills",
                "--json",
            ],
            expected_rc=1,
        )
        self.assertEqual(res_dup["error_code"], "REPO_COLLISION_FORBIDDEN")
        self.assertEqual(res_dup["repo"], "mrodgersjs-web/marketing-skills")
        self.assertIs(res_dup["collision_guard_passed"], False)
        self.assertIs(res_dup["gate_d"]["send_executed"], False)

    def test_publish_remote_helper_percent_encoding_and_dot_segment_bypasses(self) -> None:
        # 1. All remote-helper, percent-encoded, mid-path dot-segment, and multi-dot host bypasses
        # MUST fail closed across --dry-run, live (no --approve), and valid --approve.
        bypass_remotes = [
            "https://github.com/mrodgersjs-web/./marketing-skills.git",
            "git@github.com:mrodgersjs-web/./marketing-skills.git",
            "https::https://github.com/mrodgersjs-web/marketing-skills.git",
            "http::https://github.com/mrodgersjs-web/marketing-skills.git",
            "https::http::https://github.com/mrodgersjs-web/marketing-skills.git",
            "https://github.com/mrodgersjs-web/marketing%2dskills.git",
            "https://github.com/mrodgersjs-web/marketing%252dskills.git",
            "https://github.com/%6drodgersjs-web/marketing-skills.git",
            "https://github.com/foo/%2e%2e/mrodgersjs-web/marketing-skills.git",
            "https://github.com/mrodgersjs-web/%2e/marketing-skills.git",
            "git@github.com:%6drodgersjs-web/%2e/marketing%2dskills.git",
            "https://github.com../mrodgersjs-web/marketing-skills.git",
            "https://github.com/mrodgersjs-web/marketing-skills%20.git",
            "https://github.com/mrodgersjs-web/marketing-skills%5c.git",
        ]
        modes = (
            ["--dry-run", "--json"],
            ["--json"],
            ["--run-id", "run-iter4-001", "--approve", "APPROVE run-iter4-001", "--json"],
        )
        for remote_url in bypass_remotes:
            with tempfile.TemporaryDirectory() as td:
                tmp_repo = Path(td)
                subprocess.run(["git", "init", "-q", str(tmp_repo)], check=True)
                subprocess.run(["git", "-C", str(tmp_repo), "remote", "add", "origin", remote_url], check=True)
                for args in modes:
                    res = _run_json(
                        self,
                        [str(PUBLISH_SH), *args],
                        expected_rc=1,
                        cwd=tmp_repo,
                    )
                    self.assertEqual(
                        res["error_code"],
                        "REPO_COLLISION_FORBIDDEN",
                        f"Remote {remote_url!r} bypassed guard with args {args}: {res}",
                    )
                    self.assertEqual(res["status"], "FAIL")
                    self.assertIs(res["collision_guard_passed"], False)
                    self.assertEqual(res["gate_d"]["status"], "BLOCKED_COLLISION")
                    self.assertIs(res["gate_d"]["send_executed"], False)

        # 2. Safe fetch URL + colliding pushurl using remote-helper / percent-encoding / mid-path dot
        for push_url in (
            "https::https://github.com/mrodgersjs-web/marketing-skills.git",
            "https://github.com/mrodgersjs-web/marketing%2dskills.git",
            "https://github.com/mrodgersjs-web/./marketing-skills.git",
        ):
            with tempfile.TemporaryDirectory() as td:
                tmp_repo = Path(td)
                subprocess.run(["git", "init", "-q", str(tmp_repo)], check=True)
                subprocess.run(
                    ["git", "-C", str(tmp_repo), "remote", "add", "origin", "https://github.com/mrodgersjs-web/rig-marketing-skills.git"],
                    check=True,
                )
                subprocess.run(
                    ["git", "-C", str(tmp_repo), "remote", "set-url", "--push", "origin", push_url],
                    check=True,
                )
                res_p = _run_json(self, [str(PUBLISH_SH), "--dry-run", "--json"], expected_rc=1, cwd=tmp_repo)
                self.assertEqual(res_p["error_code"], "REPO_COLLISION_FORBIDDEN", f"pushurl {push_url!r} bypassed guard")
                self.assertIs(res_p["collision_guard_passed"], False)
                self.assertIs(res_p["gate_d"]["send_executed"], False)

        # 3. CLI --repo stays strict and rejects %, ::, and mid-path . even on non-colliding targets
        for strict_bad_repo in (
            "https::https://github.com/mrodgersjs-web/rig-marketing-skills.git",
            "mrodgersjs-web/rig-marketing%2dskills",
            "mrodgersjs-web/./rig-marketing-skills",
        ):
            res_s = _run_json(
                self,
                [str(PUBLISH_SH), "--dry-run", "--repo", strict_bad_repo, "--json"],
                expected_rc=1,
            )
            self.assertEqual(res_s["error_code"], "REPO_COLLISION_FORBIDDEN", f"CLI --repo accepted {strict_bad_repo!r}")
            self.assertIs(res_s["collision_guard_passed"], False)
            self.assertIs(res_s["gate_d"]["send_executed"], False)

        # 4. Safe remote URL with remote-helper still passes dry-run, holds live, and approves dormantly
        with tempfile.TemporaryDirectory() as td:
            tmp_repo = Path(td)
            subprocess.run(["git", "init", "-q", str(tmp_repo)], check=True)
            subprocess.run(
                [
                    "git",
                    "-C",
                    str(tmp_repo),
                    "remote",
                    "add",
                    "origin",
                    "https::https://github.com/mrodgersjs-web/rig-marketing-skills.git",
                ],
                check=True,
            )
            dry = _run_json(self, [str(PUBLISH_SH), "--dry-run", "--json"], expected_rc=0, cwd=tmp_repo)
            self.assertEqual(dry["status"], "PASS")
            self.assertIs(dry["collision_guard_passed"], True)
            self.assertIs(dry["gate_d"]["send_executed"], False)
            held = _run_json(self, [str(PUBLISH_SH), "--json"], expected_rc=2, cwd=tmp_repo)
            self.assertEqual(held["error_code"], "GATE_D_HELD_REQUIRES_APPROVAL")
            self.assertIs(held["gate_d"]["send_executed"], False)
            appr = _run_json(
                self,
                [str(PUBLISH_SH), "--run-id", "run-safe-001", "--approve", "APPROVE run-safe-001", "--json"],
                expected_rc=0,
                cwd=tmp_repo,
            )
            self.assertEqual(appr["mode"], "approved_dormant")
            self.assertIs(appr["gate_d"]["send_executed"], False)


class TestDocsAndHygiene(unittest.TestCase):
    """Verify M5 documentation completeness and zero Python bytecode pollution."""

    def test_docs_exist_and_cover_key_contracts(self) -> None:
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertIn("<!-- catalog:start -->", readme)
        self.assertIn("<!-- catalog:end -->", readme)
        self.assertIn("grokobot-marketing", readme)
        self.assertIn("mrodgersjs-web/rig-marketing-skills", readme)
        self.assertIn("mrodgersjs-web/marketing-skills", readme)
        self.assertIn("Rodgers Intelligence Group LLC", readme)
        self.assertIn("Graphed Inc.", readme)
        index_data = json.loads((REPO_ROOT / "index.json").read_text(encoding="utf-8"))
        for s in index_data["skills"]:
            self.assertIn(f"skills/{s['name']}/SKILL.md", readme)

        for rel in ("docs/GITHUB_FORK_GUIDE.md", "docs/HARNESS_SETUP.md", "docs/GROKOBOT_GUIDE.md"):
            content = (REPO_ROOT / rel).read_text(encoding="utf-8")
            self.assertGreater(len(content), 1000, f"{rel} appears incomplete")
            self.assertIn("Gate-D", content)

    def test_no_pycache_or_pyc_in_repo(self) -> None:
        bad: list[str] = []
        for dirpath, dirnames, filenames in os.walk(REPO_ROOT, followlinks=False):
            if ".git" in dirnames:
                dirnames.remove(".git")
            if "__pycache__" in dirnames:
                bad.append(os.path.join(dirpath, "__pycache__"))
            for fn in filenames:
                if fn.endswith(".pyc"):
                    bad.append(os.path.join(dirpath, fn))
        self.assertEqual(bad, [], f"Bytecode files found in repo: {bad}")


if __name__ == "__main__":
    unittest.main()

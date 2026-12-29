#!/usr/bin/env python3
"""Comprehensive pure-stdlib unittest suite for M4 (BMAD Estate & Ralph Loop Pro).

Tests both live repository invariants and isolated planted-failure tamper
scenarios (inside tempfile.TemporaryDirectory) without ever mutating the live
repository.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
VERIFY_BMAD = SCRIPTS_DIR / "verify_bmad.py"
VERIFY_ORDER = SCRIPTS_DIR / "verify_order.py"
RALPH_LOOP = SCRIPTS_DIR / "ralph_loop.py"

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import ralph_loop  # noqa: E402
import verify_bmad  # noqa: E402
import verify_order  # noqa: E402


def _run_script(script: Path, args: list[str], cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, str(script), *args],
        cwd=str(cwd or REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )


def _run_json(
    test: unittest.TestCase,
    script: Path,
    args: list[str],
    expected_rc: int,
) -> dict[str, Any]:
    proc = _run_script(script, [*args, "--json"])
    test.assertEqual(
        proc.returncode,
        expected_rc,
        f"Expected exit {expected_rc} for {script.name} {args}, got {proc.returncode}.\n"
        f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}",
    )
    test.assertEqual(
        proc.stderr,
        "",
        f"Expected empty stderr under --json for {script.name} {args}, got:\n{proc.stderr}",
    )
    return json.loads(proc.stdout)


def _copy_bmad_fixture(dst: Path) -> Path:
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REPO_ROOT / "_bmad", dst / "_bmad", symlinks=False)
    shutil.copytree(REPO_ROOT / "_bmad-output", dst / "_bmad-output", symlinks=False)
    return dst


def _copy_full_m4_fixture(dst: Path) -> Path:
    dst.mkdir(parents=True, exist_ok=True)
    for fname in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "PATH_CONTRACT.json"):
        shutil.copy2(REPO_ROOT / fname, dst / fname, follow_symlinks=False)
    for dname in ("ralph", "_bmad", "_bmad-output"):
        shutil.copytree(REPO_ROOT / dname, dst / dname, symlinks=False)
    return dst


def _rehash_layer_json(output_path: Path, data: dict[str, Any]) -> str:
    new_hash = verify_order.compute_payload_hash(data)
    data["payload_hash"] = new_hash
    output_path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return verify_order.compute_chain_hash(data)


class TestLiveBmadEstate(unittest.TestCase):
    def test_live_verify_bmad_json_pass(self) -> None:
        res = _run_json(self, VERIFY_BMAD, [], expected_rc=0)
        self.assertEqual(res["status"], "PASS")
        self.assertTrue(res["traceability_ok"])
        self.assertEqual(res["errors"], [])
        self.assertEqual(len(res["artifacts_checked"]), 8)
        self.assertTrue(all(res["checks"].values()))
        self.assertEqual(res["summary"]["goals_defined"], 8)
        self.assertEqual(res["summary"]["frs_defined"], 21)
        self.assertEqual(res["summary"]["nfrs_defined"], 8)
        self.assertEqual(res["summary"]["epics_defined"], 6)
        self.assertEqual(res["summary"]["stories_defined"], 23)
        self.assertEqual(res["summary"]["readiness_verdict"], "READY")

    def test_live_verify_bmad_human_pass(self) -> None:
        proc = _run_script(VERIFY_BMAD, [])
        self.assertEqual(proc.returncode, 0)
        self.assertIn("PASS", proc.stdout)
        self.assertEqual(proc.stderr, "")

    def test_live_sprint_status_is_honest(self) -> None:
        sprint_path = REPO_ROOT / "_bmad-output/implementation-artifacts/sprint-status.yaml"
        data = verify_bmad.parse_yaml_strict(sprint_path.read_text(encoding="utf-8"))
        statuses = {e["id"]: e["status"] for e in data["epics"]}
        self.assertEqual(statuses["EPIC-01"], "done")
        self.assertEqual(statuses["EPIC-02"], "in-progress")
        self.assertEqual(statuses["EPIC-03"], "planned")
        self.assertEqual(statuses["EPIC-04"], "done")
        self.assertEqual(statuses["EPIC-05"], "planned")
        self.assertEqual(statuses["EPIC-06"], "planned")
        self.assertIs(data["gate_d"]["send_executed"], False)

    def test_live_executables_and_zero_symlinks_in_m4_paths(self) -> None:
        for script in (VERIFY_BMAD, VERIFY_ORDER, RALPH_LOOP):
            mode = script.stat().st_mode
            self.assertTrue(bool(mode & stat.S_IXUSR), f"{script} must be owner-executable")
            self.assertFalse(script.is_symlink(), f"{script} must not be a symlink")

        m4_roots = [
            REPO_ROOT / "_bmad",
            REPO_ROOT / "_bmad-output",
            REPO_ROOT / "ralph",
            REPO_ROOT / "PATH_CONTRACT.json",
            VERIFY_BMAD,
            VERIFY_ORDER,
            RALPH_LOOP,
            REPO_ROOT / "tests/test_bmad_ralph.py",
        ]
        for entry in m4_roots:
            self.assertFalse(entry.is_symlink(), f"Symlink forbidden: {entry}")
            if entry.is_dir():
                for sub in entry.rglob("*"):
                    self.assertFalse(sub.is_symlink(), f"Symlink forbidden: {sub}")


class TestBmadYamlParserUnit(unittest.TestCase):
    def test_yaml_1_2_core_schema_and_collections(self) -> None:
        sample = (
            "---\n"
            "flag_true: true\n"
            "flag_false: false\n"
            "yes_is_str: yes\n"
            "no_is_str: no\n"
            "num_int: 42\n"
            "num_neg: -7\n"
            "num_float: 3.14\n"
            "empty_val: null\n"
            "flow_list: [\"a, b\", 1, true, false]\n"
            "flow_map: {k1: \"v1\", k2: 2}\n"
            "literal: |-\n"
            "  line one\n"
            "  line two\n"
            "nested:\n"
            "  - id: \"EPIC-01\"\n"
            "    items:\n"
            "      - \"one\"\n"
            "      - \"two\"\n"
            "...\n"
        )
        parsed = verify_bmad.parse_yaml_strict(sample)
        self.assertIs(parsed["flag_true"], True)
        self.assertIs(parsed["flag_false"], False)
        self.assertEqual(parsed["yes_is_str"], "yes")
        self.assertEqual(parsed["no_is_str"], "no")
        self.assertEqual(parsed["num_int"], 42)
        self.assertEqual(parsed["num_neg"], -7)
        self.assertEqual(parsed["num_float"], 3.14)
        self.assertIsNone(parsed["empty_val"])
        self.assertEqual(parsed["flow_list"], ["a, b", 1, True, False])
        self.assertEqual(parsed["flow_map"], {"k1": "v1", "k2": 2})
        self.assertEqual(parsed["literal"], "line one\nline two")
        self.assertEqual(parsed["nested"], [{"id": "EPIC-01", "items": ["one", "two"]}])

    def test_yaml_parser_rejects_malformed_inputs(self) -> None:
        bad_cases = [
            "key:\n\tvalue: 1\n",
            "a: 1\na: 2\n",
            "a: \"unclosed\n",
            "a: [1, 2\n",
            "a: [1, 2,]\n",
            "a: {x: 1, x: 2}\n",
            "a: 1\x00\n",
            "---\na: 1\n---\nb: 2\n",
        ]
        for bad in bad_cases:
            with self.assertRaises(verify_bmad.YamlParseError, msg=f"Should reject: {bad!r}"):
                verify_bmad.parse_yaml_strict(bad)

    def test_yaml_flow_hash_comments_and_quoted_hashes(self) -> None:
        bad_flow_comments = [
            "frs: [FR-01, FR-02 # comment]\n",
            "frs: [FR-01 # comment]\n",
            'frs: ["FR-01" # comment]\n',
            "frs: [# comment]\n",
            "frs: [FR-01, # comment]\n",
            "m: {k: v # comment}\n",
            'm: {k: "v" # comment}\n',
            "m: {# comment}\n",
        ]
        for bad in bad_flow_comments:
            with self.assertRaises(verify_bmad.YamlParseError, msg=f"Should reject flow comment: {bad!r}"):
                verify_bmad.parse_yaml_strict(bad)

        good = (
            'tags: ["#heading", \'#tag\', "a # b"] # trailing comment\n'
            'cfg: {k1: "#val", k2: "x # y"} # trailing comment\n'
            "plain: [FR-01, FR-02] # trailing comment\n"
        )
        parsed = verify_bmad.parse_yaml_strict(good)
        self.assertEqual(parsed["tags"], ["#heading", "#tag", "a # b"])
        self.assertEqual(parsed["cfg"], {"k1": "#val", "k2": "x # y"})
        self.assertEqual(parsed["plain"], ["FR-01", "FR-02"])


class TestBmadPlantedFailures(unittest.TestCase):
    def _fixture(self) -> tempfile.TemporaryDirectory[str]:
        td = tempfile.TemporaryDirectory()
        _copy_bmad_fixture(Path(td.name))
        return td

    def test_01_missing_config_yaml(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            (root / "_bmad/config.yaml").unlink()
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertEqual(res["status"], "FAIL")
            self.assertFalse(res["checks"]["config_yaml"])

    def test_02_missing_workflow_yaml(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            (root / "_bmad/workflows/marketing-skills-delivery.yaml").unlink()
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertEqual(res["status"], "FAIL")
            self.assertFalse(res["checks"]["workflow_yaml"])

    def test_03_missing_prd_md(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            (root / "_bmad-output/planning-artifacts/prd.md").unlink()
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["planning_artifacts"])
            self.assertFalse(res["traceability_ok"])

    def test_04_missing_sprint_status_yaml(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            (root / "_bmad-output/implementation-artifacts/sprint-status.yaml").unlink()
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["sprint_status_yaml"])
            self.assertFalse(res["traceability_ok"])

    def test_05_empty_architecture_md(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            (root / "_bmad-output/planning-artifacts/architecture.md").write_text("   \n\n", encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["traceability_ok"])
            self.assertTrue(any("empty file" in e for e in res["errors"]))

    def test_06_tab_indentation_in_config_yaml(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad/config.yaml"
            p.write_text(p.read_text(encoding="utf-8").replace("  name:", "\tname:", 1), encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["config_yaml"])
            self.assertTrue(any("tab indentation" in e for e in res["errors"]))

    def test_07_unclosed_double_quote_in_sprint_status(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/implementation-artifacts/sprint-status.yaml"
            p.write_text(p.read_text(encoding="utf-8").replace('"EPIC-01"', '"EPIC-01', 1), encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["sprint_status_yaml"])
            self.assertFalse(res["traceability_ok"])
            self.assertTrue(any("unclosed" in e for e in res["errors"]))

    def test_08_duplicate_key_in_config_yaml(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad/config.yaml"
            p.write_text(p.read_text(encoding="utf-8") + '\nbmad_version: "6.0"\n', encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["config_yaml"])
            self.assertTrue(any("duplicate key" in e for e in res["errors"]))

    def test_09_unclosed_flow_list_in_sprint_status(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/implementation-artifacts/sprint-status.yaml"
            p.write_text(
                p.read_text(encoding="utf-8").replace('["FR-01", "FR-02", "FR-03", "FR-04"]', '["FR-01", "FR-02"', 1),
                encoding="utf-8",
            )
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["sprint_status_yaml"])
            self.assertFalse(res["traceability_ok"])
            self.assertTrue(any("unclosed" in e for e in res["errors"]))

    def test_10_gate_d_send_executed_default_true_in_config(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad/config.yaml"
            p.write_text(
                p.read_text(encoding="utf-8").replace("send_executed_default: false", "send_executed_default: true"),
                encoding="utf-8",
            )
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["gate_d_policy"])

    def test_11_delete_fr12_from_architecture(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/planning-artifacts/architecture.md"
            p.write_text(p.read_text(encoding="utf-8").replace("FR-12", "XX-12"), encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["traceability_ok"])
            self.assertTrue(any("FR-12" in e and "architecture.md" in e for e in res["errors"]))

    def test_12_delete_fr18_from_epics(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/planning-artifacts/epics-and-stories.md"
            p.write_text(p.read_text(encoding="utf-8").replace("FR-18", "XX-18"), encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["traceability_ok"])
            self.assertTrue(any("FR-18" in e and "epics-and-stories.md" in e for e in res["errors"]))

    def test_13_add_unmapped_fr22_to_prd_only(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/planning-artifacts/prd.md"
            p.write_text(p.read_text(encoding="utf-8") + "\n### `FR-22` — Orphan Requirement\n", encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["traceability_ok"])
            self.assertTrue(any("FR-22" in e for e in res["errors"]))

    def test_14_delete_fr21_from_prd(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/planning-artifacts/prd.md"
            p.write_text(p.read_text(encoding="utf-8").replace("FR-21", "XX-21"), encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["traceability_ok"])
            self.assertTrue(any("FR-21" in e or "< 21" in e for e in res["errors"]))

    def test_15_remove_epic05_from_sprint_status(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/implementation-artifacts/sprint-status.yaml"
            lines = p.read_text(encoding="utf-8").splitlines()
            start = next(i for i, ln in enumerate(lines) if 'id: "EPIC-05"' in ln)
            end = next(i for i, ln in enumerate(lines) if 'id: "EPIC-06"' in ln)
            p.write_text("\n".join(lines[:start] + lines[end:]) + "\n", encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["traceability_ok"])
            self.assertTrue(any("EPIC-05" in e for e in res["errors"]))

    def test_16_remove_story04_2_from_sprint_status(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/implementation-artifacts/sprint-status.yaml"
            lines = p.read_text(encoding="utf-8").splitlines()
            start = next(i for i, ln in enumerate(lines) if 'id: "STORY-04.2"' in ln)
            end = next(i for i, ln in enumerate(lines) if 'id: "STORY-04.3"' in ln)
            p.write_text("\n".join(lines[:start] + lines[end:]) + "\n", encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["traceability_ok"])
            self.assertTrue(any("STORY-04.2" in e for e in res["errors"]))

    def test_17_invalid_sprint_status_enum(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/implementation-artifacts/sprint-status.yaml"
            p.write_text(p.read_text(encoding="utf-8").replace('status: "done"', 'status: "shipped"', 1), encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["sprint_status_yaml"])
            self.assertTrue(any("invalid status" in e for e in res["errors"]))

    def test_18_contradictory_epic_story_status(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/implementation-artifacts/sprint-status.yaml"
            text = p.read_text(encoding="utf-8")
            marker = '  - id: "EPIC-03"'
            idx = text.index(marker)
            replaced = text[:idx] + text[idx:].replace('status: "planned"', 'status: "done"', 1)
            p.write_text(replaced, encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["sprint_status_yaml"])
            self.assertTrue(any("consistency error" in e for e in res["errors"]))

    def test_19_verdict_not_ready(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/planning-artifacts/implementation-readiness-report.md"
            p.write_text(p.read_text(encoding="utf-8").replace("**Verdict:** READY", "**Verdict:** NOT READY"), encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["readiness_verdict"])

    def test_20_missing_verdict_line(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/planning-artifacts/implementation-readiness-report.md"
            p.write_text(p.read_text(encoding="utf-8").replace("**Verdict:** READY", ""), encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["readiness_verdict"])

    def test_21_strip_gate_d_from_product_brief(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/planning-artifacts/product-brief.md"
            cleaned = (
                p.read_text(encoding="utf-8")
                .replace("Gate-D", "Policy-X")
                .replace("gate-d", "policy-x")
                .replace("drafts-only", "standard")
                .replace("send_executed: false", "noop: 0")
            )
            p.write_text(cleaned, encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["gate_d_policy"])

    def test_22_flip_send_executed_true_in_prd(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/planning-artifacts/prd.md"
            p.write_text(p.read_text(encoding="utf-8").replace("send_executed: false", "send_executed: true", 1), encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["gate_d_policy"])

    def test_23_symlink_prd_md_rejected(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            prd = root / "_bmad-output/planning-artifacts/prd.md"
            alt = root / "real_prd.md"
            shutil.move(str(prd), str(alt))
            os.symlink(str(alt), str(prd))
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["planning_artifacts"])
            self.assertFalse(res["traceability_ok"])
            self.assertTrue(any("symlink" in e for e in res["errors"]))

    def test_24_nonexistent_root_clean_json(self) -> None:
        res = _run_json(self, VERIFY_BMAD, ["--root", "/tmp/does-not-exist-bmad-xyz-99999"], expected_rc=1)
        self.assertEqual(res["status"], "FAIL")
        self.assertFalse(res["traceability_ok"])
        self.assertTrue(len(res["errors"]) >= 1)

    def test_25_config_and_workflow_path_traversal_and_missing_paths(self) -> None:
        # Config path traversal, absolute path, nonexistent path, and hook escape
        config_mutations = [
            ("_bmad-output/planning-artifacts/prd.md", "../AGENTS.md"),
            ("_bmad-output/planning-artifacts/architecture.md", "/etc/passwd"),
            ("_bmad-output/planning-artifacts/prd.md", "does/not/exist.md"),
            ('ralph_root: "ralph"', 'ralph_root: "../outside"'),
            ('registry_validator: "scripts/validate_registry.py"', 'registry_validator: "../../etc/passwd"'),
        ]
        for old, new in config_mutations:
            with self._fixture() as td:
                root = Path(td)
                p = root / "_bmad/config.yaml"
                p.write_text(p.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8")
                res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
                self.assertFalse(res["checks"]["config_yaml"], f"Expected config_yaml FAIL for {old!r} -> {new!r}")

        # Combined ralph_loop.py --verify must also fail closed on config paths.prd traversal
        with tempfile.TemporaryDirectory() as td:
            root = _copy_full_m4_fixture(Path(td))
            p = root / "_bmad/config.yaml"
            p.write_text(
                p.read_text(encoding="utf-8").replace("_bmad-output/planning-artifacts/prd.md", "../AGENTS.md", 1),
                encoding="utf-8",
            )
            rl = _run_json(self, RALPH_LOOP, ["--verify", "--root", str(root)], expected_rc=1)
            self.assertEqual(rl["status"], "FAIL")
            self.assertFalse(rl["bmad_ok"])

        # Workflow phase artifact/artifacts/ralph_contract/script traversal and missing paths
        workflow_mutations = [
            ("_bmad-output/planning-artifacts/product-brief.md", "../../etc/passwd"),
            ("_bmad-output/planning-artifacts/architecture.md", "does/not/exist.md"),
            ('ralph_contract: "PATH_CONTRACT.json"', 'ralph_contract: "../PATH_CONTRACT.json"'),
            ('script: "scripts/validate_registry.py"', 'script: "/bin/sh"'),
        ]
        for old, new in workflow_mutations:
            with self._fixture() as td:
                root = Path(td)
                p = root / "_bmad/workflows/marketing-skills-delivery.yaml"
                p.write_text(p.read_text(encoding="utf-8").replace(old, new, 1), encoding="utf-8")
                res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
                self.assertFalse(res["checks"]["workflow_yaml"], f"Expected workflow_yaml FAIL for {old!r} -> {new!r}")

    def test_26_stray_unreferenced_symlinks_in_bmad_and_bmad_output(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            os.symlink("/etc/hosts", str(root / "_bmad/evil_link"))
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["config_yaml"])
            self.assertTrue(any("symlink" in e for e in res["errors"]))

        with self._fixture() as td:
            root = Path(td)
            os.symlink("/etc/passwd", str(root / "_bmad-output/planning-artifacts/sneaky_link"))
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["planning_artifacts"])
            self.assertTrue(any("symlink" in e for e in res["errors"]))

    def test_27_verdict_spoofing_punctuation_blockquote_and_duplicate(self) -> None:
        spoof_appends = [
            "\nVerdict: BLOCKED (see RISK-01)\n",
            "\n> **Verdict:** NOT READY\n",
            "\n**Verdict:** NOT READY.\n",
            "\n**Verdict:** READY\n",
        ]
        for extra in spoof_appends:
            with self._fixture() as td:
                root = Path(td)
                p = root / "_bmad-output/planning-artifacts/implementation-readiness-report.md"
                p.write_text(p.read_text(encoding="utf-8") + extra, encoding="utf-8")
                res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
                self.assertFalse(res["checks"]["readiness_verdict"], f"Expected verdict FAIL for {extra!r}")

        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/planning-artifacts/implementation-readiness-report.md"
            p.write_text(
                p.read_text(encoding="utf-8").replace("**Verdict:** READY", "**Verdict:** NOT READY."),
                encoding="utf-8",
            )
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["readiness_verdict"])

    def test_28_gate_d_tamper_json_quoted_and_backticked_true(self) -> None:
        tamper_snippets = [
            '\n```json\n{"send_executed": true}\n```\n',
            "\n- Override: `send_executed`: `true`\n",
        ]
        for snippet in tamper_snippets:
            with self._fixture() as td:
                root = Path(td)
                p = root / "_bmad-output/planning-artifacts/architecture.md"
                p.write_text(p.read_text(encoding="utf-8") + snippet, encoding="utf-8")
                res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
                self.assertFalse(res["checks"]["gate_d_policy"], f"Expected Gate-D FAIL for {snippet!r}")

    def test_29_yaml_flow_comment_in_sprint_status_rejected(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/implementation-artifacts/sprint-status.yaml"
            p.write_text(
                p.read_text(encoding="utf-8").replace('["FR-01", "FR-02"]', "[FR-01, FR-02 # comment]", 1),
                encoding="utf-8",
            )
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["sprint_status_yaml"])
            self.assertFalse(res["traceability_ok"])

    def test_30_sprint_status_story_parenting_and_planned_consistency(self) -> None:
        # Swapped STORY-02.1 under EPIC-01 and STORY-01.1 under EPIC-02
        with self._fixture() as td:
            root = Path(td)
            p = root / "_bmad-output/implementation-artifacts/sprint-status.yaml"
            text = p.read_text(encoding="utf-8")
            swapped = (
                text.replace('"STORY-01.1"', '"__SWAP_TMP__"', 1)
                .replace('"STORY-02.1"', '"STORY-01.1"', 1)
                .replace('"__SWAP_TMP__"', '"STORY-02.1"', 1)
            )
            p.write_text(swapped, encoding="utf-8")
            res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
            self.assertFalse(res["checks"]["sprint_status_yaml"])
            self.assertTrue(any("story parenting error" in e for e in res["errors"]))

        # Planned epic with in-progress or blocked child story must fail closed
        for bad_child_status in ("in-progress", "blocked"):
            with self._fixture() as td:
                root = Path(td)
                p = root / "_bmad-output/implementation-artifacts/sprint-status.yaml"
                text = p.read_text(encoding="utf-8")
                marker = '      - id: "STORY-03.1"'
                idx = text.index(marker)
                mutated = text[:idx] + text[idx:].replace('status: "planned"', f'status: "{bad_child_status}"', 1)
                p.write_text(mutated, encoding="utf-8")
                res = _run_json(self, VERIFY_BMAD, ["--root", str(root)], expected_rc=1)
                self.assertFalse(
                    res["checks"]["sprint_status_yaml"],
                    f"Expected planned epic consistency FAIL for child status {bad_child_status!r}",
                )
                self.assertTrue(any("consistency error" in e for e in res["errors"]))


class TestLiveRalphLoopPro(unittest.TestCase):
    def test_live_verify_order_json_pass(self) -> None:
        res = _run_json(self, VERIFY_ORDER, [], expected_rc=0)
        self.assertEqual(res["status"], "PASS")
        self.assertTrue(res["ok"])
        self.assertGreaterEqual(res["layer_count"], 3)
        self.assertEqual(res["errors"], [])
        self.assertTrue(all(res["checks"].values()))
        self.assertTrue(res["prd_integrity_ok"])
        self.assertTrue(res["hash_chain_ok"])
        self.assertTrue(res["gate_d_ok"])
        self.assertLess(res["agents_md_lines"], 60)

    def test_live_verify_order_human_pass(self) -> None:
        proc = _run_script(VERIFY_ORDER, [])
        self.assertEqual(proc.returncode, 0)
        self.assertIn("PASS", proc.stdout)
        self.assertEqual(proc.stderr, "")

    def test_live_ralph_loop_verify_and_status(self) -> None:
        ver = _run_json(self, RALPH_LOOP, ["--verify"], expected_rc=0)
        self.assertEqual(ver["status"], "PASS")
        self.assertTrue(ver["ok"])
        self.assertEqual(ver["prd_task_count"], 8)
        self.assertTrue(ver["hash_chain_valid"])
        self.assertTrue(ver["prd_integrity_valid"])
        self.assertTrue(ver["gate_d_invariant_ok"])
        self.assertTrue(ver["bmad_ok"])
        self.assertIs(ver["gate_d"]["send_executed"], False)

        st = _run_json(self, RALPH_LOOP, ["--status"], expected_rc=0)
        self.assertEqual(st["status"], "PASS")
        self.assertEqual(st["prd_task_count"], 8)
        self.assertGreaterEqual(st["progress_entry_count"], 3)
        self.assertIn("T01", st["completed_tasks"])
        self.assertIn("T03", st["completed_tasks"])
        self.assertIn("T04", st["completed_tasks"])

    def test_live_ralph_loop_next_task(self) -> None:
        nxt = _run_json(self, RALPH_LOOP, ["--next"], expected_rc=0)
        self.assertEqual(nxt["status"], "PASS")
        self.assertIsNotNone(nxt["next_task"])
        self.assertEqual(nxt["next_task"]["id"], "T02")
        self.assertTrue(nxt["next_task"]["verify_cmd"].strip())

    def test_live_prd_sha256_triple_match(self) -> None:
        actual = hashlib.sha256((REPO_ROOT / "ralph/PRD.md").read_bytes()).hexdigest()
        sha_file_digest = (REPO_ROOT / "ralph/PRD.sha256").read_text(encoding="utf-8").strip().split()[0]
        contract = json.loads((REPO_ROOT / "PATH_CONTRACT.json").read_text(encoding="utf-8"))
        self.assertEqual(actual, sha_file_digest)
        self.assertEqual(actual, contract["prd_sha256"])

    def test_live_independent_hash_chain_recomputation(self) -> None:
        contract = json.loads((REPO_ROOT / "PATH_CONTRACT.json").read_text(encoding="utf-8"))
        expected_prev = "genesis"
        for idx, layer in enumerate(contract["layers"]):
            out_data = json.loads((REPO_ROOT / layer["output"]).read_text(encoding="utf-8"))
            self.assertEqual(out_data["order"], idx)
            self.assertEqual(out_data["prev_hash"], expected_prev)
            self.assertIs(out_data["gate_d"]["send_executed"], False)
            body = {k: v for k, v in out_data.items() if k != "payload_hash"}
            canonical_body = json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
            recomputed_payload = hashlib.sha256(canonical_body).hexdigest()
            self.assertEqual(out_data["payload_hash"], recomputed_payload)
            canonical_full = json.dumps(out_data, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
            expected_prev = hashlib.sha256(canonical_full).hexdigest()

    def test_live_record_step_isolated_out_root_and_chaining(self) -> None:
        live_contract_before = (REPO_ROOT / "PATH_CONTRACT.json").read_bytes()
        live_progress_before = (REPO_ROOT / "ralph/progress.txt").read_bytes()
        live_prd_before = (REPO_ROOT / "ralph/PRD.md").read_bytes()

        with tempfile.TemporaryDirectory() as td:
            out_root = Path(td) / "isolated_repo"
            r1 = _run_json(
                self,
                RALPH_LOOP,
                [
                    "--record-step",
                    "--layer",
                    "03_grokobot_runtime",
                    "--summary",
                    "Simulated M3 Grokobot runtime step in isolated out-root.",
                    "--task",
                    "T05",
                    "--out-root",
                    str(out_root),
                ],
                expected_rc=0,
            )
            self.assertEqual(r1["status"], "PASS")
            self.assertTrue(r1["recorded"])
            self.assertEqual(r1["layer_count"], 4)

            r2 = _run_json(
                self,
                RALPH_LOOP,
                [
                    "--record-step",
                    "--layer",
                    "04_multi_harness",
                    "--summary",
                    "Simulated M5 multi-harness packaging step in isolated out-root.",
                    "--task",
                    "T06",
                    "--out-root",
                    str(out_root),
                ],
                expected_rc=0,
            )
            self.assertEqual(r2["status"], "PASS")
            self.assertEqual(r2["layer_count"], 5)
            self.assertEqual(r2["prev_hash"], r1["chain_hash"])

            # Verify both verify_order.py AND ralph_loop.py --verify pass on out_root
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(out_root)], expected_rc=0)
            self.assertEqual(vo["layer_count"], 5)
            self.assertEqual(vo["final_hash"], r2["chain_hash"])

            # Tip-overwrite on r2 must preserve prev_hash == full canonical chain_hash of r1
            r2_upd = _run_json(
                self,
                RALPH_LOOP,
                [
                    "--record-step",
                    "--layer",
                    "04_multi_harness",
                    "--summary",
                    "Tip overwrite regression check for canonical chain_hash.",
                    "--task",
                    "T06",
                    "--out-root",
                    str(out_root),
                ],
                expected_rc=0,
            )
            self.assertEqual(r2_upd["status"], "PASS")
            self.assertEqual(r2_upd["prev_hash"], r1["chain_hash"])
            r1_obj = json.loads((out_root / "ralph/layers/03_grokobot_runtime/out/output.json").read_text(encoding="utf-8"))
            r1_canon_full = hashlib.sha256(
                json.dumps(r1_obj, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode("utf-8")
            ).hexdigest()
            self.assertEqual(r2_upd["prev_hash"], r1_canon_full)

            rl = _run_json(self, RALPH_LOOP, ["--verify", "--root", str(out_root)], expected_rc=0)
            self.assertEqual(rl["status"], "PASS")
            self.assertTrue(rl["bmad_ok"])

            # Verify append-only progress.txt preserved every original line verbatim
            orig_lines = live_progress_before.decode("utf-8").splitlines()
            new_lines = (out_root / "ralph/progress.txt").read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(new_lines), len(orig_lines) + 3)
            self.assertEqual(new_lines[: len(orig_lines)], orig_lines)

            # Verify PRD.md byte-identical and zero symlinks created in out_root
            self.assertEqual((out_root / "ralph/PRD.md").read_bytes(), live_prd_before)
            for p in out_root.rglob("*"):
                self.assertFalse(p.is_symlink(), f"Symlink forbidden in out_root: {p}")

        # Live repo must be completely untouched
        self.assertEqual((REPO_ROOT / "PATH_CONTRACT.json").read_bytes(), live_contract_before)
        self.assertEqual((REPO_ROOT / "ralph/progress.txt").read_bytes(), live_progress_before)
        self.assertEqual((REPO_ROOT / "ralph/PRD.md").read_bytes(), live_prd_before)


class TestRalphPlantedFailures(unittest.TestCase):
    def _fixture(self) -> tempfile.TemporaryDirectory[str]:
        td = tempfile.TemporaryDirectory()
        _copy_full_m4_fixture(Path(td.name))
        return td

    def test_01_tampered_prd_md_fails_all_and_blocks_record_step(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            prd = root / "ralph/PRD.md"
            prd.write_text(prd.read_text(encoding="utf-8") + " ", encoding="utf-8")
            prog_before = (root / "ralph/progress.txt").read_bytes()

            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["prd_integrity_ok"])

            rl = _run_json(self, RALPH_LOOP, ["--verify", "--root", str(root)], expected_rc=1)
            self.assertFalse(rl["prd_integrity_valid"])

            rec = _run_json(
                self,
                RALPH_LOOP,
                [
                    "--record-step",
                    "--root",
                    str(root),
                    "--layer",
                    "03_blocked",
                    "--summary",
                    "Must fail closed on tampered PRD.",
                ],
                expected_rc=1,
            )
            self.assertFalse(rec["recorded"])
            self.assertFalse((root / "ralph/layers/03_blocked").exists())
            self.assertEqual((root / "ralph/progress.txt").read_bytes(), prog_before)

    def test_02_prd_sha256_file_or_contract_mismatch(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            (root / "ralph/PRD.sha256").write_text(("0" * 64) + "  ralph/PRD.md\n", encoding="utf-8")
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["prd_integrity_ok"])

        with self._fixture() as td:
            root = Path(td)
            cpath = root / "PATH_CONTRACT.json"
            c = json.loads(cpath.read_text(encoding="utf-8"))
            c["prd_sha256"] = "f" * 64
            cpath.write_text(json.dumps(c, indent=2) + "\n", encoding="utf-8")
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["prd_integrity_ok"])

    def test_03_tampered_output_json_without_rehash(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "ralph/layers/00_foundation/out/output.json"
            data = json.loads(p.read_text(encoding="utf-8"))
            data["summary"] = "Tampered without updating payload_hash"
            p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["hash_chain_ok"])
            self.assertTrue(any("payload_hash tamper detected" in e for e in vo["errors"]))

    def test_04_tampered_output_json_with_rehash_breaks_chain(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "ralph/layers/00_foundation/out/output.json"
            data = json.loads(p.read_text(encoding="utf-8"))
            data["summary"] = "Tampered AND rehashed layer 0"
            _rehash_layer_json(p, data)
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["hash_chain_ok"])
            self.assertTrue(any("01_bmad_planning" in e and "prev_hash mismatch" in e for e in vo["errors"]))

    def test_05_tampered_final_layer_output_json(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "ralph/layers/02_ralph_governance/out/output.json"
            data = json.loads(p.read_text(encoding="utf-8"))
            data["summary"] = "Tampered final layer without rehash"
            p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["hash_chain_ok"])

    def test_06_invalid_genesis_hash(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "ralph/layers/00_foundation/out/output.json"
            data = json.loads(p.read_text(encoding="utf-8"))
            data["prev_hash"] = "not-genesis"
            _rehash_layer_json(p, data)
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["hash_chain_ok"])

    def test_07_missing_output_json_fails_closed(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            (root / "ralph/layers/01_bmad_planning/out/output.json").unlink()
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["hash_chain_ok"])
            self.assertFalse(vo["gate_d_ok"])

    def test_08_check_md_fail_empty_case_and_prefix_spoof(self) -> None:
        for bad_content in ("fail: broken\n", "", "PASS\n", "  pass\n", "passive\n"):
            with self._fixture() as td:
                root = Path(td)
                (root / "ralph/layers/01_bmad_planning/out/check.md").write_text(bad_content, encoding="utf-8")
                vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
                self.assertFalse(
                    vo["checks"]["layer_order_and_checks"],
                    f"Expected check.md failure for {bad_content!r}",
                )

    def test_09_gate_d_send_executed_true_int_str_and_status(self) -> None:
        bad_gate_ds = [
            {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": True},
            {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": 0},
            {"status": "DRAFT_ONLY_AWAITING_APPROVAL", "send_executed": "false"},
            {"status": "SENT", "send_executed": False},
        ]
        for bad_gd in bad_gate_ds:
            with self._fixture() as td:
                root = Path(td)
                # Even if attacker rehashes the entire chain from layer 2, Gate-D must still FAIL!
                p = root / "ralph/layers/02_ralph_governance/out/output.json"
                data = json.loads(p.read_text(encoding="utf-8"))
                data["gate_d"] = bad_gd
                _rehash_layer_json(p, data)
                vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
                self.assertFalse(vo["gate_d_ok"], f"Expected Gate-D failure for {bad_gd!r}")

    def test_10_layer_order_mismatch_and_bool_order(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            cpath = root / "PATH_CONTRACT.json"
            c = json.loads(cpath.read_text(encoding="utf-8"))
            c["layers"][1]["order"], c["layers"][2]["order"] = 2, 1
            cpath.write_text(json.dumps(c, indent=2) + "\n", encoding="utf-8")
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["checks"]["path_contract"])

        with self._fixture() as td:
            root = Path(td)
            p = root / "ralph/layers/00_foundation/out/output.json"
            data = json.loads(p.read_text(encoding="utf-8"))
            data["order"] = False  # bool is subclass of int in Python; must be rejected!
            _rehash_layer_json(p, data)
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["hash_chain_ok"])

    def test_11_agents_md_boundary_59_pass_60_fail(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            (root / "AGENTS.md").write_text("\n".join(f"line {i}" for i in range(59)) + "\n", encoding="utf-8")
            vo_ok = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=0)
            self.assertEqual(vo_ok["agents_md_lines"], 59)

            (root / "AGENTS.md").write_text("\n".join(f"line {i}" for i in range(60)) + "\n", encoding="utf-8")
            vo_fail = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo_fail["checks"]["agents_and_aliases"])

    def test_12_alias_multiline_or_missing_agents_ref(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            (root / "CLAUDE.md").write_text("Read AGENTS.md first.\nExtra second line.\n", encoding="utf-8")
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["checks"]["agents_and_aliases"])

        with self._fixture() as td:
            root = Path(td)
            (root / "GEMINI.md").write_text("Read README.md first.\n", encoding="utf-8")
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["checks"]["agents_and_aliases"])

    def test_13_progress_txt_bad_format_invalid_date_or_empty(self) -> None:
        for bad_prog in (
            "not a timestamped line\n",
            "[2026-13-45 25:99] impossible date\n",
            "   \n",
        ):
            with self._fixture() as td:
                root = Path(td)
                (root / "ralph/progress.txt").write_text(bad_prog, encoding="utf-8")
                vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
                self.assertFalse(vo["checks"]["ralph_files"])

    def test_14_prompt_md_missing_guardrails(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            (root / "ralph/prompt.md").write_text("# Guardrails\n1. One task per iteration.\n", encoding="utf-8")
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["checks"]["ralph_files"])

    def test_15_path_traversal_and_invalid_record_step_args(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            cpath = root / "PATH_CONTRACT.json"
            c = json.loads(cpath.read_text(encoding="utf-8"))
            c["layers"][0]["contract"] = "../escape.md"
            cpath.write_text(json.dumps(c, indent=2) + "\n", encoding="utf-8")
            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["checks"]["path_contract"])

        with self._fixture() as td:
            root = Path(td)
            bad_invocations = [
                ["--record-step", "--root", str(root), "--layer", "../evil", "--summary", "bad"],
                ["--record-step", "--root", str(root), "--layer", "05_skip", "--summary", "non-sequential"],
                ["--record-step", "--root", str(root), "--layer", "01_bmad_planning", "--summary", "interior overwrite"],
                ["--record-step", "--root", str(root), "--layer", "03_ok", "--summary", "line1\nline2"],
                ["--record-step", "--root", str(root), "--layer", "03_ok", "--summary", "bad task", "--task", "T99"],
            ]
            for argv in bad_invocations:
                res = _run_json(self, RALPH_LOOP, argv, expected_rc=1)
                self.assertFalse(res["recorded"])

    def test_16_record_step_blocked_on_broken_chain(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            p = root / "ralph/layers/00_foundation/out/output.json"
            data = json.loads(p.read_text(encoding="utf-8"))
            data["summary"] = "Broken hash chain"
            p.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            prog_before = (root / "ralph/progress.txt").read_bytes()

            res = _run_json(
                self,
                RALPH_LOOP,
                [
                    "--record-step",
                    "--root",
                    str(root),
                    "--layer",
                    "03_new_layer",
                    "--summary",
                    "Must be blocked by broken chain",
                ],
                expected_rc=1,
            )
            self.assertFalse(res["recorded"])
            self.assertFalse((root / "ralph/layers/03_new_layer").exists())
            self.assertEqual((root / "ralph/progress.txt").read_bytes(), prog_before)

    def test_17_ralph_loop_verify_fails_closed_when_bmad_broken(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            # Break BMAD readiness verdict ONLY while Ralph order stays 100% valid
            rp = root / "_bmad-output/planning-artifacts/implementation-readiness-report.md"
            rp.write_text(rp.read_text(encoding="utf-8").replace("**Verdict:** READY", "**Verdict:** NOT READY"), encoding="utf-8")

            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=0)
            self.assertEqual(vo["status"], "PASS")

            rl = _run_json(self, RALPH_LOOP, ["--verify", "--root", str(root)], expected_rc=1)
            self.assertEqual(rl["status"], "FAIL")
            self.assertFalse(rl["bmad_ok"])

    def test_18_symlinked_root_allowed_internal_symlink_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            real_repo = base / "real_repo"
            _copy_full_m4_fixture(real_repo)
            link_repo = base / "link_repo"
            os.symlink(str(real_repo), str(link_repo))

            # Symlinked --root itself is allowed (e.g. /var -> /private/var)
            vo_ok = _run_json(self, VERIFY_ORDER, ["--root", str(link_repo)], expected_rc=0)
            self.assertEqual(vo_ok["status"], "PASS")

            # Symlink INSIDE repo root is strictly rejected
            ag = real_repo / "AGENTS.md"
            ag_target = base / "external_agents.md"
            shutil.move(str(ag), str(ag_target))
            os.symlink(str(ag_target), str(ag))
            vo_fail = _run_json(self, VERIFY_ORDER, ["--root", str(real_repo)], expected_rc=1)
            self.assertFalse(vo_fail["checks"]["agents_and_aliases"])

    def test_19_record_step_out_root_fail_closed_zero_mutations_and_atomic_bootstrap(self) -> None:
        with self._fixture() as td:
            src = Path(td)
            with tempfile.TemporaryDirectory() as out_parent:
                # 1) Non-sequential layer prefix must fail BEFORE creating --out-root
                out_skip = Path(out_parent) / "out_skip"
                r_skip = _run_json(
                    self,
                    RALPH_LOOP,
                    [
                        "--record-step",
                        "--root",
                        str(src),
                        "--out-root",
                        str(out_skip),
                        "--layer",
                        "05_skip",
                        "--summary",
                        "non-sequential layer",
                    ],
                    expected_rc=1,
                )
                self.assertFalse(r_skip["recorded"])
                self.assertFalse(out_skip.exists(), "--out-root must not be created on non-sequential layer failure")

                # 2) Interior layer overwrite must fail BEFORE creating --out-root
                out_interior = Path(out_parent) / "out_interior"
                r_int = _run_json(
                    self,
                    RALPH_LOOP,
                    [
                        "--record-step",
                        "--root",
                        str(src),
                        "--out-root",
                        str(out_interior),
                        "--layer",
                        "01_bmad_planning",
                        "--summary",
                        "interior overwrite",
                    ],
                    expected_rc=1,
                )
                self.assertFalse(r_int["recorded"])
                self.assertFalse(
                    out_interior.exists(), "--out-root must not be created on interior overwrite failure"
                )

                # 3) Symlink in source ralph/layers/ must fail with ZERO files created in --out-root
                os.symlink("/etc/passwd", str(src / "ralph/layers/00_foundation/sneaky_link"))
                out_sym = Path(out_parent) / "out_sym"
                r_sym = _run_json(
                    self,
                    RALPH_LOOP,
                    [
                        "--record-step",
                        "--root",
                        str(src),
                        "--out-root",
                        str(out_sym),
                        "--layer",
                        "03_next",
                        "--summary",
                        "must reject source symlink",
                    ],
                    expected_rc=1,
                )
                self.assertFalse(r_sym["recorded"])
                self.assertFalse(out_sym.exists(), "--out-root must not be created when source contains symlink")

                # 4) Direct _bootstrap_out_root pre-scans symlinks before creating out_root
                out_direct = Path(out_parent) / "out_direct"
                with self.assertRaises(ValueError):
                    ralph_loop._bootstrap_out_root(src, out_direct)
                self.assertFalse(
                    out_direct.exists(), "_bootstrap_out_root must not create out_root when symlink detected"
                )

    def test_20_unreferenced_symlinks_inside_ralph_rejected(self) -> None:
        for link_rel, target in (
            ("ralph/layers/evil_link", "/etc/hosts"),
            ("ralph/layers/00_foundation/sneaky_link", "/etc/passwd"),
        ):
            with self._fixture() as td:
                root = Path(td)
                os.symlink(target, str(root / link_rel))

                vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
                self.assertFalse(vo["checks"]["ralph_files"], f"Expected ralph_files FAIL for {link_rel}")
                self.assertFalse(
                    vo["checks"]["layer_order_and_checks"],
                    f"Expected layer_order_and_checks FAIL for {link_rel}",
                )
                self.assertTrue(any("symlink" in e for e in vo["errors"]))

                rl = _run_json(self, RALPH_LOOP, ["--verify", "--root", str(root)], expected_rc=1)
                self.assertEqual(rl["status"], "FAIL")

    def test_21_layer_id_numeric_prefix_must_match_order(self) -> None:
        with self._fixture() as td:
            root = Path(td)
            cpath = root / "PATH_CONTRACT.json"
            contract = json.loads(cpath.read_text(encoding="utf-8"))
            contract["layers"][0]["id"] = "09_foundation"
            cpath.write_text(json.dumps(contract, indent=2) + "\n", encoding="utf-8")

            # Recompute hashes consistently across all 3 layers so ONLY the prefix mismatch differs
            prev = contract["genesis_hash"]
            for idx, layer in enumerate(contract["layers"]):
                out_path = root / layer["output"]
                data = json.loads(out_path.read_text(encoding="utf-8"))
                if idx == 0:
                    data["layer"] = "09_foundation"
                data["prev_hash"] = prev
                prev = _rehash_layer_json(out_path, data)

            vo = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=1)
            self.assertFalse(vo["checks"]["path_contract"])
            self.assertTrue(any("numeric prefix" in e for e in vo["errors"]))

    def test_22_record_step_rejects_bad_title_and_mode_tag_zero_writes(self) -> None:
        with self._fixture() as td:
            src = Path(td)
            with tempfile.TemporaryDirectory() as out_parent:
                # CLI bad --title and --mode
                bad_cli_cases = [
                    ("out_nl_title", ["--title", "Line1\nLine2"]),
                    ("out_ws_title", ["--title", "   "]),
                    ("out_nl_mode", ["--mode", "A1\nB2"]),
                    ("out_ws_mode", ["--mode", "  "]),
                ]
                for sub, extra_args in bad_cli_cases:
                    out_d = Path(out_parent) / sub
                    res = _run_json(
                        self,
                        RALPH_LOOP,
                        [
                            "--record-step",
                            "--root",
                            str(src),
                            "--out-root",
                            str(out_d),
                            "--layer",
                            "03_test",
                            "--summary",
                            "valid summary",
                            *extra_args,
                        ],
                        expected_rc=1,
                    )
                    self.assertFalse(res["recorded"])
                    self.assertFalse(out_d.exists(), f"--out-root must not be created for {extra_args!r}")

                # Python API NUL byte & non-string rejection before any writes
                out_nul_title = Path(out_parent) / "out_nul_title"
                r1 = ralph_loop.record_step(
                    src, "03_test", "valid summary", title="bad\x00title", out_root=out_nul_title
                )
                self.assertEqual(r1["status"], "FAIL")
                self.assertFalse(r1["recorded"])
                self.assertFalse(out_nul_title.exists())

                out_nul_mode = Path(out_parent) / "out_nul_mode"
                r2 = ralph_loop.record_step(
                    src, "03_test", "valid summary", mode_tag="A1\x00", out_root=out_nul_mode
                )
                self.assertEqual(r2["status"], "FAIL")
                self.assertFalse(r2["recorded"])
                self.assertFalse(out_nul_mode.exists())

    def test_23_record_step_rejects_unicode_linebreaks_zero_corruption(self) -> None:
        # 1) In-place Unicode line separator in --summary must fail closed with ZERO repo corruption
        with self._fixture() as td:
            root = Path(td)
            contract_before = (root / "PATH_CONTRACT.json").read_bytes()
            progress_before = (root / "ralph/progress.txt").read_bytes()
            layers_before = sorted(p.name for p in (root / "ralph/layers").iterdir())

            res = _run_json(
                self,
                RALPH_LOOP,
                [
                    "--record-step",
                    "--root",
                    str(root),
                    "--layer",
                    "03_test",
                    "--summary",
                    "line1\u2028line2",
                ],
                expected_rc=1,
            )
            self.assertEqual(res["status"], "FAIL")
            self.assertFalse(res["recorded"])
            self.assertEqual((root / "PATH_CONTRACT.json").read_bytes(), contract_before)
            self.assertEqual((root / "ralph/progress.txt").read_bytes(), progress_before)
            self.assertEqual(sorted(p.name for p in (root / "ralph/layers").iterdir()), layers_before)

            # Repo must remain 100% valid afterward
            vo_after = _run_json(self, VERIFY_ORDER, ["--root", str(root)], expected_rc=0)
            self.assertEqual(vo_after["status"], "PASS")

        # 2) --out-root with Unicode/ASCII line-break chars in --summary, --title, or --mode must not create out_root
        with self._fixture() as td:
            src = Path(td)
            with tempfile.TemporaryDirectory() as out_parent:
                summary_break_cases = [
                    ("u2028", "line1\u2028line2"),
                    ("x0b", "line1\x0bline2"),
                    ("x85", "line1\x85line2"),
                    ("u2029", "line1\u2029line2"),
                    ("x0c", "line1\x0cline2"),
                    ("x1c", "line1\x1cline2"),
                    ("x1d", "line1\x1dline2"),
                    ("x1e", "line1\x1eline2"),
                ]
                for label, bad_summary in summary_break_cases:
                    out_d = Path(out_parent) / f"out_sum_{label}"
                    res = _run_json(
                        self,
                        RALPH_LOOP,
                        [
                            "--record-step",
                            "--root",
                            str(src),
                            "--out-root",
                            str(out_d),
                            "--layer",
                            "03_test",
                            "--summary",
                            bad_summary,
                        ],
                        expected_rc=1,
                    )
                    self.assertEqual(res["status"], "FAIL")
                    self.assertFalse(res["recorded"])
                    self.assertFalse(out_d.exists(), f"--out-root must not be created for summary {label}")

                for label, extra_args in (
                    ("title_u2028", ["--title", "head1\u2028head2"]),
                    ("mode_u2028", ["--mode", "A1\u2028B2"]),
                ):
                    out_d = Path(out_parent) / f"out_{label}"
                    res = _run_json(
                        self,
                        RALPH_LOOP,
                        [
                            "--record-step",
                            "--root",
                            str(src),
                            "--out-root",
                            str(out_d),
                            "--layer",
                            "03_test",
                            "--summary",
                            "valid summary",
                            *extra_args,
                        ],
                        expected_rc=1,
                    )
                    self.assertEqual(res["status"], "FAIL")
                    self.assertFalse(res["recorded"])
                    self.assertFalse(out_d.exists(), f"--out-root must not be created for {label}")

    def test_24_record_step_rejects_symlink_out_root(self) -> None:
        with self._fixture() as td:
            src = Path(td)
            with tempfile.TemporaryDirectory() as work:
                work_dir = Path(work)

                # 1) --out-root pointing to symlink -> existing directory must fail with ZERO writes
                victim_dir = work_dir / "victim_dir"
                victim_dir.mkdir()
                out_link = work_dir / "out_link"
                os.symlink(str(victim_dir), str(out_link))

                res_existing = _run_json(
                    self,
                    RALPH_LOOP,
                    [
                        "--record-step",
                        "--root",
                        str(src),
                        "--out-root",
                        str(out_link),
                        "--layer",
                        "03_grokobot_runtime",
                        "--summary",
                        "must reject symlink to existing dir",
                    ],
                    expected_rc=1,
                )
                self.assertEqual(res_existing["status"], "FAIL")
                self.assertFalse(res_existing["recorded"])
                self.assertEqual(list(victim_dir.iterdir()), [], "victim_dir must remain completely empty")

                # 2) --out-root pointing to a dangling symlink must fail and NOT create target directory
                dangling_target = work_dir / "dangling_target"
                dangling_link = work_dir / "dangling_link"
                os.symlink(str(dangling_target), str(dangling_link))

                res_dangling = _run_json(
                    self,
                    RALPH_LOOP,
                    [
                        "--record-step",
                        "--root",
                        str(src),
                        "--out-root",
                        str(dangling_link),
                        "--layer",
                        "03_grokobot_runtime",
                        "--summary",
                        "must reject dangling symlink",
                    ],
                    expected_rc=1,
                )
                self.assertEqual(res_dangling["status"], "FAIL")
                self.assertFalse(res_dangling["recorded"])
                self.assertFalse(dangling_target.exists(), "dangling symlink target must not be created")

                # 3) Positive control: symlinked ancestor dir (e.g. /var -> /private/var) with real out_root leaf succeeds
                real_parent = work_dir / "real_parent"
                real_parent.mkdir()
                sym_parent = work_dir / "sym_parent"
                os.symlink(str(real_parent), str(sym_parent))
                nested_out = sym_parent / "valid_out_root"

                res_ancestor = _run_json(
                    self,
                    RALPH_LOOP,
                    [
                        "--record-step",
                        "--root",
                        str(src),
                        "--out-root",
                        str(nested_out),
                        "--layer",
                        "03_grokobot_runtime",
                        "--summary",
                        "symlinked ancestor directory is permitted",
                    ],
                    expected_rc=0,
                )
                self.assertEqual(res_ancestor["status"], "PASS")
                self.assertTrue(res_ancestor["recorded"])
                self.assertEqual(res_ancestor["layer_count"], 4)


if __name__ == "__main__":
    unittest.main()

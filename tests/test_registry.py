"""Unit and integration tests for M1 registry validator, foundation files, and Linux sips fallbacks."""

from __future__ import annotations

import contextlib
import io
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
VALIDATOR = SCRIPTS_DIR / "validate_registry.py"
GENERATE_SH = REPO_ROOT / "skills" / "static-ads" / "generate.sh"
STAGE_LAUNCH_JS = REPO_ROOT / "skills" / "ai-ad-manager" / "app" / "bin" / "stage-launch.js"
UPSTREAM_SHA = "5923de4242eae788e0da068e6917368080247cae"

CANONICAL_24_SKILLS = (
    "ad-spy",
    "ai-ad-manager",
    "ai-ad-studio",
    "ai-crm",
    "ai-marketing-agent",
    "ai-search",
    "ai-seo-tool",
    "ai-story-shorts",
    "ai-video-editor",
    "analytics-dashboard",
    "enrich-linkedin-engagers",
    "enrichment-tables",
    "feedback",
    "google-ads",
    "outbound",
    "post-engagers",
    "post-to-video",
    "seo",
    "static-ads",
    "tam-database",
    "tam-map",
    "tesseract-motion",
    "ugc-studio",
    "ugc-video",
)

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from validate_registry import (  # noqa: E402
    CANONICAL_CHECKS,
    FrontmatterError,
    main as validator_main,
    parse_frontmatter,
    validate_registry,
)


def run_validator(root: Path | None, *extra_args: str) -> tuple[int, str, str, dict | None]:
    """Execute scripts/validate_registry.py and optionally parse JSON output."""
    cmd = [sys.executable, str(VALIDATOR)]
    if root is not None:
        cmd.extend(["--root", str(root)])
    cmd.extend(extra_args)
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=30)
    parsed = None
    if "--json" in extra_args and proc.stdout.strip():
        parsed = json.loads(proc.stdout)
    return proc.returncode, proc.stdout, proc.stderr, parsed


def make_png(path: Path, width: int, height: int, rgb: tuple[int, int, int] = (40, 120, 200)) -> None:
    """Create a genuine valid RGB PNG using Python stdlib only."""
    def chunk(tag: bytes, payload: bytes) -> bytes:
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)

    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    row = b"\x00" + bytes(rgb) * width
    raw = row * height
    idat = zlib.compress(raw, level=1)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", idat) + chunk(b"IEND", b"")
    path.write_bytes(data)


def read_png_dims(path: Path) -> tuple[int, int]:
    """Read PNG width and height directly from the IHDR header."""
    buf = path.read_bytes()
    assert buf[:8] == b"\x89PNG\r\n\x1a\n", f"not a PNG: {path}"
    assert buf[12:16] == b"IHDR", f"missing IHDR: {path}"
    return struct.unpack(">II", buf[16:24])


def path_without_sips(tmp_bin: Path) -> str:
    """Build a restricted PATH guaranteed to exclude macOS `sips` and `graphed`."""
    tmp_bin.mkdir(parents=True, exist_ok=True)
    # Link real python3 binary directly so pyenv shims aren't needed in restricted PATH
    py_real = os.path.realpath(sys.executable)
    (tmp_bin / "python3").symlink_to(py_real)

    for tool in ("bash", "node", "env", "sed", "grep", "cat", "mkdir", "cp", "rm", "head", "tr", "dirname", "basename"):
        found = shutil.which(tool)
        if found:
            real_path = os.path.realpath(found)
            link = tmp_bin / tool
            if not link.exists():
                link.symlink_to(real_path)
    return str(tmp_bin)


def make_minimal_valid_repo(root: Path) -> None:
    """Create a fast, minimal valid repository fixture for planted-failure testing."""
    (root / "scaffold").mkdir(parents=True, exist_ok=True)
    (root / "scaffold" / "scaffold.yaml").write_text("name: base\nversion: 0.2.0\n", encoding="utf-8")

    skills_meta = []
    catalog_copy = {}
    for slug in ("alpha-skill", "beta-skill"):
        sdir = root / "skills" / slug
        (sdir / "thumbnails").mkdir(parents=True, exist_ok=True)
        (sdir / "thumbnails" / "light.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBP")
        (sdir / "thumbnails" / "dark.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBP")
        (sdir / "SKILL.md").write_text(
            f'---\nname: {slug}\ndescription: "Valid description for {slug}."\n---\n\n# {slug}\n',
            encoding="utf-8",
        )
        skills_meta.append(
            {
                "name": slug,
                "version": "1.0.0",
                "path": f"skills/{slug}",
                "summary": f"Summary for {slug}",
                "thumbnails": {
                    "light": "thumbnails/light.webp",
                    "dark": "thumbnails/dark.webp",
                },
            }
        )
        catalog_copy[slug] = {
            "title": f"Title {slug}",
            "outcome": f"Outcome {slug}",
            "detail": f"Detail {slug}",
            "summary": f"Summary {slug}",
            "themes": ["Ads"],
        }

    index = {
        "version": 1,
        "scaffolds": [{"name": "base", "version": "0.2.0", "path": "scaffold", "description": "Base scaffold"}],
        "plugins": [],
        "skills": skills_meta,
    }
    (root / "index.json").write_text(json.dumps(index, indent=2) + "\n", encoding="utf-8")
    (root / "catalog-copy.json").write_text(json.dumps(catalog_copy, indent=2) + "\n", encoding="utf-8")
    (root / "AGENTS.md").write_text("\n".join(f"Line {i}" for i in range(1, 11)) + "\n", encoding="utf-8")
    (root / "CLAUDE.md").write_text("Read [AGENTS.md](AGENTS.md) first.\n", encoding="utf-8")
    (root / "GEMINI.md").write_text("Read [AGENTS.md](AGENTS.md) first.\n", encoding="utf-8")
    (root / "LICENSE").write_text(
        "MIT License\n\nCopyright (c) 2026 Graphed Inc.\nCopyright (c) 2026 Rodgers Intelligence Group LLC\n\n"
        "Permission is hereby granted, free of charge, to any person obtaining a copy.\n",
        encoding="utf-8",
    )
    pack = {
        "schema": "rig.pack.v1",
        "name": "rig-marketing-skills",
        "version": "1.0.0",
        "description": "Minimal valid pack fixture for deterministic validator testing.",
        "contract": {
            "runtime": "grokobot",
            "doctrine": "gate-d",
            "provides": {"agents": 0, "harnesses": 0, "skills": 2},
            "agent_sections": [],
        },
        "permissions": {"commands": ["{python}"], "env": [], "writes_pack": False},
        "done_tests": [
            {
                "id": "validate-registry",
                "description": "Run registry validator",
                "run": ["{python}", "{pack}/scripts/validate_registry.py", "--json"],
                "expect_exit": 0,
                "expect_stdout_contains": ['"status": "PASS"'],
                "timeout_s": 30,
            }
        ],
    }
    (root / "pack.json").write_text(json.dumps(pack, indent=2) + "\n", encoding="utf-8")


class TestLiveRegistry(unittest.TestCase):
    """Positive checks against the live rig-marketing-skills repository."""

    def test_validate_registry_json_pass(self) -> None:
        rc, _, stderr, data = run_validator(None, "--json")
        self.assertEqual(rc, 0, f"validator failed: {stderr}")
        self.assertIsNotNone(data)
        self.assertEqual(data["status"], "PASS")
        self.assertEqual(data["errors"], [])
        self.assertEqual(data["skills"], sorted(data["skills"]))
        self.assertTrue(set(CANONICAL_24_SKILLS).issubset(set(data["skills"])))
        expected_count = 25 if (REPO_ROOT / "skills" / "grokobot-marketing").is_dir() else 24
        self.assertEqual(data["skill_count"], expected_count)
        self.assertTrue(all(data["checks"].values()))

    def test_validate_registry_human_output_pass(self) -> None:
        rc, stdout, stderr, _ = run_validator(None)
        self.assertEqual(rc, 0, f"validator failed: {stderr}")
        self.assertIn("PASS", stdout)

    def test_git_remotes_and_upstream_ancestry(self) -> None:
        up = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "remote", "get-url", "upstream"],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(up.stdout.strip(), "https://github.com/graphed-inc/marketing-skills.git")

        orig = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            check=True,
        )
        origin_url = orig.stdout.strip()
        self.assertEqual(origin_url, "https://github.com/mrodgersjs-web/rig-marketing-skills.git")
        self.assertNotIn("mrodgersjs-web/marketing-skills", origin_url)

        anc = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "merge-base", "--is-ancestor", UPSTREAM_SHA, "HEAD"],
            capture_output=True,
            text=True,
        )
        self.assertEqual(anc.returncode, 0, f"HEAD is not a descendant of upstream commit {UPSTREAM_SHA}")

    def test_foundation_files(self) -> None:
        lic = (REPO_ROOT / "LICENSE").read_text(encoding="utf-8")
        self.assertIn("MIT License", lic)
        self.assertIn("Copyright (c) 2026 Graphed Inc.", lic)
        self.assertIn("Copyright (c) 2026 Rodgers Intelligence Group LLC", lic)

        notice = (REPO_ROOT / "NOTICE.md").read_text(encoding="utf-8")
        self.assertIn("https://github.com/graphed-inc/marketing-skills", notice)
        self.assertIn(UPSTREAM_SHA, notice)
        self.assertIn("not affiliated with, sponsored by, or endorsed by Graphed Inc.", notice)
        for asset_group in (
            "skills/post-to-video/assets/",
            "skills/ugc-studio/app/seed/",
            "skills/ugc-video/avatars/latina-kitchen/",
            "skills/ai-story-shorts/",
            "skills/ai-crm/app/public/fonts/",
            "marketing-skills-hero.jpg",
        ):
            self.assertIn(asset_group, notice)

        agents_lines = (REPO_ROOT / "AGENTS.md").read_text(encoding="utf-8").splitlines()
        self.assertGreater(len(agents_lines), 0)
        self.assertLess(len(agents_lines), 60)

        for alias in ("CLAUDE.md", "GEMINI.md"):
            lines = (REPO_ROOT / alias).read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines, ["Read [AGENTS.md](AGENTS.md) first."])

        pack = json.loads((REPO_ROOT / "pack.json").read_text(encoding="utf-8"))
        self.assertEqual(pack["schema"], "rig.pack.v1")
        self.assertEqual(pack["name"], "rig-marketing-skills")
        self.assertEqual(pack["permissions"]["writes_pack"], False)

    def test_pack_json_done_tests_execute(self) -> None:
        pack = json.loads((REPO_ROOT / "pack.json").read_text(encoding="utf-8"))
        env = os.environ.copy()
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        for dt in pack["done_tests"]:
            cmd = [
                arg.replace("{python}", sys.executable).replace("{pack}", str(REPO_ROOT))
                for arg in dt["run"]
            ]
            proc = subprocess.run(
                cmd,
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
                env=env,
                timeout=dt.get("timeout_s", 120),
            )
            self.assertEqual(
                proc.returncode,
                dt.get("expect_exit", 0),
                f"done_test {dt['id']} failed: {proc.stderr}",
            )
            expected_out = dt.get("expect_stdout_contains")
            snippets = [expected_out] if isinstance(expected_out, str) else list(expected_out or [])
            for snippet in snippets:
                self.assertIn(snippet, proc.stdout, f"done_test {dt['id']} missing snippet {snippet!r}")


class TestYamlFrontmatterParser(unittest.TestCase):
    """Direct unit tests on the stdlib YAML frontmatter parser."""

    def test_all_live_skills_parse_cleanly(self) -> None:
        skills_dir = REPO_ROOT / "skills"
        found = 0
        for p in sorted(skills_dir.iterdir()):
            if not p.is_dir() or p.name.startswith("."):
                continue
            found += 1
            fm = parse_frontmatter((p / "SKILL.md").read_text(encoding="utf-8"))
            self.assertEqual(fm.get("name"), p.name)
            desc = fm.get("description")
            self.assertIsInstance(desc, str)
            self.assertGreaterEqual(len(desc.strip()), 1)
            self.assertLessEqual(len(desc), 1024)
        self.assertGreaterEqual(found, 24)

    def test_yaml_constructs(self) -> None:
        doc = (
            "---\r\n"
            "# Leading comment\r\n"
            "name: sample-skill # inline comment\r\n"
            'description: "Escaped \\"quotes\\", slash \\\\, unicode \\u2192, utf8 … – ×"\r\n'
            "single: 'it''s single quoted'\r\n"
            "folded: >-\r\n"
            "  first line\r\n"
            "  second line\r\n"
            "literal: |-\r\n"
            "  line1\r\n"
            "  line2\r\n"
            "literal_keep: |+\r\n"
            "  kept\r\n"
            "\r\n"
            "tags: [alpha, \"beta, gamma\", 'it''s']\r\n"
            "metadata:\r\n"
            "  owner: rig\r\n"
            "  tier: '1'\r\n"
            "items:\r\n"
            "  - one\r\n"
            "  - two\r\n"
            "---\r\n"
            "# Body\r\n"
        )
        fm = parse_frontmatter(doc)
        self.assertEqual(fm["name"], "sample-skill")
        self.assertEqual(fm["description"], 'Escaped "quotes", slash \\, unicode →, utf8 … – ×')
        self.assertEqual(fm["single"], "it's single quoted")
        self.assertEqual(fm["folded"], "first line second line")
        self.assertEqual(fm["literal"], "line1\nline2")
        self.assertEqual(fm["literal_keep"], "kept\n\n")
        self.assertEqual(fm["tags"], ["alpha", "beta, gamma", "it's"])
        self.assertEqual(fm["metadata"], {"owner": "rig", "tier": "1"})
        self.assertEqual(fm["items"], ["one", "two"])

    def test_malformed_frontmatter_rejected(self) -> None:
        bad_cases = {
            "missing_open": "name: foo\n---\n",
            "missing_close": "---\nname: foo\n",
            "empty": "---\n\n---\n",
            "comment_only": "---\n# only comment\n---\n",
            "unclosed_dq_eof": '---\nname: "unclosed\n---\n',
            "unclosed_dq_next_key": '---\nname: "unclosed\ndescription: "ok"\n---\n',
            "unclosed_sq": "---\nname: 'unclosed\n---\n",
            "duplicate_key": "---\nname: a\nname: b\n---\n",
            "tab_indent": "---\nname: a\n\tdescription: b\n---\n",
            "unquoted_colon": "---\nname: a\ndescription: foo: bar\n---\n",
            "non_mapping": "---\njust some text without colon\n---\n",
            "trailing_after_quote": '---\nname: "foo" bar\n---\n',
            "nul_byte": "---\nname: foo\x00bar\n---\n",
        }
        for label, payload in bad_cases.items():
            with self.subTest(case=label):
                with self.assertRaises(FrontmatterError):
                    parse_frontmatter(payload)

    def test_block_scalar_trailing_whitespace_and_folded_leading_blanks(self) -> None:
        fm_folded_ws = parse_frontmatter("---\nname: a\ndescription: >-   \n  Hello world\n---\n")
        self.assertEqual(fm_folded_ws["description"], "Hello world")

        fm_lit_ws = parse_frontmatter("---\nname: a\ndescription: |  \n  Hello world\n---\n")
        self.assertEqual(fm_lit_ws["description"], "Hello world\n")

        fm_leading_blank = parse_frontmatter("---\nname: a\ndescription: >-\n\n  line 1\n  line 2\n---\n")
        self.assertEqual(fm_leading_blank["description"], "\nline 1 line 2")

        fm_two_leading_blanks = parse_frontmatter("---\nname: a\ndescription: >-\n\n\n  line 1\n  line 2\n---\n")
        self.assertEqual(fm_two_leading_blanks["description"], "\n\nline 1 line 2")

        fm_leading_clip = parse_frontmatter("---\nname: a\ndescription: >\n\n  line 1\n  line 2\n---\n")
        self.assertEqual(fm_leading_clip["description"], "\nline 1 line 2\n")

        for hdr, expected in (
            ("|-", ""),
            ("|", ""),
            ("|+", "\n"),
            (">-", ""),
            (">", ""),
            (">+", "\n"),
        ):
            with self.subTest(blank_only=hdr):
                fm_blank = parse_frontmatter(f"---\nname: a\nval: {hdr}\n\n---\n")
                self.assertEqual(fm_blank["val"], expected)

        for hdr, body, expected in (
            ("|2+", "\n\n", "\n\n"),
            ("|2+", "", ""),
            (">2+", "\n\n", "\n\n"),
            (">2+", "", ""),
            ("|2-", "\n\n", ""),
            ("|2", "\n\n", ""),
            (">2-", "\n\n", ""),
            (">2", "\n\n", ""),
        ):
            with self.subTest(explicit_blank_only=hdr, blanks=len(body)):
                fm_exp = parse_frontmatter(f"---\nname: a\nval: {hdr}\n{body}---\n")
                self.assertEqual(fm_exp["val"], expected)

        fm_comments = parse_frontmatter(
            "---\n"
            'dq: "abc" # valid comment\n'
            "sq: 'abc' # valid comment\n"
            "fl: [a, b] # valid comment\n"
            'uni: "\\U0001F600"\n'
            "---\n"
        )
        self.assertEqual(fm_comments["dq"], "abc")
        self.assertEqual(fm_comments["sq"], "abc")
        self.assertEqual(fm_comments["fl"], ["a", "b"])
        self.assertEqual(fm_comments["uni"], "\U0001F600")

        with self.assertRaises(FrontmatterError):
            parse_frontmatter("---\nname: a\ndescription: >-#comment\n  Hello\n---\n")

    def test_unicode_escape_and_yaml_edge_case_rejections(self) -> None:
        bad_cases = {
            "U_above_max": '---\nname: a\ndescription: "\\U00110000"\n---\n',
            "U_overflow_c_int": '---\nname: a\ndescription: "\\U99999999"\n---\n',
            "u_surrogate_low": '---\nname: a\ndescription: "\\uD800"\n---\n',
            "u_surrogate_high": '---\nname: a\ndescription: "\\uDFFF"\n---\n',
            "U_surrogate": '---\nname: a\ndescription: "\\U0000D800"\n---\n',
            "U_in_flow_list": '---\nname: a\ntags: ["\\U00110000"]\n---\n',
            "U_in_nested_map": '---\nname: a\nmeta:\n  bad: "\\U99999999"\n---\n',
            "dq_hash_no_space": '---\nname: a\ndescription: "abc"#x\n---\n',
            "sq_hash_no_space": "---\nname: a\ndescription: 'abc'#x\n---\n",
            "flow_hash_no_space": "---\nname: a\ntags: [a, b]#x\n---\n",
            "plain_colon_tab": "---\nname: a\ndescription: foo:\tbar\n---\n",
            "cont_colon_tab": "---\nname: a\ndescription: ok\n  foo:\tbar\n---\n",
            "flow_colon_tab": "---\nname: a\ntags: [foo:\tbar]\n---\n",
            "list_colon_tab": "---\nname: a\nitems:\n  - foo:\tbar\n---\n",
            "nested_colon_tab": "---\nname: a\nmeta:\n  k: foo:\tbar\n---\n",
        }
        for label, payload in bad_cases.items():
            with self.subTest(case=label):
                with self.assertRaises(FrontmatterError):
                    parse_frontmatter(payload)


class TestPlantedFailures(unittest.TestCase):
    """Negative tests against isolated TemporaryDirectory fixtures."""

    def _with_repo(self):
        return tempfile.TemporaryDirectory()

    def test_baseline_fixture_passes(self) -> None:
        with self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            rc, _, _, data = run_validator(root, "--json")
            self.assertEqual(rc, 0)
            self.assertEqual(data["status"], "PASS")
            self.assertEqual(data["skill_count"], 2)

    def test_mismatched_skill_slug_in_frontmatter(self) -> None:
        with self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            (root / "skills" / "alpha-skill" / "SKILL.md").write_text(
                '---\nname: wrong-slug\ndescription: "Valid"\n---\n', encoding="utf-8"
            )
            rc, _, _, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(data["status"], "FAIL")
            self.assertFalse(data["checks"]["skill_frontmatter"])

    def test_missing_skill_from_catalog_copy(self) -> None:
        with self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            cat = json.loads((root / "catalog-copy.json").read_text(encoding="utf-8"))
            del cat["beta-skill"]
            (root / "catalog-copy.json").write_text(json.dumps(cat), encoding="utf-8")
            rc, _, _, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertFalse(data["checks"]["skills_parity"])

    def test_extra_dir_in_skills(self) -> None:
        with self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            rogue = root / "skills" / "rogue-skill"
            rogue.mkdir(parents=True)
            (rogue / "SKILL.md").write_text('---\nname: rogue-skill\ndescription: "Rogue"\n---\n', encoding="utf-8")
            rc, _, _, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertFalse(data["checks"]["skills_parity"])

    def test_duplicate_skill_in_index_json(self) -> None:
        with self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            idx = json.loads((root / "index.json").read_text(encoding="utf-8"))
            idx["skills"].append(dict(idx["skills"][0]))
            (root / "index.json").write_text(json.dumps(idx), encoding="utf-8")
            rc, _, _, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertFalse(data["checks"]["index_json"])

    def test_wrong_skill_path_in_index_json(self) -> None:
        with self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            idx = json.loads((root / "index.json").read_text(encoding="utf-8"))
            idx["skills"][0]["path"] = "wrong/alpha-skill"
            (root / "index.json").write_text(json.dumps(idx), encoding="utf-8")
            rc, _, _, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertFalse(data["checks"]["index_json"])

    def test_description_length_boundary(self) -> None:
        with self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            skill_md = root / "skills" / "alpha-skill" / "SKILL.md"
            skill_md.write_text(f'---\nname: alpha-skill\ndescription: "{"a" * 1024}"\n---\n', encoding="utf-8")
            rc, _, _, data = run_validator(root, "--json")
            self.assertEqual(rc, 0)
            self.assertEqual(data["status"], "PASS")

            skill_md.write_text(f'---\nname: alpha-skill\ndescription: "{"a" * 1025}"\n---\n', encoding="utf-8")
            rc, _, _, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertFalse(data["checks"]["skill_frontmatter"])

    def test_empty_and_whitespace_description(self) -> None:
        for desc in ('""', '"   "'):
            with self.subTest(desc=desc), self._with_repo() as td:
                root = Path(td)
                make_minimal_valid_repo(root)
                (root / "skills" / "alpha-skill" / "SKILL.md").write_text(
                    f"---\nname: alpha-skill\ndescription: {desc}\n---\n", encoding="utf-8"
                )
                rc, _, _, data = run_validator(root, "--json")
                self.assertEqual(rc, 1)
                self.assertFalse(data["checks"]["skill_frontmatter"])

    def test_agents_md_line_count_boundary(self) -> None:
        cases = [
            ("59_lines_pass", "\n".join(f"L{i}" for i in range(59)) + "\n", 0),
            ("60_lines_fail", "\n".join(f"L{i}" for i in range(60)) + "\n", 1),
            ("61_lines_fail", "\n".join(f"L{i}" for i in range(61)) + "\n", 1),
            ("60_lines_no_trailing_nl_fail", "\n".join(f"L{i}" for i in range(60)), 1),
        ]
        for label, content, expected_rc in cases:
            with self.subTest(case=label), self._with_repo() as td:
                root = Path(td)
                make_minimal_valid_repo(root)
                (root / "AGENTS.md").write_text(content, encoding="utf-8")
                rc, _, _, data = run_validator(root, "--json")
                self.assertEqual(rc, expected_rc)
                self.assertEqual(data["checks"]["agents_md"], expected_rc == 0)

    def test_broken_json_files(self) -> None:
        for fname in ("index.json", "catalog-copy.json", "pack.json"):
            with self.subTest(file=fname), self._with_repo() as td:
                root = Path(td)
                make_minimal_valid_repo(root)
                (root / fname).write_text("{not valid json", encoding="utf-8")
                rc, _, _, data = run_validator(root, "--json")
                self.assertEqual(rc, 1)
                self.assertEqual(data["status"], "FAIL")

    def test_alias_failures(self) -> None:
        for alias in ("CLAUDE.md", "GEMINI.md"):
            for mode in ("missing", "two_lines", "no_ref", "blank"):
                with self.subTest(alias=alias, mode=mode), self._with_repo() as td:
                    root = Path(td)
                    make_minimal_valid_repo(root)
                    p = root / alias
                    if mode == "missing":
                        p.unlink()
                    elif mode == "two_lines":
                        p.write_text("Read [AGENTS.md](AGENTS.md) first.\nExtra line\n", encoding="utf-8")
                    elif mode == "no_ref":
                        p.write_text("Read README.md first.\n", encoding="utf-8")
                    elif mode == "blank":
                        p.write_text("\n", encoding="utf-8")
                    rc, _, _, data = run_validator(root, "--json")
                    self.assertEqual(rc, 1)
                    self.assertFalse(data["checks"]["aliases"])

    def test_license_missing_graphed_inc(self) -> None:
        with self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            (root / "LICENSE").write_text(
                "MIT License\n\nCopyright (c) 2026 Someone Else\n\n"
                "Permission is hereby granted, free of charge.\n",
                encoding="utf-8",
            )
            rc, _, _, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertFalse(data["checks"]["license"])

    def test_pack_json_invalid_schema_and_forbidden_commands(self) -> None:
        mutations = {
            "bad_schema": lambda p: p.update({"schema": "rig.pack.v99"}),
            "bash_cmd": lambda p: p["permissions"].update({"commands": ["bash"]}),
            "curl_done_test": lambda p: p["done_tests"][0].update({"run": ["curl", "https://example.com"]}),
            "empty_run": lambda p: p["done_tests"][0].update({"run": []}),
            "inline_python_c": lambda p: p["done_tests"][0].update({"run": ["{python}", "-c", "print(1)"]}),
            "whitespace_stem": lambda p: p["done_tests"][0].update({"run": ["{python}", "scripts/ .py"]}),
            "tab_stem": lambda p: p["done_tests"][0].update({"run": ["{python}", "scripts/\t.py"]}),
        }
        for label, mutate in mutations.items():
            with self.subTest(case=label), self._with_repo() as td:
                root = Path(td)
                make_minimal_valid_repo(root)
                pack = json.loads((root / "pack.json").read_text(encoding="utf-8"))
                mutate(pack)
                (root / "pack.json").write_text(json.dumps(pack), encoding="utf-8")
                rc, _, _, data = run_validator(root, "--json")
                self.assertEqual(rc, 1)
                self.assertFalse(data["checks"]["pack_json"])

    def test_index_version_boolean_and_missing_scaffold(self) -> None:
        with self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            idx = json.loads((root / "index.json").read_text(encoding="utf-8"))
            idx["version"] = True
            (root / "index.json").write_text(json.dumps(idx), encoding="utf-8")
            rc, _, _, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertFalse(data["checks"]["index_json"])

        with self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            shutil.rmtree(root / "scaffold")
            rc, _, _, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertFalse(data["checks"]["index_json"])

    def test_unicode_escape_overflow_and_surrogate_json_fail(self) -> None:
        cases = {
            "U_00110000": '---\nname: alpha-skill\ndescription: "\\U00110000"\n---\n',
            "U_99999999": '---\nname: alpha-skill\ndescription: "\\U99999999"\n---\n',
            "u_D800": '---\nname: alpha-skill\ndescription: "\\uD800"\n---\n',
            "flow_list_U": '---\nname: alpha-skill\ndescription: "ok"\ntags: ["\\U00110000"]\n---\n',
            "nested_map_U": '---\nname: alpha-skill\ndescription: "ok"\nmeta:\n  bad: "\\U99999999"\n---\n',
        }
        for label, content in cases.items():
            with self.subTest(case=label), self._with_repo() as td:
                root = Path(td)
                make_minimal_valid_repo(root)
                (root / "skills" / "alpha-skill" / "SKILL.md").write_text(content, encoding="utf-8")
                rc, stdout, stderr, data = run_validator(root, "--json")
                self.assertEqual(rc, 1)
                self.assertEqual(stderr, "", f"unexpected stderr for {label}: {stderr!r}")
                self.assertIsNotNone(data, f"invalid JSON stdout: {stdout!r}")
                self.assertEqual(data["status"], "FAIL")
                self.assertFalse(data["checks"]["skill_frontmatter"])

    def test_block_header_trailing_whitespace_and_yaml_edge_cases_cli(self) -> None:
        valid_cases = {
            "folded_trailing_spaces": "---\nname: alpha-skill\ndescription: >-   \n  Hello world\n---\n",
            "literal_trailing_spaces": "---\nname: alpha-skill\ndescription: |  \n  Hello world\n---\n",
        }
        for label, content in valid_cases.items():
            with self.subTest(valid=label), self._with_repo() as td:
                root = Path(td)
                make_minimal_valid_repo(root)
                (root / "skills" / "alpha-skill" / "SKILL.md").write_text(content, encoding="utf-8")
                rc, _, stderr, data = run_validator(root, "--json")
                self.assertEqual(rc, 0, f"{label} failed: {data}")
                self.assertEqual(stderr, "")
                self.assertEqual(data["status"], "PASS")

        invalid_cases = {
            "block_hash_no_space": "---\nname: alpha-skill\ndescription: >-#comment\n  Hello world\n---\n",
            "dq_hash_no_space": '---\nname: alpha-skill\ndescription: "abc"#x\n---\n',
            "sq_hash_no_space": "---\nname: alpha-skill\ndescription: 'abc'#x\n---\n",
            "flow_hash_no_space": '---\nname: alpha-skill\ndescription: "ok"\ntags: [a, b]#x\n---\n',
            "plain_colon_tab": "---\nname: alpha-skill\ndescription: foo:\tbar\n---\n",
        }
        for label, content in invalid_cases.items():
            with self.subTest(invalid=label), self._with_repo() as td:
                root = Path(td)
                make_minimal_valid_repo(root)
                (root / "skills" / "alpha-skill" / "SKILL.md").write_text(content, encoding="utf-8")
                rc, _, stderr, data = run_validator(root, "--json")
                self.assertEqual(rc, 1)
                self.assertEqual(stderr, "")
                self.assertEqual(data["status"], "FAIL")
                self.assertFalse(data["checks"]["skill_frontmatter"])

    def test_path_containment_pack_scaffolds_and_thumbnails(self) -> None:
        # 1. pack.json done_tests[].run with {pack}//etc/evil.py
        with self.subTest(case="pack_double_slash_abs"), self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            pack = json.loads((root / "pack.json").read_text(encoding="utf-8"))
            pack["done_tests"][0]["run"] = ["{python}", "{pack}//etc/evil.py"]
            (root / "pack.json").write_text(json.dumps(pack), encoding="utf-8")
            rc, _, stderr, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(stderr, "")
            self.assertEqual(data["status"], "FAIL")
            self.assertFalse(data["checks"]["pack_json"])

        # 1b. pack.json done_tests[].run repo-relative script path passes; unsafe paths fail
        with self.subTest(case="pack_relative_script_pass"), self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            pack = json.loads((root / "pack.json").read_text(encoding="utf-8"))
            pack["done_tests"][0]["run"] = ["{python}", "scripts/validate_registry.py", "--json"]
            pack["done_tests"][0]["expect_stdout_contains"] = '"status": "PASS"'
            (root / "pack.json").write_text(json.dumps(pack), encoding="utf-8")
            rc, _, stderr, data = run_validator(root, "--json")
            self.assertEqual(rc, 0)
            self.assertEqual(stderr, "")
            self.assertEqual(data["status"], "PASS")
            self.assertTrue(data["checks"]["pack_json"])

        for bad_target in ("/etc/evil.py", "../evil.py", "{other}/evil.py", "scripts/evil.sh"):
            with self.subTest(case=f"pack_bad_script_{bad_target}"), self._with_repo() as td:
                root = Path(td)
                make_minimal_valid_repo(root)
                pack = json.loads((root / "pack.json").read_text(encoding="utf-8"))
                pack["done_tests"][0]["run"] = ["{python}", bad_target]
                (root / "pack.json").write_text(json.dumps(pack), encoding="utf-8")
                rc, _, stderr, data = run_validator(root, "--json")
                self.assertEqual(rc, 1)
                self.assertEqual(stderr, "")
                self.assertEqual(data["status"], "FAIL")
                self.assertFalse(data["checks"]["pack_json"])

        for bad_esc in ("", [], [""], 123):
            with self.subTest(case=f"pack_bad_esc_{bad_esc!r}"), self._with_repo() as td:
                root = Path(td)
                make_minimal_valid_repo(root)
                pack = json.loads((root / "pack.json").read_text(encoding="utf-8"))
                pack["done_tests"][0]["expect_stdout_contains"] = bad_esc
                (root / "pack.json").write_text(json.dumps(pack), encoding="utf-8")
                rc, _, stderr, data = run_validator(root, "--json")
                self.assertEqual(rc, 1)
                self.assertEqual(stderr, "")
                self.assertEqual(data["status"], "FAIL")
                self.assertFalse(data["checks"]["pack_json"])

        # 2. index.json scaffolds[].path absolute / traversal
        for bad_path in ("/tmp", "../outside"):
            with self.subTest(case=f"scaffold_{bad_path}"), self._with_repo() as td:
                root = Path(td)
                make_minimal_valid_repo(root)
                idx = json.loads((root / "index.json").read_text(encoding="utf-8"))
                idx["scaffolds"].append({"name": "evil", "version": "1.0.0", "path": bad_path})
                (root / "index.json").write_text(json.dumps(idx), encoding="utf-8")
                rc, _, stderr, data = run_validator(root, "--json")
                self.assertEqual(rc, 1)
                self.assertEqual(stderr, "")
                self.assertEqual(data["status"], "FAIL")
                self.assertFalse(data["checks"]["index_json"])

        # 3. index.json thumbnail symlink escaping skills/<slug>/
        with self.subTest(case="thumbnail_file_symlink"), self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            thumb = root / "skills" / "alpha-skill" / "thumbnails" / "light.webp"
            thumb.unlink()
            thumb.symlink_to("/etc/hosts")
            rc, _, stderr, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(stderr, "")
            self.assertEqual(data["status"], "FAIL")
            self.assertFalse(data["checks"]["index_json"])

        # 4. index.json thumbnail parent directory symlink escaping skills/<slug>/
        with self.subTest(case="thumbnail_dir_symlink"), self._with_repo() as td:
            base = Path(td)
            root = base / "repo"
            root.mkdir()
            make_minimal_valid_repo(root)
            outside = base / "outside_thumbs"
            outside.mkdir()
            (outside / "light.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBP")
            (outside / "dark.webp").write_bytes(b"RIFF\x00\x00\x00\x00WEBP")
            thumbs_dir = root / "skills" / "alpha-skill" / "thumbnails"
            shutil.rmtree(thumbs_dir)
            thumbs_dir.symlink_to(outside)
            rc, _, stderr, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(stderr, "")
            self.assertEqual(data["status"], "FAIL")
            self.assertFalse(data["checks"]["index_json"])

    def test_nul_byte_in_index_json_paths_returns_clean_json_fail(self) -> None:
        with self.subTest(case="scaffold_nul"), self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            idx = json.loads((root / "index.json").read_text(encoding="utf-8"))
            idx["scaffolds"][0]["path"] = "scaffold\x00evil"
            (root / "index.json").write_text(json.dumps(idx), encoding="utf-8")
            rc, stdout, stderr, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(stderr, "")
            self.assertIsNotNone(data, f"invalid JSON stdout: {stdout!r}")
            self.assertEqual(data["status"], "FAIL")
            self.assertFalse(data["checks"]["index_json"])

        with self.subTest(case="thumbnail_nul"), self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            idx = json.loads((root / "index.json").read_text(encoding="utf-8"))
            idx["skills"][0]["thumbnails"]["light"] = "thumbnails/light\x00.webp"
            (root / "index.json").write_text(json.dumps(idx), encoding="utf-8")
            rc, stdout, stderr, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(stderr, "")
            self.assertIsNotNone(data, f"invalid JSON stdout: {stdout!r}")
            self.assertEqual(data["status"], "FAIL")
            self.assertFalse(data["checks"]["index_json"])

    def test_symlinked_skills_root_rejected_and_symlinked_parent_root_allowed(self) -> None:
        # Negative: top-level skills/ directory replaced by a symlink
        with self.subTest(case="skills_root_symlink"), self._with_repo() as td:
            base = Path(td)
            root = base / "repo"
            root.mkdir()
            make_minimal_valid_repo(root)
            outside_skills = base / "outside_skills"
            shutil.move(str(root / "skills"), str(outside_skills))
            (root / "skills").symlink_to(outside_skills)
            rc, stdout, stderr, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(stderr, "")
            self.assertIsNotNone(data, f"invalid JSON stdout: {stdout!r}")
            self.assertEqual(data["status"], "FAIL")
            self.assertFalse(data["checks"]["skills_parity"])
            self.assertFalse(data["checks"]["index_json"])
            self.assertFalse(data["checks"]["skill_frontmatter"])

        # Positive: --root accessed via a symlinked parent directory (macOS /var -> /private/var)
        with self.subTest(case="symlinked_parent_root"), self._with_repo() as td:
            base = Path(td)
            real_parent = base / "private_var"
            real_repo = real_parent / "repo"
            real_repo.mkdir(parents=True)
            make_minimal_valid_repo(real_repo)
            sym_parent = base / "var"
            sym_parent.symlink_to(real_parent)
            rc, stdout, stderr, data = run_validator(sym_parent / "repo", "--json")
            self.assertEqual(rc, 0, f"validator failed: {stdout} {stderr}")
            self.assertEqual(stderr, "")
            self.assertIsNotNone(data)
            self.assertEqual(data["status"], "PASS")
            self.assertEqual(data["skill_count"], 2)
            self.assertTrue(all(data["checks"].values()))

        # Positive: --root itself is a valid (non-loop) symlink to a repository
        with self.subTest(case="symlinked_root_dir"), self._with_repo() as td:
            base = Path(td)
            real_repo = base / "real_repo"
            real_repo.mkdir()
            make_minimal_valid_repo(real_repo)
            sym_repo = base / "sym_repo"
            sym_repo.symlink_to(real_repo)
            rc, stdout, stderr, data = run_validator(sym_repo, "--json")
            self.assertEqual(rc, 0, f"validator failed: {stdout} {stderr}")
            self.assertEqual(stderr, "")
            self.assertIsNotNone(data)
            self.assertEqual(data["status"], "PASS")
            self.assertEqual(data["skill_count"], 2)
            self.assertTrue(all(data["checks"].values()))

    def test_invalid_root_nul_byte_and_symlink_loop_return_clean_json_fail(self) -> None:
        expected_checks = {name: False for name in CANONICAL_CHECKS}

        # 1. In-process validate_registry() and main(["--root", "...\x00...", "--json"])
        bad_root = "/tmp/invalid\x00root"
        res = validate_registry(Path(bad_root))
        self.assertEqual(res["status"], "FAIL")
        self.assertEqual(res["skill_count"], 0)
        self.assertEqual(res["skills"], [])
        self.assertEqual(res["root"], bad_root)
        self.assertEqual(res["checks"], expected_checks)
        self.assertTrue(res["errors"])

        out_buf = io.StringIO()
        err_buf = io.StringIO()
        with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
            rc = validator_main(["--root", bad_root, "--json"])
        self.assertEqual(rc, 1)
        self.assertEqual(err_buf.getvalue(), "")
        parsed = json.loads(out_buf.getvalue())
        self.assertEqual(parsed["status"], "FAIL")
        self.assertEqual(parsed["skill_count"], 0)
        self.assertEqual(parsed["skills"], [])
        self.assertEqual(parsed["root"], bad_root)
        self.assertEqual(parsed["checks"], expected_checks)
        self.assertTrue(parsed["errors"])

        # 2. CLI subprocess --root pointing to a symlink loop
        with self._with_repo() as td:
            loop_root = Path(td) / "loop_root"
            loop_root.symlink_to(loop_root)
            rc, stdout, stderr, data = run_validator(loop_root, "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(stderr, "", f"unexpected stderr for symlink-loop root: {stderr!r}")
            self.assertIsNotNone(data, f"invalid JSON stdout: {stdout!r}")
            self.assertEqual(data["status"], "FAIL")
            self.assertEqual(data["skill_count"], 0)
            self.assertEqual(data["skills"], [])
            self.assertEqual(data["checks"], expected_checks)
            self.assertTrue(data["errors"])

    def test_symlink_loops_in_skills_and_skill_slug_return_clean_json_fail(self) -> None:
        # 1. <tmp>/skills is a self-referential symlink loop (ln -s skills skills)
        with self.subTest(case="skills_dir_symlink_loop"), self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            shutil.rmtree(root / "skills")
            (root / "skills").symlink_to("skills")
            rc, stdout, stderr, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(stderr, "", f"unexpected stderr for skills/ loop: {stderr!r}")
            self.assertIsNotNone(data, f"invalid JSON stdout: {stdout!r}")
            self.assertEqual(data["status"], "FAIL")
            self.assertFalse(data["checks"]["index_json"])
            self.assertFalse(data["checks"]["skills_parity"])
            self.assertFalse(data["checks"]["skill_frontmatter"])

        # 2. <tmp>/skills/<slug> is a self-referential symlink loop (ln -s alpha-skill skills/alpha-skill)
        with self.subTest(case="skill_slug_symlink_loop"), self._with_repo() as td:
            root = Path(td)
            make_minimal_valid_repo(root)
            skill_dir = root / "skills" / "alpha-skill"
            shutil.rmtree(skill_dir)
            skill_dir.symlink_to("alpha-skill")
            rc, stdout, stderr, data = run_validator(root, "--json")
            self.assertEqual(rc, 1)
            self.assertEqual(stderr, "", f"unexpected stderr for skills/<slug> loop: {stderr!r}")
            self.assertIsNotNone(data, f"invalid JSON stdout: {stdout!r}")
            self.assertEqual(data["status"], "FAIL")
            self.assertFalse(data["checks"]["index_json"])
            self.assertFalse(data["checks"]["skills_parity"])


class TestLinuxSipsFallback(unittest.TestCase):
    """Runtime verification of Linux fallbacks with `sips` guaranteed absent from PATH."""

    def _restricted_env(self, tmp_bin: Path) -> dict[str, str]:
        restricted_path = path_without_sips(tmp_bin)
        self.assertIsNone(shutil.which("sips", path=restricted_path))
        self.assertIsNone(shutil.which("graphed", path=restricted_path))
        env = {
            "PATH": restricted_path,
            "HOME": str(tmp_bin.parent),
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        return env

    def test_static_ads_dry_run_without_graphed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            env = self._restricted_env(base / "bin")
            ads_dir = base / "ads"
            ads_dir.mkdir()
            (ads_dir / "ad1.req.json").write_text(
                json.dumps(
                    {
                        "aspect_ratio": "3:4",
                        "resolution": "2K",
                        "prompt": "hello",
                        "input_urls": ["https://example.com/ref.png"],
                    }
                ),
                encoding="utf-8",
            )
            proc = subprocess.run(
                ["bash", str(GENERATE_SH), str(ads_dir), "--dry-run"],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertIn("dry-run:", proc.stdout)
            self.assertIn("ad1: 3:4 2K 5 chars, 1 refs", proc.stdout)

    def test_static_ads_crop_only_and_source_without_sips(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            env = self._restricted_env(base / "bin")
            work = base / "imgs"
            work.mkdir()

            # 1. 1200x1600 PNG via --crop-only
            tall = work / "tall.png"
            make_png(tall, 1200, 1600)
            p1 = subprocess.run(
                ["bash", str(GENERATE_SH), "--crop-only", str(tall)],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(p1.returncode, 0, p1.stderr)
            self.assertEqual(p1.stdout.strip(), "cropped to 1080x1350")
            self.assertEqual(read_png_dims(tall), (1080, 1350))

            # 2. 1600x900 PNG via --crop-only
            wide = work / "wide.png"
            make_png(wide, 1600, 900)
            p2 = subprocess.run(
                ["bash", str(GENERATE_SH), "--crop-only", str(wide)],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(p2.returncode, 0, p2.stderr)
            self.assertEqual(p2.stdout.strip(), "cropped to 1080x1350")
            self.assertEqual(read_png_dims(wide), (1080, 1350))

            # 3. 1080x1350 no-op PNG (unchanged bytes & mtime, empty stdout)
            exact = work / "exact.png"
            make_png(exact, 1080, 1350)
            before_bytes = exact.read_bytes()
            before_mtime_ns = exact.stat().st_mtime_ns
            p3 = subprocess.run(
                ["bash", str(GENERATE_SH), "--crop-only", str(exact)],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(p3.returncode, 0, p3.stderr)
            self.assertEqual(p3.stdout, "")
            self.assertEqual(exact.read_bytes(), before_bytes)
            self.assertEqual(exact.stat().st_mtime_ns, before_mtime_ns)

            # 4. Odd-dimension 1001x1001 JPEG via source + crop_meta
            odd_jpg = work / "odd_square.jpg"
            Image.new("RGB", (1001, 1001), (90, 40, 180)).save(odd_jpg, format="JPEG")
            p4 = subprocess.run(
                ["bash", "-c", 'source "$1" && crop_meta "$2"', "_", str(GENERATE_SH), str(odd_jpg)],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(p4.returncode, 0, p4.stderr)
            self.assertEqual(p4.stdout.strip(), "cropped to 1080x1350")
            with Image.open(odd_jpg) as im:
                self.assertEqual(im.format, "JPEG")
                self.assertEqual(im.size, (1080, 1350))

            # 5. Filename with spaces via source + crop_meta
            spaced = work / "my ad 01.png"
            make_png(spaced, 1536, 2048)
            p5 = subprocess.run(
                ["bash", "-c", 'source "$1" && crop_meta "$2"', "_", str(GENERATE_SH), str(spaced)],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(p5.returncode, 0, p5.stderr)
            self.assertEqual(p5.stdout.strip(), "cropped to 1080x1350")
            self.assertEqual(read_png_dims(spaced), (1080, 1350))

            # 6. Corrupt file fails cleanly with zero leftover .crop_meta_* temp files
            corrupt = work / "corrupt.png"
            corrupt.write_bytes(b"not a valid png file")
            p6 = subprocess.run(
                ["bash", str(GENERATE_SH), "--crop-only", str(corrupt)],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertNotEqual(p6.returncode, 0)
            self.assertIn("generate.sh:", p6.stderr)
            leftovers = [p.name for p in work.iterdir() if p.name.startswith(".crop_meta_")]
            self.assertEqual(leftovers, [])

    def test_static_ads_imagemagick_fallback_argv_magick_and_convert(self) -> None:
        mock_im_body = (
            f"#!{os.path.realpath(sys.executable)}\n"
            "import json, os, sys\n"
            "log_path = os.environ['MOCK_IM_LOG']\n"
            "with open(log_path, 'a', encoding='utf-8') as fh:\n"
            "    fh.write(json.dumps(sys.argv[1:]) + '\\n')\n"
            "if sys.argv[-1] == 'info:':\n"
            "    sys.stdout.write('1200 1600\\n1200 1600\\n')\n"
            "    sys.exit(0)\n"
            "with open(sys.argv[-1], 'wb') as out:\n"
            "    out.write(b'MOCK_CROPPED_PNG')\n"
        )
        for tool_name in ("magick", "convert"):
            with self.subTest(tool=tool_name), tempfile.TemporaryDirectory() as td:
                base = Path(td)
                tmp_bin = base / "bin"
                env = self._restricted_env(tmp_bin)
                self.assertIsNone(shutil.which("ffprobe", path=env["PATH"]))
                self.assertIsNone(shutil.which("ffmpeg", path=env["PATH"]))
                self.assertIsNone(shutil.which("identify", path=env["PATH"]))

                # Shadow PIL so crop_meta skips Pillow and reaches fallback #4
                shadow_dir = base / "shadow_py"
                shadow_dir.mkdir()
                (shadow_dir / "PIL.py").write_text("raise ImportError('PIL shadowed')\n", encoding="utf-8")

                mock_bin = tmp_bin / tool_name
                mock_bin.write_text(mock_im_body, encoding="utf-8")
                mock_bin.chmod(0o755)

                log_file = base / "calls.jsonl"
                env["PYTHONPATH"] = str(shadow_dir)
                env["MOCK_IM_LOG"] = str(log_file)

                work = base / "imgs"
                work.mkdir()
                img = work / "sample.png"
                make_png(img, 1200, 1600)

                proc = subprocess.run(
                    ["bash", str(GENERATE_SH), "--crop-only", str(img)],
                    capture_output=True,
                    text=True,
                    env=env,
                    timeout=30,
                )
                self.assertEqual(proc.returncode, 0, proc.stderr)
                self.assertEqual(proc.stderr, "")
                self.assertEqual(proc.stdout.strip(), "cropped to 1080x1350")
                self.assertEqual(img.read_bytes(), b"MOCK_CROPPED_PNG")
                leftovers = [p.name for p in work.iterdir() if p.name.startswith(".crop_meta_")]
                self.assertEqual(leftovers, [])

                calls = [json.loads(ln) for ln in log_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
                self.assertEqual(len(calls), 2)
                self.assertEqual(calls[0], [str(img), "-auto-orient", "-format", "%w %h\n", "info:"])
                self.assertNotIn("identify", calls[0])
                self.assertEqual(
                    calls[1][:-1],
                    [str(img), "-auto-orient", "-gravity", "center", "-crop", "1200x1500+0+0", "+repage", "-resize", "1080x1350!"],
                )
                self.assertTrue(Path(calls[1][-1]).name.startswith(".crop_meta_"))

    def test_stage_launch_dims_classify_discover_without_sips(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            env = self._restricted_env(base / "bin")
            imgs = base / "ads"
            imgs.mkdir()

            sq_exact = imgs / "square_exact.png"
            sq_small = imgs / "square_small.png"
            vert = imgs / "vert.png"
            horiz = imgs / "horiz.png"
            preview = imgs / "small_preview.png"
            corrupt = imgs / "corrupt.png"
            jpg = imgs / "photo.jpg"
            webp = imgs / "banner.webp"
            gif = imgs / "anim.gif"
            missing = imgs / "does_not_exist.png"

            make_png(sq_exact, 1080, 1080)
            make_png(sq_small, 500, 500)
            make_png(vert, 1080, 1920)
            make_png(horiz, 1200, 628)
            make_png(preview, 1080, 1080)
            corrupt.write_bytes(b"not-a-png")
            Image.new("RGB", (1600, 900), (10, 100, 200)).save(jpg, format="JPEG")
            Image.new("RGB", (1200, 628), (20, 150, 80)).save(webp, format="WEBP")
            Image.new("P", (640, 480), 1).save(gif, format="GIF")

            js_script = """
const mod = require(process.argv[1]);
const dir = process.argv[2];
const files = JSON.parse(process.argv[3]);
const out = {
  png: mod.dims(files.sq_exact),
  jpg: mod.dims(files.jpg),
  webp: mod.dims(files.webp),
  gif: mod.dims(files.gif),
  corrupt: mod.dims(files.corrupt),
  missing: mod.dims(files.missing),
  cls_sq: mod.classify(mod.dims(files.sq_exact)),
  cls_v: mod.classify(mod.dims(files.vert)),
  cls_h: mod.classify(mod.dims(files.horiz)),
  discovered: mod.discoverImages(dir),
};
console.log(JSON.stringify(out));
"""
            payload = json.dumps(
                {
                    "sq_exact": str(sq_exact),
                    "vert": str(vert),
                    "horiz": str(horiz),
                    "jpg": str(jpg),
                    "webp": str(webp),
                    "gif": str(gif),
                    "corrupt": str(corrupt),
                    "missing": str(missing),
                }
            )
            proc = subprocess.run(
                ["node", "-e", js_script, str(STAGE_LAUNCH_JS), str(imgs), payload],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            res = json.loads(proc.stdout)
            self.assertEqual(res["png"], {"w": 1080, "h": 1080})
            self.assertEqual(res["jpg"], {"w": 1600, "h": 900})
            self.assertEqual(res["webp"], {"w": 1200, "h": 628})
            self.assertEqual(res["gif"], {"w": 640, "h": 480})
            self.assertIsNone(res["corrupt"])
            self.assertIsNone(res["missing"])
            self.assertEqual(res["cls_sq"], "square")
            self.assertEqual(res["cls_v"], "vertical")
            self.assertEqual(res["cls_h"], "horizontal")
            self.assertEqual(
                res["discovered"],
                {
                    "square": str(sq_exact),
                    "vertical": str(vert),
                    "horizontal": str(horiz),
                },
            )

    def test_stage_launch_cli_requires_app_url(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            env = self._restricted_env(Path(td) / "bin")
            proc = subprocess.run(
                ["node", str(STAGE_LAUNCH_JS), "--name", "test-ad"],
                capture_output=True,
                text=True,
                env=env,
                timeout=30,
            )
            self.assertEqual(proc.returncode, 2)
            self.assertIn("APP_URL is not set", proc.stderr)


if __name__ == "__main__":
    unittest.main()

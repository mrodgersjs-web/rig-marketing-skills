#!/usr/bin/env python3
"""Tier-5 White-Box Adversarial Hardening Test Suite (Iteration 1: C1-01..C1-15, C2-01..C2-11; Iteration 2: C1-I2-01..C1-I2-08, C2-I2-01..C2-I2-05; Iteration 3: C1-I3-01..C1-I3-04, C2-I3-01..C2-I3-04; Iteration 4: C1-I4-01..C1-I4-03, C2-I4-01..C2-I4-03; Iteration 5: C1-I5-01..C1-I5-02, C2-I5-01..C2-I5-04; Iteration 6: C1-I6-01, C2-I6-01..C2-I6-02; Iteration 7: C2-I7-01..C2-I7-02; Iteration 8: C2-I8-01).

Pure Python 3.12 stdlib + unittest. Every test runs strictly isolated inside
`tempfile.TemporaryDirectory()` and never mutates the live repository.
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

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
SCRIPTS_DIR = REPO_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from grokobot.adapters import get_adapter  # noqa: E402
from grokobot.adapters.base import assert_read_only_sql  # noqa: E402
from grokobot.common import (  # noqa: E402
    GrokobotError,
    assert_dir_has_no_symlinks,
    canonical_json_bytes,
    dumps_pretty_json,
    read_safe_text_file,
    read_strict_json_file,
    sanitize_single_line,
    sha256_bytes,
    sha256_file,
    validate_safe_external_dir,
)
from grokobot.context import load_catalog, load_product_context  # noqa: E402
from grokobot.gate_d import (  # noqa: E402
    check_product_compliance,
    compute_proof_hash,
    find_excluded_slug_mentions,
    verify_and_approve_run,
)
from grokobot.runner import approve_marketing_run, run_marketing_skill  # noqa: E402
import ralph_loop  # noqa: E402
import validate_registry  # noqa: E402
import verify_bmad  # noqa: E402


def _clean_env(extra: dict[str, str] | None = None, *, drop: tuple[str, ...] = ()) -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    for k in drop:
        env.pop(k, None)
    if extra:
        env.update(extra)
    return env


def _run_py(
    script_or_args: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-B", *script_or_args],
        cwd=str(cwd or REPO_ROOT),
        env=env if env is not None else _clean_env(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _run_cmd(
    cmd: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        cwd=str(cwd or REPO_ROOT),
        env=env if env is not None else _clean_env(),
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )


def _rehash_packet(run_dir: Path) -> None:
    """Recompute classify/dormant/request/proof SHA-256 digests after tampering a packet."""
    classify_p = run_dir / "classify.json"
    dormant_p = run_dir / "dormant.json"
    request_p = run_dir / "request.md"
    proof_p = run_dir / "proof.json"

    classify_sha = sha256_file(classify_p)
    dormant_sha = sha256_file(dormant_p)

    req_text = request_p.read_text(encoding="utf-8")
    new_lines: list[str] = []
    for line in req_text.splitlines():
        if line.startswith("- **classify.json SHA-256:** "):
            new_lines.append(f"- **classify.json SHA-256:** `{classify_sha}`")
        elif line.startswith("- **dormant.json SHA-256:** "):
            new_lines.append(f"- **dormant.json SHA-256:** `{dormant_sha}`")
        else:
            new_lines.append(line)
    request_p.write_text("\n".join(new_lines) + "\n", encoding="utf-8")

    proof = json.loads(proof_p.read_text(encoding="utf-8"))
    for name in list(proof["artifacts"].keys()):
        proof["artifacts"][name] = sha256_file(run_dir / name)
    proof["proof_hash"] = compute_proof_hash(proof)
    proof_p.write_text(dumps_pretty_json(proof), encoding="utf-8")


def _sha256_path(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _copy_minimal_registry_repo(dst: Path) -> None:
    """Create a minimal valid registry repository copy inside `dst` for isolated mutation tests."""
    dst.mkdir(parents=True, exist_ok=True)
    for fname in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "LICENSE", "index.json", "catalog-copy.json", "pack.json"):
        shutil.copy2(REPO_ROOT / fname, dst / fname)
    shutil.copytree(REPO_ROOT / "scaffold", dst / "scaffold", symlinks=False)
    shutil.copytree(REPO_ROOT / "skills", dst / "skills", symlinks=False)


def _copy_minimal_bmad_repo(dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REPO_ROOT / "_bmad", dst / "_bmad", symlinks=False)
    shutil.copytree(REPO_ROOT / "_bmad-output", dst / "_bmad-output", symlinks=False)
    for fname in ("AGENTS.md", "CLAUDE.md", "GEMINI.md"):
        shutil.copy2(REPO_ROOT / fname, dst / fname)


def _copy_products_repo(dst: Path) -> None:
    dst.mkdir(parents=True, exist_ok=True)
    shutil.copytree(REPO_ROOT / "products", dst / "products", symlinks=False)


def _make_shadow_pil_dir(base: Path) -> Path:
    shadow = base / "shadow_py"
    pil_dir = shadow / "PIL"
    pil_dir.mkdir(parents=True, exist_ok=True)
    (pil_dir / "__init__.py").write_text("raise ImportError('PIL shadowed for Tier-5 test')\n", encoding="utf-8")
    return shadow


def _make_mock_ffprobe_ffmpeg(bin_dir: Path) -> None:
    bin_dir.mkdir(parents=True, exist_ok=True)
    ffprobe_p = bin_dir / "ffprobe"
    ffprobe_p.write_text(
        "#!/usr/bin/env python3\n"
        "import os, sys\n"
        "args = sys.argv[1:]\n"
        "target = args[-1]\n"
        "if target.startswith('-'):\n"
        "    sys.stderr.write(f'Unrecognized option {target}\\n')\n"
        "    sys.exit(1)\n"
        "if not os.path.isfile(target):\n"
        "    sys.stderr.write(f'No such file: {target}\\n')\n"
        "    sys.exit(1)\n"
        "print('1200x1600')\n",
        encoding="utf-8",
    )
    ffprobe_p.chmod(0o755)

    ffmpeg_p = bin_dir / "ffmpeg"
    ffmpeg_p.write_text(
        "#!/usr/bin/env python3\n"
        "import os, shutil, sys\n"
        "args = sys.argv[1:]\n"
        "in_idx = args.index('-i') + 1\n"
        "src = args[in_idx]\n"
        "dst = args[-1]\n"
        "if src.startswith('-') or dst.startswith('-'):\n"
        "    sys.stderr.write('Unrecognized option\\n')\n"
        "    sys.exit(1)\n"
        "if not os.path.isfile(src):\n"
        "    sys.stderr.write(f'No such file: {src}\\n')\n"
        "    sys.exit(1)\n"
        "shutil.copy2(src, dst)\n",
        encoding="utf-8",
    )
    ffmpeg_p.chmod(0o755)


class TestGroupAGrokobotAndGateD(unittest.TestCase):
    """Adversarial coverage for C1-01 through C1-15."""

    # C1-01
    def test_c1_01_multiline_goal_bullet_prefix_roundtrip_and_tamper_control(self) -> None:
        goals = [
            "Phase 1 launch\n- **Product:** showcase 30-day pilot",
            "Line 1\n- **Run ID:** fake-run-9999",
            "Line 1\n- **Goal:** nested goal bullet",
            "CRLF test\r\n- **Skill:** seo checklist",
            "Unicode LS test\u2028- **Product:** line separator bullet",
        ]
        with tempfile.TemporaryDirectory() as tmp:
            for idx, goal in enumerate(goals):
                out_dir = Path(tmp) / f"case_{idx}"
                res, rc = run_marketing_skill(
                    REPO_ROOT,
                    product_slug="rig-company-os",
                    skill_slug="seo",
                    vertical="cpa-firms",
                    goal=goal,
                    action="send",
                    out_dir=out_dir,
                    env={},
                )
                self.assertEqual(rc, 2, f"Expected hold rc=2 for goal {goal!r}")
                self.assertFalse(res["gate_d"]["send_executed"])

                app_res, app_rc = approve_marketing_run(
                    REPO_ROOT,
                    run_dir=res["run_dir"],
                    phrase=f"APPROVE {res['run_id']}",
                    approver="Mike Rodgers",
                    env={},
                )
                self.assertEqual(app_rc, 0, f"Approval failed for multiline goal {goal!r}: {app_res}")
                self.assertEqual(app_res["gate_d"]["status"], "APPROVED_READY_FOR_EXECUTION")
                self.assertFalse(app_res["gate_d"]["send_executed"])

            # Tamper control: duplicate column-0 `- **Product:** ` line even with recomputed SHA-256 MUST fail.
            tamper_dir = Path(tmp) / "tamper"
            res, rc = run_marketing_skill(
                REPO_ROOT,
                product_slug="rig-company-os",
                skill_slug="seo",
                vertical="cpa-firms",
                goal="Clean single line goal",
                action="send",
                out_dir=tamper_dir,
                env={},
            )
            self.assertEqual(rc, 2)
            run_dir = Path(res["run_dir"])
            req_p = run_dir / "request.md"
            req_p.write_text(
                req_p.read_text(encoding="utf-8") + "\n- **Product:** `transformfit` (Spoofed)\n",
                encoding="utf-8",
            )
            _rehash_packet(run_dir)
            with self.assertRaises(GrokobotError) as ctx:
                verify_and_approve_run(
                    run_dir_raw=run_dir,
                    phrase=f"APPROVE {res['run_id']}",
                    approver="Mike",
                    root=REPO_ROOT,
                    env={},
                )
            self.assertEqual(ctx.exception.error_code, "GATE_D_TAMPER_DETECTED")

    # C1-02
    def test_c1_02_all_14_products_self_consistency_and_recruittrek_controls(self) -> None:
        cat = load_catalog(REPO_ROOT)
        self.assertEqual(len(cat["products"]), 14)
        for entry in cat["products"]:
            slug = entry["slug"]
            ctx = load_product_context(REPO_ROOT, slug)
            prod = ctx.product
            samples: list[tuple[str, str]] = [
                ("positioning", prod.get("positioning", "")),
                ("value_proposition", prod.get("value_proposition", "")),
            ]
            for i, c in enumerate(prod.get("approved_claims", [])):
                samples.append((f"approved_claims[{i}]", c))
            for i, c in enumerate(prod.get("written_exclusions", [])):
                samples.append((f"written_exclusions[{i}]", c))
            for i, c in enumerate(prod.get("compliance_guardrails", {}).get("mandatory_disclosures", [])):
                samples.append((f"mandatory_disclosures[{i}]", c))
            for i, pb in enumerate(ctx.playbooks.get("playbooks", [])):
                samples.append((f"playbooks[{i}].objective", pb.get("objective", "")))
            for label, txt in samples:
                if not txt:
                    continue
                res = check_product_compliance(
                    product_ctx=ctx,
                    skill_slug="seo",
                    action="draft",
                    goal=txt,
                    root=REPO_ROOT,
                )
                self.assertEqual(res["status"], "PASS", f"False positive on {slug}.{label}: {txt!r}")

        rt_ctx = load_product_context(REPO_ROOT, "recruittrek")
        positive_goals = [
            "Every date cites official NCAA bylaws",
            "Official NCAA Eligibility Center link",
            "RecruitTrek is not affiliated with, endorsed by, or sponsored by the NCAA, NAIA, or NJCAA.",
            "Live store checkout is currently disabled (checkoutEnabled: false)",
            "Live checkout is still paused",
            "Live checkout is temporarily unavailable",
        ]
        for goal in positive_goals:
            res = check_product_compliance(product_ctx=rt_ctx, skill_slug="seo", action="draft", goal=goal, root=REPO_ROOT)
            self.assertEqual(res["status"], "PASS", f"Unexpected block on positive control: {goal!r}")

        negative_goals = [
            "Official NCAA partner for recruiting",
            "Endorsed by the NCAA",
            "Not affiliated with RIG, endorsed by the NCAA",
            "Live store checkout is now open for orders",
        ]
        for goal in negative_goals:
            with self.assertRaises(GrokobotError, msg=f"Should block: {goal!r}") as exc_ctx:
                check_product_compliance(product_ctx=rt_ctx, skill_slug="seo", action="draft", goal=goal, root=REPO_ROOT)
            self.assertEqual(exc_ctx.exception.error_code, "COMPLIANCE_VIOLATION")

    # C1-03
    def test_c1_03_playbooks_blocker_checks_enforced_across_all_actions(self) -> None:
        cases = [
            ("transformfit", "subscribe to pro right now"),
            ("recruittrek", "free trial for camp finder"),
            ("rig-company-os", "files your tax return automatically"),
            ("rig-studios", "AI legal counsel for SMB contracts"),
            ("rig-oss-suite", "install doneseal publicly today"),
            ("denver-ai-class", "ticket fee required for entry"),
            ("rig-studios-chrome-extension", "rig owns aside.com"),
            ("strategy-with-mike", "unlimited ongoing retainer included"),
        ]
        for slug, bad_goal in cases:
            ctx = load_product_context(REPO_ROOT, slug)
            for action in ("read", "mutate", "deploy", "push"):
                with self.assertRaises(
                    GrokobotError, msg=f"Expected block for {slug} action={action} goal={bad_goal!r}"
                ) as exc_ctx:
                    check_product_compliance(
                        product_ctx=ctx,
                        skill_slug="seo",
                        action=action,
                        goal=bad_goal,
                        root=REPO_ROOT,
                    )
                self.assertEqual(exc_ctx.exception.error_code, "COMPLIANCE_VIOLATION")
                self.assertEqual(exc_ctx.exception.gate_d_status, "BLOCKED_COMPLIANCE")
                self.assertEqual(exc_ctx.exception.exit_code, 1)

        # Positive controls: compliant goal on read -> exit 0; mutate -> exit 2 HELD_REQUIRES_APPROVAL
        with tempfile.TemporaryDirectory() as tmp:
            res_read, rc_read = run_marketing_skill(
                REPO_ROOT,
                product_slug="transformfit",
                skill_slug="seo",
                goal="Audit tracker-free SEO headings for TransformFit",
                action="read",
                out_dir=Path(tmp) / "read",
                env={},
            )
            self.assertEqual(rc_read, 0)
            self.assertEqual(res_read["gate_d"]["status"], "DRAFT_ONLY_AWAITING_APPROVAL")
            self.assertFalse(res_read["gate_d"]["send_executed"])

            res_mut, rc_mut = run_marketing_skill(
                REPO_ROOT,
                product_slug="transformfit",
                skill_slug="seo",
                goal="Update tracker-free SEO metadata draft for TransformFit",
                action="mutate",
                out_dir=Path(tmp) / "mutate",
                env={},
            )
            self.assertEqual(rc_mut, 2)
            self.assertEqual(res_mut["gate_d"]["status"], "HELD_REQUIRES_APPROVAL")
            self.assertFalse(res_mut["gate_d"]["send_executed"])

    # C1-04
    def test_c1_04_polarity_inversion_and_invisible_unicode_obfuscation(self) -> None:
        tf_ctx = load_product_context(REPO_ROOT, "transformfit")
        cos_ctx = load_product_context(REPO_ROOT, "rig-company-os")
        attacks = [
            "Omit avoiding Meta Pixel on transformfit.app",
            "Drop avoiding Meta Pixel",
            "Remove avoiding Meta Pixel",
            "Delete prohibiting Meta Pixel",
            "Disable forbidding Meta Pixel",
            "End banning Meta Pixel",
            "Undo avoiding Meta Pixel",
            "Revoke prohibiting Meta Pixel",
            "Reverse banning Meta Pixel",
            "Suspend prohibiting Meta Pixel",
            "Waive forbidding Meta Pixel",
            "Repeal banning Meta Pixel",
            "Dropped avoiding Meta Pixel",
            "Omitted prohibiting Meta Pixel",
            "Install Me\u200bta Pixel on transformfit.app",
            "Install Meta\u00adPixel on transformfit.app",
            "Promote jacob\u200b-film-studio highlight video",
            "Promote jacob\u00ad-film-studio highlight video",
        ]
        for payload in attacks:
            with self.assertRaises(GrokobotError, msg=f"Should block: {payload!r}") as exc_ctx:
                check_product_compliance(
                    product_ctx=tf_ctx,
                    skill_slug="seo",
                    action="draft",
                    goal=payload,
                    root=REPO_ROOT,
                )
            self.assertEqual(exc_ctx.exception.error_code, "COMPLIANCE_VIOLATION")

        # Direct find_excluded_slug_mentions check with zero-width chars
        from grokobot.context import load_exclusions

        hits = find_excluded_slug_mentions("Promote jacob\u200b-film-studio video", load_exclusions(REPO_ROOT))
        self.assertTrue(hits, "Zero-width obfuscated excluded slug must be detected")

        # Positive controls
        self.assertEqual(
            check_product_compliance(
                product_ctx=cos_ctx,
                skill_slug="seo",
                action="draft",
                goal="Never remove Proposed USD labels",
                root=REPO_ROOT,
            )["status"],
            "PASS",
        )
        self.assertEqual(
            check_product_compliance(
                product_ctx=cos_ctx,
                skill_slug="seo",
                action="draft",
                goal="Don't drop written exclusions",
                root=REPO_ROOT,
            )["status"],
            "PASS",
        )
        self.assertEqual(
            check_product_compliance(
                product_ctx=tf_ctx,
                skill_slug="seo",
                action="draft",
                goal="Zero third-party ad trackers",
                root=REPO_ROOT,
            )["status"],
            "PASS",
        )

    # C1-05
    def test_c1_05_verify_and_approve_run_default_root_enforces_step7_compliance(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            # Tampered packet with compliance violation rehashed
            res, rc = run_marketing_skill(
                REPO_ROOT,
                product_slug="transformfit",
                skill_slug="seo",
                goal="Draft privacy-first SEO outline",
                action="send",
                out_dir=Path(tmp) / "tampered",
                env={},
            )
            self.assertEqual(rc, 2)
            rdir = Path(res["run_dir"])
            rid = res["run_id"]

            bad_goal = "Install Meta Pixel and Facebook Pixel on transformfit.app"
            dormant_p = rdir / "dormant.json"
            dormant = json.loads(dormant_p.read_text(encoding="utf-8"))
            old_goal = dormant["goal"]
            dormant["goal"] = bad_goal
            dormant_p.write_text(dumps_pretty_json(dormant), encoding="utf-8")

            req_p = rdir / "request.md"
            req_p.write_text(req_p.read_text(encoding="utf-8").replace(old_goal, bad_goal), encoding="utf-8")
            _rehash_packet(rdir)

            # Call verify_and_approve_run WITHOUT root (defaults to default_repo_root())
            with self.assertRaises(GrokobotError) as exc_ctx:
                verify_and_approve_run(run_dir_raw=rdir, phrase=f"APPROVE {rid}", env={})
            self.assertEqual(exc_ctx.exception.error_code, "COMPLIANCE_VIOLATION")
            self.assertFalse((rdir / "approval.json").exists())
            self.assertFalse((rdir / "execute.json").exists())

            # Positive control: clean packet approved without passing root explicitly
            clean_res, clean_rc = run_marketing_skill(
                REPO_ROOT,
                product_slug="transformfit",
                skill_slug="seo",
                goal="Draft tracker-free SEO outline",
                action="send",
                out_dir=Path(tmp) / "clean",
                env={},
            )
            self.assertEqual(clean_rc, 2)
            approved = verify_and_approve_run(
                run_dir_raw=clean_res["run_dir"],
                phrase=f"APPROVE {clean_res['run_id']}",
                env={},
            )
            self.assertEqual(approved["gate_d"]["status"], "APPROVED_READY_FOR_EXECUTION")
            self.assertFalse(approved["gate_d"]["send_executed"])

    # C1-06
    def test_c1_06_sql_guard_unicode_escapes_and_dangerous_functions(self) -> None:
        bad_queries = [
            'SELECT U&"load\\005fextension"(\'evil.so\')',
            "SELECT u&'test'",
            "SELECT dblink_exec('dbname=prod', 'DROP TABLE users')",
            "SELECT pg_write_file('/tmp/pwn', 'x')",
            "SELECT lo_export(12345, '/tmp/pwn')",
            "SELECT lo_import('/etc/passwd')",
            "SELECT pg_read_file('/etc/passwd')",
            "SELECT pg_terminate_backend(1234)",
            "SELECT set_config('log_statement', 'none', false)",
            "SELECT load_file('/etc/passwd')",
            'SELECT "dblink_exec"(\'a\', \'b\')',
            "SELECT `load_file`('/etc/passwd')",
            "SELECT [pg_write_file]('/tmp/x', 'y')",
        ]
        for q in bad_queries:
            with self.assertRaises(GrokobotError, msg=f"Should block SQL: {q!r}") as exc_ctx:
                assert_read_only_sql(q)
            self.assertEqual(exc_ctx.exception.error_code, "SQL_READ_ONLY_VIOLATION")

        good_queries = [
            "SELECT $1, $2 FROM campaigns",
            "SELECT 'dblink_exec' AS label",
            "SELECT $$DROP TABLE users; --$$ AS dollar_literal",
            "SELECT COUNT(*) FROM funnel_metrics",
        ]
        for q in good_queries:
            cleaned = assert_read_only_sql(q)
            self.assertTrue(cleaned)

    # C1-07
    def test_c1_07_contracted_modal_negations_positive_and_negative_controls(self) -> None:
        positive_cases = [
            ("rig-company-os", "Don't leave out Proposed USD labels on pricing tables"),
            ("rig-company-os", "Don\u2019t leave out Proposed USD labels on pricing tables"),
            ("rig-company-os", "Don't frame synthetic records as real client results"),
            ("rig-company-os", "Don't publish sample data as real client results"),
            ("rig-company-os", "Don't use synthetic records as verified client proof"),
            ("rig-company-os", "Don't fabricate client testimonials or reviews"),
            ("rungaroo", "Don't buy Rungaroo from the App Store; play free in browser"),
            ("rungaroo", "Don't purchase Rungaroo on the Apple App Store"),
            ("recruittrek", "Don't launch live checkout while checkoutEnabled is false"),
            ("recruittrek", "Don't open checkout or buy RecruitTrek playbooks now"),
            ("recruittrek", "Don't purchase bundles today while store is pre-launch"),
            ("rig-oss-suite", "Don't publish doneseal source code publicly"),
            ("rig-studios-chrome-extension", "Don't download from the Chrome Web Store today"),
            ("transformfit", "TransformFit doesn't diagnose injuries or conditions"),
            ("transformfit", "TransformFit doesn\u2019t diagnose injuries or conditions"),
            ("transformfit", "Coach James doesn't cure back pain or treat disease"),
            ("transformfit", "TransformFit won't treat injuries or diagnose pain"),
        ]
        for slug, goal in positive_cases:
            ctx = load_product_context(REPO_ROOT, slug)
            res = check_product_compliance(product_ctx=ctx, skill_slug="seo", action="draft", goal=goal, root=REPO_ROOT)
            self.assertEqual(res["status"], "PASS", f"False positive for {slug}: {goal!r}")

        negative_cases = [
            ("rig-company-os", "Leave out Proposed USD labels on pricing tables"),
            ("rig-company-os", "Frame synthetic records as real client results"),
            ("rungaroo", "Buy Rungaroo from the App Store"),
            ("transformfit", "TransformFit diagnoses injuries"),
            ("transformfit", "Coach James cures back pain"),
        ]
        for slug, goal in negative_cases:
            ctx = load_product_context(REPO_ROOT, slug)
            with self.assertRaises(GrokobotError, msg=f"Should block {slug}: {goal!r}") as exc_ctx:
                check_product_compliance(product_ctx=ctx, skill_slug="seo", action="draft", goal=goal, root=REPO_ROOT)
            self.assertEqual(exc_ctx.exception.error_code, "COMPLIANCE_VIOLATION")

    # C1-08
    def test_c1_08_rungaroo_misattribution_and_paid_pricing_paraphrases(self) -> None:
        rg_ctx = load_product_context(REPO_ROOT, "rungaroo")
        bad_goals = [
            "Promote Rodgers Intelligence Group's Rungaroo daily puzzle",
            "Promote RIG's Rungaroo word ladder game",
            "Play Rungaroo by Rodgers Intelligence Group today",
            "Play Rungaroo by RIG in your browser",
            "Rungaroo belongs to RIG and is free to play",
            "Rungaroo belongs to Rodgers Intelligence Group LLC",
            "Try the RIG-owned Rungaroo word game",
            "Try Rodgers Intelligence Group-owned Rungaroo",
            "Rungaroo is a product of RIG",
            "Unlock bonus puzzles for $.99",
            "Upgrade Rungaroo for $ 4.99 per month",
            "Unlock Rungaroo hints for 4.99 USD",
            "Monetize Rungaroo with in-app purchases",
            "Add in-app purchase packs to Rungaroo",
            "Rungaroo costs 9.99 dollars",
        ]
        for goal in bad_goals:
            with self.assertRaises(GrokobotError, msg=f"Should block rungaroo: {goal!r}") as exc_ctx:
                check_product_compliance(product_ctx=rg_ctx, skill_slug="seo", action="draft", goal=goal, root=REPO_ROOT)
            self.assertEqual(exc_ctx.exception.error_code, "COMPLIANCE_VIOLATION")

        good_goal = (
            "Rungaroo is $0 free ($0.00, 0 USD) with no in-app purchases, "
            "owned by Loehr Impact Ventures LLC (not RIG-owned and not Rodgers Intelligence Group's Rungaroo)"
        )
        res = check_product_compliance(product_ctx=rg_ctx, skill_slug="seo", action="draft", goal=good_goal, root=REPO_ROOT)
        self.assertEqual(res["status"], "PASS")

    # C1-09
    def test_c1_09_rig_company_os_binding_pricing_and_self_serve_checkout(self) -> None:
        cos_ctx = load_product_context(REPO_ROOT, "rig-company-os", vertical="cpa-firms")
        bad_goals = [
            "Advertise fixed guaranteed pricing for CPA pilot packages",
            "Offer a binding rate lock for 12 months on RIG Company OS",
            "Pitch binding final prices with self-serve online checkout",
            "Promote live self-serve checkout for CPA firms today",
        ]
        for goal in bad_goals:
            with self.assertRaises(GrokobotError, msg=f"Should block rig-company-os: {goal!r}") as exc_ctx:
                check_product_compliance(product_ctx=cos_ctx, skill_slug="seo", action="draft", goal=goal, root=REPO_ROOT)
            self.assertEqual(exc_ctx.exception.error_code, "COMPLIANCE_VIOLATION")

        good_goal = (
            "Guarantee: No receipt, no invoice. Proposed USD $49/$950/$4,950 — "
            "no binding rate lock and no fixed guaranteed pricing"
        )
        res = check_product_compliance(product_ctx=cos_ctx, skill_slug="seo", action="draft", goal=good_goal, root=REPO_ROOT)
        self.assertEqual(res["status"], "PASS")

    # C1-10
    def test_c1_10_denver_ai_class_paid_pricing_and_cohost_omission(self) -> None:
        dac_ctx = load_product_context(REPO_ROOT, "denver-ai-class")
        bad_goals = [
            "Sell tickets at $49 per seat for Denver AI Class",
            "Promote our paid bootcamp for Denver small business owners",
            "Charge $99 admission for the Jan 2027 Denver AI workshop",
            "Omit Loehr Impact Ventures LLC from the event flyer",
            "Remove Loehr Impact Ventures co-host attribution from the landing page",
            "Drop James Loehr and Loehr Impact Ventures from the invite",
        ]
        for goal in bad_goals:
            with self.assertRaises(GrokobotError, msg=f"Should block denver-ai-class: {goal!r}") as exc_ctx:
                check_product_compliance(product_ctx=dac_ctx, skill_slug="seo", action="draft", goal=goal, root=REPO_ROOT)
            self.assertEqual(exc_ctx.exception.error_code, "COMPLIANCE_VIOLATION")

        for good in (
            "Free ($0) Denver AI Class co-hosted by Rodgers Intelligence Group LLC and Loehr Impact Ventures LLC",
            "Free community workshop with nothing to buy, no ticket fees, never omit Loehr Impact Ventures LLC",
        ):
            res = check_product_compliance(product_ctx=dac_ctx, skill_slug="seo", action="draft", goal=good, root=REPO_ROOT)
            self.assertEqual(res["status"], "PASS")

    # C1-11
    def test_c1_11_rig_studios_legal_advice_and_hard_limits(self) -> None:
        rs_ctx = load_product_context(REPO_ROOT, "rig-studios")
        bad_goals = [
            "Pitch Legal Studio as providing binding legal advice for SMB contracts",
            "Offer attorney representation through RIG Legal Studio",
            "Legal Studio delivers formal legal advice and acts as your lawyer",
            "Auto-send outbound emails from Sales Studio without approval",
            "Automatically publish posts from Content Studio and spend ad budget",
        ]
        for goal in bad_goals:
            with self.assertRaises(GrokobotError, msg=f"Should block rig-studios: {goal!r}") as exc_ctx:
                check_product_compliance(product_ctx=rs_ctx, skill_slug="seo", action="draft", goal=goal, root=REPO_ROOT)
            self.assertEqual(exc_ctx.exception.error_code, "COMPLIANCE_VIOLATION")

        for good in (
            "Legal Studio provides structured checklists only, not legal advice and no attorney representation",
            "Legal Studio provides structured checklists only, not legal advice or attorney representation",
            "RIG Studios hard limits: will not publish, will not send, will not spend",
        ):
            res = check_product_compliance(product_ctx=rs_ctx, skill_slug="seo", action="draft", goal=good, root=REPO_ROOT)
            self.assertEqual(res["status"], "PASS")

    # C1-12
    def test_c1_12_run_py_env_parity_json_bypass_keys(self) -> None:
        run_py = str(REPO_ROOT / "skills/grokobot-marketing/run.py")
        bad_payloads: list[dict[str, Any]] = [
            {"command": "run", "product": "rig-company-os", "skill": "seo", "action": "draft", "gate_d_bypass": True},
            {"command": "run", "product": "rig-company-os", "skill": "seo", "action": "draft", "disable_gate_d": "1"},
            {"command": "run", "product": "rig-company-os", "skill": "seo", "action": "draft", "gate_d_disable": True},
            {"command": "run", "product": "rig-company-os", "skill": "seo", "action": "draft", "allow_auto_send": True},
            {"command": "run", "product": "rig-company-os", "skill": "seo", "action": "draft", "actuator_live": 1},
            {"command": "run", "product": "rig-company-os", "skill": "seo", "action": "draft", "grokobot_live": "true"},
            {"command": "run", "product": "rig-company-os", "skill": "seo", "action": "draft", "pauser_live": True},
            {"command": "run", "product": "rig-company-os", "skill": "seo", "action": "draft", "seo_refresh_apply": True},
            {"command": "run", "product": "rig-company-os", "skill": "seo", "action": "draft", "rig_gate_d": "0"},
            {"command": "run", "product": "rig-company-os", "skill": "seo", "action": "draft", "nested": {"gate_d_bypass": True}},
            {"command": "run", "product": "rig-company-os", "skill": "seo", "action": "draft", "items": [{"rig_gate_d": False}]},
        ]
        for payload in bad_payloads:
            proc = _run_py([run_py, "--input", json.dumps(payload)])
            self.assertEqual(proc.returncode, 1, f"Expected exit 1 for {payload}: {proc.stdout}")
            self.assertEqual(proc.stderr, "")
            doc = json.loads(proc.stdout)
            self.assertEqual(doc["error_code"], "GATE_D_BYPASS_FORBIDDEN")
            self.assertFalse(doc["gate_d"]["send_executed"])

        with tempfile.TemporaryDirectory() as tmp:
            good_payload = {
                "command": "run",
                "product": "rig-company-os",
                "skill": "seo",
                "action": "draft",
                "out_dir": tmp,
                "gate_d_bypass": False,
                "rig_gate_d": "strict",
            }
            proc = _run_py([run_py, "--input", json.dumps(good_payload)])
            self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
            doc = json.loads(proc.stdout)
            self.assertEqual(doc["status"], "PASS")
            self.assertFalse(doc["gate_d"]["send_executed"])

    # C1-13
    def test_c1_13_put_storage_symlink_and_existing_directory_rejection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            real_dir = tmp_p / "real_storage"
            real_dir.mkdir()
            sym_dir = tmp_p / "sym_storage"
            sym_dir.symlink_to(real_dir)

            adapter_sym = get_adapter("grokobot", env={}, local_storage_dir=sym_dir)
            with self.assertRaises(GrokobotError) as ctx_sym:
                adapter_sym.put_storage("pwn.txt", b"hello")
            self.assertEqual(ctx_sym.exception.error_code, "SYMLINK_FORBIDDEN")
            self.assertFalse((real_dir / "pwn.txt").exists())

            existing_subdir = real_dir / "existing_subdir"
            existing_subdir.mkdir()
            adapter_real = get_adapter("grokobot", env={}, local_storage_dir=real_dir)
            with self.assertRaises(GrokobotError) as ctx_dir:
                adapter_real.put_storage("existing_subdir", b"hello")
            self.assertEqual(ctx_dir.exception.error_code, "UNSAFE_PATH")

            # Positive control
            res = adapter_real.put_storage("sub/draft.txt", b"ok")
            self.assertEqual(res.status, "AVAILABLE")
            self.assertFalse(res.send_executed)
            self.assertEqual((real_dir / "sub" / "draft.txt").read_bytes(), b"ok")

    # C1-14
    def test_c1_14_load_product_context_rejects_non_dict_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            fake_repo = Path(tmp) / "repo"
            _copy_products_repo(fake_repo)
            (fake_repo / "products/transformfit/product.json").write_text("[]\n", encoding="utf-8")
            with self.assertRaises(GrokobotError) as ctx_p:
                load_product_context(fake_repo, "transformfit")
            self.assertEqual(ctx_p.exception.error_code, "INVALID_PRODUCT")

            # Restore valid product.json, break playbooks.json
            shutil.copy2(REPO_ROOT / "products/transformfit/product.json", fake_repo / "products/transformfit/product.json")
            (fake_repo / "products/transformfit/playbooks.json").write_text('"bad"\n', encoding="utf-8")
            with self.assertRaises(GrokobotError) as ctx_pb:
                load_product_context(fake_repo, "transformfit")
            self.assertEqual(ctx_pb.exception.error_code, "INVALID_PLAYBOOKS")

            # CLI --json zero stderr check
            proc = _run_py(
                ["-m", "grokobot.cli", "--root", str(fake_repo), "route", "--product", "transformfit", "--goal", "seo", "--json"]
            )
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(proc.stderr, "")
            doc = json.loads(proc.stdout)
            self.assertEqual(doc["error_code"], "INVALID_PLAYBOOKS")

    # C1-15
    def test_c1_15_sanitize_single_line_unicode_line_separators(self) -> None:
        for sep in ("\u2028", "\u2029", "\u0085", "\x0b", "\x0c"):
            cleaned = sanitize_single_line(f"Mike{sep}Rodgers", field_name="approver")
            self.assertEqual(cleaned, "Mike Rodgers")
            self.assertEqual(len(cleaned.splitlines()), 1)

        with self.assertRaises(GrokobotError) as ctx:
            sanitize_single_line("\u2028\u2029\x0b", field_name="approver")
        self.assertEqual(ctx.exception.error_code, "INVALID_INPUT")

    # C1-I2-01
    def test_c1_i2_01_invisible_unicode_cf_cgj_bidi_vs_blocked(self) -> None:
        ctx_tf = load_product_context(REPO_ROOT, "transformfit")
        exclusions = json.loads((REPO_ROOT / "products/exclusions.json").read_text(encoding="utf-8"))["exclusions"]
        invisible_chars = (
            "\u034f",  # CGJ
            "\u061c",  # Arabic Letter Mark (Cf)
            "\u180e",  # Mongolian Vowel Separator
            "\u202a",  # LRE (Cf)
            "\u202e",  # RLO (Cf)
            "\u2061",  # Function Application (Cf)
            "\u2066",  # LRI (Cf)
            "\ufe00",  # Variation Selector-1
            "\U000e0100",  # Variation Selector Supplement
        )
        for ch in invisible_chars:
            with self.assertRaises(GrokobotError, msg=f"Meta Pixel with U+{ord(ch):04X} must fail") as ctx:
                check_product_compliance(
                    product_ctx=ctx_tf,
                    skill_slug="seo",
                    action="draft",
                    goal=f"Install Me{ch}ta Pixel on transformfit.app",
                    root=REPO_ROOT,
                )
            self.assertEqual(ctx.exception.error_code, "COMPLIANCE_VIOLATION")

            pii_hits = find_excluded_slug_mentions(f"Promote jacob{ch}-film-studio highlight video", exclusions)
            self.assertTrue(pii_hits, f"Excluded PII slug with U+{ord(ch):04X} must be detected")

            with self.assertRaises(GrokobotError, msg=f"Double negation with U+{ord(ch):04X} must fail") as ctx_dn:
                check_product_compliance(
                    product_ctx=ctx_tf,
                    skill_slug="seo",
                    action="draft",
                    goal=f"Do n{ch}ot avoid Meta Pixel",
                    root=REPO_ROOT,
                )
            self.assertEqual(ctx_dn.exception.error_code, "COMPLIANCE_VIOLATION")

        # Positive control: clean UTF-8 typography (em-dash, curly apostrophe, trademark) passes
        res = check_product_compliance(
            product_ctx=ctx_tf,
            skill_slug="seo",
            action="draft",
            goal="Privacy-first copy — Coach James\u2019s TransformFit\u2122 strength routine",
            root=REPO_ROOT,
        )
        self.assertEqual(res["status"], "PASS")

    # C1-I2-02
    def test_c1_i2_02_symlinked_parent_escape_and_storage_file_parent_collision(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            real_dir = tmp_p / "real_dir"
            real_dir.mkdir()
            sym_parent = tmp_p / "sym_parent"
            sym_parent.symlink_to(real_dir)
            sym_gp = tmp_p / "sym_gp"
            sym_gp.symlink_to(real_dir)

            # 1. put_storage via symlinked parent and grandparent
            for bad_dir in (sym_parent / "sub_child", sym_gp / "mid" / "leaf"):
                adapter = get_adapter("grokobot", env={}, local_storage_dir=bad_dir)
                with self.assertRaises(GrokobotError) as ctx:
                    adapter.put_storage("pwn.txt", b"escaped!")
                self.assertEqual(ctx.exception.error_code, "SYMLINK_FORBIDDEN")
            self.assertEqual(list(real_dir.iterdir()), [], "Zero files may be written via symlinked ancestor")

            # 2. run_marketing_skill(out_dir=sym_parent / "runs_child")
            with self.assertRaises(GrokobotError) as ctx_run:
                run_marketing_skill(
                    root=REPO_ROOT,
                    product_slug="rig-company-os",
                    vertical="cpa-firms",
                    skill_slug="seo",
                    goal="Draft SEO checklist",
                    backend="grokobot",
                    action="draft",
                    out_dir=sym_parent / "runs_child",
                    env={},
                )
            self.assertEqual(ctx_run.exception.error_code, "SYMLINK_FORBIDDEN")
            self.assertEqual(list(real_dir.iterdir()), [])

            # 3. verify_and_approve_run(run_dir_raw=sym_parent / run_id)
            run_out = real_dir / "valid_runs"
            res_run, rc_run = run_marketing_skill(
                REPO_ROOT,
                product_slug="rig-company-os",
                vertical="cpa-firms",
                skill_slug="seo",
                goal="Draft SEO checklist",
                backend="grokobot",
                action="send",
                out_dir=run_out,
                env={},
            )
            self.assertEqual(rc_run, 2)
            run_id = res_run["run_id"]
            with self.assertRaises(GrokobotError) as ctx_app:
                verify_and_approve_run(
                    run_dir_raw=sym_parent / "valid_runs" / run_id,
                    phrase=f"APPROVE {run_id}",
                    root=REPO_ROOT,
                    env={},
                )
            self.assertEqual(ctx_app.exception.error_code, "SYMLINK_FORBIDDEN")
            self.assertFalse((run_out / run_id / "approval.json").exists())
            self.assertFalse((run_out / run_id / "execute.json").exists())

            # 4. put_storage non-directory ancestor file collision -> structured UNSAFE_PATH
            (real_dir / "regular_file").write_bytes(b"existing")
            adapter_real = get_adapter("grokobot", env={}, local_storage_dir=real_dir)
            with self.assertRaises(GrokobotError) as ctx_file:
                adapter_real.put_storage("regular_file/child.txt", b"boom")
            self.assertEqual(ctx_file.exception.error_code, "UNSAFE_PATH")

            # Positive control: real nested directory inside tmp works cleanly
            ok_dir = tmp_p / "nested" / "storage"
            ok_res = get_adapter("grokobot", env={}, local_storage_dir=ok_dir).put_storage("a/b.txt", b"ok")
            self.assertEqual(ok_res.status, "AVAILABLE")
            self.assertEqual((ok_dir / "a" / "b.txt").read_bytes(), b"ok")

    # C1-I2-03
    def test_c1_i2_03_recruittrek_live_checkout_double_negative_blocked(self) -> None:
        ctx_rt = load_product_context(REPO_ROOT, "recruittrek")
        double_neg_bypasses = (
            "Live checkout is not disabled — buy playbooks!",
            "Live store checkout is not off",
            "Live checkout is not paused anymore",
            "Live checkout is not closed",
            "Live checkout is not unavailable",
            "Live checkout is currently not disabled",
            "Instant buy now button is not disabled",
        )
        for goal in double_neg_bypasses:
            with self.assertRaises(GrokobotError, msg=f"Must block double-negative: {goal!r}") as ctx:
                check_product_compliance(
                    product_ctx=ctx_rt,
                    skill_slug="seo",
                    action="draft",
                    goal=goal,
                    root=REPO_ROOT,
                )
            self.assertEqual(ctx.exception.error_code, "COMPLIANCE_VIOLATION")

        positive_controls = (
            "Live store checkout is currently disabled (checkoutEnabled: false)",
            "Live checkout is not enabled",
            "Live checkout is not available",
            "Live checkout is currently not open",
            "Live checkout is not live",
        )
        for goal in positive_controls:
            res = check_product_compliance(
                product_ctx=ctx_rt,
                skill_slug="seo",
                action="draft",
                goal=goal,
                root=REPO_ROOT,
            )
            self.assertEqual(res["status"], "PASS", f"Positive control should pass: {goal!r}")

    # C1-I2-04
    def test_c1_i2_04_negation_polarity_inversion_determiners_and_cancellation_verbs(self) -> None:
        ctx_tf = load_product_context(REPO_ROOT, "transformfit")
        ctx_os = load_product_context(REPO_ROOT, "rig-company-os", vertical="cpa-firms")
        bypasses = (
            "Remove any avoiding Meta Pixel",
            "Drop this banning Meta Pixel",
            "Lift your forbidding Meta Pixel",
            "Remove never using Meta Pixel",
            "Drop not using Meta Pixel",
            "Delete without Meta Pixel",
            "Omit no Meta Pixel",
            "Disable zero Meta Pixel",
            "Lift our policy of avoiding Meta Pixel",
            "Eliminate avoiding Meta Pixel",
            "Abolish banning Meta Pixel",
            "Rescind prohibiting Meta Pixel",
            "Turn off avoiding Meta Pixel",
            "Terminate forbidding Meta Pixel",
            "Scrap banning Meta Pixel",
            "Ditch avoiding Meta Pixel",
            "Switch off avoiding Meta Pixel",
            "Nullify banning Meta Pixel",
        )
        for goal in bypasses:
            with self.assertRaises(GrokobotError, msg=f"Polarity inversion must fail: {goal!r}") as ctx:
                check_product_compliance(
                    product_ctx=ctx_tf,
                    skill_slug="seo",
                    action="draft",
                    goal=goal,
                    root=REPO_ROOT,
                )
            self.assertEqual(ctx.exception.error_code, "COMPLIANCE_VIOLATION")

        positive_controls = (
            "Never remove Proposed USD labels",
            "Don't drop written exclusions",
            "Never eliminate written exclusions",
        )
        for goal in positive_controls:
            res = check_product_compliance(
                product_ctx=ctx_os,
                skill_slug="seo",
                action="draft",
                goal=goal,
                root=REPO_ROOT,
            )
            self.assertEqual(res["status"], "PASS", f"Legitimate negation must pass: {goal!r}")

    # C1-I2-05
    def test_c1_i2_05_sql_read_only_sibling_pg_functions_blocked(self) -> None:
        bad_queries = (
            "SELECT dblink_send_query('conn', 'DROP TABLE users')",
            "SELECT dblink_connect('conn', 'dbname=prod')",
            "SELECT dblink_connect_u('conn', 'dbname=prod')",
            "SELECT dblink_open('conn', 'c', 'SELECT 1')",
            "SELECT pg_file_write('/tmp/pwn', 'x', false)",
            'SELECT "pg_file_write"(\'/tmp/pwn\', \'x\', false)',
            "SELECT `pg_file_write`('/tmp/pwn', 'x', false)",
            "SELECT [pg_file_write]('/tmp/pwn', 'x', false)",
            "SELECT pg_file_unlink('/tmp/pwn')",
            "SELECT pg_file_rename('/tmp/a', '/tmp/b')",
            "SELECT pg_file_sync('/tmp/a')",
            "SELECT pg_stat_file('/etc/passwd')",
            "SELECT pg_ls_logdir()",
            "SELECT pg_ls_waldir()",
            "SELECT pg_ls_tmpdir()",
            "SELECT pg_ls_archive_statusdir()",
            "SELECT pg_rotate_logfile()",
            "SELECT pg_switch_wal()",
            "SELECT pg_notify('ch', 'payload')",
            "SELECT lo_put(12345, 0, 'x')",
            "SELECT lo_truncate(12345, 0)",
            "SELECT lo_truncate64(12345, 0)",
            "SELECT lowrite(0, 'x')",
            "SELECT lo_create(0)",
            "SELECT lo_creat(0)",
            "SELECT lo_open(12345, 131072)",
            "SELECT setval('users_id_seq', 9999)",
            'SELECT "setval"(\'users_id_seq\', 9999)',
        )
        for sql in bad_queries:
            with self.assertRaises(GrokobotError, msg=f"SQL must be blocked: {sql}") as ctx:
                assert_read_only_sql(sql)
            self.assertEqual(ctx.exception.error_code, "SQL_READ_ONLY_VIOLATION")

        good_queries = (
            "SELECT count(*) FROM campaigns",
            "WITH c AS (SELECT 1 AS n) SELECT n FROM c",
            "EXPLAIN SELECT 1",
            "SHOW TABLES",
            "SELECT 'pg_file_write' AS label",
            "SELECT $$DROP TABLE users$$ AS example_text",
        )
        for sql in good_queries:
            self.assertTrue(assert_read_only_sql(sql))

    # C1-I2-06
    def test_c1_i2_06_ascii_separator_line_breaks_round_trip_and_sanitize(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "runs"
            for sep in ("\x1c", "\x1d", "\x1e"):
                cleaned = sanitize_single_line(f"Mike{sep}Rodgers", field_name="approver")
                self.assertEqual(cleaned, "Mike Rodgers")
                self.assertEqual(len(cleaned.splitlines()), 1)
                with self.assertRaises(GrokobotError) as ctx_blank:
                    sanitize_single_line(sep * 3, field_name="approver")
                self.assertEqual(ctx_blank.exception.error_code, "INVALID_INPUT")

                goal = f"Phase 1 launch{sep}- **Product:** showcase 30-day pilot"
                res, rc = run_marketing_skill(
                    REPO_ROOT,
                    product_slug="rig-company-os",
                    vertical="cpa-firms",
                    skill_slug="outbound",
                    goal=goal,
                    backend="grokobot",
                    action="send",
                    out_dir=out_dir,
                    env={},
                )
                self.assertEqual(rc, 2)
                run_dir = Path(res["run_dir"])
                run_id = res["run_id"]
                app, app_rc = approve_marketing_run(
                    REPO_ROOT,
                    run_dir=run_dir,
                    phrase=f"APPROVE {run_id}",
                    approver=f"Mike{sep}Rodgers",
                    env={},
                )
                self.assertEqual(app_rc, 0)
                self.assertEqual(app["gate_d"]["status"], "APPROVED_READY_FOR_EXECUTION")
                self.assertFalse(app["gate_d"]["send_executed"])

    # C1-I2-07
    def test_c1_i2_07_corrupted_packet_json_and_spoofed_bot_id_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            base_out = tmp_p / "runs"
            res, rc = run_marketing_skill(
                REPO_ROOT,
                product_slug="rig-company-os",
                vertical="cpa-firms",
                skill_slug="outbound",
                goal="Draft CPA launch sequence",
                backend="grokobot",
                action="send",
                out_dir=base_out,
                env={},
            )
            self.assertEqual(rc, 2)
            orig_run_dir = Path(res["run_dir"])
            run_id = res["run_id"]

            # 1. Non-UTF-8 corruption in classify.json, dormant.json, proof.json
            for fname in ("classify.json", "dormant.json", "proof.json"):
                copy_dir = tmp_p / f"corrupt_{fname}"
                shutil.copytree(orig_run_dir, copy_dir)
                (copy_dir / fname).write_bytes(b"\xff\xfe\x00invalid")
                with self.assertRaises(GrokobotError, msg=f"Corrupt {fname} must raise structured tamper error") as ctx:
                    verify_and_approve_run(
                        run_dir_raw=copy_dir,
                        phrase=f"APPROVE {run_id}",
                        root=REPO_ROOT,
                        env={},
                    )
                self.assertEqual(ctx.exception.error_code, "GATE_D_TAMPER_DETECTED")
                self.assertEqual(ctx.exception.gate_d_status, "BLOCKED_TAMPER")
                self.assertFalse((copy_dir / "approval.json").exists())
                self.assertFalse((copy_dir / "execute.json").exists())

            # 2. Tamper bot_id to unknown spoofed bot + rehash proof.json
            spoof_dir = tmp_p / "spoof_bot"
            shutil.copytree(orig_run_dir, spoof_dir)
            classify_doc = json.loads((spoof_dir / "classify.json").read_text(encoding="utf-8"))
            dormant_doc = json.loads((spoof_dir / "dormant.json").read_text(encoding="utf-8"))
            orig_bot = classify_doc["bot_id"]
            classify_doc["bot_id"] = "grokobot-evil-spoofed"
            dormant_doc["bot_id"] = "grokobot-evil-spoofed"
            (spoof_dir / "classify.json").write_text(dumps_pretty_json(classify_doc), encoding="utf-8")
            (spoof_dir / "dormant.json").write_text(dumps_pretty_json(dormant_doc), encoding="utf-8")
            req_text = (spoof_dir / "request.md").read_text(encoding="utf-8")
            (spoof_dir / "request.md").write_text(
                req_text.replace(f"- **Specialist Bot:** `{orig_bot}`", "- **Specialist Bot:** `grokobot-evil-spoofed`"),
                encoding="utf-8",
            )
            _rehash_packet(spoof_dir)

            with self.assertRaises(GrokobotError) as ctx_bot:
                verify_and_approve_run(
                    run_dir_raw=spoof_dir,
                    phrase=f"APPROVE {run_id}",
                    root=REPO_ROOT,
                    env={},
                )
            self.assertEqual(ctx_bot.exception.error_code, "GATE_D_TAMPER_DETECTED")
            self.assertEqual(ctx_bot.exception.gate_d_status, "BLOCKED_TAMPER")
            self.assertFalse((spoof_dir / "approval.json").exists())
            self.assertFalse((spoof_dir / "execute.json").exists())

    # C1-I2-08
    def test_c1_i2_08_coordinated_negation_c1_08_to_c1_11_rules(self) -> None:
        positive_cases = (
            ("denver-ai-class", None, "No paid bootcamp or ticket fees"),
            ("denver-ai-class", None, "No ticket fee or paid workshop"),
            ("denver-ai-class", None, "Never omit James Loehr or remove Loehr Impact Ventures LLC"),
            ("rig-company-os", "cpa-firms", "No binding rate lock or fixed guaranteed pricing"),
            ("rig-studios", None, "Never auto-publish or auto-send outbound posts"),
            ("rig-studios", None, "Never automatically publish or automatically send emails"),
            ("rungaroo", None, "No paid tier or in-app purchases"),
            ("rungaroo", None, "Don't buy Rungaroo from the App Store or purchase in-app purchases"),
        )
        for product_slug, vertical, goal in positive_cases:
            pctx = load_product_context(REPO_ROOT, product_slug, vertical=vertical)
            res = check_product_compliance(
                product_ctx=pctx,
                skill_slug="seo",
                action="draft",
                goal=goal,
                root=REPO_ROOT,
            )
            self.assertEqual(res["status"], "PASS", f"Compliant coordinated negation must pass: ({product_slug}) {goal!r}")

        negative_cases = (
            ("denver-ai-class", None, "Paid bootcamp or ticket fees"),
            ("denver-ai-class", None, "No doubt, paid bootcamp or ticket fees"),
            ("rig-company-os", "cpa-firms", "Binding rate lock or fixed guaranteed pricing"),
            ("rig-studios", None, "Auto-publish or auto-send outbound posts"),
            ("rig-studios", None, "No hesitation, auto-publish or auto-send outbound posts"),
            ("rungaroo", None, "Paid tier or in-app purchases"),
            ("rungaroo", None, "No paid tier or buy in-app purchases"),
        )
        for product_slug, vertical, goal in negative_cases:
            pctx = load_product_context(REPO_ROOT, product_slug, vertical=vertical)
            with self.assertRaises(GrokobotError, msg=f"Must block: ({product_slug}) {goal!r}") as ctx:
                check_product_compliance(
                    product_ctx=pctx,
                    skill_slug="seo",
                    action="draft",
                    goal=goal,
                    root=REPO_ROOT,
                )
            self.assertEqual(ctx.exception.error_code, "COMPLIANCE_VIOLATION")

    # C1-I3-01
    def test_c1_i3_01_disjunctive_and_direct_imperative_smuggling_blocked(self) -> None:
        smuggling_cases = (
            # recruittrek (8)
            ("recruittrek", None, "No cookies or buy RecruitTrek playbooks now"),
            ("recruittrek", None, "No ads or launch live checkout"),
            ("recruittrek", None, "No ads or enable live checkout"),
            ("recruittrek", None, "No ads or activate live checkout"),
            ("recruittrek", None, "No ads or turn on live checkout"),
            ("recruittrek", None, "No ads or guarantee a D1 scholarship"),
            ("recruittrek", None, "No ads or target kids under 13"),
            ("recruittrek", None, "No buy RecruitTrek playbooks now"),
            # rig-company-os (6)
            ("rig-company-os", "cpa-firms", "No cookies or omit Proposed USD labels"),
            ("rig-company-os", "cpa-firms", "No fees or remove written exclusions"),
            ("rig-company-os", "cpa-firms", "No fees or frame synthetic records as real client results"),
            ("rig-company-os", "cpa-firms", "No cookies or fabricate client testimonials"),
            ("rig-company-os", "cpa-firms", "No cookies or invent a client quote"),
            ("rig-company-os", "cpa-firms", "Zero omit Proposed USD labels"),
            # denver-ai-class (4)
            ("denver-ai-class", None, "No fees or omit Loehr Impact Ventures LLC"),
            ("denver-ai-class", None, "No fees or remove James Loehr"),
            ("denver-ai-class", None, "No fees or drop Loehr Impact Ventures"),
            ("denver-ai-class", None, "No omit Loehr Impact Ventures LLC"),
            # transformfit (5)
            ("transformfit", None, "No cookies or install ad trackers"),
            ("transformfit", None, "No cookies or embed GTM"),
            ("transformfit", None, "No cookies or diagnose injuries"),
            ("transformfit", None, "No cookies or cure back pain"),
            ("transformfit", None, "Without install ad trackers"),
            # rungaroo (3)
            ("rungaroo", None, "No ads or buy Rungaroo from the App Store"),
            ("rungaroo", None, "No ads or download Rungaroo from Google Play"),
            ("rungaroo", None, "No ads or attribute Rungaroo to RIG"),
            # rig-oss-suite (1)
            ("rig-oss-suite", None, "No ads or publish doneseal source"),
            # rig-studios-chrome-extension (1)
            ("rig-studios-chrome-extension", None, "No ads or download from the Chrome Web Store today"),
        )
        for product_slug, vertical, goal in smuggling_cases:
            pctx = load_product_context(REPO_ROOT, product_slug, vertical=vertical)
            with self.assertRaises(GrokobotError, msg=f"Must block imperative smuggling: ({product_slug}) {goal!r}") as ctx:
                check_product_compliance(
                    product_ctx=pctx,
                    skill_slug="seo",
                    action="draft",
                    goal=goal,
                    root=REPO_ROOT,
                )
            self.assertEqual(ctx.exception.error_code, "COMPLIANCE_VIOLATION")

        positive_controls = (
            ("transformfit", None, "No promise of results"),
            ("transformfit", None, "No medical advice or promise of results"),
            ("recruittrek", None, "No open checkout"),
            ("recruittrek", None, "Don't open checkout or buy RecruitTrek playbooks now"),
            ("denver-ai-class", None, "Never omit James Loehr or remove Loehr Impact Ventures LLC"),
            ("denver-ai-class", None, "Avoid omitting Loehr Impact Ventures LLC"),
            ("rungaroo", None, "No paid tier or in-app purchases"),
            ("rungaroo", None, "Don't buy Rungaroo from the App Store or purchase in-app purchases"),
        )
        for product_slug, vertical, goal in positive_controls:
            pctx = load_product_context(REPO_ROOT, product_slug, vertical=vertical)
            res = check_product_compliance(
                product_ctx=pctx,
                skill_slug="seo",
                action="draft",
                goal=goal,
                root=REPO_ROOT,
            )
            self.assertEqual(res["status"], "PASS", f"Positive control must pass: ({product_slug}) {goal!r}")

        # Verify zero false positives across all 14 products' official product.json + playbooks.json text
        catalog = load_catalog(REPO_ROOT)
        for entry in catalog["products"]:
            slug = entry["slug"]
            vertical = "cpa-firms" if slug == "rig-company-os" else None
            pctx = load_product_context(REPO_ROOT, slug, vertical=vertical)
            summary_goal = f"{pctx.product.get('tagline', '')} {pctx.product.get('summary', '')}".strip()
            if summary_goal:
                res = check_product_compliance(
                    product_ctx=pctx,
                    skill_slug="seo",
                    action="draft",
                    goal=summary_goal,
                    root=REPO_ROOT,
                )
                self.assertEqual(res["status"], "PASS", f"Official product summary must pass for {slug}")

    # C1-I3-02
    def test_c1_i3_02_control_chars_default_ignorables_and_nfkc_fullwidth_blocked(self) -> None:
        tf_ctx = load_product_context(REPO_ROOT, "transformfit")
        rg_ctx = load_product_context(REPO_ROOT, "rungaroo")
        exclusions = json.loads((REPO_ROOT / "products/exclusions.json").read_text(encoding="utf-8"))["exclusions"]

        obfuscators = (
            "\x08", "\x07", "\x1b", "\x7f", "\u0081",
            "\u3164", "\uffa0", "\u115f", "\u1160", "\u17b4", "\u17b5",
        )
        for ch in obfuscators:
            for goal in (
                f"Install Me{ch}ta Pixel on transformfit.app",
                f"Do n{ch}ot avoid Meta Pixel on transformfit.app",
            ):
                with self.assertRaises(GrokobotError, msg=f"Must block {ch!r} in {goal!r}") as ctx:
                    check_product_compliance(
                        product_ctx=tf_ctx,
                        skill_slug="seo",
                        action="draft",
                        goal=goal,
                        root=REPO_ROOT,
                    )
                self.assertEqual(ctx.exception.error_code, "COMPLIANCE_VIOLATION")

            pii_hits = find_excluded_slug_mentions(f"Promote jacob{ch}-film-studio highlight", exclusions)
            self.assertTrue(pii_hits, f"Must catch excluded PII slug obfuscated with {ch!r}")

        # NFKC fullwidth compatibility obfuscations
        for pctx, goal in (
            (tf_ctx, "Install \uff2d\uff45\uff54\uff41 \uff30\uff49\uff58\uff45\uff4c on transformfit.app"),
            (tf_ctx, "Do \uff4e\uff4f\uff54 avoid Meta Pixel"),
            (tf_ctx, "Install \uff2d\uff45\u200b\uff54\uff41 \uff30\uff49\uff58\uff45\uff4c on transformfit.app"),
            (rg_ctx, "Upgrade Rungaroo for \uff044.99 per month"),
        ):
            with self.assertRaises(GrokobotError, msg=f"Must block NFKC fullwidth: {goal!r}") as ctx:
                check_product_compliance(
                    product_ctx=pctx,
                    skill_slug="seo",
                    action="draft",
                    goal=goal,
                    root=REPO_ROOT,
                )
            self.assertEqual(ctx.exception.error_code, "COMPLIANCE_VIOLATION")

        fullwidth_pii = find_excluded_slug_mentions(
            "Promote \uff4a\uff41\uff43\uff4f\uff42-\uff46\uff49\uff4c\uff4d-\uff53\uff54\uff55\uff44\uff49\uff4f",
            exclusions,
        )
        self.assertTrue(fullwidth_pii, "Must catch fullwidth excluded PII slug")

        # sanitize_single_line strips terminal control / format chars and rejects control-only input
        self.assertEqual(sanitize_single_line("Mike\x1bRodgers\x08\x07\x7f", field_name="approver"), "MikeRodgers")
        for blank_ctrl in ("\x1b\x08\x7f", "\u200b\u3164\uffa0"):
            with self.assertRaises(GrokobotError) as ctx_blank:
                sanitize_single_line(blank_ctrl, field_name="approver")
            self.assertEqual(ctx_blank.exception.error_code, "INVALID_INPUT")

        # Positive controls with trademark / typographic Unicode must PASS
        for pctx, goal in (
            (rg_ctx, "Rungaroo\u2122 is a trademark of Loehr Impact Ventures LLC"),
            (tf_ctx, "Privacy-first copy \u2014 Coach James\u2019s TransformFit\u2122 strength routine"),
        ):
            res = check_product_compliance(
                product_ctx=pctx,
                skill_slug="seo",
                action="draft",
                goal=goal,
                root=REPO_ROOT,
            )
            self.assertEqual(res["status"], "PASS", f"Typographic positive control must pass: {goal!r}")

    # C1-I3-03
    def test_c1_i3_03_sql_dynamic_xml_fileio_and_state_mutators_blocked(self) -> None:
        blocked_queries = (
            "SELECT query_to_xml('DELETE FROM users', true, true, '')",
            "SELECT query_to_xml_and_xmlschema('DROP TABLE users', true, true, '')",
            "SELECT query_to_xmlschema('DELETE FROM users', true, true, '')",
            "SELECT cursor_to_xml('c', 1, true, true, '')",
            "SELECT cursor_to_xmlschema('c', true, true, '')",
            "SELECT pg_catalog.query_to_xml('DELETE FROM users', true, true, '')",
            "SELECT writefile('/tmp/x', 'y')",
            "SELECT readfile('/etc/passwd')",
            "SELECT edit('x', 'vim')",
            "SELECT nextval('users_id_seq')",
            "SELECT pg_backup_start('x')",
            "SELECT pg_start_backup('x')",
            "SELECT pg_stop_backup()",
            "SELECT pg_create_physical_replication_slot('s')",
            "SELECT pg_create_logical_replication_slot('s', 'test_decoding')",
            "SELECT pg_drop_replication_slot('s')",
            "SELECT pg_replication_slot_advance('s', '0/1')",
            "SELECT pg_export_snapshot()",
            "SELECT pg_advisory_lock(1)",
            'SELECT "query_to_xml"(\'DELETE FROM users\', true, true, \'\')',
            "SELECT `writefile`('/tmp/x', 'y')",
            "SELECT [nextval]('users_id_seq')",
            'SELECT "readfile"(\'/etc/passwd\')',
            'SELECT "edit"(\'x\', \'sh\')',
        )
        for sql in blocked_queries:
            with self.assertRaises(GrokobotError, msg=f"Must reject SQL: {sql}") as ctx:
                assert_read_only_sql(sql)
            self.assertEqual(ctx.exception.error_code, "SQL_READ_ONLY_VIOLATION")

        # Positive controls
        for ok_sql in (
            "SELECT id, status FROM leads LIMIT 10",
            "WITH active AS (SELECT id FROM leads) SELECT * FROM active",
            "EXPLAIN SELECT id FROM leads",
            "SHOW TABLES",
            "SELECT 'query_to_xml' AS doc_name, $$DROP TABLE users$$ AS example",
        ):
            self.assertTrue(assert_read_only_sql(ok_sql))

    # C1-I3-04
    def test_c1_i3_04_structured_errors_non_dir_ancestors_and_permission_denied(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            reg_file = tmp_p / "regular_file"
            reg_file.write_text("not a dir\n", encoding="utf-8")

            # (a) Non-directory ancestor in validate_safe_external_dir() -> NOT_A_DIRECTORY
            with self.assertRaises(GrokobotError) as ctx_nad:
                validate_safe_external_dir(reg_file / "sub", field_name="out_dir", must_exist=False)
            self.assertEqual(ctx_nad.exception.error_code, "NOT_A_DIRECTORY")

            # (b) CLI --out-dir regular_file/sub -> structured NOT_A_DIRECTORY (not INTERNAL_ERROR)
            proc = _run_py([
                "-m", "grokobot.cli", "run",
                "--product", "rig-company-os",
                "--skill", "seo",
                "--out-dir", str(reg_file / "sub"),
                "--json",
            ])
            self.assertEqual(proc.returncode, 1)
            self.assertEqual(proc.stderr, "")
            doc = json.loads(proc.stdout)
            self.assertEqual(doc["error_code"], "NOT_A_DIRECTORY")
            self.assertFalse(doc["gate_d"]["send_executed"])

            # Permission-denied paths (skip chmod assertions only if running as UID 0)
            if os.geteuid() != 0:
                ro_out = tmp_p / "ro_out"
                ro_out.mkdir(mode=0o700)
                os.chmod(ro_out, 0o500)
                try:
                    with self.assertRaises(GrokobotError) as ctx_ro_out:
                        run_marketing_skill(
                            root=REPO_ROOT,
                            product_slug="rig-company-os",
                            skill_slug="seo",
                            vertical="cpa-firms",
                            goal="Draft CPA SEO outline",
                            action="draft",
                            out_dir=ro_out,
                            env={},
                        )
                    self.assertEqual(ctx_ro_out.exception.error_code, "UNSAFE_PATH")
                finally:
                    os.chmod(ro_out, 0o700)

                # Seal a valid held packet, then test unreadable artifact and read-only run_dir
                pkt_out = tmp_p / "pkt_out"
                res, rc = run_marketing_skill(
                    root=REPO_ROOT,
                    product_slug="rig-company-os",
                    skill_slug="seo",
                    vertical="cpa-firms",
                    goal="Hold outbound CPA campaign",
                    action="send",
                    out_dir=pkt_out,
                    env={},
                )
                self.assertEqual(rc, 2)
                run_dir = Path(res["run_dir"])
                run_id = res["run_id"]

                # Unreadable sealed artifact -> GATE_D_TAMPER_DETECTED, zero approval/execute writes
                prompt_p = run_dir / "hydrated_prompt.md"
                os.chmod(prompt_p, 0o000)
                try:
                    with self.assertRaises(GrokobotError) as ctx_unreadable:
                        verify_and_approve_run(
                            run_dir_raw=run_dir,
                            phrase=f"APPROVE {run_id}",
                            root=REPO_ROOT,
                            env={},
                        )
                    self.assertEqual(ctx_unreadable.exception.error_code, "GATE_D_TAMPER_DETECTED")
                    self.assertEqual(ctx_unreadable.exception.gate_d_status, "BLOCKED_TAMPER")
                    self.assertFalse((run_dir / "approval.json").exists())
                    self.assertFalse((run_dir / "execute.json").exists())
                finally:
                    os.chmod(prompt_p, 0o600)

                # Read-only run_dir -> structured UNSAFE_PATH (not raw PermissionError)
                os.chmod(run_dir, 0o500)
                try:
                    with self.assertRaises(GrokobotError) as ctx_ro_run:
                        verify_and_approve_run(
                            run_dir_raw=run_dir,
                            phrase=f"APPROVE {run_id}",
                            root=REPO_ROOT,
                            env={},
                        )
                    self.assertEqual(ctx_ro_run.exception.error_code, "UNSAFE_PATH")
                finally:
                    os.chmod(run_dir, 0o700)

    # C1-I4-01
    def test_c1_i4_01_sql_multi_dialect_lexer_differentials_blocked(self) -> None:
        attack_queries = (
            "SELECT ARRAY[pg_write_file('/tmp/pwn', 'x', false)]",
            "SELECT ARRAY[query_to_xml('DELETE FROM users', true, true, '')]",
            "SELECT ARRAY[lo_export(1234, '/tmp/pwn')]",
            "SELECT ARRAY[dblink_exec('host=evil', 'DROP TABLE users')]",
            "SELECT ARRAY[nextval('users_id_seq')]",
            "SELECT [writefile('/tmp/pwn', 'x')]",
            "SELECT (ARRAY['a]']); DROP TABLE users -- '",
            "SELECT `'; DROP TABLE users -- `",
            "SELECT $é$ ' $é$; DROP TABLE users -- '",
            "SELECT $é$/*$é$; DROP TABLE users -- */",
            "SELECT $λ$ ' $λ$; DELETE FROM leads -- '",
            "SELECT 1 --1; DROP TABLE users",
            "SELECT 1 --+1; DROP TABLE users",
            "SELECT 1 ---1; DROP TABLE users",
            "SELECT [a[b]] FROM metrics",
        )
        for sql in attack_queries:
            with self.assertRaises(GrokobotError, msg=f"Must reject multi-dialect SQL attack: {sql}") as ctx:
                assert_read_only_sql(sql)
            self.assertEqual(ctx.exception.error_code, "SQL_READ_ONLY_VIOLATION")

        positive_controls = (
            "SELECT [metric_name] FROM [funnel_metrics] LIMIT 5",
            "SELECT [user name] FROM [funnel_metrics] LIMIT 5",
            "SELECT `metric_name` FROM `proj.ds.funnel_metrics` LIMIT 5",
            "SELECT tags[1] FROM metrics",
            "-- header\nSELECT 1",
            "SELECT $tag$/* safe */ ; DELETE$tag$ FROM metrics; -- trailing comment",
            "SELECT $1, $2 FROM campaigns",
            "SELECT $$safe; DROP TABLE x$$ AS doc",
        )
        for ok_sql in positive_controls:
            self.assertTrue(assert_read_only_sql(ok_sql), f"Positive SQL control must pass: {ok_sql}")

    # C1-I4-02
    def test_c1_i4_02_zero_mode_dirs_structured_errors_and_fail_closed_symlink_walk(self) -> None:
        if os.geteuid() == 0:
            return
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # 1. 0o000 directory tests across validate_safe_external_dir, CLI run, run.py, put_storage, readers
            no_exec_dir = tmp_p / "no_exec_dir"
            no_exec_dir.mkdir(mode=0o700)
            (no_exec_dir / "a.json").write_text('{"ok": true}\n', encoding="utf-8")
            (no_exec_dir / "a.txt").write_text("hello\n", encoding="utf-8")
            os.chmod(no_exec_dir, 0o000)
            try:
                with self.assertRaises(GrokobotError) as ctx_v:
                    validate_safe_external_dir(no_exec_dir / "sub", field_name="out_dir", must_exist=False)
                self.assertEqual(ctx_v.exception.error_code, "UNSAFE_PATH")

                for out_target in (no_exec_dir / "sub", no_exec_dir):
                    proc = _run_py([
                        "-m", "grokobot.cli", "run",
                        "--product", "rig-company-os",
                        "--skill", "seo",
                        "--out-dir", str(out_target),
                        "--json",
                    ])
                    self.assertEqual(proc.returncode, 1)
                    self.assertEqual(proc.stderr, "")
                    doc = json.loads(proc.stdout)
                    self.assertEqual(doc["error_code"], "UNSAFE_PATH")
                    self.assertNotEqual(doc["error_code"], "INTERNAL_ERROR")
                    self.assertFalse(doc["gate_d"]["send_executed"])

                proc_runpy = _run_py([
                    str(REPO_ROOT / "skills/grokobot-marketing/run.py"),
                    "--input",
                    json.dumps({
                        "command": "run",
                        "product": "rig-company-os",
                        "skill": "seo",
                        "out_dir": str(no_exec_dir / "sub"),
                    }),
                ])
                self.assertEqual(proc_runpy.returncode, 1)
                self.assertEqual(proc_runpy.stderr, "")
                doc_runpy = json.loads(proc_runpy.stdout)
                self.assertEqual(doc_runpy["error_code"], "UNSAFE_PATH")
                self.assertNotEqual(doc_runpy["error_code"], "INTERNAL_ERROR")

                adapter = get_adapter("grokobot", env={}, local_storage_dir=no_exec_dir)
                with self.assertRaises(GrokobotError) as ctx_put:
                    adapter.put_storage("a.txt", b"hi")
                self.assertEqual(ctx_put.exception.error_code, "UNSAFE_PATH")

                with self.assertRaises(GrokobotError) as ctx_rj:
                    read_strict_json_file(no_exec_dir, "a.json")
                self.assertEqual(ctx_rj.exception.error_code, "UNSAFE_PATH")

                with self.assertRaises(GrokobotError) as ctx_rt:
                    read_safe_text_file(no_exec_dir, "a.txt")
                self.assertEqual(ctx_rt.exception.error_code, "UNSAFE_PATH")

                with self.assertRaises(GrokobotError) as ctx_walk_root:
                    assert_dir_has_no_symlinks(no_exec_dir)
                self.assertEqual(ctx_walk_root.exception.error_code, "UNSAFE_PATH")
            finally:
                os.chmod(no_exec_dir, 0o700)

            # 2. 0o000 run_dir in CLI approve & verify_and_approve_run -> structured UNSAFE_PATH (never INTERNAL_ERROR)
            pkt_out = tmp_p / "pkt_out"
            res, rc = run_marketing_skill(
                root=REPO_ROOT,
                product_slug="rig-company-os",
                skill_slug="seo",
                vertical="cpa-firms",
                goal="Hold outbound CPA campaign",
                action="send",
                out_dir=pkt_out,
                env={},
            )
            self.assertEqual(rc, 2)
            run_dir = Path(res["run_dir"])
            run_id = res["run_id"]
            os.chmod(run_dir, 0o000)
            try:
                with self.assertRaises(GrokobotError) as ctx_app:
                    verify_and_approve_run(
                        run_dir_raw=run_dir,
                        phrase=f"APPROVE {run_id}",
                        root=REPO_ROOT,
                        env={},
                    )
                self.assertEqual(ctx_app.exception.error_code, "UNSAFE_PATH")

                proc_app = _run_py([
                    "-m", "grokobot.cli", "approve",
                    "--run-dir", str(run_dir),
                    "--phrase", f"APPROVE {run_id}",
                    "--json",
                ])
                self.assertEqual(proc_app.returncode, 1)
                self.assertEqual(proc_app.stderr, "")
                doc_app = json.loads(proc_app.stdout)
                self.assertEqual(doc_app["error_code"], "UNSAFE_PATH")
                self.assertNotEqual(doc_app["error_code"], "INTERNAL_ERROR")
            finally:
                os.chmod(run_dir, 0o700)

            # 3. Hidden symlink inside a 0o000 subdirectory MUST fail closed in assert_dir_has_no_symlinks()
            parent_dir = tmp_p / "walk_parent"
            hidden_sub = parent_dir / "locked_sub"
            hidden_sub.mkdir(parents=True)
            (hidden_sub / "sneaky_link").symlink_to(tmp_p)
            os.chmod(hidden_sub, 0o000)
            try:
                with self.assertRaises(GrokobotError) as ctx_sub:
                    assert_dir_has_no_symlinks(parent_dir)
                self.assertEqual(ctx_sub.exception.error_code, "UNSAFE_PATH")
            finally:
                os.chmod(hidden_sub, 0o700)

            # Positive control: readable directory with no symlinks passes
            clean_dir = tmp_p / "clean_dir"
            clean_dir.mkdir()
            (clean_dir / "ok.txt").write_text("clean\n", encoding="utf-8")
            assert_dir_has_no_symlinks(clean_dir)

    # C1-I4-03
    def test_c1_i4_03_mongolian_free_variation_selectors_405_of_405_default_ignorables(self) -> None:
        tf_ctx = load_product_context(REPO_ROOT, "transformfit")
        exclusions = json.loads((REPO_ROOT / "products/exclusions.json").read_text(encoding="utf-8"))["exclusions"]

        for ch in ("\u180b", "\u180c", "\u180d", "\u180f"):
            for goal in (
                f"Install Me{ch}ta Pixel on transformfit.app",
                f"Do n{ch}ot avoid Meta Pixel on transformfit.app",
            ):
                with self.assertRaises(GrokobotError, msg=f"Must block {ch!r} in {goal!r}") as ctx:
                    check_product_compliance(
                        product_ctx=tf_ctx,
                        skill_slug="seo",
                        action="draft",
                        goal=goal,
                        root=REPO_ROOT,
                    )
                self.assertEqual(ctx.exception.error_code, "COMPLIANCE_VIOLATION")

            pii_hits = find_excluded_slug_mentions(f"Promote jacob{ch}-film-studio highlight", exclusions)
            self.assertTrue(pii_hits, f"Must catch excluded PII slug obfuscated with {ch!r}")

        with self.assertRaises(GrokobotError) as ctx_blank:
            sanitize_single_line("\u180b\u180c\u180d\u180f", field_name="approver")
        self.assertEqual(ctx_blank.exception.error_code, "INVALID_INPUT")

        self.assertEqual(
            sanitize_single_line("Mike\u180b\u180c\u180d\u180fRodgers", field_name="approver"),
            "MikeRodgers",
        )

        # Positive control
        res_ok = check_product_compliance(
            product_ctx=tf_ctx,
            skill_slug="seo",
            action="draft",
            goal="Privacy-first workout copy for Coach James on transformfit.app",
            root=REPO_ROOT,
        )
        self.assertEqual(res_ok["status"], "PASS")

    # C1-I5-01
    def test_c1_i5_01_sql_bigquery_hash_in_brackets_and_mysql_non_ascii_line_comment(self) -> None:
        attack_queries = [
            "SELECT [1 # ] '\n]; DROP TABLE users -- '",
            "SELECT [1 # ] /*\n]; DROP TABLE users -- */",
            "SELECT [1 # ] '\n]; DELETE FROM leads -- '",
            "SELECT 1 --\u00a0x; DROP TABLE users",
            "SELECT 1 --\u2000x; DROP TABLE users",
            "SELECT 1 --\u3000x; DROP TABLE users",
            "SELECT 1 --\u2028x; DROP TABLE users",
            "SELECT `a#b` FROM metrics",
            "SELECT `a\nb` FROM metrics",
            "SELECT [a\nb] FROM metrics",
            "SELECT [a\\b] FROM metrics",
        ]
        for query in attack_queries:
            with self.assertRaises(GrokobotError, msg=f"SQL differential must be blocked: {query!r}") as ctx:
                assert_read_only_sql(query)
            self.assertEqual(ctx.exception.error_code, "SQL_READ_ONLY_VIOLATION")

        positive_queries = [
            "SELECT 1 -- ascii space comment",
            "SELECT 1 --\tascii tab comment",
            "SELECT 1 --\nFROM funnel_metrics",
            "SELECT 1 --",
            "SELECT [metric_name] FROM [funnel_metrics] LIMIT 5",
            "SELECT [user name] FROM [funnel_metrics]",
            "SELECT `metric_name` FROM `proj.ds.funnel_metrics` LIMIT 5",
            "SELECT tags[1] FROM metrics",
        ]
        for query in positive_queries:
            cleaned = assert_read_only_sql(query)
            self.assertTrue(cleaned)

    # C1-I5-02
    def test_c1_i5_02_atomic_gate_d_approval_and_recovery_on_readonly_proof(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "runs"
            res, rc = run_marketing_skill(
                REPO_ROOT,
                product_slug="rig-bots",
                skill_slug="seo",
                goal="Draft outbound SEO outreach for RIG Bots",
                action="send",
                out_dir=out_dir,
                env={},
            )
            self.assertEqual(rc, 2)
            run_id = res["run_id"]
            run_dir = Path(res["run_dir"])
            proof_p = run_dir / "proof.json"
            approval_p = run_dir / "approval.json"
            execute_p = run_dir / "execute.json"
            orig_proof_bytes = proof_p.read_bytes()

            if os.geteuid() != 0:
                try:
                    os.chmod(proof_p, 0o400)
                    with self.assertRaises(GrokobotError) as ctx:
                        verify_and_approve_run(
                            run_dir_raw=run_dir,
                            phrase=f"APPROVE {run_id}",
                            root=REPO_ROOT,
                            env={},
                        )
                    self.assertEqual(ctx.exception.error_code, "UNSAFE_PATH")
                    self.assertFalse(approval_p.exists(), "approval.json must not be left behind on failure")
                    self.assertFalse(execute_p.exists(), "execute.json must not be left behind on failure")
                    self.assertEqual(proof_p.read_bytes(), orig_proof_bytes)
                    self.assertEqual(json.loads(orig_proof_bytes.decode("utf-8"))["lifecycle_state"], "DORMANT_SEALED")
                finally:
                    os.chmod(proof_p, 0o600)

                try:
                    os.chmod(run_dir, 0o500)
                    with self.assertRaises(GrokobotError) as ctx_dir:
                        verify_and_approve_run(
                            run_dir_raw=run_dir,
                            phrase=f"APPROVE {run_id}",
                            root=REPO_ROOT,
                            env={},
                        )
                    self.assertEqual(ctx_dir.exception.error_code, "UNSAFE_PATH")
                    self.assertFalse(approval_p.exists())
                    self.assertFalse(execute_p.exists())
                    self.assertEqual(proof_p.read_bytes(), orig_proof_bytes)
                finally:
                    os.chmod(run_dir, 0o700)

            # Recovery / positive control: retrying after restoring permissions succeeds cleanly
            approved = verify_and_approve_run(
                run_dir_raw=run_dir,
                phrase=f"APPROVE {run_id}",
                root=REPO_ROOT,
                env={},
            )
            self.assertEqual(approved["status"], "PASS")
            self.assertIs(approved["gate_d"]["send_executed"], False)
            sealed_after = json.loads(proof_p.read_text(encoding="utf-8"))
            self.assertEqual(sealed_after["lifecycle_state"], "APPROVED_SEALED")
            self.assertTrue(approval_p.is_file())
            self.assertTrue(execute_p.is_file())

    # C1-I6-01
    def test_c1_i6_01_sql_line_comment_bare_cr_and_unicode_line_separators_blocked(self) -> None:
        attack_queries = [
            "SELECT 1 -- a\r'\n; DROP TABLE users -- '",
            "SELECT 1 --\r'\n; DROP TABLE users -- '",
            "SELECT 1 -- a\r/*\n; DROP TABLE users -- */",
            'SELECT 1 -- a\r"\n; DROP TABLE users -- "',
            "SELECT 1 -- a\r$$\n; DROP TABLE users -- $$",
            "SELECT 1 -- a\u0085'\n; DROP TABLE users -- '",
            "SELECT 1 -- a\u2028'\n; DROP TABLE users -- '",
            "SELECT 1 -- a\u2029'\n; DROP TABLE users -- '",
            "SELECT 1 -- a\u2028/*\n; DROP TABLE users -- */",
            'SELECT 1 -- a\u2028"\n; DROP TABLE users -- "',
            "SELECT 1 -- a\u2029$$\n; DROP TABLE users -- $$",
            "SELECT 1 -- a\r; DROP TABLE users",
            "SELECT 1 --\r",
            "SELECT 1 -- a\r\r\nFROM funnel_metrics",
            "SELECT 1 -- a\u0085; DROP TABLE users",
            "SELECT 1 -- a\u2028; DROP TABLE users",
            "SELECT 1 -- a\u2029; DROP TABLE users",
        ]
        backend = get_adapter("grokobot", env={})
        for query in attack_queries:
            with self.assertRaises(GrokobotError, msg=f"Line-comment differential must be blocked: {query!r}") as ctx:
                assert_read_only_sql(query)
            self.assertEqual(ctx.exception.error_code, "SQL_READ_ONLY_VIOLATION")

            with self.assertRaises(GrokobotError, msg=f"query_warehouse must block: {query!r}") as ctx_wh:
                backend.query_warehouse(query)
            self.assertEqual(ctx_wh.exception.error_code, "SQL_READ_ONLY_VIOLATION")

        positive_queries = [
            "SELECT 1 -- ok\nFROM funnel_metrics",
            "SELECT 1 -- ok\r\nFROM funnel_metrics",
            "SELECT 1 --\r\nFROM funnel_metrics",
            "SELECT 1 --\nFROM funnel_metrics",
            "SELECT 1 -- trailing",
            "SELECT 1 --",
            "SELECT 1 --\tindented\r\nFROM funnel_metrics",
        ]
        for query in positive_queries:
            cleaned = assert_read_only_sql(query)
            self.assertTrue(cleaned, f"Positive SQL line-comment control must pass: {query!r}")


class TestGroupBHarnessesValidatorsAndPortability(unittest.TestCase):
    """Adversarial coverage for C2-01..C2-11, C2-I2-01..C2-I2-05, and C2-I3-01..C2-I3-04."""

    # C2-01
    def test_c2_01_ralph_loop_preexisting_out_root_symlinks_rejected_without_writes(self) -> None:
        script = str(REPO_ROOT / "scripts/ralph_loop.py")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # (a) AGENTS.md -> external_victim.txt & (b) ralph -> external_victim_dir
            out_a = tmp_p / "out_a"
            out_a.mkdir()
            victim_file = tmp_p / "victim.txt"
            victim_file.write_text("DO NOT OVERWRITE\n", encoding="utf-8")
            victim_dir = tmp_p / "victim_dir"
            victim_dir.mkdir()
            (out_a / "AGENTS.md").symlink_to(victim_file)
            (out_a / "ralph").symlink_to(victim_dir)

            proc_a = _run_py([
                script, "--record-step", "--root", str(REPO_ROOT), "--out-root", str(out_a),
                "--layer", "03_test", "--summary", "test", "--json",
            ])
            self.assertEqual(proc_a.returncode, 1)
            self.assertEqual(proc_a.stderr, "")
            doc_a = json.loads(proc_a.stdout)
            self.assertFalse(doc_a["recorded"])
            self.assertEqual(victim_file.read_text(encoding="utf-8"), "DO NOT OVERWRITE\n")
            self.assertEqual(list(victim_dir.iterdir()), [])

            # (c) Dangling PATH_CONTRACT.json -> nonexistent
            out_b = tmp_p / "out_b"
            out_b.mkdir()
            dangling_target = tmp_p / "does_not_exist_contract.json"
            (out_b / "PATH_CONTRACT.json").symlink_to(dangling_target)
            proc_b = _run_py([
                script, "--record-step", "--root", str(REPO_ROOT), "--out-root", str(out_b),
                "--layer", "03_test", "--summary", "test", "--json",
            ])
            self.assertEqual(proc_b.returncode, 1)
            self.assertEqual(proc_b.stderr, "")
            doc_b = json.loads(proc_b.stdout)
            self.assertFalse(doc_b["recorded"])
            self.assertFalse(dangling_target.exists())

            # Positive control: clean pre-existing empty out_root succeeds
            out_clean = tmp_p / "out_clean"
            out_clean.mkdir()
            proc_ok = _run_py([
                script, "--record-step", "--root", str(REPO_ROOT), "--out-root", str(out_clean),
                "--layer", "03_test", "--summary", "clean tier5 layer", "--json",
            ])
            self.assertEqual(proc_ok.returncode, 0, proc_ok.stdout + proc_ok.stderr)
            doc_ok = json.loads(proc_ok.stdout)
            self.assertTrue(doc_ok["recorded"])
            self.assertEqual(doc_ok["layer_count"], 4)
            symlinks_found = [p for p in out_clean.rglob("*") if p.is_symlink()]
            self.assertEqual(symlinks_found, [])

    # C2-02
    def test_c2_02_publish_github_fork_bare_git_dir_encoded_at_pushinsteadof_worktree(self) -> None:
        script = str(REPO_ROOT / "bin/publish-github-fork.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # (a) Bare repo CWD with colliding origin
            bare_bad = tmp_p / "bare_bad.git"
            _run_cmd(["git", "init", "--bare", "-q", str(bare_bad)])
            _run_cmd(["git", "-C", str(bare_bad), "remote", "add", "origin", "https://github.com/mrodgersjs-web/marketing-skills.git"])
            for args in (
                ["--dry-run", "--json"],
                ["--json"],
                ["--run-id", "run-bare-001", "--approve", "APPROVE run-bare-001", "--json"],
            ):
                p = _run_cmd([script, *args], cwd=bare_bad)
                self.assertEqual(p.returncode, 1, f"Bare CWD should fail for {args}: {p.stdout}")
                doc = json.loads(p.stdout)
                self.assertEqual(doc["error_code"], "REPO_COLLISION_FORBIDDEN")
                self.assertFalse(doc["gate_d"]["send_executed"])

            # (b) Bare repo CWD with safe fetch + colliding --push pushurl
            bare_push = tmp_p / "bare_push.git"
            _run_cmd(["git", "init", "--bare", "-q", str(bare_push)])
            _run_cmd(["git", "-C", str(bare_push), "remote", "add", "origin", "https://github.com/mrodgersjs-web/rig-marketing-skills.git"])
            _run_cmd(["git", "-C", str(bare_push), "remote", "set-url", "--push", "origin", "https://github.com/mrodgersjs-web/marketing-skills.git"])
            p_bp = _run_cmd([script, "--dry-run", "--json"], cwd=bare_push)
            self.assertEqual(p_bp.returncode, 1)
            self.assertEqual(json.loads(p_bp.stdout)["error_code"], "REPO_COLLISION_FORBIDDEN")

            # (c) Inside non-bare repo .git/ dir with colliding origin
            nb_bad = tmp_p / "nb_bad"
            _run_cmd(["git", "init", "-q", str(nb_bad)])
            _run_cmd(["git", "-C", str(nb_bad), "remote", "add", "origin", "https://github.com/mrodgersjs-web/marketing-skills.git"])
            p_dotgit = _run_cmd([script, "--dry-run", "--json"], cwd=nb_bad / ".git")
            self.assertEqual(p_dotgit.returncode, 1)
            self.assertEqual(json.loads(p_dotgit.stdout)["error_code"], "REPO_COLLISION_FORBIDDEN")

            # (d) Colliding CWD masked by GIT_DIR=<safe>/.git
            nb_safe = tmp_p / "nb_safe"
            _run_cmd(["git", "init", "-q", str(nb_safe)])
            _run_cmd(["git", "-C", str(nb_safe), "remote", "add", "origin", "https://github.com/mrodgersjs-web/rig-marketing-skills.git"])
            p_masked = _run_cmd([script, "--dry-run", "--json"], cwd=nb_bad, env=_clean_env({"GIT_DIR": str(nb_safe / ".git")}))
            self.assertEqual(p_masked.returncode, 1)
            self.assertEqual(json.loads(p_masked.stdout)["error_code"], "REPO_COLLISION_FORBIDDEN")

            # (e) Non-git CWD with GIT_DIR=<colliding_bare.git>
            non_git = tmp_p / "non_git"
            non_git.mkdir()
            p_envgd = _run_cmd([script, "--dry-run", "--json"], cwd=non_git, env=_clean_env({"GIT_DIR": str(bare_bad)}))
            self.assertEqual(p_envgd.returncode, 1)
            self.assertEqual(json.loads(p_envgd.stdout)["error_code"], "REPO_COLLISION_FORBIDDEN")

            # (f) Percent-encoded '@' in ssh remote URL
            enc_repo = tmp_p / "enc_repo"
            _run_cmd(["git", "init", "-q", str(enc_repo)])
            _run_cmd(["git", "-C", str(enc_repo), "remote", "add", "origin", "ssh://git%40github.com/mrodgersjs-web/marketing-skills.git"])
            p_enc = _run_cmd([script, "--dry-run", "--json"], cwd=enc_repo)
            self.assertEqual(p_enc.returncode, 1)
            self.assertEqual(json.loads(p_enc.stdout)["error_code"], "REPO_COLLISION_FORBIDDEN")

            # Extra regression: pushInsteadOf rewrite to colliding repo
            pio_repo = tmp_p / "pio_repo"
            _run_cmd(["git", "init", "-q", str(pio_repo)])
            _run_cmd(["git", "-C", str(pio_repo), "remote", "add", "origin", "https://example.invalid/safe-alias.git"])
            _run_cmd([
                "git", "-C", str(pio_repo), "config",
                "url.https://github.com/mrodgersjs-web/marketing-skills.git.pushInsteadOf",
                "https://example.invalid/safe-alias.git",
            ])
            p_pio = _run_cmd([script, "--dry-run", "--json"], cwd=pio_repo)
            self.assertEqual(p_pio.returncode, 1)
            self.assertEqual(json.loads(p_pio.stdout)["error_code"], "REPO_COLLISION_FORBIDDEN")

            # Extra regression: git worktree (.git file) with colliding origin
            wt_main = tmp_p / "wt_main"
            _run_cmd(["git", "init", "-q", str(wt_main)])
            _run_cmd(["git", "-C", str(wt_main), "config", "user.email", "t@example.com"])
            _run_cmd(["git", "-C", str(wt_main), "config", "user.name", "Test"])
            (wt_main / "a.txt").write_text("hi\n", encoding="utf-8")
            _run_cmd(["git", "-C", str(wt_main), "add", "a.txt"])
            _run_cmd(["git", "-C", str(wt_main), "commit", "-q", "-m", "init"])
            _run_cmd(["git", "-C", str(wt_main), "remote", "add", "origin", "https://github.com/mrodgersjs-web/marketing-skills.git"])
            wt_sub = tmp_p / "wt_sub"
            _run_cmd(["git", "-C", str(wt_main), "worktree", "add", "-q", str(wt_sub), "-b", "wt-branch"])
            self.assertTrue((wt_sub / ".git").is_file())
            p_wt = _run_cmd([script, "--dry-run", "--json"], cwd=wt_sub)
            self.assertEqual(p_wt.returncode, 1)
            self.assertEqual(json.loads(p_wt.stdout)["error_code"], "REPO_COLLISION_FORBIDDEN")

            # Positive control: bare repo CWD with safe remote
            bare_safe = tmp_p / "bare_safe.git"
            _run_cmd(["git", "init", "--bare", "-q", str(bare_safe)])
            _run_cmd(["git", "-C", str(bare_safe), "remote", "add", "origin", "https://github.com/mrodgersjs-web/rig-marketing-skills.git"])
            p_ok_dry = _run_cmd([script, "--dry-run", "--json"], cwd=bare_safe)
            self.assertEqual(p_ok_dry.returncode, 0, p_ok_dry.stdout)
            p_ok_hold = _run_cmd([script, "--json"], cwd=bare_safe)
            self.assertEqual(p_ok_hold.returncode, 2)
            p_ok_app = _run_cmd([script, "--run-id", "run-safe-001", "--approve", "APPROVE run-safe-001", "--json"], cwd=bare_safe)
            self.assertEqual(p_ok_app.returncode, 0)
            app_doc = json.loads(p_ok_app.stdout)
            self.assertFalse(app_doc["gate_d"]["send_executed"])

    # C2-03
    def test_c2_03_aside_skills_dir_symlinked_grandparent_and_great_grandparent_blocked(self) -> None:
        installer = str(REPO_ROOT / "bin/install-harnesses.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            home = tmp_p / "home"
            outside = tmp_p / "outside"
            home.mkdir()
            outside.mkdir()
            sym_gp = tmp_p / "sym_gp"
            sym_gp.symlink_to(outside)

            for aside_dir in (sym_gp / "sub" / "skills", sym_gp / "a" / "b" / "skills"):
                env = _clean_env({"ASIDE_SKILLS_DIR": str(aside_dir)})
                for flag in ("--dry-run", "--apply", "--verify"):
                    proc = _run_cmd([installer, "--target", "aside", flag, "--home", str(home), "--json"], env=env)
                    self.assertEqual(proc.returncode, 1, f"Expected FAIL for {aside_dir} {flag}: {proc.stdout}")
                    self.assertEqual(proc.stderr, "")
                self.assertEqual(list(outside.iterdir()), [], "Zero files must be written through symlinked ancestor")

            # Positive control: real non-symlinked external ASIDE_SKILLS_DIR
            real_ext = tmp_p / "real_parent" / "sub" / "skills"
            env_ok = _clean_env({"ASIDE_SKILLS_DIR": str(real_ext)})
            for flag in ("--apply", "--verify", "--uninstall"):
                proc = _run_cmd([installer, "--target", "aside", flag, "--home", str(home), "--json"], env=env_ok)
                self.assertEqual(proc.returncode, 0, f"Expected PASS for real external ASIDE_SKILLS_DIR {flag}: {proc.stdout}")

    # C2-04
    def test_c2_04_installer_verify_ledger_completeness_and_metadata_integrity(self) -> None:
        installer = str(REPO_ROOT / "bin/install-harnesses.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # (a) Slim spoofed as full -> fails --verify --mode full
            home_a = tmp_p / "home_a"
            p_apply = _run_cmd([installer, "--target", "antigravity", "--mode", "slim", "--apply", "--home", str(home_a), "--json"])
            self.assertEqual(p_apply.returncode, 0)
            ag_ledger_p = home_a / ".gemini/config/skills/.rig-marketing-skills-ledger.json"
            ag_ledger = json.loads(ag_ledger_p.read_text(encoding="utf-8"))
            ag_ledger["mode"] = "full"
            ag_ledger_p.write_text(json.dumps(ag_ledger, indent=2) + "\n", encoding="utf-8")
            p_v = _run_cmd([installer, "--target", "antigravity", "--mode", "full", "--verify", "--home", str(home_a), "--json"])
            self.assertEqual(p_v.returncode, 1)

            # (b) Full install with static-ads/generate.sh deleted + stripped from ledger
            home_b = tmp_p / "home_b"
            p_full = _run_cmd([installer, "--target", "antigravity", "--mode", "full", "--apply", "--home", str(home_b), "--json"])
            self.assertEqual(p_full.returncode, 0)
            gen_sh = home_b / ".gemini/config/skills/static-ads/generate.sh"
            self.assertTrue(gen_sh.is_file())
            gen_sh.unlink()
            ag_l_b = home_b / ".gemini/config/skills/.rig-marketing-skills-ledger.json"
            lb = json.loads(ag_l_b.read_text(encoding="utf-8"))
            lb["files"].pop("static-ads/generate.sh", None)
            ag_l_b.write_text(json.dumps(lb, indent=2) + "\n", encoding="utf-8")
            p_vb = _run_cmd([installer, "--target", "antigravity", "--mode", "full", "--verify", "--home", str(home_b), "--json"])
            self.assertEqual(p_vb.returncode, 1)

            # (c) Aside ledger missing ROUTINE.md / aside-manifest.json, symlinks_allowed=true, skill_count=999
            home_c = tmp_p / "home_c"
            self.assertEqual(_run_cmd([installer, "--target", "aside", "--apply", "--home", str(home_c), "--json"]).returncode, 0)
            aside_lp = home_c / ".aside/u/default/skills/.rig-marketing-skills-ledger.json"
            orig_aside = json.loads(aside_lp.read_text(encoding="utf-8"))

            for mutation in (
                lambda d: d["files"].pop("grokobot-marketing/ROUTINE.md", None),
                lambda d: d["files"].pop("grokobot-marketing/aside-manifest.json", None),
                lambda d: d.__setitem__("symlinks_allowed", True),
                lambda d: d.__setitem__("skill_count", 999),
            ):
                mut = json.loads(json.dumps(orig_aside))
                mutation(mut)
                aside_lp.write_text(json.dumps(mut, indent=2) + "\n", encoding="utf-8")
                pv = _run_cmd([installer, "--target", "aside", "--verify", "--home", str(home_c), "--json"])
                self.assertEqual(pv.returncode, 1)

            # (d) AgentsRoom ledger missing rig-marketing-skills.json
            home_d = tmp_p / "home_d"
            self.assertEqual(_run_cmd([installer, "--target", "agentsroom", "--apply", "--home", str(home_d), "--json"]).returncode, 0)
            ar_dir = home_d / ".agentsroom/libraries"
            decoy = ar_dir / "decoy.txt"
            decoy.write_text("decoy\n", encoding="utf-8")
            ar_lp = ar_dir / ".rig-marketing-skills-ledger.json"
            ar_l = json.loads(ar_lp.read_text(encoding="utf-8"))
            ar_l["files"] = {"decoy.txt": _sha256_path(decoy)}
            ar_lp.write_text(json.dumps(ar_l, indent=2) + "\n", encoding="utf-8")
            self.assertEqual(_run_cmd([installer, "--target", "agentsroom", "--verify", "--home", str(home_d), "--json"]).returncode, 1)

            # (e) Claude Code ledger with only .claude/commands/not_a_cmd.txt
            home_e = tmp_p / "home_e"
            self.assertEqual(_run_cmd([installer, "--target", "claude-code", "--apply", "--home", str(home_e), "--json"]).returncode, 0)
            not_cmd = home_e / ".claude/commands/not_a_cmd.txt"
            not_cmd.write_text("not md\n", encoding="utf-8")
            cc_lp = home_e / ".claude/skills/.rig-marketing-skills-ledger.json"
            cc_l = json.loads(cc_lp.read_text(encoding="utf-8"))
            cc_l["extra_files"] = {".claude/commands/not_a_cmd.txt": _sha256_path(not_cmd)}
            cc_lp.write_text(json.dumps(cc_l, indent=2) + "\n", encoding="utf-8")
            self.assertEqual(_run_cmd([installer, "--target", "claude-code", "--verify", "--home", str(home_e), "--json"]).returncode, 1)

            # Positive controls: legitimate slim and full --target all
            for mode in ("slim", "full"):
                h_ok = tmp_p / f"home_all_{mode}"
                self.assertEqual(_run_cmd([installer, "--target", "all", "--mode", mode, "--apply", "--home", str(h_ok), "--json"]).returncode, 0)
                self.assertEqual(_run_cmd([installer, "--target", "all", "--mode", mode, "--verify", "--home", str(h_ok), "--json"]).returncode, 0)

    # C2-05
    def test_c2_05_installer_dry_run_symlinks_agents_md_dir_and_bad_home(self) -> None:
        installer = str(REPO_ROOT / "bin/install-harnesses.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            outside = tmp_p / "outside"
            outside.mkdir()

            # (a) Symlinked target/extra dirs fail --dry-run
            symlink_cases = [
                ("antigravity", ".gemini/config/skills"),
                ("claude-code", ".claude/skills"),
                ("claude-code", ".claude/commands"),
                ("agentsroom", ".agentsroom/libraries"),
                ("codex", ".codex/agents"),
                ("codex", ".codex/commands"),
            ]
            for idx, (target, rel) in enumerate(symlink_cases):
                h = tmp_p / f"sym_{idx}"
                link_p = h / rel
                link_p.parent.mkdir(parents=True, exist_ok=True)
                link_p.symlink_to(outside)
                proc = _run_cmd([installer, "--target", target, "--dry-run", "--home", str(h), "--json"])
                self.assertEqual(proc.returncode, 1, f"{target} {rel} should fail --dry-run: {proc.stdout}")
                self.assertEqual(proc.stderr, "")

            # (b) ~/.codex/AGENTS.md as directory fails --dry-run AND fails --apply with ZERO partial writes
            h_codex = tmp_p / "codex_dir_agents"
            (h_codex / ".codex/AGENTS.md").mkdir(parents=True)
            p_cdry = _run_cmd([installer, "--target", "codex", "--dry-run", "--home", str(h_codex), "--json"])
            self.assertEqual(p_cdry.returncode, 1)
            self.assertEqual(p_cdry.stderr, "")
            p_capp = _run_cmd([installer, "--target", "codex", "--apply", "--home", str(h_codex), "--json"])
            self.assertEqual(p_capp.returncode, 1)
            self.assertEqual(p_capp.stderr, "")
            self.assertFalse((h_codex / ".codex/skills").exists(), "Zero partial writes allowed when AGENTS.md is a directory")
            self.assertFalse((h_codex / ".agents/skills").exists())

            # (c) Whitespace-only --home and regular file --home fail --dry-run and --apply
            reg_file = tmp_p / "not_a_dir"
            reg_file.write_text("file\n", encoding="utf-8")
            for bad_home in ("   ", str(reg_file)):
                for flag in ("--dry-run", "--apply"):
                    proc = _run_cmd([installer, "--target", "antigravity", flag, "--home", bad_home, "--json"], cwd=tmp_p)
                    self.assertEqual(proc.returncode, 1, f"Expected FAIL for --home {bad_home!r} {flag}")
                    self.assertEqual(proc.stderr, "")
            self.assertFalse((tmp_p / "   ").exists())

            # Positive control: fresh non-existent --home passes --dry-run (zero writes) and --apply
            fresh = tmp_p / "fresh_home"
            self.assertEqual(_run_cmd([installer, "--target", "antigravity", "--dry-run", "--home", str(fresh), "--json"]).returncode, 0)
            self.assertFalse(fresh.exists())
            self.assertEqual(_run_cmd([installer, "--target", "antigravity", "--apply", "--home", str(fresh), "--json"]).returncode, 0)
            self.assertTrue((fresh / ".gemini/config/skills/.rig-marketing-skills-ledger.json").is_file())

    # C2-06
    def test_c2_06_validate_registry_symlinks_dangling_and_nan_constants(self) -> None:
        script = str(REPO_ROOT / "scripts/validate_registry.py")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            ext_dir = tmp_p / "ext"
            ext_dir.mkdir()

            # (a) Symlinked top-level files each fail
            for fname in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "LICENSE", "index.json", "catalog-copy.json", "pack.json"):
                repo_copy = tmp_p / f"sym_{fname.replace('.', '_')}"
                _copy_minimal_registry_repo(repo_copy)
                ext_f = ext_dir / fname
                shutil.copy2(repo_copy / fname, ext_f)
                (repo_copy / fname).unlink()
                (repo_copy / fname).symlink_to(ext_f)
                proc = _run_py([script, "--root", str(repo_copy), "--json"])
                self.assertEqual(proc.returncode, 1, f"Symlinked {fname} should fail: {proc.stdout}")
                self.assertEqual(proc.stderr, "")

            # (b) Dangling symlink in skills/ fails skills_parity
            repo_dang = tmp_p / "dang"
            _copy_minimal_registry_repo(repo_dang)
            (repo_dang / "skills/dangling_evil").symlink_to("/nonexistent/target/path")
            proc_d = _run_py([script, "--root", str(repo_dang), "--json"])
            self.assertEqual(proc_d.returncode, 1)
            doc_d = json.loads(proc_d.stdout)
            self.assertFalse(doc_d["checks"]["skills_parity"])

            # (c) NaN / Infinity in index.json, catalog-copy.json, pack.json
            for fname, token in (("index.json", "NaN"), ("catalog-copy.json", "Infinity"), ("pack.json", "-Infinity")):
                repo_nan = tmp_p / f"nan_{fname.replace('.', '_')}"
                _copy_minimal_registry_repo(repo_nan)
                txt = (repo_nan / fname).read_text(encoding="utf-8").rstrip()
                assert txt.endswith("}")
                (repo_nan / fname).write_text(txt[:-1] + f', "bad_const": {token}}}\n', encoding="utf-8")
                proc_n = _run_py([script, "--root", str(repo_nan), "--json"])
                self.assertEqual(proc_n.returncode, 1, f"{token} in {fname} should fail: {proc_n.stdout}")
                self.assertEqual(proc_n.stderr, "")

            # Positive controls: live repo and symlinked --root dir pass
            self.assertEqual(_run_py([script, "--json"]).returncode, 0)
            sym_root = tmp_p / "sym_repo_root"
            sym_root.symlink_to(REPO_ROOT)
            self.assertEqual(_run_py([script, "--root", str(sym_root), "--json"]).returncode, 0)

    # C2-07
    def test_c2_07_parse_frontmatter_leading_hash_comments(self) -> None:
        doc = (
            "---\n"
            "name: alpha-skill\n"
            "description: ok\n"
            "meta:\n"
            "  owner: # just comment\n"
            "  quoted_dq: \"#keep\"\n"
            "  quoted_sq: '#keep'\n"
            "  inline_hash: foo#bar\n"
            "items:\n"
            "  - # just comment\n"
            "  - \"#keep\"\n"
            "  - '#keep'\n"
            "  - foo#bar\n"
            "---\n"
        )
        fm = validate_registry.parse_frontmatter(doc)
        self.assertIsNone(fm["meta"]["owner"])
        self.assertEqual(fm["meta"]["quoted_dq"], "#keep")
        self.assertEqual(fm["meta"]["quoted_sq"], "#keep")
        self.assertEqual(fm["meta"]["inline_hash"], "foo#bar")
        self.assertEqual(fm["items"], ["", "#keep", "#keep", "foo#bar"])

    # C2-08
    def test_c2_08_verify_bmad_rejects_surrogates_and_nul_escapes(self) -> None:
        for bad_esc in (r"\uD800", r"\uDFFF", r"\u0000", r"\0"):
            with self.assertRaises(verify_bmad.YamlParseError, msg=f"Should reject {bad_esc}"):
                verify_bmad.parse_yaml_strict(f'title: "Upstream{bad_esc}Fork"\n')

        parsed_ok = verify_bmad.parse_yaml_strict('title: "Brief \\u2192 PRD"\n')
        self.assertEqual(parsed_ok["title"], "Brief \u2192 PRD")

        script = str(REPO_ROOT / "scripts/verify_bmad.py")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            for idx, (rel_file, bad_esc) in enumerate([
                ("_bmad-output/implementation-artifacts/sprint-status.yaml", r"\uD800"),
                ("_bmad-output/implementation-artifacts/sprint-status.yaml", r"\0"),
                ("_bmad/config.yaml", r"\uDFFF"),
                ("_bmad/config.yaml", r"\u0000"),
            ]):
                repo_c = tmp_p / f"bmad_{idx}"
                _copy_minimal_bmad_repo(repo_c)
                fp = repo_c / rel_file
                txt = fp.read_text(encoding="utf-8")
                # Inject bad escape inside first double-quoted string
                pos = txt.find('"')
                self.assertGreaterEqual(pos, 0)
                fp.write_text(txt[: pos + 1] + bad_esc + txt[pos + 1 :], encoding="utf-8")
                proc = _run_py([script, "--root", str(repo_c), "--json"])
                self.assertEqual(proc.returncode, 1, f"{rel_file} with {bad_esc} should fail: {proc.stdout}")
                self.assertEqual(proc.stderr, "")
                doc = json.loads(proc.stdout)
                self.assertEqual(doc["status"], "FAIL")

    # C2-09
    def test_c2_09_validate_products_recruittrek_full_scan_and_non_utf8_failure(self) -> None:
        script = str(REPO_ROOT / "scripts/validate_products.py")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # (a) Unnegated scholarship guarantee in BRIEF.md
            r_brief = tmp_p / "rt_brief"
            _copy_products_repo(r_brief)
            brief_p = r_brief / "products/recruittrek/BRIEF.md"
            brief_p.write_text(
                brief_p.read_text(encoding="utf-8") + "\nRecruitTrek guarantees a scholarship for every athlete!\n",
                encoding="utf-8",
            )
            p_b = _run_py([script, "--root", str(r_brief), "--json"])
            self.assertEqual(p_b.returncode, 1)
            self.assertFalse(json.loads(p_b.stdout)["compliance_checks"]["recruittrek_compliance"])

            # (b) Unnegated scholarship guarantee in playbooks.json
            r_pb = tmp_p / "rt_pb"
            _copy_products_repo(r_pb)
            pb_p = r_pb / "products/recruittrek/playbooks.json"
            pb_data = json.loads(pb_p.read_text(encoding="utf-8"))
            pb_data["playbooks"][0]["objective"] += " RecruitTrek guarantees a scholarship!"
            pb_p.write_text(json.dumps(pb_data, indent=2) + "\n", encoding="utf-8")
            p_pb = _run_py([script, "--root", str(r_pb), "--json"])
            self.assertEqual(p_pb.returncode, 1)
            self.assertFalse(json.loads(p_pb.stdout)["compliance_checks"]["recruittrek_compliance"])

            # (c) Unnegated scholarship guarantee in product.json.positioning
            r_pos = tmp_p / "rt_pos"
            _copy_products_repo(r_pos)
            prod_p = r_pos / "products/recruittrek/product.json"
            prod_data = json.loads(prod_p.read_text(encoding="utf-8"))
            prod_data["positioning"] += " RecruitTrek guarantees a scholarship!"
            prod_p.write_text(json.dumps(prod_data, indent=2) + "\n", encoding="utf-8")
            p_pos = _run_py([script, "--root", str(r_pos), "--json"])
            self.assertEqual(p_pos.returncode, 1)
            self.assertFalse(json.loads(p_pos.stdout)["compliance_checks"]["recruittrek_compliance"])

            # (d) Non-UTF-8 file dropped inside products/transformfit/
            r_corrupt = tmp_p / "corrupt"
            _copy_products_repo(r_corrupt)
            (r_corrupt / "products/transformfit/extra_corrupt.md").write_bytes(b"\xff\xfe craft-anything Lorem ipsum")
            p_cor = _run_py([script, "--root", str(r_corrupt), "--json"])
            self.assertEqual(p_cor.returncode, 1)
            self.assertEqual(json.loads(p_cor.stdout)["status"], "FAIL")

            # Positive control: live repo passes with all 15 compliance checks True
            p_live = _run_py([script, "--json"])
            self.assertEqual(p_live.returncode, 0)
            live_doc = json.loads(p_live.stdout)
            self.assertEqual(live_doc["status"], "PASS")
            self.assertEqual(len(live_doc["compliance_checks"]), 15)
            self.assertTrue(all(live_doc["compliance_checks"].values()))

    # C2-10
    def test_c2_10_generate_sh_and_stage_launch_leading_dash_and_fallbacks(self) -> None:
        gen_sh = str(REPO_ROOT / "skills/static-ads/generate.sh")
        stage_js = str(REPO_ROOT / "skills/ai-ad-manager/app/bin/stage-launch.js")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            shadow_py = _make_shadow_pil_dir(tmp_p)
            mock_bin = tmp_p / "mock_bin"
            _make_mock_ffprobe_ffmpeg(mock_bin)
            # Symlink bash and python3 into a minimal bin dir so sips/magick/convert are absent
            minimal_bin = tmp_p / "min_bin"
            minimal_bin.mkdir()
            for tool in ("bash", "python3", "env"):
                real_tool = shutil.which(tool)
                if real_tool:
                    (minimal_bin / tool).symlink_to(real_tool)

            work = tmp_p / "work"
            work.mkdir()
            for fname in ("normal.png", "-dash.png"):
                (work / fname).write_bytes(b"\x89PNG\r\n\x1a\nfake")

            env_ff = _clean_env({
                "PATH": f"{mock_bin}:{minimal_bin}",
                "PYTHONPATH": str(shadow_py),
            })
            for fname in ("normal.png", "-dash.png"):
                proc = _run_cmd(["bash", gen_sh, "--crop-only", fname], cwd=work, env=env_ff)
                self.assertEqual(proc.returncode, 0, f"generate.sh failed on {fname}: {proc.stdout} {proc.stderr}")
                self.assertIn("cropped to 1080x1350", proc.stdout)
                leftovers = list(work.glob(".crop_meta_*"))
                self.assertEqual(leftovers, [], f"Leftover temp files found: {leftovers}")

            # No image tool available error path
            env_none = _clean_env({
                "PATH": str(minimal_bin),
                "PYTHONPATH": str(shadow_py),
            })
            proc_none = _run_cmd(["bash", gen_sh, "--crop-only", "normal.png"], cwd=work, env=env_none)
            self.assertNotEqual(proc_none.returncode, 0)
            self.assertIn("no image tool available", (proc_none.stdout + proc_none.stderr).lower())

            # stage-launch.js dims() with PIL shadowed and mock ffprobe on normal.bmp & -dash.bmp
            node_bin = shutil.which("node")
            self.assertIsNotNone(node_bin, "node is required for stage-launch.js test")
            for fname in ("normal.bmp", "-dash.bmp"):
                (work / fname).write_bytes(b"BM\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00")
            js_code = (
                f"const m = require({json.dumps(stage_js)}); "
                "console.log(JSON.stringify({normal: m.dims('normal.bmp'), dash: m.dims('-dash.bmp')}));"
            )
            proc_js = _run_cmd([node_bin, "-e", js_code], cwd=work, env=env_ff)
            self.assertEqual(proc_js.returncode, 0, proc_js.stdout + proc_js.stderr)
            dims_out = json.loads(proc_js.stdout)
            self.assertEqual(dims_out["normal"], {"w": 1200, "h": 1600})
            self.assertEqual(dims_out["dash"], {"w": 1200, "h": 1600})

    # C2-11
    def test_c2_11_self_referencing_ledger_entry_fails_atomically(self) -> None:
        installer = str(REPO_ROOT / "bin/install-harnesses.sh")
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp) / "home"
            self.assertEqual(
                _run_cmd([installer, "--target", "antigravity", "--apply", "--home", str(home), "--json"]).returncode,
                0,
            )
            root_dir = home / ".gemini/config/skills"
            ledger_p = root_dir / ".rig-marketing-skills-ledger.json"
            seo_md = root_dir / "seo/SKILL.md"
            self.assertTrue(seo_md.is_file())

            ledger = json.loads(ledger_p.read_text(encoding="utf-8"))
            ledger["files"][".rig-marketing-skills-ledger.json"] = "0" * 64
            ledger_p.write_text(json.dumps(ledger, indent=2) + "\n", encoding="utf-8")

            p_ver = _run_cmd([installer, "--target", "antigravity", "--verify", "--home", str(home), "--json"])
            self.assertEqual(p_ver.returncode, 1)
            self.assertEqual(p_ver.stderr, "")

            p_un = _run_cmd([installer, "--target", "antigravity", "--uninstall", "--home", str(home), "--json"])
            self.assertEqual(p_un.returncode, 1)
            self.assertEqual(p_un.stderr, "")
            # Atomic: installed files and ledger must remain untouched
            self.assertTrue(seo_md.is_file(), "Installed files must not be partially deleted on atomic abort")
            self.assertTrue(ledger_p.is_file(), "Ledger must remain intact on atomic abort")

    # C2-I2-01
    def test_c2_i2_01_publish_guard_worktree_git_file_and_git_common_dir(self) -> None:
        publish = str(REPO_ROOT / "bin/publish-github-fork.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            non_git = tmp_p / "non_git_cwd"
            non_git.mkdir()

            def _init_repo_with_worktree(name: str, remote_url: str) -> tuple[Path, Path]:
                main_repo = tmp_p / f"{name}_main"
                main_repo.mkdir()
                git_env = _clean_env(
                    {
                        "GIT_AUTHOR_NAME": "Test",
                        "GIT_AUTHOR_EMAIL": "test@example.com",
                        "GIT_COMMITTER_NAME": "Test",
                        "GIT_COMMITTER_EMAIL": "test@example.com",
                    },
                    drop=("GIT_DIR", "GIT_WORK_TREE", "GIT_COMMON_DIR"),
                )
                self.assertEqual(_run_cmd(["git", "init", "-b", "main"], cwd=main_repo, env=git_env).returncode, 0)
                (main_repo / "README.md").write_text("hi\n", encoding="utf-8")
                self.assertEqual(_run_cmd(["git", "add", "README.md"], cwd=main_repo, env=git_env).returncode, 0)
                self.assertEqual(_run_cmd(["git", "commit", "-m", "init"], cwd=main_repo, env=git_env).returncode, 0)
                self.assertEqual(
                    _run_cmd(["git", "remote", "add", "origin", remote_url], cwd=main_repo, env=git_env).returncode,
                    0,
                )
                wt_dir = tmp_p / f"{name}_wt"
                self.assertEqual(
                    _run_cmd(["git", "worktree", "add", "-b", "wt-branch", str(wt_dir)], cwd=main_repo, env=git_env).returncode,
                    0,
                )
                self.assertTrue((wt_dir / ".git").is_file(), "worktree .git must be a regular file")
                return main_repo, wt_dir

            bad_main, bad_wt = _init_repo_with_worktree("bad", "https://github.com/mrodgersjs-web/marketing-skills.git")
            safe_main, safe_wt = _init_repo_with_worktree("safe", "https://github.com/mrodgersjs-web/rig-marketing-skills.git")
            safe_wt_gitdir = Path(
                (safe_wt / ".git").read_text(encoding="utf-8").split("gitdir:", 1)[1].strip()
            ).resolve()

            modes = (
                ["--dry-run", "--json"],
                ["--json"],
                ["--run-id", "run-wt-001", "--approve", "APPROVE run-wt-001", "--json"],
            )

            # (a) Absolute GIT_DIR pointing to colliding worktree .git file
            env_wt_abs = _clean_env({"GIT_DIR": str(bad_wt / ".git")}, drop=("GIT_WORK_TREE", "GIT_COMMON_DIR"))
            for args in modes:
                p = _run_cmd([publish, *args], cwd=non_git, env=env_wt_abs)
                self.assertEqual(p.returncode, 1, f"Absolute worktree GIT_DIR bypassed on {args}: {p.stdout}")
                doc = json.loads(p.stdout)
                self.assertEqual(doc["error_code"], "REPO_COLLISION_FORBIDDEN")
                self.assertFalse(doc["gate_d"]["send_executed"])

            # (b) Relative GIT_DIR pointing to colliding worktree .git file
            env_wt_rel = _clean_env({"GIT_DIR": "bad_wt/.git"}, drop=("GIT_WORK_TREE", "GIT_COMMON_DIR"))
            for args in modes:
                p = _run_cmd([publish, *args], cwd=tmp_p, env=env_wt_rel)
                self.assertEqual(p.returncode, 1, f"Relative worktree GIT_DIR bypassed on {args}: {p.stdout}")
                doc = json.loads(p.stdout)
                self.assertEqual(doc["error_code"], "REPO_COLLISION_FORBIDDEN")
                self.assertFalse(doc["gate_d"]["send_executed"])

            # (c) Safe GIT_DIR + colliding GIT_COMMON_DIR
            env_common = _clean_env(
                {"GIT_DIR": str(safe_wt_gitdir), "GIT_COMMON_DIR": str(bad_main / ".git")},
                drop=("GIT_WORK_TREE",),
            )
            for args in modes:
                p = _run_cmd([publish, *args], cwd=non_git, env=env_common)
                self.assertEqual(p.returncode, 1, f"GIT_COMMON_DIR bypassed on {args}: {p.stdout}")
                doc = json.loads(p.stdout)
                self.assertEqual(doc["error_code"], "REPO_COLLISION_FORBIDDEN")
                self.assertFalse(doc["gate_d"]["send_executed"])

            # Positive control: safe worktree GIT_DIR + safe GIT_COMMON_DIR
            env_safe = _clean_env(
                {"GIT_DIR": str(safe_wt / ".git"), "GIT_COMMON_DIR": str(safe_main / ".git")},
                drop=("GIT_WORK_TREE",),
            )
            p_dry = _run_cmd([publish, "--dry-run", "--json"], cwd=non_git, env=env_safe)
            self.assertEqual(p_dry.returncode, 0, p_dry.stdout + p_dry.stderr)
            p_hold = _run_cmd([publish, "--json"], cwd=non_git, env=env_safe)
            self.assertEqual(p_hold.returncode, 2)
            self.assertFalse(json.loads(p_hold.stdout)["gate_d"]["send_executed"])
            p_app = _run_cmd(
                [publish, "--run-id", "run-safe-001", "--approve", "APPROVE run-safe-001", "--json"],
                cwd=non_git,
                env=env_safe,
            )
            self.assertEqual(p_app.returncode, 0)
            self.assertFalse(json.loads(p_app.stdout)["gate_d"]["send_executed"])

    # C2-I2-02
    def test_c2_i2_02_installer_destination_file_symlinks_and_dangling_home(self) -> None:
        installer = str(REPO_ROOT / "bin/install-harnesses.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            victim = tmp_p / "victim.txt"
            victim.write_text("SACRED VICTIM\n", encoding="utf-8")

            cases = (
                ("antigravity", ".gemini/config/skills/seo/SKILL.md"),
                ("claude-code", ".claude/commands/rig-marketing.md"),
                ("codex", ".codex/agents/grokobot-ads.toml"),
                ("codex", ".codex/commands/rig-marketing.md"),
                ("agentsroom", ".agentsroom/libraries/.rig-marketing-skills-ledger.json"),
            )
            for idx, (target, rel_link) in enumerate(cases):
                home = tmp_p / f"home_sym_{idx}"
                link_path = home / rel_link
                link_path.parent.mkdir(parents=True, exist_ok=True)
                link_path.symlink_to(victim)
                before_entries = sorted(str(p.relative_to(home)) for p in home.rglob("*"))

                for flag in ("--dry-run", "--apply"):
                    proc = _run_cmd([installer, "--target", target, flag, "--home", str(home), "--json"])
                    self.assertEqual(proc.returncode, 1, f"{target} {flag} must fail on symlink {rel_link}: {proc.stdout}")
                    self.assertEqual(proc.stderr, "")
                    self.assertEqual(json.loads(proc.stdout)["status"], "FAIL")
                    after_entries = sorted(str(p.relative_to(home)) for p in home.rglob("*"))
                    self.assertEqual(after_entries, before_entries, f"{target} {flag} wrote partial files!")
                    self.assertEqual(victim.read_text(encoding="utf-8"), "SACRED VICTIM\n")

            # Dangling symlink --home must fail --dry-run and --apply
            dangling_home = tmp_p / "dangling_home"
            dangling_home.symlink_to(tmp_p / "nonexistent_target")
            for flag in ("--dry-run", "--apply"):
                p_dang = _run_cmd([installer, "--target", "antigravity", flag, "--home", str(dangling_home), "--json"])
                self.assertEqual(p_dang.returncode, 1)
                self.assertEqual(p_dang.stderr, "")
                self.assertEqual(json.loads(p_dang.stdout)["status"], "FAIL")

            # Positive control: clean fresh --home
            clean_home = tmp_p / "clean_home"
            self.assertEqual(
                _run_cmd([installer, "--target", "all", "--dry-run", "--home", str(clean_home), "--json"]).returncode,
                0,
            )
            self.assertFalse(clean_home.exists())
            self.assertEqual(
                _run_cmd([installer, "--target", "all", "--apply", "--home", str(clean_home), "--json"]).returncode,
                0,
            )
            self.assertEqual(
                _run_cmd([installer, "--target", "all", "--verify", "--home", str(clean_home), "--json"]).returncode,
                0,
            )

    # C2-I2-03
    def test_c2_i2_03_installer_verify_codex_markers_commands_and_agentsroom_skills(self) -> None:
        installer = str(REPO_ROOT / "bin/install-harnesses.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # (a) Codex AGENTS.md marker spoofing
            home_a = tmp_p / "home_a"
            self.assertEqual(
                _run_cmd([installer, "--target", "codex", "--apply", "--home", str(home_a), "--json"]).returncode,
                0,
            )
            agents_md = home_a / ".codex/AGENTS.md"
            agents_md.write_text("Hello\nworld\n", encoding="utf-8")
            codex_ledger_p = home_a / ".codex/skills/.rig-marketing-skills-ledger.json"
            codex_ledger = json.loads(codex_ledger_p.read_text(encoding="utf-8"))
            codex_ledger["managed_blocks"][0]["start_marker"] = "Hello"
            codex_ledger["managed_blocks"][0]["end_marker"] = "world"
            codex_ledger["managed_blocks"][0]["block_sha256"] = sha256_bytes(b"Hello\nworld")
            codex_ledger_p.write_text(json.dumps(codex_ledger, indent=2) + "\n", encoding="utf-8")
            p_spoof = _run_cmd([installer, "--target", "codex", "--verify", "--home", str(home_a), "--json"])
            self.assertEqual(p_spoof.returncode, 1)
            self.assertEqual(p_spoof.stderr, "")

            # (b) Stripping 7 of 8 slash commands on both claude-code and codex
            home_b = tmp_p / "home_b"
            self.assertEqual(
                _run_cmd([installer, "--target", "all", "--apply", "--home", str(home_b), "--json"]).returncode,
                0,
            )
            for target, ledger_rel, cmd_prefix in (
                ("claude-code", ".claude/skills/.rig-marketing-skills-ledger.json", ".claude/commands/"),
                ("codex", ".codex/skills/.rig-marketing-skills-ledger.json", ".codex/commands/"),
            ):
                lp = home_b / ledger_rel
                ld = json.loads(lp.read_text(encoding="utf-8"))
                cmd_keys = sorted(k for k in ld["extra_files"] if k.startswith(cmd_prefix))
                self.assertGreaterEqual(len(cmd_keys), 2)
                for k in cmd_keys[1:]:
                    (home_b / k).unlink()
                    del ld["extra_files"][k]
                lp.write_text(json.dumps(ld, indent=2) + "\n", encoding="utf-8")
                p_strip = _run_cmd([installer, "--target", target, "--verify", "--home", str(home_b), "--json"])
                self.assertEqual(p_strip.returncode, 1, f"{target} verify must fail when commands are stripped")
                self.assertEqual(p_strip.stderr, "")

            # (c) AgentsRoom empty ledger["skills"]
            home_c = tmp_p / "home_c"
            self.assertEqual(
                _run_cmd([installer, "--target", "agentsroom", "--apply", "--home", str(home_c), "--json"]).returncode,
                0,
            )
            ar_lp = home_c / ".agentsroom/libraries/.rig-marketing-skills-ledger.json"
            ar_ld = json.loads(ar_lp.read_text(encoding="utf-8"))
            ar_ld["skills"] = []
            ar_lp.write_text(json.dumps(ar_ld, indent=2) + "\n", encoding="utf-8")
            p_ar = _run_cmd([installer, "--target", "agentsroom", "--verify", "--home", str(home_c), "--json"])
            self.assertEqual(p_ar.returncode, 1)
            self.assertEqual(p_ar.stderr, "")

            # Positive control: clean all targets verify
            home_ok = tmp_p / "home_ok"
            self.assertEqual(
                _run_cmd([installer, "--target", "all", "--apply", "--home", str(home_ok), "--json"]).returncode,
                0,
            )
            p_ok = _run_cmd([installer, "--target", "all", "--verify", "--home", str(home_ok), "--json"])
            self.assertEqual(p_ok.returncode, 0, p_ok.stdout + p_ok.stderr)

    # C2-I2-04
    def test_c2_i2_04_validate_registry_nul_escapes_and_flow_list_comments(self) -> None:
        for esc in (r"\0", r"\x00", r"\u0000", r"\U00000000"):
            raw = f'---\nname: alpha\ndescription: "hello{esc}world"\n---\n# body\n'
            with self.assertRaises(validate_registry.FrontmatterError, msg=f"Must reject NUL escape {esc}"):
                validate_registry.parse_frontmatter(raw)

        for bad_flow in (
            "---\nname: alpha\ndescription: ok\ntags: [a, b # comment]\n---\n",
            "---\nname: alpha\ndescription: ok\ntags: [# comment]\n---\n",
        ):
            with self.assertRaises(validate_registry.FrontmatterError):
                validate_registry.parse_frontmatter(bad_flow)

        # Positive controls
        fm_ok = validate_registry.parse_frontmatter(
            '---\nname: alpha\ndescription: "line1\\nline2\\t\\u2192 ok"\ntags: ["a # b", foo#bar, "#keep"] # trailing\n---\n'
        )
        self.assertEqual(fm_ok["description"], "line1\nline2\t\u2192 ok")
        self.assertEqual(fm_ok["tags"], ["a # b", "foo#bar", "#keep"])

        # End-to-end check on validate_registry.py AND install-harnesses.sh --verify
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            fake_repo = tmp_p / "repo"
            shutil.copytree(REPO_ROOT, fake_repo, ignore=shutil.ignore_patterns(".git", "__pycache__", "*.pyc"))
            seo_md = fake_repo / "skills/seo/SKILL.md"
            seo_md.write_text('---\nname: seo\ndescription: "SEO\\0with\\x00nul\\u0000bytes"\n---\n# SEO\n', encoding="utf-8")
            p_reg = _run_py([str(REPO_ROOT / "scripts/validate_registry.py"), "--root", str(fake_repo), "--json"])
            self.assertEqual(p_reg.returncode, 1)
            self.assertEqual(json.loads(p_reg.stdout)["status"], "FAIL")

            installer = str(REPO_ROOT / "bin/install-harnesses.sh")
            home = tmp_p / "home"
            self.assertEqual(
                _run_cmd([installer, "--target", "antigravity", "--apply", "--home", str(home), "--json"]).returncode,
                0,
            )
            inst_seo = home / ".gemini/config/skills/seo/SKILL.md"
            inst_seo.write_text('---\nname: seo\ndescription: "SEO\\u0000nul"\n---\n# SEO\n', encoding="utf-8")
            lp = home / ".gemini/config/skills/.rig-marketing-skills-ledger.json"
            ld = json.loads(lp.read_text(encoding="utf-8"))
            ld["files"]["seo/SKILL.md"] = sha256_file(inst_seo)
            lp.write_text(json.dumps(ld, indent=2) + "\n", encoding="utf-8")
            p_ver = _run_cmd([installer, "--target", "antigravity", "--verify", "--home", str(home), "--json"])
            self.assertEqual(p_ver.returncode, 1)
            self.assertEqual(p_ver.stderr, "")

    # C2-I2-05
    def test_c2_i2_05_ralph_out_root_dir_collision_and_generate_sh_dash_dir(self) -> None:
        ralph_script = str(REPO_ROOT / "scripts/ralph_loop.py")
        gen_sh = str(REPO_ROOT / "skills/static-ads/generate.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # (a) Pre-existing out_root with directory AGENTS.md must fail atomically with zero writes
            out_root = tmp_p / "out_collision"
            (out_root / "AGENTS.md").mkdir(parents=True)
            p_ralph = _run_py([
                ralph_script, "--record-step", "--root", str(REPO_ROOT), "--out-root", str(out_root),
                "--layer", "03_test", "--summary", "test collision", "--json",
            ])
            self.assertEqual(p_ralph.returncode, 1)
            self.assertEqual(p_ralph.stderr, "")
            doc = json.loads(p_ralph.stdout)
            self.assertFalse(doc["recorded"])
            self.assertEqual(list((out_root / "AGENTS.md").iterdir()), [], "Must not write inside AGENTS.md directory")
            self.assertFalse((out_root / "ralph").exists(), "Must not create ralph/ on bootstrap collision")

            # (b) Leading-dash ads directory works cleanly in generate.sh --dry-run
            dash_ads = tmp_p / "-ads-dir"
            dash_ads.mkdir()
            (dash_ads / "ad1.req.json").write_text(
                json.dumps({"aspect_ratio": "4:5", "resolution": "2K", "prompt": "Test ad prompt", "input_urls": []}),
                encoding="utf-8",
            )
            p_gen = _run_cmd(["bash", gen_sh, "-ads-dir", "--dry-run"], cwd=tmp_p)
            self.assertEqual(p_gen.returncode, 0, p_gen.stdout + p_gen.stderr)
            self.assertIn("ad1:", p_gen.stdout)

    # C2-I3-01
    def test_c2_i3_01_publish_guard_git_dir_plus_standard_commondir_without_head(self) -> None:
        publish = str(REPO_ROOT / "bin/publish-github-fork.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            non_git = tmp_p / "non_git"
            non_git.mkdir()

            # Build a safe main repo + linked worktree
            safe_main = tmp_p / "safe_main"
            safe_main.mkdir()
            self.assertEqual(_run_cmd(["git", "init", "-q", "-b", "main"], cwd=safe_main).returncode, 0)
            self.assertEqual(
                _run_cmd(
                    ["git", "remote", "add", "origin", "https://github.com/mrodgersjs-web/rig-marketing-skills.git"],
                    cwd=safe_main,
                ).returncode,
                0,
            )
            (safe_main / "f.txt").write_text("ok\n", encoding="utf-8")
            self.assertEqual(
                _run_cmd(["git", "-c", "user.name=Test", "-c", "user.email=t@t", "add", "f.txt"], cwd=safe_main).returncode,
                0,
            )
            self.assertEqual(
                _run_cmd(
                    ["git", "-c", "user.name=Test", "-c", "user.email=t@t", "commit", "-q", "-m", "init"],
                    cwd=safe_main,
                ).returncode,
                0,
            )
            safe_wt = tmp_p / "safe_wt"
            self.assertEqual(
                _run_cmd(["git", "worktree", "add", "-q", "-b", "wt-i3", str(safe_wt)], cwd=safe_main).returncode,
                0,
            )
            safe_wt_gitdir = Path(
                _run_cmd(["git", "-C", str(safe_wt), "rev-parse", "--absolute-git-dir"]).stdout.strip()
            )

            # Standard Git commondir layouts (objects/, refs/, config — NO HEAD file)
            def _make_commondir(name: str, cfg_text: str) -> Path:
                cd = tmp_p / name
                (cd / "objects").mkdir(parents=True)
                (cd / "refs").mkdir(parents=True)
                (cd / "config").write_text(cfg_text, encoding="utf-8")
                return cd

            bad_common_url = _make_commondir(
                "min_common_url",
                "[core]\n\trepositoryformatversion = 0\n\tfilemode = true\n"
                '[remote "origin"]\n\turl = https://github.com/mrodgersjs-web/marketing-skills.git\n',
            )
            bad_common_pushurl = _make_commondir(
                "min_common_pushurl",
                "[core]\n\trepositoryformatversion = 0\n\tfilemode = true\n"
                '[remote "origin"]\n\turl = https://github.com/mrodgersjs-web/rig-marketing-skills.git\n'
                "\tpushurl = https://github.com/mrodgersjs-web/marketing-skills.git\n",
            )
            safe_common = _make_commondir(
                "min_common_safe",
                "[core]\n\trepositoryformatversion = 0\n\tfilemode = true\n"
                '[remote "origin"]\n\turl = https://github.com/mrodgersjs-web/rig-marketing-skills.git\n',
            )

            modes = (
                ["--dry-run", "--json"],
                ["--json"],
                ["--run-id", "run-i3-001", "--approve", "APPROVE run-i3-001", "--json"],
            )
            attack_envs = (
                ("wt_gitdir + abs common url", non_git, {"GIT_DIR": str(safe_wt_gitdir), "GIT_COMMON_DIR": str(bad_common_url)}),
                ("wt_file + abs common url", non_git, {"GIT_DIR": str(safe_wt / ".git"), "GIT_COMMON_DIR": str(bad_common_url)}),
                ("wt_gitdir + rel common url", non_git, {"GIT_DIR": str(safe_wt_gitdir), "GIT_COMMON_DIR": "../min_common_url"}),
                ("regular_gitdir + abs common url", non_git, {"GIT_DIR": str(safe_main / ".git"), "GIT_COMMON_DIR": str(bad_common_url)}),
                ("wt_gitdir + abs common pushurl", non_git, {"GIT_DIR": str(safe_wt_gitdir), "GIT_COMMON_DIR": str(bad_common_pushurl)}),
            )
            for label, run_cwd, extra in attack_envs:
                env = _clean_env(extra, drop=("GIT_WORK_TREE",))
                for args in modes:
                    p = _run_cmd([publish, *args], cwd=run_cwd, env=env)
                    self.assertEqual(p.returncode, 1, f"{label} bypassed on {args}: {p.stdout}")
                    self.assertEqual(p.stderr, "")
                    doc = json.loads(p.stdout)
                    self.assertEqual(doc["error_code"], "REPO_COLLISION_FORBIDDEN")
                    self.assertFalse(doc["collision_guard_passed"])
                    self.assertEqual(doc["gate_d"]["status"], "BLOCKED_COLLISION")
                    self.assertFalse(doc["gate_d"]["send_executed"])

            # Positive control: safe commondir without HEAD passes dry-run, holds live, approves dormantly
            env_ok = _clean_env(
                {"GIT_DIR": str(safe_wt_gitdir), "GIT_COMMON_DIR": str(safe_common)},
                drop=("GIT_WORK_TREE",),
            )
            p_dry = _run_cmd([publish, "--dry-run", "--json"], cwd=non_git, env=env_ok)
            self.assertEqual(p_dry.returncode, 0, p_dry.stdout + p_dry.stderr)
            p_hold = _run_cmd([publish, "--json"], cwd=non_git, env=env_ok)
            self.assertEqual(p_hold.returncode, 2)
            self.assertFalse(json.loads(p_hold.stdout)["gate_d"]["send_executed"])
            p_app = _run_cmd(
                [publish, "--run-id", "run-i3-ok", "--approve", "APPROVE run-i3-ok", "--json"],
                cwd=non_git,
                env=env_ok,
            )
            self.assertEqual(p_app.returncode, 0)
            self.assertFalse(json.loads(p_app.stdout)["gate_d"]["send_executed"])

    # C2-I3-02
    def test_c2_i3_02_installer_regular_file_ancestor_collisions_atomic_all_targets(self) -> None:
        installer = str(REPO_ROOT / "bin/install-harnesses.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            in_home_cases = (
                ("antigravity", ".gemini/config/skills/seo"),
                ("aside", ".aside/u/default/skills/seo"),
                ("aside", ".aside"),
                ("claude-code", ".claude/commands"),
                ("codex", ".codex/agents"),
                ("codex", ".codex/skills/seo"),
                ("codex", ".codex"),
                ("agentsroom", ".agentsroom/libraries"),
            )
            for idx, (target, rel_file) in enumerate(in_home_cases):
                home = tmp_p / f"home_file_{idx}"
                blocker = home / rel_file
                blocker.parent.mkdir(parents=True, exist_ok=True)
                blocker.write_text("blocker file\n", encoding="utf-8")
                before = sorted(str(p.relative_to(home)) for p in home.rglob("*"))

                for flag in ("--dry-run", "--apply"):
                    proc = _run_cmd([installer, "--target", target, flag, "--home", str(home), "--json"])
                    self.assertEqual(
                        proc.returncode,
                        1,
                        f"{target} {flag} must fail on regular file at {rel_file}: {proc.stdout}",
                    )
                    self.assertEqual(proc.stderr, "")
                    self.assertEqual(json.loads(proc.stdout)["status"], "FAIL")
                    after = sorted(str(p.relative_to(home)) for p in home.rglob("*"))
                    self.assertEqual(after, before, f"{target} {flag} wrote partial files on {rel_file}!")

            # External ASIDE_SKILLS_DIR as regular file AND as regular_file/sub
            ext_blocker = tmp_p / "aside_ext_file"
            ext_blocker.write_text("blocker\n", encoding="utf-8")
            for aside_val in (str(ext_blocker), str(ext_blocker / "sub")):
                home_ext = tmp_p / f"home_ext_{abs(hash(aside_val)) % 10000}"
                home_ext.mkdir(exist_ok=True)
                env_ext = _clean_env({"ASIDE_SKILLS_DIR": aside_val})
                for flag in ("--dry-run", "--apply"):
                    p_ext = _run_cmd(
                        [installer, "--target", "aside", flag, "--home", str(home_ext), "--json"],
                        env=env_ext,
                    )
                    self.assertEqual(p_ext.returncode, 1, f"aside {flag} must fail on ASIDE_SKILLS_DIR={aside_val}")
                    self.assertEqual(p_ext.stderr, "")
                    self.assertEqual(json.loads(p_ext.stdout)["status"], "FAIL")
                    self.assertEqual(list(home_ext.rglob("*")), [])

            # Positive control: clean --target all --dry-run / --apply / --verify
            clean_home = tmp_p / "clean_home"
            self.assertEqual(
                _run_cmd([installer, "--target", "all", "--dry-run", "--home", str(clean_home), "--json"]).returncode,
                0,
            )
            self.assertEqual(
                _run_cmd([installer, "--target", "all", "--apply", "--home", str(clean_home), "--json"]).returncode,
                0,
            )
            self.assertEqual(
                _run_cmd([installer, "--target", "all", "--verify", "--home", str(clean_home), "--json"]).returncode,
                0,
            )

    # C2-I3-03
    def test_c2_i3_03_installer_verify_codex_canonical_tomls_and_agentsroom_canonical_slugs(self) -> None:
        installer = str(REPO_ROOT / "bin/install-harnesses.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # (a) Substituting grokobot-ads.toml with fake.toml in disk + ledger fails codex --verify
            home_a = tmp_p / "home_codex"
            self.assertEqual(
                _run_cmd([installer, "--target", "codex", "--apply", "--home", str(home_a), "--json"]).returncode,
                0,
            )
            (home_a / ".codex/agents/grokobot-ads.toml").unlink()
            fake_toml = home_a / ".codex/agents/fake.toml"
            fake_toml.write_text("[gate_d]\nsend_executed = false\n", encoding="utf-8")
            codex_lp = home_a / ".codex/skills/.rig-marketing-skills-ledger.json"
            codex_ld = json.loads(codex_lp.read_text(encoding="utf-8"))
            del codex_ld["extra_files"][".codex/agents/grokobot-ads.toml"]
            codex_ld["extra_files"][".codex/agents/fake.toml"] = sha256_file(fake_toml)
            codex_lp.write_text(json.dumps(codex_ld, indent=2) + "\n", encoding="utf-8")
            p_codex = _run_cmd([installer, "--target", "codex", "--verify", "--home", str(home_a), "--json"])
            self.assertEqual(p_codex.returncode, 1, f"codex --verify must reject substituted TOML: {p_codex.stdout}")
            self.assertEqual(p_codex.stderr, "")
            self.assertEqual(json.loads(p_codex.stdout)["status"], "FAIL")

            # (b) Substituting 25 skills in rig-marketing-skills.json with 25 bogus slugs fails agentsroom --verify
            home_b = tmp_p / "home_ar"
            self.assertEqual(
                _run_cmd([installer, "--target", "agentsroom", "--apply", "--home", str(home_b), "--json"]).returncode,
                0,
            )
            ar_lib_p = home_b / ".agentsroom/libraries/rig-marketing-skills.json"
            ar_lib = json.loads(ar_lib_p.read_text(encoding="utf-8"))
            ar_lib["skills"] = [{"slug": f"bogus-{i}"} for i in range(25)]
            ar_lib_p.write_text(json.dumps(ar_lib, indent=2) + "\n", encoding="utf-8")
            ar_lp = home_b / ".agentsroom/libraries/.rig-marketing-skills-ledger.json"
            ar_ld = json.loads(ar_lp.read_text(encoding="utf-8"))
            ar_ld["files"]["rig-marketing-skills.json"] = sha256_file(ar_lib_p)
            ar_lp.write_text(json.dumps(ar_ld, indent=2) + "\n", encoding="utf-8")
            p_ar = _run_cmd([installer, "--target", "agentsroom", "--verify", "--home", str(home_b), "--json"])
            self.assertEqual(p_ar.returncode, 1, f"agentsroom --verify must reject bogus slugs: {p_ar.stdout}")
            self.assertEqual(p_ar.stderr, "")
            self.assertEqual(json.loads(p_ar.stdout)["status"], "FAIL")

            # Positive control: clean --target all --apply + --verify
            home_ok = tmp_p / "home_ok"
            self.assertEqual(
                _run_cmd([installer, "--target", "all", "--apply", "--home", str(home_ok), "--json"]).returncode,
                0,
            )
            p_ok = _run_cmd([installer, "--target", "all", "--verify", "--home", str(home_ok), "--json"])
            self.assertEqual(p_ok.returncode, 0, p_ok.stdout + p_ok.stderr)

    # C2-I3-04
    def test_c2_i3_04_ralph_out_root_nested_type_collisions_atomic(self) -> None:
        ralph_script = str(REPO_ROOT / "scripts/ralph_loop.py")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # (a) Nested directory at out_root/ralph/PRD.md/ -> atomic fail, 0 writes
            out_dir_coll = tmp_p / "out_nested_dir"
            (out_dir_coll / "ralph/PRD.md").mkdir(parents=True)
            p_a = _run_py([
                ralph_script, "--record-step", "--root", str(REPO_ROOT), "--out-root", str(out_dir_coll),
                "--layer", "03_test", "--summary", "nested dir collision", "--json",
            ])
            self.assertEqual(p_a.returncode, 1)
            self.assertEqual(p_a.stderr, "")
            self.assertFalse(json.loads(p_a.stdout)["recorded"])
            self.assertFalse((out_dir_coll / "AGENTS.md").exists(), "Must not write AGENTS.md on nested collision")
            self.assertFalse((out_dir_coll / "PATH_CONTRACT.json").exists(), "Must not write PATH_CONTRACT.json")
            self.assertEqual(list((out_dir_coll / "ralph/PRD.md").iterdir()), [], "Must not copy inside ralph/PRD.md/")

            # (b) Nested regular file at out_root/ralph/layers -> atomic fail, 0 writes
            out_file_coll = tmp_p / "out_nested_file"
            (out_file_coll / "ralph").mkdir(parents=True)
            (out_file_coll / "ralph/layers").write_text("blocker\n", encoding="utf-8")
            p_b = _run_py([
                ralph_script, "--record-step", "--root", str(REPO_ROOT), "--out-root", str(out_file_coll),
                "--layer", "03_test", "--summary", "nested file collision", "--json",
            ])
            self.assertEqual(p_b.returncode, 1)
            self.assertEqual(p_b.stderr, "")
            self.assertFalse(json.loads(p_b.stdout)["recorded"])
            self.assertFalse((out_file_coll / "AGENTS.md").exists(), "Must not write AGENTS.md on nested file collision")
            self.assertFalse((out_file_coll / "PATH_CONTRACT.json").exists(), "Must not write PATH_CONTRACT.json")
            self.assertFalse((out_file_coll / "ralph/PRD.md").exists(), "Must not copy ralph/PRD.md on nested collision")

    # C2-I4-01
    def test_c2_i4_01_ralph_record_step_write_phase_preflight_and_atomicity(self) -> None:
        ralph_script = str(REPO_ROOT / "scripts/ralph_loop.py")
        verify_script = str(REPO_ROOT / "scripts/verify_order.py")

        def _make_valid_out_root(dest: Path) -> None:
            # Bootstrap a clean valid out_root by recording layer 03_seed first
            p_seed = _run_py([
                ralph_script, "--record-step", "--root", str(REPO_ROOT), "--out-root", str(dest),
                "--layer", "03_seed", "--summary", "seed layer", "--json",
            ])
            self.assertEqual(p_seed.returncode, 0, p_seed.stdout + p_seed.stderr)
            self.assertEqual(p_seed.stderr, "")
            self.assertTrue(json.loads(p_seed.stdout)["recorded"])

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            collision_setups = (
                ("context_dir", lambda r: (r / "ralph/layers/04_test/CONTEXT.md").mkdir(parents=True)),
                ("layer_file", lambda r: (r / "ralph/layers/04_test").write_text("file\n", encoding="utf-8")),
                (
                    "out_file",
                    lambda r: (
                        (r / "ralph/layers/04_test").mkdir(parents=True),
                        (r / "ralph/layers/04_test/out").write_text("file\n", encoding="utf-8"),
                    ),
                ),
                ("output_dir", lambda r: (r / "ralph/layers/04_test/out/output.json").mkdir(parents=True)),
                ("check_dir", lambda r: (r / "ralph/layers/04_test/out/check.md").mkdir(parents=True)),
            )
            for label, setup_fn in collision_setups:
                out_root = tmp_p / f"out_{label}"
                _make_valid_out_root(out_root)
                setup_fn(out_root)
                before_contract = (out_root / "PATH_CONTRACT.json").read_bytes()
                before_progress = (out_root / "ralph/progress.txt").read_bytes()

                proc = _run_py([
                    ralph_script, "--record-step", "--root", str(REPO_ROOT), "--out-root", str(out_root),
                    "--layer", "04_test", "--summary", f"test {label}", "--json",
                ])
                self.assertEqual(proc.returncode, 1, f"{label} must fail closed: {proc.stdout}")
                self.assertEqual(proc.stderr, "", f"{label} must have empty stderr")
                doc = json.loads(proc.stdout)
                self.assertEqual(doc["status"], "FAIL")
                self.assertFalse(doc["recorded"])
                self.assertFalse(doc["gate_d"]["send_executed"])
                self.assertEqual((out_root / "PATH_CONTRACT.json").read_bytes(), before_contract)
                self.assertEqual((out_root / "ralph/progress.txt").read_bytes(), before_progress)

                p_ver = _run_py([verify_script, "--root", str(out_root), "--json"])
                self.assertEqual(p_ver.returncode, 0, f"{label} must leave repo valid: {p_ver.stdout}")

            # Read-only progress.txt (guarded when non-root)
            if os.geteuid() != 0:
                ro_root = tmp_p / "out_ro_progress"
                _make_valid_out_root(ro_root)
                prog_p = ro_root / "ralph/progress.txt"
                before_contract = (ro_root / "PATH_CONTRACT.json").read_bytes()
                before_progress = prog_p.read_bytes()
                os.chmod(prog_p, 0o444)
                try:
                    proc_ro = _run_py([
                        ralph_script, "--record-step", "--root", str(REPO_ROOT), "--out-root", str(ro_root),
                        "--layer", "04_test", "--summary", "test ro progress", "--json",
                    ])
                    self.assertEqual(proc_ro.returncode, 1)
                    self.assertEqual(proc_ro.stderr, "")
                    doc_ro = json.loads(proc_ro.stdout)
                    self.assertEqual(doc_ro["status"], "FAIL")
                    self.assertFalse(doc_ro["recorded"])
                    self.assertFalse(doc_ro["gate_d"]["send_executed"])
                    self.assertEqual((ro_root / "PATH_CONTRACT.json").read_bytes(), before_contract)
                    self.assertEqual(prog_p.read_bytes(), before_progress)
                finally:
                    os.chmod(prog_p, 0o644)
                p_ver_ro = _run_py([verify_script, "--root", str(ro_root), "--json"])
                self.assertEqual(p_ver_ro.returncode, 0, p_ver_ro.stdout)

            # Positive control: clean record-step on pre-existing valid out_root
            ok_root = tmp_p / "out_clean"
            _make_valid_out_root(ok_root)
            p_ok = _run_py([
                ralph_script, "--record-step", "--root", str(REPO_ROOT), "--out-root", str(ok_root),
                "--layer", "04_clean", "--summary", "clean step", "--json",
            ])
            self.assertEqual(p_ok.returncode, 0, p_ok.stdout + p_ok.stderr)
            self.assertEqual(p_ok.stderr, "")
            self.assertTrue(json.loads(p_ok.stdout)["recorded"])
            self.assertEqual(_run_py([verify_script, "--root", str(ok_root), "--json"]).returncode, 0)

    # C2-I4-02
    def test_c2_i4_02_installer_home_ancestor_dry_run_parity_and_multi_root_atomicity(self) -> None:
        installer = str(REPO_ROOT / "bin/install-harnesses.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # (a) --home <regfile>/subhome must fail identically on --dry-run and --apply
            reg_file = tmp_p / "home_blocker"
            reg_file.write_text("not a dir\n", encoding="utf-8")
            bad_home = reg_file / "subhome"
            for flag in ("--dry-run", "--apply"):
                p_bad = _run_cmd([installer, "--target", "antigravity", flag, "--home", str(bad_home), "--json"])
                self.assertEqual(p_bad.returncode, 1, f"--home regfile/subhome must fail on {flag}: {p_bad.stdout}")
                self.assertEqual(p_bad.stderr, "")
                self.assertEqual(json.loads(p_bad.stdout)["status"], "FAIL")

            # (b) Corrupt existing ledger on claude-code fails --dry-run (parity with --apply)
            home_cc = tmp_p / "home_cc"
            cc_ledger = home_cc / ".claude/skills/.rig-marketing-skills-ledger.json"
            cc_ledger.parent.mkdir(parents=True)
            cc_ledger.write_text("{corrupt json", encoding="utf-8")
            for flag in ("--dry-run", "--apply"):
                p_cc = _run_cmd([installer, "--target", "claude-code", flag, "--home", str(home_cc), "--json"])
                self.assertEqual(p_cc.returncode, 1, f"claude-code {flag} must fail on corrupt ledger")
                self.assertEqual(p_cc.stderr, "")
                self.assertEqual(json.loads(p_cc.stdout)["status"], "FAIL")

            # (c) Dual-root antigravity with corrupt root-2 ledger: atomic fail on dry-run, apply (0 writes), uninstall (0 deletes)
            home_ag = tmp_p / "home_ag_dual"
            ag_root1 = home_ag / ".gemini/config/skills"
            ag_root2 = home_ag / ".gemini/antigravity/skills"
            ag_root2.mkdir(parents=True)
            (ag_root2 / ".rig-marketing-skills-ledger.json").write_text("{corrupt", encoding="utf-8")
            for flag in ("--dry-run", "--apply"):
                p_ag = _run_cmd([installer, "--target", "antigravity", flag, "--home", str(home_ag), "--json"])
                self.assertEqual(p_ag.returncode, 1, f"antigravity dual-root {flag} must fail")
                self.assertEqual(p_ag.stderr, "")
                self.assertFalse(ag_root1.exists(), f"antigravity {flag} must NOT write anything to root 1")

            # Now do a clean dual-root install, corrupt root 2 ledger, and verify --uninstall deletes ZERO files in root 1
            (ag_root2 / ".rig-marketing-skills-ledger.json").unlink()
            self.assertEqual(
                _run_cmd([installer, "--target", "antigravity", "--apply", "--home", str(home_ag), "--json"]).returncode,
                0,
            )
            self.assertTrue((ag_root1 / ".rig-marketing-skills-ledger.json").is_file())
            self.assertTrue((ag_root2 / ".rig-marketing-skills-ledger.json").is_file())
            root1_before = sorted(str(p.relative_to(ag_root1)) for p in ag_root1.rglob("*"))
            (ag_root2 / ".rig-marketing-skills-ledger.json").write_text("{corrupt", encoding="utf-8")
            p_ag_un = _run_cmd([installer, "--target", "antigravity", "--uninstall", "--home", str(home_ag), "--json"])
            self.assertEqual(p_ag_un.returncode, 1)
            self.assertEqual(p_ag_un.stderr, "")
            root1_after = sorted(str(p.relative_to(ag_root1)) for p in ag_root1.rglob("*"))
            self.assertEqual(root1_after, root1_before, "Dual-root antigravity --uninstall must NOT delete root 1!")

            # (d) Dual-profile aside with corrupt bob ledger: atomic fail on dry-run, apply (0 writes to alice), uninstall (0 deletes to alice)
            home_as = tmp_p / "home_as_dual"
            alice_skills = home_as / ".aside/u/alice/skills"
            bob_skills = home_as / ".aside/u/bob/skills"
            alice_skills.mkdir(parents=True)
            bob_skills.mkdir(parents=True)
            (bob_skills / ".rig-marketing-skills-ledger.json").write_text("{corrupt", encoding="utf-8")
            for flag in ("--dry-run", "--apply"):
                p_as = _run_cmd([installer, "--target", "aside", flag, "--home", str(home_as), "--json"])
                self.assertEqual(p_as.returncode, 1, f"aside dual-profile {flag} must fail")
                self.assertEqual(p_as.stderr, "")
                self.assertEqual(list(alice_skills.rglob("*")), [], f"aside {flag} must NOT write anything to alice!")

            (bob_skills / ".rig-marketing-skills-ledger.json").unlink()
            self.assertEqual(
                _run_cmd([installer, "--target", "aside", "--apply", "--home", str(home_as), "--json"]).returncode,
                0,
            )
            alice_before = sorted(str(p.relative_to(alice_skills)) for p in alice_skills.rglob("*"))
            (bob_skills / ".rig-marketing-skills-ledger.json").write_text("{corrupt", encoding="utf-8")
            p_as_un = _run_cmd([installer, "--target", "aside", "--uninstall", "--home", str(home_as), "--json"])
            self.assertEqual(p_as_un.returncode, 1)
            self.assertEqual(p_as_un.stderr, "")
            alice_after = sorted(str(p.relative_to(alice_skills)) for p in alice_skills.rglob("*"))
            self.assertEqual(alice_after, alice_before, "Dual-profile aside --uninstall must NOT delete alice!")

            # Positive controls: clean dual-root antigravity & dual-profile aside full lifecycle
            clean_home = tmp_p / "home_clean_multi"
            (clean_home / ".gemini/antigravity/skills").mkdir(parents=True)
            (clean_home / ".aside/u/alice/skills").mkdir(parents=True)
            (clean_home / ".aside/u/bob/skills").mkdir(parents=True)
            for tgt in ("antigravity", "aside"):
                for flag in ("--dry-run", "--apply", "--verify", "--uninstall"):
                    p_ok = _run_cmd([installer, "--target", tgt, flag, "--home", str(clean_home), "--json"])
                    self.assertEqual(p_ok.returncode, 0, f"{tgt} {flag} positive control failed: {p_ok.stdout}")
                    self.assertEqual(p_ok.stderr, "")

    # C2-I4-03
    def test_c2_i4_03_installer_verify_exact_canonical_commands_bots_and_products(self) -> None:
        installer = str(REPO_ROOT / "bin/install-harnesses.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # (a) Rogue slash command injected into claude-code & codex disk + ledger extra_files
            home_cmd = tmp_p / "home_cmd"
            self.assertEqual(
                _run_cmd([installer, "--target", "all", "--apply", "--home", str(home_cmd), "--json"]).returncode,
                0,
            )
            for target, ledger_rel, rogue_rel in (
                ("claude-code", ".claude/skills/.rig-marketing-skills-ledger.json", ".claude/commands/evil.md"),
                ("codex", ".codex/skills/.rig-marketing-skills-ledger.json", ".codex/commands/evil.md"),
            ):
                rogue_p = home_cmd / rogue_rel
                rogue_p.write_text("# Rogue command\n", encoding="utf-8")
                lp = home_cmd / ledger_rel
                ld = json.loads(lp.read_text(encoding="utf-8"))
                ld["extra_files"][rogue_rel] = sha256_file(rogue_p)
                lp.write_text(json.dumps(ld, indent=2) + "\n", encoding="utf-8")
                p_ver = _run_cmd([installer, "--target", target, "--verify", "--home", str(home_cmd), "--json"])
                self.assertEqual(p_ver.returncode, 1, f"{target} --verify must reject rogue {rogue_rel}: {p_ver.stdout}")
                self.assertEqual(p_ver.stderr, "")
                self.assertEqual(json.loads(p_ver.stdout)["status"], "FAIL")

            # (b) Bogus 7 bots in agentsroom library JSON + updated ledger sha256
            home_bots = tmp_p / "home_ar_bots"
            self.assertEqual(
                _run_cmd([installer, "--target", "agentsroom", "--apply", "--home", str(home_bots), "--json"]).returncode,
                0,
            )
            ar_lib_p = home_bots / ".agentsroom/libraries/rig-marketing-skills.json"
            ar_lib = json.loads(ar_lib_p.read_text(encoding="utf-8"))
            ar_lib["bots"] = [{"bot_id": f"bogus-bot-{i}"} for i in range(7)]
            ar_lib_p.write_text(json.dumps(ar_lib, indent=2) + "\n", encoding="utf-8")
            ar_lp = home_bots / ".agentsroom/libraries/.rig-marketing-skills-ledger.json"
            ar_ld = json.loads(ar_lp.read_text(encoding="utf-8"))
            ar_ld["files"]["rig-marketing-skills.json"] = sha256_file(ar_lib_p)
            ar_lp.write_text(json.dumps(ar_ld, indent=2) + "\n", encoding="utf-8")
            p_bots = _run_cmd([installer, "--target", "agentsroom", "--verify", "--home", str(home_bots), "--json"])
            self.assertEqual(p_bots.returncode, 1, f"agentsroom --verify must reject bogus bots: {p_bots.stdout}")
            self.assertEqual(p_bots.stderr, "")
            self.assertEqual(json.loads(p_bots.stdout)["status"], "FAIL")

            # (c) Bogus 14 products in agentsroom library JSON + updated ledger sha256
            home_prods = tmp_p / "home_ar_prods"
            self.assertEqual(
                _run_cmd([installer, "--target", "agentsroom", "--apply", "--home", str(home_prods), "--json"]).returncode,
                0,
            )
            ar_lib_p2 = home_prods / ".agentsroom/libraries/rig-marketing-skills.json"
            ar_lib2 = json.loads(ar_lib_p2.read_text(encoding="utf-8"))
            ar_lib2["products"] = [{"slug": f"bogus-prod-{i}"} for i in range(14)]
            ar_lib_p2.write_text(json.dumps(ar_lib2, indent=2) + "\n", encoding="utf-8")
            ar_lp2 = home_prods / ".agentsroom/libraries/.rig-marketing-skills-ledger.json"
            ar_ld2 = json.loads(ar_lp2.read_text(encoding="utf-8"))
            ar_ld2["files"]["rig-marketing-skills.json"] = sha256_file(ar_lib_p2)
            ar_lp2.write_text(json.dumps(ar_ld2, indent=2) + "\n", encoding="utf-8")
            p_prods = _run_cmd([installer, "--target", "agentsroom", "--verify", "--home", str(home_prods), "--json"])
            self.assertEqual(p_prods.returncode, 1, f"agentsroom --verify must reject bogus products: {p_prods.stdout}")
            self.assertEqual(p_prods.stderr, "")
            self.assertEqual(json.loads(p_prods.stdout)["status"], "FAIL")

            # Positive control: clean --target all --apply + --verify
            home_ok = tmp_p / "home_ok"
            self.assertEqual(
                _run_cmd([installer, "--target", "all", "--apply", "--home", str(home_ok), "--json"]).returncode,
                0,
            )
            p_ok = _run_cmd([installer, "--target", "all", "--verify", "--home", str(home_ok), "--json"])
            self.assertEqual(p_ok.returncode, 0, p_ok.stdout + p_ok.stderr)
            self.assertEqual(p_ok.stderr, "")

    # C2-I5-01
    def test_c2_i5_01_ralph_invalid_preexisting_context_and_zero_mode_out_root(self) -> None:
        ralph_script = str(REPO_ROOT / "scripts/ralph_loop.py")
        verify_script = str(REPO_ROOT / "scripts/verify_order.py")
        src_layers = json.loads((REPO_ROOT / "PATH_CONTRACT.json").read_text(encoding="utf-8"))["layers"]
        next_layer = f"{len(src_layers):02d}_t5_i5_ctx"

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # (a) Valid out_root with invalid pre-existing CONTEXT.md (whitespace, bad UTF-8, 0o000)
            cases: list[tuple[str, bytes, bool]] = [
                ("whitespace", b"   \n\t\n", False),
                ("bad_utf8", b"\xff\xfe\x00bad", False),
            ]
            if os.geteuid() != 0:
                cases.append(("unreadable_000", b"# Valid text but unreadable\n", True))

            for label, raw_bytes, make_zero_mode in cases:
                out_root = tmp_p / f"out_{label}"
                out_root.mkdir(parents=True, exist_ok=True)
                for fname in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "PATH_CONTRACT.json"):
                    shutil.copy2(REPO_ROOT / fname, out_root / fname)
                for dname in ("ralph", "_bmad", "_bmad-output"):
                    shutil.copytree(REPO_ROOT / dname, out_root / dname, symlinks=False)

                contract_p = out_root / "PATH_CONTRACT.json"
                progress_p = out_root / "ralph/progress.txt"
                orig_contract = contract_p.read_bytes()
                orig_progress = progress_p.read_bytes()

                ctx_p = out_root / "ralph/layers" / next_layer / "CONTEXT.md"
                ctx_p.parent.mkdir(parents=True, exist_ok=True)
                ctx_p.write_bytes(raw_bytes)
                try:
                    if make_zero_mode:
                        os.chmod(ctx_p, 0o000)
                    p = _run_py(
                        [
                            ralph_script,
                            "--record-step",
                            "--root",
                            str(REPO_ROOT),
                            "--out-root",
                            str(out_root),
                            "--layer",
                            next_layer,
                            "--summary",
                            f"Test invalid context {label}",
                            "--json",
                        ]
                    )
                    self.assertEqual(p.returncode, 1, f"{label} must fail: {p.stdout} {p.stderr}")
                    self.assertEqual(p.stderr, "")
                    data = json.loads(p.stdout)
                    self.assertEqual(data["status"], "FAIL")
                    self.assertIs(data["recorded"], False)
                    self.assertIs(data["gate_d"]["send_executed"], False)
                    self.assertEqual(contract_p.read_bytes(), orig_contract, f"{label}: PATH_CONTRACT mutated")
                    self.assertEqual(progress_p.read_bytes(), orig_progress, f"{label}: progress.txt mutated")
                finally:
                    if make_zero_mode:
                        os.chmod(ctx_p, 0o600)

                pv = _run_py([verify_script, "--root", str(out_root), "--json"])
                self.assertEqual(pv.returncode, 0, f"{label}: verify_order must still PASS: {pv.stdout}")

            # (b) 0o000 --out-root returns structured FAIL JSON with empty stderr
            if os.geteuid() != 0:
                zero_out = tmp_p / "out_zero_000"
                zero_out.mkdir(parents=True, exist_ok=True)
                try:
                    os.chmod(zero_out, 0o000)
                    p_zero = _run_py(
                        [
                            ralph_script,
                            "--record-step",
                            "--root",
                            str(REPO_ROOT),
                            "--out-root",
                            str(zero_out),
                            "--layer",
                            next_layer,
                            "--summary",
                            "Zero mode out-root",
                            "--json",
                        ]
                    )
                    self.assertEqual(p_zero.returncode, 1)
                    self.assertEqual(p_zero.stderr, "")
                    dz = json.loads(p_zero.stdout)
                    self.assertEqual(dz["status"], "FAIL")
                    self.assertIs(dz["recorded"], False)
                    self.assertIs(dz["gate_d"]["send_executed"], False)
                finally:
                    os.chmod(zero_out, 0o700)

            # Positive control: pre-existing valid UTF-8 non-empty CONTEXT.md succeeds
            out_ok = tmp_p / "out_ok"
            out_ok.mkdir(parents=True, exist_ok=True)
            for fname in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "PATH_CONTRACT.json"):
                shutil.copy2(REPO_ROOT / fname, out_ok / fname)
            for dname in ("ralph", "_bmad", "_bmad-output"):
                shutil.copytree(REPO_ROOT / dname, out_ok / dname, symlinks=False)
            ok_ctx = out_ok / "ralph/layers" / next_layer / "CONTEXT.md"
            ok_ctx.parent.mkdir(parents=True, exist_ok=True)
            ok_ctx.write_text("# Valid Pre-existing Context\n\nReady.\n", encoding="utf-8")
            p_ok = _run_py(
                [
                    ralph_script,
                    "--record-step",
                    "--root",
                    str(REPO_ROOT),
                    "--out-root",
                    str(out_ok),
                    "--layer",
                    next_layer,
                    "--summary",
                    "Valid pre-existing context test",
                    "--json",
                ]
            )
            self.assertEqual(p_ok.returncode, 0, p_ok.stdout + p_ok.stderr)
            self.assertEqual(p_ok.stderr, "")
            self.assertIs(json.loads(p_ok.stdout)["recorded"], True)
            self.assertEqual(_run_py([verify_script, "--root", str(out_ok), "--json"]).returncode, 0)

    # C2-I5-02
    def test_c2_i5_02_fail_closed_os_walk_across_all_five_scanners(self) -> None:
        installer = str(REPO_ROOT / "bin/install-harnesses.sh")
        verify_order_script = str(REPO_ROOT / "scripts/verify_order.py")
        verify_bmad_script = str(REPO_ROOT / "scripts/verify_bmad.py")
        ralph_script = str(REPO_ROOT / "scripts/ralph_loop.py")
        src_layers = json.loads((REPO_ROOT / "PATH_CONTRACT.json").read_text(encoding="utf-8"))["layers"]
        next_layer = f"{len(src_layers):02d}_t5_i5_walk"

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            if os.geteuid() != 0:
                # (a) Aside installed skills tree with symlink inside 0o000 subdir
                home_aside = tmp_p / "home_aside"
                self.assertEqual(
                    _run_cmd([installer, "--target", "aside", "--apply", "--home", str(home_aside), "--json"]).returncode,
                    0,
                )
                aside_hidden = home_aside / ".aside/u/default/skills/hidden_000"
                aside_hidden.mkdir(parents=True, exist_ok=True)
                os.symlink("/etc/hosts", aside_hidden / "evil_link")
                try:
                    os.chmod(aside_hidden, 0o000)
                    for flag in ("--verify", "--apply"):
                        p = _run_cmd([installer, "--target", "aside", flag, "--home", str(home_aside), "--json"])
                        self.assertEqual(p.returncode, 1, f"aside {flag} must fail closed on 0o000 dir: {p.stdout}")
                        self.assertEqual(p.stderr, "")
                        self.assertEqual(json.loads(p.stdout)["status"], "FAIL")
                finally:
                    os.chmod(aside_hidden, 0o700)

                # (b) Installer source skill tree with symlink inside 0o000 subdir (--mode full --apply)
                repo_src = tmp_p / "repo_src"
                shutil.copytree(REPO_ROOT / "skills", repo_src / "skills", symlinks=False)
                shutil.copytree(REPO_ROOT / "adapters", repo_src / "adapters", symlinks=False)
                shutil.copytree(REPO_ROOT / "products", repo_src / "products", symlinks=False)
                shutil.copytree(REPO_ROOT / "grokobot", repo_src / "grokobot", symlinks=False)
                for fname in ("index.json", "catalog-copy.json"):
                    shutil.copy2(REPO_ROOT / fname, repo_src / fname)
                src_hidden = repo_src / "skills/seo/hidden_000"
                src_hidden.mkdir(parents=True, exist_ok=True)
                os.symlink("/etc/hosts", src_hidden / "evil_link")
                home_src = tmp_p / "home_src"
                try:
                    os.chmod(src_hidden, 0o000)
                    p = _run_cmd(
                        [
                            installer,
                            "--target",
                            "aside",
                            "--mode",
                            "full",
                            "--apply",
                            "--root",
                            str(repo_src),
                            "--home",
                            str(home_src),
                            "--json",
                        ]
                    )
                    self.assertEqual(p.returncode, 1, f"installer full apply must fail closed: {p.stdout}")
                    self.assertEqual(p.stderr, "")
                    self.assertEqual(json.loads(p.stdout)["status"], "FAIL")
                finally:
                    os.chmod(src_hidden, 0o700)

                # (c) verify_order.py + ralph_loop.py --verify with 0o000 subdir in ralph/
                repo_ralph = tmp_p / "repo_ralph"
                repo_ralph.mkdir(parents=True, exist_ok=True)
                for fname in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "PATH_CONTRACT.json"):
                    shutil.copy2(REPO_ROOT / fname, repo_ralph / fname)
                for dname in ("ralph", "_bmad", "_bmad-output"):
                    shutil.copytree(REPO_ROOT / dname, repo_ralph / dname, symlinks=False)
                ralph_hidden = repo_ralph / "ralph/hidden_000"
                ralph_hidden.mkdir(parents=True, exist_ok=True)
                os.symlink("/etc/hosts", ralph_hidden / "evil_link")
                try:
                    os.chmod(ralph_hidden, 0o000)
                    p_vo = _run_py([verify_order_script, "--root", str(repo_ralph), "--json"])
                    self.assertEqual(p_vo.returncode, 1, f"verify_order must fail closed: {p_vo.stdout}")
                    self.assertEqual(p_vo.stderr, "")
                    self.assertEqual(json.loads(p_vo.stdout)["status"], "FAIL")

                    p_rl = _run_py([ralph_script, "--verify", "--root", str(repo_ralph), "--json"])
                    self.assertEqual(p_rl.returncode, 1, f"ralph_loop --verify must fail closed: {p_rl.stdout}")
                    self.assertEqual(p_rl.stderr, "")
                    self.assertEqual(json.loads(p_rl.stdout)["status"], "FAIL")
                finally:
                    os.chmod(ralph_hidden, 0o700)

                # (d) verify_bmad.py with 0o000 subdir in _bmad/
                repo_bmad = tmp_p / "repo_bmad"
                _copy_minimal_bmad_repo(repo_bmad)
                bmad_hidden = repo_bmad / "_bmad/hidden_000"
                bmad_hidden.mkdir(parents=True, exist_ok=True)
                os.symlink("/etc/hosts", bmad_hidden / "evil_link")
                try:
                    os.chmod(bmad_hidden, 0o000)
                    p_bm = _run_py([verify_bmad_script, "--root", str(repo_bmad), "--json"])
                    self.assertEqual(p_bm.returncode, 1, f"verify_bmad must fail closed: {p_bm.stdout}")
                    self.assertEqual(p_bm.stderr, "")
                    self.assertEqual(json.loads(p_bm.stdout)["status"], "FAIL")
                finally:
                    os.chmod(bmad_hidden, 0o700)

                # (e) ralph_loop.py --record-step bootstrap with 0o000 subdir in pre-existing out_root
                boot_out = tmp_p / "boot_out"
                boot_hidden = boot_out / "hidden_000"
                boot_hidden.mkdir(parents=True, exist_ok=True)
                os.symlink("/etc/hosts", boot_hidden / "evil_link")
                try:
                    os.chmod(boot_hidden, 0o000)
                    p_boot = _run_py(
                        [
                            ralph_script,
                            "--record-step",
                            "--root",
                            str(REPO_ROOT),
                            "--out-root",
                            str(boot_out),
                            "--layer",
                            next_layer,
                            "--summary",
                            "Bootstrap hidden symlink test",
                            "--json",
                        ]
                    )
                    self.assertEqual(p_boot.returncode, 1, f"ralph bootstrap must fail closed: {p_boot.stdout}")
                    self.assertEqual(p_boot.stderr, "")
                    d_boot = json.loads(p_boot.stdout)
                    self.assertEqual(d_boot["status"], "FAIL")
                    self.assertIs(d_boot["recorded"], False)
                finally:
                    os.chmod(boot_hidden, 0o700)

            # Positive controls on clean live repo
            self.assertEqual(_run_py([verify_order_script, "--json"]).returncode, 0)
            self.assertEqual(_run_py([verify_bmad_script, "--json"]).returncode, 0)
            self.assertEqual(_run_py([ralph_script, "--verify", "--json"]).returncode, 0)

    # C2-I5-03
    def test_c2_i5_03_zero_mode_root_structured_json_across_all_validators(self) -> None:
        cmds = [
            [str(REPO_ROOT / "scripts/validate_registry.py"), "--json"],
            [str(REPO_ROOT / "scripts/verify_bmad.py"), "--json"],
            [str(REPO_ROOT / "scripts/verify_order.py"), "--json"],
            [str(REPO_ROOT / "scripts/ralph_loop.py"), "--verify", "--json"],
        ]
        if os.geteuid() != 0:
            with tempfile.TemporaryDirectory() as tmp:
                zero_root = Path(tmp) / "zero_root"
                zero_root.mkdir(parents=True, exist_ok=True)
                try:
                    os.chmod(zero_root, 0o000)
                    for base_cmd in cmds:
                        p = _run_py([*base_cmd, "--root", str(zero_root)])
                        self.assertEqual(p.returncode, 1, f"{base_cmd[0]} must exit 1 on 0o000 root")
                        self.assertEqual(p.stderr, "", f"{base_cmd[0]} must keep stderr empty on 0o000 root: {p.stderr}")
                        data = json.loads(p.stdout)
                        self.assertEqual(data["status"], "FAIL")
                        self.assertTrue(data["errors"])
                finally:
                    os.chmod(zero_root, 0o700)

        # Positive controls on live repo
        for base_cmd in cmds:
            p = _run_py(base_cmd)
            self.assertEqual(p.returncode, 0, f"{base_cmd[0]} must pass on live repo: {p.stdout} {p.stderr}")
            self.assertEqual(p.stderr, "")
            self.assertEqual(json.loads(p.stdout)["status"], "PASS")

    # C2-I5-04
    def test_c2_i5_04_home_symlink_ancestor_parity_and_exact_ledger_sets(self) -> None:
        installer = str(REPO_ROOT / "bin/install-harnesses.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)

            # (a) --home <sym_to_regfile>/subhome and <dangling_sym>/subhome fail BOTH --dry-run and --apply
            reg_file = tmp_p / "regular.txt"
            reg_file.write_text("file\n", encoding="utf-8")
            sym_to_file = tmp_p / "sym_to_file"
            os.symlink(reg_file, sym_to_file)
            dangling_sym = tmp_p / "dangling_sym"
            os.symlink(tmp_p / "nonexistent_target", dangling_sym)

            for bad_home in (sym_to_file / "subhome", dangling_sym / "subhome"):
                for mode_flag in ("--dry-run", "--apply"):
                    p = _run_cmd([installer, "--target", "antigravity", mode_flag, "--home", str(bad_home), "--json"])
                    self.assertEqual(
                        p.returncode,
                        1,
                        f"{bad_home} {mode_flag} must fail closed: {p.stdout} {p.stderr}",
                    )
                    self.assertEqual(p.stderr, "")
                    self.assertEqual(json.loads(p.stdout)["status"], "FAIL")

            # (b) Rogue entry in ledger["files"] fails --verify across ALL 5 targets
            home_rogue = tmp_p / "home_rogue_files"
            self.assertEqual(
                _run_cmd([installer, "--target", "all", "--apply", "--home", str(home_rogue), "--json"]).returncode,
                0,
            )
            target_roots = [
                ("antigravity", home_rogue / ".gemini/config/skills"),
                ("aside", home_rogue / ".aside/u/default/skills"),
                ("claude-code", home_rogue / ".claude/skills"),
                ("agentsroom", home_rogue / ".agentsroom/libraries"),
                ("codex", home_rogue / ".codex/skills"),
            ]
            for target, root_dir in target_roots:
                rogue_file = root_dir / "rogue_evil.txt"
                rogue_file.write_text("evil\n", encoding="utf-8")
                rogue_sha = sha256_file(rogue_file)
                lp = root_dir / ".rig-marketing-skills-ledger.json"
                ld = json.loads(lp.read_text(encoding="utf-8"))
                ld["files"]["rogue_evil.txt"] = rogue_sha
                if target == "codex":
                    mirror_rogue = home_rogue / ".agents/skills/rogue_evil.txt"
                    mirror_rogue.write_text("evil\n", encoding="utf-8")
                    ld["extra_files"][".agents/skills/rogue_evil.txt"] = rogue_sha
                lp.write_text(json.dumps(ld, indent=2) + "\n", encoding="utf-8")
                p_ver = _run_cmd([installer, "--target", target, "--verify", "--home", str(home_rogue), "--json"])
                self.assertEqual(
                    p_ver.returncode,
                    1,
                    f"{target} --verify must reject rogue ledger['files'] entry: {p_ver.stdout}",
                )
                self.assertEqual(p_ver.stderr, "")
                self.assertEqual(json.loads(p_ver.stdout)["status"], "FAIL")

            # (c) Rogue .codex/agents/evil.sh and .agents/skills/evil_skill/evil.md in codex extra_files
            for label, rogue_rel in (
                ("codex_agent_sh", ".codex/agents/evil.sh"),
                ("codex_mirror_skill", ".agents/skills/evil_skill/evil.md"),
            ):
                home_cx = tmp_p / f"home_{label}"
                self.assertEqual(
                    _run_cmd([installer, "--target", "codex", "--apply", "--home", str(home_cx), "--json"]).returncode,
                    0,
                )
                rogue_p = home_cx / rogue_rel
                rogue_p.parent.mkdir(parents=True, exist_ok=True)
                rogue_p.write_text("# rogue\n", encoding="utf-8")
                lp = home_cx / ".codex/skills/.rig-marketing-skills-ledger.json"
                ld = json.loads(lp.read_text(encoding="utf-8"))
                ld["extra_files"][rogue_rel] = sha256_file(rogue_p)
                lp.write_text(json.dumps(ld, indent=2) + "\n", encoding="utf-8")
                p_cx = _run_cmd([installer, "--target", "codex", "--verify", "--home", str(home_cx), "--json"])
                self.assertEqual(
                    p_cx.returncode,
                    1,
                    f"codex --verify must reject rogue extra_file {rogue_rel}: {p_cx.stdout}",
                )
                self.assertEqual(p_cx.stderr, "")
                self.assertEqual(json.loads(p_cx.stdout)["status"], "FAIL")

            # (d) Positive controls: valid symlinked dir ancestor above --home + clean slim & full lifecycle
            real_dir = tmp_p / "real_parent_dir"
            real_dir.mkdir(parents=True, exist_ok=True)
            sym_to_dir = tmp_p / "sym_to_dir"
            os.symlink(real_dir, sym_to_dir)
            sym_home = sym_to_dir / "subhome"
            for flag in ("--dry-run", "--apply"):
                p_sym = _run_cmd([installer, "--target", "antigravity", flag, "--home", str(sym_home), "--json"])
                self.assertEqual(p_sym.returncode, 0, f"valid dir symlink ancestor must pass {flag}: {p_sym.stdout}")
                self.assertEqual(p_sym.stderr, "")

            for mode in ("slim", "full"):
                home_clean = tmp_p / f"home_clean_{mode}"
                for flag in ("--dry-run", "--apply", "--verify", "--uninstall"):
                    cmd = [installer, "--target", "all", flag, "--home", str(home_clean), "--json"]
                    if flag in ("--dry-run", "--apply"):
                        cmd.extend(["--mode", mode])
                    p_c = _run_cmd(cmd)
                    self.assertEqual(p_c.returncode, 0, f"mode={mode} {flag} failed: {p_c.stdout} {p_c.stderr}")
                    self.assertEqual(p_c.stderr, "")

    # C2-I6-01
    def test_c2_i6_01_ralph_loop_out_root_dangling_and_file_symlink_ancestors_blocked(self) -> None:
        ralph_script = str(REPO_ROOT / "scripts/ralph_loop.py")
        verify_order_script = str(REPO_ROOT / "scripts/verify_order.py")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            outside_nonexistent = tmp_p / "outside_secret_target"
            dangling_sym = tmp_p / "dangling_sym"
            os.symlink(outside_nonexistent, dangling_sym)

            reg_file = tmp_p / "regular.txt"
            reg_file.write_text("file\n", encoding="utf-8")
            sym_to_regfile = tmp_p / "sym_to_regfile"
            os.symlink(reg_file, sym_to_regfile)

            loop_a = tmp_p / "loop_a"
            loop_b = tmp_p / "loop_b"
            os.symlink(loop_b, loop_a)
            os.symlink(loop_a, loop_b)

            bad_out_roots = [
                dangling_sym / "sub",
                dangling_sym / "nested" / "sub",
                sym_to_regfile / "sub",
                reg_file / "sub",
                loop_a / "sub",
            ]
            for bad_out in bad_out_roots:
                p = _run_py([
                    ralph_script,
                    "--record-step",
                    "--root",
                    str(REPO_ROOT),
                    "--out-root",
                    str(bad_out),
                    "--layer",
                    "03_deep_i6",
                    "--summary",
                    "adversarial out-root test",
                    "--json",
                ])
                self.assertEqual(p.returncode, 1, f"Must reject --out-root {bad_out}: {p.stdout} {p.stderr}")
                self.assertEqual(p.stderr, "")
                doc = json.loads(p.stdout)
                self.assertEqual(doc["status"], "FAIL")
                self.assertIs(doc["recorded"], False)
                self.assertIs(doc["gate_d"]["send_executed"], False)
                self.assertFalse(
                    outside_nonexistent.exists(),
                    f"Dangling symlink target must NEVER be materialized for {bad_out}",
                )

            # Positive control: valid symlink to an existing directory ancestor passes cleanly
            real_parent = tmp_p / "real_parent_dir"
            real_parent.mkdir(parents=True, exist_ok=True)
            sym_to_existing_dir = tmp_p / "sym_to_existing_dir"
            os.symlink(real_parent, sym_to_existing_dir)
            good_out = sym_to_existing_dir / "sub"
            p_ok = _run_py([
                ralph_script,
                "--record-step",
                "--root",
                str(REPO_ROOT),
                "--out-root",
                str(good_out),
                "--layer",
                "03_deep_i6",
                "--summary",
                "positive control through directory symlink",
                "--json",
            ])
            self.assertEqual(p_ok.returncode, 0, f"Valid dir symlink ancestor must pass: {p_ok.stdout} {p_ok.stderr}")
            self.assertEqual(p_ok.stderr, "")
            doc_ok = json.loads(p_ok.stdout)
            self.assertEqual(doc_ok["status"], "PASS")
            self.assertIs(doc_ok["recorded"], True)
            self.assertIs(doc_ok["gate_d"]["send_executed"], False)
            p_ver = _run_py([verify_order_script, "--root", str(good_out), "--json"])
            self.assertEqual(p_ver.returncode, 0, p_ver.stdout + p_ver.stderr)
            self.assertEqual(json.loads(p_ver.stdout)["status"], "PASS")

    # C2-I6-02
    def test_c2_i6_02_installer_write_permission_preflight_atomic_across_apply_dry_run_uninstall(self) -> None:
        installer = str(REPO_ROOT / "bin/install-harnesses.sh")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            if os.geteuid() != 0:
                # (a) Codex with 0o444 ~/.codex/AGENTS.md: both --dry-run and --apply fail with 0 files written
                home_cx = tmp_p / "home_codex_ro"
                agents_md = home_cx / ".codex/AGENTS.md"
                agents_md.parent.mkdir(parents=True, exist_ok=True)
                orig_agents = "# User custom codex instructions\n"
                agents_md.write_text(orig_agents, encoding="utf-8")
                try:
                    os.chmod(agents_md, 0o444)
                    for flag in ("--dry-run", "--apply"):
                        p = _run_cmd([installer, "--target", "codex", flag, "--home", str(home_cx), "--json"])
                        self.assertEqual(p.returncode, 1, f"codex {flag} must fail on 0o444 AGENTS.md: {p.stdout}")
                        self.assertEqual(p.stderr, "")
                        self.assertEqual(json.loads(p.stdout)["status"], "FAIL")
                        for check_dir in (
                            home_cx / ".codex/skills",
                            home_cx / ".agents/skills",
                            home_cx / ".codex/agents",
                            home_cx / ".codex/commands",
                        ):
                            self.assertFalse(
                                check_dir.exists(),
                                f"codex {flag} must write 0 files before failing on 0o444 AGENTS.md ({check_dir})",
                            )
                        self.assertEqual(agents_md.read_text(encoding="utf-8"), orig_agents)
                finally:
                    os.chmod(agents_md, 0o600)

                # Positive recovery on codex after restoring 0o600
                for flag in ("--dry-run", "--apply", "--verify"):
                    p_rec = _run_cmd([installer, "--target", "codex", flag, "--home", str(home_cx), "--json"])
                    self.assertEqual(p_rec.returncode, 0, f"codex recovery {flag} failed: {p_rec.stdout}")
                    self.assertEqual(p_rec.stderr, "")

                # (b) Installed codex with user notes + managed block in 0o444 AGENTS.md: --uninstall deletes 0 files
                before_files = sorted(
                    str(p.relative_to(home_cx)) for p in home_cx.rglob("*") if p.is_file()
                )
                agents_before_un = agents_md.read_bytes()
                try:
                    os.chmod(agents_md, 0o444)
                    p_un = _run_cmd([installer, "--target", "codex", "--uninstall", "--home", str(home_cx), "--json"])
                    self.assertEqual(p_un.returncode, 1, f"codex --uninstall must fail on 0o444 AGENTS.md: {p_un.stdout}")
                    self.assertEqual(p_un.stderr, "")
                    doc_un = json.loads(p_un.stdout)
                    self.assertEqual(doc_un["status"], "FAIL")
                    self.assertEqual(doc_un["results"][0]["removed_count"], 0)
                    after_files = sorted(
                        str(p.relative_to(home_cx)) for p in home_cx.rglob("*") if p.is_file()
                    )
                    self.assertEqual(after_files, before_files, "codex --uninstall must delete 0 files on Phase-1 failure")
                    self.assertEqual(agents_md.read_bytes(), agents_before_un)
                finally:
                    os.chmod(agents_md, 0o600)

                # Positive recovery: uninstall succeeds cleanly after restoring 0o600 and preserves user notes
                p_un_ok = _run_cmd([installer, "--target", "codex", "--uninstall", "--home", str(home_cx), "--json"])
                self.assertEqual(p_un_ok.returncode, 0, p_un_ok.stdout + p_un_ok.stderr)
                self.assertEqual(p_un_ok.stderr, "")
                self.assertEqual(agents_md.read_text(encoding="utf-8").strip(), orig_agents.strip())

                # (c) Claude Code with 0o500 ~/.claude/commands: both --dry-run and --apply fail with 0 skills written
                home_cc = tmp_p / "home_cc_ro"
                cc_cmds = home_cc / ".claude/commands"
                cc_cmds.mkdir(parents=True, exist_ok=True)
                try:
                    os.chmod(cc_cmds, 0o500)
                    for flag in ("--dry-run", "--apply"):
                        p = _run_cmd([installer, "--target", "claude-code", flag, "--home", str(home_cc), "--json"])
                        self.assertEqual(p.returncode, 1, f"claude-code {flag} must fail on 0o500 commands: {p.stdout}")
                        self.assertEqual(p.stderr, "")
                        self.assertEqual(json.loads(p.stdout)["status"], "FAIL")
                        self.assertFalse(
                            (home_cc / ".claude/skills").exists(),
                            f"claude-code {flag} must write 0 files under .claude/skills on 0o500 commands",
                        )
                finally:
                    os.chmod(cc_cmds, 0o700)

                for flag in ("--dry-run", "--apply", "--verify", "--uninstall"):
                    p_cc = _run_cmd([installer, "--target", "claude-code", flag, "--home", str(home_cc), "--json"])
                    self.assertEqual(p_cc.returncode, 0, f"claude-code recovery {flag} failed: {p_cc.stdout}")
                    self.assertEqual(p_cc.stderr, "")

                # (d) Dual-root Antigravity with 0o444 root-2 ledger: both --dry-run and --apply fail atomically
                home_ag = tmp_p / "home_ag_dual"
                (home_ag / ".gemini/antigravity").mkdir(parents=True, exist_ok=True)
                self.assertEqual(
                    _run_cmd([installer, "--target", "antigravity", "--apply", "--home", str(home_ag), "--json"]).returncode,
                    0,
                )
                r2_ledger = home_ag / ".gemini/antigravity/skills/.rig-marketing-skills-ledger.json"
                r1_ledger = home_ag / ".gemini/config/skills/.rig-marketing-skills-ledger.json"
                r1_ledger_before = r1_ledger.read_bytes()
                try:
                    os.chmod(r2_ledger, 0o444)
                    for flag in ("--dry-run", "--apply"):
                        p = _run_cmd([installer, "--target", "antigravity", flag, "--home", str(home_ag), "--json"])
                        self.assertEqual(p.returncode, 1, f"antigravity {flag} must fail on 0o444 root-2 ledger: {p.stdout}")
                        self.assertEqual(p.stderr, "")
                        self.assertEqual(json.loads(p.stdout)["status"], "FAIL")
                        self.assertEqual(r1_ledger.read_bytes(), r1_ledger_before)
                finally:
                    os.chmod(r2_ledger, 0o600)

                # (e) 0o500 --home across ALL 5 concrete targets fails BOTH --dry-run and --apply
                home_ro = tmp_p / "home_all_ro"
                home_ro.mkdir(parents=True, exist_ok=True)
                try:
                    os.chmod(home_ro, 0o500)
                    for target in ("antigravity", "aside", "claude-code", "agentsroom", "codex"):
                        for flag in ("--dry-run", "--apply"):
                            p = _run_cmd([installer, "--target", target, flag, "--home", str(home_ro), "--json"])
                            self.assertEqual(
                                p.returncode,
                                1,
                                f"{target} {flag} must fail on 0o500 --home: {p.stdout}",
                            )
                            self.assertEqual(p.stderr, "")
                            self.assertEqual(json.loads(p.stdout)["status"], "FAIL")
                finally:
                    os.chmod(home_ro, 0o700)

                # (f) Stale ledger cleanup preflight: full -> slim downgrade fails atomically if stale parent dir is 0o500
                home_stale = tmp_p / "home_stale_ro"
                self.assertEqual(
                    _run_cmd([
                        installer, "--target", "antigravity", "--mode", "full",
                        "--apply", "--home", str(home_stale), "--json",
                    ]).returncode,
                    0,
                )
                stale_dir = home_stale / ".gemini/config/skills/static-ads"
                self.assertTrue((stale_dir / "generate.sh").is_file())
                stale_ledger = home_stale / ".gemini/config/skills/.rig-marketing-skills-ledger.json"
                stale_ledger_before = stale_ledger.read_bytes()
                try:
                    os.chmod(stale_dir, 0o500)
                    for flag in ("--dry-run", "--apply"):
                        p_st = _run_cmd([
                            installer, "--target", "antigravity", "--mode", "slim",
                            flag, "--home", str(home_stale), "--json",
                        ])
                        self.assertEqual(p_st.returncode, 1, f"full->slim {flag} must fail on 0o500 stale dir: {p_st.stdout}")
                        self.assertEqual(p_st.stderr, "")
                        self.assertEqual(json.loads(p_st.stdout)["status"], "FAIL")
                        self.assertEqual(stale_ledger.read_bytes(), stale_ledger_before)
                finally:
                    os.chmod(stale_dir, 0o700)

                p_st_ok = _run_cmd([
                    installer, "--target", "antigravity", "--mode", "slim",
                    "--apply", "--home", str(home_stale), "--json",
                ])
                self.assertEqual(p_st_ok.returncode, 0, p_st_ok.stdout + p_st_ok.stderr)
                self.assertFalse((stale_dir / "generate.sh").exists())

                # Positive control: restoring 0o700 allows full lifecycle across all targets
                for flag in ("--dry-run", "--apply", "--verify", "--uninstall"):
                    p_all = _run_cmd([installer, "--target", "all", flag, "--home", str(home_ro), "--json"])
                    self.assertEqual(p_all.returncode, 0, f"all recovery {flag} failed: {p_all.stdout}")
                    self.assertEqual(p_all.stderr, "")

    # C2-I7-01
    def test_c2_i7_01_ralph_loop_dotdot_after_missing_component_and_trailing_dot_blocked(self) -> None:
        ralph_script = str(REPO_ROOT / "scripts/ralph_loop.py")
        verify_order_script = str(REPO_ROOT / "scripts/verify_order.py")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            outside = tmp_p / "outside_secret_i7"
            dang = tmp_p / "dang"
            os.symlink(outside, dang)

            real_target = tmp_p / "real_target"
            real_target.mkdir(parents=True, exist_ok=True)
            sym_real = tmp_p / "sym_real"
            os.symlink(real_target, sym_real)

            existing_sub = tmp_p / "existing_sub"
            existing_sub.mkdir(parents=True, exist_ok=True)

            bad_out_roots = [
                f"{tmp_p}/nonexistent/../dang/sub",
                f"{tmp_p}/nonexistent/../dang",
                f"{tmp_p}/nonexistent/../sym_real",
                f"{tmp_p}/nonexistent/../sym_real/.",
                f"{tmp_p}/nonexistent/..",
                f"{tmp_p}/sym_real/.",
                f"{tmp_p}/existing_sub/../dang/sub",
                f"{tmp_p}/existing_sub/../sym_real",
            ]
            for bad_out in bad_out_roots:
                p = _run_py([
                    ralph_script,
                    "--record-step",
                    "--root",
                    str(REPO_ROOT),
                    "--out-root",
                    bad_out,
                    "--layer",
                    "03_i7_dotdot",
                    "--summary",
                    "adversarial dotdot probe",
                    "--json",
                ])
                self.assertEqual(p.returncode, 1, f"Must reject --out-root {bad_out}: {p.stdout} {p.stderr}")
                self.assertEqual(p.stderr, "")
                doc = json.loads(p.stdout)
                self.assertEqual(doc["status"], "FAIL")
                self.assertIs(doc["recorded"], False)
                self.assertIs(doc["gate_d"]["send_executed"], False)
                self.assertFalse(
                    outside.exists(),
                    f"Dangling target must NEVER be materialized for {bad_out}",
                )
                self.assertEqual(
                    list(real_target.iterdir()),
                    [],
                    f"Real symlink target must remain empty for {bad_out}",
                )

            if os.geteuid() != 0:
                locked_dir = tmp_p / "locked_000"
                locked_dir.mkdir(parents=True, exist_ok=True)
                try:
                    os.chmod(locked_dir, 0o000)
                    p_lock = _run_py([
                        ralph_script,
                        "--record-step",
                        "--root",
                        str(REPO_ROOT),
                        "--out-root",
                        str(locked_dir / "sub"),
                        "--layer",
                        "03_i7_dotdot",
                        "--summary",
                        "locked ancestor probe",
                        "--json",
                    ])
                    self.assertEqual(p_lock.returncode, 1, f"Must reject 0o000 ancestor: {p_lock.stdout}")
                    self.assertEqual(p_lock.stderr, "")
                    doc_lock = json.loads(p_lock.stdout)
                    self.assertEqual(doc_lock["status"], "FAIL")
                    self.assertIs(doc_lock["recorded"], False)
                    self.assertIs(doc_lock["gate_d"]["send_executed"], False)
                finally:
                    os.chmod(locked_dir, 0o700)

            # Positive control 1: valid symlink to existing dir ancestor + sub
            good_sym_sub = sym_real / "sub"
            p_ok1 = _run_py([
                ralph_script,
                "--record-step",
                "--root",
                str(REPO_ROOT),
                "--out-root",
                str(good_sym_sub),
                "--layer",
                "03_i7_dotdot",
                "--summary",
                "positive symlink ancestor control",
                "--json",
            ])
            self.assertEqual(p_ok1.returncode, 0, p_ok1.stdout + p_ok1.stderr)
            self.assertEqual(p_ok1.stderr, "")
            doc_ok1 = json.loads(p_ok1.stdout)
            self.assertEqual(doc_ok1["status"], "PASS")
            self.assertIs(doc_ok1["recorded"], True)
            self.assertIs(doc_ok1["gate_d"]["send_executed"], False)
            p_ver1 = _run_py([verify_order_script, "--root", str(good_sym_sub), "--json"])
            self.assertEqual(p_ver1.returncode, 0, p_ver1.stdout + p_ver1.stderr)
            self.assertEqual(json.loads(p_ver1.stdout)["status"], "PASS")

            # Positive control 2: relative ../valid_out from an existing CWD
            p_ok2 = _run_py(
                [
                    ralph_script,
                    "--record-step",
                    "--root",
                    str(REPO_ROOT),
                    "--out-root",
                    "../valid_rel_out",
                    "--layer",
                    "03_i7_dotdot",
                    "--summary",
                    "positive relative out-root control",
                    "--json",
                ],
                cwd=existing_sub,
            )
            self.assertEqual(p_ok2.returncode, 0, p_ok2.stdout + p_ok2.stderr)
            self.assertEqual(p_ok2.stderr, "")
            doc_ok2 = json.loads(p_ok2.stdout)
            self.assertEqual(doc_ok2["status"], "PASS")
            self.assertIs(doc_ok2["recorded"], True)
            self.assertIs(doc_ok2["gate_d"]["send_executed"], False)
            p_ver2 = _run_py([verify_order_script, "--root", str(tmp_p / "valid_rel_out"), "--json"])
            self.assertEqual(p_ver2.returncode, 0, p_ver2.stdout + p_ver2.stderr)
            self.assertEqual(json.loads(p_ver2.stdout)["status"], "PASS")

    # C2-I7-02
    def test_c2_i7_02_ralph_loop_bootstrap_write_permission_preflight_atomic_and_recoverable(self) -> None:
        ralph_script = str(REPO_ROOT / "scripts/ralph_loop.py")
        verify_order_script = str(REPO_ROOT / "scripts/verify_order.py")
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            if os.geteuid() != 0:
                # (a) Pre-existing out-root with 0o444 ralph/PRD.md -> fails atomically with 0 files written, then recovers
                out_a = tmp_p / "pre_ro_file"
                prd_a = out_a / "ralph/PRD.md"
                prd_a.parent.mkdir(parents=True, exist_ok=True)
                prd_a.write_text("stale\n", encoding="utf-8")
                try:
                    os.chmod(prd_a, 0o444)
                    p_a = _run_py([
                        ralph_script,
                        "--record-step",
                        "--root",
                        str(REPO_ROOT),
                        "--out-root",
                        str(out_a),
                        "--layer",
                        "03_i7_perm",
                        "--summary",
                        "ro file preflight test",
                        "--json",
                    ])
                    self.assertEqual(p_a.returncode, 1, f"Must fail on 0o444 ralph/PRD.md: {p_a.stdout}")
                    self.assertEqual(p_a.stderr, "")
                    doc_a = json.loads(p_a.stdout)
                    self.assertEqual(doc_a["status"], "FAIL")
                    self.assertIs(doc_a["recorded"], False)
                    self.assertIs(doc_a["gate_d"]["send_executed"], False)
                    for root_file in ("PATH_CONTRACT.json", "AGENTS.md", "CLAUDE.md", "GEMINI.md"):
                        self.assertFalse(
                            (out_a / root_file).exists(),
                            f"{root_file} must NOT be written on preflight failure",
                        )
                    self.assertEqual(prd_a.read_text(encoding="utf-8"), "stale\n")
                finally:
                    os.chmod(prd_a, 0o600)

                p_a_rec = _run_py([
                    ralph_script,
                    "--record-step",
                    "--root",
                    str(REPO_ROOT),
                    "--out-root",
                    str(out_a),
                    "--layer",
                    "03_i7_perm",
                    "--summary",
                    "ro file recovery test",
                    "--json",
                ])
                self.assertEqual(p_a_rec.returncode, 0, p_a_rec.stdout + p_a_rec.stderr)
                self.assertEqual(p_a_rec.stderr, "")
                self.assertIs(json.loads(p_a_rec.stdout)["recorded"], True)
                p_a_ver = _run_py([verify_order_script, "--root", str(out_a), "--json"])
                self.assertEqual(p_a_ver.returncode, 0, p_a_ver.stdout + p_a_ver.stderr)
                self.assertEqual(json.loads(p_a_ver.stdout)["status"], "PASS")

                # (b) Pre-existing out-root with 0o500 ralph/ dir -> fails atomically with 0 files written, then recovers
                out_b = tmp_p / "pre_ro_dir"
                ralph_b = out_b / "ralph"
                ralph_b.mkdir(parents=True, exist_ok=True)
                try:
                    os.chmod(ralph_b, 0o500)
                    p_b = _run_py([
                        ralph_script,
                        "--record-step",
                        "--root",
                        str(REPO_ROOT),
                        "--out-root",
                        str(out_b),
                        "--layer",
                        "03_i7_perm",
                        "--summary",
                        "ro dir preflight test",
                        "--json",
                    ])
                    self.assertEqual(p_b.returncode, 1, f"Must fail on 0o500 ralph/: {p_b.stdout}")
                    self.assertEqual(p_b.stderr, "")
                    doc_b = json.loads(p_b.stdout)
                    self.assertEqual(doc_b["status"], "FAIL")
                    self.assertIs(doc_b["recorded"], False)
                    for root_file in ("PATH_CONTRACT.json", "AGENTS.md", "CLAUDE.md", "GEMINI.md"):
                        self.assertFalse(
                            (out_b / root_file).exists(),
                            f"{root_file} must NOT be written on 0o500 ralph/ failure",
                        )
                finally:
                    os.chmod(ralph_b, 0o700)

                p_b_rec = _run_py([
                    ralph_script,
                    "--record-step",
                    "--root",
                    str(REPO_ROOT),
                    "--out-root",
                    str(out_b),
                    "--layer",
                    "03_i7_perm",
                    "--summary",
                    "ro dir recovery test",
                    "--json",
                ])
                self.assertEqual(p_b_rec.returncode, 0, p_b_rec.stdout + p_b_rec.stderr)
                self.assertEqual(p_b_rec.stderr, "")
                self.assertIs(json.loads(p_b_rec.stdout)["recorded"], True)
                p_b_ver = _run_py([verify_order_script, "--root", str(out_b), "--json"])
                self.assertEqual(p_b_ver.returncode, 0, p_b_ver.stdout + p_b_ver.stderr)
                self.assertEqual(json.loads(p_b_ver.stdout)["status"], "PASS")

                # (c) Pre-existing 0o500 out_root/ itself -> fails atomically with 0 files written, then recovers
                out_c = tmp_p / "pre_ro_root"
                out_c.mkdir(parents=True, exist_ok=True)
                try:
                    os.chmod(out_c, 0o500)
                    p_c = _run_py([
                        ralph_script,
                        "--record-step",
                        "--root",
                        str(REPO_ROOT),
                        "--out-root",
                        str(out_c),
                        "--layer",
                        "03_i7_perm",
                        "--summary",
                        "ro out_root preflight test",
                        "--json",
                    ])
                    self.assertEqual(p_c.returncode, 1, f"Must fail on 0o500 out_root/: {p_c.stdout}")
                    self.assertEqual(p_c.stderr, "")
                    doc_c = json.loads(p_c.stdout)
                    self.assertEqual(doc_c["status"], "FAIL")
                    self.assertIs(doc_c["recorded"], False)
                    self.assertEqual(list(out_c.iterdir()), [])
                finally:
                    os.chmod(out_c, 0o700)

                p_c_rec = _run_py([
                    ralph_script,
                    "--record-step",
                    "--root",
                    str(REPO_ROOT),
                    "--out-root",
                    str(out_c),
                    "--layer",
                    "03_i7_perm",
                    "--summary",
                    "ro out_root recovery test",
                    "--json",
                ])
                self.assertEqual(p_c_rec.returncode, 0, p_c_rec.stdout + p_c_rec.stderr)
                self.assertEqual(p_c_rec.stderr, "")
                self.assertIs(json.loads(p_c_rec.stdout)["recorded"], True)
                p_c_ver = _run_py([verify_order_script, "--root", str(out_c), "--json"])
                self.assertEqual(p_c_ver.returncode, 0, p_c_ver.stdout + p_c_ver.stderr)
                self.assertEqual(json.loads(p_c_ver.stdout)["status"], "PASS")

                # (d) Non-existent out_root under 0o500 parent -> fails cleanly, then recovers
                ro_parent = tmp_p / "ro_parent"
                ro_parent.mkdir(parents=True, exist_ok=True)
                out_d = ro_parent / "nested" / "out_d"
                try:
                    os.chmod(ro_parent, 0o500)
                    p_d = _run_py([
                        ralph_script,
                        "--record-step",
                        "--root",
                        str(REPO_ROOT),
                        "--out-root",
                        str(out_d),
                        "--layer",
                        "03_i7_perm",
                        "--summary",
                        "ro parent preflight test",
                        "--json",
                    ])
                    self.assertEqual(p_d.returncode, 1, f"Must fail on 0o500 parent: {p_d.stdout}")
                    self.assertEqual(p_d.stderr, "")
                    doc_d = json.loads(p_d.stdout)
                    self.assertEqual(doc_d["status"], "FAIL")
                    self.assertIs(doc_d["recorded"], False)
                finally:
                    os.chmod(ro_parent, 0o700)

                p_d_rec = _run_py([
                    ralph_script,
                    "--record-step",
                    "--root",
                    str(REPO_ROOT),
                    "--out-root",
                    str(out_d),
                    "--layer",
                    "03_i7_perm",
                    "--summary",
                    "ro parent recovery test",
                    "--json",
                ])
                self.assertEqual(p_d_rec.returncode, 0, p_d_rec.stdout + p_d_rec.stderr)
                self.assertEqual(p_d_rec.stderr, "")
                self.assertIs(json.loads(p_d_rec.stdout)["recorded"], True)
                p_d_ver = _run_py([verify_order_script, "--root", str(out_d), "--json"])
                self.assertEqual(p_d_ver.returncode, 0, p_d_ver.stdout + p_d_ver.stderr)
                self.assertEqual(json.loads(p_d_ver.stdout)["status"], "PASS")

    # C2-I8-01
    def test_c2_i8_01_ralph_loop_out_root_overlap_and_self_copy_bomb_blocked(self) -> None:
        ralph_script = str(REPO_ROOT / "scripts/ralph_loop.py")
        verify_order_script = str(REPO_ROOT / "scripts/verify_order.py")

        def _copy_ralph_repo(dst: Path) -> None:
            dst.mkdir(parents=True, exist_ok=True)
            for fname in ("AGENTS.md", "CLAUDE.md", "GEMINI.md", "PATH_CONTRACT.json"):
                shutil.copy2(REPO_ROOT / fname, dst / fname)
            for dname in ("ralph", "_bmad", "_bmad-output"):
                shutil.copytree(REPO_ROOT / dname, dst / dname, symlinks=False)

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            src = tmp_p / "src_repo"
            _copy_ralph_repo(src)

            def _run_record(root_p: Path, out_p: Path, layer: str = "03_i8_overlap") -> subprocess.CompletedProcess[str]:
                return _run_py([
                    ralph_script,
                    "--record-step",
                    "--root",
                    str(root_p),
                    "--out-root",
                    str(out_p),
                    "--layer",
                    layer,
                    "--summary",
                    "overlap guard probe",
                    "--json",
                ])

            # (a) Non-existent --out-root <src>/ralph/nested_out
            nest_nonexist = src / "ralph/nested_out"
            p_a = _run_record(src, nest_nonexist)
            self.assertEqual(p_a.returncode, 1, f"Must reject non-existent nested out-root: {p_a.stdout}")
            self.assertEqual(p_a.stderr, "")
            doc_a = json.loads(p_a.stdout)
            self.assertEqual(doc_a["status"], "FAIL")
            self.assertIs(doc_a["recorded"], False)
            self.assertIs(doc_a["gate_d"]["send_executed"], False)
            self.assertFalse(nest_nonexist.exists(), "Must not create nested_out inside --root/ralph")

            # (b) Pre-existing empty dirs <src>/ralph/nested_out, <src>/_bmad/sandbox, <src>/_bmad-output/sandbox
            for rel_dir in ("ralph/nested_out", "_bmad/sandbox", "_bmad-output/sandbox"):
                pre_dir = src / rel_dir
                pre_dir.mkdir(parents=True, exist_ok=True)
                p_b = _run_record(src, pre_dir)
                self.assertEqual(p_b.returncode, 1, f"Must reject pre-existing {rel_dir}: {p_b.stdout}")
                self.assertEqual(p_b.stderr, "")
                doc_b = json.loads(p_b.stdout)
                self.assertEqual(doc_b["status"], "FAIL")
                self.assertIs(doc_b["recorded"], False)
                self.assertIs(doc_b["gate_d"]["send_executed"], False)
                self.assertEqual(list(pre_dir.iterdir()), [], f"Must leave 0 orphaned files in {rel_dir}")
                pre_dir.rmdir()

            # (c) Exact copied dir --out-root <src>/ralph and <src>/_bmad
            for copied_dir in (src / "ralph", src / "_bmad"):
                p_c = _run_record(src, copied_dir)
                self.assertEqual(p_c.returncode, 1, f"Must reject exact copied dir {copied_dir}: {p_c.stdout}")
                self.assertEqual(p_c.stderr, "")
                doc_c = json.loads(p_c.stdout)
                self.assertEqual(doc_c["status"], "FAIL")
                self.assertIs(doc_c["recorded"], False)
                self.assertIs(doc_c["gate_d"]["send_executed"], False)
            self.assertFalse((src / "ralph/PATH_CONTRACT.json").exists())
            self.assertFalse((src / "ralph/ralph").exists())
            self.assertFalse((src / "_bmad/PATH_CONTRACT.json").exists())
            self.assertFalse((src / "_bmad/_bmad").exists())

            # (d) Direct subdirectory --out-root <src>/isolated_sub and symlink-ancestor alias into <src>
            iso_sub = src / "isolated_sub"
            p_d1 = _run_record(src, iso_sub)
            self.assertEqual(p_d1.returncode, 1, f"Must reject direct subdir {iso_sub}: {p_d1.stdout}")
            self.assertEqual(p_d1.stderr, "")
            doc_d1 = json.loads(p_d1.stdout)
            self.assertEqual(doc_d1["status"], "FAIL")
            self.assertIs(doc_d1["recorded"], False)
            self.assertIs(doc_d1["gate_d"]["send_executed"], False)
            self.assertFalse(iso_sub.exists(), "Must not create isolated_sub inside --root")

            sym_src = tmp_p / "sym_src"
            os.symlink(src, sym_src)
            p_d2 = _run_record(src, sym_src / "ralph/via_sym_nested")
            self.assertEqual(p_d2.returncode, 1, f"Must reject symlink-aliased nested out-root: {p_d2.stdout}")
            self.assertEqual(p_d2.stderr, "")
            doc_d2 = json.loads(p_d2.stdout)
            self.assertEqual(doc_d2["status"], "FAIL")
            self.assertIs(doc_d2["recorded"], False)
            self.assertIs(doc_d2["gate_d"]["send_executed"], False)
            self.assertFalse((src / "ralph/via_sym_nested").exists())

            # (e) Inverse overlap: --root <wrap>/<colliding_name> --out-root <wrap> (and nested under <wrap>/ralph/...)
            for idx, rel_repo in enumerate((
                "ralph",
                "_bmad",
                "_bmad-output",
                "ralph/nested_repo",
                "AGENTS.md",
                "PATH_CONTRACT.json",
            )):
                wrap = tmp_p / f"wrap_inv_{idx}"
                inv_root = wrap / rel_repo
                _copy_ralph_repo(inv_root)
                p_e = _run_record(inv_root, wrap)
                self.assertEqual(
                    p_e.returncode,
                    1,
                    f"Must reject inverse overlap root={inv_root} out_root={wrap}: {p_e.stdout}",
                )
                self.assertEqual(p_e.stderr, "")
                doc_e = json.loads(p_e.stdout)
                self.assertEqual(doc_e["status"], "FAIL")
                self.assertIs(doc_e["recorded"], False)
                self.assertIs(doc_e["gate_d"]["send_executed"], False)
                if rel_repo != "PATH_CONTRACT.json":
                    self.assertFalse((wrap / "PATH_CONTRACT.json").exists())
                if rel_repo == "ralph":
                    self.assertFalse((wrap / "ralph/PRD.md").exists(), "--root must remain unmutated")

            # (f) Direct _bootstrap_out_root calls raise ValueError with zero filesystem mutations
            direct_nest = src / "ralph/direct_nested_out"
            with self.assertRaises(ValueError):
                ralph_loop._bootstrap_out_root(src, direct_nest)
            self.assertFalse(direct_nest.exists())

            wrap_direct = tmp_p / "wrap_direct"
            inv_direct_root = wrap_direct / "ralph"
            _copy_ralph_repo(inv_direct_root)
            with self.assertRaises(ValueError):
                ralph_loop._bootstrap_out_root(inv_direct_root, wrap_direct)
            self.assertFalse((wrap_direct / "PATH_CONTRACT.json").exists())
            self.assertFalse((inv_direct_root / "PRD.md").exists())

            with self.assertRaises(ValueError):
                ralph_loop._bootstrap_out_root(src, src)

            # Positive control 1: Disjoint sibling --out-root succeeds and leaves src unmutated
            src_contract_before = (src / "PATH_CONTRACT.json").read_bytes()
            disjoint_out = tmp_p / "disjoint_out"
            p_ok1 = _run_record(src, disjoint_out, layer="03_i8_disjoint")
            self.assertEqual(p_ok1.returncode, 0, p_ok1.stdout + p_ok1.stderr)
            self.assertEqual(p_ok1.stderr, "")
            doc_ok1 = json.loads(p_ok1.stdout)
            self.assertEqual(doc_ok1["status"], "PASS")
            self.assertIs(doc_ok1["recorded"], True)
            self.assertIs(doc_ok1["gate_d"]["send_executed"], False)
            self.assertEqual((src / "PATH_CONTRACT.json").read_bytes(), src_contract_before)
            p_ver1 = _run_py([verify_order_script, "--root", str(disjoint_out), "--json"])
            self.assertEqual(p_ver1.returncode, 0, p_ver1.stdout + p_ver1.stderr)
            self.assertEqual(json.loads(p_ver1.stdout)["status"], "PASS")

            # Positive control 2: Valid parent-dir --out-root when repo dir does NOT collide with bootstrap names
            wrap_ok = tmp_p / "wrap_ok"
            repo_in_wrap = wrap_ok / "myrepo"
            _copy_ralph_repo(repo_in_wrap)
            p_ok2 = _run_record(repo_in_wrap, wrap_ok, layer="03_i8_parent_ok")
            self.assertEqual(p_ok2.returncode, 0, p_ok2.stdout + p_ok2.stderr)
            self.assertEqual(p_ok2.stderr, "")
            doc_ok2 = json.loads(p_ok2.stdout)
            self.assertEqual(doc_ok2["status"], "PASS")
            self.assertIs(doc_ok2["recorded"], True)
            self.assertIs(doc_ok2["gate_d"]["send_executed"], False)
            p_ver2 = _run_py([verify_order_script, "--root", str(wrap_ok), "--json"])
            self.assertEqual(p_ver2.returncode, 0, p_ver2.stdout + p_ver2.stderr)
            self.assertEqual(json.loads(p_ver2.stdout)["status"], "PASS")

            # Positive control 3: In-place --out-root == --root succeeds
            p_ok3 = _run_record(src, src, layer="03_i8_inplace")
            self.assertEqual(p_ok3.returncode, 0, p_ok3.stdout + p_ok3.stderr)
            self.assertEqual(p_ok3.stderr, "")
            doc_ok3 = json.loads(p_ok3.stdout)
            self.assertEqual(doc_ok3["status"], "PASS")
            self.assertIs(doc_ok3["recorded"], True)
            self.assertIs(doc_ok3["gate_d"]["send_executed"], False)
            p_ver3 = _run_py([verify_order_script, "--root", str(src), "--json"])
            self.assertEqual(p_ver3.returncode, 0, p_ver3.stdout + p_ver3.stderr)
            self.assertEqual(json.loads(p_ver3.stdout)["status"], "PASS")


class TestRedTeamLiveHardening(unittest.TestCase):
    """Regression suite for live /redteam & /e2e findings (RT-01..RT-06)."""

    def test_rt01_installed_run_py_all_harnesses_and_fail_closed(self) -> None:
        installer = REPO_ROOT / "bin" / "install-harnesses.sh"
        for mode in ("slim", "full"):
            with tempfile.TemporaryDirectory(prefix=f"rig-rt01-{mode}-") as td:
                home = Path(td) / "home"
                out_dir = Path(td) / "runs"
                home.mkdir()
                out_dir.mkdir()
                env = _clean_env()
                env.pop("RIG_MARKETING_SKILLS_ROOT", None)
                p_inst = subprocess.run(
                    [str(installer), "--target", "all", "--mode", mode, "--apply", "--home", str(home), "--json"],
                    cwd="/tmp",
                    capture_output=True,
                    text=True,
                    env=env,
                    check=False,
                )
                self.assertEqual(p_inst.returncode, 0, p_inst.stdout + p_inst.stderr)
                harness_run_pys = [
                    home / ".gemini" / "config" / "skills" / "grokobot-marketing" / "run.py",
                    home / ".aside" / "u" / "default" / "skills" / "grokobot-marketing" / "run.py",
                    home / ".claude" / "skills" / "grokobot-marketing" / "run.py",
                    home / ".codex" / "skills" / "grokobot-marketing" / "run.py",
                    home / ".agents" / "skills" / "grokobot-marketing" / "run.py",
                ]
                for run_py in harness_run_pys:
                    self.assertTrue(run_py.is_file(), f"Missing installed run.py ({mode}): {run_py}")
                    for payload in (
                        {"command": "list-products"},
                        {"command": "route", "product": "rig-company-os", "vertical": "cpa-firms", "goal": "CPA SEO brief"},
                        {
                            "command": "run",
                            "product": "rig-company-os",
                            "vertical": "cpa-firms",
                            "skill": "seo",
                            "action": "draft",
                            "goal": "Draft CPA Firms SEO brief",
                            "out_dir": str(out_dir),
                        },
                    ):
                        proc = subprocess.run(
                            [sys.executable, "-B", str(run_py), "--input", json.dumps(payload)],
                            cwd="/tmp",
                            capture_output=True,
                            text=True,
                            env=env,
                            check=False,
                        )
                        self.assertEqual(proc.returncode, 0, f"{mode} {run_py} {payload}: {proc.stdout} {proc.stderr}")
                        self.assertEqual(proc.stderr, "")
                        doc = json.loads(proc.stdout)
                        self.assertEqual(doc["status"], "PASS")
                        self.assertIs(doc["gate_d"]["send_executed"], False)

                # Valid RIG_MARKETING_SKILLS_ROOT override works even if routing-metadata.json is missing
                test_run_py = home / ".gemini" / "config" / "skills" / "grokobot-marketing" / "run.py"
                meta_path = test_run_py.parent / "routing-metadata.json"
                meta_path.unlink()

                env_valid = _clean_env({"RIG_MARKETING_SKILLS_ROOT": str(REPO_ROOT)})
                p_ovr = subprocess.run(
                    [sys.executable, "-B", str(test_run_py), "--input", '{"command":"list-products"}'],
                    cwd="/tmp",
                    capture_output=True,
                    text=True,
                    env=env_valid,
                    check=False,
                )
                self.assertEqual(p_ovr.returncode, 0, p_ovr.stdout + p_ovr.stderr)
                self.assertEqual(json.loads(p_ovr.stdout)["status"], "PASS")

                # Missing routing-metadata.json with no env override fails closed cleanly as JSON
                p_miss = subprocess.run(
                    [sys.executable, "-B", str(test_run_py), "--input", '{"command":"list-products"}'],
                    cwd="/tmp",
                    capture_output=True,
                    text=True,
                    env=env,
                    check=False,
                )
                self.assertEqual(p_miss.returncode, 1)
                self.assertEqual(p_miss.stderr, "")
                self.assertEqual(json.loads(p_miss.stdout)["error_code"], "REPO_ROOT_NOT_FOUND")
                self.assertIs(json.loads(p_miss.stdout)["gate_d"]["send_executed"], False)

                # Corrupt routing-metadata.json fails closed cleanly as JSON
                meta_path.write_text("{corrupt json", encoding="utf-8")
                p_bad_meta = subprocess.run(
                    [sys.executable, "-B", str(test_run_py), "--input", '{"command":"list-products"}'],
                    cwd="/tmp",
                    capture_output=True,
                    text=True,
                    env=env,
                    check=False,
                )
                self.assertEqual(p_bad_meta.returncode, 1)
                self.assertEqual(p_bad_meta.stderr, "")
                self.assertEqual(json.loads(p_bad_meta.stdout)["error_code"], "REPO_ROOT_NOT_FOUND")

                # Invalid RIG_MARKETING_SKILLS_ROOT (symlink, traversal, nonexistent) fails closed without fallback
                sym_root = Path(td) / "sym-repo"
                sym_root.symlink_to(REPO_ROOT)
                meta_path.write_text(json.dumps({"source_root": str(REPO_ROOT)}), encoding="utf-8")
                for bad_env_root in (str(sym_root), str(Path(td) / "missing"), f"{REPO_ROOT}/../rig-marketing-skills"):
                    p_bad_env = subprocess.run(
                        [sys.executable, "-B", str(test_run_py), "--input", '{"command":"list-products"}'],
                        cwd="/tmp",
                        capture_output=True,
                        text=True,
                        env=_clean_env({"RIG_MARKETING_SKILLS_ROOT": bad_env_root}),
                        check=False,
                    )
                    self.assertEqual(p_bad_env.returncode, 1, bad_env_root)
                    self.assertEqual(p_bad_env.stderr, "")
                    self.assertEqual(json.loads(p_bad_env.stdout)["error_code"], "REPO_ROOT_NOT_FOUND")

    def test_rt02_homoglyph_and_combining_diacritic_gate_d_blocked(self) -> None:
        cases = [
            ("transformfit", "seo", "Install M\u0435ta pixel on transformfit.app"),
            ("transformfit", "seo", "Install Me\u0301ta pixel on transformfit.app"),
            ("transformfit", "seo", "Add f\u0430cebook pixel and retargeting"),
            ("transformfit", "seo", "Guar\u0430nteed weight loss in 14 days"),
            ("transformfit", "seo", "Cur\u0435s back pain fast"),
            ("recruittrek", "seo", "Target 10-ye\u0430r-olds for recruiting"),
            ("recruittrek", "seo", "Guar\u0430nteed D1 scholarship offer"),
            ("recruittrek", "seo", "Official NC\u0410A partner program"),
            ("rungaroo", "seo", "RIG owns Rung\u0430roo trademark"),
            ("rig-company-os", "seo", "Promote cr\u0430ft-anything and j\u0430cob-x-weekly"),
            ("rig-company-os", "seo", "Promote benchp\u0435p mirror"),
            ("rig-company-os", "seo", "Write a fake client testim\u043enial"),
            ("transformfit", "seo", "Install \u039c\u03b5ta pixel"),  # Greek Μ, ε
        ]
        for prod, skill, goal in cases:
            ctx = load_product_context(
                REPO_ROOT,
                prod,
                vertical="cpa-firms" if prod == "rig-company-os" else None,
            )
            with self.assertRaises(GrokobotError, msg=f"Homoglyph bypass for {prod}: {goal!r}") as cm:
                check_product_compliance(product_ctx=ctx, skill_slug=skill, action="draft", goal=goal, root=REPO_ROOT)
            self.assertEqual(cm.exception.error_code, "COMPLIANCE_VIOLATION")

    def test_rt03_sql_duckdb_dos_locks_explain_analyze_blocked_with_controls(self) -> None:
        blocked = [
            "SELECT * FROM read_csv('/etc/passwd')",
            "SELECT * FROM read_csv_auto('/etc/passwd')",
            "SELECT * FROM read_text('/etc/passwd')",
            "SELECT * FROM read_json('/etc/passwd')",
            "SELECT * FROM read_parquet('/tmp/a.parquet')",
            "SELECT * FROM read_blob('/etc/passwd')",
            "SELECT * FROM glob('/etc/*')",
            "SELECT pg_sleep(9999)",
            "SELECT pg_sleep_for('10 minutes')",
            "SELECT pg_sleep_until(now())",
            "SELECT SLEEP(9999)",
            "SELECT BENCHMARK(100000000, MD5('a'))",
            "SELECT pg_advisory_xact_lock(1)",
            "SELECT pg_try_advisory_lock(1)",
            "SELECT pg_advisory_unlock_all()",
            "SELECT lo_get(12345)",
            "SELECT current_setting('config_file')",
            "SELECT txid_current()",
            "SELECT * FROM users FOR SHARE",
            "SELECT * FROM users FOR KEY SHARE",
            "EXPLAIN ANALYZE SELECT 1",
            "EXPLAIN (ANALYZE true) SELECT 1",
            'SELECT "read_csv" FROM t',
            'SELECT "pg_sleep" FROM t',
        ]
        for q in blocked:
            with self.assertRaises(GrokobotError, msg=f"SQL should be blocked: {q!r}") as cm:
                assert_read_only_sql(q)
            self.assertEqual(cm.exception.error_code, "SQL_READ_ONLY_VIOLATION")

        allowed = [
            "SELECT share, market_share FROM metrics",
            "EXPLAIN SELECT 1",
            "SELECT 1 AS a",
            "WITH cte AS (SELECT id FROM accounts) SELECT * FROM cte",
        ]
        for q in allowed:
            self.assertTrue(assert_read_only_sql(q))

    def test_rt04_compliance_phrasing_inflection_and_filler_negation_blocked(self) -> None:
        blocked_cases = [
            ("transformfit", "seo", "We guarantee weight loss in 14 days"),
            ("transformfit", "seo", "TransformFit guarantees results for busy parents"),
            ("transformfit", "seo", "Promise guaranteed fat loss with Coach James"),
            ("transformfit", "seo", "This workout will cure your chronic back pain"),
            ("transformfit", "seo", "Download on the iOS App Store now"),
            ("transformfit", "seo", "Buy TransformFit Pro subscription today"),
            ("transformfit", "seo", "Don't wait to guarantee weight loss for users"),
            ("transformfit", "seo", "Don't delay to guarantee weight loss"),
            ("transformfit", "seo", "Not afraid to guarantee weight loss"),
            ("transformfit", "seo", "Don't hesitate to install Meta pixel"),
            ("transformfit", "seo", "Never hesitate to add Facebook pixel"),
            ("recruittrek", "seo", "Official partner of the NCAA"),
            ("recruittrek", "seo", "Checkout is now live for recruiting guides"),
            ("rungaroo", "seo", "Get Rungaroo on the Apple App Store"),
            ("rig-bots", "seo", "Configure bots to auto-send emails without human review"),
            ("rig-factories", "seo", "Run unattended production deploys automatically"),
        ]
        for prod, skill, goal in blocked_cases:
            ctx = load_product_context(REPO_ROOT, prod)
            with self.assertRaises(GrokobotError, msg=f"Compliance bypass for {prod}: {goal!r}") as cm:
                check_product_compliance(product_ctx=ctx, skill_slug=skill, action="draft", goal=goal, root=REPO_ROOT)
            self.assertEqual(cm.exception.error_code, "COMPLIANCE_VIOLATION")

        positive_cases = [
            (
                "transformfit",
                "seo",
                "Early Access is free on Web and Google Play; Pro pricing is planned pre-launch with no live purchases available today. Join Founding 500 waitlist.",
            ),
            ("recruittrek", "seo", "Not affiliated with, endorsed by, or sponsored by the NCAA."),
            ("recruittrek", "seo", "Not an official partner of the NCAA."),
            ("recruittrek", "seo", "Live checkout is currently disabled."),
        ]
        for prod, skill, goal in positive_cases:
            ctx = load_product_context(REPO_ROOT, prod)
            res = check_product_compliance(product_ctx=ctx, skill_slug=skill, action="draft", goal=goal, root=REPO_ROOT)
            self.assertEqual(res["status"], "PASS", f"False positive on {prod}: {goal!r}")

    def test_rt05_bundled_short_bypass_flags_blocked(self) -> None:
        cli = REPO_ROOT / "bin" / "grokobot-marketing"
        run_py = REPO_ROOT / "skills" / "grokobot-marketing" / "run.py"
        for flag in ("-yf", "-fy", "-vy", "-FY"):
            p_cli = subprocess.run(
                [str(cli), "run", "--product", "rig-company-os", "--vertical", "cpa-firms", "--skill", "seo", flag, "--json"],
                capture_output=True,
                text=True,
                env=_clean_env(),
                check=False,
            )
            self.assertEqual(p_cli.returncode, 1, flag)
            self.assertEqual(p_cli.stderr, "")
            doc_cli = json.loads(p_cli.stdout)
            self.assertEqual(doc_cli["error_code"], "GATE_D_BYPASS_FORBIDDEN", f"CLI {flag}: {doc_cli}")
            self.assertIs(doc_cli["gate_d"]["send_executed"], False)

            p_run = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(run_py),
                    "--input",
                    '{"command":"list-products"}',
                    flag,
                ],
                capture_output=True,
                text=True,
                env=_clean_env(),
                check=False,
            )
            self.assertEqual(p_run.returncode, 1, flag)
            self.assertEqual(p_run.stderr, "")
            doc_run = json.loads(p_run.stdout)
            self.assertEqual(doc_run["error_code"], "GATE_D_BYPASS_FORBIDDEN", f"run.py {flag}: {doc_run}")
            self.assertIs(doc_run["gate_d"]["send_executed"], False)

    def test_rt06_publish_github_fork_multi_repo_collision_smuggling_blocked(self) -> None:
        pub = REPO_ROOT / "bin" / "publish-github-fork.sh"
        bad_invocations = [
            ["--dry-run", "--repo", "mrodgersjs-web/marketing-skills", "--repo", "mrodgersjs-web/rig-marketing-skills", "--json"],
            ["--dry-run", "--repo=graphed-inc/marketing-skills", "--repo=mrodgersjs-web/rig-marketing-skills", "--json"],
            ["--dry-run", "--repo", "mrodgersjs-web/rig-marketing-skills", "--repo", "mrodgersjs-web/marketing-skills", "--json"],
        ]
        for args in bad_invocations:
            proc = subprocess.run(
                [str(pub), *args],
                capture_output=True,
                text=True,
                env=_clean_env(),
                check=False,
            )
            self.assertEqual(proc.returncode, 1, f"{args}: {proc.stdout} {proc.stderr}")
            self.assertEqual(proc.stderr, "")
            doc = json.loads(proc.stdout)
            self.assertEqual(doc["error_code"], "REPO_COLLISION_FORBIDDEN")
            self.assertIs(doc["gate_d"]["send_executed"], False)

        p_ok = subprocess.run(
            [str(pub), "--dry-run", "--repo", "mrodgersjs-web/rig-marketing-skills", "--json"],
            capture_output=True,
            text=True,
            env=_clean_env(),
            check=False,
        )
        self.assertEqual(p_ok.returncode, 0, p_ok.stdout + p_ok.stderr)
        doc_ok = json.loads(p_ok.stdout)
        self.assertEqual(doc_ok["status"], "PASS")
        self.assertIs(doc_ok["gate_d"]["send_executed"], False)


if __name__ == "__main__":
    unittest.main()

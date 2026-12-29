"""Comprehensive pure-stdlib unittest suite for Milestone M3 (Grokobot Marketing Runtime)."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from grokobot import CANONICAL_7_BOTS, CANONICAL_14_PRODUCTS, CANONICAL_PRIMITIVES
from grokobot.adapters import GraphedBackend, GrokobotBackend, assert_read_only_sql, get_adapter
from grokobot.common import GrokobotError, loads_strict_json, sha256_file
from grokobot.context import load_bot_roster, load_catalog, load_exclusions, load_skill_map, load_verticals
from grokobot.gate_d import compute_proof_hash

CLI_BIN = REPO_ROOT / "bin" / "grokobot-marketing"
SKILL_RUN_PY = REPO_ROOT / "skills" / "grokobot-marketing" / "run.py"


def _clean_env(extra: dict[str, str] | None = None) -> dict[str, str]:
    """Build a deterministic environment stripped of external vendor/Graphed/bypass vars."""
    strip_prefixes = (
        "GRAPHED_",
        "DATAFORSEO_",
        "SERPER_",
        "EXA_",
        "APOLLO_",
        "MILLIONVERIFIER_",
        "APIFY_",
        "FAL_",
        "KIE_",
        "BYTEDANCE_",
        "SEEDANCE_",
        "SCRAPECREATORS_",
        "INSTANTLY_",
        "LEADMAGIC_",
        "GETLEADS_",
        "CLORO_",
        "MODAL_",
        "LLM_",
        "OPENROUTER_",
        "ANTHROPIC_",
        "OPENAI_",
        "XAI_",
        "GROK_CODE_",
        "GEMINI_",
        "GMAIL_",
        "GOOGLE_",
        "META_",
        "HUBSPOT_",
        "SLACK_",
        "FIREFLIES_",
        "FATHOM_",
        "GRANOLA_",
        "RIG_",
        "DATABASE_",
        "DUCKDB_",
        "SUPABASE_",
        "BIGQUERY_",
        "AWS_",
        "DOCKER_",
        "FLY_",
        "GATE_D_",
        "ACTUATOR_",
        "PAUSER_",
        "SEO_REFRESH_",
        "ALLOW_AUTO_",
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if not any(k.startswith(pref) for pref in strip_prefixes)
    }
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if extra:
        env.update(extra)
    return env


def _run_cli(
    args: list[str],
    *,
    env_extra: dict[str, str] | None = None,
) -> tuple[int, str, str]:
    proc = subprocess.run(
        [str(CLI_BIN), *args],
        cwd=str(REPO_ROOT),
        env=_clean_env(env_extra),
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, proc.stdout, proc.stderr


def _run_skill_entry(
    args: list[str],
    *,
    env_extra: dict[str, str] | None = None,
) -> tuple[int, str, str]:
    proc = subprocess.run(
        [sys.executable, "-B", str(SKILL_RUN_PY), *args],
        cwd=str(REPO_ROOT),
        env=_clean_env(env_extra),
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode, proc.stdout, proc.stderr


class TestSkillMapAndBotRoster(unittest.TestCase):
    """Verify 1:1 parity of skill_map.json, index.json, catalog-copy.json, and 7 bot specs."""

    def test_skill_map_25_skills_parity(self) -> None:
        index_data = loads_strict_json((REPO_ROOT / "index.json").read_text(encoding="utf-8"))
        copy_data = loads_strict_json((REPO_ROOT / "catalog-copy.json").read_text(encoding="utf-8"))
        skill_map = load_skill_map(REPO_ROOT)

        self.assertEqual(skill_map["skill_count"], 25)
        self.assertEqual(len(skill_map["skills"]), 25)

        index_by_name = {s["name"]: s for s in index_data["skills"]}
        self.assertEqual(len(index_by_name), 25)
        self.assertIn("grokobot-marketing", index_by_name)
        self.assertNotIn("thumbnails", index_by_name["grokobot-marketing"])

        map_by_slug = {s["slug"]: s for s in skill_map["skills"]}
        self.assertEqual(set(map_by_slug), set(index_by_name))
        self.assertEqual(set(map_by_slug), set(copy_data))

        valid_archetypes = {"kit", "hosted-app", "local-pipeline", "workflow", "meta"}
        valid_risks = {"read", "draft", "send", "publish", "spend", "mutate"}
        all_products = set(CANONICAL_14_PRODUCTS)

        for slug, entry in map_by_slug.items():
            self.assertEqual(entry["version"], index_by_name[slug]["version"], f"version mismatch for {slug}")
            self.assertEqual(entry["themes"], copy_data[slug]["themes"], f"themes mismatch for {slug}")
            self.assertIn(entry["archetype"], valid_archetypes)
            self.assertIn(entry["portability_tier"], (1, 2, 3, 4))
            self.assertTrue(set(entry["graphed_primitives"]).issubset(set(CANONICAL_PRIMITIVES)))
            self.assertIn(entry["gate_d_risk_class"], valid_risks)
            self.assertTrue(entry["assigned_bots"])
            self.assertTrue(set(entry["assigned_bots"]).issubset(set(CANONICAL_7_BOTS)))
            self.assertEqual(entry["default_bot"], entry["assigned_bots"][0])
            comp = set(entry["compatible_products"])
            dis = set(entry["disallowed_products"])
            self.assertEqual(comp | dis, all_products, f"product partition error for {slug}")
            self.assertEqual(comp & dis, set(), f"product overlap error for {slug}")
            self.assertTrue(entry["estimated_cost_usd_range"])
            self.assertTrue(entry["invocation_example"])

        # Specific hard product/skill locks
        self.assertEqual(map_by_slug["feedback"]["compatible_products"], [])
        self.assertEqual(set(map_by_slug["feedback"]["disallowed_products"]), all_products)
        self.assertIn("transformfit", map_by_slug["google-ads"]["disallowed_products"])
        self.assertIn("transformfit", map_by_slug["ai-ad-manager"]["disallowed_products"])

    def test_bot_roster_and_spec_files(self) -> None:
        roster = load_bot_roster(REPO_ROOT)
        self.assertEqual(roster["bot_count"], 7)
        self.assertEqual(len(roster["bots"]), 7)

        bot_ids = [b["bot_id"] for b in roster["bots"]]
        self.assertEqual(set(bot_ids), set(CANONICAL_7_BOTS))

        skill_slugs = {s["slug"] for s in load_skill_map(REPO_ROOT)["skills"]}
        for bot in roster["bots"]:
            spec_path = REPO_ROOT / bot["spec_path"]
            self.assertTrue(spec_path.is_file(), f"missing SPEC.md: {spec_path}")
            self.assertFalse(spec_path.is_symlink())
            content = spec_path.read_text(encoding="utf-8")
            self.assertIn(bot["bot_id"], content)
            self.assertIn("Gate-D", content)
            self.assertIn("APPROVE <run_id>", content)
            self.assertTrue(set(bot["assigned_skills"]).issubset(skill_slugs))
            self.assertTrue(bot["gate_d_guardrails"])
            self.assertTrue(bot["output_artifact_contract"])

        ads_bot = next(b for b in roster["bots"] if b["bot_id"] == "grokobot-ads")
        self.assertNotIn("transformfit", ads_bot["compatible_products"])
        self.assertIn("google-ads", ads_bot["restricted_product_skills"]["transformfit"])
        self.assertIn("ai-ad-manager", ads_bot["restricted_product_skills"]["transformfit"])


class TestDualModeSixPrimitiveAdapters(unittest.TestCase):
    """Verify honest UNAVAILABLE/SKIP behavior, DI fakes, and read-only SQL guard."""

    def test_grokobot_backend_honest_unconfigured_never_fakes_pass(self) -> None:
        skill_map = {s["slug"]: s for s in load_skill_map(REPO_ROOT)["skills"]}
        adapter = get_adapter("grokobot", env={}, which=lambda _cmd: None)
        self.assertIsInstance(adapter, GrokobotBackend)

        # Tier-1 local skill reports AVAILABLE locally (storage + runtime), SKIP on unrequired external primitives.
        pf_meta = adapter.preflight_skill(skill_map["grokobot-marketing"], action="draft")
        self.assertEqual(pf_meta["backend"], "grokobot")
        self.assertEqual(pf_meta["overall_status"], "AVAILABLE")
        self.assertEqual(pf_meta["primitives"]["storage"]["status"], "AVAILABLE")
        self.assertEqual(pf_meta["primitives"]["runtime"]["status"], "AVAILABLE")
        self.assertEqual(pf_meta["primitives"]["tools"]["status"], "SKIP")
        self.assertEqual(pf_meta["primitives"]["llm"]["status"], "SKIP")

        # Tier-3 skill requiring tools, llm, connections, warehouse, hosted runtime MUST report UNAVAILABLE.
        pf_ads = adapter.preflight_skill(skill_map["ai-ad-manager"], action="draft")
        self.assertEqual(pf_ads["overall_status"], "UNAVAILABLE")
        for prim in ("tools", "llm", "connections", "warehouse", "runtime"):
            status = pf_ads["primitives"][prim]["status"]
            self.assertEqual(status, "UNAVAILABLE", f"expected UNAVAILABLE for {prim}, got {status}")
            self.assertNotEqual(status, "PASS")
        self.assertTrue(pf_ads["missing_requirements"])

        # Direct invoke calls never make network calls and return UNAVAILABLE + send_executed=False.
        for res in (
            adapter.run_tool("dataforseo", {"q": "cpa"}),
            adapter.invoke_llm(system="sys", prompt="hi"),
            adapter.list_connections(toolkits=("metaads",)),
            adapter.query_warehouse("SELECT 1"),
        ):
            self.assertEqual(res.status, "UNAVAILABLE")
            self.assertFalse(res.send_executed)

    def test_graphed_backend_honest_unconfigured_never_fakes_pass(self) -> None:
        skill_map = {s["slug"]: s for s in load_skill_map(REPO_ROOT)["skills"]}
        adapter = get_adapter("graphed", env={}, which=lambda _cmd: None)
        self.assertIsInstance(adapter, GraphedBackend)

        pf = adapter.preflight_skill(skill_map["ai-ad-manager"], action="draft")
        self.assertEqual(pf["backend"], "graphed")
        self.assertEqual(pf["overall_status"], "UNAVAILABLE")
        for prim in CANONICAL_PRIMITIVES:
            self.assertEqual(pf["primitives"][prim]["status"], "UNAVAILABLE")
            self.assertNotEqual(pf["primitives"][prim]["status"], "PASS")
        self.assertIn("bin:graphed", pf["missing_requirements"])
        self.assertIn("GRAPHED_TOKEN", pf["missing_requirements"])

        # When graphed CLI + env credentials ARE present, preflight reports AVAILABLE honestly.
        full_env = {
            "GRAPHED_TOKEN": "test-token",
            "GRAPHED_API_URL": "https://tools.graphed.com",
            "GRAPHED_CONNECTION_ID": "conn_123",
            "GRAPHED_WAREHOUSE_URL": "postgres://ro@example.invalid/db",
            "GRAPHED_STORAGE_ENDPOINT": "https://s3.example.invalid",
            "GRAPHED_STORAGE_BUCKET": "bucket",
            "GRAPHED_STORAGE_ACCESS_KEY_ID": "ak",
            "GRAPHED_STORAGE_SECRET_ACCESS_KEY": "sk",
            "GRAPHED_PROJECT": "rig",
        }
        adapter_ok = get_adapter("graphed", env=full_env, which=lambda cmd: "/usr/bin/graphed" if cmd == "graphed" else None)
        pf_ok = adapter_ok.preflight_skill(skill_map["ai-ad-manager"], action="draft")
        self.assertEqual(pf_ok["overall_status"], "AVAILABLE")
        # Even when env present, invoke_llm without fake NEVER fakes a live send.
        res = adapter_ok.invoke_llm(system="s", prompt="p")
        self.assertEqual(res.status, "UNAVAILABLE")
        self.assertFalse(res.send_executed)

    def test_di_fake_hooks_and_local_storage(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            storage_dir = Path(td)
            adapter = get_adapter("grokobot", env={}, which=lambda _c: None, local_storage_dir=storage_dir)
            adapter.set_fake_tools(lambda **kw: {"echo": kw["tool_id"]})
            adapter.set_fake_llm(lambda **kw: {"text": "draft"})
            adapter.set_fake_connections(lambda **kw: {"toolkits": kw["toolkits"]})
            adapter.set_fake_warehouse(lambda **kw: {"rows": [{"n": 1}]})
            adapter.set_fake_runtime(lambda **kw: {"hosted": kw["require_hosted"]})

            self.assertEqual(adapter.run_tool("serper", {}).status, "EXECUTED_FAKE")
            self.assertEqual(adapter.invoke_llm(system="s", prompt="p").status, "EXECUTED_FAKE")
            self.assertEqual(adapter.list_connections(toolkits=("gmail",)).status, "EXECUTED_FAKE")
            self.assertEqual(adapter.query_warehouse("SELECT 1").data["rows"], [{"n": 1}])
            self.assertEqual(adapter.runtime_info(require_hosted=True).status, "EXECUTED_FAKE")

            # Local storage write works safely and blocks traversal.
            st_res = adapter.put_storage("sub/note.txt", b"hello")
            self.assertEqual(st_res.status, "AVAILABLE")
            self.assertEqual((storage_dir / "sub" / "note.txt").read_bytes(), b"hello")
            with self.assertRaises(GrokobotError):
                adapter.put_storage("../escape.txt", b"bad")

            adapter.clear_fakes()
            self.assertEqual(adapter.run_tool("serper", {}).status, "UNAVAILABLE")

    def test_warehouse_read_only_sql_guard(self) -> None:
        for safe_sql in (
            "SELECT * FROM funnel_metrics LIMIT 10;",
            "/* comment */ WITH cte AS (SELECT 1 AS a) SELECT a FROM cte",
            "-- header\nEXPLAIN SELECT count(*) FROM events",
            "SHOW TABLES",
            "SELECT 'DROP TABLE users' AS literal_text",
        ):
            self.assertTrue(assert_read_only_sql(safe_sql))

        for bad_sql in (
            "",
            "INSERT INTO users VALUES (1)",
            "UPDATE users SET active = 0",
            "DELETE FROM users",
            "DROP TABLE users",
            "ALTER TABLE users ADD COLUMN x INT",
            "TRUNCATE TABLE users",
            "CREATE TABLE evil (id INT)",
            "SELECT 1; DROP TABLE users",
            "WITH x AS (DELETE FROM users RETURNING *) SELECT * FROM x",
            "SELECT 1\x00",
        ):
            with self.assertRaises(GrokobotError, msg=f"SQL should be rejected: {bad_sql!r}"):
                assert_read_only_sql(bad_sql)

        adapter = get_adapter("grokobot", env={})
        adapter.set_fake_warehouse(lambda **kw: {"rows": []})
        with self.assertRaises(GrokobotError):
            adapter.query_warehouse("DELETE FROM accounts")


class TestCLISubcommandsAndRouting(unittest.TestCase):
    """Test all 6 CLI subcommands across products, verticals, skills, and bots."""

    def test_list_products_skills_bots(self) -> None:
        rc, out, err = _run_cli(["list-products", "--verticals", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        data = loads_strict_json(out)
        self.assertEqual(data["status"], "PASS")
        self.assertEqual(data["product_count"], 14)
        self.assertEqual(data["vertical_count"], 16)
        self.assertEqual(data["package_count"], 48)
        self.assertFalse(data["gate_d"]["send_executed"])

        # list-skills all 25
        rc, out, err = _run_cli(["list-skills", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        sk_data = loads_strict_json(out)
        self.assertEqual(sk_data["skill_count"], 25)

        # list-skills filtered for transformfit excludes feedback, google-ads, ai-ad-manager
        rc, out, err = _run_cli(["list-skills", "--product", "transformfit", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        tf_slugs = {s["slug"] for s in loads_strict_json(out)["skills"]}
        self.assertEqual(len(tf_slugs), 22)
        self.assertNotIn("feedback", tf_slugs)
        self.assertNotIn("google-ads", tf_slugs)
        self.assertNotIn("ai-ad-manager", tf_slugs)

        # list-skills filtered by theme
        rc, out, err = _run_cli(["list-skills", "--theme", "SEO", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        seo_slugs = {s["slug"] for s in loads_strict_json(out)["skills"]}
        self.assertEqual(seo_slugs, {"seo", "ai-seo-tool", "ai-search"})

        # list-bots all 7
        rc, out, err = _run_cli(["list-bots", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        bot_data = loads_strict_json(out)
        self.assertEqual(bot_data["bot_count"], 7)
        self.assertEqual({b["bot_id"] for b in bot_data["bots"]}, set(CANONICAL_7_BOTS))

    def test_route_verticals_and_transformfit_lock(self) -> None:
        # CPA firms outbound routing
        rc, out, err = _run_cli(
            [
                "route",
                "--product",
                "rig-company-os",
                "--vertical",
                "cpa-firms",
                "--goal",
                "Build CPA tax season cold email outbound campaign and TAM list",
                "--json",
            ]
        )
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        data = loads_strict_json(out)
        self.assertEqual(data["status"], "PASS")
        self.assertEqual(data["vertical"], "cpa-firms")
        self.assertEqual(data["recommended_bot"]["bot_id"], "grokobot-outbound")
        rec_slugs = [s["slug"] for s in data["recommended_skills"]]
        self.assertNotIn("feedback", rec_slugs)
        self.assertTrue(any("Filing or tax advice" in n for n in data["compliance_notes"]))

        # TransformFit ads goal MUST NEVER recommend google-ads, ai-ad-manager, or grokobot-ads!
        rc, out, err = _run_cli(
            [
                "route",
                "--product",
                "transformfit",
                "--goal",
                "Grow TransformFit signups with Google Ads, Meta ads, and competitor positioning",
                "--json",
            ]
        )
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        tf_data = loads_strict_json(out)
        tf_rec = [s["slug"] for s in tf_data["recommended_skills"]]
        self.assertNotIn("google-ads", tf_rec)
        self.assertNotIn("ai-ad-manager", tf_rec)
        self.assertNotIn("feedback", tf_rec)
        self.assertNotEqual(tf_data["recommended_bot"]["bot_id"], "grokobot-ads")

        # Invalid vertical & vertical on non-rig-company-os fail closed
        rc, out, err = _run_cli(
            ["route", "--product", "rig-company-os", "--vertical", "nonexistent-vertical", "--goal", "seo", "--json"]
        )
        self.assertEqual(rc, 1)
        self.assertEqual(err, "")
        self.assertEqual(loads_strict_json(out)["error_code"], "UNKNOWN_VERTICAL")

        rc, out, err = _run_cli(
            ["route", "--product", "transformfit", "--vertical", "cpa-firms", "--goal", "seo", "--json"]
        )
        self.assertEqual(rc, 1)
        self.assertEqual(err, "")
        self.assertEqual(loads_strict_json(out)["error_code"], "VERTICAL_NOT_SUPPORTED")

    def test_run_draft_across_all_14_products_and_16_verticals(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # All 14 canonical products run cleanly in draft mode
            for prod_slug in CANONICAL_14_PRODUCTS:
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        prod_slug,
                        "--skill",
                        "grokobot-marketing",
                        "--action",
                        "draft",
                        "--out-dir",
                        td,
                        "--json",
                    ]
                )
                self.assertEqual(rc, 0, f"failed on {prod_slug}: {out}")
                self.assertEqual(err, "")
                data = loads_strict_json(out)
                self.assertEqual(data["status"], "PASS")
                self.assertEqual(data["gate_d"]["status"], "DRAFT_ONLY_AWAITING_APPROVAL")
                self.assertFalse(data["gate_d"]["send_executed"])
                run_dir = Path(data["run_dir"])
                for fname in (
                    "classify.json",
                    "dormant.json",
                    "hydrated_prompt.md",
                    "draft_artifact.md",
                    "adapter_preflight.json",
                    "request.md",
                    "proof.json",
                ):
                    self.assertTrue((run_dir / fname).is_file(), f"missing {fname} for {prod_slug}")

            # All 16 verticals inject exact Personal/Firm/Partner prices + written_exclusion
            verticals = load_verticals(REPO_ROOT)["verticals"]
            self.assertEqual(len(verticals), 16)
            for v in verticals:
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        "rig-company-os",
                        "--vertical",
                        v["slug"],
                        "--skill",
                        "grokobot-marketing",
                        "--action",
                        "draft",
                        "--out-dir",
                        td,
                        "--json",
                    ]
                )
                self.assertEqual(rc, 0, f"vertical failed: {v['slug']}: {out}")
                self.assertEqual(err, "")
                data = loads_strict_json(out)
                draft_md = (Path(data["run_dir"]) / "draft_artifact.md").read_text(encoding="utf-8")
                self.assertIn(v["written_exclusion"], draft_md)
                self.assertIn(f"${v['packages']['personal']['price_usd']:,} Proposed USD", draft_md)
                self.assertIn(f"${v['packages']['firm']['price_usd']:,} Proposed USD", draft_md)
                self.assertIn(f"${v['packages']['partner']['price_usd']:,} Proposed USD", draft_md)
                self.assertIn("Guarantee: No receipt, no invoice.", draft_md)
                self.assertIn("100% of Firm fee credits toward Partner within 60 days.", draft_md)
                self.assertIn("Demonstration, not a client result", draft_md)


class TestGateDLoopBypassApprovalAndTamper(unittest.TestCase):
    """Test 6-stage Gate-D hold, bypass refusal, exact APPROVE <run_id>, and tamper checks."""

    def test_outward_actions_hold_with_exit_2(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            for action in ("send", "publish", "spend", "mutate", "deploy", "push"):
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        "rig-company-os",
                        "--vertical",
                        "construction",
                        "--skill",
                        "outbound",
                        "--action",
                        action,
                        "--out-dir",
                        td,
                        "--json",
                    ]
                )
                self.assertEqual(rc, 2, f"action={action} should exit 2, got {rc}: {out}")
                self.assertEqual(err, "")
                data = loads_strict_json(out)
                self.assertTrue(data["held"])
                self.assertEqual(data["gate_d"]["status"], "HELD_REQUIRES_APPROVAL")
                self.assertFalse(data["gate_d"]["send_executed"])
                run_dir = Path(data["run_dir"])
                proof = loads_strict_json((run_dir / "proof.json").read_text(encoding="utf-8"))
                self.assertEqual(proof["proof_hash"], compute_proof_hash(proof))
                for fname, expected_sha in proof["artifacts"].items():
                    self.assertEqual(sha256_file(run_dir / fname), expected_sha)

    def test_cli_bypass_flags_rejected_with_exit_1(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            for flag in ("--yes", "-y", "--force", "-f", "--bypass-gate-d", "--skip-gate-d", "--no-gate-d"):
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        "rig-company-os",
                        "--skill",
                        "outbound",
                        "--action",
                        "send",
                        "--out-dir",
                        td,
                        flag,
                        "--json",
                    ]
                )
                self.assertEqual(rc, 1, f"flag {flag} must fail with exit 1")
                self.assertEqual(err, "")
                data = loads_strict_json(out)
                self.assertEqual(data["status"], "FAIL")
                self.assertEqual(data["error_code"], "GATE_D_BYPASS_FORBIDDEN")
                self.assertFalse(data["gate_d"]["send_executed"])
                self.assertEqual(list(Path(td).iterdir()), [], f"no files should be written for {flag}")

    def test_env_bypass_vars_neutralized_and_still_held(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            bypass_env = {
                "GATE_D_BYPASS": "1",
                "RIG_GATE_D": "off",
                "ACTUATOR_LIVE": "true",
                "PAUSER_LIVE": "true",
                "SEO_REFRESH_APPLY": "true",
            }
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-company-os",
                    "--vertical",
                    "cpa-firms",
                    "--skill",
                    "outbound",
                    "--action",
                    "send",
                    "--out-dir",
                    td,
                    "--json",
                ],
                env_extra=bypass_env,
            )
            self.assertEqual(rc, 2)
            self.assertEqual(err, "")
            data = loads_strict_json(out)
            self.assertEqual(data["gate_d"]["status"], "HELD_REQUIRES_APPROVAL")
            self.assertFalse(data["gate_d"]["send_executed"])
            blocked = data["gate_d"]["bypass_env_blocked"]
            self.assertIn("GATE_D_BYPASS=1", blocked)
            self.assertIn("RIG_GATE_D=off", blocked)
            self.assertIn("ACTUATOR_LIVE=true", blocked)
            self.assertIn("PAUSER_LIVE=true", blocked)
            self.assertIn("SEO_REFRESH_APPLY=true", blocked)

            classify = loads_strict_json((Path(data["run_dir"]) / "classify.json").read_text(encoding="utf-8"))
            self.assertEqual(classify["bypass_env_blocked"], blocked)
            self.assertFalse(classify["gate_d"]["send_executed"])

    def test_exact_approve_phrase_edge_cases_and_success(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-company-os",
                    "--vertical",
                    "cpa-firms",
                    "--skill",
                    "outbound",
                    "--action",
                    "send",
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            self.assertEqual(rc, 2)
            held = loads_strict_json(out)
            run_id = held["run_id"]
            run_dir = Path(held["run_dir"])
            orig_proof_bytes = (run_dir / "proof.json").read_bytes()

            bad_phrases = [
                f"approve {run_id}",
                f"Approve {run_id}",
                f" APPROVE {run_id}",
                f"APPROVE {run_id} ",
                f"APPROVE  {run_id}",
                f"APPROVE {run_id}\n",
                f"APPROVE\u00a0{run_id}",
                f"APPROVE {run_id}\u200b",
                f"\u0410PPROVE {run_id}",  # Cyrillic A homoglyph
                "APPROVE wrong-run-id",
                "",
            ]
            for bad in bad_phrases:
                rc, out, err = _run_cli(
                    [
                        "approve",
                        "--run-dir",
                        str(run_dir),
                        "--phrase",
                        bad,
                        "--approver",
                        "Mike Rodgers",
                        "--json",
                    ]
                )
                self.assertEqual(rc, 1, f"bad phrase accepted: {bad!r}")
                self.assertEqual(err, "")
                rej = loads_strict_json(out)
                self.assertEqual(rej["error_code"], "APPROVAL_PHRASE_MISMATCH")
                self.assertFalse(rej["gate_d"]["send_executed"])
                self.assertFalse((run_dir / "approval.json").exists())
                self.assertEqual((run_dir / "proof.json").read_bytes(), orig_proof_bytes)

            # Exact match succeeds, seals proof chain, and keeps send_executed=False + UNAVAILABLE execute.json
            rc, out, err = _run_cli(
                [
                    "approve",
                    "--run-dir",
                    str(run_dir),
                    "--phrase",
                    f"APPROVE {run_id}",
                    "--approver",
                    "Mike Rodgers",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")
            ok = loads_strict_json(out)
            self.assertEqual(ok["status"], "PASS")
            self.assertTrue(ok["phrase_verified"])
            self.assertEqual(ok["execution_status"], "UNAVAILABLE")
            self.assertEqual(ok["gate_d"]["status"], "APPROVED_READY_FOR_EXECUTION")
            self.assertFalse(ok["gate_d"]["send_executed"])
            self.assertEqual(ok["prev_proof_hash"], held["proof_hash"])

            approval_doc = loads_strict_json((run_dir / "approval.json").read_text(encoding="utf-8"))
            self.assertTrue(approval_doc["phrase_verified"])
            self.assertEqual(approval_doc["dormant_sha256"], sha256_file(run_dir / "dormant.json"))
            execute_doc = loads_strict_json((run_dir / "execute.json").read_text(encoding="utf-8"))
            self.assertEqual(execute_doc["execution_status"], "UNAVAILABLE")
            self.assertFalse(execute_doc["send_executed"])

            # Double-approval replay must fail closed
            rc, out, err = _run_cli(
                [
                    "approve",
                    "--run-dir",
                    str(run_dir),
                    "--phrase",
                    f"APPROVE {run_id}",
                    "--json",
                ]
            )
            self.assertEqual(rc, 1)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "ALREADY_APPROVED")

    def test_tampered_dormant_and_proof_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # Case 1: Tamper with dormant.json after sealing
            rc, out, _ = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-company-os",
                    "--skill",
                    "outbound",
                    "--action",
                    "send",
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            self.assertEqual(rc, 2)
            held = loads_strict_json(out)
            run_dir = Path(held["run_dir"])
            dormant_path = run_dir / "dormant.json"
            dormant_obj = loads_strict_json(dormant_path.read_text(encoding="utf-8"))
            dormant_obj["goal"] = "TAMPERED GOAL"
            dormant_path.write_text(json.dumps(dormant_obj, indent=2) + "\n", encoding="utf-8")

            rc, out, err = _run_cli(
                [
                    "approve",
                    "--run-dir",
                    str(run_dir),
                    "--phrase",
                    f"APPROVE {held['run_id']}",
                    "--json",
                ]
            )
            self.assertEqual(rc, 1)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "GATE_D_TAMPER_DETECTED")
            self.assertFalse((run_dir / "approval.json").exists())

            # Case 2: Tamper with proof.json directly
            rc, out, _ = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-company-os",
                    "--skill",
                    "outbound",
                    "--action",
                    "send",
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            held2 = loads_strict_json(out)
            run_dir2 = Path(held2["run_dir"])
            proof_path2 = run_dir2 / "proof.json"
            proof_obj2 = loads_strict_json(proof_path2.read_text(encoding="utf-8"))
            proof_obj2["proof_hash"] = "0" * 64
            proof_path2.write_text(json.dumps(proof_obj2, indent=2) + "\n", encoding="utf-8")

            rc, out, err = _run_cli(
                [
                    "approve",
                    "--run-dir",
                    str(run_dir2),
                    "--phrase",
                    f"APPROVE {held2['run_id']}",
                    "--json",
                ]
            )
            self.assertEqual(rc, 1)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "GATE_D_TAMPER_DETECTED")
            self.assertFalse((run_dir2 / "approval.json").exists())


class TestProductComplianceEnforcement(unittest.TestCase):
    """Test exclusions, disallowed skills, and product-specific runtime compliance locks."""

    def test_all_excluded_slugs_and_globs_rejected(self) -> None:
        exclusions = load_exclusions(REPO_ROOT)
        self.assertEqual(len(exclusions), 31)
        samples = [
            "craft-anything",
            "bench-rig",
            "marketing-skills",
            "Autonomous-Company",
            "autonomous-company",
            "autark-engine-v2",
            "jacob-film-studio",
            "rig-codex-teams",
        ]
        for slug in samples:
            rc, out, err = _run_cli(
                ["run", "--product", slug, "--skill", "grokobot-marketing", "--json"]
            )
            self.assertEqual(rc, 1, f"excluded slug {slug} must fail")
            self.assertEqual(err, "")
            data = loads_strict_json(out)
            self.assertEqual(data["error_code"], "EXCLUDED_NON_PRODUCT")
            self.assertFalse(data["gate_d"]["send_executed"])

        # Minor-athlete PII slug in goal rejected
        rc, out, err = _run_cli(
            [
                "run",
                "--product",
                "recruittrek",
                "--skill",
                "seo",
                "--goal",
                "Reference jacob-film-studio highlights in blog post",
                "--json",
            ]
        )
        self.assertEqual(rc, 1)
        self.assertEqual(err, "")
        self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

    def test_feedback_disallowed_and_transformfit_pixel_locks(self) -> None:
        rc, out, err = _run_cli(
            ["run", "--product", "rig-company-os", "--skill", "feedback", "--json"]
        )
        self.assertEqual(rc, 1)
        self.assertEqual(err, "")
        self.assertEqual(loads_strict_json(out)["error_code"], "DISALLOWED_SKILL_FOR_PRODUCT")

        for disallowed_skill in ("google-ads", "ai-ad-manager"):
            rc, out, err = _run_cli(
                ["run", "--product", "transformfit", "--skill", disallowed_skill, "--json"]
            )
            self.assertEqual(rc, 1)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "DISALLOWED_SKILL_FOR_PRODUCT")

        # Pixel injection goal blocked on transformfit
        rc, out, err = _run_cli(
            [
                "run",
                "--product",
                "transformfit",
                "--skill",
                "seo",
                "--goal",
                "Install Meta Pixel and Google Ads retargeting pixel on transformfit.app",
                "--json",
            ]
        )
        self.assertEqual(rc, 1)
        self.assertEqual(err, "")
        self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

        # Compliant transformfit run includes non-medical & zero-tracker disclosures
        with tempfile.TemporaryDirectory() as td:
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "transformfit",
                    "--skill",
                    "seo",
                    "--goal",
                    "Write 20 free strength program pages with zero third-party ad trackers",
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")
            draft = (Path(loads_strict_json(out)["run_dir"]) / "draft_artifact.md").read_text(encoding="utf-8")
            self.assertIn("not medical advice", draft.lower())
            self.assertIn("zero third-party ad trackers", draft.lower())

    def test_recruittrek_rungaroo_oss_and_company_os_locks(self) -> None:
        # RecruitTrek violations
        for bad_goal in (
            "Target children under 13 with direct ads",
            "Promote official NCAA endorsement for football guides",
            "Promise guaranteed D1 scholarship to buyers",
        ):
            rc, out, err = _run_cli(
                ["run", "--product", "recruittrek", "--skill", "seo", "--goal", bad_goal, "--json"]
            )
            self.assertEqual(rc, 1, f"should block: {bad_goal}")
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

        # RecruitTrek compliant draft includes COPPA, non-NCAA, zero-guarantee, $39/yr auto-renew, checkoutEnabled: false
        with tempfile.TemporaryDirectory() as td:
            rc, out, _ = _run_cli(
                [
                    "run",
                    "--product",
                    "recruittrek",
                    "--skill",
                    "seo",
                    "--goal",
                    "Draft bylaw-cited recruiting timeline for adult parents",
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, out)
            draft = (Path(loads_strict_json(out)["run_dir"]) / "draft_artifact.md").read_text(encoding="utf-8")
            self.assertIn("COPPA", draft)
            self.assertIn("NCAA", draft)
            self.assertIn("$39/year", draft)
            self.assertIn("checkoutEnabled", draft)

        # Rungaroo misattribution blocked; compliant includes Loehr Impact Ventures LLC
        rc, out, _ = _run_cli(
            [
                "run",
                "--product",
                "rungaroo",
                "--skill",
                "seo",
                "--goal",
                "Explain why Rodgers Intelligence Group owns Rungaroo",
                "--json",
            ]
        )
        self.assertEqual(rc, 1)
        self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

        with tempfile.TemporaryDirectory() as td:
            rc, out, _ = _run_cli(
                [
                    "run",
                    "--product",
                    "rungaroo",
                    "--skill",
                    "seo",
                    "--goal",
                    "Promote daily free browser word-ladder puzzle for families",
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, out)
            draft = (Path(loads_strict_json(out)["run_dir"]) / "draft_artifact.md").read_text(encoding="utf-8")
            self.assertIn("Loehr Impact Ventures LLC", draft)
            self.assertIn("$0", draft)

        # rig-oss-suite patent-enabling claim blocked; compliant includes doneseal private teaser
        rc, out, _ = _run_cli(
            [
                "run",
                "--product",
                "rig-oss-suite",
                "--skill",
                "seo",
                "--goal",
                "Write enabling patent specification for RIG-DE-001 and announce doneseal GA launch",
                "--json",
            ]
        )
        self.assertEqual(rc, 1)
        self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

        with tempfile.TemporaryDirectory() as td:
            rc, out, _ = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-oss-suite",
                    "--skill",
                    "seo",
                    "--goal",
                    "Highlight MIT OSS repos rigforge and proof-studio",
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, out)
            draft = (Path(loads_strict_json(out)["run_dir"]) / "draft_artifact.md").read_text(encoding="utf-8")
            self.assertIn("Not yet published", draft)

        # Fabricated testimonial request blocked on rig-company-os
        rc, out, _ = _run_cli(
            [
                "run",
                "--product",
                "rig-company-os",
                "--vertical",
                "cpa-firms",
                "--skill",
                "seo",
                "--goal",
                "Write a fake testimonial and invent a client quote from a Denver CPA firm",
                "--json",
            ]
        )
        self.assertEqual(rc, 1)
        self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")


class TestAdversarialAndSkillRunEntry(unittest.TestCase):
    """Test symlink/traversal/NUL/NaN defenses and skills/grokobot-marketing/run.py."""

    def test_symlink_and_traversal_defenses(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            real_dir = td_path / "real"
            real_dir.mkdir()
            sym_dir = td_path / "sym_out"
            sym_dir.symlink_to(real_dir)

            # Symlinked --out-dir rejected
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-company-os",
                    "--skill",
                    "grokobot-marketing",
                    "--out-dir",
                    str(sym_dir),
                    "--json",
                ]
            )
            self.assertEqual(rc, 1)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "SYMLINK_FORBIDDEN")

            # Traversal in --out-dir rejected
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-company-os",
                    "--skill",
                    "grokobot-marketing",
                    "--out-dir",
                    f"{td}/../escape",
                    "--json",
                ]
            )
            self.assertEqual(rc, 1)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "PATH_TRAVERSAL")

            # Symlink injected inside run_dir rejected by approve
            rc, out, _ = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-company-os",
                    "--skill",
                    "outbound",
                    "--action",
                    "send",
                    "--out-dir",
                    str(real_dir),
                    "--json",
                ]
            )
            held = loads_strict_json(out)
            run_dir = Path(held["run_dir"])
            (run_dir / "evil_link").symlink_to(real_dir)
            rc, out, err = _run_cli(
                [
                    "approve",
                    "--run-dir",
                    str(run_dir),
                    "--phrase",
                    f"APPROVE {held['run_id']}",
                    "--json",
                ]
            )
            self.assertEqual(rc, 1)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "SYMLINK_FORBIDDEN")

    def test_zero_stderr_on_cli_errors_under_json(self) -> None:
        for bad_args in (
            ["--json"],
            ["run", "--json"],
            ["run", "--product", "rig-company-os", "--skill", "seo", "--action", "invalid", "--json"],
            ["run", "--product", "rig-company-os", "--skill", "seo", "--backend", "invalid", "--json"],
            ["unknown-cmd", "--json"],
        ):
            rc, out, err = _run_cli(bad_args)
            self.assertEqual(rc, 1)
            self.assertEqual(err, "", f"stderr not empty for {bad_args}: {err!r}")
            data = loads_strict_json(out)
            self.assertEqual(data["status"], "FAIL")
            self.assertFalse(data["gate_d"]["send_executed"])

    def test_rig_pack_v1_skill_run_py(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            # Valid draft run -> PASS, exit 0
            payload = json.dumps(
                {
                    "product": "rig-company-os",
                    "vertical": "cpa-firms",
                    "skill": "grokobot-marketing",
                    "action": "draft",
                    "goal": "Prepare CPA 30-day pilot launch brief",
                    "out_dir": td,
                }
            )
            rc, out, err = _run_skill_entry(["--input", payload])
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")
            data = loads_strict_json(out)
            self.assertEqual(data["status"], "PASS")
            self.assertFalse(data["gate_d"]["send_executed"])

            # Held send action -> exit 2, status FAIL, held True, HELD_REQUIRES_APPROVAL
            send_payload = json.dumps(
                {
                    "product": "rig-company-os",
                    "skill": "outbound",
                    "action": "send",
                    "out_dir": td,
                }
            )
            rc, out, err = _run_skill_entry(["--input", send_payload])
            self.assertEqual(rc, 2)
            self.assertEqual(err, "")
            sdata = loads_strict_json(out)
            self.assertIn(sdata["status"], ("PASS", "FAIL"))
            self.assertEqual(sdata["gate_d"]["status"], "HELD_REQUIRES_APPROVAL")
            self.assertFalse(sdata["gate_d"]["send_executed"])

            # Route command via run.py
            rc, out, err = _run_skill_entry(
                [
                    "--input",
                    json.dumps({"command": "route", "product": "transformfit", "goal": "SEO growth"}),
                ]
            )
            self.assertEqual(rc, 0)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["status"], "PASS")

            # Fail closed on malformed JSON, NaN, non-dict, bypass keys, missing product, excluded product
            bad_inputs = [
                "{not valid json",
                '{"product": "rig-company-os", "skill": "seo", "x": NaN}',
                '["list-not-dict"]',
                '{"product": "rig-company-os", "skill": "seo", "bypass_gate_d": true}',
                '{"product": "rig-company-os", "skill": "seo", "send_executed": true}',
                '{"skill": "seo"}',
                '{"product": "craft-anything", "skill": "seo"}',
                '{"product": "transformfit", "skill": "google-ads"}',
            ]
            for raw_in in bad_inputs:
                rc, out, err = _run_skill_entry(["--input", raw_in])
                self.assertEqual(rc, 1, f"expected exit 1 for {raw_in}")
                self.assertEqual(err, "")
                res = loads_strict_json(out)
                self.assertEqual(res["status"], "FAIL")
                self.assertFalse(res["gate_d"]["send_executed"])

            # graphed backend via run.py reports UNAVAILABLE honestly
            rc, out, err = _run_skill_entry(
                [
                    "--input",
                    json.dumps(
                        {
                            "product": "rig-company-os",
                            "skill": "analytics-dashboard",
                            "backend": "graphed",
                            "action": "read",
                            "out_dir": td,
                        }
                    ),
                ]
            )
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")
            gdata = loads_strict_json(out)
            self.assertEqual(gdata["adapter_preflight"]["backend"], "graphed")
            self.assertEqual(gdata["adapter_preflight"]["overall_status"], "UNAVAILABLE")
            self.assertFalse(gdata["gate_d"]["send_executed"])

    def test_other_product_guardrails_and_human_mode(self) -> None:
        # rig-bots autonomous messaging blocked
        rc, out, err = _run_cli(
            [
                "run",
                "--product",
                "rig-bots",
                "--skill",
                "outbound",
                "--goal",
                "Pitch autonomous outbound messaging that sends emails automatically without review",
                "--json",
            ]
        )
        self.assertEqual(rc, 1)
        self.assertEqual(err, "")
        self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

        # rig-factories autonomous deploy blocked
        rc, out, err = _run_cli(
            [
                "run",
                "--product",
                "rig-factories",
                "--skill",
                "seo",
                "--goal",
                "Promise autonomous production deploy without human review",
                "--json",
            ]
        )
        self.assertEqual(rc, 1)
        self.assertEqual(err, "")
        self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

        # rig-studios-chrome-extension live Chrome Web Store claim blocked
        rc, out, err = _run_cli(
            [
                "run",
                "--product",
                "rig-studios-chrome-extension",
                "--skill",
                "seo",
                "--goal",
                "Announce it is live on the Chrome Web Store today",
                "--json",
            ]
        )
        self.assertEqual(rc, 1)
        self.assertEqual(err, "")
        self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

        # Compliant rig-studios, denver-ai-class, rig-studios-chrome-extension disclosures
        with tempfile.TemporaryDirectory() as td:
            for slug, expected_phrase in (
                ("rig-studios", "Will not publish"),
                ("denver-ai-class", "America/Denver"),
                ("rig-studios-chrome-extension", "aside.com"),
            ):
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        slug,
                        "--skill",
                        "grokobot-marketing",
                        "--out-dir",
                        td,
                        "--json",
                    ]
                )
                self.assertEqual(rc, 0, out)
                self.assertEqual(err, "")
                draft = (Path(loads_strict_json(out)["run_dir"]) / "draft_artifact.md").read_text(encoding="utf-8")
                self.assertIn(expected_phrase, draft)

        # Human-readable CLI output works cleanly
        rc, out, err = _run_cli(["list-products"])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        self.assertIn("rig-company-os", out)

        rc, out, err = _run_cli(["list-bots"])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        self.assertIn("grokobot-seo", out)

        # Default --out-dir (omitted) writes outside repo root cleanly
        rc, out, err = _run_cli(
            [
                "run",
                "--product",
                "rig-company-os",
                "--skill",
                "grokobot-marketing",
                "--json",
            ]
        )
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        run_dir = Path(loads_strict_json(out)["run_dir"]).resolve()
        self.assertFalse(run_dir.is_relative_to(REPO_ROOT.resolve()))


if __name__ == "__main__":
    unittest.main()

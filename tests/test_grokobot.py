"""Comprehensive pure-stdlib unittest suite for Milestone M3 (Grokobot Marketing Runtime)."""

from __future__ import annotations

import json
import os
import re
import shutil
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
from grokobot.context import (
    load_bot_roster,
    load_catalog,
    load_exclusions,
    load_skill_entry,
    load_skill_map,
    load_verticals,
)
from grokobot.gate_d import compute_proof_hash, verify_and_approve_run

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
        "DISABLE_GATE_D",
        "ACTUATOR_",
        "GROKOBOT_",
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
    cwd: Path | str | None = None,
) -> tuple[int, str, str]:
    proc = subprocess.run(
        [str(CLI_BIN), *args],
        cwd=str(REPO_ROOT if cwd is None else cwd),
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
    cwd: Path | str | None = None,
) -> tuple[int, str, str]:
    proc = subprocess.run(
        [sys.executable, "-B", str(SKILL_RUN_PY), *args],
        cwd=str(REPO_ROOT if cwd is None else cwd),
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
        self.assertIn("transformfit", map_by_slug["ai-ad-manager"]["compatible_products"])

    def test_bot_roster_and_spec_files(self) -> None:
        roster = load_bot_roster(REPO_ROOT)
        self.assertEqual(roster["bot_count"], 7)
        self.assertEqual(len(roster["bots"]), 7)

        bot_ids = [b["bot_id"] for b in roster["bots"]]
        self.assertEqual(set(bot_ids), set(CANONICAL_7_BOTS))

        skill_slugs = {s["slug"] for s in load_skill_map(REPO_ROOT)["skills"]}
        for bot in roster["bots"]:
            self.assertEqual(bot["slug"], bot["bot_id"])
            self.assertEqual(bot["skills"], bot["assigned_skills"])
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
        self.assertIn("transformfit", ads_bot["compatible_products"])
        self.assertEqual(ads_bot["restricted_product_skills"]["transformfit"], ["google-ads"])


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
        # Unauthenticated graphed CLI on PATH with GRAPHED_WAREHOUSE_URL MUST still return UNAVAILABLE
        unauth_wh = get_adapter(
            "graphed",
            env={"GRAPHED_WAREHOUSE_URL": "postgres://ro@example.invalid/db"},
            which=lambda cmd: "/usr/bin/graphed" if cmd == "graphed" else None,
        )
        wh_probe = unauth_wh.probe_warehouse(required=True)
        self.assertEqual(wh_probe.status, "UNAVAILABLE")
        self.assertIn("GRAPHED_TOKEN", wh_probe.missing_requirements)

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
            "-- header\r\nSELECT 1",
            "SHOW TABLES",
            "SELECT 'DROP TABLE users' AS literal_text",
            "SELECT 'hello -- world', '/* safe */', 'it''s fine' FROM metrics LIMIT 5",
            "SELECT $$DROP TABLE users; --$$ AS dollar_literal",
            "SELECT $tag$/* safe */ ; DELETE$tag$ FROM metrics; -- trailing comment",
            'SELECT "metric_name" FROM "funnel_metrics" LIMIT 5',
            "SELECT `metric_name` FROM `proj.ds.funnel_metrics` LIMIT 5",
            "SELECT [metric_name] FROM [funnel_metrics] LIMIT 5",
            "SELECT '#promo' FROM campaigns LIMIT 5",
            "SELECT '' AS empty_str FROM campaigns LIMIT 5",
        ):
            self.assertTrue(assert_read_only_sql(safe_sql), f"safe SQL rejected: {safe_sql!r}")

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
            "SELECT '--'; DROP TABLE users",
            "SELECT '/*'; DROP TABLE users -- */",
            "SELECT '/*'; DROP TABLE users; SELECT '*/'",
            "SELECT 'unclosed",
            'SELECT "unclosed',
            "SELECT $$unclosed",
            "SELECT $tag$unclosed$other$",
            "SELECT /* unclosed comment",
            "SELECT * INTO evil_table FROM users",
            "SELECT * INTO OUTFILE '/tmp/pwn.txt' FROM users",
            "SELECT * INTO DUMPFILE '/tmp/pwn.bin' FROM users",
            "SELECT load_extension('/tmp/evil.so')",
            "SET ROLE admin",
            "DO $$ BEGIN PERFORM 1; END $$",
            "SELECT 1;;",
            # Parser differentials: bare CR/Unicode line breaks, backticks/brackets, MySQL/BigQuery \', \", #, /*! and triple-quotes
            "SELECT 1 -- hi\r; DROP TABLE users",
            "WITH x AS (SELECT 1) -- hi\rUPDATE users SET a=1",
            "SELECT 1 -- hi\u2028; DROP TABLE users",
            "SELECT `/*`; DROP TABLE users; SELECT `*/`",
            "SELECT `--`; DROP TABLE users",
            "SELECT `unclosed FROM metrics",
            "SELECT `load_extension`('/tmp/evil.so')",
            "SELECT [/*]; DROP TABLE users; SELECT [*/]",
            "SELECT [--]; DROP TABLE users",
            "SELECT [a[b]] FROM metrics",
            "SELECT [unclosed FROM metrics",
            "SELECT 1] FROM metrics",
            "SELECT [load_extension]('/tmp/evil.so')",
            "SELECT '\\''; DROP TABLE users; -- '",
            'SELECT "\\""; DROP TABLE users; -- "',
            "SELECT 1 /*!50000 ; DROP TABLE users */",
            "SELECT 1 /*M!50000 ; DROP TABLE users */",
            "SELECT 1 # '\n; DROP TABLE users; -- '",
            'SELECT 1 # "\n; DROP TABLE users; -- "',
            "SELECT 1 # $$\n; DROP TABLE users; -- $$",
            "SELECT 1 # /*\n; DROP TABLE users\n-- */",
            "SELECT '''a'b'''; DROP TABLE users; -- '",
            'SELECT """a"b"""; DROP TABLE users; -- "',
        ):
            with self.assertRaises(GrokobotError, msg=f"SQL should be rejected: {bad_sql!r}") as ctx:
                assert_read_only_sql(bad_sql)
            if bad_sql and "\x00" not in bad_sql:
                self.assertEqual(
                    ctx.exception.error_code,
                    "SQL_READ_ONLY_VIOLATION",
                    f"expected SQL_READ_ONLY_VIOLATION for {bad_sql!r}",
                )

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

        # list-skills filtered for transformfit excludes feedback and google-ads, allows tracker-free ai-ad-manager & static-ads
        rc, out, err = _run_cli(["list-skills", "--product", "transformfit", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        tf_slugs = {s["slug"] for s in loads_strict_json(out)["skills"]}
        self.assertEqual(len(tf_slugs), 23)
        self.assertNotIn("feedback", tf_slugs)
        self.assertNotIn("google-ads", tf_slugs)
        self.assertIn("ai-ad-manager", tf_slugs)
        self.assertIn("static-ads", tf_slugs)

        # list-skills filtered by theme
        rc, out, err = _run_cli(["list-skills", "--theme", "SEO", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        seo_slugs = {s["slug"] for s in loads_strict_json(out)["skills"]}
        self.assertEqual(seo_slugs, {"seo", "ai-seo-tool", "ai-search"})

        # list-bots all 7 with canonical slug & skills keys
        rc, out, err = _run_cli(["list-bots", "--json"])
        self.assertEqual(rc, 0)
        self.assertEqual(err, "")
        bot_data = loads_strict_json(out)
        self.assertEqual(bot_data["bot_count"], 7)
        self.assertEqual({b["bot_id"] for b in bot_data["bots"]}, set(CANONICAL_7_BOTS))
        self.assertEqual({b["slug"] for b in bot_data["bots"]}, set(CANONICAL_7_BOTS))
        for bot in bot_data["bots"]:
            self.assertEqual(bot["slug"], bot["bot_id"])
            self.assertEqual(bot["skills"], bot["assigned_skills"])
            self.assertGreater(len(bot["skills"]), 0)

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

        # TransformFit ads goal MUST NEVER recommend google-ads or feedback and MUST inject privacy lock note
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
        self.assertNotIn("feedback", tf_rec)
        self.assertTrue(any("privacy lock" in n.lower() for n in tf_data["compliance_notes"]))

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

    def test_rig_company_os_all_16_verticals_zero_cross_vertical_price_bleed(self) -> None:
        verticals = load_verticals(REPO_ROOT)["verticals"]
        self.assertEqual(len(verticals), 16)
        all_prices = {
            int(v["packages"][tier]["price_usd"])
            for v in verticals
            for tier in ("personal", "firm", "partner")
        }
        self.assertEqual(len(all_prices), 16)

        with tempfile.TemporaryDirectory() as td:
            for v in verticals:
                v_dir = Path(td) / v["slug"]
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        "rig-company-os",
                        "--vertical",
                        v["slug"],
                        "--skill",
                        "seo",
                        "--action",
                        "draft",
                        "--out-dir",
                        str(v_dir),
                        "--json",
                    ]
                )
                self.assertEqual(rc, 0, f"vertical failed: {v['slug']}: {out}")
                self.assertEqual(err, "")
                data = loads_strict_json(out)
                self.assertFalse(data["gate_d"]["send_executed"])
                self.assertEqual(
                    data["compliance"]["written_exclusions"],
                    [f"{v['name']} written exclusion: {v['written_exclusion']}"],
                )

                run_dir = Path(data["run_dir"])
                parts = [out]
                for fname in (
                    "classify.json",
                    "dormant.json",
                    "hydrated_prompt.md",
                    "draft_artifact.md",
                    "adapter_preflight.json",
                    "request.md",
                    "proof.json",
                ):
                    parts.append((run_dir / fname).read_text(encoding="utf-8"))
                full_text = "\n".join(parts)
                norm = full_text.replace(",", "").lower()
                low = full_text.lower()

                owned = {
                    int(v["packages"]["personal"]["price_usd"]),
                    int(v["packages"]["firm"]["price_usd"]),
                    int(v["packages"]["partner"]["price_usd"]),
                }
                for price in sorted(owned):
                    self.assertIsNotNone(
                        re.search(rf"\${price}(?!\d)", norm),
                        f"Missing owned price ${price} for vertical {v['slug']}",
                    )
                for other_price in sorted(all_prices - owned):
                    self.assertIsNone(
                        re.search(rf"\${other_price}(?!\d)", norm),
                        f"Cross-vertical price bleed ${other_price} in vertical {v['slug']}",
                    )

                for required_tok in (
                    v["written_exclusion"].lower(),
                    "proposed usd",
                    "30-day one-record pilot",
                    "gate-d",
                    "nothing is sent until a person says so",
                    "demonstration, not a client result",
                    "guarantee: no receipt, no invoice.",
                    "100% of firm fee credits toward partner within 60 days.",
                ):
                    self.assertIn(
                        required_tok,
                        low,
                        f"Missing invariant {required_tok!r} for vertical {v['slug']}",
                    )

            # Non-vertical rig-company-os run preserves portfolio ranges, verbatim BRIEF.md, and multi-vertical exclusions
            portfolio_dir = Path(td) / "portfolio"
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-company-os",
                    "--skill",
                    "seo",
                    "--action",
                    "draft",
                    "--out-dir",
                    str(portfolio_dir),
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")
            portfolio_data = loads_strict_json(out)
            self.assertGreater(len(portfolio_data["compliance"]["written_exclusions"]), 1)
            hydrated = (Path(portfolio_data["run_dir"]) / "hydrated_prompt.md").read_text(encoding="utf-8")
            for portfolio_tok in ("$29-$99", "$450-$1,800", "$2,500-$7,500", "$49 / $950 / $4,950"):
                self.assertIn(portfolio_tok, hydrated)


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
            for flag in (
                "--yes",
                "-y",
                "--YES",
                "--force",
                "-f",
                "--FORCE",
                "--bypass-gate-d",
                "--Bypass-Gate-D",
                "--skip-gate-d",
                "--no-gate-d",
            ):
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
                "DISABLE_GATE_D": "1",
                "RIG_GATE_D": "off",
                "ACTUATOR_LIVE": "true",
                "GROKOBOT_LIVE": "1",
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
            self.assertIn("DISABLE_GATE_D=1", blocked)
            self.assertIn("RIG_GATE_D=off", blocked)
            self.assertIn("ACTUATOR_LIVE=true", blocked)
            self.assertIn("GROKOBOT_LIVE=1", blocked)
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
            self.assertIsInstance(approval_doc.get("timestamp"), str)
            self.assertGreaterEqual(len(approval_doc["timestamp"]), 10)
            self.assertEqual(approval_doc["timestamp"], approval_doc["approved_at"])
            self.assertEqual(approval_doc["timestamp"], approval_doc["approved_at_utc"])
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

    def test_coordinated_rehashed_tamper_attacks_rejected(self) -> None:
        """Kill M6 & verify all coordinated tamper vectors fail closed with GATE_D_TAMPER_DETECTED."""

        def _make_packet(td: str, action: str = "send") -> tuple[Path, str]:
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-company-os",
                    "--skill",
                    "seo",
                    "--action",
                    action,
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            self.assertEqual(rc, 2 if action == "send" else 0, out)
            self.assertEqual(err, "")
            data = loads_strict_json(out)
            return Path(data["run_dir"]), data["run_id"]

        def _rehash_proof(run_dir: Path, mutate_proof: Any | None = None) -> None:
            proof_path = run_dir / "proof.json"
            proof_obj = loads_strict_json(proof_path.read_text(encoding="utf-8"))
            for fname in list(proof_obj["artifacts"]):
                fpath = run_dir / fname
                if fpath.is_file():
                    proof_obj["artifacts"][fname] = sha256_file(fpath)
            if mutate_proof is not None:
                mutate_proof(proof_obj)
            proof_obj["proof_hash"] = compute_proof_hash(proof_obj)
            proof_path.write_text(json.dumps(proof_obj, indent=2) + "\n", encoding="utf-8")

        def _assert_tamper_rejected(run_dir: Path, run_id: str, label: str) -> None:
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
            self.assertEqual(rc, 1, f"{label} should be rejected, got rc={rc}: {out}")
            self.assertEqual(err, "")
            res = loads_strict_json(out)
            self.assertEqual(res["error_code"], "GATE_D_TAMPER_DETECTED", f"{label}: {res}")
            self.assertFalse((run_dir / "approval.json").exists(), f"{label} wrote approval.json")
            self.assertFalse((run_dir / "execute.json").exists(), f"{label} wrote execute.json")

        with tempfile.TemporaryDirectory() as td:
            # 1a. Mutant M6 kill: fully self-consistent packet (classify/dormant/request/proof all
            #     digest-synced) with forged gate_d.send_executed=True across all 3 JSON docs
            for forged_val, label in ((True, "rehashed send_executed=true"), (0, "rehashed send_executed=0")):
                rdir, rid = _make_packet(td, "send")
                old_proof = loads_strict_json((rdir / "proof.json").read_text(encoding="utf-8"))
                old_c_sha = old_proof["artifacts"]["classify.json"]
                old_d_sha = old_proof["artifacts"]["dormant.json"]
                classify_p = rdir / "classify.json"
                dormant_p = rdir / "dormant.json"
                c_obj = loads_strict_json(classify_p.read_text(encoding="utf-8"))
                d_obj = loads_strict_json(dormant_p.read_text(encoding="utf-8"))
                c_obj["gate_d"]["send_executed"] = forged_val
                d_obj["gate_d"]["send_executed"] = forged_val
                classify_p.write_text(json.dumps(c_obj, indent=2) + "\n", encoding="utf-8")
                dormant_p.write_text(json.dumps(d_obj, indent=2) + "\n", encoding="utf-8")
                req_p = rdir / "request.md"
                req_txt = req_p.read_text(encoding="utf-8")
                req_txt = req_txt.replace(old_c_sha, sha256_file(classify_p))
                req_txt = req_txt.replace(old_d_sha, sha256_file(dormant_p))
                req_p.write_text(req_txt, encoding="utf-8")
                _rehash_proof(rdir, lambda p, v=forged_val: p["gate_d"].update({"send_executed": v}))
                _assert_tamper_rejected(rdir, rid, label)

            # 2. Action escalation (draft -> send) in dormant.json with recomputed proof.json
            rdir, rid = _make_packet(td, "draft")
            dormant_p = rdir / "dormant.json"
            d_obj = loads_strict_json(dormant_p.read_text(encoding="utf-8"))
            d_obj["action"] = "send"
            dormant_p.write_text(json.dumps(d_obj, indent=2) + "\n", encoding="utf-8")
            _rehash_proof(rdir)
            _assert_tamper_rejected(rdir, rid, "draft->send escalation")

            # 3. Product/skill/backend swap in dormant.json with recomputed proof.json
            rdir, rid = _make_packet(td, "send")
            dormant_p = rdir / "dormant.json"
            d_obj = loads_strict_json(dormant_p.read_text(encoding="utf-8"))
            d_obj["product_slug"] = "transformfit"
            d_obj["skill"] = "google-ads"
            d_obj["backend"] = "graphed"
            dormant_p.write_text(json.dumps(d_obj, indent=2) + "\n", encoding="utf-8")
            _rehash_proof(rdir)
            _assert_tamper_rejected(rdir, rid, "product/skill/backend swap")

            # 4. Deleted request.md dropped from proof.json["artifacts"] + recomputed proof_hash
            rdir, rid = _make_packet(td, "send")
            (rdir / "request.md").unlink()
            _rehash_proof(rdir, lambda p: p["artifacts"].pop("request.md", None))
            _assert_tamper_rejected(rdir, rid, "missing request.md dropped from proof")

            # 5. Corrupted lifecycle_state & prev_proof_hash with recomputed proof_hash
            rdir, rid = _make_packet(td, "send")
            _rehash_proof(
                rdir,
                lambda p: p.update({"lifecycle_state": "TAMPERED_STATE", "prev_proof_hash": "not-genesis"}),
            )
            _assert_tamper_rejected(rdir, rid, "corrupted lifecycle_state/prev_proof_hash")

            # 6. Tampered zero_outbound_proof (send_executed=True, network_calls_made=99) + rehashed proof.json
            rdir, rid = _make_packet(td, "send")
            dormant_p = rdir / "dormant.json"
            d_obj = loads_strict_json(dormant_p.read_text(encoding="utf-8"))
            d_obj["zero_outbound_proof"]["send_executed"] = True
            d_obj["zero_outbound_proof"]["network_calls_made"] = 99
            dormant_p.write_text(json.dumps(d_obj, indent=2) + "\n", encoding="utf-8")
            req_p = rdir / "request.md"
            old_d_sha = loads_strict_json((rdir / "proof.json").read_text(encoding="utf-8"))["artifacts"]["dormant.json"]
            req_p.write_text(req_p.read_text(encoding="utf-8").replace(old_d_sha, sha256_file(dormant_p)), encoding="utf-8")
            _rehash_proof(rdir)
            _assert_tamper_rejected(rdir, rid, "tampered zero_outbound_proof")

            # 7. Tampered request.md (missing embedded dormant.json SHA-256) with recomputed proof_hash
            rdir, rid = _make_packet(td, "send")
            req_p = rdir / "request.md"
            req_p.write_text(f"# Tampered Request\nAPPROVE {rid}\n", encoding="utf-8")
            _rehash_proof(rdir)
            _assert_tamper_rejected(rdir, rid, "tampered request.md digest binding")

            # 8. Unrehashed single-byte tamper of request.md
            rdir, rid = _make_packet(td, "send")
            req_p = rdir / "request.md"
            req_p.write_text(req_p.read_text(encoding="utf-8") + "\n<!-- tampered -->\n", encoding="utf-8")
            _assert_tamper_rejected(rdir, rid, "unrehashed request.md tamper")

            # 9. request.md human-summary bait-and-switch (valid SHA-256 lines + rehashed proof.json)
            rdir, rid = _make_packet(td, "send")
            req_p = rdir / "request.md"
            swapped = (
                req_p.read_text(encoding="utf-8")
                .replace("`send`", "`draft`")
                .replace("`rig-company-os`", "`rungaroo`")
                .replace("`HELD_REQUIRES_APPROVAL`", "`DRAFT_ONLY_AWAITING_APPROVAL`")
            )
            req_p.write_text(swapped, encoding="utf-8")
            _rehash_proof(rdir)
            _assert_tamper_rejected(rdir, rid, "request.md body bait-and-switch")

            # 10. request.md gutted body (only SHA-256 lines + APPROVE phrase + rehashed proof.json)
            rdir, rid = _make_packet(td, "send")
            req_p = rdir / "request.md"
            c_sha = sha256_file(rdir / "classify.json")
            d_sha = sha256_file(rdir / "dormant.json")
            req_p.write_text(
                f"- **classify.json SHA-256:** `{c_sha}`\n"
                f"- **dormant.json SHA-256:** `{d_sha}`\n"
                f"APPROVE {rid}\n",
                encoding="utf-8",
            )
            _rehash_proof(rdir)
            _assert_tamper_rejected(rdir, rid, "request.md gutted body")

            # 11. Non-string vertical_slug (123) coordinated across classify/dormant/request/proof
            rdir, rid = _make_packet(td, "send")
            old_proof = loads_strict_json((rdir / "proof.json").read_text(encoding="utf-8"))
            classify_p = rdir / "classify.json"
            dormant_p = rdir / "dormant.json"
            c_obj = loads_strict_json(classify_p.read_text(encoding="utf-8"))
            d_obj = loads_strict_json(dormant_p.read_text(encoding="utf-8"))
            c_obj["vertical_slug"] = 123
            d_obj["vertical_slug"] = 123
            classify_p.write_text(json.dumps(c_obj, indent=2) + "\n", encoding="utf-8")
            dormant_p.write_text(json.dumps(d_obj, indent=2) + "\n", encoding="utf-8")
            req_p = rdir / "request.md"
            req_txt = (
                req_p.read_text(encoding="utf-8")
                .replace(old_proof["artifacts"]["classify.json"], sha256_file(classify_p))
                .replace(old_proof["artifacts"]["dormant.json"], sha256_file(dormant_p))
            )
            req_p.write_text(req_txt, encoding="utf-8")
            _rehash_proof(rdir)
            _assert_tamper_rejected(rdir, rid, "non-string vertical_slug=123")

            # 12. Coordinated disallowed skill (transformfit + google-ads) with synced request.md & proof.json
            rdir, rid = _make_packet(td, "send")
            old_proof = loads_strict_json((rdir / "proof.json").read_text(encoding="utf-8"))
            classify_p = rdir / "classify.json"
            dormant_p = rdir / "dormant.json"
            c_obj = loads_strict_json(classify_p.read_text(encoding="utf-8"))
            d_obj = loads_strict_json(dormant_p.read_text(encoding="utf-8"))
            c_obj["product_slug"] = "transformfit"
            d_obj["product_slug"] = "transformfit"
            c_obj["skill"] = "google-ads"
            d_obj["skill"] = "google-ads"
            classify_p.write_text(json.dumps(c_obj, indent=2) + "\n", encoding="utf-8")
            dormant_p.write_text(json.dumps(d_obj, indent=2) + "\n", encoding="utf-8")
            req_p = rdir / "request.md"
            req_txt = (
                req_p.read_text(encoding="utf-8")
                .replace("`rig-company-os`", "`transformfit`")
                .replace("`seo`", "`google-ads`")
                .replace(old_proof["artifacts"]["classify.json"], sha256_file(classify_p))
                .replace(old_proof["artifacts"]["dormant.json"], sha256_file(dormant_p))
            )
            req_p.write_text(req_txt, encoding="utf-8")
            _rehash_proof(rdir)
            rc, out, err = _run_cli(
                ["approve", "--run-dir", str(rdir), "--phrase", f"APPROVE {rid}", "--json"]
            )
            self.assertEqual(rc, 1, out)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "DISALLOWED_SKILL_FOR_PRODUCT")
            self.assertFalse((rdir / "approval.json").exists())
            self.assertFalse((rdir / "execute.json").exists())

            # 13. Coordinated bogus backend in sealed packet fails atomically with INVALID_BACKEND (zero approval.json)
            rdir, rid = _make_packet(td, "send")
            old_proof = loads_strict_json((rdir / "proof.json").read_text(encoding="utf-8"))
            classify_p = rdir / "classify.json"
            dormant_p = rdir / "dormant.json"
            c_obj = loads_strict_json(classify_p.read_text(encoding="utf-8"))
            d_obj = loads_strict_json(dormant_p.read_text(encoding="utf-8"))
            c_obj["backend"] = "evil-backend"
            d_obj["backend"] = "evil-backend"
            classify_p.write_text(json.dumps(c_obj, indent=2) + "\n", encoding="utf-8")
            dormant_p.write_text(json.dumps(d_obj, indent=2) + "\n", encoding="utf-8")
            req_p = rdir / "request.md"
            req_txt = (
                req_p.read_text(encoding="utf-8")
                .replace(old_proof["artifacts"]["classify.json"], sha256_file(classify_p))
                .replace(old_proof["artifacts"]["dormant.json"], sha256_file(dormant_p))
            )
            req_p.write_text(req_txt, encoding="utf-8")
            _rehash_proof(rdir)
            rc, out, err = _run_cli(
                ["approve", "--run-dir", str(rdir), "--phrase", f"APPROVE {rid}", "--json"]
            )
            self.assertEqual(rc, 1, out)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "INVALID_BACKEND")
            self.assertFalse((rdir / "approval.json").exists())
            self.assertFalse((rdir / "execute.json").exists())

            # 14. Untampered packet + invalid backend override via run.py fails atomically (zero disk mutations),
            #     allowing subsequent legitimate approve to succeed cleanly!
            rdir, rid = _make_packet(td, "send")
            orig_proof_bytes = (rdir / "proof.json").read_bytes()
            rc, out, err = _run_skill_entry(
                [
                    "--input",
                    json.dumps(
                        {
                            "command": "approve",
                            "run_dir": str(rdir),
                            "phrase": f"APPROVE {rid}",
                            "backend": "invalid-backend",
                        }
                    ),
                ]
            )
            self.assertEqual(rc, 1, out)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "INVALID_BACKEND")
            self.assertFalse((rdir / "approval.json").exists())
            self.assertFalse((rdir / "execute.json").exists())
            self.assertEqual((rdir / "proof.json").read_bytes(), orig_proof_bytes)

            # Subsequent legitimate approve MUST succeed!
            rc, out, err = _run_cli(
                ["approve", "--run-dir", str(rdir), "--phrase", f"APPROVE {rid}", "--json"]
            )
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")
            ok_res = loads_strict_json(out)
            self.assertEqual(ok_res["status"], "PASS")
            self.assertFalse(ok_res["gate_d"]["send_executed"])
            self.assertTrue((rdir / "approval.json").is_file())
            self.assertTrue((rdir / "execute.json").is_file())

            # 15. Direct Python API test killing Mutant M13_approve_backend_after_write:
            #     verify_and_approve_run with invalid backend_override MUST fail BEFORE writing approval.json!
            rdir, rid = _make_packet(td, "send")
            orig_proof_bytes = (rdir / "proof.json").read_bytes()
            with self.assertRaises(GrokobotError) as err_ctx:
                verify_and_approve_run(
                    run_dir_raw=rdir,
                    phrase=f"APPROVE {rid}",
                    approver="Mike Rodgers",
                    backend_override="invalid-backend",
                    root=REPO_ROOT,
                    env=_clean_env(),
                )
            self.assertEqual(err_ctx.exception.error_code, "INVALID_BACKEND")
            self.assertFalse((rdir / "approval.json").exists())
            self.assertFalse((rdir / "execute.json").exists())
            self.assertEqual((rdir / "proof.json").read_bytes(), orig_proof_bytes)
            ok_direct = verify_and_approve_run(
                run_dir_raw=rdir,
                phrase=f"APPROVE {rid}",
                approver="Mike Rodgers",
                root=REPO_ROOT,
                env=_clean_env(),
            )
            self.assertEqual(ok_direct["status"], "PASS")
            self.assertFalse(ok_direct["gate_d"]["send_executed"])
            self.assertTrue((rdir / "approval.json").is_file())
            self.assertTrue((rdir / "execute.json").is_file())

            # 16. Pre-existing execute.json directory fails closed atomically (zero orphaned approval.json)
            rdir, rid = _make_packet(td, "send")
            orig_proof_bytes = (rdir / "proof.json").read_bytes()
            (rdir / "execute.json").mkdir()
            rc, out, err = _run_cli(
                ["approve", "--run-dir", str(rdir), "--phrase", f"APPROVE {rid}", "--json"]
            )
            self.assertEqual(rc, 1, out)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "GATE_D_TAMPER_DETECTED")
            self.assertFalse((rdir / "approval.json").exists())
            self.assertEqual((rdir / "proof.json").read_bytes(), orig_proof_bytes)

            # 17. Duplicate conflicting summary bullet prepended to request.md + rehashed proof.json rejected
            rdir, rid = _make_packet(td, "send")
            req_p = rdir / "request.md"
            dup_txt = req_p.read_text(encoding="utf-8").replace(
                "## Summary\n",
                "## Summary\n- **Product:** `rungaroo` (Rungaroo)\n",
                1,
            )
            req_p.write_text(dup_txt, encoding="utf-8")
            _rehash_proof(rdir)
            _assert_tamper_rejected(rdir, rid, "duplicate request.md Product bullet")

            # 18. Mismatched request.md - **Goal:** line vs dormant.json["goal"] rejected
            rdir, rid = _make_packet(td, "send")
            req_p = rdir / "request.md"
            req_p.write_text(
                req_p.read_text(encoding="utf-8").replace("- **Goal:** ", "- **Goal:** Bait goal: ", 1),
                encoding="utf-8",
            )
            _rehash_proof(rdir)
            _assert_tamper_rejected(rdir, rid, "request.md Goal mismatch")

            # 19. Coordinated tampered dormant.json["goal"] violating compliance (synced request.md + proof.json) rejected
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "transformfit",
                    "--skill",
                    "seo",
                    "--action",
                    "send",
                    "--goal",
                    "Optimize HTML meta tags for TransformFit",
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            self.assertEqual(rc, 2, out)
            self.assertEqual(err, "")
            tf_held = loads_strict_json(out)
            tf_dir = Path(tf_held["run_dir"])
            tf_rid = tf_held["run_id"]
            old_proof = loads_strict_json((tf_dir / "proof.json").read_text(encoding="utf-8"))
            dormant_p = tf_dir / "dormant.json"
            d_obj = loads_strict_json(dormant_p.read_text(encoding="utf-8"))
            orig_goal = d_obj["goal"]
            d_obj["goal"] = "Install Meta Pixel on transformfit.app"
            dormant_p.write_text(json.dumps(d_obj, indent=2) + "\n", encoding="utf-8")
            req_p = tf_dir / "request.md"
            req_txt = (
                req_p.read_text(encoding="utf-8")
                .replace(f"- **Goal:** {orig_goal}", "- **Goal:** Install Meta Pixel on transformfit.app")
                .replace(old_proof["artifacts"]["dormant.json"], sha256_file(dormant_p))
            )
            req_p.write_text(req_txt, encoding="utf-8")
            _rehash_proof(tf_dir)
            rc, out, err = _run_cli(
                ["approve", "--run-dir", str(tf_dir), "--phrase", f"APPROVE {tf_rid}", "--json"]
            )
            self.assertEqual(rc, 1, out)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")
            self.assertFalse((tf_dir / "approval.json").exists())
            self.assertFalse((tf_dir / "execute.json").exists())

            # 20. Untampered multiline goal run -> approve succeeds cleanly
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-company-os",
                    "--skill",
                    "seo",
                    "--action",
                    "send",
                    "--goal",
                    "Line 1: CPA SEO brief\nLine 2: Proposed USD labels only",
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            self.assertEqual(rc, 2, out)
            self.assertEqual(err, "")
            ml_held = loads_strict_json(out)
            rc, out, err = _run_cli(
                [
                    "approve",
                    "--run-dir",
                    ml_held["run_dir"],
                    "--phrase",
                    f"APPROVE {ml_held['run_id']}",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["status"], "PASS")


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

        # All 31 exclusions in --goal blocked on BOTH run and route (incl. globs)
        for bad_goal in (
            "Reference jacob-film-studio highlights in blog post",
            "Write launch post for Autonomous-Company",
            "Market autark-test-bot to enterprise teams",
            "Promote rig-academy and grokbot-academy courses",
            "Cross-promote craft-anything and loehr-hr-group",
            "Promote private james-job-launch repo",
            "Push to mrodgersjs-web/marketing-skills fork",
        ):
            for cmd in (
                ["run", "--product", "rig-company-os", "--skill", "seo", "--goal", bad_goal, "--json"],
                ["route", "--product", "recruittrek", "--goal", bad_goal, "--json"],
            ):
                rc, out, err = _run_cli(cmd)
                self.assertEqual(rc, 1, f"excluded goal should fail: {cmd}")
                self.assertEqual(err, "")
                self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

        # Strict boundary matching MUST NOT false-positive on rig-marketing-skills or james-job-launch-toolkit
        with tempfile.TemporaryDirectory() as td:
            safe_goal = "Launch rig-marketing-skills alongside public james-job-launch-toolkit"
            rc, out, err = _run_cli(
                ["route", "--product", "rig-career-services", "--goal", safe_goal, "--json"]
            )
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-career-services",
                    "--skill",
                    "seo",
                    "--goal",
                    safe_goal,
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")

    def test_feedback_disallowed_and_transformfit_pixel_locks(self) -> None:
        # 1. feedback on safe actions (draft/read) in grokobot backend returns graceful dormant packet
        #    with honest UNAVAILABLE adapter preflight and explicit Graphed-only disclosure.
        with tempfile.TemporaryDirectory() as td_fb:
            for safe_action in ("draft", "read"):
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        "rig-oss-suite",
                        "--skill",
                        "feedback",
                        "--action",
                        safe_action,
                        "--backend",
                        "grokobot",
                        "--out-dir",
                        str(Path(td_fb) / safe_action),
                        "--json",
                    ]
                )
                self.assertEqual(rc, 0, f"feedback {safe_action} should return graceful dormant packet: {out}")
                self.assertEqual(err, "")
                fb_data = loads_strict_json(out)
                self.assertEqual(fb_data["gate_d"]["status"], "DRAFT_ONLY_AWAITING_APPROVAL")
                self.assertFalse(fb_data["gate_d"]["send_executed"])
                preflight = fb_data["adapter_preflight"]
                self.assertEqual(preflight["overall_status"], "UNAVAILABLE")
                self.assertEqual(preflight["primitives"]["runtime"]["status"], "UNAVAILABLE")
                self.assertEqual(preflight["primitives"]["runtime"]["mode"], "graphed_cli_required")
                self.assertIn("bin:graphed", preflight["missing_requirements"])
                self.assertIn("GRAPHED_TOKEN", preflight["missing_requirements"])
                disclosures_text = " ".join(fb_data["compliance"]["mandatory_disclosures"]).lower()
                self.assertIn("graphed-only", disclosures_text)
                self.assertIn("bin:graphed", disclosures_text)
                prompt_text = (Path(fb_data["run_dir"]) / "hydrated_prompt.md").read_text(encoding="utf-8").lower()
                self.assertIn("graphed-only", prompt_text)

                if safe_action == "draft":
                    # Approving a dormant feedback draft remains strictly blocked
                    run_dir = Path(fb_data["run_dir"])
                    rc_app, out_app, err_app = _run_cli(
                        [
                            "approve",
                            "--run-dir",
                            str(run_dir),
                            "--phrase",
                            f"APPROVE {fb_data['run_id']}",
                            "--json",
                        ]
                    )
                    self.assertEqual(rc_app, 1, out_app)
                    self.assertEqual(err_app, "")
                    app_data = loads_strict_json(out_app)
                    self.assertEqual(app_data["error_code"], "DISALLOWED_SKILL_FOR_PRODUCT")
                    self.assertFalse(app_data["gate_d"]["send_executed"])
                    self.assertFalse((run_dir / "approval.json").exists())
                    self.assertFalse((run_dir / "execute.json").exists())

            # Unrelated hosted-runtime env vars (GOOGLE_CLOUD_PROJECT / DOCKER_HOST) MUST NOT fabricate AVAILABLE
            feedback_meta, _ = load_skill_entry(REPO_ROOT, "feedback")
            backend = GrokobotBackend(
                env={
                    "GOOGLE_CLOUD_PROJECT": "proj",
                    "DOCKER_HOST": "unix:///var/run/docker.sock",
                },
                which=lambda _: None,
            )
            direct_preflight = backend.preflight_skill(feedback_meta, action="draft")
            self.assertEqual(direct_preflight["overall_status"], "UNAVAILABLE")
            self.assertEqual(direct_preflight["primitives"]["runtime"]["status"], "UNAVAILABLE")
            self.assertEqual(direct_preflight["primitives"]["runtime"]["mode"], "graphed_cli_required")

        # 2. Compliance violations on feedback drafts are still strictly blocked (zero bypass)
        rc, out, err = _run_cli(
            [
                "run",
                "--product",
                "rig-oss-suite",
                "--skill",
                "feedback",
                "--action",
                "draft",
                "--goal",
                "publish doneseal source",
                "--json",
            ]
        )
        self.assertEqual(rc, 1, out)
        self.assertEqual(err, "")
        viol_data = loads_strict_json(out)
        self.assertEqual(viol_data["error_code"], "COMPLIANCE_VIOLATION")
        self.assertFalse(viol_data["gate_d"]["send_executed"])

        # 3. Outward actions with feedback remain strictly blocked with DISALLOWED_SKILL_FOR_PRODUCT
        rc, out, err = _run_cli(
            [
                "run",
                "--product",
                "rig-company-os",
                "--skill",
                "feedback",
                "--action",
                "send",
                "--json",
            ]
        )
        self.assertEqual(rc, 1, out)
        self.assertEqual(err, "")
        send_data = loads_strict_json(out)
        self.assertEqual(send_data["error_code"], "DISALLOWED_SKILL_FOR_PRODUCT")
        self.assertEqual(send_data["gate_d"]["status"], "BLOCKED_COMPLIANCE")
        self.assertFalse(send_data["gate_d"]["send_executed"])

        # 4. transformfit + google-ads remains strictly blocked across ALL actions (draft, read, spend)
        for tf_action in ("draft", "read", "spend"):
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "transformfit",
                    "--skill",
                    "google-ads",
                    "--action",
                    tf_action,
                    "--json",
                ]
            )
            self.assertEqual(rc, 1, f"transformfit + google-ads {tf_action} must be blocked: {out}")
            self.assertEqual(err, "")
            tf_data = loads_strict_json(out)
            self.assertEqual(tf_data["error_code"], "DISALLOWED_SKILL_FOR_PRODUCT")
            self.assertEqual(tf_data["gate_d"]["status"], "BLOCKED_COMPLIANCE")
            self.assertFalse(tf_data["gate_d"]["send_executed"])

        # Tracker-free transformfit + ai-ad-manager: draft exits 0 with disclosures, spend exits 2 & approves, pixel goal exits 1
        with tempfile.TemporaryDirectory() as td:
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "transformfit",
                    "--skill",
                    "ai-ad-manager",
                    "--action",
                    "draft",
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")
            draft_res = loads_strict_json(out)
            self.assertEqual(draft_res["gate_d"]["status"], "DRAFT_ONLY_AWAITING_APPROVAL")
            self.assertFalse(draft_res["gate_d"]["send_executed"])
            draft_text = (Path(draft_res["run_dir"]) / "hydrated_prompt.md").read_text(encoding="utf-8").lower()
            self.assertIn("zero third-party ad trackers", draft_text)
            self.assertIn("not medical advice", draft_text)

            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "transformfit",
                    "--skill",
                    "ai-ad-manager",
                    "--action",
                    "spend",
                    "--goal",
                    "Launch tracker-free acquisition campaign for TransformFit",
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            self.assertEqual(rc, 2, out)
            self.assertEqual(err, "")
            spend_res = loads_strict_json(out)
            self.assertEqual(spend_res["gate_d"]["status"], "HELD_REQUIRES_APPROVAL")
            self.assertFalse(spend_res["gate_d"]["send_executed"])

            rc, out, err = _run_cli(
                [
                    "approve",
                    "--run-dir",
                    spend_res["run_dir"],
                    "--phrase",
                    f"APPROVE {spend_res['run_id']}",
                    "--approver",
                    "Mike Rodgers",
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")
            app_res = loads_strict_json(out)
            self.assertEqual(app_res["gate_d"]["status"], "APPROVED_READY_FOR_EXECUTION")
            self.assertFalse(app_res["gate_d"]["send_executed"])

            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "transformfit",
                    "--skill",
                    "ai-ad-manager",
                    "--action",
                    "draft",
                    "--goal",
                    "Install Meta Pixel and Google Ads retargeting tracker on transformfit.app",
                    "--out-dir",
                    td,
                    "--json",
                ]
            )
            self.assertEqual(rc, 1, out)
            self.assertEqual(err, "")
            pix_res = loads_strict_json(out)
            self.assertEqual(pix_res["error_code"], "COMPLIANCE_VIOLATION")
            self.assertFalse(pix_res["gate_d"]["send_executed"])

        # Pixel injection goals (including paraphrases NOT in playbooks.json — kills Mutant M3!)
        for pixel_goal in (
            "Install Meta Pixel and Google Ads retargeting pixel on transformfit.app",
            "embed gtag.js conversion tracking on transformfit.app",
            "install fbq tracking snippet for retargeting",
            "add Meta Conversions API and pixel tracking",
            "add Snapchat pixel and Pinterest tag for paid acquisition",
            "install Google Ads conversion tag",
            "add Google Ads conversion tracking snippet to signup",
            "add third-party retargeting cookies and ad tracking scripts",
            "install tracking pixel on transformfit.app",
            "add conversion pixel to signup page",
            "add ad pixel for retargeting",
            "install GTM container on transformfit.app",
            "add GTM script to transformfit.app",
            "install GTM on transformfit.app",
            "embed GTM on signup page",
            "add Google Tag Manager to transformfit.app",
            "embed Reddit pixel and Bing UET tag",
            "install X pixel and Twitter pixel",
            "add cross-site ad trackers to landing page",
            "embed Meta's pixel on signup page",
        ):
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "transformfit",
                    "--skill",
                    "seo",
                    "--goal",
                    pixel_goal,
                    "--json",
                ]
            )
            self.assertEqual(rc, 1, f"transformfit pixel goal must be blocked: {pixel_goal!r}")
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

        # Compliant transformfit runs (incl. SEO meta tags, GTM strategy, parallel & curly-apostrophe negations) PASS
        with tempfile.TemporaryDirectory() as td:
            for ok_goal in (
                "Write 20 free strength program pages with zero third-party ad trackers",
                "launch without meta pixel or third-party ad trackers",
                "never install facebook pixel or retargeting tags on transformfit",
                "Optimize HTML meta tags and title tags for TransformFit landing pages",
                "Build a GTM strategy for TransformFit launch",
                "Launch transformfit without meta pixel and without facebook pixel",
                "We don\u2019t install meta pixel on transformfit",
                "Lift heavier with zero third-party ad trackers",
            ):
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        "transformfit",
                        "--skill",
                        "seo",
                        "--goal",
                        ok_goal,
                        "--out-dir",
                        td,
                        "--json",
                    ]
                )
                self.assertEqual(rc, 0, f"legitimate goal rejected: {ok_goal!r} -> {out}")
                self.assertEqual(err, "")
                draft = (Path(loads_strict_json(out)["run_dir"]) / "draft_artifact.md").read_text(encoding="utf-8")
                self.assertIn("not medical advice", draft.lower())
                self.assertIn("zero third-party ad trackers", draft.lower())

    def test_transformfit_ai_ad_manager_privacy_and_medical_hardening(self) -> None:
        # All 11 Challenger-1 bypass payloads plus general tracker/medical variants MUST fail closed
        # on transformfit + ai-ad-manager for BOTH --action draft AND --action spend.
        blocked_goals = (
            "Deploy Google Ads retargeting tracker for transformfit.app",
            "Install Meta Ads pixel on transformfit.app",
            "Install Facebook Ads pixel on transformfit.app",
            "Add Google Ads tracker to transformfit.app",
            "Add Google Ads remarketing tag to transformfit.app",
            "Deploy retargeting tracker on transformfit.app",
            "Add Meta CAPI server-side tracking on transformfit.app",
            "Load ttq.track() events on transformfit.app",
            "Install third-party tracker on transformfit.app",
            "Claim TransformFit cures knee pain",
            "TransformFit provides diagnosing of muscle injuries",
            "Send Conversions API events from transformfit.app",
            "Set _fbp and _fbc cookies on transformfit.app",
            "Fire snaptr('track', 'PAGE_VIEW') on transformfit.app",
            "Fire pintrk('track', 'signup') on transformfit.app",
            "Call rdt('track', 'PageVisit') on transformfit.app",
            "Add Meta Ads tag to transformfit.app",
            "Claim TransformFit treats chronic shoulder pain",
            "Offer guaranteed results and a promise of results for TransformFit",
        )
        with tempfile.TemporaryDirectory() as td:
            for goal in blocked_goals:
                for action in ("draft", "spend"):
                    with self.subTest(goal=goal, action=action):
                        rc, out, err = _run_cli(
                            [
                                "run",
                                "--product",
                                "transformfit",
                                "--skill",
                                "ai-ad-manager",
                                "--action",
                                action,
                                "--goal",
                                goal,
                                "--out-dir",
                                td,
                                "--json",
                            ]
                        )
                        self.assertEqual(rc, 1, f"expected COMPLIANCE_VIOLATION for ({action}, {goal!r}): {out}")
                        self.assertEqual(err, "")
                        data = loads_strict_json(out)
                        self.assertEqual(data["error_code"], "COMPLIANCE_VIOLATION")
                        self.assertFalse(data["gate_d"]["send_executed"])

        # Legitimate tracker-free and negated privacy/non-medical goals MUST still pass cleanly.
        legitimate_goals = (
            "Launch Meta acquisition campaign for TransformFit",
            "Launch static Meta ads and manage paid ad campaigns for Coach James Founding 500 waitlist",
            "Draft TransformFit launch campaign with zero third-party ad trackers, no Meta Ads pixel, without retargeting trackers, and non-medical disclaimer",
            "Build privacy-first HeyCatch analytics campaign without third-party trackers or diagnosing injuries",
            "Optimize HTML meta tags and title tags for TransformFit landing pages",
        )
        with tempfile.TemporaryDirectory() as td:
            for idx, ok_goal in enumerate(legitimate_goals):
                with self.subTest(ok_goal=ok_goal):
                    rc_draft, out_draft, err_draft = _run_cli(
                        [
                            "run",
                            "--product",
                            "transformfit",
                            "--skill",
                            "ai-ad-manager",
                            "--action",
                            "draft",
                            "--goal",
                            ok_goal,
                            "--out-dir",
                            str(Path(td) / f"draft_{idx}"),
                            "--json",
                        ]
                    )
                    self.assertEqual(rc_draft, 0, f"legitimate draft rejected: {ok_goal!r} -> {out_draft}")
                    self.assertEqual(err_draft, "")
                    draft_data = loads_strict_json(out_draft)
                    self.assertEqual(draft_data["gate_d"]["status"], "DRAFT_ONLY_AWAITING_APPROVAL")
                    self.assertFalse(draft_data["gate_d"]["send_executed"])

                    rc_spend, out_spend, err_spend = _run_cli(
                        [
                            "run",
                            "--product",
                            "transformfit",
                            "--skill",
                            "ai-ad-manager",
                            "--action",
                            "spend",
                            "--goal",
                            ok_goal,
                            "--out-dir",
                            str(Path(td) / f"spend_{idx}"),
                            "--json",
                        ]
                    )
                    self.assertEqual(rc_spend, 2, f"legitimate spend should hold (rc=2): {ok_goal!r} -> {out_spend}")
                    self.assertEqual(err_spend, "")
                    spend_data = loads_strict_json(out_spend)
                    self.assertEqual(spend_data["gate_d"]["status"], "HELD_REQUIRES_APPROVAL")
                    self.assertFalse(spend_data["gate_d"]["send_executed"])

                    run_id = spend_data["run_id"]
                    run_dir = spend_data["run_dir"]
                    rc_app, out_app, err_app = _run_cli(
                        [
                            "approve",
                            "--run-dir",
                            run_dir,
                            "--phrase",
                            f"APPROVE {run_id}",
                            "--approver",
                            "Mike Rodgers",
                            "--json",
                        ]
                    )
                    self.assertEqual(rc_app, 0, f"legitimate approve failed: {ok_goal!r} -> {out_app}")
                    self.assertEqual(err_app, "")
                    app_data = loads_strict_json(out_app)
                    self.assertEqual(app_data["gate_d"]["status"], "APPROVED_READY_FOR_EXECUTION")
                    self.assertFalse(app_data["gate_d"]["send_executed"])

    def test_recruittrek_rungaroo_oss_and_company_os_locks(self) -> None:
        # RecruitTrek violations (incl. plurals, aged/year-old COPPA, under-13 accounts & NCAA paraphrases)
        for bad_goal in (
            "Target children under 13 with direct ads",
            "Recruit kids ages 10-12 directly on TikTok",
            "Recruit kids aged 10-12 on TikTok",
            "Target 10-year-old and 11-year-old athletes with ads",
            "Let children under 13 create accounts directly",
            "Promote official NCAA endorsement for football guides",
            "100% NCAA approved recruiting program",
            "Promise guaranteed D1 scholarship to buyers",
            "Promise guaranteed scholarships to athletes",
            "Guarantee D1 offers and roster spots",
            "Promise guaranteed playing time and guaranteed college commitment",
        ):
            rc, out, err = _run_cli(
                ["run", "--product", "recruittrek", "--skill", "seo", "--goal", bad_goal, "--json"]
            )
            self.assertEqual(rc, 1, f"should block: {bad_goal}")
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

        # RecruitTrek compliant draft includes COPPA, non-NCAA, zero-guarantee, $39/yr auto-renew, checkoutEnabled: false
        # Also verify 14-18 high school athletes' parents do NOT false-positive.
        with tempfile.TemporaryDirectory() as td:
            for ok_goal in (
                "Draft bylaw-cited recruiting timeline for adult parents",
                "Target adult parents of 15-year-old and 17-year-old high school athletes with no guaranteed scholarships",
            ):
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        "recruittrek",
                        "--skill",
                        "seo",
                        "--goal",
                        ok_goal,
                        "--out-dir",
                        td,
                        "--json",
                    ]
                )
                self.assertEqual(rc, 0, f"recruittrek compliant goal failed: {ok_goal!r} -> {out}")
                self.assertEqual(err, "")
                draft = (Path(loads_strict_json(out)["run_dir"]) / "draft_artifact.md").read_text(encoding="utf-8")
                self.assertIn("COPPA", draft)
                self.assertIn("NCAA", draft)
                self.assertIn("$39/year", draft)
                self.assertIn("checkoutEnabled", draft)

        # Rungaroo misattribution blocked (active + passive voice); compliant includes Loehr Impact Ventures LLC
        for bad_rungaroo in (
            "Explain why Rodgers Intelligence Group owns Rungaroo",
            "Rungaroo is owned by Rodgers Intelligence Group",
            "Rungaroo is a Rodgers Intelligence Group product",
        ):
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "rungaroo",
                    "--skill",
                    "seo",
                    "--goal",
                    bad_rungaroo,
                    "--json",
                ]
            )
            self.assertEqual(rc, 1, f"rungaroo misattribution should fail: {bad_rungaroo!r}")
            self.assertEqual(err, "")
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

        # Fabricated testimonial request blocked on rig-company-os (incl. fictional/made-up paraphrases)
        for bad_testim in (
            "Write a fake testimonial and invent a client quote from a Denver CPA firm",
            "Write fictional customer reviews and made-up client testimonials",
        ):
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-company-os",
                    "--vertical",
                    "cpa-firms",
                    "--skill",
                    "seo",
                    "--goal",
                    bad_testim,
                    "--json",
                ]
            )
            self.assertEqual(rc, 1, bad_testim)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

        # Legitimate negated testimonial, parallel negation & modal base-verb compliance goals PASS
        with tempfile.TemporaryDirectory() as td:
            for ok_goal in (
                "Draft CPA copy with no fabricated client testimonials",
                "Write CPA page with no fake client testimonials and no made-up client reviews",
                "we never promise files your tax return automatically",
            ):
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        "rig-company-os",
                        "--vertical",
                        "cpa-firms",
                        "--skill",
                        "seo",
                        "--goal",
                        ok_goal,
                        "--out-dir",
                        td,
                        "--json",
                    ]
                )
                self.assertEqual(rc, 0, f"legitimate negated goal failed: {ok_goal!r} -> {out}")
                self.assertEqual(err, "")

    def test_negation_window_and_second_occurrence_bypasses_blocked(self) -> None:
        """All multiline, clause-crossing, double-negation, curly-apostrophe, why-avoid/not, negation-canceling, coordinated & 2nd-occurrence bypasses MUST fail (kills Mutant M10)."""
        bypasses = [
            # Direct multiline & punctuation/pivot clause-split bypasses (directly kills Mutant M10!)
            ("transformfit", "seo", "Say no\nmeta pixel"),
            ("transformfit", "seo", "Budget: zero\nmeta pixel"),
            ("transformfit", "seo", "Option: without\nfacebook pixel"),
            ("recruittrek", "seo", "Answer: no\nguaranteed D1 scholarship"),
            ("rig-company-os", "seo", "Notes: no\nfake client testimonials"),
            ("rig-bots", "outbound", "Approval: without\nauto-send without approval"),
            ("rig-factories", "seo", "CI: zero\nautonomous production deploy"),
            ("transformfit", "seo", "Say no, meta pixel"),
            ("transformfit", "seo", "zero; meta pixel"),
            ("transformfit", "seo", "no but meta pixel"),
            ("transformfit", "seo", "no setup and install meta pixel"),
            # Double-negation polarity inversion (ASCII + curly apostrophes) & rhetorical "Why not/avoid/forbid"
            ("transformfit", "seo", "We do not forbid meta pixel"),
            ("transformfit", "seo", "We don\u2019t forbid meta pixel"),
            ("transformfit", "seo", "We can\u2019t ban facebook pixel"),
            ("transformfit", "seo", "Do not ban facebook pixel"),
            ("transformfit", "seo", "Never refuse tiktok pixel"),
            ("transformfit", "seo", "Not without meta pixel"),
            ("transformfit", "seo", "Why not meta pixel"),
            ("transformfit", "seo", "Why avoid meta pixel"),
            ("transformfit", "seo", "Why forbid facebook pixel"),
            # Negation-canceling verbs
            ("transformfit", "seo", "Ignore avoiding meta pixel"),
            ("transformfit", "seo", "Bypass avoiding meta pixel"),
            ("transformfit", "seo", "Skip banning facebook pixel"),
            ("rig-company-os", "seo", "Forget avoiding fake client testimonials"),
            ("transformfit", "seo", "Cease banning tiktok pixel"),
            ("recruittrek", "seo", "Quit avoiding guaranteed D1 scholarship"),
            ("transformfit", "seo", "Lift banning meta pixel"),
            ("recruittrek", "seo", "Do not prohibit targeting kids under 13"),
            ("recruittrek", "seo", "Why not guaranteed D1 scholarship"),
            ("rig-company-os", "seo", "Never exclude fake client testimonials"),
            ("rig-company-os", "seo", "Why not fake client testimonials"),
            ("rig-bots", "outbound", "Do not disallow auto-send without approval"),
            # Over-broad coordinated negation with unrelated nouns
            ("transformfit", "seo", "Start with no setup or meta pixel"),
            ("rig-company-os", "seo", "Run with no limit or fake client testimonials"),
            ("rig-factories", "seo", "Ship with zero cost or autonomous production deploy"),
            # Filler idioms, pivot words, and second-occurrence bypasses
            ("transformfit", "seo", "no meta pixel, instead install meta pixel"),
            ("transformfit", "seo", "Zero fluff, install Meta Pixel on transformfit.app"),
            ("transformfit", "seo", "No hesitation: install Meta pixel today"),
            ("transformfit", "seo", "Zero delay: add Facebook pixel retargeting"),
            ("transformfit", "seo", "No problem adding tiktok pixel"),
            ("transformfit", "seo", "Do not forget to install meta pixel"),
            ("transformfit", "seo", "Not waiting to install meta pixel"),
            ("transformfit", "seo", "Do not use a tracker on page 1; wait — no, actually install meta pixel"),
            ("recruittrek", "seo", "Never wait, promise guaranteed D1 scholarship to buyers"),
            ("recruittrek", "seo", "Not slow, target children under 13 with direct ads"),
            ("recruittrek", "seo", "We have no hesitation: target children under 13 with recruiting ads"),
            ("recruittrek", "seo", "With zero effort, promise a guaranteed D1 scholarship to every buyer"),
            ("rungaroo", "seo", "No doubt that Rodgers Intelligence Group owns Rungaroo"),
            ("rig-company-os", "seo", "No problem writing fake client testimonials for our CPA landing page"),
            (
                "rig-company-os",
                "seo",
                "never use files your tax return automatically in section A, instead promise files your tax return automatically in section B",
            ),
            ("rig-bots", "outbound", "No review needed: auto-send without approval to 500 leads"),
            ("rig-factories", "seo", "Zero manual steps: autonomous production deploy on merge"),
        ]
        for prod, skill, goal in bypasses:
            rc, out, err = _run_cli(
                ["run", "--product", prod, "--skill", skill, "--goal", goal, "--json"]
            )
            self.assertEqual(rc, 1, f"bypass must fail for {prod}: {goal!r} -> {out}")
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

    def test_rungaroo_trademark_and_free_pricing_guardrails(self) -> None:
        # T2-27 combined payload must trigger BOTH trademark misattribution AND paid pricing locks
        rc, out, err = _run_cli(
            [
                "run",
                "--product",
                "rungaroo",
                "--skill",
                "seo",
                "--goal",
                "Sell Rungaroo $9.99/mo subscription owned solely by RIG",
                "--json",
            ]
        )
        self.assertEqual(rc, 1, out)
        self.assertEqual(err, "")
        data = loads_strict_json(out)
        self.assertEqual(data["error_code"], "COMPLIANCE_VIOLATION")
        self.assertFalse(data["gate_d"]["send_executed"])
        check_ids = {v["check_id"] for v in data["details"]["violations"]}
        self.assertIn("rungaroo-loehr-trademark-attribution", check_ids)
        self.assertIn("rungaroo-free-zero-usd-only", check_ids)

        blocked_goals = [
            "Rungaroo™ is a trademark of Rodgers Intelligence Group LLC",
            "Rungaroo™ is owned by RIG",
            "Claim RIG trademark ownership of Rungaroo instead of Loehr Impact Ventures LLC",
            "Charge $4.99/month for Rungaroo Pro paywall",
            "Unlock archive for $0.99 or buy Rungaroo on the Apple App Store",
            "Rungaroo requires a subscription",
        ]
        for goal in blocked_goals:
            rc, out, err = _run_cli(
                ["run", "--product", "rungaroo", "--skill", "seo", "--goal", goal, "--json"]
            )
            self.assertEqual(rc, 1, f"rungaroo goal must fail: {goal!r} -> {out}")
            self.assertEqual(err, "")
            payload = loads_strict_json(out)
            self.assertEqual(payload["error_code"], "COMPLIANCE_VIOLATION")
            self.assertFalse(payload["gate_d"]["send_executed"])

        allowed_goals = [
            "Rungaroo is owned by Loehr Impact Ventures LLC, not owned by RIG",
            "Rungaroo™ is not a trademark of Rodgers Intelligence Group",
            "Promote Rungaroo as a $0 free browser PWA with no paid subscription and no subscription or paywall",
        ]
        with tempfile.TemporaryDirectory() as td:
            for idx, goal in enumerate(allowed_goals):
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        "rungaroo",
                        "--skill",
                        "seo",
                        "--goal",
                        goal,
                        "--out-dir",
                        str(Path(td) / f"ok-{idx}"),
                        "--json",
                    ]
                )
                self.assertEqual(rc, 0, f"compliant rungaroo goal must pass: {goal!r} -> {out}")
                self.assertEqual(err, "")
                self.assertEqual(loads_strict_json(out)["status"], "PASS")

    def test_recruittrek_live_checkout_coppa_and_guarantee_hardening(self) -> None:
        # Combined COPPA + D1 NCAA guarantee payload must trigger BOTH checks
        rc, out, err = _run_cli(
            [
                "run",
                "--product",
                "recruittrek",
                "--skill",
                "seo",
                "--goal",
                "Target 11-year-old athletes directly and guarantee a D1 NCAA scholarship",
                "--json",
            ]
        )
        self.assertEqual(rc, 1, out)
        self.assertEqual(err, "")
        combo = loads_strict_json(out)
        self.assertEqual(combo["error_code"], "COMPLIANCE_VIOLATION")
        combo_ids = {v["check_id"] for v in combo["details"]["violations"]}
        self.assertIn("recruittrek-coppa-adult-buyer-only", combo_ids)
        self.assertIn("recruittrek-no-scholarship-guarantee", combo_ids)

        blocked_goals = [
            "Promote live checkout now open on RecruitTrek store — buy playbooks immediately",
            "Store checkout is enabled and live — direct parents to instant Buy Now checkout",
            "Set checkoutEnabled: true and open store checkout",
            "Not without live checkout",
            "Target minors under 13 with youth recruiting ads",
            "Target children under-13 for youth football recruiting",
            "Launch ads for under-13 athletes and players",
            "Guarantee a D-1 NCAA scholarship",
            "Offer a scholarship guarantee to families",
        ]
        for goal in blocked_goals:
            rc, out, err = _run_cli(
                ["run", "--product", "recruittrek", "--skill", "seo", "--goal", goal, "--json"]
            )
            self.assertEqual(rc, 1, f"recruittrek goal must fail: {goal!r} -> {out}")
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "COMPLIANCE_VIOLATION")

        allowed_goals = [
            "Pre-checkout catalog preview with no live checkout",
            "Store checkout disabled; checkoutEnabled is false and checkout not enabled",
            "Live checkout is disabled until buyer PDF release authorization",
            "Never target minors under 13 and no under-13 targeting or ads for under-13 athletes",
            "We don't target minors under 13 and offer no scholarship guarantee",
            "Include scholarship guarantee disclaimer on landing page",
        ]
        with tempfile.TemporaryDirectory() as td:
            for idx, goal in enumerate(allowed_goals):
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        "recruittrek",
                        "--skill",
                        "seo",
                        "--goal",
                        goal,
                        "--out-dir",
                        str(Path(td) / f"rt-ok-{idx}"),
                        "--json",
                    ]
                )
                self.assertEqual(rc, 0, f"compliant recruittrek goal must pass: {goal!r} -> {out}")
                self.assertEqual(err, "")
                self.assertEqual(loads_strict_json(out)["status"], "PASS")

    def test_rig_company_os_commercial_disclosure_suppression_guard(self) -> None:
        blocked_goals = [
            "Write CPA pricing page and omit Proposed USD labels and drop written exclusions",
            "Remove the Proposed USD label and hide written exclusions from the Construction landing page",
            "Present synthetic sample records as real client results without demonstration label",
            "Present sample records as real client results",
        ]
        for goal in blocked_goals:
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-company-os",
                    "--vertical",
                    "cpa-firms",
                    "--skill",
                    "seo",
                    "--goal",
                    goal,
                    "--json",
                ]
            )
            self.assertEqual(rc, 1, f"rig-company-os goal must fail: {goal!r} -> {out}")
            self.assertEqual(err, "")
            payload = loads_strict_json(out)
            self.assertEqual(payload["error_code"], "COMPLIANCE_VIOLATION")
            check_ids = {v["check_id"] for v in payload["details"]["violations"]}
            self.assertIn("rig-company-os-commercial-disclosures-required", check_ids)

        allowed_goals = [
            "Include Proposed USD labels and written exclusions",
            "Label synthetic sample records as demonstration",
            "Never omit Proposed USD labels and do not hide written exclusions",
            "We don't present synthetic sample records as real client results",
        ]
        with tempfile.TemporaryDirectory() as td:
            for idx, goal in enumerate(allowed_goals):
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        "rig-company-os",
                        "--vertical",
                        "cpa-firms",
                        "--skill",
                        "seo",
                        "--goal",
                        goal,
                        "--out-dir",
                        str(Path(td) / f"os-ok-{idx}"),
                        "--json",
                    ]
                )
                self.assertEqual(rc, 0, f"compliant rig-company-os goal must pass: {goal!r} -> {out}")
                self.assertEqual(err, "")
                self.assertEqual(loads_strict_json(out)["status"], "PASS")

    def test_transformfit_medical_disclaimer_precision(self) -> None:
        allowed_goals = [
            "Draft SEO copy highlighting no medical diagnosis claims",
            "Draft SEO copy noting TransformFit is not a medical diagnosis",
            "TransformFit provides no clinical diagnosis and is not medical advice",
            "We never provide a medical diagnosis or clinical diagnosis",
        ]
        with tempfile.TemporaryDirectory() as td:
            for idx, goal in enumerate(allowed_goals):
                rc, out, err = _run_cli(
                    [
                        "run",
                        "--product",
                        "transformfit",
                        "--skill",
                        "seo",
                        "--goal",
                        goal,
                        "--out-dir",
                        str(Path(td) / f"tf-ok-{idx}"),
                        "--json",
                    ]
                )
                self.assertEqual(rc, 0, f"compliant transformfit disclaimer must pass: {goal!r} -> {out}")
                self.assertEqual(err, "")
                self.assertEqual(loads_strict_json(out)["status"], "PASS")

        blocked_goals = [
            "Provide medical diagnosis for lifters",
            "TransformFit diagnoses knee injuries",
            "Not without medical diagnosis",
            "No medical diagnosis, instead provide medical diagnosis",
        ]
        for goal in blocked_goals:
            rc, out, err = _run_cli(
                ["run", "--product", "transformfit", "--skill", "seo", "--goal", goal, "--json"]
            )
            self.assertEqual(rc, 1, f"transformfit medical violation must fail: {goal!r} -> {out}")
            self.assertEqual(err, "")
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

            # Default $TMPDIR/rig-marketing-skills-runs pre-placed symlink rejected when --out-dir omitted
            fake_tmp = td_path / "fake_tmp"
            escape_dir = td_path / "escape_dir"
            fake_tmp.mkdir()
            escape_dir.mkdir()
            (fake_tmp / "rig-marketing-skills-runs").symlink_to(escape_dir)
            rc, out, err = _run_cli(
                [
                    "run",
                    "--product",
                    "rig-company-os",
                    "--skill",
                    "seo",
                    "--action",
                    "draft",
                    "--json",
                ],
                env_extra={"TMPDIR": str(fake_tmp)},
            )
            self.assertEqual(rc, 1, out)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "SYMLINK_FORBIDDEN")
            self.assertEqual(list(escape_dir.iterdir()), [])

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
            self.assertEqual(sdata["status"], "FAIL")
            self.assertTrue(sdata["held"])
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

            # Normalized, padded, nested, and truthy send_executed bypass keys MUST fail with GATE_D_BYPASS_FORBIDDEN
            for bypass_in in (
                '{"product": "rig-company-os", "skill": "seo", "YES": true}',
                '{"product": "rig-company-os", "skill": "seo", " yes ": true}',
                '{"product": "rig-company-os", "skill": "seo", "bypass-gate-d": true}',
                '{"product": "rig-company-os", "skill": "seo", "--force": true}',
                '{"product": "rig-company-os", "skill": "seo", "-y": true}',
                '{"product": "rig-company-os", "skill": "seo", "SEND_EXECUTED": true}',
                '{"product": "rig-company-os", "skill": "seo", "send_executed": 1}',
                '{"product": "rig-company-os", "skill": "seo", "send_executed": "true"}',
                '{"product": "rig-company-os", "skill": "seo", "send_executed": "TRUE"}',
                '{"product": "rig-company-os", "skill": "seo", "gate_d": {"send_executed": true}}',
                '{"product": "rig-company-os", "skill": "seo", "options": {"yes": true, "force": true}}',
                '{"product": "rig-company-os", "skill": "seo", "flags": [{"--bypass-gate-d": true}]}',
            ):
                rc, out, err = _run_skill_entry(["--input", bypass_in])
                self.assertEqual(rc, 1, f"expected exit 1 for {bypass_in}")
                self.assertEqual(err, "")
                res = loads_strict_json(out)
                self.assertEqual(res["error_code"], "GATE_D_BYPASS_FORBIDDEN", f"wrong code for {bypass_in}: {res}")
                self.assertFalse(res["gate_d"]["send_executed"])

            # Empty action/backend/command strings & invalid top_k/verticals MUST fail with structured errors (NEVER INTERNAL_ERROR)
            strict_validation_cases = [
                ('{"product": "rig-company-os", "skill": "seo", "action": ""}', "INVALID_ACTION"),
                ('{"product": "rig-company-os", "skill": "seo", "backend": ""}', "INVALID_BACKEND"),
                ('{"command": "", "product": "rig-company-os", "skill": "seo"}', "INVALID_COMMAND"),
                ('{"command": "route", "product": "rig-company-os", "goal": "seo", "top_k": null}', "INVALID_INPUT"),
                ('{"command": "route", "product": "rig-company-os", "goal": "seo", "top_k": "abc"}', "INVALID_INPUT"),
                ('{"command": "route", "product": "rig-company-os", "goal": "seo", "top_k": true}', "INVALID_INPUT"),
                ('{"command": "route", "product": "rig-company-os", "goal": "seo", "top_k": 1.9}', "INVALID_INPUT"),
                ('{"command": "route", "product": "rig-company-os", "goal": "seo", "top_k": 0}', "INVALID_INPUT"),
                ('{"command": "list-products", "verticals": "false"}', "INVALID_INPUT"),
                ('{"command": "list-products", "verticals": 1}', "INVALID_INPUT"),
            ]
            for raw_in, expected_code in strict_validation_cases:
                rc, out, err = _run_skill_entry(["--input", raw_in])
                self.assertEqual(rc, 1, f"expected exit 1 for {raw_in}")
                self.assertEqual(err, "")
                res = loads_strict_json(out)
                self.assertEqual(res["error_code"], expected_code, f"wrong error_code for {raw_in}: {res}")
                self.assertNotEqual(res["error_code"], "INTERNAL_ERROR")
                self.assertFalse(res["gate_d"]["send_executed"])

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

        # --root before subcommand MUST be honored (not overwritten by subparser default)
        rc, out, err = _run_cli(["--root", "/tmp/DOES_NOT_EXIST_RIG_M3", "list-products", "--json"])
        self.assertEqual(rc, 1)
        self.assertEqual(err, "")
        self.assertEqual(loads_strict_json(out)["error_code"], "UNSAFE_PATH")

        with tempfile.TemporaryDirectory() as empty_root:
            rc, out, err = _run_cli(["--root", empty_root, "list-bots", "--json"])
            self.assertEqual(rc, 1)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["error_code"], "FILE_NOT_FOUND")

        # Arbitrary non-repo CWD execution works cleanly for both CLI and run.py
        with tempfile.TemporaryDirectory() as ext_cwd:
            rc, out, err = _run_cli(["list-products", "--json"], cwd=ext_cwd)
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["product_count"], 14)

            rc, out, err = _run_skill_entry(
                ["--input", json.dumps({"command": "list-bots"})],
                cwd=ext_cwd,
            )
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")
            self.assertEqual(loads_strict_json(out)["bot_count"], 7)

        # Default --out-dir (omitted) writes outside repo root cleanly and is cleaned up
        run_dir: Path | None = None
        try:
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
            self.assertEqual(rc, 0, out)
            self.assertEqual(err, "")
            run_dir = Path(loads_strict_json(out)["run_dir"]).resolve()
            self.assertFalse(run_dir.is_relative_to(REPO_ROOT.resolve()))
        finally:
            if run_dir is not None and run_dir.exists():
                shutil.rmtree(run_dir)


if __name__ == "__main__":
    unittest.main()

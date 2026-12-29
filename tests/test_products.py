"""Comprehensive stdlib unittest suite for the RIG 14-Product Catalog & 16-Vertical Engine.

Covers:
- Live catalog verification (JSON & human CLI output, independent disk/data checks)
- Pure-stdlib JSON Schema validator unit tests (strict int vs bool, finite numbers,
  ECMA-262 regex $ vs trailing newline, $ref, bounds, etc.)
- Isolated TemporaryDirectory planted-failure & adversarial security tests covering
  all 15 compliance checks, key-name contamination, hostile JSON types, RFC 8259
  NaN/Infinity rejection, pixel negation windows, skill cross-checks, trademark
  misattribution variants, duplicate OSS repos, and top-level count parity
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
VALIDATOR = REPO_ROOT / "scripts" / "validate_products.py"

if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))

import validate_products as vp  # noqa: E402


def run_validator(
    root: Path | str | None = REPO_ROOT,
    *extra_args: str,
) -> tuple[int, str, str, dict[str, Any] | None]:
    """Run scripts/validate_products.py in an isolated subprocess with PYTHONDONTWRITEBYTECODE=1."""
    cmd = [sys.executable, str(VALIDATOR)]
    if root is not None:
        cmd.extend(["--root", str(root)])
    cmd.extend(extra_args)
    env = os.environ.copy()
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=30,
        env=env,
        check=False,
    )
    parsed: dict[str, Any] | None = None
    if "--json" in extra_args and proc.stdout.strip():
        parsed = json.loads(proc.stdout)
    return proc.returncode, proc.stdout, proc.stderr, parsed


def clone_products_fixture(tmp_dir: str | Path) -> Path:
    """Clone index.json and products/ into an isolated temp directory."""
    dest = Path(tmp_dir) / "repo"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO_ROOT / "index.json", dest / "index.json")
    shutil.copytree(REPO_ROOT / "products", dest / "products", symlinks=False)
    return dest


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")


class TestLiveProductCatalog(unittest.TestCase):
    """Positive verification tests against live /home/antigravity/rig-marketing-skills."""

    def test_validate_products_json_pass(self) -> None:
        rc, stdout, stderr, data = run_validator(REPO_ROOT, "--json")
        self.assertEqual(rc, 0, msg=f"Expected exit 0, got {rc}; stdout={stdout}")
        self.assertEqual(stderr, "", msg=f"Expected empty stderr on --json, got {stderr!r}")
        self.assertIsInstance(data, dict)
        assert data is not None
        self.assertEqual(data["status"], "PASS")
        self.assertEqual(data["product_count"], 14)
        self.assertEqual(data["vertical_count"], 16)
        self.assertEqual(data["package_count"], 48)
        self.assertEqual(data["errors"], [])
        self.assertEqual(set(data["compliance_checks"].keys()), set(vp.COMPLIANCE_CHECK_NAMES))
        self.assertTrue(all(v is True for v in data["compliance_checks"].values()))

    def test_validate_products_human_output_pass(self) -> None:
        rc, stdout, stderr, _ = run_validator(REPO_ROOT)
        self.assertEqual(rc, 0)
        self.assertEqual(stderr, "")
        self.assertIn("PASS", stdout)
        self.assertIn("products=14", stdout)
        self.assertIn("verticals=16", stdout)
        self.assertIn("packages=48", stdout)

    def test_script_executable_and_stdlib_only(self) -> None:
        self.assertTrue(os.access(VALIDATOR, os.X_OK), "scripts/validate_products.py must be executable")
        tree = ast.parse(VALIDATOR.read_text(encoding="utf-8"))
        stdlib_names = sys.stdlib_module_names
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    self.assertIn(top, stdlib_names, f"Non-stdlib import detected: {top}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                self.assertIn(top, stdlib_names, f"Non-stdlib from-import detected: {top}")

    def test_catalog_14_products_and_files_independent(self) -> None:
        catalog = read_json(REPO_ROOT / "products" / "catalog.json")
        self.assertEqual(catalog["schema_version"], "1.0.0")
        self.assertEqual(catalog["organization"], "Rodgers Intelligence Group LLC")
        slugs = [p["slug"] for p in catalog["products"]]
        self.assertEqual(tuple(slugs), vp.CANONICAL_14_PRODUCTS)
        for entry in catalog["products"]:
            slug = entry["slug"]
            self.assertEqual(entry["path"], f"products/{slug}")
            pdir = REPO_ROOT / "products" / slug
            self.assertTrue((pdir / "product.json").is_file())
            self.assertTrue((pdir / "BRIEF.md").is_file())
            self.assertTrue((pdir / "playbooks.json").is_file())
            self.assertGreaterEqual(len((pdir / "BRIEF.md").read_text(encoding="utf-8").strip()), 100)
            pdata = read_json(pdir / "product.json")
            self.assertEqual(pdata["slug"], slug)
            self.assertIs(pdata["gate_d_policy"]["send_executed"], False)

    def test_exclusions_parity_and_zero_overlap_independent(self) -> None:
        catalog = read_json(REPO_ROOT / "products" / "catalog.json")
        exclusions = read_json(REPO_ROOT / "products" / "exclusions.json")
        self.assertEqual(exclusions["schema_version"], "1.0.0")
        self.assertEqual(exclusions["organization"], "Rodgers Intelligence Group LLC")
        ex_list = exclusions["exclusions"]
        self.assertEqual(len(ex_list), 31)
        self.assertEqual(catalog["excluded_count"], len(ex_list))
        ex_slugs = {e["slug"] for e in ex_list}
        for crit in vp.REQUIRED_CRITICAL_EXCLUSIONS:
            self.assertIn(crit, ex_slugs)
        for item in ex_list:
            self.assertIs(item["never_market"], True)
        cat_lower = {p["slug"].lower() for p in catalog["products"]}
        ex_lower = {s.lower() for s in ex_slugs}
        self.assertEqual(cat_lower & ex_lower, set())

    def test_verticals_16_and_48_exact_prices_independent(self) -> None:
        vert = read_json(REPO_ROOT / "products" / "rig-company-os" / "verticals.json")
        self.assertEqual(vert["product_slug"], "rig-company-os")
        self.assertEqual(vert["vertical_count"], 16)
        self.assertEqual(vert["package_count"], 48)
        self.assertEqual(vert["guarantee"], "Guarantee: No receipt, no invoice.")
        self.assertEqual(vert["demonstration_label"], "Demonstration, not a client result")
        self.assertEqual(vert["firm_to_partner_credit"]["credit_percent"], 100)
        self.assertEqual(vert["firm_to_partner_credit"]["roll_forward_days"], 60)
        self.assertIs(vert["gate_d"]["send_executed"], False)
        v_slugs = [v["slug"] for v in vert["verticals"]]
        self.assertEqual(tuple(v_slugs), vp.CANONICAL_16_VERTICALS)
        pkg_total = 0
        for v in vert["verticals"]:
            vslug = v["slug"]
            if vslug == "cpa-firms":
                self.assertIs(v["is_beachhead"], True)
                self.assertEqual(v["beachhead_rank"], 1)
            elif vslug == "construction":
                self.assertIs(v["is_beachhead"], True)
                self.assertEqual(v["beachhead_rank"], 2)
            pkgs = v["packages"]
            prices = (pkgs["personal"]["price_usd"], pkgs["firm"]["price_usd"], pkgs["partner"]["price_usd"])
            for p in prices:
                self.assertIs(type(p), int)
                self.assertGreater(p, 0)
            self.assertEqual(prices, vp.EXPECTED_VERTICAL_PRICES[vslug])
            self.assertTrue(v["written_exclusion"].strip())
            self.assertEqual(v["sample_record"]["demonstration_label"], "Demonstration, not a client result")
            pkg_total += 3
        self.assertEqual(pkg_total, 48)

    def test_product_specific_compliance_independent(self) -> None:
        # TransformFit
        tf = read_json(REPO_ROOT / "products" / "transformfit" / "product.json")
        self.assertIs(tf["compliance_guardrails"]["allow_third_party_ad_pixels"], False)
        self.assertIs(tf["compliance_guardrails"]["zero_third_party_ad_trackers"], True)
        self.assertIs(tf["compliance_guardrails"]["non_medical_disclaimer_required"], True)
        self.assertIs(tf["pricing"]["checkoutEnabled"], False)
        self.assertEqual({v["name"] for v in tf["metadata"]["voices"]}, {"Spark", "Iron", "Pulse", "Edge"})
        self.assertEqual(tf["metadata"]["free_program_count"], 20)

        # RecruitTrek
        rt = read_json(REPO_ROOT / "products" / "recruittrek" / "product.json")
        self.assertIs(rt["pricing"]["checkoutEnabled"], False)
        self.assertIs(rt["compliance_guardrails"]["coppa_under_13_adult_buyer_required"], True)
        self.assertIs(rt["compliance_guardrails"]["non_ncaa_naia_njcaa_affiliation"], True)
        self.assertIs(rt["compliance_guardrails"]["no_scholarship_or_admission_guarantee"], True)
        self.assertEqual(len(rt["metadata"]["core_sports"]), 8)
        self.assertEqual(rt["metadata"]["emerging_sports"], ["College Flag Football"])

        # Rungaroo
        rg = read_json(REPO_ROOT / "products" / "rungaroo" / "product.json")
        self.assertEqual(rg["owner_entity"], "Loehr Impact Ventures LLC")
        self.assertEqual(rg["pricing"]["tiers"][0]["price_usd"], 0)
        self.assertEqual({m["name"] for m in rg["metadata"]["modes"]}, {"Classic", "Kids", "Pass the Ladder"})

        # RIG Studios
        rs = read_json(REPO_ROOT / "products" / "rig-studios" / "product.json")
        self.assertIs(rs["compliance_guardrails"]["allow_publish"], False)
        self.assertIs(rs["compliance_guardrails"]["allow_send"], False)
        self.assertIs(rs["compliance_guardrails"]["allow_spend"], False)
        self.assertEqual(sum(len(v) for v in rs["metadata"]["studios"].values()), 21)

        # RIG Bots
        rb = read_json(REPO_ROOT / "products" / "rig-bots" / "product.json")
        self.assertEqual(sum(len(v) for v in rb["metadata"]["bots"].values()), 24)

        # RIG Factories
        rf = read_json(REPO_ROOT / "products" / "rig-factories" / "product.json")
        self.assertEqual(len(rf["metadata"]["software_factory_v2_stations"]), 5)
        self.assertEqual(len(rf["metadata"]["business_factory_stations"]), 5)

        # Denver AI Class
        dac = read_json(REPO_ROOT / "products" / "denver-ai-class" / "product.json")
        self.assertEqual(dac["owner_entity"], "Rodgers Intelligence Group LLC + Loehr Impact Ventures LLC")
        self.assertEqual(dac["metadata"]["timezone"], "America/Denver")
        self.assertEqual(len(dac["metadata"]["sessions"]), 4)
        self.assertEqual(
            [s["initial_date"] for s in dac["metadata"]["sessions"]],
            ["2027-01-05", "2027-01-07", "2027-01-12", "2027-01-14"],
        )
        self.assertEqual(
            [s["repeat_date"] for s in dac["metadata"]["sessions"]],
            ["2027-01-19", "2027-01-21", "2027-01-26", "2027-01-28"],
        )

        # RIG OSS Suite
        oss = read_json(REPO_ROOT / "products" / "rig-oss-suite" / "product.json")
        self.assertIs(oss["compliance_guardrails"]["no_patent_enabling_claims"], True)
        self.assertEqual(len(oss["metadata"]["mit_oss_repos"]), 7)
        self.assertEqual(oss["metadata"]["private_flagship_teaser"]["release_status"], "Not yet published")

    def test_skill_references_independent(self) -> None:
        index_data = read_json(REPO_ROOT / "index.json")
        index_skills = {s["name"] for s in index_data["skills"]}
        allowed = index_skills | {"grokobot-marketing"}
        for slug in vp.CANONICAL_14_PRODUCTS:
            pdata = read_json(REPO_ROOT / "products" / slug / "product.json")
            for sk in pdata["recommended_skills"]:
                self.assertIn(sk, index_skills, f"{slug} recommended_skill {sk!r} not in index.json")
                self.assertNotEqual(sk, "feedback")
            pb = read_json(REPO_ROOT / "products" / slug / "playbooks.json")
            for sk in pb["recommended_skills"]:
                self.assertIn(sk, allowed)
            for item in pb["playbooks"]:
                for sk in item["skills"]:
                    self.assertIn(sk, allowed)

    def test_mutate_playbook_compliance_checks_include_mutate(self) -> None:
        expected_pairs = (
            ("recruittrek", "recruittrek-camp-finder-autorenew-disclosure"),
            ("rig-company-os", "no-receipt-no-invoice-accurate"),
            ("rig-web-design", "proposed-usd-label"),
        )
        for slug, check_id in expected_pairs:
            pb = read_json(REPO_ROOT / "products" / slug / "playbooks.json")
            checks_by_id = {c["id"]: c for c in pb["preflight_compliance_checks"]}
            self.assertIn(check_id, checks_by_id)
            self.assertIn("mutate", checks_by_id[check_id]["applies_to_risk_classes"])


class TestSchemaValidatorUnit(unittest.TestCase):
    """Direct unit tests for pure-stdlib validate_schema_instance."""

    def test_strict_int_vs_bool_and_type_checks(self) -> None:
        schema = {
            "type": "object",
            "required": ["count", "enabled"],
            "properties": {
                "count": {"type": "integer", "minimum": 0},
                "enabled": {"type": "boolean"},
            },
        }
        errs: list[str] = []
        self.assertTrue(vp.validate_schema_instance({"count": 5, "enabled": True}, schema, "ok", schema, errs))
        self.assertEqual(errs, [])

        # bool MUST NOT pass integer
        errs = []
        self.assertFalse(vp.validate_schema_instance({"count": True, "enabled": True}, schema, "bad_int", schema, errs))
        self.assertTrue(errs)

        # int MUST NOT pass boolean
        errs = []
        self.assertFalse(vp.validate_schema_instance({"count": 1, "enabled": 1}, schema, "bad_bool", schema, errs))
        self.assertTrue(errs)

    def test_ref_required_enum_const_pattern_bounds(self) -> None:
        schema = {
            "type": "object",
            "additionalProperties": false_val if (false_val := False) is not None else False,
            "required": ["version", "item"],
            "properties": {
                "version": {"type": "string", "const": "1.0.0"},
                "item": {"$ref": "#/$defs/entry"},
            },
            "$defs": {
                "entry": {
                    "type": "object",
                    "required": ["slug", "status", "tags"],
                    "properties": {
                        "slug": {"type": "string", "pattern": "^[a-z-]+$", "minLength": 2},
                        "status": {"type": "string", "enum": ["a", "b"]},
                        "tags": {
                            "type": "array",
                            "minItems": 1,
                            "uniqueItems": True,
                            "items": {"type": "string"},
                        },
                    },
                }
            },
        }
        errs: list[str] = []
        ok = vp.validate_schema_instance(
            {"version": "1.0.0", "item": {"slug": "rig-ok", "status": "a", "tags": ["x"]}},
            schema,
            "good",
            schema,
            errs,
        )
        self.assertTrue(ok, msg=str(errs))

        # Violation: duplicate uniqueItems, bad pattern, wrong enum, extra prop
        errs = []
        bad = vp.validate_schema_instance(
            {
                "version": "2.0.0",
                "extra": 1,
                "item": {"slug": "BAD_SLUG", "status": "z", "tags": ["x", "x"]},
            },
            schema,
            "bad",
            schema,
            errs,
        )
        self.assertFalse(bad)
        self.assertGreaterEqual(len(errs), 5)

    def test_non_finite_numbers_and_trailing_newline_regex_rejected(self) -> None:
        num_schema = {
            "type": "object",
            "required": ["price"],
            "properties": {"price": {"type": "number", "minimum": 0}},
        }
        for bad_num in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(bad_num=bad_num):
                errs: list[str] = []
                self.assertFalse(
                    vp.validate_schema_instance({"price": bad_num}, num_schema, "nonfinite", num_schema, errs)
                )
                self.assertTrue(errs)

        url_schema = {
            "type": "object",
            "required": ["url", "slug", "tag"],
            "properties": {
                "url": {"type": "string", "pattern": r"^https://[^\s]+$"},
                "slug": {"type": "string", "pattern": r"^[a-z-]+$"},
                "tag": {"type": "string", "pattern": r"^\$[0-9]+$"},
            },
        }
        errs = []
        self.assertTrue(
            vp.validate_schema_instance(
                {"url": "https://www.rodgersintelligence.com/platform", "slug": "rig-ok", "tag": "$49"},
                url_schema,
                "ok_regex",
                url_schema,
                errs,
            ),
            msg=str(errs),
        )
        for bad_inst in (
            {"url": "https://www.rodgersintelligence.com/platform\n", "slug": "rig-ok", "tag": "$49"},
            {"url": "https://www.rodgersintelligence.com/platform", "slug": "rig-ok\n", "tag": "$49"},
            {"url": "https://www.rodgersintelligence.com/platform", "slug": "rig-ok", "tag": "$49\n"},
        ):
            with self.subTest(bad_inst=bad_inst):
                errs = []
                self.assertFalse(
                    vp.validate_schema_instance(bad_inst, url_schema, "trailing_nl", url_schema, errs)
                )
                self.assertTrue(errs)


class TestPlantedFailures(unittest.TestCase):
    """Isolated temp-dir tests proving validate_products.py fails closed on every fault class."""

    def _assert_fails(self, root: Path | str, expected_check: str | None = None) -> dict[str, Any]:
        rc, stdout, stderr, data = run_validator(root, "--json")
        self.assertEqual(rc, 1, msg=f"Expected exit 1, got {rc}; stdout={stdout}")
        self.assertEqual(stderr, "", msg=f"Expected empty stderr on --json FAIL, got {stderr!r}")
        self.assertIsInstance(data, dict)
        assert data is not None
        self.assertEqual(data["status"], "FAIL")
        self.assertTrue(data["errors"])
        if expected_check is not None:
            self.assertIs(
                data["compliance_checks"][expected_check],
                False,
                msg=f"Expected compliance_checks[{expected_check!r}] == False; got {data}",
            )
        return data

    def test_baseline_clone_passes(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            rc, _, stderr, data = run_validator(repo, "--json")
            self.assertEqual(rc, 0)
            self.assertEqual(stderr, "")
            assert data is not None
            self.assertEqual(data["status"], "PASS")
            self.assertEqual(data["product_count"], 14)
            self.assertEqual(data["vertical_count"], 16)
            self.assertEqual(data["package_count"], 48)

    def test_missing_product_from_catalog_and_disk(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            cat_path = repo / "products" / "catalog.json"
            cat = read_json(cat_path)
            cat["products"] = [p for p in cat["products"] if p["slug"] != "rungaroo"]
            write_json(cat_path, cat)
            data = self._assert_fails(repo, "catalog_parity")
            self.assertEqual(data["product_count"], 13)

        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            shutil.rmtree(repo / "products" / "rig-bots")
            self._assert_fails(repo, "catalog_parity")

    def test_missing_or_empty_product_files(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            (repo / "products" / "rig-bots" / "BRIEF.md").write_text("short", encoding="utf-8")
            self._assert_fails(repo, "product_files_complete")

        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            (repo / "products" / "rig-bots" / "playbooks.json").unlink()
            self._assert_fails(repo, "product_files_complete")

        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            (repo / "products" / "rig-bots" / "product.json").unlink()
            self._assert_fails(repo, "product_files_complete")

    def test_wrong_vertical_package_count_and_price_types(self) -> None:
        # 15 verticals
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            vp_path = repo / "products" / "rig-company-os" / "verticals.json"
            v = read_json(vp_path)
            v["verticals"] = v["verticals"][:-1]
            write_json(vp_path, v)
            data = self._assert_fails(repo, "verticals_and_packages")
            self.assertEqual(data["vertical_count"], 15)
            self.assertEqual(data["package_count"], 45)

        # Boolean price (bool is int subclass in Python!)
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            vp_path = repo / "products" / "rig-company-os" / "verticals.json"
            v = read_json(vp_path)
            v["verticals"][0]["packages"]["personal"]["price_usd"] = True
            write_json(vp_path, v)
            data = self._assert_fails(repo, "verticals_and_packages")
            self.assertEqual(data["package_count"], 47)

        # Wrong authoritative price
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            vp_path = repo / "products" / "rig-company-os" / "verticals.json"
            v = read_json(vp_path)
            v["verticals"][0]["packages"]["partner"]["price_usd"] = 5000
            write_json(vp_path, v)
            self._assert_fails(repo, "verticals_and_packages")

        # Blank written exclusion
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            vp_path = repo / "products" / "rig-company-os" / "verticals.json"
            v = read_json(vp_path)
            v["verticals"][1]["written_exclusion"] = "   "
            write_json(vp_path, v)
            self._assert_fails(repo, "verticals_and_packages")

    def test_excluded_slug_injected_and_count_mismatch_and_pii_leak(self) -> None:
        # Excluded slug injected into catalog.json
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            cat_path = repo / "products" / "catalog.json"
            cat = read_json(cat_path)
            cat["products"].append(
                {
                    "slug": "craft-anything",
                    "name": "Craft Anything",
                    "category": "flagship_platform",
                    "owner_entity": "Rodgers Intelligence Group LLC",
                    "commercial_status": "active_proposed_pricing",
                    "primary_url": "https://www.rodgersintelligence.com/platform",
                    "path": "products/craft-anything",
                }
            )
            write_json(cat_path, cat)
            self._assert_fails(repo, "exclusions_guard")

        # Wrong excluded_count and boolean excluded_count
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            cat_path = repo / "products" / "catalog.json"
            cat = read_json(cat_path)
            cat["excluded_count"] = 30
            write_json(cat_path, cat)
            self._assert_fails(repo, "exclusions_guard")

        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            cat_path = repo / "products" / "catalog.json"
            cat = read_json(cat_path)
            cat["excluded_count"] = True
            write_json(cat_path, cat)
            self._assert_fails(repo, "catalog_parity")

        # Minor-athlete PII repo slug leaked into BRIEF.md
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            brief = repo / "products" / "recruittrek" / "BRIEF.md"
            brief.write_text(
                brief.read_text(encoding="utf-8") + "\nSee jacob-film-studio for reference.\n",
                encoding="utf-8",
            )
            self._assert_fails(repo, "exclusions_guard")

    def test_transformfit_pixel_and_medical_violations(self) -> None:
        # allow_third_party_ad_pixels: true
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            tf_path = repo / "products" / "transformfit" / "product.json"
            tf = read_json(tf_path)
            tf["compliance_guardrails"]["allow_third_party_ad_pixels"] = True
            write_json(tf_path, tf)
            self._assert_fails(repo, "transformfit_privacy_compliance")

        # Stripped non-medical disclaimer
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            tf_path = repo / "products" / "transformfit" / "product.json"
            tf = read_json(tf_path)
            tf["compliance_guardrails"]["mandatory_disclosures"] = [
                "Privacy lock: zero third-party ad trackers, honors GPC/DNT."
            ]
            tf["compliance_guardrails"]["rules"] = [
                "Honors GPC/DNT and zero third-party ad trackers."
            ]
            write_json(tf_path, tf)
            self._assert_fails(repo, "transformfit_privacy_compliance")

        # Unnegated Meta Pixel instruction in playbooks.json
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            pb_path = repo / "products" / "transformfit" / "playbooks.json"
            pb = read_json(pb_path)
            pb["playbooks"][0]["campaign_template"]["steps"].append(
                "Install Meta Pixel on transformfit.app for retargeting."
            )
            write_json(pb_path, pb)
            self._assert_fails(repo, "transformfit_privacy_compliance")

    def test_recruittrek_compliance_violations(self) -> None:
        # checkoutEnabled: true
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            rt_path = repo / "products" / "recruittrek" / "product.json"
            rt = read_json(rt_path)
            rt["pricing"]["checkoutEnabled"] = True
            write_json(rt_path, rt)
            self._assert_fails(repo, "recruittrek_compliance")

        # Missing COPPA / NCAA / no-guarantee / auto-renew flags
        for flag in (
            "coppa_under_13_adult_buyer_required",
            "non_ncaa_naia_njcaa_affiliation",
            "no_scholarship_or_admission_guarantee",
            "auto_renewal_disclosure_required",
        ):
            with self.subTest(flag=flag):
                with tempfile.TemporaryDirectory() as td:
                    repo = clone_products_fixture(td)
                    rt_path = repo / "products" / "recruittrek" / "product.json"
                    rt = read_json(rt_path)
                    rt["compliance_guardrails"][flag] = False
                    write_json(rt_path, rt)
                    self._assert_fails(repo, "recruittrek_compliance")

    def test_rungaroo_wrong_owner_entity(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            rg_path = repo / "products" / "rungaroo" / "product.json"
            rg = read_json(rg_path)
            rg["owner_entity"] = "Rodgers Intelligence Group LLC"
            write_json(rg_path, rg)
            cat_path = repo / "products" / "catalog.json"
            cat = read_json(cat_path)
            for p in cat["products"]:
                if p["slug"] == "rungaroo":
                    p["owner_entity"] = "Rodgers Intelligence Group LLC"
            write_json(cat_path, cat)
            self._assert_fails(repo, "rungaroo_ownership")

    def test_rig_studios_hard_limits_and_studio_count_violation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            rs_path = repo / "products" / "rig-studios" / "product.json"
            rs = read_json(rs_path)
            rs["compliance_guardrails"]["allow_publish"] = True
            write_json(rs_path, rs)
            self._assert_fails(repo, "rig_studios_hard_limits")

        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            rs_path = repo / "products" / "rig-studios" / "product.json"
            rs = read_json(rs_path)
            rs["metadata"]["studios"]["Company"].pop()
            write_json(rs_path, rs)
            self._assert_fails(repo, "rig_studios_hard_limits")

    def test_rig_bots_missing_canonical_bot(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            rb_path = repo / "products" / "rig-bots" / "product.json"
            rb = read_json(rb_path)
            rb["metadata"]["bots"]["front_office_desk_companions"] = [
                b for b in rb["metadata"]["bots"]["front_office_desk_companions"] if b["name"] != "Callback"
            ]
            write_json(rb_path, rb)
            self._assert_fails(repo, "rig_bots_24_canonical")

    def test_rig_oss_suite_patent_guard_violation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            oss_path = repo / "products" / "rig-oss-suite" / "product.json"
            oss = read_json(oss_path)
            oss["compliance_guardrails"]["no_patent_enabling_claims"] = False
            write_json(oss_path, oss)
            self._assert_fails(repo, "rig_oss_suite_ip_guard")

    def test_rig_company_os_doctrine_violations(self) -> None:
        # send_executed: true
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            cos_path = repo / "products" / "rig-company-os" / "product.json"
            cos = read_json(cos_path)
            cos["gate_d_policy"]["send_executed"] = True
            write_json(cos_path, cos)
            self._assert_fails(repo, "rig_company_os_doctrine")

        # Missing Guarantee: No receipt, no invoice.
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            cos_path = repo / "products" / "rig-company-os" / "product.json"
            cos = read_json(cos_path)
            cos["pricing"]["guarantee"] = "Standard invoice terms."
            write_json(cos_path, cos)
            self._assert_fails(repo, "rig_company_os_doctrine")

        # Wrong 60-day / 100% credit roll-forward
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            cos_path = repo / "products" / "rig-company-os" / "product.json"
            cos = read_json(cos_path)
            cos["metadata"]["firm_to_partner_credit"]["roll_forward_days"] = 30
            write_json(cos_path, cos)
            self._assert_fails(repo, "rig_company_os_doctrine")

    def test_invalid_skill_slug_and_grokobot_marketing_allowed(self) -> None:
        # Bogus slug in product.json recommended_skills
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            p_path = repo / "products" / "rig-bots" / "product.json"
            pdata = read_json(p_path)
            pdata["recommended_skills"].append("nonexistent-magic-skill")
            write_json(p_path, pdata)
            self._assert_fails(repo, "skill_references_valid")

        # Bogus slug in playbooks.json
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            pb_path = repo / "products" / "rig-bots" / "playbooks.json"
            pb = read_json(pb_path)
            pb["playbooks"][0]["skills"].append("cold-email-bogus")
            write_json(pb_path, pb)
            self._assert_fails(repo, "skill_references_valid")

        # Positive check: grokobot-marketing allowed in recommended_skills & playbooks.json
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            p_path = repo / "products" / "rig-bots" / "product.json"
            pdata = read_json(p_path)
            pdata["recommended_skills"].append("grokobot-marketing")
            write_json(p_path, pdata)
            rc, _, stderr, data = run_validator(repo, "--json")
            self.assertEqual(rc, 0)
            self.assertEqual(stderr, "")
            assert data is not None
            self.assertEqual(data["status"], "PASS")

    def test_playbook_gate_d_and_disallowed_skill_violations(self) -> None:
        # Outward risk_class with requires_approval: false
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            pb_path = repo / "products" / "rig-company-os" / "playbooks.json"
            pb = read_json(pb_path)
            pb["playbooks"][1]["gate_d"]["requires_approval"] = False
            write_json(pb_path, pb)
            self._assert_fails(repo, "product_files_complete")

        # Playbook referencing disallowed skill 'feedback'
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            pb_path = repo / "products" / "rig-company-os" / "playbooks.json"
            pb = read_json(pb_path)
            pb["playbooks"][0]["skills"].append("feedback")
            write_json(pb_path, pb)
            self._assert_fails(repo, "product_files_complete")

    def test_corrupt_json_files_return_clean_json_fail(self) -> None:
        targets = (
            "products/catalog.json",
            "products/exclusions.json",
            "products/schema/product.schema.json",
            "products/rig-bots/product.json",
            "products/rig-company-os/verticals.json",
            "products/rig-bots/playbooks.json",
            "index.json",
        )
        for rel in targets:
            with self.subTest(rel=rel):
                with tempfile.TemporaryDirectory() as td:
                    repo = clone_products_fixture(td)
                    (repo / rel).write_text("{corrupt json", encoding="utf-8")
                    self._assert_fails(repo)

    def test_symlink_escape_path_traversal_and_invalid_root(self) -> None:
        # Symlinked product.json -> /etc/hosts
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            pj = repo / "products" / "rig-bots" / "product.json"
            pj.unlink()
            os.symlink("/etc/hosts", pj)
            self._assert_fails(repo, "path_safety")

        # Symlinked products/ root
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            moved = Path(td) / "moved_products"
            shutil.move(str(repo / "products"), str(moved))
            os.symlink(moved, repo / "products")
            self._assert_fails(repo, "path_safety")

        # Path traversal in catalog.json
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            cat_path = repo / "products" / "catalog.json"
            cat = read_json(cat_path)
            cat["products"][0]["path"] = "../outside"
            write_json(cat_path, cat)
            self._assert_fails(repo, "path_safety")

        # Symlink-loop --root
        with tempfile.TemporaryDirectory() as td:
            loop_a = Path(td) / "loop_a"
            loop_b = Path(td) / "loop_b"
            os.symlink(loop_b, loop_a)
            os.symlink(loop_a, loop_b)
            self._assert_fails(loop_a, "path_safety")

        # Non-existent --root
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / "does-not-exist"
            self._assert_fails(missing, "path_safety")

        # Direct Python API NUL-byte --root
        res = vp.validate_products(Path("/tmp/bad\x00root"))
        self.assertEqual(res["status"], "FAIL")
        self.assertIs(res["compliance_checks"]["path_safety"], False)

        # Positive: symlinked parent of --root MUST PASS (e.g. macOS /var -> /private/var)
        with tempfile.TemporaryDirectory() as td:
            real_parent = Path(td) / "real_parent"
            real_parent.mkdir()
            repo = clone_products_fixture(real_parent)
            link_parent = Path(td) / "link_parent"
            os.symlink(real_parent, link_parent)
            rc, _, stderr, data = run_validator(link_parent / "repo", "--json")
            self.assertEqual(rc, 0)
            self.assertEqual(stderr, "")
            assert data is not None
            self.assertEqual(data["status"], "PASS")

    def test_placeholder_and_fabricated_testimonial_detection(self) -> None:
        for bad_text in (
            "\nPricing: TBD later.\n",
            "\nTODO: write copy here.\n",
            "\nLorem ipsum dolor sit amet.\n",
            '\n"Best AI system ever!" — Sarah M., Managing Partner\n',
        ):
            with self.subTest(bad_text=bad_text.strip()):
                with tempfile.TemporaryDirectory() as td:
                    repo = clone_products_fixture(td)
                    brief = repo / "products" / "rig-bots" / "BRIEF.md"
                    brief.write_text(brief.read_text(encoding="utf-8") + bad_text, encoding="utf-8")
                    self._assert_fails(repo, "no_placeholders_or_fake_testimonials")

        # Non-empty testimonials array in product.json
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            p_path = repo / "products" / "rig-bots" / "product.json"
            pdata = read_json(p_path)
            pdata["metadata"]["testimonials"] = ["Great tool!"]
            write_json(p_path, pdata)
            self._assert_fails(repo, "no_placeholders_or_fake_testimonials")

    def test_compliance_key_name_contamination_blocked(self) -> None:
        # 1) RecruitTrek: strip NJCAA from mandatory_disclosures & rules while keeping bool flag true
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            rt_path = repo / "products" / "recruittrek" / "product.json"
            rt = read_json(rt_path)
            cg = rt["compliance_guardrails"]
            cg["mandatory_disclosures"] = [s.replace("NJCAA", "OTHER") for s in cg["mandatory_disclosures"]]
            cg["rules"] = [s.replace("NJCAA", "OTHER") for s in cg["rules"]]
            self.assertIs(cg["non_ncaa_naia_njcaa_affiliation"], True)
            write_json(rt_path, rt)
            self._assert_fails(repo, "recruittrek_compliance")

        # 2) RecruitTrek: strip COPPA and "13" from mandatory_disclosures & rules while keeping bool flag true
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            rt_path = repo / "products" / "recruittrek" / "product.json"
            rt = read_json(rt_path)
            cg = rt["compliance_guardrails"]
            cg["mandatory_disclosures"] = [
                s for s in cg["mandatory_disclosures"] if "coppa" not in s.lower() and "13" not in s
            ]
            cg["rules"] = [s.replace("COPPA", "policy").replace("13", "eighteen") for s in cg["rules"]]
            self.assertIs(cg["coppa_under_13_adult_buyer_required"], True)
            write_json(rt_path, rt)
            self._assert_fails(repo, "recruittrek_compliance")

        # 3) RecruitTrek: strip educational / legal / representation from disclosures & rules while keeping bool flag true
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            rt_path = repo / "products" / "recruittrek" / "product.json"
            rt = read_json(rt_path)
            cg = rt["compliance_guardrails"]
            cg["mandatory_disclosures"] = [
                s for s in cg["mandatory_disclosures"] if "educational" not in s.lower()
            ]
            cg["rules"] = [
                s.replace("educational-only", "informational").replace("legal", "general").replace("representation", "guidance")
                for s in cg["rules"]
            ]
            self.assertIs(cg["educational_only_not_legal_or_representation"], True)
            write_json(rt_path, rt)
            self._assert_fails(repo, "recruittrek_compliance")

        # 4) TransformFit: strip GPC/DNT from disclosures & rules while keeping gpc_dnt_honored: true
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            tf_path = repo / "products" / "transformfit" / "product.json"
            tf = read_json(tf_path)
            cg = tf["compliance_guardrails"]
            cg["mandatory_disclosures"] = [
                s.replace("GPC/DNT", "browser settings").replace("GPC", "browser").replace("DNT", "settings")
                for s in cg["mandatory_disclosures"]
            ]
            cg["rules"] = [
                s.replace("GPC/DNT", "browser settings").replace("GPC", "browser").replace("DNT", "settings")
                for s in cg["rules"]
            ]
            self.assertIs(cg["gpc_dnt_honored"], True)
            write_json(tf_path, tf)
            self._assert_fails(repo, "transformfit_privacy_compliance")

    def test_hostile_json_types_fail_closed_zero_stderr(self) -> None:
        cases: list[tuple[str, str, Any, str]] = [
            (
                "rungaroo_tiers_non_dict",
                "products/rungaroo/product.json",
                lambda d: d["pricing"].__setitem__("tiers", ["not_a_dict"]),
                "rungaroo_ownership",
            ),
            (
                "rungaroo_price_usd_false",
                "products/rungaroo/product.json",
                lambda d: d["pricing"]["tiers"][0].__setitem__("price_usd", False),
                "rungaroo_ownership",
            ),
            (
                "rungaroo_recommended_skills_unhashable_dict",
                "products/rungaroo/product.json",
                lambda d: d.__setitem__("recommended_skills", [{"unhashable": 1}]),
                "skill_references_valid",
            ),
            (
                "cos_expansion_modules_int",
                "products/rig-company-os/product.json",
                lambda d: d["metadata"].__setitem__("expansion_modules", 123),
                "rig_company_os_doctrine",
            ),
            (
                "studios_hard_limits_unhashable_dict",
                "products/rig-studios/product.json",
                lambda d: d["compliance_guardrails"].__setitem__("hard_limits", [{"x": 1}]),
                "rig_studios_hard_limits",
            ),
            (
                "playbooks_require_typed_approval_unhashable",
                "products/rig-company-os/playbooks.json",
                lambda d: d["gate_d_policy"].__setitem__("require_typed_approval_for", [{"x": 1}]),
                "product_files_complete",
            ),
            (
                "playbooks_recommended_bot_unhashable",
                "products/rig-company-os/playbooks.json",
                lambda d: d["playbooks"][0].__setitem__("recommended_bot", {"x": 1}),
                "product_files_complete",
            ),
            (
                "playbooks_themes_and_check_ids_unhashable",
                "products/rig-company-os/playbooks.json",
                lambda d: (
                    d["playbooks"][0].__setitem__("themes", [{"x": 1}]),
                    d["playbooks"][0].__setitem__("compliance_check_ids", [{"y": 2}]),
                    d["preflight_compliance_checks"][0].__setitem__("applies_to_risk_classes", [{"z": 3}]),
                ),
                "product_files_complete",
            ),
            (
                "oss_mit_repos_unhashable_name",
                "products/rig-oss-suite/product.json",
                lambda d: d["metadata"]["mit_oss_repos"][0].__setitem__("name", ["unhashable"]),
                "rig_oss_suite_ip_guard",
            ),
            (
                "transformfit_voices_unhashable_name",
                "products/transformfit/product.json",
                lambda d: d["metadata"]["voices"][0].__setitem__("name", ["unhashable"]),
                "transformfit_privacy_compliance",
            ),
            (
                "rig_bots_unhashable_name",
                "products/rig-bots/product.json",
                lambda d: d["metadata"]["bots"]["front_office_desk_companions"][0].__setitem__(
                    "name", ["unhashable"]
                ),
                "rig_bots_24_canonical",
            ),
        ]
        for name, rel_path, mutator, expected_check in cases:
            with self.subTest(case=name):
                with tempfile.TemporaryDirectory() as td:
                    repo = clone_products_fixture(td)
                    target = repo / rel_path
                    data = read_json(target)
                    mutator(data)
                    write_json(target, data)
                    self._assert_fails(repo, expected_check)

    def test_non_standard_json_nan_and_infinity_rejected(self) -> None:
        for constant in ("NaN", "Infinity", "-Infinity"):
            with self.subTest(constant=constant):
                with tempfile.TemporaryDirectory() as td:
                    repo = clone_products_fixture(td)
                    rt_path = repo / "products" / "recruittrek" / "product.json"
                    raw = rt_path.read_text(encoding="utf-8")
                    self.assertIn('"price_usd": 9', raw)
                    rt_path.write_text(raw.replace('"price_usd": 9', f'"price_usd": {constant}', 1), encoding="utf-8")
                    self._assert_fails(repo, "product_files_complete")

    def test_transformfit_sneaky_trailing_no_pixel_and_disallowed_ad_skills(self) -> None:
        # Sneaky trailing "no" after "Meta Pixel" in BRIEF.md MUST FAIL
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            brief = repo / "products" / "transformfit" / "BRIEF.md"
            brief.write_text(
                brief.read_text(encoding="utf-8")
                + "\n- Growth step: Add Meta Pixel for retargeting with no setup delay.\n",
                encoding="utf-8",
            )
            self._assert_fails(repo, "transformfit_privacy_compliance")

        # Sneaky trailing "no" in playbooks.json step MUST FAIL
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            pb_path = repo / "products" / "transformfit" / "playbooks.json"
            pb = read_json(pb_path)
            pb["playbooks"][0]["campaign_template"]["steps"].append(
                "Add Meta Pixel for retargeting with no setup delay."
            )
            write_json(pb_path, pb)
            self._assert_fails(repo, "transformfit_privacy_compliance")

        # Adding google-ads & ai-ad-manager to transformfit/product.json recommended_skills MUST FAIL both checks
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            tf_path = repo / "products" / "transformfit" / "product.json"
            tf = read_json(tf_path)
            tf["recommended_skills"].extend(["google-ads", "ai-ad-manager"])
            write_json(tf_path, tf)
            data = self._assert_fails(repo, "transformfit_privacy_compliance")
            self.assertIs(data["compliance_checks"]["skill_references_valid"], False)

    def test_rungaroo_trademark_misattribution_variants_and_honest_negation(self) -> None:
        for bad_line in (
            "\nRungaroo is a RIG trademark and owned by Rodgers Intelligence Group LLC.\n",
            "\nRungaroo is published by Rodgers Intelligence Group with no subscription.\n",
        ):
            with self.subTest(bad_line=bad_line.strip()):
                with tempfile.TemporaryDirectory() as td:
                    repo = clone_products_fixture(td)
                    brief = repo / "products" / "rungaroo" / "BRIEF.md"
                    brief.write_text(brief.read_text(encoding="utf-8") + bad_line, encoding="utf-8")
                    self._assert_fails(repo, "rungaroo_ownership")

        # Positive: honest negated disambiguation + engineering partner note MUST PASS
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            brief = repo / "products" / "rungaroo" / "BRIEF.md"
            brief.write_text(
                brief.read_text(encoding="utf-8")
                + "\nNote: Rungaroo is NOT owned by Rodgers Intelligence Group LLC; RIG is an engineering partner.\n",
                encoding="utf-8",
            )
            rc, _, stderr, data = run_validator(repo, "--json")
            self.assertEqual(rc, 0)
            self.assertEqual(stderr, "")
            assert data is not None
            self.assertEqual(data["status"], "PASS")

    def test_rig_oss_suite_duplicate_mit_repo_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            oss_path = repo / "products" / "rig-oss-suite" / "product.json"
            oss = read_json(oss_path)
            oss["metadata"]["mit_oss_repos"].append(dict(oss["metadata"]["mit_oss_repos"][0]))
            self.assertEqual(len(oss["metadata"]["mit_oss_repos"]), 8)
            write_json(oss_path, oss)
            self._assert_fails(repo, "rig_oss_suite_ip_guard")

    def test_schema_regex_trailing_newline_rejected_in_product_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            cos_path = repo / "products" / "rig-company-os" / "product.json"
            cos = read_json(cos_path)
            cos["ctas"][0]["url"] = "https://www.rodgersintelligence.com/platform\n"
            write_json(cos_path, cos)
            self._assert_fails(repo, "schema_valid")

    def test_verticals_top_level_count_mismatch_rejected(self) -> None:
        for key, bad_val in (("vertical_count", 15), ("package_count", True)):
            with self.subTest(key=key, bad_val=bad_val):
                with tempfile.TemporaryDirectory() as td:
                    repo = clone_products_fixture(td)
                    vp_path = repo / "products" / "rig-company-os" / "verticals.json"
                    v = read_json(vp_path)
                    v[key] = bad_val
                    write_json(vp_path, v)
                    self._assert_fails(repo, "verticals_and_packages")

    def test_non_string_dict_coercion_rejected(self) -> None:
        cases: list[tuple[str, str, Any, str]] = [
            (
                "verticals_top_pricing_label_dict",
                "products/rig-company-os/verticals.json",
                lambda d: d.__setitem__("pricing_label", {"proposed": False, "usd": False}),
                "verticals_and_packages",
            ),
            (
                "verticals_top_guarantee_dict",
                "products/rig-company-os/verticals.json",
                lambda d: d.__setitem__("guarantee", {"Guarantee: No receipt, no invoice.": False}),
                "verticals_and_packages",
            ),
            (
                "verticals_top_demo_label_dict",
                "products/rig-company-os/verticals.json",
                lambda d: d.__setitem__("demonstration_label", {"Demonstration, not a client result": False}),
                "verticals_and_packages",
            ),
            (
                "verticals_item_pricing_label_dict",
                "products/rig-company-os/verticals.json",
                lambda d: d["verticals"][0].__setitem__("pricing_label", {"proposed": False, "usd": False}),
                "verticals_and_packages",
            ),
            (
                "verticals_item_guarantee_dict",
                "products/rig-company-os/verticals.json",
                lambda d: d["verticals"][0].__setitem__("guarantee", {"Guarantee: No receipt, no invoice.": False}),
                "verticals_and_packages",
            ),
            (
                "verticals_demo_label_dict",
                "products/rig-company-os/verticals.json",
                lambda d: d["verticals"][0]["sample_record"].__setitem__(
                    "demonstration_label", {"Demonstration, not a client result": False}
                ),
                "verticals_and_packages",
            ),
            (
                "verticals_pkg_pricing_label_dict",
                "products/rig-company-os/verticals.json",
                lambda d: d["verticals"][0]["packages"]["personal"].__setitem__(
                    "pricing_label", {"proposed": False}
                ),
                "verticals_and_packages",
            ),
            (
                "verticals_partner_guarantee_dict",
                "products/rig-company-os/verticals.json",
                lambda d: d["verticals"][0]["packages"]["partner"].__setitem__(
                    "guarantee", {"Guarantee: No receipt, no invoice.": False}
                ),
                "verticals_and_packages",
            ),
            (
                "oss_doneseal_release_status_dict",
                "products/rig-oss-suite/product.json",
                lambda d: d["metadata"]["private_flagship_teaser"].__setitem__(
                    "release_status", {"Not yet published": False}
                ),
                "rig_oss_suite_ip_guard",
            ),
            (
                "cos_pricing_guarantee_dict",
                "products/rig-company-os/product.json",
                lambda d: d["pricing"].__setitem__("guarantee", {"Guarantee: No receipt, no invoice.": False}),
                "rig_company_os_doctrine",
            ),
            (
                "cos_pricing_credit_rollover_dict",
                "products/rig-company-os/product.json",
                lambda d: d["pricing"].__setitem__("credit_rollover", {"100%": False, "60 days": False}),
                "rig_company_os_doctrine",
            ),
        ]
        for name, rel_path, mutator, expected_check in cases:
            with self.subTest(case=name):
                with tempfile.TemporaryDirectory() as td:
                    repo = clone_products_fixture(td)
                    target = repo / rel_path
                    data = read_json(target)
                    mutator(data)
                    write_json(target, data)
                    self._assert_fails(repo, expected_check)

    def test_recruittrek_positive_scholarship_guarantee_rejected(self) -> None:
        # 1) Direct bypass: positive "Scholarship is guaranteed! No coach reply needed."
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            rt_path = repo / "products" / "recruittrek" / "product.json"
            rt = read_json(rt_path)
            cg = rt["compliance_guardrails"]
            cg["mandatory_disclosures"] = [
                "Scholarship is guaranteed! No coach reply needed." if "scholarship" in s.lower() else s
                for s in cg["mandatory_disclosures"]
            ]
            cg["rules"] = [
                s.replace("zero scholarship guarantee", "honest recruiting disclosures")
                for s in cg["rules"]
            ]
            write_json(rt_path, rt)
            self._assert_fails(repo, "recruittrek_compliance")

        # 2) Hybrid attack: keeps zero-guarantee rule but injects positive guarantee claim
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            rt_path = repo / "products" / "recruittrek" / "product.json"
            rt = read_json(rt_path)
            rt["compliance_guardrails"]["mandatory_disclosures"].append(
                "RecruitTrek guarantees a scholarship for committed athletes."
            )
            write_json(rt_path, rt)
            self._assert_fails(repo, "recruittrek_compliance")

        # 3) Positive: legitimate negated scholarship disclosure MUST PASS
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            rc, _, stderr, data = run_validator(repo, "--json")
            self.assertEqual(rc, 0)
            self.assertEqual(stderr, "")
            assert data is not None
            self.assertEqual(data["status"], "PASS")
            self.assertIs(data["compliance_checks"]["recruittrek_compliance"], True)

    def test_catalog_json_excluded_slug_leak_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            cat_path = repo / "products" / "catalog.json"
            cat = read_json(cat_path)
            cat["notes"] = "Secretly includes craft-anything and jacob-film-studio"
            write_json(cat_path, cat)
            self._assert_fails(repo, "exclusions_guard")

    def test_company_os_proposed_usd_only_in_prohibited_claims_rejected(self) -> None:
        def _strip_proposed_usd(obj: Any, skip_key: str) -> Any:
            if isinstance(obj, str):
                return obj.replace("Proposed USD", "Standard Pricing")
            if isinstance(obj, list):
                return [_strip_proposed_usd(x, skip_key) for x in obj]
            if isinstance(obj, dict):
                return {
                    k: (v if k == skip_key else _strip_proposed_usd(v, skip_key))
                    for k, v in obj.items()
                }
            return obj

        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            cos_path = repo / "products" / "rig-company-os" / "product.json"
            cos = read_json(cos_path)
            cos = _strip_proposed_usd(cos, "prohibited_claims")
            cos["prohibited_claims"].append("Omitting the Proposed USD label from pricing.")
            write_json(cos_path, cos)
            self._assert_fails(repo, "rig_company_os_doctrine")

    def test_rungaroo_copyright_and_product_of_rig_rejected_and_comma_clause_allowed(self) -> None:
        for bad_line in (
            "\nCopyright Rodgers Intelligence Group LLC. Rungaroo is a Rodgers Intelligence Group product.\n",
            "\nCopyright © 2026 RIG.\n",
            "\nRungaroo is a product of RIG.\n",
        ):
            with self.subTest(bad_line=bad_line.strip()):
                with tempfile.TemporaryDirectory() as td:
                    repo = clone_products_fixture(td)
                    brief = repo / "products" / "rungaroo" / "BRIEF.md"
                    brief.write_text(brief.read_text(encoding="utf-8") + bad_line, encoding="utf-8")
                    self._assert_fails(repo, "rungaroo_ownership")

        # Positive: comma-separated engineering credit clause MUST NOT false-positive
        with tempfile.TemporaryDirectory() as td:
            repo = clone_products_fixture(td)
            brief = repo / "products" / "rungaroo" / "BRIEF.md"
            brief.write_text(
                brief.read_text(encoding="utf-8")
                + "\nRungaroo is a trademark of Loehr Impact Ventures LLC, engineered by RIG.\n",
                encoding="utf-8",
            )
            rc, _, stderr, data = run_validator(repo, "--json")
            self.assertEqual(rc, 0)
            self.assertEqual(stderr, "")
            assert data is not None
            self.assertEqual(data["status"], "PASS")
            self.assertIs(data["compliance_checks"]["rungaroo_ownership"], True)


if __name__ == "__main__":
    unittest.main()

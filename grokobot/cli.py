"""Hardened CLI entrypoint for `bin/grokobot-marketing` (`python3 -m grokobot.cli`)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any, Mapping, Sequence

from grokobot import ALL_ACTIONS
from grokobot.adapters import VALID_BACKENDS
from grokobot.common import (
    GrokobotError,
    default_repo_root,
    dumps_pretty_json,
    validate_safe_external_dir,
)
from grokobot.gate_d import detect_bypass_cli_flags
from grokobot.runner import (
    approve_marketing_run,
    list_bots,
    list_products,
    list_skills,
    route_marketing_goal,
    run_marketing_skill,
)


class HardenedArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that raises structured GrokobotError instead of writing to stderr."""

    def error(self, message: str) -> None:  # type: ignore[override]
        raise GrokobotError(
            message,
            error_code="CLI_USAGE_ERROR",
            exit_code=1,
            gate_d_status="BLOCKED_INVALID_CLI",
        )


def _add_common_flags(
    parser: argparse.ArgumentParser,
    *,
    is_subparser: bool = False,
) -> None:
    parser.add_argument(
        "--root",
        default=argparse.SUPPRESS if is_subparser else None,
        help="Repository root directory (defaults to this repository).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        default=argparse.SUPPRESS if is_subparser else False,
        help="Emit strict RFC 8259 JSON to stdout with zero stderr.",
    )


def build_parser() -> HardenedArgumentParser:
    parser = HardenedArgumentParser(
        prog="grokobot-marketing",
        description="RIG Grokobot Marketing Runtime — 14 products, 16 verticals, 25 skills, 7 bots, Gate-D governed.",
    )
    _add_common_flags(parser, is_subparser=False)

    sub = parser.add_subparsers(dest="subcommand")

    p_prod = sub.add_parser("list-products", help="List all 14 canonical RIG products.")
    _add_common_flags(p_prod, is_subparser=True)
    p_prod.add_argument(
        "--verticals",
        action="store_true",
        default=False,
        help="Include all 16 rig-company-os industry verticals and 48 packages.",
    )

    p_skills = sub.add_parser("list-skills", help="List all 25 marketing skills.")
    _add_common_flags(p_skills, is_subparser=True)
    p_skills.add_argument("--product", default=None, help="Filter to skills compatible with a product slug.")
    p_skills.add_argument("--theme", default=None, help="Filter by theme (e.g., SEO, Ads, Outbound, Analytics).")

    p_bots = sub.add_parser("list-bots", help="List all 7 specialist marketing Grokobots.")
    _add_common_flags(p_bots, is_subparser=True)

    p_route = sub.add_parser("route", help="Recommend ranked skills and specialist bot for a product goal.")
    _add_common_flags(p_route, is_subparser=True)
    p_route.add_argument("--product", required=True, help="Canonical RIG product slug.")
    p_route.add_argument("--goal", required=True, help="Marketing campaign or workflow goal.")
    p_route.add_argument("--vertical", default=None, help="Industry vertical slug (rig-company-os only).")
    p_route.add_argument("--top-k", type=int, default=5, help="Number of ranked skills to return.")

    p_run = sub.add_parser("run", help="Run a marketing skill under hard Gate-D governance.")
    _add_common_flags(p_run, is_subparser=True)
    p_run.add_argument("--product", required=True, help="Canonical RIG product slug.")
    p_run.add_argument("--skill", required=True, help="Marketing skill slug from the 25-skill catalog.")
    p_run.add_argument("--vertical", default=None, help="Industry vertical slug (rig-company-os only).")
    p_run.add_argument("--goal", default="", help="Specific goal or brief for the run.")
    p_run.add_argument(
        "--backend",
        choices=VALID_BACKENDS,
        default="grokobot",
        help="Execution adapter backend (default: grokobot).",
    )
    p_run.add_argument(
        "--action",
        choices=ALL_ACTIONS,
        default="draft",
        help="Gate-D action risk class (default: draft).",
    )
    p_run.add_argument(
        "--out-dir",
        default=None,
        help="Directory to write <run_id>/ Gate-D packet (defaults to system temp dir).",
    )

    p_approve = sub.add_parser("approve", help="Verify packet integrity and record exact `APPROVE <run_id>`.")
    _add_common_flags(p_approve, is_subparser=True)
    p_approve.add_argument("--run-dir", required=True, help="Path to the sealed <out-dir>/<run_id> directory.")
    p_approve.add_argument("--phrase", required=True, help="Exact approval phrase: `APPROVE <run_id>`.")
    p_approve.add_argument("--approver", default="Human Reviewer", help="Name of human approver.")
    p_approve.add_argument(
        "--backend",
        choices=VALID_BACKENDS,
        default=None,
        help="Optional backend override for post-approval preflight.",
    )

    return parser


def _render_human(subcommand: str, data: dict[str, Any]) -> str:
    if subcommand == "list-products":
        lines = [f"RIG Products ({data['product_count']} canonical, {data['excluded_count']} excluded):"]
        for p in data["products"]:
            lines.append(f"  - {p['slug']}: {p['name']} [{p['commercial_status']}] ({p['owner_entity']})")
        if "verticals" in data:
            lines.append(f"\nrig-company-os Verticals ({data['vertical_count']} verticals / {data['package_count']} packages):")
            for v in data["verticals"]:
                pkgs = v["packages"]
                lines.append(
                    f"  - {v['slug']}: {v['name']} "
                    f"(${pkgs['personal']['price_usd']}/${pkgs['firm']['price_usd']}/${pkgs['partner']['price_usd']} Proposed USD; excl: {v['written_exclusion']})"
                )
        return "\n".join(lines) + "\n"

    if subcommand == "list-skills":
        lines = [f"Marketing Skills ({data['skill_count']}):"]
        for s in data["skills"]:
            lines.append(
                f"  - {s['slug']} (v{s['version']}, tier {s['portability_tier']}, risk={s['gate_d_risk_class']}, bot={s['default_bot']}) [{', '.join(s['themes'])}]"
            )
        return "\n".join(lines) + "\n"

    if subcommand == "list-bots":
        lines = [f"Specialist Marketing Grokobots ({data['bot_count']}):"]
        for b in data["bots"]:
            lines.append(f"  - {b['bot_id']}: {b['name']} -> skills: {', '.join(b['assigned_skills'])}")
        return "\n".join(lines) + "\n"

    if subcommand == "route":
        bot = data["recommended_bot"]
        lines = [
            f"Route for {data['product']['slug']}"
            + (f" (vertical={data['vertical']})" if data.get("vertical") else ""),
            f"  Recommended Bot: {bot['bot_id']} ({bot['name']})",
            "  Ranked Skills:",
        ]
        for idx, sk in enumerate(data["recommended_skills"], 1):
            lines.append(
                f"    {idx}. {sk['slug']} (score={sk['score']}, tier={sk['portability_tier']}, risk={sk['gate_d_risk_class']}) — {sk['rationale']}"
            )
        return "\n".join(lines) + "\n"

    if subcommand == "run":
        gd = data["gate_d"]
        return (
            f"Run ID: {data['run_id']}\n"
            f"Product: {data['product']} | Skill: {data['skill']} | Bot: {data['bot_id']} | Action: {data['action']}\n"
            f"Gate-D: status={gd['status']} send_executed={str(gd['send_executed']).lower()}\n"
            f"Adapter Preflight ({data['backend']}): {data['adapter_preflight']['overall_status']}\n"
            f"Run Dir: {data['run_dir']}\n"
            f"Proof Hash: {data['proof_hash']}\n"
        )

    if subcommand == "approve":
        gd = data["gate_d"]
        return (
            f"Approved Run ID: {data['run_id']}\n"
            f"Approver: {data['approver']} | Phrase Verified: {data['phrase_verified']}\n"
            f"Gate-D: status={gd['status']} send_executed={str(gd['send_executed']).lower()}\n"
            f"Execution Status: {data['execution_status']}\n"
            f"Proof Hash: {data['proof_hash']}\n"
        )

    return dumps_pretty_json(data)


def main(
    argv: Sequence[str] | None = None,
    *,
    env: Mapping[str, str] | None = None,
) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)
    json_mode = "--json" in args_list

    # Hard Gate-D bypass flag interceptor BEFORE argparse parsing.
    bypass_flags = detect_bypass_cli_flags(args_list)
    if bypass_flags:
        err_payload = {
            "status": "FAIL",
            "error_code": "GATE_D_BYPASS_FORBIDDEN",
            "error": (
                f"Gate-D bypass flag(s) are strictly forbidden: {', '.join(bypass_flags)}. "
                "Use exact typed `APPROVE <run_id>` via `approve`."
            ),
            "bypass_flags_rejected": bypass_flags,
            "gate_d": {
                "status": "BLOCKED_BYPASS_ATTEMPT",
                "send_executed": False,
                "bypass_rejected": True,
            },
        }
        if json_mode:
            sys.stdout.write(dumps_pretty_json(err_payload))
        else:
            sys.stderr.write(err_payload["error"] + "\n")
        return 1

    parser = build_parser()
    try:
        ns = parser.parse_args(args_list)
        json_mode = bool(ns.json or json_mode)
        if not ns.subcommand:
            raise GrokobotError(
                "A subcommand is required (list-products, list-skills, list-bots, route, run, approve).",
                error_code="CLI_USAGE_ERROR",
                exit_code=1,
            )

        root: Path = (
            validate_safe_external_dir(ns.root, field_name="root", must_exist=True)
            if ns.root is not None
            else default_repo_root()
        )

        exit_code = 0
        if ns.subcommand == "list-products":
            result = list_products(root, include_verticals=bool(ns.verticals))
        elif ns.subcommand == "list-skills":
            result = list_skills(root, product_slug=ns.product, theme=ns.theme)
        elif ns.subcommand == "list-bots":
            result = list_bots(root)
        elif ns.subcommand == "route":
            result = route_marketing_goal(
                root,
                product_slug=ns.product,
                goal=ns.goal,
                vertical=ns.vertical,
                top_k=ns.top_k,
            )
        elif ns.subcommand == "run":
            result, exit_code = run_marketing_skill(
                root,
                product_slug=ns.product,
                skill_slug=ns.skill,
                vertical=ns.vertical,
                goal=ns.goal,
                backend=ns.backend,
                action=ns.action,
                out_dir=ns.out_dir,
                env=env,
            )
        elif ns.subcommand == "approve":
            result, exit_code = approve_marketing_run(
                root,
                run_dir=ns.run_dir,
                phrase=ns.phrase,
                approver=ns.approver,
                backend=ns.backend,
                env=env,
            )
        else:
            raise GrokobotError(
                f"Unknown subcommand: {ns.subcommand!r}",
                error_code="CLI_USAGE_ERROR",
            )

        if json_mode:
            sys.stdout.write(dumps_pretty_json(result))
        else:
            sys.stdout.write(_render_human(ns.subcommand, result))
        return exit_code

    except GrokobotError as exc:
        err_payload: dict[str, Any] = {
            "status": "FAIL",
            "error_code": exc.error_code,
            "error": exc.message,
            "details": exc.details,
            "gate_d": {
                "status": exc.gate_d_status,
                "send_executed": False,
            },
        }
        if json_mode:
            sys.stdout.write(dumps_pretty_json(err_payload))
        else:
            sys.stderr.write(f"ERROR [{exc.error_code}]: {exc.message}\n")
        return exc.exit_code
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 1
        if code == 0:
            return 0
        err_payload = {
            "status": "FAIL",
            "error_code": "CLI_EXIT",
            "error": f"CLI terminated with exit code {code}",
            "gate_d": {
                "status": "BLOCKED_INVALID_CLI",
                "send_executed": False,
            },
        }
        if json_mode:
            sys.stdout.write(dumps_pretty_json(err_payload))
        return code
    except Exception as exc:  # pragma: no cover - defensive fail-closed guard
        err_payload = {
            "status": "FAIL",
            "error_code": "INTERNAL_ERROR",
            "error": str(exc),
            "gate_d": {
                "status": "BLOCKED_ERROR",
                "send_executed": False,
            },
        }
        if json_mode:
            sys.stdout.write(dumps_pretty_json(err_payload))
        else:
            sys.stderr.write(f"INTERNAL_ERROR: {exc}\n")
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

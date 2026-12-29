"""End-to-end Grokobot marketing orchestrator wiring context, adapters, router, and Gate-D."""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Callable, Mapping

from grokobot.adapters import get_adapter
from grokobot.common import (
    GrokobotError,
    reject_nul,
    validate_safe_external_dir,
)
from grokobot.context import (
    build_draft_artifact,
    build_hydrated_prompt,
    load_bot_roster,
    load_catalog,
    load_exclusions,
    load_product_context,
    load_skill_entry,
    load_skill_map,
    load_verticals,
)
from grokobot.gate_d import (
    check_product_compliance,
    detect_bypass_env,
    generate_run_id,
    seal_run_packet,
    verify_and_approve_run,
)
from grokobot.router import route_goal


def list_products(
    root: Path,
    *,
    include_verticals: bool = False,
) -> dict[str, Any]:
    """List all 14 canonical RIG products (and optionally all 16 verticals)."""
    catalog = load_catalog(root)
    payload: dict[str, Any] = {
        "status": "PASS",
        "organization": catalog["organization"],
        "product_count": len(catalog["products"]),
        "excluded_count": catalog["excluded_count"],
        "products": catalog["products"],
        "gate_d": {
            "status": "DRAFT_ONLY_AWAITING_APPROVAL",
            "send_executed": False,
        },
    }
    if include_verticals:
        verticals_data = load_verticals(root)
        payload["vertical_count"] = len(verticals_data["verticals"])
        payload["package_count"] = verticals_data.get("package_count", len(verticals_data["verticals"]) * 3)
        payload["verticals"] = verticals_data["verticals"]
    return payload


def list_skills(
    root: Path,
    *,
    product_slug: str | None = None,
    theme: str | None = None,
) -> dict[str, Any]:
    """List all 25 skills (optionally filtered by compatible product and/or theme)."""
    skill_map = load_skill_map(root)
    skills = list(skill_map["skills"])

    if product_slug is not None:
        product_ctx = load_product_context(root, product_slug)
        disallowed = set(product_ctx.playbooks.get("disallowed_skills", []))
        skills = [
            s
            for s in skills
            if s["slug"] not in disallowed
            and product_slug in s.get("compatible_products", [])
            and product_slug not in s.get("disallowed_products", [])
        ]

    if theme is not None:
        reject_nul(theme, "theme")
        theme_low = theme.strip().lower()
        skills = [
            s
            for s in skills
            if any(t.lower() == theme_low for t in s.get("themes", []))
        ]

    return {
        "status": "PASS",
        "skill_count": len(skills),
        "filters": {
            "product": product_slug,
            "theme": theme,
        },
        "skills": skills,
        "gate_d": {
            "status": "DRAFT_ONLY_AWAITING_APPROVAL",
            "send_executed": False,
        },
    }


def list_bots(root: Path) -> dict[str, Any]:
    """List all 7 canonical marketing specialist Grokobots."""
    roster = load_bot_roster(root)
    bots = [
        {
            **bot,
            "slug": bot.get("slug") or bot["bot_id"],
            "skills": list(bot.get("skills") or bot.get("assigned_skills", [])),
        }
        for bot in roster["bots"]
    ]
    return {
        "status": "PASS",
        "bot_count": len(bots),
        "gate_d_invariant": roster.get("gate_d_invariant", {}),
        "bots": bots,
        "gate_d": {
            "status": "DRAFT_ONLY_AWAITING_APPROVAL",
            "send_executed": False,
        },
    }


def route_marketing_goal(
    root: Path,
    *,
    product_slug: str,
    goal: str,
    vertical: str | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    """Route a marketing goal to ranked skills and a specialist Grokobot."""
    if not goal or not goal.strip():
        raise GrokobotError("Goal cannot be empty", error_code="INVALID_GOAL")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1:
        raise GrokobotError("top_k must be an integer >= 1", error_code="INVALID_INPUT")
    return route_goal(
        root=root,
        product_slug=product_slug,
        goal=goal,
        vertical=vertical,
        top_k=top_k,
    )


def _select_bot_for_skill(
    roster: dict[str, Any],
    skill_meta: dict[str, Any],
    product_slug: str,
) -> dict[str, Any]:
    bots_by_id = {b["bot_id"]: b for b in roster["bots"]}
    candidates = [skill_meta.get("default_bot")] + list(skill_meta.get("assigned_bots", []))
    for bot_id in candidates:
        if not bot_id or bot_id not in bots_by_id:
            continue
        return bots_by_id[bot_id]
    return bots_by_id["grokobot-cro"]


def run_marketing_skill(
    root: Path,
    *,
    product_slug: str,
    skill_slug: str,
    vertical: str | None = None,
    goal: str = "",
    backend: str = "grokobot",
    action: str = "draft",
    out_dir: str | Path | None = None,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] | None = None,
) -> tuple[dict[str, Any], int]:
    """Execute the full Gate-D governed Grokobot marketing pipeline."""
    # Detect & neutralize bypass env vars (never allow bypass!).
    bypass_env_blocked = detect_bypass_env(env)

    # Validate product (incl. exclusions & vertical) and skill.
    product_ctx = load_product_context(root, product_slug, vertical=vertical)
    skill_meta, skill_md = load_skill_entry(root, skill_slug)
    roster = load_bot_roster(root)

    effective_goal = (
        goal.strip()
        if isinstance(goal, str) and goal.strip()
        else f"Execute {skill_slug} workflow for {product_ctx.product['name']}"
    )

    # Enforce Gate-D product compliance BEFORE any file writes.
    compliance = check_product_compliance(
        product_ctx=product_ctx,
        skill_slug=skill_slug,
        action=action,
        goal=effective_goal,
        root=root,
    )

    bot_entry = _select_bot_for_skill(roster, skill_meta, product_slug)

    # Resolve safe output directory (never polluting git repository by default;
    # always validate for symlinks/traversal even when using default temp dir).
    raw_out_dir: str | Path = (
        out_dir
        if out_dir is not None
        else Path(tempfile.gettempdir()) / "rig-marketing-skills-runs"
    )
    target_out_dir = validate_safe_external_dir(
        raw_out_dir,
        field_name="out_dir",
        must_exist=False,
    )

    # Run honest 6-primitive adapter preflight (zero live network calls).
    adapter = get_adapter(
        backend,
        env=env,
        which=which,
        local_storage_dir=target_out_dir,
    )
    preflight = adapter.preflight_skill(skill_meta, action=action)

    run_id = generate_run_id()
    hydrated_prompt = build_hydrated_prompt(
        product_ctx=product_ctx,
        skill_meta=skill_meta,
        skill_md=skill_md,
        bot_entry=bot_entry,
        goal=effective_goal,
        action=action,
        mandatory_disclosures=compliance["mandatory_disclosures"],
        written_exclusions=compliance["written_exclusions"],
        preflight=preflight,
    )
    draft_artifact = build_draft_artifact(
        run_id=run_id,
        product_ctx=product_ctx,
        skill_meta=skill_meta,
        bot_entry=bot_entry,
        goal=effective_goal,
        action=action,
        mandatory_disclosures=compliance["mandatory_disclosures"],
        written_exclusions=compliance["written_exclusions"],
        preflight=preflight,
    )

    run_dir, proof_doc, exit_code = seal_run_packet(
        out_dir=target_out_dir,
        run_id=run_id,
        product_ctx=product_ctx,
        skill_meta=skill_meta,
        bot_entry=bot_entry,
        backend=backend,
        action=action,
        goal=effective_goal,
        compliance=compliance,
        preflight=preflight,
        hydrated_prompt=hydrated_prompt,
        draft_artifact=draft_artifact,
        bypass_env_blocked=bypass_env_blocked,
    )

    is_held = exit_code == 2
    payload: dict[str, Any] = {
        "status": "FAIL" if is_held else "PASS",
        "held": is_held,
        "run_id": run_id,
        "run_dir": str(run_dir),
        "product": product_ctx.slug,
        "vertical": product_ctx.vertical["slug"] if product_ctx.vertical else None,
        "skill": skill_meta["slug"],
        "bot_id": bot_entry["bot_id"],
        "backend": backend,
        "action": action,
        "goal": effective_goal,
        "compliance": {
            "status": compliance["status"],
            "checked_ids": compliance["checked_ids"],
            "mandatory_disclosures": compliance["mandatory_disclosures"],
            "written_exclusions": compliance["written_exclusions"],
        },
        "adapter_preflight": preflight,
        "artifacts": {
            name: str(run_dir / name)
            for name in list(proof_doc["artifacts"].keys()) + ["proof.json"]
        },
        "proof_hash": proof_doc["proof_hash"],
        "gate_d": proof_doc["gate_d"],
    }
    return payload, exit_code


def approve_marketing_run(
    root: Path,
    *,
    run_dir: str | Path,
    phrase: str,
    approver: str = "Human Reviewer",
    backend: str | None = None,
    env: Mapping[str, str] | None = None,
) -> tuple[dict[str, Any], int]:
    """Verify sealed packet & exact `APPROVE <run_id>` phrase and finalize Stages 4-6."""
    result = verify_and_approve_run(
        run_dir_raw=run_dir,
        phrase=phrase,
        approver=approver,
        backend_override=backend,
        root=root,
        env=env,
    )
    return result, 0

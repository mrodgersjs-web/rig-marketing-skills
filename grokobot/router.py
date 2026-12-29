"""Deterministic product-aware skill & specialist Grokobot routing engine."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from grokobot.common import reject_nul
from grokobot.context import (
    load_bot_roster,
    load_product_context,
    load_skill_map,
)
from grokobot.gate_d import assert_goal_has_no_excluded_slugs

_TOKEN_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*", re.IGNORECASE)


def _tokenize(text: str) -> set[str]:
    low = text.lower()
    tokens = set(_TOKEN_RE.findall(low))
    # Also add split pieces of hyphenated tokens so "cold-email" matches "email".
    expanded: set[str] = set(tokens)
    for tok in tokens:
        if "-" in tok:
            expanded.update(tok.split("-"))
    return expanded


def route_goal(
    *,
    root: Path,
    product_slug: str,
    goal: str,
    vertical: str | None = None,
    top_k: int = 5,
) -> dict[str, Any]:
    """Deterministically rank compatible skills and recommend the best specialist bot."""
    reject_nul(goal, "goal")
    product_ctx = load_product_context(root, product_slug, vertical=vertical)
    assert_goal_has_no_excluded_slugs(root=root, goal=goal, product_slug=product_slug)
    skill_map = load_skill_map(root)
    roster = load_bot_roster(root)

    prod = product_ctx.product
    playbooks_doc = product_ctx.playbooks
    disallowed = set(playbooks_doc.get("disallowed_skills", []))
    recommended_set = set(prod.get("recommended_skills", [])) | set(
        playbooks_doc.get("recommended_skills", [])
    )

    goal_low = goal.lower()
    goal_tokens = _tokenize(goal)

    # 1. Score matching playbooks from products/<slug>/playbooks.json.
    matched_playbooks: list[dict[str, Any]] = []
    playbook_skill_boosts: dict[str, float] = {}
    playbook_skill_reasons: dict[str, list[str]] = {}
    bot_scores: dict[str, float] = {}

    for pb in playbooks_doc.get("playbooks", []):
        pb_score = 0.0
        reasons: list[str] = []

        v_scope = set(pb.get("vertical_scope", []))
        if vertical is not None and v_scope:
            if vertical in v_scope:
                pb_score += 4.0
                reasons.append(f"vertical_scope matches '{vertical}'")
            elif "all" in v_scope:
                pb_score += 1.0

        kw_hits = []
        for kw in pb.get("goal_keywords", []):
            kw_low = str(kw).lower()
            if kw_low in goal_low or _tokenize(kw_low).issubset(goal_tokens):
                kw_hits.append(kw)
        if kw_hits:
            pb_score += 3.0 * len(kw_hits)
            reasons.append(f"playbook keywords: {', '.join(kw_hits[:4])}")

        obj_tokens = _tokenize(f"{pb.get('name', '')} {pb.get('objective', '')}")
        overlap = sorted(goal_tokens & obj_tokens - {"for", "and", "the", "with", "from", "our", "all", "new", "rig"})
        if overlap:
            pb_score += 0.75 * min(len(overlap), 6)
            reasons.append(f"objective overlap: {', '.join(overlap[:4])}")

        if pb_score > 0:
            matched_playbooks.append(
                {
                    "id": pb["id"],
                    "name": pb["name"],
                    "recommended_bot": pb["recommended_bot"],
                    "score": round(pb_score, 2),
                    "skills": [s for s in pb.get("skills", []) if s not in disallowed],
                    "reasons": reasons,
                }
            )
            bot_id = pb["recommended_bot"]
            bot_scores[bot_id] = bot_scores.get(bot_id, 0.0) + pb_score
            for sk in pb.get("skills", []):
                if sk in disallowed:
                    continue
                boost = pb_score if sk != "grokobot-marketing" else pb_score * 0.35
                playbook_skill_boosts[sk] = max(playbook_skill_boosts.get(sk, 0.0), boost)
                playbook_skill_reasons.setdefault(sk, []).append(f"matched playbook '{pb['id']}'")

    matched_playbooks.sort(key=lambda item: (-item["score"], item["id"]))

    # 2. Score every compatible skill (strictly excluding disallowed skills!).
    excluded_skills: list[dict[str, str]] = []
    scored_skills: list[dict[str, Any]] = []

    for sk in skill_map["skills"]:
        slug = sk["slug"]
        if slug in disallowed or product_slug in sk.get("disallowed_products", []):
            reason = (
                "TransformFit zero-third-party-ad-tracker privacy lock"
                if product_slug == "transformfit" and slug in ("google-ads", "ai-ad-manager")
                else f"Disallowed for product '{product_slug}'"
            )
            excluded_skills.append({"slug": slug, "reason": reason})
            continue

        score = 0.0
        reasons: list[str] = []

        if slug in playbook_skill_boosts:
            score += playbook_skill_boosts[slug]
            reasons.extend(playbook_skill_reasons.get(slug, []))

        if slug in recommended_set:
            score += 2.0 if slug != "grokobot-marketing" else 0.75
            reasons.append(f"product recommended skill for '{product_slug}'")

        # Direct skill name / keyword / theme matching.
        if slug in goal_low or slug.replace("-", " ") in goal_low:
            score += 8.0
            reasons.append(f"direct skill reference '{slug}'")

        kw_matches = []
        for kw in sk.get("goal_keywords", []):
            kw_low = str(kw).lower()
            if kw_low in goal_low:
                kw_matches.append(kw)
        if kw_matches:
            score += 2.5 * min(len(kw_matches), 4)
            reasons.append(f"keyword match: {', '.join(kw_matches[:4])}")

        theme_matches = [t for t in sk.get("themes", []) if t.lower() in goal_tokens]
        if theme_matches:
            score += 2.0 * len(theme_matches)
            reasons.append(f"theme match: {', '.join(theme_matches)}")

        if score <= 0.0:
            score = 0.25 if slug in recommended_set else 0.1
            reasons.append("general compatible fallback")

        scored_skills.append(
            {
                "slug": slug,
                "title": sk.get("title", slug),
                "score": round(score, 2),
                "portability_tier": sk["portability_tier"],
                "gate_d_risk_class": sk["gate_d_risk_class"],
                "default_bot": sk["default_bot"],
                "assigned_bots": list(sk.get("assigned_bots", [])),
                "themes": list(sk.get("themes", [])),
                "estimated_cost_usd_range": sk.get("estimated_cost_usd_range", "$0.00"),
                "rationale": "; ".join(dict.fromkeys(reasons)),
            }
        )

    scored_skills.sort(
        key=lambda item: (-item["score"], item["portability_tier"], item["slug"])
    )
    ranked = scored_skills[: max(1, top_k)]

    # 3. Determine recommended specialist bot (avoiding pixel-ad bot on transformfit).
    bots_by_id = {b["bot_id"]: b for b in roster["bots"]}
    for idx, sk in enumerate(ranked[:3]):
        weight = max(1.0, sk["score"]) / (idx + 1)
        bot_id = sk["default_bot"]
        if product_slug == "transformfit" and bot_id == "grokobot-ads":
            # Prefer non-pixel specialist (grokobot-cro / grokobot-social / grokobot-seo).
            alt = next((b for b in sk["assigned_bots"] if b != "grokobot-ads"), "grokobot-cro")
            bot_id = alt
        bot_scores[bot_id] = bot_scores.get(bot_id, 0.0) + weight

    if product_slug == "transformfit":
        bot_scores.pop("grokobot-ads", None)

    if bot_scores:
        best_bot_id = sorted(bot_scores.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
    else:
        best_bot_id = "grokobot-cro"

    best_bot = bots_by_id[best_bot_id]

    compliance_notes: list[str] = list(
        prod.get("compliance_guardrails", {}).get("mandatory_disclosures", [])
    )
    if product_slug == "transformfit":
        compliance_notes.insert(
            0,
            "TransformFit privacy lock active: pixel-tracking ad skills (google-ads, ai-ad-manager) are strictly excluded from routing recommendations.",
        )
    if product_ctx.vertical is not None:
        v = product_ctx.vertical
        compliance_notes.insert(
            0,
            f"Active vertical '{v['slug']}' ({v['name']}): written exclusion = '{v['written_exclusion']}', Proposed USD = ${v['packages']['personal']['price_usd']}/${v['packages']['firm']['price_usd']}/${v['packages']['partner']['price_usd']}.",
        )

    return {
        "status": "PASS",
        "product": {
            "slug": product_ctx.slug,
            "name": prod["name"],
            "owner_entity": prod["owner_entity"],
            "commercial_status": prod["commercial_status"],
        },
        "vertical": product_ctx.vertical["slug"] if product_ctx.vertical else None,
        "goal": goal,
        "recommended_bot": {
            "bot_id": best_bot["bot_id"],
            "name": best_bot["name"],
            "role": best_bot["role"],
            "spec_path": best_bot["spec_path"],
        },
        "recommended_skills": ranked,
        "matched_playbooks": matched_playbooks[:3],
        "excluded_skills": excluded_skills,
        "compliance_notes": list(dict.fromkeys(compliance_notes)),
        "gate_d": {
            "status": "DRAFT_ONLY_AWAITING_APPROVAL",
            "send_executed": False,
        },
    }

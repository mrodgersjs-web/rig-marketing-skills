"""Product, vertical, exclusion, skill-map, and bot-roster context loader."""

from __future__ import annotations

import fnmatch
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from grokobot.common import (
    GrokobotError,
    SLUG_RE,
    read_safe_text_file,
    read_strict_json_file,
    reject_nul,
)


@dataclass(frozen=True)
class ProductContext:
    """Loaded ground-truth context for a single canonical RIG product."""

    slug: str
    product: dict[str, Any]
    brief_md: str
    playbooks: dict[str, Any]
    vertical: dict[str, Any] | None = None
    verticals_meta: dict[str, Any] | None = None


def load_catalog(root: Path) -> dict[str, Any]:
    data = read_strict_json_file(root, "products/catalog.json")
    if not isinstance(data, dict) or not isinstance(data.get("products"), list):
        raise GrokobotError(
            "Invalid products/catalog.json structure",
            error_code="INVALID_CATALOG",
        )
    return data


def load_exclusions(root: Path) -> list[dict[str, Any]]:
    data = read_strict_json_file(root, "products/exclusions.json")
    if not isinstance(data, dict) or not isinstance(data.get("exclusions"), list):
        raise GrokobotError(
            "Invalid products/exclusions.json structure",
            error_code="INVALID_EXCLUSIONS",
        )
    return [entry for entry in data["exclusions"] if isinstance(entry, dict)]


def load_verticals(root: Path) -> dict[str, Any]:
    data = read_strict_json_file(root, "products/rig-company-os/verticals.json")
    if not isinstance(data, dict) or not isinstance(data.get("verticals"), list):
        raise GrokobotError(
            "Invalid products/rig-company-os/verticals.json structure",
            error_code="INVALID_VERTICALS",
        )
    return data


def load_skill_map(root: Path) -> dict[str, Any]:
    data = read_strict_json_file(root, "grokobot/skill_map.json")
    if not isinstance(data, dict) or not isinstance(data.get("skills"), list):
        raise GrokobotError(
            "Invalid grokobot/skill_map.json structure",
            error_code="INVALID_SKILL_MAP",
        )
    return data


def load_bot_roster(root: Path) -> dict[str, Any]:
    data = read_strict_json_file(root, "grokobot/bots/roster.json")
    if not isinstance(data, dict) or not isinstance(data.get("bots"), list):
        raise GrokobotError(
            "Invalid grokobot/bots/roster.json structure",
            error_code="INVALID_BOT_ROSTER",
        )
    return data


def find_exclusion(
    exclusions: list[dict[str, Any]],
    slug: str,
) -> dict[str, Any] | None:
    """Return matching exclusion record using case-insensitive exact and glob matching."""
    slug_low = slug.strip().lower()
    for entry in exclusions:
        pattern = str(entry.get("slug", "")).strip().lower()
        if not pattern:
            continue
        if slug_low == pattern or fnmatch.fnmatchcase(slug_low, pattern):
            return entry
    return None


def load_skill_entry(root: Path, skill_slug: str) -> tuple[dict[str, Any], str]:
    """Load skill_map entry and SKILL.md contents for a registered skill."""
    reject_nul(skill_slug, "skill")
    if not SLUG_RE.match(skill_slug):
        raise GrokobotError(
            f"Invalid skill slug syntax: {skill_slug!r}",
            error_code="INVALID_SKILL",
        )
    skill_map = load_skill_map(root)
    by_slug = {entry["slug"]: entry for entry in skill_map["skills"]}
    entry = by_slug.get(skill_slug)
    if entry is None:
        raise GrokobotError(
            f"Unknown marketing skill: {skill_slug!r}",
            error_code="UNKNOWN_SKILL",
        )
    skill_md = read_safe_text_file(root, f"skills/{skill_slug}/SKILL.md")
    return entry, skill_md


def load_product_context(
    root: Path,
    product_slug: str,
    *,
    vertical: str | None = None,
) -> ProductContext:
    """Load and validate product context, enforcing exclusions and vertical scope."""
    reject_nul(product_slug, "product")
    if not product_slug.strip():
        raise GrokobotError("Product slug cannot be empty", error_code="INVALID_PRODUCT")
    if "/" in product_slug or "\\" in product_slug or ".." in product_slug:
        raise GrokobotError(
            f"Unsafe product slug: {product_slug!r}",
            error_code="PATH_TRAVERSAL",
        )

    exclusions = load_exclusions(root)
    excluded = find_exclusion(exclusions, product_slug)
    if excluded is not None:
        raise GrokobotError(
            (
                f"Product {product_slug!r} is explicitly excluded by products/exclusions.json "
                f"(category={excluded.get('category')}, severity={excluded.get('severity')}): "
                f"{excluded.get('reason')}"
            ),
            error_code="EXCLUDED_NON_PRODUCT",
            gate_d_status="BLOCKED_COMPLIANCE",
            details={"exclusion": excluded},
        )

    if not SLUG_RE.match(product_slug):
        raise GrokobotError(
            f"Invalid product slug: {product_slug!r}",
            error_code="UNKNOWN_PRODUCT",
        )

    catalog = load_catalog(root)
    valid_slugs = {item["slug"] for item in catalog["products"]}
    if product_slug not in valid_slugs:
        raise GrokobotError(
            f"Unknown RIG product: {product_slug!r}. Run `list-products` to inspect the 14 canonical offerings.",
            error_code="UNKNOWN_PRODUCT",
        )

    product = read_strict_json_file(root, f"products/{product_slug}/product.json")
    brief_md = read_safe_text_file(root, f"products/{product_slug}/BRIEF.md")
    playbooks = read_strict_json_file(root, f"products/{product_slug}/playbooks.json")

    vertical_entry: dict[str, Any] | None = None
    verticals_meta: dict[str, Any] | None = None
    if vertical is not None:
        reject_nul(vertical, "vertical")
        if product_slug != "rig-company-os":
            raise GrokobotError(
                f"--vertical is only supported for 'rig-company-os', not {product_slug!r}",
                error_code="VERTICAL_NOT_SUPPORTED",
            )
        if not SLUG_RE.match(vertical):
            raise GrokobotError(
                f"Invalid vertical slug: {vertical!r}",
                error_code="UNKNOWN_VERTICAL",
            )
        verticals_data = load_verticals(root)
        by_vslug = {v["slug"]: v for v in verticals_data["verticals"]}
        vertical_entry = by_vslug.get(vertical)
        if vertical_entry is None:
            raise GrokobotError(
                f"Unknown rig-company-os vertical: {vertical!r}. Valid verticals: {', '.join(sorted(by_vslug))}",
                error_code="UNKNOWN_VERTICAL",
            )
        verticals_meta = {
            k: v for k, v in verticals_data.items() if k != "verticals"
        }

    return ProductContext(
        slug=product_slug,
        product=product,
        brief_md=brief_md,
        playbooks=playbooks,
        vertical=vertical_entry,
        verticals_meta=verticals_meta,
    )


def format_tier_price(tier: dict[str, Any]) -> str:
    """Safely format polymorphic pricing tier values (single, min/max range, or unpriced)."""
    if "price_usd" in tier and tier["price_usd"] is not None:
        val = tier["price_usd"]
        price_str = f"${val:,.2f}" if isinstance(val, float) and not val.is_integer() else f"${int(val):,}"
    elif tier.get("price_min_usd") is not None and tier.get("price_max_usd") is not None:
        lo = tier["price_min_usd"]
        hi = tier["price_max_usd"]
        lo_s = f"${lo:,.2f}" if isinstance(lo, float) and not lo.is_integer() else f"${int(lo):,}"
        hi_s = f"${hi:,.2f}" if isinstance(hi, float) and not hi.is_integer() else f"${int(hi):,}"
        price_str = f"{lo_s}-{hi_s}"
    else:
        price_str = "Custom / Unpriced"

    extras: list[str] = []
    if tier.get("billing_model"):
        extras.append(str(tier["billing_model"]))
    if tier.get("auto_renews") is True:
        extras.append("auto-renews")
    if tier.get("status"):
        extras.append(str(tier["status"]))
    return f"{price_str} ({', '.join(extras)})" if extras else price_str


def build_hydrated_prompt(
    *,
    product_ctx: ProductContext,
    skill_meta: dict[str, Any],
    skill_md: str,
    bot_entry: dict[str, Any],
    goal: str,
    action: str,
    mandatory_disclosures: list[str],
    written_exclusions: list[str],
    preflight: dict[str, Any],
) -> str:
    """Deterministically build the hydrated product + skill + Gate-D prompt."""
    prod = product_ctx.product
    pricing = prod.get("pricing", {})
    icp = prod.get("icp", {})
    tiers = pricing.get("tiers", [])

    lines: list[str] = [
        f"# Hydrated Grokobot Marketing Prompt — {prod['name']} (`{prod['slug']}`)",
        "",
        "## Execution Context",
        f"- **Product:** {prod['name']} (`{prod['slug']}`)",
        f"- **Owner Entity:** {prod['owner_entity']}",
        f"- **Commercial Status:** {prod['commercial_status']}",
        f"- **Primary URL:** {prod['primary_url']}",
        f"- **Skill:** `{skill_meta['slug']}` (v{skill_meta['version']}, tier {skill_meta['portability_tier']}, archetype `{skill_meta['archetype']}`)",
        f"- **Assigned Specialist Bot:** `{bot_entry['bot_id']}` — {bot_entry['name']}",
        f"- **Requested Action:** `{action}`",
        f"- **Adapter Backend:** `{preflight['backend']}` (overall preflight: `{preflight['overall_status']}`)",
        f"- **Goal:** {goal}",
        "",
        "## Positioning & Value Proposition",
        f"- **Positioning:** {prod['positioning']}",
        f"- **Value Proposition:** {prod['value_proposition']}",
        "",
        "## Pricing & Commercial Disclosures",
        f"- **Pricing Status:** `{pricing.get('pricing_status', 'unspecified')}`",
        f"- **checkoutEnabled:** `{str(pricing.get('checkoutEnabled', False)).lower()}`",
        f"- **Summary:** {pricing.get('summary', '')}",
    ]
    for tier in tiers:
        lines.append(
            f"  - **{tier['name']}:** {format_tier_price(tier)} — {tier.get('description', '')}"
        )

    if product_ctx.vertical is not None:
        v = product_ctx.vertical
        pkgs = v["packages"]
        sr = v["sample_record"]
        lines.extend(
            [
                "",
                f"## Active Industry Vertical: {v['name']} (`{v['slug']}`)",
                f"- **Track:** `{v['track']}` | **Named Reviewer Role:** {v['named_reviewer_role']}",
                f"- **Pricing Label:** {v['pricing_label']}",
                f"- **Personal ({pkgs['personal']['name']}):** ${pkgs['personal']['price_usd']:,} Proposed USD ({pkgs['personal']['duration']})",
                f"- **Firm ({pkgs['firm']['name']}):** ${pkgs['firm']['price_usd']:,} Proposed USD ({pkgs['firm']['duration']}; {v['firm_to_partner_credit']['summary']})",
                f"- **Partner ({pkgs['partner']['name']}):** ${pkgs['partner']['price_usd']:,} Proposed USD ({pkgs['partner']['duration']}; {v['guarantee']})",
                f"- **Written Exclusion:** {v['written_exclusion']}",
                f"- **Synthetic Sample Record ({sr['demonstration_label']}):** `{sr['id']}` — {sr['exception_caught']} -> {sr['resolved_state']}",
            ]
        )

    lines.extend(
        [
            "",
            "## ICP & Approved Claims",
            f"- **Primary Audience:** {icp.get('primary_audience', '')}",
            f"- **Decision Makers:** {', '.join(icp.get('decision_makers', []))}",
            "- **Approved Claims:**",
        ]
    )
    for claim in prod.get("approved_claims", []):
        lines.append(f"  - {claim}")

    lines.append("- **Prohibited Claims (NEVER VIOLATE):**")
    for claim in prod.get("prohibited_claims", []):
        lines.append(f"  - {claim}")

    lines.extend(["", "## Written Exclusions"])
    for item in written_exclusions:
        lines.append(f"- {item}")

    lines.extend(["", "## Mandatory Compliance Disclosures"])
    for item in mandatory_disclosures:
        lines.append(f"- {item}")

    lines.extend(
        [
            "",
            "## Gate-D Safety Law",
            "- `send_executed` MUST remain `false` for all dormant/draft stages.",
            "- Never invent client testimonials, star ratings, or unverified metrics.",
            "- Outward actions (`send`, `publish`, `spend`, `mutate`, `deploy`, `push`) are strictly held until exact human `APPROVE <run_id>` is recorded.",
            "",
            "## Product Brief Reference",
            product_ctx.brief_md.strip(),
            "",
            "## Skill Reference Excerpt",
            skill_md.strip()[:2400],
            "",
        ]
    )
    return "\n".join(lines)


def build_draft_artifact(
    *,
    run_id: str,
    product_ctx: ProductContext,
    skill_meta: dict[str, Any],
    bot_entry: dict[str, Any],
    goal: str,
    action: str,
    mandatory_disclosures: list[str],
    written_exclusions: list[str],
    preflight: dict[str, Any],
) -> str:
    """Generate a grounded, compliant, drafts-only marketing artifact."""
    prod = product_ctx.product
    ctas = prod.get("ctas", [])
    primary_cta = ctas[0] if ctas else {"label": prod["name"], "url": prod["primary_url"]}

    lines: list[str] = [
        f"# Draft Marketing Deliverable — {prod['name']} via `{skill_meta['slug']}`",
        "",
        f"- **Run ID:** `{run_id}`",
        f"- **Specialist Bot:** `{bot_entry['bot_id']}` ({bot_entry['name']})",
        f"- **Product:** {prod['name']} (`{prod['slug']}`) — Owner: {prod['owner_entity']}",
        f"- **Action Mode:** `{action}` (Gate-D `send_executed: false`)",
        f"- **Campaign Goal:** {goal}",
        f"- **Primary CTA:** {primary_cta['label']} — {primary_cta['url']}",
        "",
        "## Core Positioning & Key Messages",
        f"{prod['positioning']}",
        "",
        f"{prod['value_proposition']}",
        "",
        "### Approved Proof Points",
    ]
    for claim in prod.get("approved_claims", []):
        lines.append(f"- {claim}")

    if product_ctx.vertical is not None:
        v = product_ctx.vertical
        pkgs = v["packages"]
        sr = v["sample_record"]
        lines.extend(
            [
                "",
                f"## Vertical Offer Matrix: {v['name']} (`{v['slug']}`)",
                f"- **Personal — {pkgs['personal']['name']}:** ${pkgs['personal']['price_usd']:,} Proposed USD ({pkgs['personal']['duration']})",
                f"- **Firm — {pkgs['firm']['name']}:** ${pkgs['firm']['price_usd']:,} Proposed USD ({pkgs['firm']['duration']})",
                f"- **Partner — {pkgs['partner']['name']}:** ${pkgs['partner']['price_usd']:,} Proposed USD ({pkgs['partner']['duration']})",
                f"- **Guarantee:** {v['guarantee']}",
                f"- **Credit Rollover:** {v['firm_to_partner_credit']['summary']}",
                f"- **Written Exclusion:** {v['written_exclusion']}",
                f"- **Sample Record ({sr['demonstration_label']}):** {sr['id']} — {sr['exception_caught']} -> {sr['resolved_state']}",
            ]
        )

    lines.extend(
        [
            "",
            "## Adapter Preflight Honesty Summary (`Skip != Pass`)",
            f"- **Backend:** `{preflight['backend']}` | **Overall Status:** `{preflight['overall_status']}`",
        ]
    )
    for pname, pinfo in preflight.get("primitives", {}).items():
        lines.append(f"- `{pname}`: **{pinfo['status']}** ({pinfo['mode']}) — {pinfo['detail']}")

    lines.extend(["", "## Written Exclusions"])
    for item in written_exclusions:
        lines.append(f"- {item}")

    lines.extend(["", "## Mandatory Disclosures"])
    for item in mandatory_disclosures:
        lines.append(f"- {item}")

    lines.extend(
        [
            "",
            "## Gate-D Review Notice",
            "Draft artifact only (`send_executed: false`). Nothing is sent, published, spent, or mutated until an authorized human reviewer approves this packet.",
            "",
        ]
    )
    return "\n".join(lines)

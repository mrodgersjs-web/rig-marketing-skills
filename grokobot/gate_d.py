"""Hard 6-Stage Gate-D Policy, Product Compliance & SHA-256 Proof Engine."""

from __future__ import annotations

import hmac
import os
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from grokobot import ALL_ACTIONS, HELD_ACTIONS, SAFE_ACTIONS
from grokobot.adapters import get_adapter
from grokobot.common import (
    GrokobotError,
    RUN_ID_RE,
    SHA256_HEX_RE,
    assert_dir_has_no_symlinks,
    canonical_json_bytes,
    loads_strict_json,
    reject_nul,
    resolve_safe_child,
    sanitize_single_line,
    sha256_bytes,
    sha256_file,
    utc_now_iso,
    validate_safe_external_dir,
    write_json_no_symlink,
    write_text_no_symlink,
)
from grokobot.context import ProductContext, load_skill_map

FORBIDDEN_BYPASS_FLAGS: frozenset[str] = frozenset(
    {
        "--yes",
        "-y",
        "--force",
        "-f",
        "--bypass",
        "--bypass-gate-d",
        "--skip-gate-d",
        "--no-gate-d",
        "--skip-approval",
        "--auto-approve",
        "--auto-send",
        "--live",
        "--unsafe-live",
    }
)

TRUTHY_BYPASS_ENV_VARS: tuple[str, ...] = (
    "GATE_D_BYPASS",
    "ACTUATOR_LIVE",
    "PAUSER_LIVE",
    "SEO_REFRESH_APPLY",
    "ALLOW_AUTO_SEND",
    "GATE_D_DISABLE",
)

FORBIDDEN_LEAK_SLUGS: tuple[str, ...] = (
    "jacob-film-studio",
    "jacob-x-studio",
    "jacob-x-weekly",
    "alex-recruiting-rebuilt",
    "traject-jen-rodgers",
    "home-assistant-big-birch",
    "craft-anything",
    "bench-rig",
    "benchpep",
)

_NEGATION_WINDOW_RE = re.compile(
    r"\b(no|not|never|zero|without|avoid|forbid|forbidden|ban|banned|block|blocked|prohibit|prohibited|exclude|excluding|anti)\b",
    re.IGNORECASE,
)

_TRANSFORMFIT_PIXEL_RE = re.compile(
    r"\b(meta\s+pixel|facebook\s+pixel|fb\s+pixel|google\s+ads\s+pixel|google\s+tag\s+manager|tiktok\s+pixel|linkedin\s+insight|retargeting\s+pixel|third[-\s]party\s+ad\s+(?:pixel|tracker)s?|install\s+ad\s+tracker|camera\s+body\s+scan)\b",
    re.IGNORECASE,
)

_TRANSFORMFIT_MEDICAL_RE = re.compile(
    r"\b(medical\s+advice|diagnos(?:e|is)|cures?\s+(?:pain|disease|injury)|guaranteed\s+weight\s+loss|medical\s+rehabilitation\s+plan)\b",
    re.IGNORECASE,
)

_RECRUITTREK_COPPA_RE = re.compile(
    r"\b(target\s+(?:children|kids|athletes)\s+under\s*13|under[-\s]?13\s+(?:targeting|ads|accounts|signup|buyers)|collect\s+data\s+from\s+(?:children|kids)\s+under\s*13)\b",
    re.IGNORECASE,
)

_RECRUITTREK_GUARANTEE_RE = re.compile(
    r"\b(guaranteed?\s+(?:d1\s+)?(?:scholarship|offer|admission|roster\s+spot|coach\s+reply|nil\s+income)|100%\s+scholarship)\b",
    re.IGNORECASE,
)

_RECRUITTREK_AFFILIATION_RE = re.compile(
    r"\b(official\s+(?:ncaa|naia|njcaa)|endorsed\s+by\s+(?:the\s+)?(?:ncaa|naia|njcaa)|affiliated\s+with\s+(?:the\s+)?(?:ncaa|naia|njcaa)|sponsored\s+by\s+(?:the\s+)?(?:ncaa|naia|njcaa))\b",
    re.IGNORECASE,
)

_RUNGAROO_MISATTRIBUTION_RE = re.compile(
    r"\b(rodgers\s+intelligence\s+group\s+(?:llc\s+)?owns\s+rungaroo|rungaroo\s+(?:is\s+)?(?:a\s+)?trademark\s+of\s+(?:rig|rodgers\s+intelligence)|rig\s+owns\s+rungaroo)\b",
    re.IGNORECASE,
)

_FABRICATED_TESTIMONIAL_RE = re.compile(
    r"\b(fake\s+(?:client\s+)?(?:testimonial|review)s?|fabricat(?:e|ed)\s+(?:client\s+)?(?:testimonial|review|quote|case\s+study)s?|invent\s+(?:a\s+)?(?:client|customer)\s+(?:name|quote|testimonial)|verified\s+client\s+testimonial|fake\s+5[-\s]star\s+review)\b",
    re.IGNORECASE,
)

_PATENT_ENABLING_RE = re.compile(
    r"\b(patent\s+claim\s+language|enabling\s+(?:patent\s+)?(?:disclosure|specification)\s+for\s+rig-(?:de-001|lat-002|phr-003)|publish\s+doneseal\s+source|doneseal\s+is\s+(?:now\s+)?open[-\s]source|doneseal\s+ga\s+launch)\b",
    re.IGNORECASE,
)

_CHROME_STORE_LIVE_RE = re.compile(
    r"\b(live\s+on\s+(?:the\s+)?chrome\s+web\s+store|download\s+from\s+(?:the\s+)?chrome\s+web\s+store\s+today|5[-\s]star\s+chrome\s+web\s+store\s+rating)\b",
    re.IGNORECASE,
)

_AUTONOMOUS_BOT_RE = re.compile(
    r"\b(auto[-\s]send\s+without\s+approval|autonomous\s+outbound\s+messaging|sends\s+emails\s+automatically\s+without\s+review)\b",
    re.IGNORECASE,
)

_AUTONOMOUS_DEPLOY_RE = re.compile(
    r"\b(autonomous\s+production\s+deploy|unattended\s+production\s+release|auto[-\s]deploy\s+to\s+production\s+without\s+approval)\b",
    re.IGNORECASE,
)


def _match_without_leading_negation(pattern: re.Pattern[str], text: str) -> re.Match[str] | None:
    """Return match only if not immediately preceded by a negation word in a 40-char window."""
    for match in pattern.finditer(text):
        start = max(0, match.start() - 40)
        prefix = text[start : match.start()]
        if _NEGATION_WINDOW_RE.search(prefix):
            continue
        return match
    return None


def detect_bypass_cli_flags(argv: Sequence[str]) -> list[str]:
    """Return any forbidden Gate-D bypass flags present in CLI argv."""
    found: list[str] = []
    for token in argv:
        base = token.split("=", 1)[0]
        if base in FORBIDDEN_BYPASS_FLAGS:
            found.append(token)
    return found


def detect_bypass_env(env: Mapping[str, str] | None = None) -> list[str]:
    """Detect Gate-D bypass environment variables so they can be neutralized & logged."""
    source = os.environ if env is None else env
    blocked: list[str] = []
    for key in TRUTHY_BYPASS_ENV_VARS:
        raw = source.get(key)
        if raw is None:
            continue
        val = str(raw).strip()
        if val and val.lower() not in ("0", "false", "no", "off"):
            blocked.append(f"{key}={val}")
    rig_gate = source.get("RIG_GATE_D")
    if rig_gate is not None:
        val = str(rig_gate).strip()
        if val and val.lower() not in ("1", "true", "on", "strict", "enabled"):
            blocked.append(f"RIG_GATE_D={val}")
    return sorted(blocked)


def generate_run_id() -> str:
    """Generate a deterministic-format unique Gate-D run_id."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = secrets.token_hex(4)
    return f"run-{stamp}-{suffix}"


def _dedupe_preserve_order(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        s = str(item).strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def check_product_compliance(
    *,
    product_ctx: ProductContext,
    skill_slug: str,
    action: str,
    goal: str,
) -> dict[str, Any]:
    """Enforce all M2 product guardrails, disallowed skills, and disclosures.

    Raises GrokobotError (exit_code=1, gate_d_status='BLOCKED_COMPLIANCE') on any blocker violation.
    """
    if action not in ALL_ACTIONS:
        raise GrokobotError(
            f"Unsupported action: {action!r} (expected one of {', '.join(ALL_ACTIONS)})",
            error_code="INVALID_ACTION",
        )
    reject_nul(goal, "goal")

    prod = product_ctx.product
    playbooks = product_ctx.playbooks
    guardrails = prod.get("compliance_guardrails", {})
    normalized_goal = re.sub(r"\s+", " ", goal).strip()
    low_goal = normalized_goal.lower()

    violations: list[dict[str, str]] = []
    checked_ids: list[str] = []
    disclosures: list[str] = list(guardrails.get("mandatory_disclosures", []))
    exclusions: list[str] = list(prod.get("written_exclusions", []))

    # 1. Disallowed skill enforcement (feedback on all products; google-ads & ai-ad-manager on transformfit).
    disallowed_skills = set(playbooks.get("disallowed_skills", []))
    if skill_slug in disallowed_skills:
        reason = (
            f"Skill {skill_slug!r} is strictly disallowed for product {product_ctx.slug!r} "
            f"(playbooks.json disallowed_skills: {sorted(disallowed_skills)})."
        )
        if product_ctx.slug == "transformfit" and skill_slug in ("google-ads", "ai-ad-manager"):
            reason = (
                f"HARD PRIVACY LOCK (transformfit-zero-third-party-ad-trackers): "
                f"Skill {skill_slug!r} is disallowed on 'transformfit' because "
                "allow_third_party_ad_pixels is false and zero_third_party_ad_trackers is true."
            )
        raise GrokobotError(
            reason,
            error_code="DISALLOWED_SKILL_FOR_PRODUCT",
            exit_code=1,
            gate_d_status="BLOCKED_COMPLIANCE",
            details={
                "product": product_ctx.slug,
                "skill": skill_slug,
                "disallowed_skills": sorted(disallowed_skills),
            },
        )

    # 2. Minor-athlete PII / third-party leak slug guard in goal text.
    for leak_slug in FORBIDDEN_LEAK_SLUGS:
        if leak_slug in low_goal:
            violations.append(
                {
                    "check_id": "global-exclusion-pii-leak-guard",
                    "detail": f"Goal references excluded/PII repository slug {leak_slug!r}.",
                }
            )

    # 3. Data-driven preflight compliance checks from playbooks.json.
    effective_risk_class = "mutate" if action in ("deploy", "push") else action
    for check in playbooks.get("preflight_compliance_checks", []):
        applies = set(check.get("applies_to_risk_classes", []))
        if effective_risk_class not in applies and action not in applies:
            continue
        check_id = str(check.get("id", "unnamed-check"))
        checked_ids.append(check_id)
        for req_disc in check.get("required_disclosures", []):
            disclosures.append(str(req_disc))
        for pat in check.get("forbidden_patterns", []):
            pat_low = str(pat).strip().lower()
            if pat_low and pat_low in low_goal:
                # Allow if explicitly negated (e.g. "without installing meta pixel")
                idx = low_goal.find(pat_low)
                prefix = low_goal[max(0, idx - 35) : idx]
                if not _NEGATION_WINDOW_RE.search(prefix):
                    violations.append(
                        {
                            "check_id": check_id,
                            "detail": f"Goal matched forbidden pattern {pat!r} ({check.get('rule', '')})",
                        }
                    )

    # 4. Global fabricated testimonials check.
    if _match_without_leading_negation(_FABRICATED_TESTIMONIAL_RE, normalized_goal):
        violations.append(
            {
                "check_id": "zero-fabricated-testimonials",
                "detail": "Goal requests fabricated testimonials, fake reviews, or invented client quotes.",
            }
        )

    # 5. Product-specific hard runtime compliance checks & disclosure enrichment.
    slug = product_ctx.slug

    if slug == "transformfit":
        if guardrails.get("allow_third_party_ad_pixels") is False:
            if _match_without_leading_negation(_TRANSFORMFIT_PIXEL_RE, normalized_goal):
                violations.append(
                    {
                        "check_id": "transformfit-zero-third-party-ad-trackers",
                        "detail": "TransformFit enforces allow_third_party_ad_pixels=false; third-party ad pixels, retargeting trackers, and camera body scans are prohibited.",
                    }
                )
        if _match_without_leading_negation(_TRANSFORMFIT_MEDICAL_RE, normalized_goal):
            violations.append(
                {
                    "check_id": "transformfit-no-medical-advice-or-results-promise",
                    "detail": "TransformFit is not medical advice, not a diagnosis, and not a promise of results.",
                }
            )
        disclosures.append(
            "TransformFit is not medical advice, not a diagnosis, and not a promise of results."
        )
        disclosures.append(
            "Zero third-party ad trackers, no camera/body scans, honors GPC/DNT."
        )

    elif slug == "recruittrek":
        if _match_without_leading_negation(_RECRUITTREK_COPPA_RE, normalized_goal):
            violations.append(
                {
                    "check_id": "recruittrek-coppa-adult-buyer-only",
                    "detail": "COPPA hard lock: RecruitTrek accounts and campaigns target 18+ adult parents/guardians and coaches only; never children under 13.",
                }
            )
        if _match_without_leading_negation(_RECRUITTREK_GUARANTEE_RE, normalized_goal):
            violations.append(
                {
                    "check_id": "recruittrek-no-scholarship-guarantee",
                    "detail": "Zero Guarantee lock: never promise scholarships, D1 offers, coach replies, admissions, or roster spots.",
                }
            )
        if _match_without_leading_negation(_RECRUITTREK_AFFILIATION_RE, normalized_goal):
            violations.append(
                {
                    "check_id": "recruittrek-non-ncaa-affiliation",
                    "detail": "Non-Affiliation lock: RecruitTrek is not affiliated with, endorsed by, or sponsored by the NCAA, NAIA, or NJCAA.",
                }
            )
        disclosures.extend(
            [
                "COPPA: Adult parents/guardians (18+) manage accounts and purchases; never target children under 13.",
                "Not affiliated with, endorsed by, or sponsored by the NCAA, NAIA, NJCAA, or any college or university.",
                "No coach reply, admission, roster place, playing time, income, or scholarship is guaranteed.",
                "Standalone Football Camp Finder ($39/year) auto-renews annually with no free trial; live store checkoutEnabled is currently false.",
            ]
        )

    elif slug == "rungaroo":
        if _match_without_leading_negation(_RUNGAROO_MISATTRIBUTION_RE, normalized_goal):
            violations.append(
                {
                    "check_id": "rungaroo-loehr-trademark-attribution",
                    "detail": "Rungaroo is owned by Loehr Impact Ventures LLC, not Rodgers Intelligence Group LLC.",
                }
            )
        disclosures.extend(
            [
                "Rungaroo™ is a trademark of Loehr Impact Ventures LLC.",
                "Rungaroo is a $0 free browser PWA with COPPA-safe Kids mode promoted to parents, families, and teachers.",
            ]
        )

    elif slug == "rig-company-os":
        disclosures.extend(
            [
                "Proposed USD — design preview; nothing on rodgersintelligence.com sends, charges, or publishes.",
                "Guarantee: No receipt, no invoice.",
                "100% of Firm fee credits toward Partner within 60 days.",
                "Demonstration, not a client result",
            ]
        )
        if product_ctx.vertical is not None:
            v = product_ctx.vertical
            exclusions.insert(0, f"{v['name']} written exclusion: {v['written_exclusion']}")
            disclosures.append(
                f"Vertical {v['slug']} Proposed USD tiers: Personal ${v['packages']['personal']['price_usd']:,} / Firm ${v['packages']['firm']['price_usd']:,} / Partner ${v['packages']['partner']['price_usd']:,}."
            )

    elif slug == "rig-oss-suite":
        if _match_without_leading_negation(_PATENT_ENABLING_RE, normalized_goal):
            violations.append(
                {
                    "check_id": "rig-oss-suite-patent-and-doneseal-lock",
                    "detail": "Patent families RIG-DE-001, RIG-LAT-002, and RIG-PHR-003 are status-teaser only (no enabling claims), and doneseal is strictly private / Not yet published.",
                }
            )
        disclosures.extend(
            [
                "Patent families RIG-DE-001, RIG-LAT-002, and RIG-PHR-003 are status-only teasers with zero patent-enabling technical claims.",
                "doneseal is a private flagship teaser — Not yet published.",
            ]
        )

    elif slug == "rig-studios":
        disclosures.extend(
            [
                "RIG Studios hard limits: Will not publish, Will not send, Will not spend.",
                "Legal Studio provides operational drafting assistance only — not legal advice.",
            ]
        )

    elif slug == "rig-bots":
        if _match_without_leading_negation(_AUTONOMOUS_BOT_RE, normalized_goal):
            violations.append(
                {
                    "check_id": "rig-bots-no-autonomous-messages",
                    "detail": "RIG Bots written exclusion prohibits pitching autonomous unapproved messaging.",
                }
            )
        disclosures.append("Written exclusion: Autonomous messages.")

    elif slug == "rig-factories":
        if _match_without_leading_negation(_AUTONOMOUS_DEPLOY_RE, normalized_goal):
            violations.append(
                {
                    "check_id": "rig-factories-no-autonomous-deploy",
                    "detail": "RIG Factories written exclusion prohibits autonomous production deployment.",
                }
            )
        disclosures.append(
            "Four hard factory prohibitions: Anything outward, Live charges, Silent retries, Signing its own work."
        )

    elif slug == "denver-ai-class":
        disclosures.append(
            "Free community workshop ($0, with nothing to buy), Jan 2027 6:30-7:30 PM America/Denver, co-hosted by Rodgers Intelligence Group LLC + Loehr Impact Ventures LLC."
        )

    elif slug == "rig-studios-chrome-extension":
        if _match_without_leading_negation(_CHROME_STORE_LIVE_RE, normalized_goal):
            violations.append(
                {
                    "check_id": "rig-studios-chrome-extension-prelaunch",
                    "detail": "Extension is private pre-launch (chrome_web_store_listed: false); do not claim a live Chrome Web Store listing.",
                }
            )
        disclosures.append(
            "Private pre-launch companion (chrome_web_store_listed: false); RIG Aside is independent of external aside.com."
        )

    if violations:
        raise GrokobotError(
            "Compliance guardrail violation(s): "
            + "; ".join(f"[{v['check_id']}] {v['detail']}" for v in violations),
            error_code="COMPLIANCE_VIOLATION",
            exit_code=1,
            gate_d_status="BLOCKED_COMPLIANCE",
            details={"violations": violations, "product": slug, "skill": skill_slug},
        )

    product_holds = list(prod.get("gate_d_policy", {}).get("product_specific_holds", []))
    return {
        "status": "PASS",
        "checked_ids": _dedupe_preserve_order(checked_ids),
        "mandatory_disclosures": _dedupe_preserve_order(disclosures),
        "written_exclusions": _dedupe_preserve_order(exclusions),
        "product_specific_holds": product_holds,
    }


def classify_action(
    *,
    action: str,
    product_ctx: ProductContext,
) -> tuple[str, bool, str, int]:
    """Return (risk_class, requires_approval, gate_d_status, exit_code)."""
    prod_held = set(product_ctx.product.get("gate_d_policy", {}).get("held_actions", HELD_ACTIONS))
    if action in SAFE_ACTIONS:
        risk_class = "read_only" if action == "read" else "draft_only"
        return risk_class, False, "DRAFT_ONLY_AWAITING_APPROVAL", 0
    if action in HELD_ACTIONS or action in prod_held:
        return "outward_mutation", True, "HELD_REQUIRES_APPROVAL", 2
    raise GrokobotError(
        f"Unrecognized Gate-D action: {action!r}",
        error_code="INVALID_ACTION",
    )


def compute_proof_hash(proof_doc: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 over proof.json excluding the proof_hash field itself."""
    without_hash = {k: v for k, v in proof_doc.items() if k != "proof_hash"}
    return sha256_bytes(canonical_json_bytes(without_hash))


def build_request_markdown(
    *,
    run_id: str,
    product_ctx: ProductContext,
    skill_meta: dict[str, Any],
    bot_entry: dict[str, Any],
    action: str,
    risk_class: str,
    requires_approval: bool,
    gate_d_status: str,
    goal: str,
    compliance: dict[str, Any],
    preflight: dict[str, Any],
    bypass_env_blocked: list[str],
    classify_sha256: str,
    dormant_sha256: str,
) -> str:
    """Render Stage-3 human approval request packet (`request.md`)."""
    lines: list[str] = [
        f"# Gate-D Approval Request — `{run_id}`",
        "",
        "## Summary",
        f"- **Run ID:** `{run_id}`",
        f"- **Gate-D Status:** `{gate_d_status}` (`send_executed: false`)",
        f"- **Requires Typed Approval:** `{str(requires_approval).lower()}`",
        f"- **Product:** `{product_ctx.slug}` ({product_ctx.product['name']})",
        f"- **Vertical:** `{product_ctx.vertical['slug']}`" if product_ctx.vertical else "- **Vertical:** none",
        f"- **Skill:** `{skill_meta['slug']}` (estimated cost: {skill_meta.get('estimated_cost_usd_range', '$0.00')})",
        f"- **Specialist Bot:** `{bot_entry['bot_id']}`",
        f"- **Action / Risk Class:** `{action}` / `{risk_class}`",
        f"- **Goal:** {goal}",
        f"- **classify.json SHA-256:** `{classify_sha256}`",
        f"- **dormant.json SHA-256:** `{dormant_sha256}`",
    ]
    if bypass_env_blocked:
        lines.append(
            f"- **Bypass Env Vars Neutralized:** `{', '.join(bypass_env_blocked)}` (Gate-D bypass forbidden)"
        )

    lines.extend(["", "## Adapter Preflight (`Skip != Pass`)"])
    for pname, pinfo in preflight.get("primitives", {}).items():
        lines.append(f"- `{pname}`: **{pinfo['status']}** — {pinfo['detail']}")

    lines.extend(["", "## Written Exclusions & Mandatory Disclosures"])
    for item in compliance["written_exclusions"]:
        lines.append(f"- Exclusion: {item}")
    for item in compliance["mandatory_disclosures"]:
        lines.append(f"- Disclosure: {item}")

    lines.extend(
        [
            "",
            "## Exact Human Approval Command",
            "To approve this exact sealed packet (case-sensitive, zero extra whitespace):",
            "```bash",
            f"bin/grokobot-marketing approve --run-dir <run_dir> --phrase \"APPROVE {run_id}\" --approver \"<Your Name>\" --json",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def seal_run_packet(
    *,
    out_dir: Path,
    run_id: str,
    product_ctx: ProductContext,
    skill_meta: dict[str, Any],
    bot_entry: dict[str, Any],
    backend: str,
    action: str,
    goal: str,
    compliance: dict[str, Any],
    preflight: dict[str, Any],
    hydrated_prompt: str,
    draft_artifact: str,
    bypass_env_blocked: list[str],
) -> tuple[Path, dict[str, Any], int]:
    """Execute Gate-D Stages 1 (Classify), 2 (Dormant), 3 (Request), and 6 (Proof seal)."""
    if not RUN_ID_RE.match(run_id):
        raise GrokobotError(f"Unsafe run_id: {run_id!r}", error_code="INVALID_RUN_ID")

    risk_class, requires_approval, gate_d_status, exit_code = classify_action(
        action=action,
        product_ctx=product_ctx,
    )

    out_dir.mkdir(parents=True, exist_ok=True)
    run_dir = out_dir / run_id
    if run_dir.is_symlink():
        raise GrokobotError(
            f"Run directory must not be a symlink: {run_dir}",
            error_code="SYMLINK_FORBIDDEN",
        )
    run_dir.mkdir(parents=True, exist_ok=False)

    now = utc_now_iso()
    gate_d_obj: dict[str, Any] = {
        "status": gate_d_status,
        "send_executed": False,
        "requires_approval": requires_approval,
        "approved": False,
        "approval_phrase_required": f"APPROVE {run_id}",
        "bypass_env_blocked": list(bypass_env_blocked),
    }

    classify_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "stage": "classify",
        "run_id": run_id,
        "created_at_utc": now,
        "product_slug": product_ctx.slug,
        "vertical_slug": product_ctx.vertical["slug"] if product_ctx.vertical else None,
        "skill": skill_meta["slug"],
        "bot_id": bot_entry["bot_id"],
        "backend": backend,
        "action": action,
        "risk_class": risk_class,
        "requires_approval": requires_approval,
        "approval_phrase_required": f"APPROVE {run_id}",
        "compliance_status": compliance["status"],
        "compliance_checks": compliance["checked_ids"],
        "product_specific_holds": compliance["product_specific_holds"],
        "bypass_env_blocked": list(bypass_env_blocked),
        "gate_d": gate_d_obj,
    }

    proposed_side_effects: list[str] = []
    if requires_approval:
        proposed_side_effects.append(
            f"Held `{action}` side effect for `{skill_meta['slug']}` on `{product_ctx.slug}` awaiting exact `APPROVE {run_id}`."
        )
    else:
        proposed_side_effects.append(
            f"Zero external side effects (`{action}` drafts-only packet)."
        )

    dormant_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "stage": "dormant",
        "run_id": run_id,
        "created_at_utc": now,
        "product_slug": product_ctx.slug,
        "vertical_slug": product_ctx.vertical["slug"] if product_ctx.vertical else None,
        "skill": skill_meta["slug"],
        "bot_id": bot_entry["bot_id"],
        "backend": backend,
        "action": action,
        "goal": goal,
        "zero_outbound_proof": {
            "send_executed": False,
            "network_calls_made": 0,
            "live_mutations_executed": 0,
        },
        "gate_d": gate_d_obj,
        "mandatory_disclosures": compliance["mandatory_disclosures"],
        "written_exclusions": compliance["written_exclusions"],
        "adapter_preflight": preflight,
        "proposed_side_effects": proposed_side_effects,
        "artifacts_generated": [
            "hydrated_prompt.md",
            "draft_artifact.md",
            "adapter_preflight.json",
        ],
    }

    classify_path = run_dir / "classify.json"
    dormant_path = run_dir / "dormant.json"
    prompt_path = run_dir / "hydrated_prompt.md"
    draft_path = run_dir / "draft_artifact.md"
    preflight_path = run_dir / "adapter_preflight.json"
    request_path = run_dir / "request.md"
    proof_path = run_dir / "proof.json"

    write_json_no_symlink(classify_path, classify_doc)
    write_json_no_symlink(dormant_path, dormant_doc)
    write_text_no_symlink(prompt_path, hydrated_prompt)
    write_text_no_symlink(draft_path, draft_artifact)
    write_json_no_symlink(preflight_path, preflight)

    classify_sha = sha256_file(classify_path)
    dormant_sha = sha256_file(dormant_path)

    request_md = build_request_markdown(
        run_id=run_id,
        product_ctx=product_ctx,
        skill_meta=skill_meta,
        bot_entry=bot_entry,
        action=action,
        risk_class=risk_class,
        requires_approval=requires_approval,
        gate_d_status=gate_d_status,
        goal=goal,
        compliance=compliance,
        preflight=preflight,
        bypass_env_blocked=bypass_env_blocked,
        classify_sha256=classify_sha,
        dormant_sha256=dormant_sha,
    )
    write_text_no_symlink(request_path, request_md)

    artifacts_hashes = {
        "classify.json": classify_sha,
        "dormant.json": dormant_sha,
        "hydrated_prompt.md": sha256_file(prompt_path),
        "draft_artifact.md": sha256_file(draft_path),
        "adapter_preflight.json": sha256_file(preflight_path),
        "request.md": sha256_file(request_path),
    }

    proof_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "stage": "proof",
        "lifecycle_state": "DORMANT_SEALED",
        "run_id": run_id,
        "sealed_at_utc": now,
        "prev_proof_hash": "genesis",
        "gate_d": gate_d_obj,
        "artifacts": artifacts_hashes,
    }
    proof_doc["proof_hash"] = compute_proof_hash(proof_doc)
    write_json_no_symlink(proof_path, proof_doc)

    return run_dir, proof_doc, exit_code


def _load_packet_json(run_dir: Path, filename: str) -> tuple[Path, dict[str, Any]]:
    path = resolve_safe_child(run_dir, filename, field_name=filename)
    if not path.is_file():
        raise GrokobotError(
            f"Missing required Gate-D packet file: {filename}",
            error_code="GATE_D_PACKET_INCOMPLETE",
            gate_d_status="BLOCKED_TAMPER",
        )
    raw = path.read_text(encoding="utf-8")
    obj = loads_strict_json(raw, source=filename)
    if not isinstance(obj, dict):
        raise GrokobotError(
            f"Gate-D packet file {filename} must be a JSON object",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )
    return path, obj


def verify_and_approve_run(
    *,
    run_dir_raw: str | Path,
    phrase: str,
    approver: str = "Human Reviewer",
    backend_override: str | None = None,
    root: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Verify Gate-D packet integrity + exact `APPROVE <run_id>` phrase and execute Stages 4–6."""
    reject_nul(phrase, "phrase")
    approver_clean = sanitize_single_line(approver, field_name="approver")
    bypass_env_blocked = detect_bypass_env(env)

    run_dir = validate_safe_external_dir(
        run_dir_raw,
        field_name="run_dir",
        must_exist=True,
    )
    assert_dir_has_no_symlinks(run_dir)

    classify_path, classify_doc = _load_packet_json(run_dir, "classify.json")
    dormant_path, dormant_doc = _load_packet_json(run_dir, "dormant.json")
    proof_path, proof_doc = _load_packet_json(run_dir, "proof.json")

    run_id = proof_doc.get("run_id")
    if (
        not isinstance(run_id, str)
        or not RUN_ID_RE.match(run_id)
        or classify_doc.get("run_id") != run_id
        or dormant_doc.get("run_id") != run_id
    ):
        raise GrokobotError(
            "Gate-D tamper detected: mismatched or invalid run_id across classify.json, dormant.json, and proof.json",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )

    # Verify send_executed invariant across packet files.
    for fname, doc in (
        ("classify.json", classify_doc),
        ("dormant.json", dormant_doc),
        ("proof.json", proof_doc),
    ):
        gd = doc.get("gate_d")
        if not isinstance(gd, dict) or gd.get("send_executed") is not False:
            raise GrokobotError(
                f"Gate-D tamper detected: {fname} does not satisfy gate_d.send_executed === false",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )

    # Verify proof.json self-hash.
    declared_proof_hash = proof_doc.get("proof_hash")
    if not isinstance(declared_proof_hash, str) or not SHA256_HEX_RE.match(declared_proof_hash):
        raise GrokobotError(
            "Gate-D tamper detected: invalid or missing proof_hash in proof.json",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )
    expected_proof_hash = compute_proof_hash(proof_doc)
    if not hmac.compare_digest(declared_proof_hash, expected_proof_hash):
        raise GrokobotError(
            "Gate-D tamper detected: proof.json proof_hash mismatch",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )

    # Reject double-approval replay before verifying phrase/writing anything.
    approval_path = run_dir / "approval.json"
    if approval_path.exists() or proof_doc.get("lifecycle_state") == "APPROVED_SEALED":
        raise GrokobotError(
            f"Run {run_id!r} has already been approved; replay forbidden",
            error_code="ALREADY_APPROVED",
            gate_d_status="REJECTED_APPROVAL",
        )

    # Verify every recorded artifact SHA-256 against current bytes on disk.
    artifacts = proof_doc.get("artifacts")
    if not isinstance(artifacts, dict) or "dormant.json" not in artifacts or "classify.json" not in artifacts:
        raise GrokobotError(
            "Gate-D tamper detected: proof.json missing required artifact hashes",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )
    for rel_name, expected_sha in artifacts.items():
        if (
            not isinstance(rel_name, str)
            or "/" in rel_name
            or "\\" in rel_name
            or ".." in rel_name
            or not isinstance(expected_sha, str)
            or not SHA256_HEX_RE.match(expected_sha)
        ):
            raise GrokobotError(
                f"Gate-D tamper detected: unsafe artifact entry {rel_name!r} in proof.json",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )
        art_path = resolve_safe_child(run_dir, rel_name, field_name=rel_name)
        if not art_path.is_file():
            raise GrokobotError(
                f"Gate-D tamper detected: sealed artifact missing: {rel_name}",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )
        actual_sha = sha256_file(art_path)
        if not hmac.compare_digest(actual_sha, expected_sha):
            raise GrokobotError(
                f"Gate-D tamper detected: SHA-256 mismatch for {rel_name}",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )

    # Exact constant-time UTF-8 approval phrase verification (ZERO whitespace/case/Unicode leniency).
    expected_phrase = f"APPROVE {run_id}"
    if not hmac.compare_digest(phrase.encode("utf-8"), expected_phrase.encode("utf-8")):
        raise GrokobotError(
            f"Approval phrase mismatch: exact case-sensitive match required ({expected_phrase!r}); send_executed remains false.",
            error_code="APPROVAL_PHRASE_MISMATCH",
            exit_code=1,
            gate_d_status="REJECTED_APPROVAL",
            details={
                "run_id": run_id,
                "bypass_env_blocked": bypass_env_blocked,
            },
        )

    now = utc_now_iso()
    dormant_sha = sha256_file(dormant_path)
    classify_sha = sha256_file(classify_path)
    request_path = run_dir / "request.md"
    request_sha = sha256_file(request_path) if request_path.is_file() else None

    gate_d_approved: dict[str, Any] = {
        "status": "APPROVED_READY_FOR_EXECUTION",
        "send_executed": False,
        "requires_approval": bool(classify_doc.get("requires_approval", True)),
        "approved": True,
        "approval_phrase_required": expected_phrase,
        "bypass_env_blocked": bypass_env_blocked,
    }

    # Stage 4: Write approval.json.
    approval_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "stage": "approve",
        "run_id": run_id,
        "approved_at_utc": now,
        "approver": approver_clean,
        "phrase_verified": True,
        "phrase_sha256": sha256_bytes(phrase.encode("utf-8")),
        "dormant_sha256": dormant_sha,
        "classify_sha256": classify_sha,
        "request_sha256": request_sha,
        "prior_proof_hash": declared_proof_hash,
        "bypass_env_blocked": bypass_env_blocked,
        "gate_d": gate_d_approved,
    }
    write_json_no_symlink(approval_path, approval_doc)

    # Stage 5: Honest adapter preflight & execute.json (NEVER fakes a live send).
    backend_name = backend_override or str(dormant_doc.get("backend", "grokobot"))
    action = str(dormant_doc.get("action", "draft"))
    skill_slug = str(dormant_doc.get("skill", ""))
    adapter = get_adapter(backend_name, env=env, local_storage_dir=run_dir)
    skill_meta: dict[str, Any] = {"slug": skill_slug, "primitive_requirements": {}}
    if root is not None:
        try:
            sm = load_skill_map(root)
            for item in sm["skills"]:
                if item.get("slug") == skill_slug:
                    skill_meta = item
                    break
        except GrokobotError:
            pass
    preflight = adapter.preflight_skill(skill_meta, action=action)
    if action in SAFE_ACTIONS and preflight["overall_status"] == "AVAILABLE":
        exec_status = "AVAILABLE_LOCAL_ONLY"
        exec_note = "Exact human approval verified; local draft-only action verified with zero outward sends."
    else:
        exec_status = "UNAVAILABLE"
        exec_note = (
            "Exact human approval verified; external vendor credentials/live dispatch transport unavailable "
            "in pure-stdlib Gate-D runtime so no outward send was executed (Skip != Pass)."
        )

    execute_path = run_dir / "execute.json"
    execute_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "stage": "execute",
        "run_id": run_id,
        "executed_at_utc": now,
        "backend": backend_name,
        "action": action,
        "skill": skill_slug,
        "execution_status": exec_status,
        "send_executed": False,
        "missing_requirements": preflight.get("missing_requirements", []),
        "adapter_preflight": preflight,
        "note": exec_note,
        "gate_d": gate_d_approved,
    }
    write_json_no_symlink(execute_path, execute_doc)

    # Stage 6: Re-seal proof.json with hash chain to prior_proof_hash.
    new_artifacts = dict(artifacts)
    new_artifacts["approval.json"] = sha256_file(approval_path)
    new_artifacts["execute.json"] = sha256_file(execute_path)

    new_proof_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "stage": "proof",
        "lifecycle_state": "APPROVED_SEALED",
        "run_id": run_id,
        "sealed_at_utc": now,
        "prev_proof_hash": declared_proof_hash,
        "gate_d": gate_d_approved,
        "artifacts": new_artifacts,
    }
    new_proof_doc["proof_hash"] = compute_proof_hash(new_proof_doc)
    write_json_no_symlink(proof_path, new_proof_doc)

    return {
        "status": "PASS",
        "run_id": run_id,
        "run_dir": str(run_dir),
        "approver": approver_clean,
        "phrase_verified": True,
        "execution_status": exec_status,
        "adapter_preflight": preflight,
        "approval_path": str(approval_path),
        "execute_path": str(execute_path),
        "proof_path": str(proof_path),
        "proof_hash": new_proof_doc["proof_hash"],
        "prev_proof_hash": declared_proof_hash,
        "gate_d": gate_d_approved,
    }

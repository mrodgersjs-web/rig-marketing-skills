# Product Brief — RIG Grokobot Marketing Skills (`rig-marketing-skills`)

## Document Control

- **Project:** `rig-marketing-skills` (RIG Grokobot Marketing Skills)
- **BMAD Phase:** Phase 1 — Analysis (BMAD Estate v6.0)
- **Organization:** Rodgers Intelligence Group LLC (RIG)
- **Upstream Source:** `https://github.com/graphed-inc/marketing-skills` (MIT, commit `5923de4242eae788e0da068e6917368080247cae`)
- **Target Fork Repository:** `mrodgersjs-web/rig-marketing-skills`
- **Collision Guard:** NEVER target `mrodgersjs-web/marketing-skills` (existing public fork of `kostja94/marketing-skills`)
- **Gate-D Policy:** `strict` (`drafts-only`, `send_executed: false`, "Nothing sent until approved")

---

## Executive Mission & Problem Statement

Rodgers Intelligence Group LLC requires a production-grade, Gate-D governed fork of `graphed-inc/marketing-skills` that enables **Grokobots** to execute marketing workflows across **every product and offering RIG sells** and deploys cleanly into all four active agent harnesses: **Antigravity**, **Aside**, **Cloud Room (AgentsRoom & Claude Code)**, and **Codex**.

Upstream `graphed-inc/marketing-skills` ships 24 high-value marketing skills plus a `scaffold/` (`base@0.2.0`) and `plugins/` layer, but has four critical gaps for RIG operations:

1. **Vendor Lock-In:** Most upstream skills invoke the proprietary `graphed` CLI/SDK (`tools`, `llm`, `connections`, `warehouse`, `storage`, `runtime`) without a native Grokobot execution backend or honest `UNAVAILABLE`/`SKIP` degradation.
2. **Missing RIG Commercial Context & Compliance Locks:** Upstream has no knowledge of RIG's **14 products & offerings**, **16 industry verticals / 48 proposed USD packages**, or strict product compliance rules (TransformFit zero third-party ad trackers, RecruitTrek COPPA/non-NCAA/no-guarantee, Rungaroo Loehr Impact Ventures attribution, zero fabricated testimonials, written exclusions).
3. **No Gate-D / BMAD / Ralph Governance:** Upstream lacks hard Gate-D drafts-only enforcement (`send_executed: false`, exact typed `APPROVE <run_id>`), BMAD Estate traceability, and Ralph Loop Pro cryptographic hash-chained execution verification.
4. **Incomplete Multi-Harness Portability:** Upstream omits Antigravity (`.antigravity-plugin/plugin.json`), Aside (strictly symlink-free hard-copy installation), AgentsRoom integration, and Linux portability fallbacks for macOS-only `sips` scripts.

---

## Strategic Goals (`GOAL-01` – `GOAL-08`)

| Goal ID | Strategic Objective | Success Signal |
|---|---|---|
| `GOAL-01` | Clean MIT fork of `graphed-inc/marketing-skills` (`5923de4242eae788e0da068e6917368080247cae`) into `mrodgersjs-web/rig-marketing-skills`, preserving all 24 upstream skills, `scaffold/` (`base@0.2.0`), and `plugins/`, while strictly avoiding collision with `mrodgersjs-web/marketing-skills` (`kostja94/marketing-skills`). | Dual-copyright `LICENSE` + `NOTICE.md`; remotes `upstream` & `origin` verified; zero upstream regressions. |
| `GOAL-02` | Grokobot-native marketing execution layer (`grokobot/`, `bin/grokobot-marketing`, `skills/grokobot-marketing/`) supporting all 25 skills via a dual-mode 6-primitive adapter (`backend=grokobot` default; `backend=graphed` passthrough) and 7 specialist marketing Grokobots. | CLI lists all 14 products, 25 skills, 7 bots; routes goals and hydrates product-aware skill runs. |
| `GOAL-03` | Authoritative, compliance-locked catalog covering all **14 RIG products & offerings** and all **16 industry verticals / 48 proposed USD packages**, plus an explicit exclusions guard. | `scripts/validate_products.py --json` passes with 14 products, 16 verticals, 48 packages, and zero compliance violations. |
| `GOAL-04` | Hard **Gate-D drafts-only governance** across every marketing run, Ralph layer, and publish workflow: `send_executed: false`, `DRAFT_ONLY_AWAITING_APPROVAL`, exact typed `APPROVE <run_id>`, zero `--yes`/`--force`/env bypasses, and honest `UNAVAILABLE`/`SKIP` (`Skip != Pass`). | Outward actions hold with exit `2`; forged/padded approvals rejected; SHA-256 `proof.json` receipts verified. |
| `GOAL-05` | Deterministic **BMAD Estate** and **Ralph Loop Pro** verification layers (`_bmad/`, `_bmad-output/`, `ralph/`, `PATH_CONTRACT.json`, `scripts/verify_bmad.py`, `scripts/verify_order.py`, `scripts/ralph_loop.py`). | `verify_bmad.py`, `verify_order.py`, and `ralph_loop.py --verify` all exit `0` with `PASS` and catch every planted tamper. |
| `GOAL-06` | Native multi-harness packaging and idempotent installer (`bin/install-harnesses.sh`) for all **4 target harnesses**: **Antigravity**, **Aside** (strictly hard-copy, zero symlinks), **Cloud Room (Claude Code & AgentsRoom)**, and **Codex**. | `--dry-run`, `--apply`, `--verify`, and `--uninstall` pass cleanly across all targets with SHA-256 install ledgers. |
| `GOAL-07` | Cross-platform Linux portability (macOS `sips` fallbacks), pure Python 3.12 stdlib tooling (zero PyYAML/pytest dependencies), concise root contracts (`AGENTS.md < 60` lines, 1-line `CLAUDE.md`/`GEMINI.md`), and offline-safe `rig.pack.v1` checks. | `validate_registry.py --json` passes; all validators and `unittest` suites run cleanly under `PYTHONDONTWRITEBYTECODE=1`. |
| `GOAL-08` | Independent opaque-box E2E verification (Tiers 1–4 in `/home/antigravity/e2e-tests/`) and Tier-5 white-box adversarial hardening until zero security or edge-case gaps remain. | 100% E2E Tiers 1–4 pass followed by zero-gap Tier-5 adversarial sign-off. |

---

## Canonical Commercial Scope

### 14 Canonical RIG Products & Offerings

1. **Flagship B2B Platforms (4):**
   - `rig-company-os` — 30-Day One-Record Pilot across all **16 industry verticals** and **48 proposed USD packages** (Personal, Firm, Partner) with written exclusions.
   - `rig-bots` — 24 canonical RIG operational and marketing bots.
   - `rig-factories` — 5-station Software Factory V2 delivery system.
   - `rig-studios` — 21 specialized studios organized across 5 studio groups.
2. **RIG Services & Local Funnels (5):**
   - `strategy-with-mike` — Executive AI & GTM strategy engagements.
   - `rig-web-design` — Website Inquiries + Web Design / Site Transform funnel.
   - `rig-career-services` — Career launch and job-search positioning services.
   - `rig-local-developers` — Local engineering and technical implementation services.
   - `denver-ai-class` — Four Jan 2027 Denver AI workshop sessions with Loehr Impact Ventures.
3. **Standalone Consumer & Vertical Products (3):**
   - `transformfit` — Coach James fitness platform (4 voices, 20 programs, strict **zero third-party ad trackers** privacy lock).
   - `recruittrek` — Youth/high-school athletic recruiting platform (8 sports + Flag Football + bundles + Camp Finder; `checkoutEnabled: false`; strict **COPPA / non-NCAA / no-guarantee** compliance lock).
   - `rungaroo` — Free word-ladder PWA with mandatory **Loehr Impact Ventures LLC** trademark attribution.
4. **Companion Extension & MIT OSS Authority Suite (2):**
   - `rig-studios-chrome-extension` — Aside MV3 pre-launch browser companion.
   - `rig-oss-suite` — Open-source authority portfolio (`rigforge`, `proof-studio`, `proof-gate-action`, `rig-os-agency`, `rig-capabilities`, `rig-marketplace`, `rig-free-agent-kit`, plus private `doneseal` teaser).

### 16 `rig-company-os` Verticals (48 Proposed USD Packages)

`cpa-firms`, `construction`, `electrical-contractors`, `home-services`, `dental-medspa`, `law-firms`, `manufacturing`, `consultancies`, `software`, `career-services`, `rig-bots`, `hire-mike`, `free-website`, `local-businesses`, `web-design`, `local-developers` — each with exact Personal, Firm, and Partner proposed USD tiers (`16 × 3 = 48` packages) and written exclusions.

### Explicit Commercial Exclusions (Out of Scope)

Strictly excluded from the commercial marketing catalog via `products/exclusions.json`: `craft-anything`, `bench-rig`, internal orchestration repositories, and minor-athlete/family repositories.

---

## Target Harness Matrix (4 Harnesses)

| Harness | Repo Manifest / Adapter | Global Install Target | Special Invariants |
|---|---|---|---|
| **Antigravity** | `.antigravity-plugin/plugin.json`, `.agents/skills/`, `GEMINI.md`, `adapters/antigravity/` | `~/.gemini/config/skills/` (and `~/.gemini/antigravity/skills/` if present) | Zero root `plugin.json` collision with Claude Code. |
| **Aside** | `adapters/aside/manifest.json`, `adapters/aside/ROUTINE.md` | `$HOME/.aside/u/*/skills` (or `ASIDE_SKILLS_DIR`) | **Strictly hard-copy (`symlinks=False`), ZERO symlinks verified.** |
| **Cloud Room (Claude Code + AgentsRoom)** | `.claude-plugin/{plugin.json,marketplace.json}`, `.claude/skills/`, `CLAUDE.md`, `adapters/claude-code/commands/`, `adapters/agentsroom/` | `~/.claude/skills/`, `~/.claude/commands/`, `~/.agentsroom/libraries/rig-marketing-skills.json` | Cleanly namespaced `rig-marketing-skills`; `--target cloud-room` installs both. |
| **Codex** | `.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, `adapters/codex/agents/*.toml` | `~/.codex/skills/`, `~/.agents/skills/`, `~/.codex/agents/`, `~/.codex/commands/`, `~/.codex/AGENTS.md` | Idempotent `<!-- RIG-MARKETING-SKILLS:START/END -->` managed block. |

---

## Gate-D Safety Invariant

Every component in `rig-marketing-skills` operates under **Gate-D** strict **drafts-only** governance ("Nothing sent until approved"):

- Default state across all runs, layers, and publish tools is `send_executed: false` and `status: "DRAFT_ONLY_AWAITING_APPROVAL"`.
- No outward communication, ad spend, remote publish, or state mutation may occur without an explicit, exact, case-sensitive human approval phrase (`APPROVE <run_id>`).
- Bypass flags (`--yes`, `--force`) and bypass environment variables (`GATE_D_BYPASS=1`) are permanently forbidden.
- Unconfigured external vendor keys or CLIs must honestly report `UNAVAILABLE` or `SKIP`, never a fabricated `PASS`.

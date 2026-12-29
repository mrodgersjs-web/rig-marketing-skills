---
name: grokobot-marketing
description: "Use when routing or running RIG marketing workflows across all 14 Rodgers Intelligence Group products, 16 industry verticals, and 25 marketing skills under hard Gate-D drafts-only governance."
argument-hint: "--product <slug> [--skill <slug>] [--vertical <vertical>] [--goal <text>] [--backend grokobot|graphed] [--action read|draft|send|publish|spend|mutate]"
---

# Grokobot Marketing (`grokobot-marketing`)

Product-aware marketing orchestrator for Rodgers Intelligence Group LLC. Routes campaign goals across all **25 marketing skills** (24 upstream skills + `grokobot-marketing`), **14 canonical RIG offerings**, **16 `rig-company-os` industry verticals (48 Proposed USD packages)**, and **7 specialist marketing Grokobots** under hard **Gate-D drafts-only governance**.

## What This Skill Does

1. **Product & Vertical Context Injection (`grokobot/context.py`)**
   - Loads verified `products/<slug>/{product.json,BRIEF.md,playbooks.json}` and `products/rig-company-os/verticals.json`.
   - Enforces `products/exclusions.json` (31 non-product/internal/PII/third-party exclusions including `craft-anything`, `bench-rig`, `marketing-skills`, `Autonomous-Company`, `autark-*`, and minor-athlete PII slugs).
2. **Deterministic Routing (`grokobot/router.py`)**
   - Recommends ranked skills and the best specialist Grokobot (`grokobot-seo`, `grokobot-ads`, `grokobot-outbound`, `grokobot-content`, `grokobot-social`, `grokobot-analytics`, `grokobot-cro`).
   - Strictly excludes disallowed skills (e.g., `feedback` across all commercial products; `google-ads` and `ai-ad-manager` on `transformfit` due to its zero-third-party-ad-tracker privacy lock).
3. **Dual-Mode 6-Primitive Adapter Preflight (`grokobot/adapters/`)**
   - Covers all 6 Graphed primitives: `tools`, `llm`, `connections`, `warehouse`, `storage`, `runtime`.
   - `backend=grokobot` (default, zero Graphed account required) reports local capabilities as `AVAILABLE` and unconfigured external APIs/credentials as honest `UNAVAILABLE` or `SKIP` (`Skip != Pass`).
   - `backend=graphed` (upstream passthrough) verifies `graphed` CLI and `GRAPHED_*` credentials honestly without faking `PASS`.
   - Enforces strictly read-only SQL in `warehouse`.
4. **Hard 6-Stage Gate-D Policy Engine (`grokobot/gate_d.py`)**
   - `Classify` -> `Dormant` -> `Request` -> `Approve` -> `Execute` -> `Proof` (`proof.json` SHA-256 sealed packet).
   - Default `read`/`draft` runs emit `DRAFT_ONLY_AWAITING_APPROVAL` with `send_executed: false` (exit `0`).
   - Outward actions (`send`, `publish`, `spend`, `mutate`, `deploy`, `push`) hold in `HELD_REQUIRES_APPROVAL` with `send_executed: false` (exit `2`) until exact case-sensitive `APPROVE <run_id>` is verified against an untampered packet.
   - Zero bypass: refuses `--yes`, `-y`, `--force`, `-f`, `--bypass-gate-d`, `--skip-gate-d`, `--no-gate-d` (exit `1`) and neutralizes bypass env vars (`GATE_D_BYPASS=1`, `RIG_GATE_D=off`, `ACTUATOR_LIVE=true`, `PAUSER_LIVE=true`, `SEO_REFRESH_APPLY=true`).

## CLI Usage

```bash
# Inspect catalog, skills, and specialist bots
bin/grokobot-marketing list-products --verticals --json
bin/grokobot-marketing list-skills --product transformfit --json
bin/grokobot-marketing list-bots --json

# Route a product goal
bin/grokobot-marketing route --product rig-company-os --vertical cpa-firms \
  --goal "Launch CPA tax-season SEO and drafts-only outbound" --json

# Run a drafts-only workflow (exit 0, send_executed: false)
bin/grokobot-marketing run --product rig-company-os --vertical cpa-firms \
  --skill grokobot-marketing --action draft --out-dir /tmp/rig-runs --json

# Hold an outward action (exit 2, HELD_REQUIRES_APPROVAL, send_executed: false)
bin/grokobot-marketing run --product rig-company-os --vertical cpa-firms \
  --skill outbound --action send --out-dir /tmp/rig-runs --json

# Approve with exact case-sensitive phrase (exit 0, send_executed: false if credentials unconfigured)
bin/grokobot-marketing approve --run-dir /tmp/rig-runs/<run_id> \
  --phrase "APPROVE <run_id>" --approver "Mike Rodgers" --json
```

## `rig.pack.v1` JSON Skill Interface

```bash
PYTHONDONTWRITEBYTECODE=1 python3 skills/grokobot-marketing/run.py \
  --input '{"product":"rig-company-os","vertical":"cpa-firms","skill":"grokobot-marketing","action":"draft","goal":"Build CPA pilot launch brief"}'
```

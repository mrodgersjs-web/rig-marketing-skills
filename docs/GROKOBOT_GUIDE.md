# Grokobot Marketing Runtime Guide (`rig-marketing-skills`)

This guide documents how **Grokobots** execute all **25 marketing skills** across all **14 Rodgers Intelligence Group (RIG) products** and **16 Company OS verticals (48 Proposed USD packages)** under **hard 6-stage Gate-D drafts-only governance** and the **dual-mode 6-primitive adapter**.

---

## 1. Quickstart CLI (`bin/grokobot-marketing`)

```bash
# List all 14 canonical RIG products + 16 rig-company-os verticals
bin/grokobot-marketing list-products --verticals --json

# List all 25 skills (with portability tier, Gate-D risk class, and product compatibility)
bin/grokobot-marketing list-skills --json
bin/grokobot-marketing list-skills --product transformfit --json

# List all 7 specialist marketing Grokobots
bin/grokobot-marketing list-bots --json

# Deterministically route a product + goal to ranked skills and specialist bot
bin/grokobot-marketing route \
  --product rig-company-os \
  --vertical cpa-firms \
  --goal "Grow organic search traffic and AI citations for CPA firm automation" \
  --json

# Run in safe drafts-only mode (exit 0, gate_d.send_executed: false)
bin/grokobot-marketing run \
  --product rig-company-os \
  --vertical cpa-firms \
  --skill seo \
  --action draft \
  --goal "Draft CPA Firms 30-Day One-Record Pilot SEO brief" \
  --json

# Run as a rig.pack.v1 skill
PYTHONDONTWRITEBYTECODE=1 python3 -B skills/grokobot-marketing/run.py \
  --input '{"command":"route","product":"rig-company-os","vertical":"construction","goal":"Draft outbound sequence"}'
```

---

## 2. The 7 Specialist Marketing Grokobots

Canonical roster: [`grokobot/bots/roster.json`](../grokobot/bots/roster.json) | Codex subagents: [`adapters/codex/agents/`](../adapters/codex/agents/)

| Bot ID | Display Name | Themes | Assigned Skills | Product Restrictions | Spec |
|---|---|---|---|---|---|
| `grokobot-seo` | Grokobot SEO & AI-Search Specialist | `SEO`, `Content`, `Analytics` | `seo`, `ai-seo-tool`, `ai-search`, `grokobot-marketing` | All 14 (`feedback` disallowed) | [SPEC.md](../grokobot/bots/grokobot-seo/SPEC.md) |
| `grokobot-ads` | Grokobot Paid Media & Ad Creative Specialist | `Ads`, `Creative`, `Analytics`, `Video` | `google-ads`, `ai-ad-manager`, `ad-spy`, `static-ads`, `ai-ad-studio`, `ugc-studio`, `ugc-video`, `grokobot-marketing` | All 14 (`google-ads` & any 3P ad pixels hard-blocked on `transformfit`; tracker-free drafts allowed with disclosures) | [SPEC.md](../grokobot/bots/grokobot-ads/SPEC.md) |
| `grokobot-outbound` | Grokobot TAM, Enrichment & Outbound Specialist | `Outbound`, `Social`, `Analytics` | `outbound`, `tam-map`, `tam-database`, `enrichment-tables`, `enrich-linkedin-engagers`, `post-engagers`, `ai-crm`, `grokobot-marketing` | All 14 (`feedback` disallowed) | [SPEC.md](../grokobot/bots/grokobot-outbound/SPEC.md) |
| `grokobot-content` | Grokobot Editorial, Technical & Video Content Specialist | `Content`, `Video`, `SEO`, `Creative` | `seo`, `ai-story-shorts`, `ai-video-editor`, `post-to-video`, `tesseract-motion`, `enrich-linkedin-engagers`, `grokobot-marketing` | All 14 (`feedback` disallowed) | [SPEC.md](../grokobot/bots/grokobot-content/SPEC.md) |
| `grokobot-social` | Grokobot Social Growth & Short-Form Motion Specialist | `Social`, `Video`, `Creative`, `Outbound` | `post-to-video`, `tesseract-motion`, `ugc-video`, `ugc-studio`, `ai-story-shorts`, `post-engagers`, `enrich-linkedin-engagers`, `grokobot-marketing` | All 14 (`feedback` disallowed) | [SPEC.md](../grokobot/bots/grokobot-social/SPEC.md) |
| `grokobot-analytics` | Grokobot Warehouse, Attribution & Reporting Specialist | `Analytics`, `Product`, `SEO` | `analytics-dashboard`, `ai-seo-tool`, `ai-search`, `ai-ad-manager`, `ai-marketing-agent`, `grokobot-marketing` | All 14 (`feedback` disallowed; read-only SQL only; zero 3P ad pixels on `transformfit`) | [SPEC.md](../grokobot/bots/grokobot-analytics/SPEC.md) |
| `grokobot-cro` | Grokobot Conversion Rate, Positioning & Offer Specialist | `Product`, `Creative`, `Content`, `SEO`, `Ads` | `grokobot-marketing`, `ad-spy`, `seo`, `static-ads`, `ai-ad-studio`, `analytics-dashboard` | All 14 (`google-ads` blocked on `transformfit`) | [SPEC.md](../grokobot/bots/grokobot-cro/SPEC.md) |

---

## 3. Dual-Mode 6-Primitive Adapter (`--backend grokobot|graphed`)

Every skill maps to the 6 Graphed primitives (`tools`, `llm`, `connections`, `warehouse`, `storage`, `runtime`) across 4 portability tiers (**Tier 1**: 3 local offline skills; **Tier 2**: 16 direct vendor API skills; **Tier 3**: 4 warehouse/OAuth/hosted skills; **Tier 4**: 2 hosted/Graphed-specific skills).

| Primitive | `--backend grokobot` (Default Native/Local/MCP) | `--backend graphed` (Upstream Passthrough) |
|---|---|---|
| `tools` | Direct vendor env vars (`DATAFORSEO_LOGIN`+`DATAFORSEO_PASSWORD`, `SERPER_API_KEY`, `EXA_API_KEY`, `APOLLO_API_KEY`, `MILLIONVERIFIER_API_KEY`, `APIFY_TOKEN`, `FAL_KEY`, `KIE_API_KEY`/`OPENAI_API_KEY`, `BYTEDANCE_API_KEY`/`SEEDANCE_API_KEY`, `SCRAPECREATORS_API_KEY`, `INSTANTLY_API_KEY`, `LEADMAGIC_API_KEY`, `GETLEADS_API_KEY`, `CLORO_API_KEY`, `MODAL_TOKEN_ID`+`MODAL_TOKEN_SECRET`) | `graphed` CLI + `GRAPHED_TOKEN`/`GRAPHED_API_KEY` + `GRAPHED_TOOLS_URL` |
| `llm` | `LLM_API_KEY`, `OPENROUTER_API_KEY`, `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `XAI_API_KEY`, `GROK_CODE_XAI_API_KEY`, `GEMINI_API_KEY` | `graphed` CLI + `GRAPHED_TOKEN`/`GRAPHED_API_KEY` |
| `connections` | `RIG_MCP_CONNECTIONS_CONFIG` or per-toolkit OAuth credentials | `GRAPHED_CONNECTION_ID` + `graphed` CLI |
| `warehouse` | `RIG_WAREHOUSE_URL`, `DATABASE_URL`, `DUCKDB_PATH`, `SUPABASE_DB_URL`, `BIGQUERY_PROJECT` (read-only SQL enforced) | `GRAPHED_WAREHOUSE_URL` + `graphed` CLI |
| `storage` | Local `local_draft_store` (`AVAILABLE` locally) or `RIG_STORAGE_*` / `AWS_S3_*` | `GRAPHED_STORAGE_*` + `graphed` CLI |
| `runtime` | Local `python3.12-stdlib` (`AVAILABLE` locally) or `MODAL_*` / `DOCKER_HOST` / `FLY_API_TOKEN` / `GOOGLE_CLOUD_PROJECT` | `GRAPHED_ACCOUNT` / `GRAPHED_PROJECT` + `graphed` CLI |

**`Skip != Pass` Policy**: When external vendor credentials or CLIs are absent, preflight and execution honestly report `UNAVAILABLE` or `SKIP` — never fabricated `PASS`.

---

## 4. Hard 6-Stage Gate-D Policy Engine (`grokobot/gate_d.py`)

Stages: **`Classify → Dormant → Request → Approve → Execute → Proof`**

| Action | Default Behavior | Exit Code | `gate_d.status` | `send_executed` |
|---|---|---|---|---|
| `read`, `draft` | Writes sealed 7-file draft packet (`classify.json`, `dormant.json`, `hydrated_prompt.md`, `draft_artifact.md`, `adapter_preflight.json`, `request.md`, `proof.json`) | `0` | `DRAFT_ONLY_AWAITING_APPROVAL` | `false` |
| `send`, `publish`, `spend`, `mutate`, `deploy`, `push` | Fail-closed HOLD; writes dormant packet + `request.md` + SHA-256 `proof.json` | `2` | `HELD_REQUIRES_APPROVAL` | `false` |
| Any bypass flag (`--yes`, `-y`, `--force`, `-f`, `--bypass-gate-d`, `--skip-gate-d`, `--no-gate-d`, `--auto-approve`, `--live`) or bypass env var (`GATE_D_BYPASS`, `RIG_GATE_D=off`, `ACTUATOR_LIVE`, `PAUSER_LIVE`, `SEO_REFRESH_APPLY`, `ALLOW_AUTO_SEND`, `GATE_D_DISABLE`) | Hard reject | `1` | `BLOCKED_BYPASS_ATTEMPT` | `false` |
| `bin/grokobot-marketing approve --run-dir <dir> --phrase "APPROVE <run_id>"` | Verifies SHA-256 integrity of dormant packet + constant-time exact phrase match; records `approval.json` & `execute.json` (`UNAVAILABLE` if transport unconfigured) | `0` (exact match) / `1` (mismatch or tamper) | `APPROVED_READY_FOR_EXECUTION` / `REJECTED_APPROVAL` | `false` (unless configured transport runs after verified approval) |

---

## 5. Product Compliance & Exclusions Summary

- **14 Canonical Products** ([`products/catalog.json`](../products/catalog.json)):
  - **Flagship Platforms (4)**: `rig-company-os` (16 verticals / 48 Proposed USD packages: Personal `$29–$99`, Firm `$450–$1,800`, Partner `$2,500–$7,500`; beachheads `cpa-firms` & `construction`; written exclusions & `"Guarantee: No receipt, no invoice."`), `rig-bots` (24 canonical bots; exclusion: `"Autonomous messages"`), `rig-factories` (5-station Software Factory V2; exclusion: `"Production deployment or hosted infrastructure"`), `rig-studios` (21 studios; hard limits: will not publish/send/spend).
  - **Commercial Services & Local Funnel (5)**: `strategy-with-mike` (NDA client anonymity), `rig-web-design` (`sha12` + Gate-D on Denver-100), `rig-career-services` (no job guarantee), `rig-local-developers` (no unattended releases), `denver-ai-class` (`$0` free Jan 2027 `America/Denver`, RIG + Loehr Impact Ventures LLC).
  - **Standalone Consumer & Vertical Products (3)**: `transformfit` (HARD PRIVACY LOCK: zero 3P ad pixels/trackers, `google-ads` blocked, tracker-free drafts require zero-pixel & non-medical disclosures, 4 Coach James voices `Spark`/`Iron`/`Pulse`/`Edge`, 20 programs), `recruittrek` (COPPA 18+ parents/coaches only, non-NCAA/NAIA/NJCAA, zero scholarship guarantee, `checkoutEnabled: false`), `rungaroo` (`"Rungaroo™ is a trademark of Loehr Impact Ventures LLC."`, `$0` free PWA).
  - **Companion & OSS Authority (2)**: `rig-studios-chrome-extension` (`chrome_web_store_listed: false`, disambiguated from external `aside.com`), `rig-oss-suite` (MIT OSS repos + private `doneseal` `"Not yet published"` + status-teaser patent families `RIG-DE-001`, `RIG-LAT-002`, `RIG-PHR-003`).
- **31 Excluded Repositories** ([`products/exclusions.json`](../products/exclusions.json)): Never marketed or referenced as RIG SKUs (includes `craft-anything`, `bench-rig`, `marketing-skills`, internal factories/repos, and minor-athlete/family repos).

---

## 6. Canonical Verification Commands

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_registry.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_products.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/verify_bmad.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/verify_order.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/ralph_loop.py --verify --json
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p "test_*.py" -v
```

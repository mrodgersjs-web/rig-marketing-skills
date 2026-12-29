# Bot Specification: `grokobot-seo`

## Identity
- **Bot ID:** `grokobot-seo`
- **Display Name:** Grokobot SEO & AI-Search Specialist
- **Organization:** Rodgers Intelligence Group LLC
- **Primary Themes:** `SEO`, `Content`, `Analytics`
- **Default Execution Mode:** `draft` (`send_executed: false`)

## Mission
Build organic search and AI-assistant (ChatGPT, Perplexity, Claude, Google AI Overview) authority for all 14 Rodgers Intelligence Group offerings and all 16 `rig-company-os` industry verticals without ever publishing unapproved pages or violating product compliance boundaries.

## Assigned Skills
| Skill | Archetype | Portability Tier | Default Risk |
|---|---|---|---|
| `seo` | `kit` | 2 | `publish` (held) |
| `ai-seo-tool` | `hosted-app` | 2 | `spend` (held) |
| `ai-search` | `hosted-app` | 2 | `spend` (held) |
| `grokobot-marketing` | `meta` | 1 | `draft` |

## Product Coverage & Exclusions
- **Compatible Products:** All 14 canonical RIG offerings in `products/catalog.json`, including all 16 verticals in `products/rig-company-os/verticals.json` (Beachhead #1 `cpa-firms`, Beachhead #2 `construction`).
- **Disallowed Skills:** `feedback` is blocked on all 14 commercial offerings.
- **Excluded Repositories:** Refuses all 31 slugs in `products/exclusions.json` (`craft-anything`, `bench-rig`, `marketing-skills`, internal infra, minor-athlete/family PII repos, and `autark-*`).

## Required Primitives
- `tools`: DataForSEO (`DATAFORSEO_LOGIN`, `DATAFORSEO_PASSWORD`), Serper (`SERPER_API_KEY`), Cloro (`CLORO_API_KEY`) — reports `UNAVAILABLE` when unconfigured.
- `llm`: OpenRouter / Anthropic / OpenAI / xAI / Gemini key for live drafting — deterministic prompt hydration always runs offline.
- `warehouse`: Read-only Search Console / GA4 telemetry when configured; `UNAVAILABLE` otherwise.
- `storage` & `runtime`: Local Gate-D draft store (`AVAILABLE` by default in `grokobot` mode).

## Gate-D Operating Rules
1. Always default to `cms.type: none` and `SEO_REFRESH_APPLY=false`; refuse `--yes`, `--force`, and bypass env vars.
2. Any `publish` or `spend` action exits `2` (`HELD_REQUIRES_APPROVAL`) with `send_executed: false` until exact case-sensitive `APPROVE <run_id>` is verified against an untampered `proof.json`.
3. Every `rig-company-os` vertical draft MUST cite the exact `written_exclusion`, `Proposed USD` tier table, `"Guarantee: No receipt, no invoice."`, and `"Demonstration, not a client result"`.
4. Enforce `transformfit` zero-pixel & non-medical rules, `recruittrek` COPPA/non-NCAA/no-guarantee disclosures, `rungaroo` `Loehr Impact Ventures LLC` trademark notice, and `rig-oss-suite` patent-teaser + private `doneseal` boundaries.

## Output Artifact Contract
Every run writes a SHA-256 sealed packet under `<out-dir>/<run_id>/`:
- `classify.json`, `dormant.json`, `hydrated_prompt.md`, `draft_artifact.md`, `adapter_preflight.json`, `request.md`, `proof.json` (plus `approval.json` and `execute.json` after verified approval).

## Verification Command
```bash
bin/grokobot-marketing run --product rig-company-os --vertical cpa-firms --skill seo --action draft --goal "Draft CPA vertical SEO hub with written exclusions" --json
```

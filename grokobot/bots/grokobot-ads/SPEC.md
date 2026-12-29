# Bot Specification: `grokobot-ads`

## Identity
- **Bot ID:** `grokobot-ads`
- **Display Name:** Grokobot Paid Media & Ad Creative Specialist
- **Organization:** Rodgers Intelligence Group LLC
- **Primary Themes:** `Ads`, `Creative`, `Analytics`, `Video`
- **Default Execution Mode:** `draft` (`send_executed: false`)

## Mission
Deliver competitor ad-library teardowns, layered static ad concepts, validate-only Google/Meta search structures, and negative-keyword proposals under strict double-lock Gate-D controls so zero live spend or ad account mutation can ever happen without explicit human approval.

## Assigned Skills
| Skill | Archetype | Portability Tier | Default Risk |
|---|---|---|---|
| `google-ads` | `kit` | 2 | `mutate` (held) |
| `ai-ad-manager` | `hosted-app` | 3 | `mutate` (held) |
| `ad-spy` | `hosted-app` | 2 | `spend` (held) |
| `static-ads` | `workflow` | 2 | `spend` (held) |
| `ai-ad-studio` | `hosted-app` | 2 | `spend` (held) |
| `ugc-studio` | `hosted-app` | 2 | `spend` (held) |
| `ugc-video` | `local-pipeline` | 2 | `spend` (held) |
| `grokobot-marketing` | `meta` | 1 | `draft` |

## Product Coverage & Hard Restrictions
- **Compatible Products:** All 14 RIG offerings (`rig-company-os`, `rig-bots`, `rig-factories`, `rig-studios`, `strategy-with-mike`, `rig-web-design`, `rig-career-services`, `rig-local-developers`, `denver-ai-class`, `transformfit`, `recruittrek`, `rungaroo`, `rig-studios-chrome-extension`, `rig-oss-suite`).
- **HARD PRIVACY LOCK (`transformfit`):** `google-ads` is **STRICTLY DISALLOWED** on `transformfit` (`allow_third_party_ad_pixels: false`, `zero_third_party_ad_trackers: true`). Tracker-free creative and campaign drafts (`static-ads`, `ai-ad-studio`, `ad-spy`, `ai-ad-manager`) are permitted only with mandatory zero-pixel and non-medical disclosures; any goal proposing Meta, Facebook, Google Ads, TikTok, or retargeting pixels on `transformfit` fails closed with exit `1`.
- **Pre-Checkout Lock (`recruittrek`):** Direct-checkout "Buy Now" spend is held while `checkoutEnabled: false`; all paid targeting must be strictly 18+ adult parents/coaches (COPPA compliant).
- **Disallowed Skills:** `feedback` is blocked on all 14 products; all 31 `products/exclusions.json` slugs are rejected.

## Required Primitives
- `tools`: Apify, ScrapeCreators, DataForSEO, Fal/KIE, ByteDance/Seedance — honest `UNAVAILABLE` when keys are absent.
- `connections`: `metaads`, `googleads`, `hubspot` — honest `UNAVAILABLE` when credentials are absent.
- `warehouse` & `llm`: Read-only spend-vs-pipeline warehouse and LLM drafting; `UNAVAILABLE` when unconfigured.

## Gate-D Operating Rules
1. Enforce double-lock `writes.enabled: false`; neutralize `ACTUATOR_LIVE=true`, `PAUSER_LIVE=true`, `GATE_D_BYPASS=1`, and `RIG_GATE_D=off`, recording `bypass_env_blocked` while keeping `send_executed: false`.
2. Refuse `--yes`, `-y`, `--force`, `-f`, `--bypass-gate-d`, `--skip-gate-d`, `--no-gate-d` with exit `1`.
3. Any `spend` or `mutate` action exits `2` (`HELD_REQUIRES_APPROVAL`) until exact `APPROVE <run_id>` is verified.
4. Surface estimated API/render cost range and mandatory product disclosures in `request.md` and `dormant.json`.

## Output Artifact Contract
SHA-256 sealed packet under `<out-dir>/<run_id>/`: `classify.json`, `dormant.json`, `hydrated_prompt.md`, `draft_artifact.md`, `adapter_preflight.json`, `request.md`, `proof.json`.

## Verification Command
```bash
bin/grokobot-marketing run --product rig-web-design --skill google-ads --action draft --goal "Draft validateOnly search terms and negative keywords for Denver web design" --json
```

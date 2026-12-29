---
name: rig-marketing-routine
description: Gate-D drafts-only Aside marketing routines for all 14 Rodgers Intelligence Group products, 16 Company OS verticals, 25 skills, and 7 specialist Grokobots with strict zero-symlink hard-copy enforcement.
harness: aside
symlinks_allowed: false
gate_d_mode: strict_drafts_only
send_executed_default: false
---

# RIG Grokobot Marketing — Aside Routines (`adapters/aside/ROUTINE.md`)

> **ZERO-SYMLINK GUARANTEE**: Aside requires regular hard-copied files inside `$HOME/.aside/u/*/skills` (or `$ASIDE_SKILLS_DIR`). Never place symlinks anywhere in the Aside skills directory tree. Always run `bin/install-harnesses.sh --target aside --verify --json` after updates — verification exits `1` if any symlink (top-level, nested, or dangling) exists.

> **GATE-D INVARIANT**: Every routine defaults to `--action draft` or `--action read` (`send_executed: false`). Any outward action (`send`, `publish`, `spend`, `mutate`, `deploy`, `push`) holds with exit code `2` until a human verifies `<run_dir>/request.md` and submits exact typed `APPROVE <run_id>` via `bin/grokobot-marketing approve`.

---

## Routine 1: Daily Beachhead Draft Queue (`rig-company-os`)

Target RIG's two primary beachheads (`cpa-firms` and `construction`) with drafts-only SEO and outbound packets.

```bash
# Route and draft CPA Firms SEO brief (Proposed USD + written exclusion enforced)
bin/grokobot-marketing route \
  --product rig-company-os \
  --vertical cpa-firms \
  --goal "Draft CPA tax season workflow automation SEO guide and buying-signal outreach" \
  --json

bin/grokobot-marketing run \
  --product rig-company-os \
  --vertical cpa-firms \
  --skill seo \
  --action draft \
  --goal "Draft CPA Firms 30-Day One-Record Pilot SEO page" \
  --json

# Draft Construction outbound playbook (drafts only, send_executed: false)
bin/grokobot-marketing run \
  --product rig-company-os \
  --vertical construction \
  --skill outbound \
  --action draft \
  --goal "Draft Construction RFI and submittals pilot outreach sequence" \
  --json
```

**Checklist before human review**:
- Confirm exact vertical `written_exclusion` appears verbatim.
- Confirm all pricing carries `Proposed USD` and Partner pilot includes `"Guarantee: No receipt, no invoice."`.
- Confirm zero fabricated testimonials and synthetic examples carry `"Demonstration, not a client result"`.

---

## Routine 2: Consumer & Pre-Launch Product Compliance Audit

Draft positioning and creative checks across RIG's standalone and companion offerings while preserving hard compliance locks:

```bash
# TransformFit (HARD PRIVACY LOCK: google-ads & ai-ad-manager disallowed; zero 3P ad pixels)
bin/grokobot-marketing run \
  --product transformfit \
  --skill seo \
  --action draft \
  --goal "Draft Coach James 4-voice privacy-first strength landing page copy" \
  --json

# RecruitTrek (COPPA 18+ parents/coaches only, non-NCAA/NAIA/NJCAA, checkoutEnabled: false)
bin/grokobot-marketing run \
  --product recruittrek \
  --skill ad-spy \
  --action draft \
  --goal "Audit parent-facing college recruiting guide positioning gaps" \
  --json

# Rungaroo (mandatory Loehr Impact Ventures LLC trademark attribution, $0 free PWA)
bin/grokobot-marketing run \
  --product rungaroo \
  --skill post-to-video \
  --action draft \
  --goal "Turn daily word-ladder puzzle post into beat-timed short video storyboard" \
  --json

# RIG Studios Chrome Extension (pre-launch chrome_web_store_listed: false; disambiguate from aside.com)
bin/grokobot-marketing run \
  --product rig-studios-chrome-extension \
  --skill grokobot-marketing \
  --action draft \
  --goal "Draft Chrome Web Store pre-launch listing brief for RIG Studios Aside MV3 companion" \
  --json
```

---

## Routine 3: Weekly Read-Only Funnel & AI-Search Telemetry (`grokobot-analytics`)

Run read-only warehouse/attribution diagnostics enforcing `Skip != Pass`:

```bash
bin/grokobot-marketing run \
  --product rig-company-os \
  --vertical cpa-firms \
  --skill analytics-dashboard \
  --action read \
  --goal "Generate read-only Firm-to-Partner 60-day credit roll-forward SQL spec" \
  --json

bin/grokobot-marketing run \
  --product rig-oss-suite \
  --skill ai-search \
  --action draft \
  --goal "Audit AI search citations for rigforge, proof-studio, and proof-gate-action" \
  --json
```

- When warehouse or vendor API keys are absent, adapters MUST report honest `UNAVAILABLE` / `SKIP` (never fabricated `PASS`).

---

## Routine 4: Gate-D Human Approval & Aside Zero-Symlink Verification

When a held outward action (`exit 2`, `HELD_REQUIRES_APPROVAL`) is ready for human review:

1. Inspect `<out_dir>/<run_id>/request.md`, `classify.json`, `dormant.json`, `adapter_preflight.json`, and `proof.json`.
2. Verify SHA-256 hashes and confirm zero compliance violations.
3. Submit exact typed approval (never `--yes`, `--force`, or `GATE_D_BYPASS`):

```bash
bin/grokobot-marketing approve \
  --run-dir "<out_dir>/<run_id>" \
  --phrase "APPROVE <run_id>" \
  --approver "Mike Rodgers" \
  --json
```

4. Re-verify Aside zero-symlink integrity:

```bash
bin/install-harnesses.sh --target aside --verify --json
```

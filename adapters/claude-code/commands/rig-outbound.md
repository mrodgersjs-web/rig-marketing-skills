---
description: Invoke grokobot-outbound for TAM mapping, budget-capped enrichment plans, CRM morning briefs, and drafts-only outreach under Gate-D.
argument-hint: "<product-slug> <outbound|tam-map|tam-database|enrichment-tables|enrich-linkedin-engagers|post-engagers|ai-crm> \"<goal>\""
---

# `/rig-outbound` — `grokobot-outbound` Specialist Workflow

Invoke the **Grokobot TAM, Enrichment & Outbound Specialist** (`grokobot/bots/grokobot-outbound/SPEC.md`) in strict drafts-only mode (`send_executed: false`).

## Commands

```bash
bin/grokobot-marketing run \
  --product "$1" \
  --skill "${2:-outbound}" \
  --action draft \
  --goal "${3:-Draft compliant B2B outreach playbook and first-touch sequence}" \
  --json
```

## Gate-D Guardrails

- Reply mode MUST remain `Off` / `Draft`; zero autonomous sending.
- Hold paid Apollo, Exa, MillionVerifier, and Apify enrichment behind a dry-run cost estimate and exact typed `APPROVE <run_id>`.
- Enforce NDA client anonymity on `strategy-with-mike`, `sha12` + Gate-D gating on `rig-web-design`, adult-only coach/partner targeting on `recruittrek`, no autonomous messaging on `rig-bots`, and no job guarantees on `rig-career-services`.

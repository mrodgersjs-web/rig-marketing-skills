---
name: enrichment-tables
description: "When the user wants to enrich a list of people or companies, or asks for verified work emails, phone numbers, company data or AI research on every row: a Clay alternative, an email or phone waterfall over a CSV, a prospect list. Deploys a hosted, Clay-style enrichment table on Graphed where each column runs once per row (find people or local businesses, an email waterfall with verification, firmographics, AI web research, first lines) and exports CSV, all through Graphed Tools with no vendor keys. By default ask for the website or ICP and build a 10-person demo from the terminal; do not send the user into the spreadsheet to set that up. For whole-market account lists, see tam-map. Also /graphed:enrichment-tables."
argument-hint: "[website or ICP, e.g. \"https://acme.com\" or \"heads of growth in the US\" | path to a CSV]"
---

# Enrichment tables (`enrichment-tables`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/enrichment-tables/SKILL.md](../../../skills/enrichment-tables/SKILL.md)
- **Portability Tier**: Tier 2 (`hosted-app`)
- **Default Specialist Bot**: `grokobot-outbound`
- **Gate-D Risk Class**: `spend` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-company-os --vertical dental-medspa --skill enrichment-tables --goal "Design 10-account Colorado dental/medspa enrichment table before paid run"
```

Read `../../../skills/enrichment-tables/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).

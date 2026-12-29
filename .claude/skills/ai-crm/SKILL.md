---
name: ai-crm
description: "When the user wants a CRM that keeps itself up to date, or asks for a CRM with no data entry, a pipeline built from their inbox and calendar, follow-ups that do not get lost, meeting prep, or a morning brief of what to do today: an AI CRM, a CRM that works like an employee, a CRM their coding agent can read and write. Deploys a hosted AI CRM on Graphed: the user connects mail, calendar and meeting notes, says the outcomes they want and sets a monthly budget; the app reads every sales thread, keeps companies, people and deals true with the quote that proves each value, does the most valuable work first inside the budget (lead answers, follow-up drafts, meeting prep, outside signals), and reports each morning. It writes drafts only and never sends. Imports from the CRM the team uses today. By default ask for the company, the outcomes and the budget, deploy, and have the user sign in to their mailbox. For a ranked list of accounts to go after, see tam-map. Also /graphed:ai-crm."
argument-hint: "[company website, e.g. \"https://www.acme.com\"]"
---

# AI CRM (`ai-crm`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/ai-crm/SKILL.md](../../../skills/ai-crm/SKILL.md)
- **Portability Tier**: Tier 3 (`hosted-app`)
- **Default Specialist Bot**: `grokobot-outbound`
- **Gate-D Risk Class**: `mutate` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product strategy-with-mike --skill ai-crm --action draft --goal "Draft morning 3-item advisory pipeline brief and follow-up drafts"
```

Read `../../../skills/ai-crm/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).

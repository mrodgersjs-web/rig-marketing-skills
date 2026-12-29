---
name: analytics-dashboard
description: "When the user wants analytics, KPIs, charts or a dashboard from their own data, or asks to see their marketing numbers in one place: copy the chart templates, add a date range the user can change, and query the Graphed warehouse with @graphed-inc/sdk."
---

# Analytics Dashboard (`analytics-dashboard`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/analytics-dashboard/SKILL.md](../../../skills/analytics-dashboard/SKILL.md)
- **Portability Tier**: Tier 3 (`workflow`)
- **Default Specialist Bot**: `grokobot-analytics`
- **Gate-D Risk Class**: `read` (default action: `read`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-company-os --skill analytics-dashboard --action read --goal "Spec read-only 30-Day One-Record Pilot funnel and conversion KPI dashboard"
```

Read `../../../skills/analytics-dashboard/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).

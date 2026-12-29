---
name: enrich-linkedin-engagers
description: "When the user wants the people who engaged with a LinkedIn profile or post, or asks who liked or commented and how to reach them: scrape the engagers, find their emails, and verify them with MillionVerifier. For a hosted tool the team reuses every day, see post-engagers. Also /graphed:enrich-linkedin-engagers."
argument-hint: "<linkedin profile or post url>"
---

# LinkedIn engagers (`enrich-linkedin-engagers`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/enrich-linkedin-engagers/SKILL.md](../../../skills/enrich-linkedin-engagers/SKILL.md)
- **Portability Tier**: Tier 2 (`workflow`)
- **Default Specialist Bot**: `grokobot-outbound`
- **Gate-D Risk Class**: `spend` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-career-services --skill enrich-linkedin-engagers --goal "Plan LinkedIn engager capture and MillionVerifier check for Job Search OS post"
```

Read `../../../skills/enrich-linkedin-engagers/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).

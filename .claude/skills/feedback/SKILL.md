---
name: feedback
description: "When a Graphed command, the platform or the docs fail, or a capability the user needs is missing: report the problem and ask the user to open a ticket with `graphed tickets open`."
---

# Feedback (`feedback`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/feedback/SKILL.md](../../../skills/feedback/SKILL.md)
- **Portability Tier**: Tier 4 (`workflow`)
- **Default Specialist Bot**: `grokobot-analytics`
- **Gate-D Risk Class**: `send` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing list-skills --json # feedback is Graphed-only and disallowed on RIG commercial products
```

Read `../../../skills/feedback/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).

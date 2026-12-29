---
name: outbound
description: "When the user wants cold email in Instantly, campaign playbooks, or drafted replies, or asks to set up outbound: follow AGENT.md in this skill and adapt files/ into the project. Replies stay drafts until auto-send is turned on. For LinkedIn engagers, see post-engagers."
---

# Cold email (`outbound`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/outbound/SKILL.md](../../../skills/outbound/SKILL.md)
- **Portability Tier**: Tier 2 (`kit`)
- **Default Specialist Bot**: `grokobot-outbound`
- **Gate-D Risk Class**: `send` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-factories --skill outbound --action draft --goal "Draft Instantly reply playbook for Software Factory V2 pilot prospects (reply mode Off)"
```

Read `../../../skills/outbound/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).

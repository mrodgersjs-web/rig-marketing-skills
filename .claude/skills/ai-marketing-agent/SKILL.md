---
name: ai-marketing-agent
description: "When the user wants an AI teammate in Slack, or asks for a Slack bot that pulls their numbers, does research and makes files with their Graphed data and tools: an AI employee, '@graphed in Slack', an AI marketing agent. Deploys a Slack app (handle @graphed) that runs Claude Code with the full graphed CLI in a private sandbox, shows each step in plain English while it works, answers in the thread with text, files, tables, charts and next-step buttons, keeps a shared company memory, shows the credits each request used, and refuses guests and other workspaces by default. Also /graphed:ai-marketing-agent."
argument-hint: "[the company website, e.g. \"acme.com\"]"
---

# AI marketing agent (`ai-marketing-agent`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/ai-marketing-agent/SKILL.md](../../../skills/ai-marketing-agent/SKILL.md)
- **Portability Tier**: Tier 4 (`hosted-app`)
- **Default Specialist Bot**: `grokobot-analytics`
- **Gate-D Risk Class**: `mutate` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-bots --skill ai-marketing-agent --action draft --goal "Design Slack marketing teammate brief covering all 24 canonical RIG Bots"
```

Read `../../../skills/ai-marketing-agent/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).

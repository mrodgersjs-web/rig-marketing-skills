---
name: post-engagers
description: "When the user wants leads from LinkedIn engagement, or asks to track who reacts to or comments on a post or a profile every day: a LinkedIn engager tool for their team. Deploys a hosted Post Engagers app on Graphed: paste a post or track profiles daily, and every reactor and commenter lands with a full profile and an email from a GetLeads → LeadMagic → Apollo waterfall checked by MillionVerifier, in a searchable table with CSV export. By default ask for a post or profile and queue the first list from the terminal; do not send the user into the app to paste the URL. For a one-off pull, see enrich-linkedin-engagers. Also /graphed:post-engagers."
argument-hint: "[linkedin post url | linkedin profile url]"
---

# Post engagers (`post-engagers`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/post-engagers/SKILL.md](../../../skills/post-engagers/SKILL.md)
- **Portability Tier**: Tier 2 (`hosted-app`)
- **Default Specialist Bot**: `grokobot-outbound`
- **Gate-D Risk Class**: `spend` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-studios --skill post-engagers --goal "Configure LinkedIn post-engagers tracker for RIG 21 Studios launch announcement"
```

Read `../../../skills/post-engagers/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).

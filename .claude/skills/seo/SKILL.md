---
name: seo
description: "When the user wants SEO articles, a keyword queue, or publishing to Ghost, WordPress, or Strapi, or asks to refresh posts that are already live: follow AGENT.md in this skill and adapt files/ into the project. Drafts stay local until a CMS is connected. For keyword gap, backlinks, and rank tracking, see ai-seo-tool."
---

# SEO (`seo`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/seo/SKILL.md](../../../skills/seo/SKILL.md)
- **Portability Tier**: Tier 2 (`kit`)
- **Default Specialist Bot**: `grokobot-seo`
- **Gate-D Risk Class**: `publish` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product recruittrek --skill seo --action draft --goal "Draft COPPA-safe college recruiting guide for parents with cms.type=none"
```

Read `../../../skills/seo/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).

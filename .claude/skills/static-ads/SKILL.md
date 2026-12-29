---
name: static-ads
description: "When the user wants static image ads, or pastes a brand URL or Ad Library link and asks for ad ideas, a brand or ad style guide, or ads made with GPT Image: pull the brand's current Meta ads and website style through the Graphed CLI, write a short ad style guide, come up with 5 static ads aimed at gaps in their current ads, and render them with GPT Image 2 (kie) through Graphed Tools. To track competitor ads, see ad-spy. For video ads, see ugc-video."
argument-hint: "<brand url> [ad library url or page id]"
---

# Static ads (`static-ads`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/static-ads/SKILL.md](../../../skills/static-ads/SKILL.md)
- **Portability Tier**: Tier 2 (`workflow`)
- **Default Specialist Bot**: `grokobot-ads`
- **Gate-D Risk Class**: `spend` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product denver-ai-class --skill static-ads --goal "Dry-run 5 gap-targeted 1080x1350 static Meta ads for Jan 2027 Denver AI Classes"
```

Read `../../../skills/static-ads/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).

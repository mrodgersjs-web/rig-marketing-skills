---
name: ai-seo-tool
description: "When the user wants keyword research, backlinks, rank tracking or an SEO audit, or asks what a competitor ranks for, which keywords or links they are missing, or why a page won't rank: an Ahrefs / Semrush alternative, keyword gap, link gap, local rank grid, an SEO MCP server for their agent. Deploys a hosted AI SEO Tool on Graphed with Site Explorer, Keywords Explorer, a SERP checker, backlinks, AI mentions, daily rank tracking, a weekly site audit with Lighthouse, and Search Console + GA4 from the warehouse. By default ask for the domain and 2-4 competitors, run a site overview and the keyword gap, and give the shortlist. Say the cost before any run over 10 credits. For AI answer tracking in depth, see ai-search. Also /graphed:ai-seo-tool."
argument-hint: "[your domain and competitors, e.g. \"acme.com vs rival.com, other.com\" | a keyword to research]"
---

# AI SEO tool (`ai-seo-tool`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/ai-seo-tool/SKILL.md](../../../skills/ai-seo-tool/SKILL.md)
- **Portability Tier**: Tier 2 (`hosted-app`)
- **Default Specialist Bot**: `grokobot-seo`
- **Gate-D Risk Class**: `spend` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-company-os --vertical construction --skill ai-seo-tool --goal "Find keyword and backlink gaps for Denver construction AI operations"
```

Read `../../../skills/ai-seo-tool/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).

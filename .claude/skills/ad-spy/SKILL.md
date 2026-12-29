---
name: ad-spy
description: "When the user wants to track competitors' ads, or asks what ads a rival is running, which hooks and angles they test, where their ads send traffic, or where their own messaging has gaps: a Foreplay-style ad spy, competitor ad research, an ad swipe file, positioning gaps. Deploys a hosted Ad Spy app on Graphed that pulls Meta, Google and LinkedIn ads every day, has Gemini watch, transcribe and tag each creative, screenshots and grades every landing page the ads point to, and maps what buyers say on Reddit, YouTube, LinkedIn and review sites against what competitor ads say, with ad ideas for each open gap. By default ask for the user's website and 2-4 competitors and set both up from the terminal. To make the ads, see static-ads or ugc-studio. Also /graphed:ad-spy."
argument-hint: "[your website] [competitor, competitor, …]"
---

# Ad spy (`ad-spy`)

Workspace pointer for **Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`)** (zero-symlink).

- **Canonical Skill Spec**: [../../../skills/ad-spy/SKILL.md](../../../skills/ad-spy/SKILL.md)
- **Portability Tier**: Tier 2 (`hosted-app`)
- **Default Specialist Bot**: `grokobot-ads`
- **Gate-D Risk Class**: `spend` (default action: `draft`, `send_executed: false`)

## Grokobot Invocation (Gate-D Drafts-Only)

```bash
bin/grokobot-marketing run --product rig-company-os --vertical cpa-firms --skill ad-spy --goal "Audit competitor Meta, Google, and LinkedIn ads for CPA workflow automation"
```

Read `../../../skills/ad-spy/SKILL.md` for the full skill runbook and always enforce `AGENTS.md` Gate-D rules (no outward send, publish, spend, or mutation without exact typed `APPROVE <run_id>`).

# Workspace Skill Pointers (Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`))

This directory provides **25 zero-symlink workspace skill pointers** so Cloud Room — Claude Code & AgentsRoom (`.claude/skills/`) discovers every skill in `rig-marketing-skills` immediately upon opening the repository, without using filesystem symlinks or duplicating media assets.

Canonical skill implementations live under [`../../skills/`](../../skills/) and are executed via `bin/grokobot-marketing` under Gate-D drafts-only governance (`send_executed: false`).

| Skill Slug | Title | Tier | Default Bot | Gate-D Risk | Pointer |
|---|---|---|---|---|---|
| `ad-spy` | Ad spy | Tier 2 | `grokobot-ads` | `spend` | [SKILL.md](ad-spy/SKILL.md) |
| `ai-ad-manager` | AI Ad Manager | Tier 3 | `grokobot-ads` | `mutate` | [SKILL.md](ai-ad-manager/SKILL.md) |
| `ai-ad-studio` | AI ad studio | Tier 2 | `grokobot-ads` | `spend` | [SKILL.md](ai-ad-studio/SKILL.md) |
| `ai-crm` | AI CRM | Tier 3 | `grokobot-outbound` | `mutate` | [SKILL.md](ai-crm/SKILL.md) |
| `ai-marketing-agent` | AI marketing agent | Tier 4 | `grokobot-analytics` | `mutate` | [SKILL.md](ai-marketing-agent/SKILL.md) |
| `ai-search` | AI search | Tier 2 | `grokobot-seo` | `spend` | [SKILL.md](ai-search/SKILL.md) |
| `ai-seo-tool` | AI SEO tool | Tier 2 | `grokobot-seo` | `spend` | [SKILL.md](ai-seo-tool/SKILL.md) |
| `ai-story-shorts` | AI story shorts | Tier 2 | `grokobot-content` | `spend` | [SKILL.md](ai-story-shorts/SKILL.md) |
| `ai-video-editor` | AI video editor | Tier 3 | `grokobot-content` | `spend` | [SKILL.md](ai-video-editor/SKILL.md) |
| `analytics-dashboard` | Analytics Dashboard | Tier 3 | `grokobot-analytics` | `read` | [SKILL.md](analytics-dashboard/SKILL.md) |
| `enrich-linkedin-engagers` | LinkedIn engagers | Tier 2 | `grokobot-outbound` | `spend` | [SKILL.md](enrich-linkedin-engagers/SKILL.md) |
| `enrichment-tables` | Enrichment tables | Tier 2 | `grokobot-outbound` | `spend` | [SKILL.md](enrichment-tables/SKILL.md) |
| `feedback` | Feedback | Tier 4 | `grokobot-analytics` | `send` | [SKILL.md](feedback/SKILL.md) |
| `google-ads` | Google Ads | Tier 2 | `grokobot-ads` | `mutate` | [SKILL.md](google-ads/SKILL.md) |
| `grokobot-marketing` | Grokobot Marketing | Tier 1 | `grokobot-cro` | `draft` | [SKILL.md](grokobot-marketing/SKILL.md) |
| `outbound` | Cold email | Tier 2 | `grokobot-outbound` | `send` | [SKILL.md](outbound/SKILL.md) |
| `post-engagers` | Post engagers | Tier 2 | `grokobot-outbound` | `spend` | [SKILL.md](post-engagers/SKILL.md) |
| `post-to-video` | Post to video | Tier 1 | `grokobot-social` | `draft` | [SKILL.md](post-to-video/SKILL.md) |
| `seo` | SEO | Tier 2 | `grokobot-seo` | `publish` | [SKILL.md](seo/SKILL.md) |
| `static-ads` | Static ads | Tier 2 | `grokobot-ads` | `spend` | [SKILL.md](static-ads/SKILL.md) |
| `tam-database` | TAM Database | Tier 2 | `grokobot-outbound` | `spend` | [SKILL.md](tam-database/SKILL.md) |
| `tam-map` | TAM map | Tier 2 | `grokobot-outbound` | `spend` | [SKILL.md](tam-map/SKILL.md) |
| `tesseract-motion` | Tesseract motion | Tier 1 | `grokobot-social` | `draft` | [SKILL.md](tesseract-motion/SKILL.md) |
| `ugc-studio` | UGC studio | Tier 2 | `grokobot-ads` | `spend` | [SKILL.md](ugc-studio/SKILL.md) |
| `ugc-video` | UGC video | Tier 2 | `grokobot-social` | `spend` | [SKILL.md](ugc-video/SKILL.md) |

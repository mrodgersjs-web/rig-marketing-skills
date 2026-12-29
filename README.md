# RIG Grokobot Marketing Skills (`rig-marketing-skills`)

![Marketing Skills](marketing-skills-hero.jpg)

A **Grokobot-ready, Gate-D governed fork** of [`graphed-inc/marketing-skills`](https://github.com/graphed-inc/marketing-skills) (MIT, commit `5923de4242eae788e0da068e6917368080247cae`), extended by **Rodgers Intelligence Group LLC** for all **14 RIG products & offerings** (including all **16 `rig-company-os` verticals / 48 Proposed USD packages**), **7 specialist marketing Grokobots**, **BMAD Estate** & **Ralph Loop Pro** verification, and native multi-harness packaging for **Antigravity**, **Aside**, **Cloud Room (Claude Code + AgentsRoom)**, and **Codex**.

> **Collision Guard**: Target fork repository is **`mrodgersjs-web/rig-marketing-skills`** — NEVER `mrodgersjs-web/marketing-skills` (which is an existing public fork of `kostja94/marketing-skills`). See [`docs/GITHUB_FORK_GUIDE.md`](docs/GITHUB_FORK_GUIDE.md).

## Key Numbers

- **25** marketing skills (**24** upstream skills preserved with Linux `sips` portability fixes + **`grokobot-marketing`** orchestrator skill)
- **14** canonical RIG products & offerings + **31** explicitly excluded repositories ([`products/exclusions.json`](products/exclusions.json))
- **16** `rig-company-os` verticals / **48** exact **Proposed USD** packages (Personal `$29–$99`, Firm `$450–$1,800`, Partner `$2,500–$7,500`; beachheads: `cpa-firms`, `construction`)
- **7** specialist marketing Grokobots (`grokobot-seo`, `grokobot-ads`, `grokobot-outbound`, `grokobot-content`, `grokobot-social`, `grokobot-analytics`, `grokobot-cro`)
- **Dual-Mode 6-Primitive Adapter** (`--backend grokobot` native/local/MCP default vs `--backend graphed` upstream passthrough across `tools`, `llm`, `connections`, `warehouse`, `storage`, `runtime`; honest `UNAVAILABLE` / `SKIP` when unconfigured)
- **Hard 6-Stage Gate-D Governance**: `Classify → Dormant → Request → Approve → Execute → Proof` (`send_executed: false` default, exact typed `APPROVE <run_id>`, zero `--yes`/`--force`/env bypasses, SHA-256 `proof.json` receipts)
- **4** Target Harnesses: **Antigravity**, **Aside** (strict zero-symlink hard copy), **Cloud Room (Claude Code + AgentsRoom)**, and **Codex**

---

## Quickstart

### 1. Run Grokobots (Drafts-Only by Default)

```bash
# Inspect all 14 RIG products (+ 16 verticals), 25 skills, and 7 specialist Grokobots
bin/grokobot-marketing list-products --verticals --json
bin/grokobot-marketing list-skills --json
bin/grokobot-marketing list-bots --json

# Route a RIG product + goal to ranked skills and specialist Grokobot
bin/grokobot-marketing route \
  --product rig-company-os \
  --vertical cpa-firms \
  --goal "Grow organic search traffic and AI citations for CPA firm automation" \
  --json

# Execute in safe drafts-only mode (exit 0, gate_d.send_executed: false)
bin/grokobot-marketing run \
  --product rig-company-os \
  --vertical cpa-firms \
  --skill seo \
  --action draft \
  --goal "Draft CPA Firms 30-Day One-Record Pilot SEO brief" \
  --json

# Invoke as a rig.pack.v1 runnable skill
PYTHONDONTWRITEBYTECODE=1 python3 -B skills/grokobot-marketing/run.py \
  --input '{"command":"route","product":"transformfit","goal":"Privacy-first Coach James SEO brief"}'
```

### 2. Install into Antigravity, Aside, Cloud Room & Codex

```bash
# Preview all 4 harnesses (zero filesystem modifications)
bin/install-harnesses.sh --target all --mode slim --dry-run --json

# Install all 4 harnesses (--mode slim installs lightweight SKILL.md for all 25 skills; --mode full copies complete skill trees)
bin/install-harnesses.sh --target all --mode full --apply --json

# Verify SHA-256 ledgers, SKILL.md frontmatter, Codex TOMLs, AGENTS.md block, and Aside zero-symlink guarantee
bin/install-harnesses.sh --target all --verify --json
```

See [`docs/HARNESS_SETUP.md`](docs/HARNESS_SETUP.md) for per-harness details and [`docs/GROKOBOT_GUIDE.md`](docs/GROKOBOT_GUIDE.md) for the full Grokobot runtime reference.

---

## Architecture Overview

```text
  Antigravity (.antigravity-plugin + .agents/skills + ~/.gemini/config/skills)
  Aside       (adapters/aside + ~/.aside/u/*/skills — STRICT ZERO SYMLINKS)
  Cloud Room  (.claude-plugin + .claude/skills + ~/.claude/commands + AgentsRoom library)
  Codex       (.codex-plugin + .agents/plugins + 7 agent TOMLs + ~/.codex/AGENTS.md block)
                                      │
                                      ▼
          bin/grokobot-marketing  &  skills/grokobot-marketing/run.py
       ┌──────────────────────────────┴──────────────────────────────┐
       ▼                                                             ▼
  7 Specialist Grokobots                                  Hard 6-Stage Gate-D Engine
  (grokobot/bots/roster.json)                             (Classify→Dormant→Request→
       │                                                   Approve→Execute→Proof;
       ▼                                                   send_executed: false default)
  14 RIG Products & 16 Verticals (48 Packages)                       │
  (products/catalog.json + compliance locks)                         ▼
       │                                           Dual-Mode 6-Primitive Adapter
       └──────────────────────────────►  backend=grokobot (default) | backend=graphed
                                         (tools, llm, connections, warehouse, storage, runtime)
                                                       │
                                                       ▼
                                           25 Marketing Skills (skills/)
```

---

## Available Skills (25)

<!-- catalog:start -->

<table>
<tr>
<td width="33%" valign="top">
<a href="skills/seo/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/seo/thumbnails/dark.webp"><img src="skills/seo/thumbnails/light.webp" alt="SEO" width="100%"></picture></a>
<p><a href="skills/seo/SKILL.md"><b>SEO</b></a> (<code>seo</code>)<br>Researches keywords and drafts articles. When you connect Ghost, WordPress, or Strapi, it can publish them, and it can refresh posts that are already live.<br><sub>Tier 2 &middot; Gate-D `publish` &middot; `grokobot-seo`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/google-ads/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/google-ads/thumbnails/dark.webp"><img src="skills/google-ads/thumbnails/light.webp" alt="Google Ads" width="100%"></picture></a>
<p><a href="skills/google-ads/SKILL.md"><b>Google Ads</b></a> (<code>google-ads</code>)<br>Reviews the Google Ads account every day and lines up budget moves, winning keywords, and search terms to stop paying for. Nothing in the account changes until you turn that on.<br><sub>Tier 2 &middot; Gate-D `mutate` &middot; `grokobot-ads`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/outbound/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/outbound/thumbnails/dark.webp"><img src="skills/outbound/thumbnails/light.webp" alt="Cold email" width="100%"></picture></a>
<p><a href="skills/outbound/SKILL.md"><b>Cold email</b></a> (<code>outbound</code>)<br>Connects to Instantly, keeps a playbook for each campaign, and drafts replies or sends them for you.<br><sub>Tier 2 &middot; Gate-D `send` &middot; `grokobot-outbound`</sub></p>
</td>
</tr>
<tr>
<td width="33%" valign="top">
<a href="skills/analytics-dashboard/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/analytics-dashboard/thumbnails/dark.webp"><img src="skills/analytics-dashboard/thumbnails/light.webp" alt="Analytics Dashboard" width="100%"></picture></a>
<p><a href="skills/analytics-dashboard/SKILL.md"><b>Analytics Dashboard</b></a> (<code>analytics-dashboard</code>)<br>Build an analytics dashboard from the data in your warehouse.<br><sub>Tier 3 &middot; Gate-D `read` &middot; `grokobot-analytics`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/feedback/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/feedback/thumbnails/dark.webp"><img src="skills/feedback/thumbnails/light.webp" alt="Feedback" width="100%"></picture></a>
<p><a href="skills/feedback/SKILL.md"><b>Feedback</b></a> (<code>feedback</code>)<br>Asks you to open a Graphed ticket when the product or the docs are wrong or missing.<br><sub>Tier 4 &middot; Gate-D `send` &middot; `grokobot-analytics`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/post-to-video/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/post-to-video/thumbnails/dark.webp"><img src="skills/post-to-video/thumbnails/light.webp" alt="Post to video" width="100%"></picture></a>
<p><a href="skills/post-to-video/SKILL.md"><b>Post to video</b></a> (<code>post-to-video</code>)<br>Turns one X or LinkedIn post into a short motion-graphic video, timed to a music beat.<br><sub>Tier 1 &middot; Gate-D `draft` &middot; `grokobot-social`</sub></p>
</td>
</tr>
<tr>
<td width="33%" valign="top">
<a href="skills/tesseract-motion/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/tesseract-motion/thumbnails/dark.webp"><img src="skills/tesseract-motion/thumbnails/light.webp" alt="Tesseract motion" width="100%"></picture></a>
<p><a href="skills/tesseract-motion/SKILL.md"><b>Tesseract motion</b></a> (<code>tesseract-motion</code>)<br>Builds an editable motion graphic in Tesseract: type, diagrams, lower thirds, and overlays on footage.<br><sub>Tier 1 &middot; Gate-D `draft` &middot; `grokobot-social`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/enrich-linkedin-engagers/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/enrich-linkedin-engagers/thumbnails/dark.webp"><img src="skills/enrich-linkedin-engagers/thumbnails/light.webp" alt="LinkedIn engagers" width="100%"></picture></a>
<p><a href="skills/enrich-linkedin-engagers/SKILL.md"><b>LinkedIn engagers</b></a> (<code>enrich-linkedin-engagers</code>)<br>Pulls people who engaged with a LinkedIn profile or post, finds their emails, and verifies which ones can be delivered.<br><sub>Tier 2 &middot; Gate-D `spend` &middot; `grokobot-outbound`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/post-engagers/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/post-engagers/thumbnails/dark.webp"><img src="skills/post-engagers/thumbnails/light.webp" alt="Post engagers" width="100%"></picture></a>
<p><a href="skills/post-engagers/SKILL.md"><b>Post engagers</b></a> (<code>post-engagers</code>)<br>Deploys a LinkedIn lead tool for your team. Paste a post, or track a profile every day, and get everyone who reacted or commented, with their profile and a verified work email.<br><sub>Tier 2 &middot; Gate-D `spend` &middot; `grokobot-outbound`</sub></p>
</td>
</tr>
<tr>
<td width="33%" valign="top">
<a href="skills/enrichment-tables/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/enrichment-tables/thumbnails/dark.webp"><img src="skills/enrichment-tables/thumbnails/light.webp" alt="Enrichment tables" width="100%"></picture></a>
<p><a href="skills/enrichment-tables/SKILL.md"><b>Enrichment tables</b></a> (<code>enrichment-tables</code>)<br>Deploys a spreadsheet for lead lists. Each column finds something for every row: people, work emails, phone numbers, company data, or AI research, and you export the result as CSV.<br><sub>Tier 2 &middot; Gate-D `spend` &middot; `grokobot-outbound`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/static-ads/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/static-ads/thumbnails/dark.webp"><img src="skills/static-ads/thumbnails/light.webp" alt="Static ads" width="100%"></picture></a>
<p><a href="skills/static-ads/SKILL.md"><b>Static ads</b></a> (<code>static-ads</code>)<br>Reads a brand's current ads and website, then generates static Meta ads aimed at the angles those ads miss.<br><sub>Tier 2 &middot; Gate-D `spend` &middot; `grokobot-ads`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/ugc-video/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/ugc-video/thumbnails/dark.webp"><img src="skills/ugc-video/thumbnails/light.webp" alt="UGC video" width="100%"></picture></a>
<p><a href="skills/ugc-video/SKILL.md"><b>UGC video</b></a> (<code>ugc-video</code>)<br>Turns a script into a finished vertical talking-head video ad. A cloned voice reads the script, the avatar is rendered speaking it, and missed words are fixed on your machine.<br><sub>Tier 2 &middot; Gate-D `spend` &middot; `grokobot-social`</sub></p>
</td>
</tr>
<tr>
<td width="33%" valign="top">
<a href="skills/ugc-studio/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/ugc-studio/thumbnails/dark.webp"><img src="skills/ugc-studio/thumbnails/light.webp" alt="UGC studio" width="100%"></picture></a>
<p><a href="skills/ugc-studio/SKILL.md"><b>UGC studio</b></a> (<code>ugc-studio</code>)<br>Deploys a video studio for your team. Write scripts from your website, pick avatars, and render a grid of talking-head ads in parallel, each checked word by word against the script.<br><sub>Tier 2 &middot; Gate-D `spend` &middot; `grokobot-ads`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/ad-spy/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/ad-spy/thumbnails/dark.webp"><img src="skills/ad-spy/thumbnails/light.webp" alt="Ad spy" width="100%"></picture></a>
<p><a href="skills/ad-spy/SKILL.md"><b>Ad spy</b></a> (<code>ad-spy</code>)<br>Deploys a competitor ad library that pulls Meta, Google and LinkedIn ads every day, grades every landing page those ads send traffic to, and maps what your buyers say that no competitor ad says yet, with ad ideas for each gap.<br><sub>Tier 2 &middot; Gate-D `spend` &middot; `grokobot-ads`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/ai-video-editor/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/ai-video-editor/thumbnails/dark.webp"><img src="skills/ai-video-editor/thumbnails/light.webp" alt="AI video editor" width="100%"></picture></a>
<p><a href="skills/ai-video-editor/SKILL.md"><b>AI video editor</b></a> (<code>ai-video-editor</code>)<br>Deploys a video review and editing app for your team. Upload your cameras and mics, and your agent cuts the episode, renders it in minutes, and applies the notes you leave on the video.<br><sub>Tier 3 &middot; Gate-D `spend` &middot; `grokobot-content`</sub></p>
</td>
</tr>
<tr>
<td width="33%" valign="top">
<a href="skills/ai-seo-tool/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/ai-seo-tool/thumbnails/dark.webp"><img src="skills/ai-seo-tool/thumbnails/light.webp" alt="AI SEO tool" width="100%"></picture></a>
<p><a href="skills/ai-seo-tool/SKILL.md"><b>AI SEO tool</b></a> (<code>ai-seo-tool</code>)<br>Deploys an SEO app for your team and your agent. Research keywords, backlinks and competitors, find the keywords and links they have that you don't, track rankings every day, and see where AI answers mention you.<br><sub>Tier 2 &middot; Gate-D `spend` &middot; `grokobot-seo`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/ai-marketing-agent/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/ai-marketing-agent/thumbnails/dark.webp"><img src="skills/ai-marketing-agent/thumbnails/light.webp" alt="AI marketing agent" width="100%"></picture></a>
<p><a href="skills/ai-marketing-agent/SKILL.md"><b>AI marketing agent</b></a> (<code>ai-marketing-agent</code>)<br>Deploys an AI teammate into your Slack. Mention it or send it a message and it pulls your numbers, researches, and makes files with your Graphed data and tools, then answers in the thread with tables, charts and next-step buttons. It remembers your company and shows what each task cost.<br><sub>Tier 4 &middot; Gate-D `mutate` &middot; `grokobot-analytics`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/ai-search/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/ai-search/thumbnails/dark.webp"><img src="skills/ai-search/thumbnails/light.webp" alt="AI search" width="100%"></picture></a>
<p><a href="skills/ai-search/SKILL.md"><b>AI search</b></a> (<code>ai-search</code>)<br>Deploys an AI search tracker for your team and your agent. See how often ChatGPT, Google AI, Gemini, Copilot, Perplexity and Claude name you or a competitor for the questions your buyers ask, which pages they cite, and how many visits AI sends you.<br><sub>Tier 2 &middot; Gate-D `spend` &middot; `grokobot-seo`</sub></p>
</td>
</tr>
<tr>
<td width="33%" valign="top">
<a href="skills/tam-map/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/tam-map/thumbnails/dark.webp"><img src="skills/tam-map/thumbnails/light.webp" alt="TAM map" width="100%"></picture></a>
<p><a href="skills/tam-map/SKILL.md"><b>TAM map</b></a> (<code>tam-map</code>)<br>Deploys a market map for your team. It builds your full list of target companies from your website, scores how well each one fits, watches for buying signals like funding, hiring and news, and writes today's list of accounts to contact with a first email.<br><sub>Tier 2 &middot; Gate-D `spend` &middot; `grokobot-outbound`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/ai-story-shorts/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/ai-story-shorts/thumbnails/dark.webp"><img src="skills/ai-story-shorts/thumbnails/light.webp" alt="AI story shorts" width="100%"></picture></a>
<p><a href="skills/ai-story-shorts/SKILL.md"><b>AI story shorts</b></a> (<code>ai-story-shorts</code>)<br>Turns a true story or a person's crazy facts into a 30–60 second vertical cartoon short. Your agent checks the facts, writes the script, designs the characters, animates every shot and edits it with a narrator voice, captions and music.<br><sub>Tier 2 &middot; Gate-D `spend` &middot; `grokobot-content`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/ai-ad-studio/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/ai-ad-studio/thumbnails/dark.webp"><img src="skills/ai-ad-studio/thumbnails/light.webp" alt="AI ad studio" width="100%"></picture></a>
<p><a href="skills/ai-ad-studio/SKILL.md"><b>AI ad studio</b></a> (<code>ai-ad-studio</code>)<br>Deploys an ad maker for your team. Give it your product photos and one line about the ad, and your agent makes a finished static ad where the product, the background and every line of text are separate layers you can move and change, then export as a PNG. It can also split an ad you already have into layers.<br><sub>Tier 2 &middot; Gate-D `spend` &middot; `grokobot-ads`</sub></p>
</td>
</tr>
<tr>
<td width="33%" valign="top">
<a href="skills/ai-crm/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/ai-crm/thumbnails/dark.webp"><img src="skills/ai-crm/thumbnails/light.webp" alt="AI CRM" width="100%"></picture></a>
<p><a href="skills/ai-crm/SKILL.md"><b>AI CRM</b></a> (<code>ai-crm</code>)<br>Deploys a CRM for your team that fills itself in. Connect your email, calendar and meeting notes, and your agent keeps every company, person and deal up to date, shows the email or call behind each value, writes follow-up drafts for you to send, and tells you each morning the 3 things to do today.<br><sub>Tier 3 &middot; Gate-D `mutate` &middot; `grokobot-outbound`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/ai-ad-manager/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/ai-ad-manager/thumbnails/dark.webp"><img src="skills/ai-ad-manager/thumbnails/light.webp" alt="AI Ad Manager" width="100%"></picture></a>
<p><a href="skills/ai-ad-manager/SKILL.md"><b>AI Ad Manager</b></a> (<code>ai-ad-manager</code>)<br>Deploys an ad manager for your team. It shows Meta and Google Ads spend next to the deals each channel brought in, keeps every creative in one library, holds new ads for approval, and lists the losing ads and wasted search terms to cut. Nothing in your ad accounts changes until you turn that on.<br><sub>Tier 3 &middot; Gate-D `mutate` &middot; `grokobot-ads`</sub></p>
</td>
<td width="33%" valign="top">
<a href="skills/tam-database/SKILL.md"><picture><source media="(prefers-color-scheme: dark)" srcset="skills/tam-database/thumbnails/dark.webp"><img src="skills/tam-database/thumbnails/light.webp" alt="TAM Database" width="100%"></picture></a>
<p><a href="skills/tam-database/SKILL.md"><b>TAM Database</b></a> (<code>tam-database</code>)<br>Deploys one shared database of your target accounts. Import your list, and it keeps every value with its source and date, hides customers and open deals using HubSpot, ranks the accounts to work now, and only buys missing data after you approve the cost. Your team's agents read it through a simple API.<br><sub>Tier 2 &middot; Gate-D `spend` &middot; `grokobot-outbound`</sub></p>
</td>
</tr>
<tr>
<td width="33%" valign="top">
<a href="skills/grokobot-marketing/SKILL.md"><img src="marketing-skills-hero.jpg" alt="Grokobot Marketing" width="100%"></a>
<p><a href="skills/grokobot-marketing/SKILL.md"><b>Grokobot Marketing</b></a> (<code>grokobot-marketing</code>)<br>Orchestrates all 24 marketing skills across all 14 Rodgers Intelligence Group products and 16 industry verticals with dual-mode Grokobot/Graphed adapters, product compliance guardrails, and hard Gate-D approval receipts.<br><sub>Tier 1 &middot; Gate-D `draft` &middot; `grokobot-cro`</sub></p>
</td>
<td width="33%" valign="top"></td>
<td width="33%" valign="top"></td>
</tr>
</table>

<!-- catalog:end -->

---

## 14 Canonical RIG Products & 16 Company OS Verticals

Master catalog: [`products/catalog.json`](products/catalog.json) | 16 verticals / 48 Proposed USD packages: [`products/rig-company-os/verticals.json`](products/rig-company-os/verticals.json) | 31 exclusions: [`products/exclusions.json`](products/exclusions.json)

| # | Product Slug | Offering | Category | Owner Entity | Status |
|---|---|---|---|---|---|
| 1 | `rig-company-os` | RIG Company OS & 30-Day One-Record Pilot | `flagship_platform` | Rodgers Intelligence Group LLC | `active_proposed_pricing` |
| 2 | `rig-bots` | RIG Bots (24 Canonical Desk & Company OS Bots) | `flagship_platform` | Rodgers Intelligence Group LLC | `active_proposed_pricing` |
| 3 | `rig-factories` | RIG Factories (incl. Software Factory V2) | `flagship_platform` | Rodgers Intelligence Group LLC | `active_in_build_pilot` |
| 4 | `rig-studios` | RIG Studios (21 Specialized AI Studios) | `flagship_platform` | Rodgers Intelligence Group LLC | `active_scoped_pilot` |
| 5 | `strategy-with-mike` | Strategy with Mike (Executive AI Advisory & Fractional FDE) | `commercial_service` | Rodgers Intelligence Group LLC | `active_proposed_pricing` |
| 6 | `rig-web-design` | RIG Web Design & Website Inquiries (Site Transform) | `commercial_service` | Rodgers Intelligence Group LLC | `active_proposed_pricing` |
| 7 | `rig-career-services` | RIG Career Services (Job Search OS) | `commercial_service` | Rodgers Intelligence Group LLC | `active_proposed_pricing` |
| 8 | `rig-local-developers` | RIG Local Developers (Client Delivery & Handoff Studio) | `commercial_service` | Rodgers Intelligence Group LLC | `active_proposed_pricing` |
| 9 | `denver-ai-class` | Free Denver AI Classes | `local_funnel_workshop` | Rodgers Intelligence Group LLC + Loehr Impact Ventures LLC | `active_free_funnel` |
| 10 | `transformfit` | TransformFit (AI Strength Coach James) | `standalone_consumer_app` | Rodgers Intelligence Group LLC | `early_access_free_pro_prelaunch` |
| 11 | `recruittrek` | RecruitTrek | `standalone_consumer_product` | Rodgers Intelligence Group LLC | `pre_checkout_launch` |
| 12 | `rungaroo` | Rungaroo™ (formerly RungWord) | `standalone_consumer_game` | Loehr Impact Ventures LLC | `live_free_pwa` |
| 13 | `rig-studios-chrome-extension` | RIG Studios Chrome Extension (Aside MV3 Companion) | `companion_extension` | Rodgers Intelligence Group LLC | `private_pre_launch` |
| 14 | `rig-oss-suite` | RIG Open-Source Governance & Developer Suite | `oss_authority_suite` | Rodgers Intelligence Group LLC | `live_mit_oss_plus_private_teaser` |

**Compliance Highlights**:
- **`rig-company-os`**: All 16 verticals carry exact written exclusions, `Proposed USD` labels, 100% Firm-to-Partner 60-day credit, `"Guarantee: No receipt, no invoice."`, zero fabricated testimonials, and `"Demonstration, not a client result"` on synthetic samples.
- **`transformfit`**: Hard privacy lock (`google-ads` and any third-party ad pixels/retargeting trackers hard-blocked; tracker-free drafts allowed with mandatory zero-pixel and non-medical disclosures; 4 Coach James voices `Spark`, `Iron`, `Pulse`, `Edge`; 20 programs).
- **`recruittrek`**: COPPA adult parent/coach targeting (18+), non-NCAA/NAIA/NJCAA affiliation, zero scholarship/roster guarantee, `checkoutEnabled: false`.
- **`rungaroo`**: `"Rungaroo™ is a trademark of Loehr Impact Ventures LLC."`, `$0` free PWA, COPPA-safe Kids mode.
- **`denver-ai-class`**: `$0` free ("nothing to buy"), Jan 2027 6:30–7:30 PM `America/Denver`, co-hosted by Rodgers Intelligence Group LLC + Loehr Impact Ventures LLC.
- **`rig-studios-chrome-extension`**: Pre-launch (`chrome_web_store_listed: false`), explicitly disambiguated from external `aside.com`.
- **`rig-oss-suite`**: MIT OSS repositories plus private `doneseal` (`"Not yet published"`) and status-teaser-only patent families (`RIG-DE-001`, `RIG-LAT-002`, `RIG-PHR-003`).
- **Exclusions**: All 31 repos listed in [`products/exclusions.json`](products/exclusions.json) (including `craft-anything`, `bench-rig`, `marketing-skills`, internal repos, and minor-athlete/family repos) are strictly excluded and never marketed as RIG SKUs.

---

## 7 Specialist Marketing Grokobots

| Bot ID | Specialist | Products | Assigned Skills | Spec & Codex TOML |
|---|---|---|---|---|
| `grokobot-seo` | Grokobot SEO & AI-Search Specialist | 14 | `seo`, `ai-seo-tool`, `ai-search`, `grokobot-marketing` | [SPEC.md](grokobot/bots/grokobot-seo/SPEC.md) &middot; [TOML](adapters/codex/agents/grokobot-seo.toml) |
| `grokobot-ads` | Grokobot Paid Media & Ad Creative Specialist | 14 | `google-ads`, `ai-ad-manager`, `ad-spy`, `static-ads`, `ai-ad-studio`, `ugc-studio`, `ugc-video`, `grokobot-marketing` | [SPEC.md](grokobot/bots/grokobot-ads/SPEC.md) &middot; [TOML](adapters/codex/agents/grokobot-ads.toml) |
| `grokobot-outbound` | Grokobot TAM, Enrichment & Outbound Specialist | 14 | `outbound`, `tam-map`, `tam-database`, `enrichment-tables`, `enrich-linkedin-engagers`, `post-engagers`, `ai-crm`, `grokobot-marketing` | [SPEC.md](grokobot/bots/grokobot-outbound/SPEC.md) &middot; [TOML](adapters/codex/agents/grokobot-outbound.toml) |
| `grokobot-content` | Grokobot Editorial, Technical & Video Content Specialist | 14 | `seo`, `ai-story-shorts`, `ai-video-editor`, `post-to-video`, `tesseract-motion`, `enrich-linkedin-engagers`, `grokobot-marketing` | [SPEC.md](grokobot/bots/grokobot-content/SPEC.md) &middot; [TOML](adapters/codex/agents/grokobot-content.toml) |
| `grokobot-social` | Grokobot Social Growth & Short-Form Motion Specialist | 14 | `post-to-video`, `tesseract-motion`, `ugc-video`, `ugc-studio`, `ai-story-shorts`, `post-engagers`, `enrich-linkedin-engagers`, `grokobot-marketing` | [SPEC.md](grokobot/bots/grokobot-social/SPEC.md) &middot; [TOML](adapters/codex/agents/grokobot-social.toml) |
| `grokobot-analytics` | Grokobot Warehouse, Attribution & Reporting Specialist | 14 | `analytics-dashboard`, `ai-seo-tool`, `ai-search`, `ai-ad-manager`, `ai-marketing-agent`, `grokobot-marketing` | [SPEC.md](grokobot/bots/grokobot-analytics/SPEC.md) &middot; [TOML](adapters/codex/agents/grokobot-analytics.toml) |
| `grokobot-cro` | Grokobot Conversion Rate, Positioning & Offer Specialist | 14 | `grokobot-marketing`, `ad-spy`, `seo`, `static-ads`, `ai-ad-studio`, `analytics-dashboard` | [SPEC.md](grokobot/bots/grokobot-cro/SPEC.md) &middot; [TOML](adapters/codex/agents/grokobot-cro.toml) |

---

## Multi-Harness Packaging Summary

| Harness | `--target` | Key Files | Global Install Paths |
|---|---|---|---|
| **Antigravity** | `antigravity` | `.antigravity-plugin/plugin.json` (no root `plugin.json`), `.agents/skills/`, `GEMINI.md`, `adapters/antigravity/` | `~/.gemini/config/skills/` (+ `~/.gemini/antigravity/skills/` if parent exists) |
| **Aside** | `aside` | `adapters/aside/manifest.json`, `adapters/aside/ROUTINE.md` | `$ASIDE_SKILLS_DIR` or `~/.aside/u/*/skills` (or `skills/user`), fallback `~/.aside/u/default/skills` (**zero symlinks enforced**) |
| **Cloud Room** | `cloud-room` (`claude-code` + `agentsroom`) | `.claude-plugin/{plugin.json,marketplace.json}`, `.claude/skills/`, `CLAUDE.md`, `adapters/claude-code/commands/*.md`, `adapters/agentsroom/agentsroom-library.json` | `~/.claude/skills/`, `~/.claude/commands/`, `~/.agentsroom/libraries/rig-marketing-skills.json` |
| **Codex** | `codex` | `.codex-plugin/plugin.json`, `.agents/plugins/marketplace.json`, `adapters/codex/agents/*.toml` (7 files) | `~/.codex/skills/`, `~/.agents/skills/`, `~/.codex/agents/`, `~/.codex/commands/`, managed block in `~/.codex/AGENTS.md` |

---

## BMAD Estate, Ralph Loop Pro & Canonical Verification

Governance files: [`AGENTS.md`](AGENTS.md) (`<60` lines), [`CLAUDE.md`](CLAUDE.md) & [`GEMINI.md`](GEMINI.md) (1-line aliases), [`pack.json`](pack.json), [`_bmad/config.yaml`](_bmad/config.yaml), [`_bmad-output/`](_bmad-output/), [`ralph/`](ralph/), and [`PATH_CONTRACT.json`](PATH_CONTRACT.json).

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_registry.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_products.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/verify_bmad.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/verify_order.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/ralph_loop.py --verify --json
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p "test_*.py" -v
```

---

## GitHub Fork Publish & License

- **Dormant Publish Runbook**: `bin/publish-github-fork.sh --dry-run --json` (see [`docs/GITHUB_FORK_GUIDE.md`](docs/GITHUB_FORK_GUIDE.md)). Never targets `mrodgersjs-web/marketing-skills`.
- **License**: Dual-copyright **MIT License** ([`LICENSE`](LICENSE)) preserving `Graphed Inc.` upstream copyright and `Rodgers Intelligence Group LLC` modifications; full attribution in [`NOTICE.md`](NOTICE.md).

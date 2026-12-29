---
description: Invoke grokobot-seo for keyword research, programmatic vertical SEO, and AI-search (GEO/AEO) drafts under Gate-D.
argument-hint: "<product-slug> [--vertical <vertical-slug>] \"<seo-goal>\""
---

# `/rig-seo` — `grokobot-seo` Specialist Workflow

Invoke the **Grokobot SEO & AI-Search Specialist** (`grokobot/bots/grokobot-seo/SPEC.md`) covering `seo`, `ai-seo-tool`, `ai-search`, and `grokobot-marketing`.

## Commands

```bash
bin/grokobot-marketing run \
  --product "$1" \
  --skill seo \
  --action draft \
  --goal "${2:-Draft SEO keyword plan and article outline}" \
  --json
```

For AI-search (GEO/AEO) citation audits, substitute `--skill ai-search` or `--skill ai-seo-tool`.

## Gate-D Guardrails

- `cms.type=none` and `SEO_REFRESH_APPLY=false` by default (`send_executed: false`).
- Never publish or overwrite live CMS pages without exact typed `APPROVE <run_id>`.
- Report honest `UNAVAILABLE` / `SKIP` if DataForSEO, Serper, or Cloro credentials are unconfigured.

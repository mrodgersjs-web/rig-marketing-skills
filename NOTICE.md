# Third-Party Notices and Upstream Provenance

## Upstream Provenance

This repository (`rig-marketing-skills`) is a fork and derivative work of:

- **Upstream Repository**: `https://github.com/graphed-inc/marketing-skills`
- **Pinned Fork Base Commit**: `5923de4242eae788e0da068e6917368080247cae` (branch `main`, committed `2026-12-25T00:44:39Z` by `Graphed Registry Bot <registry-bot@graphed.com>`)
- **Upstream License**: MIT License (`Copyright (c) 2026 Graphed Inc.`)

All 24 upstream skills under `skills/`, the upstream `scaffold/` (`base@0.2.0`), and the upstream `plugins/` connectors are preserved in accordance with the MIT License. See [LICENSE](LICENSE) for full license terms.

## Attribution & Non-Endorsement Disclaimer

`rig-marketing-skills` is an independent derivative maintained by **Rodgers Intelligence Group LLC (RIG)** (`mrodgersjs-web/rig-marketing-skills`) and is **not affiliated with, sponsored by, or endorsed by Graphed Inc.**

All Graphed names, logos, and brand marks preserved in upstream files (`skills/post-to-video/assets/graphed-logo-160.png`, `skills/ai-marketing-agent/app/assets/graphed-mark.svg`, `marketing-skills-hero.jpg`, `plugins/graphed/assets/*`, `plugins/graphed-chatgpt/assets/*`, `skills/ai-crm/app/public/icon.png`) remain the property of Graphed Inc. and are retained solely for upstream compatibility and attribution.

## Summary of Rodgers Intelligence Group LLC Modifications

Modifications and extensions authored by Rodgers Intelligence Group LLC (`Copyright (c) 2026 Rodgers Intelligence Group LLC`) include:

1. **Linux Portability Fixes**: Added cross-platform image processing/inspection fallbacks replacing macOS-only `sips` calls in `skills/static-ads/generate.sh` and `skills/ai-ad-manager/app/bin/stage-launch.js`.
2. **Governance, Pack & Registry Tooling**: Added `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `NOTICE.md`, `pack.json` (`rig.pack.v1`), stdlib `scripts/validate_registry.py`, and `tests/test_registry.py`.
3. **RIG 14-Product Catalog & Verticals** (M2): Product packs, compliance locks, exclusions guard, and 16-vertical/48-package matrix under `products/`.
4. **Grokobot Runtime & Gate-D Policy Engine** (M3): Dual-mode 6-primitive adapter, hard Gate-D drafts-only approval engine, specialist marketing Grokobots, CLI (`bin/grokobot-marketing`), and `skills/grokobot-marketing/`.
5. **BMAD Estate & Ralph Loop Pro Verification** (M4): Governance artifacts and deterministic hash-chained verification under `_bmad/`, `_bmad-output/`, `ralph/`, and `PATH_CONTRACT.json`.
6. **Multi-Harness Packaging & Distribution** (M5): Native manifests, adapters, and unified installer for Antigravity, Aside (symlink-free), Cloud Room (Claude Code & AgentsRoom), and Codex.

## Bundled Third-Party & Upstream Media/Font Assets

The following media, font, and brand asset groups originate from `graphed-inc/marketing-skills` @ `5923de4242eae788e0da068e6917368080247cae` and are preserved verbatim:

### 1. `skills/post-to-video/assets/` (22 files)
- **Bundled Fonts (9 `.ttf` files, SIL Open Font License 1.1)**:
  - `CourierPrime-Bold.ttf`, `CourierPrime-Regular.ttf` — Courier Prime (Quote-Unquote Apps, SIL OFL 1.1)
  - `Geist-Medium.ttf`, `Geist-Regular.ttf`, `GeistMono-Medium.ttf`, `GeistMono-Regular.ttf` — Geist & Geist Mono (Vercel Inc., SIL OFL 1.1)
  - `JetBrainsMono-500.ttf` — JetBrains Mono (JetBrains s.r.o., SIL OFL 1.1)
  - `Outfit-500.ttf`, `Outfit-600.ttf` — Outfit (Outfit.io / Rodrigo Fuenzalida, SIL OFL 1.1)
- **Bundled Music (6 `.mp3` files)**:
  - `deep-techno-ambience.mp3`, `dub-techno-groove.mp3`, `id700.mp3`, `machine-drum-vibes.mp3`, `minimal-emotion.mp3`, `minimal-techno-01.mp3` — original instrumental tracks generated via Suno (via Graphed Tools / Kie) cleared to ship with the upstream skill per `skills/post-to-video/references/music.md`.
- **Bundled Sound Effects (6 `.wav` files)**:
  - `air-whoosh.wav`, `clear-ping.wav`, `dry-click.wav`, `soft-impact.wav`, `soft-pop.wav`, `soft-tap.wav`
- **Upstream Brand Mark (1 `.png` file)**:
  - `graphed-logo-160.png` — Graphed Inc. logo mark (trademark of Graphed Inc.).

### 2. `skills/ugc-studio/app/seed/` (131 files)
- **Synthetic Seed Avatars (65 `.jpg` + 65 `.json` metadata files)**: 5 synthetic personas (`01-latina-wavy`, `02-black-short-curls`, `03-east-asian-straight`, `04-redhead-freckles`, `05-blonde-scandinavian`), each with 1 base portrait and 12 scene variants.
- **Voice Reference Audio (1 `.mp3` file)**: `voice-ref.mp3`.

### 3. `skills/ugc-video/avatars/latina-kitchen/` (4 files)
- `avatar.jpg`, `avatar.json`, `legacy-voice.mp3`, `voice-ref.mp3` — synthetic persona portrait, avatar metadata, and reference voice clips bundled with upstream `ugc-video`.

### 4. `skills/ai-story-shorts/` (7 media files + 1 example fixture)
- **Sound Effects (3 `.mp3` files)**: `sfx/hit.mp3`, `sfx/stamp.mp3`, `sfx/sting.mp3`.
- **Reference Style Frames (4 `.jpg` files)**: `style/day-exterior.jpg`, `style/interior-desk.jpg`, `style/interior-shop.jpg`, `style/night-street.jpg`.
- **Example Fixture**: `examples/rolls-royce-clock/story.json`.

### 5. `skills/ai-crm/app/public/fonts/` (3 `.woff2` files, SIL Open Font License 1.1)
- `archivo.woff2` — Archivo (Omnibus-Type, SIL OFL 1.1).
- `geist.woff2`, `geist-mono.woff2` — Geist & Geist Mono (Vercel Inc., SIL OFL 1.1).

### 6. Root Hero Banner & Upstream Brand / UI Media Assets
- `marketing-skills-hero.jpg` — upstream repository hero banner by Graphed Inc.
- Brand & connector icons: `plugins/graphed/assets/icon.png`, `plugins/graphed-chatgpt/assets/{icon.png,logo.png}`, `skills/ai-crm/app/public/icon.png`, `skills/ai-marketing-agent/app/assets/graphed-mark.svg`, `skills/ai-marketing-agent/app/assets/slack-icon.png`.
- Slack setup guide screenshots: `skills/ai-marketing-agent/app/public/guide/*.png` (6 screenshots).
- Skill catalog thumbnails: 48 `.webp` thumbnails (`skills/<slug>/thumbnails/{light,dark}.webp` across all 24 upstream skills).
- UI SVG icons: `scaffold/files/packages/dashboard/app/icon.svg`, `skills/ad-spy/.../icon.svg`, `skills/post-engagers/.../icon.svg`, `skills/tam-database/.../icon.svg`, `skills/tesseract-motion/assets/icon.svg`.

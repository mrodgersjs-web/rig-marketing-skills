# RIG Marketing Skills (`rig-marketing-skills`) — Agent Contract

Fork of `graphed-inc/marketing-skills` (MIT, commit `5923de4242eae788e0da068e6917368080247cae`) extended for **Rodgers Intelligence Group LLC (RIG)** Grokobots across all **14 RIG products** (plus 16 industry verticals / 48 proposed USD packages) and packaged for **Antigravity**, **Aside**, **Cloud Room (Claude Code & AgentsRoom)**, and **Codex**.

## Hard Invariants (Gate-D & Fork Safety)
- **Drafts-Only Default**: Every marketing run defaults to `gate_d.send_executed = false` (`DRAFT_ONLY_AWAITING_APPROVAL`). No external send, publish, ad spend, deploy, push, or mutation without an exact typed `APPROVE <run_id>` record.
- **Zero Bypass**: Never add or honor `--yes`, `--force`, or env-var bypasses (e.g. `GATE_D_BYPASS`).
- **Skip != Pass**: Unavailable vendor keys/CLIs return honest `UNAVAILABLE` or `SKIP` — never fabricated `PASS`.
- **Repo Collision Guard**: Target fork is `mrodgersjs-web/rig-marketing-skills`. Never target `mrodgersjs-web/marketing-skills` (existing unrelated fork of `kostja94/marketing-skills`).
- **Symlink-Free Packs**: Aside installs and `rig.pack.v1` packs require hard copies with zero symlinks.

## Product Catalog & Grokobot Runner Rules
- **14 Canonical Products**: Defined in `products/catalog.json` + `products/<slug>/{product.json,BRIEF.md,playbooks.json}` (16 verticals & 48 proposed USD packages in `products/rig-company-os/verticals.json`; excluded repos guarded by `products/exclusions.json`).
- **Compliance Locks**: Enforce zero third-party ad trackers on `transformfit`, COPPA/non-NCAA/no-guarantee on `recruittrek`, Loehr Impact Ventures LLC attribution on `rungaroo`, and written exclusions + zero fabricated testimonials on `rig-company-os`.
- **Dual-Mode 6-Primitive Adapter**: `bin/grokobot-marketing` routes all skills across `tools`, `llm`, `connections`, `warehouse`, `storage`, `runtime` (`backend=grokobot` default; `backend=graphed` passthrough).

## Repository Layout (Milestones M1–M5)
| Area | Paths | Milestone |
|---|---|---|
| Fork, Portability & Pack | `LICENSE`, `NOTICE.md`, `pack.json`, `scripts/validate_registry.py`, `skills/`, `scaffold/`, `plugins/` | M1 |
| 14-Product Catalog | `products/**`, `scripts/validate_products.py` | M2 |
| Grokobot Runtime & Gate-D | `grokobot/**`, `bin/grokobot-marketing`, `skills/grokobot-marketing/` | M3 |
| BMAD Estate & Ralph Loop Pro | `_bmad/**`, `_bmad-output/**`, `ralph/**`, `PATH_CONTRACT.json`, `scripts/{verify_bmad,ralph_loop,verify_order}.py` | M4 |
| Multi-Harness Distribution | `.antigravity-plugin/`, `.claude-plugin/`, `.codex-plugin/`, `.agents/`, `.claude/`, `adapters/**`, `bin/{install-harnesses,publish-github-fork}.sh` | M5 |

## Canonical Verification Commands
```bash
python3 scripts/validate_registry.py --json      # M1+: registry, frontmatter, AGENTS/aliases, LICENSE
python3 scripts/validate_products.py --json      # M2+: 14 products, 16 verticals/48 prices, compliance
python3 scripts/verify_bmad.py --json            # M4+: BMAD planning/implementation artifacts
python3 scripts/verify_order.py --json           # M4+: PATH_CONTRACT hash chain, Gate-D, <60-line check
python3 scripts/ralph_loop.py --verify --json    # M4+: immutable PRD.md, append-only progress.txt
python3 -m unittest discover -s tests -v         # All unit & integration tests
bash bin/install-harnesses.sh --target all --dry-run --json  # M5+: multi-harness installer check
```

## Governance & Attribution
- Aliases: `CLAUDE.md` and `GEMINI.md` are 1-line pointers to this file.
- License & Provenance: MIT (`LICENSE` retains `Copyright (c) 2026 Graphed Inc.`); see `NOTICE.md` for upstream commit & bundled third-party asset notices.

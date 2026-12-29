# 00_foundation — Upstream Fork, Portability Fixes & RIG Foundation

## Job
Verify upstream fork provenance (`graphed-inc/marketing-skills` @ `5923de4242eae788e0da068e6917368080247cae`), dual-copyright MIT `LICENSE` + `NOTICE.md`, Linux `sips` portability fallbacks, root `AGENTS.md` (<60 lines) + 1-line `CLAUDE.md`/`GEMINI.md` aliases, `rig.pack.v1` `pack.json`, and 24-skill registry parity.

## Inputs
- `LICENSE`, `NOTICE.md`, `AGENTS.md`, `CLAUDE.md`, `GEMINI.md`, `pack.json`
- `index.json`, `catalog-copy.json`, `skills/**`, `scaffold/**`, `plugins/**`
- `scripts/validate_registry.py`, `tests/test_registry.py`

## Outputs
- `ralph/layers/00_foundation/out/output.json` (chained from `prev_hash: "genesis"`)
- `ralph/layers/00_foundation/out/check.md` (line 1 strictly `pass`)

## Check
`PYTHONDONTWRITEBYTECODE=1 python3 scripts/validate_registry.py --json && PYTHONDONTWRITEBYTECODE=1 python3 -m unittest tests/test_registry.py -v`

## Human Gate
Gate-D drafts-only invariant (`gate_d.send_executed = false`, `DRAFT_ONLY_AWAITING_APPROVAL`). No remote push or outward action occurs without explicit `APPROVE <run_id>`.

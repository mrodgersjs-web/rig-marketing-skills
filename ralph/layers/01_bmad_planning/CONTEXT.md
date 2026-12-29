# 01_bmad_planning — BMAD Estate Planning, Architecture & Readiness

## Job
Verify `_bmad/config.yaml`, `_bmad/workflows/marketing-skills-delivery.yaml`, all 5 BMAD planning artifacts (`product-brief.md`, `prd.md`, `architecture.md`, `epics-and-stories.md`, `implementation-readiness-report.md`), honest `_bmad-output/implementation-artifacts/sprint-status.yaml`, and 100% `GOAL`/`FR`/`NFR`/`EPIC`/`STORY` traceability via pure-stdlib `scripts/verify_bmad.py`.

## Inputs
- `_bmad/config.yaml`, `_bmad/workflows/marketing-skills-delivery.yaml`
- `_bmad-output/planning-artifacts/*.md`
- `_bmad-output/implementation-artifacts/sprint-status.yaml`
- `ralph/layers/00_foundation/out/output.json` (full canonical `chain_hash`)

## Outputs
- `ralph/layers/01_bmad_planning/out/output.json` (chained from `00_foundation` full canonical `chain_hash` with self-verifying `payload_hash`)
- `ralph/layers/01_bmad_planning/out/check.md` (line 1 strictly `pass`)

## Check
`PYTHONDONTWRITEBYTECODE=1 python3 scripts/verify_bmad.py --json`

## Human Gate
Gate-D drafts-only invariant (`gate_d.send_executed = false`, `DRAFT_ONLY_AWAITING_APPROVAL`) and strict `Verdict: READY` readiness sign-off.

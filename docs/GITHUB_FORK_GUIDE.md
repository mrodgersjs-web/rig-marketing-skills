# GitHub Fork & Safe Publish Guide (`mrodgersjs-web/rig-marketing-skills`)

This guide documents upstream provenance, the **hard collision guard** protecting `mrodgersjs-web/marketing-skills`, and the Gate-D dormant publish workflow for `bin/publish-github-fork.sh`.

---

## 1. Upstream Provenance & Remote Topology

| Remote | Repository | Role |
|---|---|---|
| `upstream` | `https://github.com/graphed-inc/marketing-skills.git` | Upstream MIT baseline pinned at commit `5923de4242eae788e0da068e6917368080247cae` (24 marketing skills + `scaffold/` `base@0.2.0` + `plugins/`). |
| `origin` | `https://github.com/mrodgersjs-web/rig-marketing-skills.git` | Rodgers Intelligence Group LLC fork extending upstream to **25 skills**, **14 RIG products**, **16 verticals / 48 Proposed USD packages**, **7 specialist Grokobots**, hard Gate-D drafts-only governance, BMAD Estate, Ralph Loop Pro, and 4-harness packaging. |

License & attribution:
- [`LICENSE`](../LICENSE) preserves dual MIT copyright (`Graphed Inc.` + `Rodgers Intelligence Group LLC`).
- [`NOTICE.md`](../NOTICE.md) documents upstream provenance and third-party notices.

---

## 2. CRITICAL COLLISION GUARD — NEVER Target `mrodgersjs-web/marketing-skills`

> **WARNING**: `mrodgersjs-web/marketing-skills` **ALREADY EXISTS** on GitHub as an unrelated public fork of `kostja94/marketing-skills`. Overwriting or force-pushing to it would destroy an existing repository!

`bin/publish-github-fork.sh` enforces a **hard fail-closed collision guard** BEFORE `--dry-run` or `--approve`. It normalizes URLs, casing, `.git` suffixes, trailing slashes, and configured `git remote` URLs and refuses ALL of the following with exit code `1` (`REPO_COLLISION_FORBIDDEN`, `gate_d.send_executed: false`):
- `mrodgersjs-web/marketing-skills` (and uppercase, `.git`, `/`, `https://github.com/...`, `git@github.com:...`, `ssh://...` variants)
- `graphed-inc/marketing-skills` (upstream protection)
- `kostja94/marketing-skills` (unrelated upstream protection)
- bare `marketing-skills`

---

## 3. Remote Sandbox Boundary Note

This repository was built, verified, and committed locally in `/home/antigravity/rig-marketing-skills` inside a remote sandbox unattached to an Antigravity GitHub project. Accordingly:
- No automated script or test pushes remotely to GitHub (`gate_d.send_executed: false`).
- `bin/publish-github-fork.sh` remains **dormant** in automated runs and emits the exact manual commands for you to execute on your authenticated workstation.

---

## 4. Gate-D Dormant Publish Workflow (`bin/publish-github-fork.sh`)

### Step 1: Dry-Run Preview (Exit `0`, Zero Remote Mutation)

```bash
bin/publish-github-fork.sh --dry-run --repo mrodgersjs-web/rig-marketing-skills --json
```

Returns `status: "PASS"`, `mode: "dry_run"`, `collision_guard_passed: true`, `gate_d.status: "DRAFT_ONLY_AWAITING_APPROVAL"`, `gate_d.send_executed: false`, and the exact `planned_commands`.

### Step 2: Live Attempt Without Approval (Gate-D HOLD — Exit `2`)

```bash
bin/publish-github-fork.sh --repo mrodgersjs-web/rig-marketing-skills --json
```

Exits `2` with `gate_d.status: "HELD_REQUIRES_APPROVAL"`, `gate_d.send_executed: false`, and prints the required exact approval phrase `APPROVE <run_id>`.

### Step 3: Zero-Bypass Enforcement (Exit `1`)

Attempting any bypass flag (`--yes`, `-y`, `--force`, `-f`, `--bypass-gate-d`, `--skip-gate-d`, `--no-gate-d`, `--auto-approve`, `--live`) or bypass environment variable (`GATE_D_BYPASS=1`, `RIG_GATE_D=off`, `ACTUATOR_LIVE=true`, `PAUSER_LIVE=true`, `SEO_REFRESH_APPLY=true`, `ALLOW_AUTO_SEND=true`, `GATE_D_DISABLE=1`) is immediately rejected with exit `1`, `error_code: "GATE_D_BYPASS_FORBIDDEN"`, and `gate_d.send_executed: false`.

### Step 4: Exact Typed Approval Verification (Dormant — Exit `0`)

```bash
bin/publish-github-fork.sh \
  --repo mrodgersjs-web/rig-marketing-skills \
  --run-id "publish-rig-20261229" \
  --approve "APPROVE publish-rig-20261229" \
  --json
```

- Uses constant-time comparison (`hmac.compare_digest`) with zero case or whitespace leniency.
- Mismatched, lowercase, or padded phrases fail with exit `1` (`REJECTED_APPROVAL`).
- Exact match exits `0` with `gate_d.status: "APPROVED_READY_FOR_EXECUTION"`, `execution_status: "UNAVAILABLE"`, and `gate_d.send_executed: false`.

### Step 5: Manual Workstation Publish

After verifying all 5 validators and the full `unittest` suite pass locally, run on your authenticated workstation:

```bash
gh repo create mrodgersjs-web/rig-marketing-skills --public \
  --description "RIG Grokobot Marketing Skills (fork of graphed-inc/marketing-skills)"
git remote set-url origin https://github.com/mrodgersjs-web/rig-marketing-skills.git
git push -u origin main
```

---

## 5. Syncing Upstream Changes Safely

```bash
git fetch upstream
git log --oneline main..upstream/main
# Review changes before merging; preserve LICENSE, NOTICE.md, Linux sips fixes,
# products/, grokobot/, _bmad/, ralph/, adapters/, and re-namespaced manifests.
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_registry.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_products.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/verify_bmad.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/verify_order.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/ralph_loop.py --verify --json
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p "test_*.py" -v
```

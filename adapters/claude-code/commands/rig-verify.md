---
description: Run all canonical RIG validators, unit test suites, and multi-harness installation verifiers.
argument-hint: "[--target all|antigravity|aside|claude-code|agentsroom|cloud-room|codex]"
---

# `/rig-verify` — Full Repository & Multi-Harness Verification

Run all deterministic validators, Ralph/BMAD governance checks, and harness installation checks (with `PYTHONDONTWRITEBYTECODE=1` so zero `__pycache__` artifacts are left behind):

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_registry.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/validate_products.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/verify_bmad.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/verify_order.py --json
PYTHONDONTWRITEBYTECODE=1 python3 -B scripts/ralph_loop.py --verify --json
PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p "test_*.py" -v
bin/install-harnesses.sh --target "${1:-all}" --verify --json
bin/publish-github-fork.sh --dry-run --json
```

Every command must exit `0` (`PASS`) and report `gate_d.send_executed: false` where applicable.

#!/usr/bin/env python3
"""rig.pack.v1 runnable entrypoint for the `grokobot-marketing` skill."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Sequence

sys.dont_write_bytecode = True


def _is_valid_repo_root(cand: Path) -> bool:
    try:
        if ".." in cand.parts:
            return False
        if cand.is_symlink():
            return False
        return (
            cand.is_dir()
            and (cand / "grokobot").is_dir()
            and (cand / "grokobot" / "cli.py").is_file()
            and (cand / "products").is_dir()
        )
    except (OSError, ValueError):
        return False


def _discover_repo_root() -> Path | None:
    env_val = os.environ.get("RIG_MARKETING_SKILLS_ROOT")
    if env_val is not None and env_val != "":
        if "\x00" in env_val:
            return None
        try:
            stripped_env = env_val.rstrip("/") or env_val
            if os.path.islink(stripped_env):
                return None
            env_cand = Path(env_val)
        except (OSError, ValueError):
            return None
        return env_cand.resolve() if _is_valid_repo_root(env_cand) else None

    checkout_cand = Path(__file__).resolve().parent.parent.parent
    if _is_valid_repo_root(checkout_cand):
        return checkout_cand

    meta_path = Path(__file__).resolve().parent / "routing-metadata.json"
    try:
        if meta_path.is_file() and not meta_path.is_symlink():
            raw_meta = meta_path.read_text(encoding="utf-8")
            if "\x00" not in raw_meta:
                def _reject_constants(tok: str) -> Any:
                    raise ValueError(f"Invalid JSON constant: {tok}")

                meta = json.loads(raw_meta, parse_constant=_reject_constants)
                if isinstance(meta, dict):
                    src = meta.get("source_root")
                    if isinstance(src, str) and src.strip() and "\x00" not in src:
                        stripped_src = src.rstrip("/") or src
                        if not os.path.islink(stripped_src):
                            src_cand = Path(src)
                            if _is_valid_repo_root(src_cand):
                                return src_cand.resolve()
    except (OSError, ValueError, UnicodeDecodeError):
        return None

    return None


_DISCOVERED_ROOT = _discover_repo_root()
if _DISCOVERED_ROOT is None:
    sys.stdout.write(
        json.dumps(
            {
                "error": (
                    "Unable to locate valid rig-marketing-skills repository root. "
                    "Set RIG_MARKETING_SKILLS_ROOT or reinstall via bin/install-harnesses.sh."
                ),
                "error_code": "REPO_ROOT_NOT_FOUND",
                "gate_d": {
                    "send_executed": False,
                    "status": "BLOCKED_ERROR",
                },
                "status": "FAIL",
            },
            indent=2,
            sort_keys=True,
            ensure_ascii=True,
            allow_nan=False,
        )
        + "\n"
    )
    raise SystemExit(1)

REPO_ROOT = _DISCOVERED_ROOT
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from grokobot.adapters import VALID_BACKENDS  # noqa: E402
from grokobot.common import (  # noqa: E402
    GrokobotError,
    dumps_pretty_json,
    loads_strict_json,
    validate_safe_external_dir,
)
from grokobot.gate_d import detect_bypass_cli_flags  # noqa: E402
from grokobot.runner import (  # noqa: E402
    approve_marketing_run,
    list_bots,
    list_products,
    list_skills,
    route_marketing_goal,
    run_marketing_skill,
)

FORBIDDEN_BYPASS_JSON_KEYS: frozenset[str] = frozenset(
    {
        "yes",
        "force",
        "bypass",
        "bypass_gate_d",
        "gate_d_bypass",
        "disable_gate_d",
        "gate_d_disable",
        "skip_gate_d",
        "no_gate_d",
        "skip_approval",
        "auto_approve",
        "auto_send",
        "allow_auto_send",
        "actuator_live",
        "grokobot_live",
        "pauser_live",
        "seo_refresh_apply",
        "live",
        "unsafe_live",
    }
)


class _SilentArgParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:  # type: ignore[override]
        raise GrokobotError(
            message,
            error_code="CLI_USAGE_ERROR",
            exit_code=1,
            gate_d_status="BLOCKED_INVALID_CLI",
        )


def _check_json_bypass(payload: dict[str, Any]) -> None:
    rejected: list[str] = []

    def _walk(node: Any, prefix: str) -> None:
        if isinstance(node, dict):
            for raw_key, val in node.items():
                key_path = f"{prefix}.{raw_key}" if prefix else str(raw_key)
                if isinstance(raw_key, str):
                    stripped_key = raw_key.strip()
                    norm_key = stripped_key.lstrip("-").lower().replace("-", "_")
                    is_short_flag = stripped_key.lower() in ("-y", "-f")
                    if (
                        norm_key in FORBIDDEN_BYPASS_JSON_KEYS or is_short_flag
                    ) and val not in (False, None, 0, ""):
                        rejected.append(key_path)
                    elif norm_key == "send_executed" and val not in (False, None, 0, ""):
                        rejected.append(f"{key_path}={val!r}")
                    elif norm_key == "rig_gate_d":
                        is_strict = (
                            val is None
                            or val is True
                            or (type(val) is int and val == 1)
                            or (
                                isinstance(val, str)
                                and val.strip().lower() in ("1", "true", "on", "strict", "enabled")
                            )
                        )
                        if not is_strict:
                            rejected.append(f"{key_path}={val!r}")
                _walk(val, key_path)
        elif isinstance(node, list):
            for idx, item in enumerate(node):
                _walk(item, f"{prefix}[{idx}]")

    _walk(payload, "")
    if rejected:
        raise GrokobotError(
            f"Gate-D bypass parameter(s) forbidden in --input JSON: {', '.join(sorted(rejected))}",
            error_code="GATE_D_BYPASS_FORBIDDEN",
            exit_code=1,
            gate_d_status="BLOCKED_BYPASS_ATTEMPT",
            details={"bypass_keys_rejected": sorted(rejected)},
        )


def _require_str(payload: dict[str, Any], key: str) -> str:
    val = payload.get(key)
    if not isinstance(val, str) or not val.strip():
        raise GrokobotError(
            f"Missing or invalid required string field {key!r} in --input JSON",
            error_code="INVALID_INPUT",
        )
    return val


def _optional_str(payload: dict[str, Any], key: str, default: str | None = None) -> str | None:
    if key not in payload or payload[key] is None:
        return default
    val = payload[key]
    if not isinstance(val, str):
        raise GrokobotError(
            f"Field {key!r} in --input JSON must be a string",
            error_code="INVALID_INPUT",
        )
    return val


def _optional_non_empty_str(
    payload: dict[str, Any],
    key: str,
    default: str,
    *,
    error_code: str = "INVALID_INPUT",
) -> str:
    if key not in payload:
        return default
    val = payload[key]
    if not isinstance(val, str) or not val.strip():
        raise GrokobotError(
            f"Field {key!r} in --input JSON must be a non-empty string when provided",
            error_code=error_code,
        )
    return val


def _optional_positive_int(payload: dict[str, Any], key: str, default: int) -> int:
    if key not in payload:
        return default
    val = payload[key]
    if isinstance(val, bool) or not isinstance(val, int) or val < 1:
        raise GrokobotError(
            f"Field {key!r} in --input JSON must be an integer >= 1",
            error_code="INVALID_INPUT",
        )
    return val


def _optional_bool(payload: dict[str, Any], key: str, default: bool = False) -> bool:
    if key not in payload:
        return default
    val = payload[key]
    if not isinstance(val, bool):
        raise GrokobotError(
            f"Field {key!r} in --input JSON must be a boolean",
            error_code="INVALID_INPUT",
        )
    return val


def main(argv: Sequence[str] | None = None) -> int:
    args_list = list(sys.argv[1:] if argv is None else argv)

    bypass_flags = detect_bypass_cli_flags(args_list)
    if bypass_flags:
        sys.stdout.write(
            dumps_pretty_json(
                {
                    "status": "FAIL",
                    "error_code": "GATE_D_BYPASS_FORBIDDEN",
                    "error": f"Gate-D bypass flag(s) forbidden: {', '.join(bypass_flags)}",
                    "gate_d": {
                        "status": "BLOCKED_BYPASS_ATTEMPT",
                        "send_executed": False,
                        "bypass_rejected": True,
                    },
                }
            )
        )
        return 1

    parser = _SilentArgParser(prog="skills/grokobot-marketing/run.py", add_help=False)
    parser.add_argument("--input", required=True, dest="input_json")
    parser.add_argument("--root", default=None)

    try:
        ns = parser.parse_args(args_list)
        root = (
            validate_safe_external_dir(ns.root, field_name="root", must_exist=True)
            if ns.root is not None
            else REPO_ROOT
        )
        parsed = loads_strict_json(ns.input_json, source="--input")
        if not isinstance(parsed, dict):
            raise GrokobotError(
                "--input must be a JSON object",
                error_code="INVALID_INPUT",
            )
        _check_json_bypass(parsed)

        command = _optional_non_empty_str(
            parsed, "command", "run", error_code="INVALID_COMMAND"
        )
        exit_code = 0

        if command == "list-products":
            include_verticals = _optional_bool(parsed, "verticals", False)
            result = list_products(root, include_verticals=include_verticals)
        elif command == "list-skills":
            result = list_skills(
                root,
                product_slug=_optional_str(parsed, "product"),
                theme=_optional_str(parsed, "theme"),
            )
        elif command == "list-bots":
            result = list_bots(root)
        elif command == "route":
            result = route_marketing_goal(
                root,
                product_slug=_require_str(parsed, "product"),
                goal=_require_str(parsed, "goal"),
                vertical=_optional_str(parsed, "vertical"),
                top_k=_optional_positive_int(parsed, "top_k", 5),
            )
        elif command == "run":
            backend_val = _optional_non_empty_str(
                parsed, "backend", "grokobot", error_code="INVALID_BACKEND"
            )
            action_val = _optional_non_empty_str(
                parsed, "action", "draft", error_code="INVALID_ACTION"
            )
            result, exit_code = run_marketing_skill(
                root,
                product_slug=_require_str(parsed, "product"),
                skill_slug=_require_str(parsed, "skill"),
                vertical=_optional_str(parsed, "vertical"),
                goal=_optional_str(parsed, "goal", "") or "",
                backend=backend_val,
                action=action_val,
                out_dir=_optional_str(parsed, "out_dir"),
            )
        elif command == "approve":
            backend_override: str | None = None
            if "backend" in parsed and parsed["backend"] is not None:
                backend_override = _optional_non_empty_str(
                    parsed, "backend", "grokobot", error_code="INVALID_BACKEND"
                )
                if backend_override not in VALID_BACKENDS:
                    raise GrokobotError(
                        f"Unsupported adapter backend: {backend_override!r} (expected one of {', '.join(VALID_BACKENDS)})",
                        error_code="INVALID_BACKEND",
                    )
            result, exit_code = approve_marketing_run(
                root,
                run_dir=_require_str(parsed, "run_dir"),
                phrase=_require_str(parsed, "phrase"),
                approver=_optional_non_empty_str(
                    parsed, "approver", "Human Reviewer", error_code="INVALID_INPUT"
                ),
                backend=backend_override,
            )
        else:
            raise GrokobotError(
                f"Unsupported command in --input JSON: {command!r}",
                error_code="INVALID_COMMAND",
            )

        sys.stdout.write(dumps_pretty_json(result))
        return exit_code

    except GrokobotError as exc:
        sys.stdout.write(
            dumps_pretty_json(
                {
                    "status": "FAIL",
                    "error_code": exc.error_code,
                    "error": exc.message,
                    "details": exc.details,
                    "gate_d": {
                        "status": exc.gate_d_status,
                        "send_executed": False,
                    },
                }
            )
        )
        return exc.exit_code
    except Exception as exc:  # pragma: no cover - defensive fail-closed guard
        sys.stdout.write(
            dumps_pretty_json(
                {
                    "status": "FAIL",
                    "error_code": "INTERNAL_ERROR",
                    "error": str(exc),
                    "gate_d": {
                        "status": "BLOCKED_ERROR",
                        "send_executed": False,
                    },
                }
            )
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

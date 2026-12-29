"""Dual-mode 6-primitive adapter registry (`grokobot` default vs `graphed` passthrough)."""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Mapping

from grokobot.adapters.base import (
    BaseAdapter,
    PrimitivePreflight,
    PrimitiveResult,
    assert_read_only_sql,
)
from grokobot.adapters.graphed_backend import GraphedBackend
from grokobot.adapters.grokobot_backend import GrokobotBackend
from grokobot.common import GrokobotError

VALID_BACKENDS: tuple[str, ...] = ("grokobot", "graphed")


def get_adapter(
    backend: str = "grokobot",
    *,
    env: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] | None = None,
    command_runner: Callable[[list[str]], tuple[int, str, str]] | None = None,
    local_storage_dir: Path | None = None,
) -> BaseAdapter:
    """Instantiate the requested 6-primitive adapter backend."""
    if backend == "grokobot":
        return GrokobotBackend(
            env=env,
            which=which,
            command_runner=command_runner,
            local_storage_dir=local_storage_dir,
        )
    if backend == "graphed":
        return GraphedBackend(
            env=env,
            which=which,
            command_runner=command_runner,
            local_storage_dir=local_storage_dir,
        )
    raise GrokobotError(
        f"Unsupported adapter backend: {backend!r} (expected one of {', '.join(VALID_BACKENDS)})",
        error_code="INVALID_BACKEND",
    )


__all__ = [
    "BaseAdapter",
    "GraphedBackend",
    "GrokobotBackend",
    "PrimitivePreflight",
    "PrimitiveResult",
    "VALID_BACKENDS",
    "assert_read_only_sql",
    "get_adapter",
]

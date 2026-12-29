"""Base interface for Grokobot's 6-primitive dual-mode adapter layer."""

from __future__ import annotations

import os
import re
import shutil
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Literal, Mapping, Sequence

from grokobot import CANONICAL_PRIMITIVES
from grokobot.common import GrokobotError, reject_nul, resolve_safe_child

PreflightStatus = Literal["AVAILABLE", "UNAVAILABLE", "SKIP"]
InvokeStatus = Literal["AVAILABLE", "EXECUTED_FAKE", "UNAVAILABLE", "SKIP"]

READ_ONLY_SQL_PREFIXES: frozenset[str] = frozenset({"SELECT", "WITH", "EXPLAIN", "SHOW"})
FORBIDDEN_SQL_KEYWORDS: frozenset[str] = frozenset(
    {
        "INSERT",
        "UPDATE",
        "DELETE",
        "DROP",
        "ALTER",
        "TRUNCATE",
        "CREATE",
        "GRANT",
        "REVOKE",
        "MERGE",
        "REPLACE",
        "EXEC",
        "EXECUTE",
        "CALL",
        "ATTACH",
        "DETACH",
        "PRAGMA",
        "COPY",
        "VACUUM",
        "LOCK",
    }
)
_SQL_COMMENT_LINE_RE = re.compile(r"--[^\n]*")
_SQL_COMMENT_BLOCK_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
_SQL_STRING_SINGLE_RE = re.compile(r"'(?:''|[^'])*'")
_SQL_WORD_RE = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\b")


def assert_read_only_sql(sql: str) -> str:
    """Strictly validate that a warehouse SQL query is read-only.

    Allows only single-statement SELECT / WITH / EXPLAIN / SHOW queries with
    zero DDL/DML keywords and zero multi-statement semicolons.
    """
    reject_nul(sql, "sql")
    cleaned = _SQL_COMMENT_BLOCK_RE.sub(" ", sql)
    cleaned = _SQL_COMMENT_LINE_RE.sub(" ", cleaned).strip()
    if not cleaned:
        raise GrokobotError(
            "Warehouse SQL query cannot be empty",
            error_code="INVALID_SQL",
        )
    # Strip string literals before checking semicolons and keywords.
    no_strings = _SQL_STRING_SINGLE_RE.sub(" '' ", cleaned)
    # Allow at most one trailing semicolon.
    stripped_tail = no_strings.rstrip()
    if stripped_tail.endswith(";"):
        stripped_tail = stripped_tail[:-1].rstrip()
    if ";" in stripped_tail:
        raise GrokobotError(
            "Multi-statement SQL is forbidden in read-only warehouse adapter",
            error_code="SQL_READ_ONLY_VIOLATION",
        )
    tokens = [tok.upper() for tok in _SQL_WORD_RE.findall(stripped_tail)]
    if not tokens:
        raise GrokobotError(
            "Warehouse SQL query contains no executable statement",
            error_code="INVALID_SQL",
        )
    if tokens[0] not in READ_ONLY_SQL_PREFIXES:
        raise GrokobotError(
            f"Warehouse queries must be read-only ({', '.join(sorted(READ_ONLY_SQL_PREFIXES))}); got {tokens[0]}",
            error_code="SQL_READ_ONLY_VIOLATION",
        )
    forbidden_found = sorted(set(tokens) & FORBIDDEN_SQL_KEYWORDS)
    if forbidden_found:
        raise GrokobotError(
            f"Mutating SQL keyword(s) forbidden in read-only warehouse adapter: {', '.join(forbidden_found)}",
            error_code="SQL_READ_ONLY_VIOLATION",
        )
    return cleaned


@dataclass(frozen=True)
class PrimitivePreflight:
    """Honest preflight status for one of the 6 Graphed primitives."""

    primitive: str
    backend: str
    required: bool
    status: PreflightStatus
    mode: str
    configured_providers: tuple[str, ...]
    missing_requirements: tuple[str, ...]
    detail: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "primitive": self.primitive,
            "backend": self.backend,
            "required": self.required,
            "status": self.status,
            "mode": self.mode,
            "configured_providers": list(self.configured_providers),
            "missing_requirements": list(self.missing_requirements),
            "detail": self.detail,
        }


@dataclass(frozen=True)
class PrimitiveResult:
    """Honest execution result for one primitive operation."""

    primitive: str
    backend: str
    status: InvokeStatus
    send_executed: bool
    data: dict[str, Any]
    reason: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "primitive": self.primitive,
            "backend": self.backend,
            "status": self.status,
            "send_executed": self.send_executed,
            "data": self.data,
            "reason": self.reason,
        }


class BaseAdapter(ABC):
    """Abstract 6-primitive adapter with deterministic DI hooks."""

    backend_name: str = "base"

    def __init__(
        self,
        *,
        env: Mapping[str, str] | None = None,
        which: Callable[[str], str | None] | None = None,
        command_runner: Callable[[list[str]], tuple[int, str, str]] | None = None,
        local_storage_dir: Path | None = None,
    ) -> None:
        self._env: dict[str, str] = dict(os.environ if env is None else env)
        self._which: Callable[[str], str | None] = shutil.which if which is None else which
        self._command_runner = command_runner
        self._local_storage_dir = local_storage_dir
        self._fakes: dict[str, Callable[..., dict[str, Any]]] = {}

    def _has_env(self, key: str) -> bool:
        val = self._env.get(key)
        return isinstance(val, str) and bool(val.strip())

    def set_fake_primitive(
        self,
        primitive: str,
        fn: Callable[..., dict[str, Any]] | None,
    ) -> None:
        if primitive not in CANONICAL_PRIMITIVES:
            raise GrokobotError(
                f"Unknown primitive for fake hook: {primitive!r}",
                error_code="INVALID_PRIMITIVE",
            )
        if fn is None:
            self._fakes.pop(primitive, None)
        else:
            self._fakes[primitive] = fn

    def set_fake_tools(self, fn: Callable[..., dict[str, Any]] | None) -> None:
        self.set_fake_primitive("tools", fn)

    def set_fake_llm(self, fn: Callable[..., dict[str, Any]] | None) -> None:
        self.set_fake_primitive("llm", fn)

    def set_fake_connections(self, fn: Callable[..., dict[str, Any]] | None) -> None:
        self.set_fake_primitive("connections", fn)

    def set_fake_warehouse(self, fn: Callable[..., dict[str, Any]] | None) -> None:
        self.set_fake_primitive("warehouse", fn)

    def set_fake_storage(self, fn: Callable[..., dict[str, Any]] | None) -> None:
        self.set_fake_primitive("storage", fn)

    def set_fake_runtime(self, fn: Callable[..., dict[str, Any]] | None) -> None:
        self.set_fake_primitive("runtime", fn)

    def clear_fakes(self) -> None:
        self._fakes.clear()

    @abstractmethod
    def probe_tools(
        self,
        *,
        required_providers: Sequence[str] = (),
        local_bins: Sequence[str] = (),
        required: bool = True,
    ) -> PrimitivePreflight:
        """Probe tools capability without side effects."""

    @abstractmethod
    def probe_llm(self, *, required: bool = True) -> PrimitivePreflight:
        """Probe LLM capability without side effects."""

    @abstractmethod
    def probe_connections(
        self,
        *,
        toolkits: Sequence[str] = (),
        required: bool = True,
    ) -> PrimitivePreflight:
        """Probe OAuth / MCP connections capability without side effects."""

    @abstractmethod
    def probe_warehouse(self, *, required: bool = True) -> PrimitivePreflight:
        """Probe read-only warehouse capability without side effects."""

    @abstractmethod
    def probe_storage(
        self,
        *,
        require_remote: bool = False,
        required: bool = True,
    ) -> PrimitivePreflight:
        """Probe local or remote storage capability without side effects."""

    @abstractmethod
    def probe_runtime(
        self,
        *,
        require_hosted: bool = False,
        required: bool = True,
    ) -> PrimitivePreflight:
        """Probe local or hosted runtime capability without side effects."""

    def run_tool(
        self,
        tool_id: str,
        payload: dict[str, Any],
        *,
        connection: str | None = None,
    ) -> PrimitiveResult:
        reject_nul(tool_id, "tool_id")
        fake = self._fakes.get("tools")
        if fake is not None:
            result_data = fake(tool_id=tool_id, payload=payload, connection=connection)
            return PrimitiveResult(
                primitive="tools",
                backend=self.backend_name,
                status="EXECUTED_FAKE",
                send_executed=False,
                data=dict(result_data),
                reason="Executed via injected tools fake (zero live network calls).",
            )
        probe = self.probe_tools(required_providers=(tool_id,), required=True)
        return PrimitiveResult(
            primitive="tools",
            backend=self.backend_name,
            status="UNAVAILABLE",
            send_executed=False,
            data={"tool_id": tool_id, "missing_requirements": list(probe.missing_requirements)},
            reason=(
                probe.detail
                if probe.status == "UNAVAILABLE"
                else "External live tool dispatch is disabled in offline pure-stdlib Gate-D runtime."
            ),
        )

    def invoke_llm(
        self,
        *,
        system: str,
        prompt: str,
        model: str | None = None,
    ) -> PrimitiveResult:
        reject_nul(system, "system")
        reject_nul(prompt, "prompt")
        fake = self._fakes.get("llm")
        if fake is not None:
            result_data = fake(system=system, prompt=prompt, model=model)
            return PrimitiveResult(
                primitive="llm",
                backend=self.backend_name,
                status="EXECUTED_FAKE",
                send_executed=False,
                data=dict(result_data),
                reason="Executed via injected LLM fake (zero live network calls).",
            )
        probe = self.probe_llm(required=True)
        return PrimitiveResult(
            primitive="llm",
            backend=self.backend_name,
            status="UNAVAILABLE",
            send_executed=False,
            data={"model": model, "missing_requirements": list(probe.missing_requirements)},
            reason=(
                probe.detail
                if probe.status == "UNAVAILABLE"
                else "External LLM HTTP transport is disabled in offline pure-stdlib Gate-D runtime."
            ),
        )

    def list_connections(self, *, toolkits: Sequence[str] = ()) -> PrimitiveResult:
        fake = self._fakes.get("connections")
        if fake is not None:
            result_data = fake(toolkits=list(toolkits))
            return PrimitiveResult(
                primitive="connections",
                backend=self.backend_name,
                status="EXECUTED_FAKE",
                send_executed=False,
                data=dict(result_data),
                reason="Executed via injected connections fake (zero live network calls).",
            )
        probe = self.probe_connections(toolkits=toolkits, required=True)
        return PrimitiveResult(
            primitive="connections",
            backend=self.backend_name,
            status="UNAVAILABLE",
            send_executed=False,
            data={"toolkits": list(toolkits), "missing_requirements": list(probe.missing_requirements)},
            reason=(
                probe.detail
                if probe.status == "UNAVAILABLE"
                else "External OAuth connection transport is disabled in offline pure-stdlib Gate-D runtime."
            ),
        )

    def query_warehouse(self, sql: str) -> PrimitiveResult:
        cleaned_sql = assert_read_only_sql(sql)
        fake = self._fakes.get("warehouse")
        if fake is not None:
            result_data = fake(sql=cleaned_sql)
            return PrimitiveResult(
                primitive="warehouse",
                backend=self.backend_name,
                status="EXECUTED_FAKE",
                send_executed=False,
                data=dict(result_data),
                reason="Executed read-only SQL via injected warehouse fake.",
            )
        probe = self.probe_warehouse(required=True)
        return PrimitiveResult(
            primitive="warehouse",
            backend=self.backend_name,
            status="UNAVAILABLE",
            send_executed=False,
            data={"sql": cleaned_sql, "missing_requirements": list(probe.missing_requirements)},
            reason=(
                probe.detail
                if probe.status == "UNAVAILABLE"
                else "Live warehouse database driver is not attached in offline pure-stdlib Gate-D runtime."
            ),
        )

    def put_storage(
        self,
        key: str,
        content: bytes,
        *,
        remote: bool = False,
    ) -> PrimitiveResult:
        reject_nul(key, "storage_key")
        fake = self._fakes.get("storage")
        if fake is not None:
            result_data = fake(key=key, content=content, remote=remote)
            return PrimitiveResult(
                primitive="storage",
                backend=self.backend_name,
                status="EXECUTED_FAKE",
                send_executed=False,
                data=dict(result_data),
                reason="Executed via injected storage fake.",
            )
        if not remote and self.backend_name == "grokobot" and self._local_storage_dir is not None:
            self._local_storage_dir.mkdir(parents=True, exist_ok=True)
            target = resolve_safe_child(self._local_storage_dir, key, field_name="storage_key")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
            return PrimitiveResult(
                primitive="storage",
                backend=self.backend_name,
                status="AVAILABLE",
                send_executed=False,
                data={"path": str(target), "bytes": len(content)},
                reason="Stored artifact in local Gate-D draft storage.",
            )
        probe = self.probe_storage(require_remote=remote, required=True)
        return PrimitiveResult(
            primitive="storage",
            backend=self.backend_name,
            status="UNAVAILABLE",
            send_executed=False,
            data={"key": key, "missing_requirements": list(probe.missing_requirements)},
            reason=(
                probe.detail
                if probe.status == "UNAVAILABLE"
                else "Remote S3 object upload is disabled in offline pure-stdlib Gate-D runtime."
            ),
        )

    def runtime_info(self, *, require_hosted: bool = False) -> PrimitiveResult:
        fake = self._fakes.get("runtime")
        if fake is not None:
            result_data = fake(require_hosted=require_hosted)
            return PrimitiveResult(
                primitive="runtime",
                backend=self.backend_name,
                status="EXECUTED_FAKE",
                send_executed=False,
                data=dict(result_data),
                reason="Executed via injected runtime fake.",
            )
        probe = self.probe_runtime(require_hosted=require_hosted, required=True)
        return PrimitiveResult(
            primitive="runtime",
            backend=self.backend_name,
            status="AVAILABLE" if probe.status == "AVAILABLE" else "UNAVAILABLE",
            send_executed=False,
            data={"mode": probe.mode, "missing_requirements": list(probe.missing_requirements)},
            reason=probe.detail,
        )

    def preflight_skill(
        self,
        skill_meta: Mapping[str, Any],
        *,
        action: str,
    ) -> dict[str, Any]:
        """Run honest read-only preflight across all 6 canonical primitives."""
        reqs = skill_meta.get("primitive_requirements", {})
        tools_req = reqs.get("tools", {})
        llm_req = reqs.get("llm", {})
        conn_req = reqs.get("connections", {})
        wh_req = reqs.get("warehouse", {})
        stor_req = reqs.get("storage", {})
        rt_req = reqs.get("runtime", {})

        is_outward = action not in ("read", "draft")
        tools_probe = self.probe_tools(
            required_providers=tools_req.get("providers", ()),
            local_bins=tools_req.get("local_bins", ()),
            required=bool(tools_req.get("required", False)),
        )
        llm_probe = self.probe_llm(required=bool(llm_req.get("required", False)))
        conn_probe = self.probe_connections(
            toolkits=conn_req.get("toolkits", ()),
            required=bool(conn_req.get("required", False) or (is_outward and conn_req.get("toolkits"))),
        )
        wh_probe = self.probe_warehouse(required=bool(wh_req.get("required", False)))
        stor_probe = self.probe_storage(
            require_remote=bool(stor_req.get("require_remote", False)),
            required=bool(stor_req.get("required", False)),
        )
        rt_probe = self.probe_runtime(
            require_hosted=bool(rt_req.get("require_hosted", False)),
            required=bool(rt_req.get("required", False) or self.backend_name == "graphed"),
        )

        probes = {
            "tools": tools_probe,
            "llm": llm_probe,
            "connections": conn_probe,
            "warehouse": wh_probe,
            "storage": stor_probe,
            "runtime": rt_probe,
        }

        missing: list[str] = []
        any_unavailable = False
        any_available = False
        for name in CANONICAL_PRIMITIVES:
            probe = probes[name]
            if probe.status == "UNAVAILABLE":
                any_unavailable = True
                for item in probe.missing_requirements:
                    if item not in missing:
                        missing.append(item)
            elif probe.status == "AVAILABLE":
                any_available = True

        if any_unavailable:
            overall_status = "UNAVAILABLE"
        elif any_available:
            overall_status = "AVAILABLE"
        else:
            overall_status = "SKIP"

        return {
            "backend": self.backend_name,
            "skill": str(skill_meta.get("slug", "")),
            "portability_tier": skill_meta.get("portability_tier"),
            "action": action,
            "overall_status": overall_status,
            "skip_is_not_pass": True,
            "missing_requirements": missing,
            "primitives": {name: probes[name].to_dict() for name in CANONICAL_PRIMITIVES},
        }

"""Upstream Graphed CLI/SDK passthrough 6-primitive adapter."""

from __future__ import annotations

from typing import Sequence

from grokobot.adapters.base import BaseAdapter, PrimitivePreflight

GRAPHED_STORAGE_ENVS: tuple[str, ...] = (
    "GRAPHED_STORAGE_ENDPOINT",
    "GRAPHED_STORAGE_BUCKET",
    "GRAPHED_STORAGE_ACCESS_KEY_ID",
    "GRAPHED_STORAGE_SECRET_ACCESS_KEY",
)


class GraphedBackend(BaseAdapter):
    """Upstream Graphed CLI passthrough backend with honest UNAVAILABLE reporting."""

    backend_name = "graphed"

    def _graphed_cli_path(self) -> str | None:
        return self._which("graphed")

    def _graphed_token_key(self) -> str | None:
        for key in ("GRAPHED_TOKEN", "GRAPHED_CLI_TOKEN", "GRAPHED_API_KEY"):
            if self._has_env(key):
                return key
        return None

    def probe_tools(
        self,
        *,
        required_providers: Sequence[str] = (),
        local_bins: Sequence[str] = (),
        required: bool = True,
    ) -> PrimitivePreflight:
        if "tools" in self._fakes:
            return PrimitivePreflight(
                primitive="tools",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="injected_fake",
                configured_providers=("fake_graphed_tools",),
                missing_requirements=(),
                detail="Graphed tools satisfied via injected test fake.",
            )
        if not required and not required_providers:
            return PrimitivePreflight(
                primitive="tools",
                backend=self.backend_name,
                required=False,
                status="SKIP",
                mode="not_required",
                configured_providers=(),
                missing_requirements=(),
                detail="Graphed tools not required for this skill.",
            )
        cli = self._graphed_cli_path()
        tok = self._graphed_token_key()
        configured: list[str] = []
        missing: list[str] = []
        if cli:
            configured.append(f"cli:{cli}")
        else:
            missing.append("bin:graphed")
        if tok:
            configured.append(tok)
        else:
            missing.append("GRAPHED_TOKEN")
        if not missing:
            return PrimitivePreflight(
                primitive="tools",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="graphed_cli_passthrough",
                configured_providers=tuple(configured),
                missing_requirements=(),
                detail="Graphed CLI and token present for graphed tools passthrough.",
            )
        return PrimitivePreflight(
            primitive="tools",
            backend=self.backend_name,
            required=required,
            status="UNAVAILABLE" if required else "SKIP",
            mode="graphed_cli_passthrough",
            configured_providers=tuple(configured),
            missing_requirements=tuple(missing),
            detail=(
                "Graphed tools unavailable: install the `graphed` CLI and set GRAPHED_TOKEN "
                f"(missing: {', '.join(missing)})."
            ),
        )

    def probe_llm(self, *, required: bool = True) -> PrimitivePreflight:
        if "llm" in self._fakes:
            return PrimitivePreflight(
                primitive="llm",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="injected_fake",
                configured_providers=("fake_graphed_llm",),
                missing_requirements=(),
                detail="Graphed LLM proxy satisfied via injected test fake.",
            )
        if not required:
            return PrimitivePreflight(
                primitive="llm",
                backend=self.backend_name,
                required=False,
                status="SKIP",
                mode="not_required",
                configured_providers=(),
                missing_requirements=(),
                detail="Graphed LLM proxy not required for this skill.",
            )
        tok = self._graphed_token_key() or ("GRAPHED_LLM_KEY" if self._has_env("GRAPHED_LLM_KEY") else None)
        url_key = "GRAPHED_TOOLS_URL" if self._has_env("GRAPHED_TOOLS_URL") else (
            "GRAPHED_API_URL" if self._has_env("GRAPHED_API_URL") else None
        )
        configured: list[str] = []
        missing: list[str] = []
        if tok:
            configured.append(tok)
        else:
            missing.append("GRAPHED_TOKEN|GRAPHED_LLM_KEY")
        if url_key:
            configured.append(url_key)
        else:
            missing.append("GRAPHED_TOOLS_URL|GRAPHED_API_URL")
        if not missing:
            return PrimitivePreflight(
                primitive="llm",
                backend=self.backend_name,
                required=True,
                status="AVAILABLE",
                mode="graphed_openrouter_proxy",
                configured_providers=tuple(configured),
                missing_requirements=(),
                detail="Graphed OpenRouter LLM proxy credentials detected.",
            )
        return PrimitivePreflight(
            primitive="llm",
            backend=self.backend_name,
            required=True,
            status="UNAVAILABLE",
            mode="graphed_openrouter_proxy",
            configured_providers=tuple(configured),
            missing_requirements=tuple(missing),
            detail=(
                "Graphed LLM proxy unavailable: configure GRAPHED_TOKEN and GRAPHED_API_URL/GRAPHED_TOOLS_URL "
                f"(missing: {', '.join(missing)})."
            ),
        )

    def probe_connections(
        self,
        *,
        toolkits: Sequence[str] = (),
        required: bool = True,
    ) -> PrimitivePreflight:
        if "connections" in self._fakes:
            return PrimitivePreflight(
                primitive="connections",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="injected_fake",
                configured_providers=("fake_graphed_connections",),
                missing_requirements=(),
                detail="Graphed connections satisfied via injected test fake.",
            )
        if not required and not toolkits:
            return PrimitivePreflight(
                primitive="connections",
                backend=self.backend_name,
                required=False,
                status="SKIP",
                mode="not_required",
                configured_providers=(),
                missing_requirements=(),
                detail="Graphed connections not required for this skill.",
            )
        cli = self._graphed_cli_path()
        tok = self._graphed_token_key()
        configured: list[str] = []
        missing: list[str] = []
        if cli:
            configured.append(f"cli:{cli}")
        else:
            missing.append("bin:graphed")
        if tok:
            configured.append(tok)
        else:
            missing.append("GRAPHED_TOKEN")
        conn_ids = [
            k
            for k in ("GRAPHED_CONNECTION_ID", "META_CONNECTION_ID", "GOOGLE_ADS_CONNECTION_ID")
            if self._has_env(k)
        ]
        if conn_ids:
            configured.extend(conn_ids)
        else:
            missing.append("GRAPHED_CONNECTION_ID")

        if not missing:
            return PrimitivePreflight(
                primitive="connections",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="graphed_connections",
                configured_providers=tuple(configured),
                missing_requirements=(),
                detail="Graphed CLI, token, and connection ID configured.",
            )
        return PrimitivePreflight(
            primitive="connections",
            backend=self.backend_name,
            required=required,
            status="UNAVAILABLE" if required else "SKIP",
            mode="graphed_connections",
            configured_providers=tuple(configured),
            missing_requirements=tuple(missing),
            detail=(
                "Graphed OAuth connections unavailable: install `graphed`, authenticate, and set connection IDs "
                f"(missing: {', '.join(missing)})."
            ),
        )

    def probe_warehouse(self, *, required: bool = True) -> PrimitivePreflight:
        if "warehouse" in self._fakes:
            return PrimitivePreflight(
                primitive="warehouse",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="injected_fake",
                configured_providers=("fake_graphed_warehouse",),
                missing_requirements=(),
                detail="Graphed warehouse satisfied via injected test fake.",
            )
        if not required:
            return PrimitivePreflight(
                primitive="warehouse",
                backend=self.backend_name,
                required=False,
                status="SKIP",
                mode="not_required",
                configured_providers=(),
                missing_requirements=(),
                detail="Graphed warehouse not required for this skill.",
            )
        configured: list[str] = []
        missing: list[str] = []
        if self._has_env("GRAPHED_WAREHOUSE_URL"):
            configured.append("GRAPHED_WAREHOUSE_URL")
        else:
            missing.append("GRAPHED_WAREHOUSE_URL")
        tok = self._graphed_token_key()
        cli = self._graphed_cli_path()
        if tok:
            configured.append(tok)
        elif cli:
            configured.append(f"cli:{cli}")
        else:
            missing.append("GRAPHED_TOKEN|bin:graphed")
        if not missing:
            return PrimitivePreflight(
                primitive="warehouse",
                backend=self.backend_name,
                required=True,
                status="AVAILABLE",
                mode="graphed_warehouse",
                configured_providers=tuple(configured),
                missing_requirements=(),
                detail="Graphed warehouse credentials present.",
            )
        return PrimitivePreflight(
            primitive="warehouse",
            backend=self.backend_name,
            required=True,
            status="UNAVAILABLE",
            mode="graphed_warehouse",
            configured_providers=tuple(configured),
            missing_requirements=tuple(missing),
            detail=(
                "Graphed warehouse unavailable: configure GRAPHED_WAREHOUSE_URL and GRAPHED_TOKEN "
                f"(missing: {', '.join(missing)})."
            ),
        )

    def probe_storage(
        self,
        *,
        require_remote: bool = False,
        required: bool = True,
    ) -> PrimitivePreflight:
        if "storage" in self._fakes:
            return PrimitivePreflight(
                primitive="storage",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="injected_fake",
                configured_providers=("fake_graphed_storage",),
                missing_requirements=(),
                detail="Graphed storage satisfied via injected test fake.",
            )
        if not required:
            return PrimitivePreflight(
                primitive="storage",
                backend=self.backend_name,
                required=False,
                status="SKIP",
                mode="not_required",
                configured_providers=(),
                missing_requirements=(),
                detail="Graphed project storage not required for this skill.",
            )
        present = [k for k in GRAPHED_STORAGE_ENVS if self._has_env(k)]
        missing = [k for k in GRAPHED_STORAGE_ENVS if k not in present]
        if not missing:
            return PrimitivePreflight(
                primitive="storage",
                backend=self.backend_name,
                required=True,
                status="AVAILABLE",
                mode="graphed_s3_storage",
                configured_providers=tuple(present),
                missing_requirements=(),
                detail="Graphed S3 storage environment variables configured.",
            )
        return PrimitivePreflight(
            primitive="storage",
            backend=self.backend_name,
            required=True,
            status="UNAVAILABLE",
            mode="graphed_s3_storage",
            configured_providers=tuple(present),
            missing_requirements=tuple(missing),
            detail=(
                "Graphed project storage unavailable: export GRAPHED_STORAGE_* credentials "
                f"(missing: {', '.join(missing)})."
            ),
        )

    def probe_runtime(
        self,
        *,
        require_hosted: bool = False,
        required: bool = True,
    ) -> PrimitivePreflight:
        if "runtime" in self._fakes:
            return PrimitivePreflight(
                primitive="runtime",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="injected_fake",
                configured_providers=("fake_graphed_runtime",),
                missing_requirements=(),
                detail="Graphed runtime satisfied via injected test fake.",
            )
        cli = self._graphed_cli_path()
        tok = self._graphed_token_key()
        configured: list[str] = []
        missing: list[str] = []
        if cli:
            configured.append(f"cli:{cli}")
        else:
            missing.append("bin:graphed")
        if tok:
            configured.append(tok)
        else:
            missing.append("GRAPHED_TOKEN")
        if require_hosted:
            if self._has_env("GRAPHED_ACCOUNT") or self._has_env("GRAPHED_PROJECT"):
                configured.append("GRAPHED_PROJECT")
            else:
                missing.append("GRAPHED_ACCOUNT|GRAPHED_PROJECT")
        if not missing:
            return PrimitivePreflight(
                primitive="runtime",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="graphed_hosted_runtime",
                configured_providers=tuple(configured),
                missing_requirements=(),
                detail="Graphed CLI and authentication configured for upstream passthrough.",
            )
        return PrimitivePreflight(
            primitive="runtime",
            backend=self.backend_name,
            required=required,
            status="UNAVAILABLE" if required else "SKIP",
            mode="graphed_hosted_runtime",
            configured_providers=tuple(configured),
            missing_requirements=tuple(missing),
            detail=(
                "Graphed passthrough runtime unavailable: install `graphed` CLI and authenticate with GRAPHED_TOKEN, "
                "or switch to `--backend grokobot` for zero-Graphed local operation "
                f"(missing: {', '.join(missing)})."
            ),
        )

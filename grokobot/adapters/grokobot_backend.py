"""Native Grokobot 6-primitive adapter (zero Graphed account required)."""

from __future__ import annotations

from typing import Sequence

from grokobot.adapters.base import BaseAdapter, PrimitivePreflight

PROVIDER_ENV_REQUIREMENTS: dict[str, tuple[tuple[str, ...], ...]] = {
    "dataforseo": (("DATAFORSEO_LOGIN", "DATAFORSEO_PASSWORD"),),
    "serper": (("SERPER_API_KEY",),),
    "exa": (("EXA_API_KEY",),),
    "apollo": (("APOLLO_API_KEY",),),
    "million-verifier": (("MILLIONVERIFIER_API_KEY",),),
    "apify": (("APIFY_TOKEN",),),
    "fal": (("FAL_KEY",),),
    "kie": (("KIE_API_KEY",), ("OPENAI_API_KEY",)),
    "bytedance": (("BYTEDANCE_API_KEY",), ("SEEDANCE_API_KEY",)),
    "scrapecreators": (("SCRAPECREATORS_API_KEY",),),
    "instantly": (("INSTANTLY_API_KEY",),),
    "leadmagic": (("LEADMAGIC_API_KEY",),),
    "getleads": (("GETLEADS_API_KEY",),),
    "cloro": (("CLORO_API_KEY",),),
    "modal": (("MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET"),),
}

LLM_ENV_KEYS: tuple[str, ...] = (
    "LLM_API_KEY",
    "OPENROUTER_API_KEY",
    "ANTHROPIC_API_KEY",
    "OPENAI_API_KEY",
    "XAI_API_KEY",
    "GROK_CODE_XAI_API_KEY",
    "GEMINI_API_KEY",
)

CONNECTION_TOOLKIT_ENVS: dict[str, tuple[tuple[str, ...], ...]] = {
    "gmail": (("GMAIL_CREDENTIALS_PATH",), ("GMAIL_TOKEN_PATH",)),
    "googlecalendar": (("GOOGLE_CALENDAR_CREDENTIALS",),),
    "metaads": (("META_ACCESS_TOKEN",),),
    "googleads": (("GOOGLE_ADS_SA_KEY_JSON",), ("GOOGLE_ADS_DEVELOPER_TOKEN",)),
    "hubspot": (("HUBSPOT_ACCESS_TOKEN",),),
    "slack": (("SLACK_BOT_TOKEN", "SLACK_APP_TOKEN"),),
    "instantly": (("INSTANTLY_API_KEY",),),
    "meeting-notes": (("FIREFLIES_API_KEY",), ("FATHOM_API_KEY",), ("GRANOLA_API_KEY",)),
}

WAREHOUSE_ENV_KEYS: tuple[str, ...] = (
    "RIG_WAREHOUSE_URL",
    "DATABASE_URL",
    "DUCKDB_PATH",
    "SUPABASE_DB_URL",
    "BIGQUERY_PROJECT",
)

REMOTE_STORAGE_ENV_SETS: tuple[tuple[str, ...], ...] = (
    ("RIG_STORAGE_ENDPOINT", "RIG_STORAGE_BUCKET"),
    ("AWS_S3_BUCKET", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"),
)

HOSTED_RUNTIME_ENV_SETS: tuple[tuple[str, ...], ...] = (
    ("MODAL_TOKEN_ID", "MODAL_TOKEN_SECRET"),
    ("DOCKER_HOST",),
    ("FLY_API_TOKEN",),
    ("GOOGLE_CLOUD_PROJECT",),
)


class GrokobotBackend(BaseAdapter):
    """Default local/MCP Grokobot backend with honest UNAVAILABLE/SKIP reporting."""

    backend_name = "grokobot"

    def _any_env_set_satisfied(
        self,
        env_sets: Sequence[tuple[str, ...]],
    ) -> tuple[bool, list[str]]:
        for req_set in env_sets:
            if all(self._has_env(k) for k in req_set):
                return True, list(req_set)
        return False, []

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
                configured_providers=("fake_tools",),
                missing_requirements=(),
                detail="Tools primitive satisfied via injected test fake.",
            )

        configured: list[str] = []
        missing: list[str] = []

        for binary in local_bins:
            if self._which(binary):
                configured.append(f"bin:{binary}")
            elif required:
                missing.append(f"bin:{binary}")

        for provider in required_providers:
            env_sets = PROVIDER_ENV_REQUIREMENTS.get(provider)
            if env_sets is None:
                missing.append(f"provider:{provider}")
                continue
            ok, matched = self._any_env_set_satisfied(env_sets)
            if ok:
                configured.append(f"{provider}({','.join(matched)})")
            else:
                first_option = "+".join(env_sets[0])
                missing.append(f"{provider}:{first_option}")

        if not required and not required_providers:
            if configured:
                return PrimitivePreflight(
                    primitive="tools",
                    backend=self.backend_name,
                    required=False,
                    status="AVAILABLE",
                    mode="local_cli",
                    configured_providers=tuple(configured),
                    missing_requirements=(),
                    detail="Tier-1 local CLI tools available.",
                )
            return PrimitivePreflight(
                primitive="tools",
                backend=self.backend_name,
                required=False,
                status="SKIP",
                mode="not_required",
                configured_providers=(),
                missing_requirements=(),
                detail="External tool providers not required for this skill.",
            )

        if not missing:
            return PrimitivePreflight(
                primitive="tools",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="direct_vendor_env",
                configured_providers=tuple(configured),
                missing_requirements=(),
                detail="All required direct vendor tool credentials/binaries are present.",
            )

        if not required:
            return PrimitivePreflight(
                primitive="tools",
                backend=self.backend_name,
                required=False,
                status="SKIP",
                mode="optional_unconfigured",
                configured_providers=tuple(configured),
                missing_requirements=tuple(missing),
                detail="Optional external tool providers not configured; skipped.",
            )

        return PrimitivePreflight(
            primitive="tools",
            backend=self.backend_name,
            required=True,
            status="UNAVAILABLE",
            mode="direct_vendor_env",
            configured_providers=tuple(configured),
            missing_requirements=tuple(missing),
            detail=(
                "Required external tool credentials/binaries unavailable: "
                + ", ".join(missing)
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
                configured_providers=("fake_llm",),
                missing_requirements=(),
                detail="LLM primitive satisfied via injected test fake.",
            )
        configured = [k for k in LLM_ENV_KEYS if self._has_env(k)]
        if configured:
            return PrimitivePreflight(
                primitive="llm",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="direct_llm_api",
                configured_providers=tuple(configured),
                missing_requirements=(),
                detail=f"Direct LLM credential(s) detected: {', '.join(configured)}.",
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
                detail="External LLM API not required; deterministic prompt hydration runs locally.",
            )
        return PrimitivePreflight(
            primitive="llm",
            backend=self.backend_name,
            required=True,
            status="UNAVAILABLE",
            mode="direct_llm_api",
            configured_providers=(),
            missing_requirements=("LLM_API_KEY|OPENROUTER_API_KEY|ANTHROPIC_API_KEY|OPENAI_API_KEY|XAI_API_KEY|GEMINI_API_KEY",),
            detail="No direct LLM API key configured (deterministic prompt hydration still produced locally; live LLM inference UNAVAILABLE).",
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
                configured_providers=("fake_connections",),
                missing_requirements=(),
                detail="Connections primitive satisfied via injected test fake.",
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
                detail="External OAuth/MCP connections not required for this skill.",
            )

        configured: list[str] = []
        missing: list[str] = []
        if self._has_env("RIG_MCP_CONNECTIONS_CONFIG"):
            configured.append("RIG_MCP_CONNECTIONS_CONFIG")
        else:
            for tk in toolkits or ("default",):
                env_sets = CONNECTION_TOOLKIT_ENVS.get(tk)
                if env_sets is None:
                    missing.append(f"connection:{tk}")
                    continue
                ok, matched = self._any_env_set_satisfied(env_sets)
                if ok:
                    configured.append(f"{tk}({','.join(matched)})")
                else:
                    missing.append(f"{tk}:{'+'.join(env_sets[0])}")

        if not missing and configured:
            return PrimitivePreflight(
                primitive="connections",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="direct_oauth_or_mcp",
                configured_providers=tuple(configured),
                missing_requirements=(),
                detail="Required connection credentials configured.",
            )
        if not required:
            return PrimitivePreflight(
                primitive="connections",
                backend=self.backend_name,
                required=False,
                status="SKIP",
                mode="optional_unconfigured",
                configured_providers=tuple(configured),
                missing_requirements=tuple(missing),
                detail="Optional external connections unconfigured; skipped.",
            )
        return PrimitivePreflight(
            primitive="connections",
            backend=self.backend_name,
            required=True,
            status="UNAVAILABLE",
            mode="direct_oauth_or_mcp",
            configured_providers=tuple(configured),
            missing_requirements=tuple(missing or ["RIG_MCP_CONNECTIONS_CONFIG"]),
            detail="Required OAuth/MCP connection credentials unavailable: "
            + ", ".join(missing or ["RIG_MCP_CONNECTIONS_CONFIG"]),
        )

    def probe_warehouse(self, *, required: bool = True) -> PrimitivePreflight:
        if "warehouse" in self._fakes:
            return PrimitivePreflight(
                primitive="warehouse",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="injected_fake",
                configured_providers=("fake_warehouse",),
                missing_requirements=(),
                detail="Warehouse primitive satisfied via injected test fake.",
            )
        configured = [k for k in WAREHOUSE_ENV_KEYS if self._has_env(k)]
        if configured:
            return PrimitivePreflight(
                primitive="warehouse",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="read_only_sql",
                configured_providers=tuple(configured),
                missing_requirements=(),
                detail=f"Read-only warehouse configuration detected: {', '.join(configured)}.",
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
                detail="Warehouse SQL connection not required for this skill.",
            )
        return PrimitivePreflight(
            primitive="warehouse",
            backend=self.backend_name,
            required=True,
            status="UNAVAILABLE",
            mode="read_only_sql",
            configured_providers=(),
            missing_requirements=("RIG_WAREHOUSE_URL|DATABASE_URL|DUCKDB_PATH|SUPABASE_DB_URL|BIGQUERY_PROJECT",),
            detail="No read-only warehouse connection configured (Skip != Pass).",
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
                configured_providers=("fake_storage",),
                missing_requirements=(),
                detail="Storage primitive satisfied via injected test fake.",
            )
        if not require_remote:
            loc = str(self._local_storage_dir) if self._local_storage_dir else self._env.get("RIG_STORAGE_DIR", "local_run_dir")
            return PrimitivePreflight(
                primitive="storage",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="local_draft_store",
                configured_providers=(f"local:{loc}",),
                missing_requirements=(),
                detail="Local Gate-D draft and proof packet storage is available.",
            )
        ok, matched = self._any_env_set_satisfied(REMOTE_STORAGE_ENV_SETS)
        if ok:
            return PrimitivePreflight(
                primitive="storage",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="remote_s3",
                configured_providers=tuple(matched),
                missing_requirements=(),
                detail="Remote S3-compatible object storage credentials detected.",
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
                detail="Remote object storage not required; skipped.",
            )
        return PrimitivePreflight(
            primitive="storage",
            backend=self.backend_name,
            required=True,
            status="UNAVAILABLE",
            mode="remote_s3",
            configured_providers=(),
            missing_requirements=("RIG_STORAGE_ENDPOINT+RIG_STORAGE_BUCKET|AWS_S3_BUCKET+AWS_ACCESS_KEY_ID+AWS_SECRET_ACCESS_KEY",),
            detail="Remote object storage required by skill but S3 credentials are not configured.",
        )

    def probe_runtime(
        self,
        *,
        require_hosted: bool = False,
        required: bool = True,
        graphed_only: bool = False,
    ) -> PrimitivePreflight:
        if "runtime" in self._fakes:
            return PrimitivePreflight(
                primitive="runtime",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="injected_fake",
                configured_providers=("fake_runtime",),
                missing_requirements=(),
                detail="Runtime primitive satisfied via injected test fake.",
            )
        if graphed_only:
            return PrimitivePreflight(
                primitive="runtime",
                backend=self.backend_name,
                required=True,
                status="UNAVAILABLE",
                mode="graphed_cli_required",
                configured_providers=(),
                missing_requirements=("bin:graphed", "GRAPHED_TOKEN"),
                detail=(
                    "Skill requires the upstream Graphed CLI/hosted ticket runtime (`graphed tickets open`) "
                    "and is unavailable on the native `grokobot` backend (use `--backend graphed` with "
                    "`bin:graphed` and `GRAPHED_TOKEN` if filing an upstream Graphed platform ticket)."
                ),
            )
        if not require_hosted:
            return PrimitivePreflight(
                primitive="runtime",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="local_stdlib_gate_d",
                configured_providers=("python3.12-stdlib",),
                missing_requirements=(),
                detail="Local pure-stdlib Python 3.12 Gate-D runtime is available.",
            )
        ok, matched = self._any_env_set_satisfied(HOSTED_RUNTIME_ENV_SETS)
        if ok:
            return PrimitivePreflight(
                primitive="runtime",
                backend=self.backend_name,
                required=required,
                status="AVAILABLE",
                mode="hosted_runtime",
                configured_providers=tuple(matched),
                missing_requirements=(),
                detail="Hosted runtime credentials detected.",
            )
        if not required:
            return PrimitivePreflight(
                primitive="runtime",
                backend=self.backend_name,
                required=False,
                status="SKIP",
                mode="not_required",
                configured_providers=(),
                missing_requirements=(),
                detail="Hosted runtime not required; skipped.",
            )
        return PrimitivePreflight(
            primitive="runtime",
            backend=self.backend_name,
            required=True,
            status="UNAVAILABLE",
            mode="hosted_runtime",
            configured_providers=(),
            missing_requirements=("MODAL_TOKEN_ID+MODAL_TOKEN_SECRET|DOCKER_HOST|FLY_API_TOKEN|GOOGLE_CLOUD_PROJECT",),
            detail="Hosted sandbox/app runtime required by skill is not configured.",
        )

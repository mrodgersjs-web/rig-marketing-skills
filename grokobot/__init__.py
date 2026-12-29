"""RIG Grokobot Marketing Runtime — pure Python 3.12 stdlib."""

from __future__ import annotations

__version__ = "1.0.0"

CANONICAL_PRIMITIVES: tuple[str, ...] = (
    "tools",
    "llm",
    "connections",
    "warehouse",
    "storage",
    "runtime",
)

CANONICAL_7_BOTS: tuple[str, ...] = (
    "grokobot-seo",
    "grokobot-ads",
    "grokobot-outbound",
    "grokobot-content",
    "grokobot-social",
    "grokobot-analytics",
    "grokobot-cro",
)

CANONICAL_14_PRODUCTS: tuple[str, ...] = (
    "rig-company-os",
    "rig-bots",
    "rig-factories",
    "rig-studios",
    "strategy-with-mike",
    "rig-web-design",
    "rig-career-services",
    "rig-local-developers",
    "denver-ai-class",
    "transformfit",
    "recruittrek",
    "rungaroo",
    "rig-studios-chrome-extension",
    "rig-oss-suite",
)

CANONICAL_9_THEMES: tuple[str, ...] = (
    "Ads",
    "Analytics",
    "Content",
    "Creative",
    "Outbound",
    "Product",
    "SEO",
    "Social",
    "Video",
)

SAFE_ACTIONS: tuple[str, ...] = ("read", "draft")
HELD_ACTIONS: tuple[str, ...] = (
    "send",
    "publish",
    "spend",
    "mutate",
    "deploy",
    "push",
)
ALL_ACTIONS: tuple[str, ...] = SAFE_ACTIONS + HELD_ACTIONS

__all__ = [
    "__version__",
    "ALL_ACTIONS",
    "CANONICAL_7_BOTS",
    "CANONICAL_9_THEMES",
    "CANONICAL_14_PRODUCTS",
    "CANONICAL_PRIMITIVES",
    "HELD_ACTIONS",
    "SAFE_ACTIONS",
]

"""Hard 6-Stage Gate-D Policy, Product Compliance & SHA-256 Proof Engine."""

from __future__ import annotations

import hmac
import os
import re
import secrets
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

from grokobot import ALL_ACTIONS, HELD_ACTIONS, SAFE_ACTIONS
from grokobot.adapters import VALID_BACKENDS, get_adapter
from grokobot.common import (
    GrokobotError,
    RUN_ID_RE,
    SHA256_HEX_RE,
    assert_dir_has_no_symlinks,
    canonical_json_bytes,
    default_repo_root,
    loads_strict_json,
    reject_nul,
    resolve_safe_child,
    sanitize_single_line,
    sha256_bytes,
    sha256_file,
    utc_now_iso,
    validate_safe_external_dir,
    write_json_no_symlink,
    write_text_no_symlink,
)
from grokobot.context import (
    ProductContext,
    load_bot_roster,
    load_exclusions,
    load_product_context,
    load_skill_entry,
)

FORBIDDEN_BYPASS_FLAGS: frozenset[str] = frozenset(
    {
        "--yes",
        "-y",
        "--force",
        "-f",
        "--bypass",
        "--bypass-gate-d",
        "--skip-gate-d",
        "--no-gate-d",
        "--skip-approval",
        "--auto-approve",
        "--auto-send",
        "--live",
        "--unsafe-live",
    }
)

TRUTHY_BYPASS_ENV_VARS: tuple[str, ...] = (
    "GATE_D_BYPASS",
    "DISABLE_GATE_D",
    "ACTUATOR_LIVE",
    "GROKOBOT_LIVE",
    "PAUSER_LIVE",
    "SEO_REFRESH_APPLY",
    "ALLOW_AUTO_SEND",
    "GATE_D_DISABLE",
)

REQUIRED_SEALED_ARTIFACTS: tuple[str, ...] = (
    "classify.json",
    "dormant.json",
    "hydrated_prompt.md",
    "draft_artifact.md",
    "adapter_preflight.json",
    "request.md",
)

EXTRA_FORBIDDEN_LEAK_TOKENS: tuple[str, ...] = ("benchpep",)

_BUNDLED_SHORT_OPT_RE = re.compile(r"^-[A-Za-z]{2,}$")

_CONFUSABLE_CHAR_MAP = str.maketrans(
    {
        # Cyrillic lowercase & uppercase lookalikes
        "\u0430": "a",  # а
        "\u0410": "A",  # А
        "\u0432": "b",  # в -> b (visual)
        "\u0412": "B",  # В
        "\u0441": "c",  # с
        "\u0421": "C",  # С
        "\u0435": "e",  # е
        "\u0415": "E",  # Е
        "\u0455": "s",  # ѕ
        "\u0405": "S",  # Ѕ
        "\u04bb": "h",  # һ
        "\u04ba": "H",  # Һ
        "\u0456": "i",  # і
        "\u0406": "I",  # І
        "\u0458": "j",  # ј
        "\u0408": "J",  # Ј
        "\u043a": "k",  # к
        "\u041a": "K",  # К
        "\u043c": "m",  # м
        "\u041c": "M",  # М
        "\u043d": "h",  # н
        "\u041d": "H",  # Н
        "\u043e": "o",  # о
        "\u041e": "O",  # О
        "\u0440": "p",  # р
        "\u0420": "P",  # Р
        "\u0442": "t",  # т
        "\u0422": "T",  # Т
        "\u0445": "x",  # х
        "\u0425": "X",  # Х
        "\u0443": "y",  # у
        "\u0423": "Y",  # У
        "\u04cf": "l",  # ӏ
        "\u04c0": "I",  # Ӏ
        "\u0501": "d",  # ԁ
        "\u051d": "w",  # ԝ
        "\u0475": "v",  # ѵ
        "\u0474": "V",  # Ѵ
        "\u0578": "n",  # ո (Armenian)
        "\u0585": "o",  # օ (Armenian)
        # Greek lowercase & uppercase lookalikes
        "\u03b1": "a",  # α
        "\u0391": "A",  # Α
        "\u03b2": "b",  # β
        "\u0392": "B",  # Β
        "\u03b5": "e",  # ε
        "\u0395": "E",  # Ε
        "\u03b6": "z",  # ζ
        "\u0396": "Z",  # Ζ
        "\u03b7": "h",  # η
        "\u0397": "H",  # Η
        "\u03b9": "i",  # ι
        "\u0399": "I",  # Ι
        "\u03ba": "k",  # κ
        "\u039a": "K",  # Κ
        "\u03bc": "u",  # μ
        "\u039c": "M",  # Μ
        "\u03bd": "v",  # ν
        "\u039d": "N",  # Ν
        "\u03bf": "o",  # ο
        "\u039f": "O",  # Ο
        "\u03c1": "p",  # ρ
        "\u03a1": "P",  # Ρ
        "\u03c4": "t",  # τ
        "\u03a4": "T",  # Τ
        "\u03c5": "u",  # υ
        "\u03a5": "Y",  # Υ
        "\u03c7": "x",  # χ
        "\u03a7": "X",  # Χ
        "\u03c2": "c",  # ς
        "\u03f2": "c",  # ϲ
        "\u03f9": "C",  # Ϲ
        # Latin-extended / symbol lookalikes
        "\u0131": "i",  # ı
        "\u0130": "I",  # İ
        "\u017f": "s",  # ſ
        "\u0261": "g",  # ɡ
        "\u0237": "j",  # ȷ
        "\u2113": "l",  # ℓ
        # Hyphen lookalikes (preserve U+2013 en-dash & U+2014 em-dash as clause delimiters)
        "\u2010": "-",
        "\u2011": "-",
        "\u2212": "-",
    }
)


def _fold_diacritics_and_confusables(text: str) -> str:
    """Fold combining diacritics and common Cyrillic/Greek/Latin-ext homoglyphs to ASCII."""
    decomposed = unicodedata.normalize("NFKD", text)
    stripped = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return stripped.translate(_CONFUSABLE_CHAR_MAP)


_CLAUSE_DELIM_RE = re.compile(r"[,;.:!?\n\r\x1c\x1d\x1e\u0085\u2028\u2029\u2014\u2013()]")
_PIVOT_WORD_RE = re.compile(
    r"\b(?:but|instead|however|except|actually|rather)\b",
    re.IGNORECASE,
)
_AND_SPLIT_RE = re.compile(r"\band\b", re.IGNORECASE)
_FILLER_NEGATION_RE = re.compile(
    r"\b(?:no\s+(?:hesitation|delay|problem|doubt|review\s+needed|worries|question|surprise)|"
    r"zero\s+(?:delay|fluff|effort|manual\s+steps|friction|wait)|"
    r"(?:don't|do\s+not)\s+(?:wait|delay|hesitate|forget|fail|neglect|miss)|"
    r"never\s+(?:hesitate|delay|fail)|"
    r"not\s+afraid|"
    r"not\s+slow|never\s+wait)\b",
    re.IGNORECASE,
)
_RHETORICAL_WHY_NOT_RE = re.compile(
    r"\bwhy\s+(?:not|don't|wouldn't|shouldn't|won't|can't|avoid|forbid|ban|prohibit|exclude|disallow|refuse|skip|stop|prevent)\b",
    re.IGNORECASE,
)
_REQUEST_LINE_BREAK_RE = re.compile(r"(\r\n|[\n\r\v\f\x1c\x1d\x1e\u0085\u2028\u2029])")
_SENTENCE_DELIM_RE = re.compile(r"[;.:!?\n\r\x1c\x1d\x1e\u0085\u2028\u2029\u2014\u2013()]")
_NEGATED_AFFILIATION_SERIES_RE = re.compile(
    r"\b(?:not|never|neither|no|isn't|aren't)\s+"
    r"(?:(?:affiliated\s+with|endorsed\s+by|sponsored\s+by|approved\s+by|certified\s+by)"
    r"(?:\s*,\s*(?:(?:or|nor)\s+)?|\s+(?:or|nor)\s+)){1,3}$",
    re.IGNORECASE,
)
_NEGATION_CUE_RE = re.compile(
    r"\b(?:"
    r"zero|no|none|neither|without|never|not|"
    r"don't|doesn't|didn't|won't|wouldn't|can't|cannot|couldn't|shouldn't|mustn't|isn't|aren't|"
    r"avoid(?:ed|s|ing)?|forbid(?:den|s|ding)?|ban(?:ned|s|ning)?|"
    r"exclude(?:d|s|ing)?|prohibit(?:ed|s|ing)?|disallow(?:ed|s|ing)?|"
    r"refuse(?:d|s|ing)?|reject(?:ed|s|ing)?|block(?:ed|s|ing)?|prevent(?:ed|s|ing)?|"
    r"stop(?:ped|s|ping)?|"
    r"ignore(?:d|s|ing)?|bypass(?:ed|es|ing)?|skip(?:ped|s|ping)?|forget(?:s|ting)?|forgot(?:ten)?|"
    r"cease(?:d|s|ing)?|quit(?:ting|s)?|overrid(?:e|es|den|ing)|"
    r"cancel(?:ed|led|s|ing|ling)?|abandon(?:ed|s|ing)?|"
    r"(?:"
    r"lift(?:ed|s|ing)?|"
    r"omit(?:s|ted|ting)?|"
    r"drop(?:s|ped|ping)?|"
    r"remov(?:e|ed|es|ing)|"
    r"delet(?:e|ed|es|ing)|"
    r"disabl(?:e|ed|es|ing)|"
    r"end(?:ed|s|ing)?|"
    r"und(?:o|oes|oing|id|one)|"
    r"revok(?:e|ed|es|ing)|"
    r"revers(?:e|ed|es|ing)|"
    r"suspend(?:ed|s|ing)?|"
    r"waiv(?:e|ed|es|ing)|"
    r"repeal(?:ed|s|ing)?|"
    r"eliminat(?:e|ed|es|ing)|"
    r"abolish(?:ed|es|ing)?|"
    r"rescind(?:ed|s|ing)?|"
    r"terminat(?:e|ed|es|ing)|"
    r"scrap(?:s|ped|ping)?|"
    r"ditch(?:ed|es|ing)?|"
    r"turn(?:ed|s|ing)?\s+off|"
    r"switch(?:ed|es|ing)?\s+off|"
    r"nullif(?:y|ies|ied|ying)"
    r")(?=\s+(?:(?:the|a|an|our|your|their|all|any|this|that|strict|current|existing)\s+){0,2}"
    r"(?:(?:policy|rule|requirement|restriction|lock|guardrail)\s+(?:of|against|on)\s+)?"
    r"(?:ban|banning|prohibition|prohibiting|avoiding|avoidance|forbidding|excluding|"
    r"disallowing|refusing|blocking|preventing|no|zero|never|not|without)\b)"
    r")\b",
    re.IGNORECASE,
)
_AFFIRMATIVE_ACTION_VERB_RE = re.compile(
    r"\b(?:install|add|inject|enable|embed|target|promise|promote|claim|announce|"
    r"publish|write|invent|fabricate|create|use|deploy|send|auto-send|recruit)\b",
    re.IGNORECASE,
)
_MODAL_NEG_PREFIX_RE = re.compile(
    r"^(?:never|(?:do|does|must|will|should)\s+not|don't|doesn't|mustn't|cannot|can't|won't|shouldn't)$",
    re.IGNORECASE,
)
_MODAL_NEG_TRAILING_RE = re.compile(
    r"\b(?:never|(?:do|does|must|will|should)\s+not|don't|doesn't|mustn't|cannot|can't|won't|shouldn't)\s+$",
    re.IGNORECASE,
)
_LEADING_BASE_VERB_RE = re.compile(
    r"^(?:install|embed|inject|add|load|enable|deploy|configure|set\s*up|"
    r"target|recruit|market|collect|guarantee|promise|"
    r"omit|remove|drop|hide|strip|delete|skip|suppress|present|portray|claim|attribute|"
    r"leave\s+out|frame|pass\s+off|publish|show|use|buy|purchase|download|"
    r"launch|open|activate|turn\s+on|fabricate|invent|diagnose|cure|treat)\b",
    re.IGNORECASE,
)
_NON_IMPERATIVE_LEADING_RE = re.compile(
    r"^(?:promise\s+of|open\s+(?:store\s+|online\s+)?checkout)\b",
    re.IGNORECASE,
)
_DIRECT_NEGATION_RE = re.compile(
    r"\b(?P<neg>zero|no|neither|without|never|not|avoid(?:ing)?|forbid(?:ding)?|ban(?:ning)?|"
    r"exclude(?:d|s|ing)?|prohibit(?:ed|s|ing)?|disallow(?:ed|ing)?|refuse(?:d|s|ing)?)"
    r"(?P<between>\s+(?:(?:any|a|an|the|our|your|their|all)\s+)?"
    r"(?:(?:using|installing|adding|embedding|injecting|making|writing|running|sending|"
    r"targeting|promising|claiming|publishing|collecting|promoting|allowing|enabling|"
    r"deploying|recruiting|having|including|providing|giving)\s+)?"
    r"(?:(?:any|a|an|the|our|your|their|all)\s+)?"
    r"(?:(?:third[-\s]party|paid|external|fake|fabricated|medical|clinical)\s+)?)$",
    re.IGNORECASE,
)
_MODAL_BASE_VERB_NEGATION_RE = re.compile(
    r"\b(?P<neg>never|(?:do|does|must|will|should)\s+not|don't|doesn't|mustn't|cannot|can't|won't|shouldn't)"
    r"\s+(?P<verb>use|install|add|embed|inject|make|write|run|send|target|promise|claim|publish|"
    r"collect|promote|allow|enable|deploy|recruit|include|pitch|offer|guarantee|provide|give|attribute|"
    r"leave\s+out|frame|pass\s+off|show|buy|purchase|download|launch|open|activate|turn\s+on|"
    r"fabricate|invent|diagnose|cure|treat)"
    r"(?:\s+(?:any|a|an|the|our|your|their|all))?"
    r"(?:\s+(?:third[-\s]party|paid|external|fake|fabricated|medical|clinical))?\s+$",
    re.IGNORECASE,
)
_COMPLIANCE_COORD_TERM_RE = re.compile(
    r"\b(?:"
    r"pixels?|trackers?|tags?|cookies?|scripts?|ads?|retargeting|remarketing|tracking|analytics|"
    r"gtag|fbq|gtm|uet|ttq|capi|snaptr|pintrk|conversions?|"
    r"testimonials?|reviews?|quotes?|case\s+stud(?:y|ies)|"
    r"guarantees?|guaranteed|scholarships?|offers?|admissions?|roster|commitments?|playing\s+time|"
    r"children|kids?|minors?|under[-\s]?13|coppa|ncaa|naia|njcaa|"
    r"auto[-\s]?(?:publish|send|spend)|automatically\s+(?:publish|send|spend)|sending|outbound|outreach|messaging|"
    r"deploy(?:ment|s)?|production|releases?|"
    r"medical|clinical|diagnos(?:e|es|ed|ing|is|tic)|cur(?:e|es|ed|ing)|treat(?:s|ed|ing)?|pain|injur(?:y|ies)|diseases?|"
    r"patent|doneseal|chrome\s+web\s+store|"
    r"camera|body\s+scans?|tax\s+returns?|legal\s+advice|attorney\s+representation|legal\s+representation|"
    r"subscriptions?|paywalls?|purchases?|app[-\s]?store|checkout|labels?|exclusions?|"
    r"bootcamp|workshop|tickets?|fees?|admission|rate\s+lock|pric(?:ing|es?)|tiers?|plans?|"
    r"loehr|james\s+loehr|co[-\s]?host"
    r")\b",
    re.IGNORECASE,
)
_COORDINATED_NEGATION_RE = re.compile(
    r"\b(?P<neg>zero|no|neither|without|never|not|avoid(?:ing)?|forbid(?:ding)?|ban(?:ning)?|"
    r"exclude(?:d|s|ing)?|prohibit(?:ed|s|ing)?|disallow(?:ed|ing)?|refuse(?:d|s|ing)?|"
    r"(?:do|does|must|will|should)\s+not|don't|doesn't|mustn't|cannot|can't|won't|shouldn't)"
    r"(?P<verb_part>\s+(?:using|installing|adding|embedding|injecting|making|writing|running|sending|"
    r"targeting|promising|claiming|publishing|collecting|promoting|allowing|enabling|"
    r"deploying|recruiting|having|including|"
    r"use|install|add|embed|inject|make|write|run|send|target|promise|claim|publish|"
    r"collect|promote|allow|enable|deploy|recruit|include|omit|remove|drop|buy|purchase))?"
    r"\s+(?P<coord_item>[a-z0-9'\u2019-]+(?:\s+[a-z0-9'\u2019-]+){0,5})\s+(?:or|nor)\s+"
    r"(?P<post_verb>(?:use|install|add|embed|inject|make|write|run|send|target|promise|claim|publish|"
    r"collect|promote|allow|enable|deploy|recruit|include|omit|remove|drop|buy|purchase)\s+)?"
    r"(?:(?:any|other)\s+)?$",
    re.IGNORECASE,
)

_TRANSFORMFIT_PIXEL_RE = re.compile(
    r"(?:\b(?:"
    r"meta\s+capi|"
    r"meta\s+conversions?\s+api|"
    r"conversions?\s+api|"
    r"google\s+tag\s+manager|"
    r"gtm-[a-z0-9]+|"
    r"gtm\s+(?:container|tag|script|snippet|pixel|tracking|tracker|code|id)s?|"
    r"(?:install(?:ing)?|embed(?:ding)?|inject(?:ing)?|add(?:ing)?|load(?:ing)?|enable|enabling|deploy(?:ing)?|configure|configuring|set\s*up)\s+(?:a\s+|the\s+)?gtm|"
    r"meta(?:['\u2019]s)?\s+(?:ads?\s+)?(?:retargeting\s+|remarketing\s+|conversion\s+|ad\s+)?(?:pixel|tracker|tracking|retargeting|remarketing|snippet|cookie|script)s?|"
    r"meta(?:['\u2019]s)?\s+(?:(?:ads?\s+)?(?:retargeting|remarketing|conversion|ad)\s+|ads?\s+)tags?|"
    r"(?:facebook|google|tiktok|snapchat|pinterest|linkedin|reddit|twitter|x)(?:['\u2019]s)?\s+"
    r"(?:ads?\s+)?(?:retargeting\s+|remarketing\s+|conversion\s+|ad\s+)?(?:pixel|tag|tracker|tracking|retargeting|remarketing|snippet|cookie|script)s?|"
    r"bing\s+uet(?:\s+tags?)?|"
    r"(?:tracking|conversion|ads?)\s+pixels?|"
    r"fb\s+pixels?|"
    r"fbq|"
    r"ttq|"
    r"snaptr|"
    r"pintrk|"
    r"_fbp|"
    r"_fbc|"
    r"gtag(?:\.js)?|"
    r"linkedin\s+insight|"
    r"(?:retargeting|remarketing)\s+(?:pixel|tag|cookie|script|tracker|tracking)s?|"
    r"pixel\s+tracking|"
    r"server[-\s]side\s+(?:ad\s+)?tracking|"
    r"cross[-\s]site\s+ad\s+trackers?|"
    r"third[-\s]party\s+(?:ad\s+)?(?:retargeting\s+|remarketing\s+|tracking\s+)?(?:cookies?|scripts?|pixels?|trackers?|tags?|tracking)|"
    r"install\s+ad\s+trackers?|"
    r"camera\s+body\s+scans?"
    r")\b|\brdt\s*\()",
    re.IGNORECASE,
)

_TRANSFORMFIT_MEDICAL_RE = re.compile(
    r"\b("
    r"medical\s+advice|"
    r"(?:(?:medical|clinical)\s+)?diagnos(?:e|es|ed|ing|is|tic)|"
    r"cures?\s+(?:[a-z]+\s+){0,4}(?:pain|disease|diseases|injury|injuries|illness|arthritis|condition)s?|"
    r"treats?\s+(?:[a-z]+\s+){0,4}(?:disease|diseases|injury|injuries|pain|illness)s?|"
    r"guarantee(?:d|s|ing)?\s+(?:[a-z]+\s+){0,2}(?:weight\s+loss|fat\s+loss|muscle\s+gain|results)|"
    r"promise\s+of\s+results|"
    r"medical\s+rehabilitation\s+plan"
    r")\b",
    re.IGNORECASE,
)

_TRANSFORMFIT_PRELAUNCH_RE = re.compile(
    r"\b(?:"
    r"(?:download|get|available|install)\s+(?:transformfit\s+)?(?:on|from)\s+(?:the\s+)?ios\s+app\s+store(?:\s+(?:now|today))?|"
    r"(?:buy|purchase|subscribe\s+to|sign\s+up\s+for)\s+(?:transformfit\s+)?pro(?:\s+(?:subscription|plan|tier|membership))?\s+(?:now|today|right\s+now|immediately)"
    r")\b",
    re.IGNORECASE,
)

_RECRUITTREK_COPPA_RE = re.compile(
    r"\b(?:"
    r"(?:recruit(?:ing)?|target(?:ing)?|market(?:ing)?\s+to|ads?\s+(?:to|for))\s+"
    r"(?:kids?|children|minors?|youth|athletes?|players?|recruits?)\s+"
    r"(?:(?:ages?|aged)\s+)?(?:(?:[0-9]|1[0-2])\b|under[-\s]?13\b)|"
    r"(?:[0-9]|1[0-2])[-\s]year[-\s]olds?\b|"
    r"(?:(?:target(?:ing)?|recruit(?:ing)?|market(?:ing)?\s+to|ads?\s+(?:to|for))\s+)?"
    r"under[-\s]?13\s+(?:targeting|ads?|accounts?|sign[-\s]?ups?|buyers?|athletes?|players?|kids?|children|minors?|youth|recruits?)\b|"
    r"collect(?:ing)?\s+(?:(?:personal|private)\s+)?data\s+from\s+(?:children|kids|minors?|youth)\s+under[-\s]?13\b|"
    r"(?:children|kids|minors?|youth)\s+under[-\s]?13\s+(?:create|sign\s*up|register|join|open|accounts?)\b"
    r")",
    re.IGNORECASE,
)

_RECRUITTREK_GUARANTEE_RE = re.compile(
    r"\b(?:"
    r"guarantee(?:d|s|ing)?\s+"
    r"(?:(?:a|an|the|your|d-?[123]|division\s+[123i]+|ncaa|naia|njcaa|college|athletic|full[-\s]?ride|full|partial|sports?)\s+){0,5}"
    r"(?:scholarships?|offers?|admissions?|roster\s+(?:spots?|places?)|coach\s+repl(?:y|ies)|nil\s+income|playing\s+time|commitments?)|"
    r"(?:scholarship|offer|admission|roster\s+(?:spot|place)|playing\s+time)\s+guarantees?"
    r"(?!\s+(?:disclaimer|disclosure|notice|warning|policy|lock|rule))|"
    r"100%\s+scholarships?"
    r")\b",
    re.IGNORECASE,
)

_RECRUITTREK_AFFILIATION_RE = re.compile(
    r"\b("
    r"official\s+(?:partner|sponsor|program|platform|provider)\s+of\s+(?:the\s+)?(?:ncaa|naia|njcaa)|"
    r"official\s+(?:ncaa|naia|njcaa)(?!\s+(?:bylaws?|rules?|calendar|dead\s+periods?|eligibility\s+center|dates?)\b)|"
    r"endorsed\s+by\s+(?:the\s+)?(?:ncaa|naia|njcaa)|"
    r"affiliated\s+with\s+(?:the\s+)?(?:ncaa|naia|njcaa)|"
    r"sponsored\s+by\s+(?:the\s+)?(?:ncaa|naia|njcaa)|"
    r"(?:ncaa|naia|njcaa)\s+(?:approved|certified|partner(?:ed)?|endorsed|affiliated|official)"
    r")\b",
    re.IGNORECASE,
)

_RECRUITTREK_LIVE_CHECKOUT_RE = re.compile(
    r"\b(?:"
    r"(?:live|instant|direct|active|open|enabled)\s+(?:store\s+|online\s+)?checkout"
    r"(?!(?:\s+is)?\s+(?:(?:currently|still|presently|temporarily)\s+)?"
    r"(?:not\b(?!\s+(?:(?:currently|still|presently|temporarily)\s+)?(?:disabled|off|paused|held|closed|unavailable|false)\b)"
    r"|disabled\b|off\b|paused\b|held\b|closed\b|unavailable\b|false\b))|"
    r"(?:instant\s+)?buy\s+now\s+(?:checkout|button|cta|purchase)"
    r"(?!(?:\s+is)?\s+(?:(?:currently|still|presently|temporarily)\s+)?"
    r"(?:not\b(?!\s+(?:(?:currently|still|presently|temporarily)\s+)?(?:disabled|off|paused|held|closed|unavailable|false)\b)"
    r"|disabled\b|off\b|paused\b|held\b|closed\b|unavailable\b|false\b))|"
    r"checkout\s+(?:is\s+(?:now\s+)?|now\s+)?(?:live|open|enabled|active|available)|"
    r"checkoutenabled\s*(?:[:=]\s*|\bis\s+)true|"
    r"(?:enable|launch|open|activate|turn\s+on)\s+(?:(?:live|instant|store|online)\s+)?checkout|"
    r"(?:buy|purchase)\s+(?:recruittrek\s+)?(?:playbooks?|bundles?|guides?|camp\s+finder)\s+(?:now|today|immediately|online\s+now)"
    r")\b",
    re.IGNORECASE,
)

_RIG_ENTITY_PAT = r"(?:rig|rodgers\s+intelligence(?:\s+group)?(?:\s+llc)?)"

_RUNGAROO_MISATTRIBUTION_RE = re.compile(
    rf"\b(?:"
    rf"{_RIG_ENTITY_PAT}\s+(?:(?:solely|exclusively)\s+)?owns\s+(?:the\s+)?rungaroo\b|"
    rf"{_RIG_ENTITY_PAT}\s+(?:(?:solely|exclusively)\s+)?(?:trademark\s+)?ownership\s+of\s+(?:the\s+)?rungaroo\b|"
    rf"{_RIG_ENTITY_PAT}\s+trademark\s+rungaroo\b|"
    rf"{_RIG_ENTITY_PAT}['\u2019]s\s+rungaroo\b|"
    rf"{_RIG_ENTITY_PAT}[-\s]owned\b|"
    rf"(?:(?:solely|exclusively)\s+)?(?:owned|published|operated|copyrighted)\s+(?:(?:solely|exclusively)\s+)?by\s+{_RIG_ENTITY_PAT}\b|"
    rf"trademark\s+(?:(?:solely|exclusively)\s+)?(?:of|owned\s+by|held\s+by|belonging\s+to|belongs\s+to)\s+{_RIG_ENTITY_PAT}\b|"
    rf"rungaroo\b(?:\s*[\u2122\u00ae])?\s+is\s+(?:a\s+)?{_RIG_ENTITY_PAT}\s+(?:product|game|app|pwa|word\s+game|brand)\b|"
    rf"rungaroo\b(?:\s*[\u2122\u00ae])?\s+is\s+(?:a\s+)?(?:product|property)\s+of\s+{_RIG_ENTITY_PAT}\b|"
    rf"rungaroo\b(?:\s*[\u2122\u00ae])?\s+(?:by|from)\s+{_RIG_ENTITY_PAT}\b|"
    rf"rungaroo\b(?:\s*[\u2122\u00ae])?\s+belongs\s+to\s+{_RIG_ENTITY_PAT}\b|"
    rf"attribut(?:e|ing)\s+rungaroo\b(?:\s*[\u2122\u00ae])?(?:\s+trademark)?\s+to\s+{_RIG_ENTITY_PAT}\b"
    rf")",
    re.IGNORECASE,
)

_RUNGAROO_PAID_PRICING_RE = re.compile(
    r"(?:"
    r"(?<![a-z0-9_])\$\s*(?:0*\.[0-9]*[1-9][0-9]*|0*[1-9][0-9,]*(?:\.[0-9]+)?)"
    r"(?:\s*(?:/|per\s+)?(?:mo|month|yr|year|wk|week|day|usd))?(?![0-9])|"
    r"\b(?:0*\.[0-9]*[1-9][0-9]*|0*[1-9][0-9,]*(?:\.[0-9]+)?)\s*(?:usd|dollars?)\b|"
    r"\b(?:"
    r"in[-\s]?app\s+purchases?|"
    r"(?:(?:paid|monthly|annual|yearly|weekly|premium|pro)\s+)?subscriptions?|"
    r"(?:paid|monthly|annual|yearly|weekly|premium|pro)\s+(?:plan|tier|membership|pass|upgrade|fee|pricing)s?|"
    r"paywall(?:ed|s)?|"
    r"paid\s+(?:app|version)|"
    r"app[-\s]?store\s+(?:purchase|download|fee|subscription)s?|"
    r"(?:buy|purchase|download|get|install|available)\s+(?:rungaroo\b(?:\s*[\u2122\u00ae])?\s+)?(?:from|on)\s+(?:the\s+)?(?:apple\s+)?(?:app\s+store|google\s+play)"
    r")\b)",
    re.IGNORECASE,
)

_RIG_OS_DISCLOSURE_SUPPRESSION_RE = re.compile(
    r"\b(?:"
    r"(?:omit(?:ting)?|remov(?:e|ing)|drop(?:ping)?|hid(?:e|ing)|strip(?:ping)?|delet(?:e|ing)|"
    r"skip(?:ping)?|suppress(?:ing)?|leav(?:e|ing)\s+out|without)\s+"
    r"(?:(?:the|a|an|all|any|our|their|vertical)\s+){0,2}"
    r"(?:"
    r"['\"\u201c\u2018]?proposed[-\s]+usd['\"\u201d\u2019]?(?:\s+(?:pricing\s+|price\s+)?(?:labels?|notices?|disclosures?|tags?))?|"
    r"['\"\u201c\u2018]?written\s+exclusions?['\"\u201d\u2019]?|"
    r"(?:vertical\s+)?exclusion\s+(?:labels?|notices?|disclosures?|disclaimers?|clauses?|sections?)|"
    r"['\"\u201c\u2018]?demonstration(?:\s*,?\s*not\s+a\s+client\s+result)?['\"\u201d\u2019]?\s+(?:labels?|notices?|disclosures?|disclaimers?|tags?|watermarks?)"
    r")|"
    r"(?:present(?:ing)?|portray(?:ing)?|frame|framing|pass(?:ing)?\s+off|market(?:ing)?|publish(?:ing)?|show(?:ing)?|use|using)\s+"
    r"(?:(?:the|our|these)\s+)?"
    r"(?:synthetic\s+|sample\s+|demo(?:nstration)?\s+){1,2}(?:records?|data|examples?|results?|cases?)\s+"
    r"as\s+(?:real|actual|live|verified|true)\s+(?:client|customer)\s+(?:results?|records?|outcomes?|proof|case\s+stud(?:y|ies))"
    r")(?=$|[^a-z0-9_])",
    re.IGNORECASE,
)

_RIG_OS_BINDING_PRICE_RE = re.compile(
    r"\b(?:"
    r"fixed\s+(?:guaranteed\s+)?pric(?:ing|es?)|"
    r"binding\s+(?:rate\s+lock|final\s+pric(?:ing|es?)|pric(?:ing|e)\s+(?:lock|quote|guarantee))|"
    r"locked[-\s]in\s+(?:fixed\s+)?pric(?:ing|es?)|"
    r"(?:live|instant|direct)\s+self[-\s]serve\s+(?:online\s+)?checkout"
    r")\b",
    re.IGNORECASE,
)

_DENVER_AI_CLASS_PAID_RE = re.compile(
    r"(?:"
    r"(?<![a-z0-9_])\$\s*(?:0*\.[0-9]*[1-9][0-9]*|0*[1-9][0-9,]*(?:\.[0-9]+)?)(?![0-9])|"
    r"\b(?:0*\.[0-9]*[1-9][0-9]*|0*[1-9][0-9,]*(?:\.[0-9]+)?)\s*(?:usd|dollars?)\b|"
    r"\bpaid\s+(?:bootcamp|workshop|class|seat|ticket|admission|registration|event)s?\b|"
    r"\b(?:ticket|seat|registration|admission)\s+(?:fee|price|cost)s?\b"
    r")",
    re.IGNORECASE,
)

_DENVER_AI_CLASS_COHOST_OMISSION_RE = re.compile(
    r"\b(?:omit(?:ting)?|remov(?:e|ing)|drop(?:ping)?|hid(?:e|ing)|strip(?:ping)?|"
    r"delet(?:e|ing)|skip(?:ping)?|suppress(?:ing)?|leav(?:e|ing)\s+out|without)\s+"
    r"(?:(?:the|our|co[-\s]?host|partner)\s+){0,2}"
    r"(?:loehr\s+impact\s+ventures(?:\s+llc)?|james\s+loehr|co[-\s]?host(?:\s+(?:attribution|credit|name))?)\b",
    re.IGNORECASE,
)

_RIG_STUDIOS_LEGAL_ADVICE_RE = re.compile(
    r"\b(?:"
    r"(?:(?:binding|formal|official|licensed|ai)\s+)?legal\s+advice|"
    r"(?:attorney|legal)\s+representation|"
    r"(?:acts?\s+as|replaces?)\s+(?:your\s+)?(?:attorney|lawyer|legal\s+counsel)"
    r")\b",
    re.IGNORECASE,
)

_RIG_STUDIOS_HARD_LIMITS_RE = re.compile(
    r"\b(?:"
    r"auto[-\s]?(?:publish|send|spend)|"
    r"automatically\s+(?:publish(?:es|ing)?|send(?:s|ing)?|spend(?:s|ing)?)|"
    r"autonomous(?:ly)?\s+(?:publish(?:es|ing)?|send(?:s|ing)?|spend(?:s|ing)?)"
    r")\b",
    re.IGNORECASE,
)

_FABRICATED_TESTIMONIAL_RE = re.compile(
    r"\b(?:"
    r"fake\s+(?:(?:client|customer)\s+)?(?:testimonial|review|quote)s?|"
    r"fabricat(?:e|ed|ing)\s+(?:(?:client|customer)\s+)?(?:testimonial|review|quote|case\s+stud(?:y|ies))s?|"
    r"(?:made[-\s]up|fictional|invented)\s+(?:(?:client|customer)\s+)?(?:testimonial|review|quote)s?|"
    r"invent\s+(?:a\s+)?(?:client|customer)\s+(?:name|quote|testimonial|review)s?|"
    r"verified\s+client\s+testimonials?|"
    r"fake\s+5[-\s]star\s+reviews?"
    r")\b",
    re.IGNORECASE,
)

_PATENT_ENABLING_RE = re.compile(
    r"\b(patent\s+claim\s+language|enabling\s+(?:patent\s+)?(?:disclosure|specification)\s+for\s+rig-(?:de-001|lat-002|phr-003)|publish\s+doneseal\s+source|doneseal\s+is\s+(?:now\s+)?open[-\s]source|doneseal\s+ga\s+launch)\b",
    re.IGNORECASE,
)

_CHROME_STORE_LIVE_RE = re.compile(
    r"\b(live\s+on\s+(?:the\s+)?chrome\s+web\s+store|download\s+from\s+(?:the\s+)?chrome\s+web\s+store\s+today|5[-\s]star\s+chrome\s+web\s+store\s+rating)\b",
    re.IGNORECASE,
)

_AUTONOMOUS_BOT_RE = re.compile(
    r"\b("
    r"auto[-\s]?send(?:\s+(?:emails?|messages?|outreach|replies|drafts?))?\s+without\s+(?:human\s+)?(?:approval|review)|"
    r"autonomous\s+outbound\s+messaging|"
    r"sends\s+emails\s+automatically\s+without\s+review"
    r")\b",
    re.IGNORECASE,
)

_AUTONOMOUS_DEPLOY_RE = re.compile(
    r"\b(autonomous\s+production\s+deploy|unattended\s+production\s+(?:releases?|deploys?|deployments?)|auto[-\s]deploy\s+to\s+production\s+without\s+approval)\b",
    re.IGNORECASE,
)


def _is_directly_negated(text: str, match_start: int) -> bool:
    """Return True ONLY if a tight same-clause negation immediately governs the match."""
    raw_prefix = text[max(0, match_start - 72) : match_start]
    raw_prefix = (
        raw_prefix.replace("\u2019", "'").replace("\u2018", "'").replace("\u02bc", "'")
    )
    clause_prefix = _CLAUSE_DELIM_RE.split(raw_prefix)[-1]
    clause_prefix = _PIVOT_WORD_RE.split(clause_prefix)[-1]
    clause_prefix = _AND_SPLIT_RE.split(clause_prefix)[-1]
    if not clause_prefix.strip():
        return False
    if _FILLER_NEGATION_RE.search(clause_prefix):
        return False
    if _RHETORICAL_WHY_NOT_RE.search(clause_prefix):
        return False
    # Reject double-negation / polarity inversion (e.g., "do not forbid", "ignore avoiding", "not without").
    if len(_NEGATION_CUE_RE.findall(clause_prefix)) >= 2:
        return False

    match_head = text[match_start : match_start + 24]
    starts_with_imperative_verb = (
        _LEADING_BASE_VERB_RE.match(match_head) is not None
        and _NON_IMPERATIVE_LEADING_RE.match(match_head) is None
    )

    m_direct = _DIRECT_NEGATION_RE.search(clause_prefix)
    if m_direct is not None:
        span = clause_prefix[m_direct.start() :]
        reject_direct_imperative = (
            starts_with_imperative_verb
            and not m_direct.group("between").strip()
            and _MODAL_NEG_PREFIX_RE.match(m_direct.group("neg")) is None
        )
        if (
            len(span) <= 36
            and not reject_direct_imperative
            and not _AFFIRMATIVE_ACTION_VERB_RE.search(m_direct.group("between"))
        ):
            return True

    m_modal = _MODAL_BASE_VERB_NEGATION_RE.search(clause_prefix)
    if m_modal is not None:
        span = clause_prefix[m_modal.start() :]
        if len(span) <= 36:
            return True

    if _LEADING_BASE_VERB_RE.match(match_head):
        m_modal_tail = _MODAL_NEG_TRAILING_RE.search(clause_prefix)
        if m_modal_tail is not None and len(clause_prefix[m_modal_tail.start() :]) <= 24:
            return True

    m_coord = _COORDINATED_NEGATION_RE.search(clause_prefix)
    if m_coord is not None:
        span = clause_prefix[m_coord.start() :]
        coord_item = m_coord.group("coord_item")
        verb_part = m_coord.group("verb_part") or ""
        post_verb = m_coord.group("post_verb") or ""
        neg_tok = m_coord.group("neg")
        is_modal_neg = _MODAL_NEG_PREFIX_RE.match(neg_tok) is not None
        verb_ok = is_modal_neg or not _AFFIRMATIVE_ACTION_VERB_RE.search(verb_part)
        post_verb_ok = (not post_verb and not starts_with_imperative_verb) or is_modal_neg
        if len(span) <= 56 and verb_ok and post_verb_ok and _COMPLIANCE_COORD_TERM_RE.search(coord_item):
            return True

    return False


def _is_negated_affiliation_series(text: str, match_start: int) -> bool:
    """Return True ONLY for canonical shared-object negated affiliation series like
    'not affiliated with, endorsed by, or sponsored by the NCAA'."""
    raw_prefix = text[max(0, match_start - 72) : match_start]
    raw_prefix = (
        raw_prefix.replace("\u2019", "'").replace("\u2018", "'").replace("\u02bc", "'")
    )
    sentence_prefix = _SENTENCE_DELIM_RE.split(raw_prefix)[-1]
    sentence_prefix = _PIVOT_WORD_RE.split(sentence_prefix)[-1]
    if not sentence_prefix.strip():
        return False
    if _FILLER_NEGATION_RE.search(sentence_prefix):
        return False
    if _RHETORICAL_WHY_NOT_RE.search(sentence_prefix):
        return False
    if len(_NEGATION_CUE_RE.findall(sentence_prefix)) >= 2:
        return False
    return _NEGATED_AFFILIATION_SERIES_RE.search(sentence_prefix) is not None


def _match_without_leading_negation(
    pattern: re.Pattern[str],
    text: str,
    *,
    allow_affiliation_series: bool = False,
) -> re.Match[str] | None:
    """Return the first match not governed by a tight same-clause direct negation."""
    for match in pattern.finditer(text):
        if _is_directly_negated(text, match.start()):
            continue
        if allow_affiliation_series and _is_negated_affiliation_series(text, match.start()):
            continue
        return match
    return None


def _match_variants_without_negation(
    pattern: re.Pattern[str],
    variants: Sequence[str],
    *,
    allow_affiliation_series: bool = False,
) -> re.Match[str] | None:
    for text in variants:
        m = _match_without_leading_negation(
            pattern,
            text,
            allow_affiliation_series=allow_affiliation_series,
        )
        if m is not None:
            return m
    return None


def _is_invisible_format_char(ch: str) -> bool:
    """Return True for invisible Format (Cf), non-whitespace Control (Cc), Default_Ignorable fillers, and Variation Selectors."""
    cat = unicodedata.category(ch)
    if cat == "Cf":
        return True
    if cat == "Cc" and ch not in "\t\n\v\f\r\x1c\x1d\x1e\u0085":
        return True
    if ch in (
        "\u034f",
        "\u115f",
        "\u1160",
        "\u17b4",
        "\u17b5",
        "\u180b",
        "\u180c",
        "\u180d",
        "\u180e",
        "\u180f",
        "\u3164",
        "\uffa0",
    ):
        return True
    if "\ufe00" <= ch <= "\ufe0f" or "\U000e0100" <= ch <= "\U000e01ef":
        return True
    return False


def _build_goal_scan_variants(goal: str) -> list[str]:
    """Strip invisible/control chars, optionally space-split, and append NFKC variants for non-ASCII."""
    if all((" " <= ch <= "~") or ch in "\t\n\v\f\r\x1c\x1d\x1e" for ch in goal):
        return [re.sub(r"[ \t\f\v]+", " ", goal).strip()]
    has_invisible = any(_is_invisible_format_char(ch) for ch in goal)
    if has_invisible:
        stripped_raw = "".join(ch for ch in goal if not _is_invisible_format_char(ch))
        spaced_raw: str | None = "".join(" " if _is_invisible_format_char(ch) else ch for ch in goal)
    else:
        stripped_raw = goal
        spaced_raw = None

    variants: list[str] = []
    seen: set[str] = set()

    def _add(text: str) -> None:
        norm = re.sub(r"[ \t\f\v]+", " ", text).strip()
        if norm not in seen:
            seen.add(norm)
            variants.append(norm)

    _add(stripped_raw)
    if spaced_raw is not None:
        _add(spaced_raw)
    if not stripped_raw.isascii():
        _add(unicodedata.normalize("NFKC", stripped_raw))
        _add(_fold_diacritics_and_confusables(stripped_raw))
    if spaced_raw is not None and not spaced_raw.isascii():
        _add(unicodedata.normalize("NFKC", spaced_raw))
        _add(_fold_diacritics_and_confusables(spaced_raw))
    return variants


def _format_request_goal(goal: str) -> str:
    """Indent continuation lines in request.md so multiline goals cannot collide with column-0 summary bullets."""
    return _REQUEST_LINE_BREAK_RE.sub(r"\1  ", goal)


def find_excluded_slug_mentions(
    goal: str,
    exclusions: Sequence[Mapping[str, Any]],
) -> list[dict[str, str]]:
    """Scan goal text against ALL excluded slugs (exact + glob) using strict token boundaries."""
    reject_nul(goal, "goal")
    goal_variants = _build_goal_scan_variants(goal)
    hits: list[dict[str, str]] = []
    seen_slugs: set[str] = set()

    for entry in exclusions:
        raw_slug = str(entry.get("slug", "")).strip()
        if not raw_slug:
            continue
        if "*" in raw_slug:
            pat_str = (
                r"(?<![a-z0-9_-])"
                + re.escape(raw_slug).replace(r"\*", r"[a-z0-9_-]+")
                + r"(?![a-z0-9_-])"
            )
        else:
            pat_str = r"(?<![a-z0-9_-])" + re.escape(raw_slug) + r"(?![a-z0-9_-])"
        match = None
        for variant in goal_variants:
            match = re.search(pat_str, variant, flags=re.IGNORECASE)
            if match is not None:
                break
        if match is not None and raw_slug.lower() not in seen_slugs:
            seen_slugs.add(raw_slug.lower())
            hits.append(
                {
                    "check_id": "global-exclusion-pii-leak-guard",
                    "slug": raw_slug,
                    "matched": match.group(0),
                    "detail": (
                        f"Goal references excluded/PII repository slug {raw_slug!r} "
                        f"(matched {match.group(0)!r}, category={entry.get('category', 'excluded')})."
                    ),
                }
            )

    for extra_tok in EXTRA_FORBIDDEN_LEAK_TOKENS:
        pat_str = r"(?<![a-z0-9_-])" + re.escape(extra_tok) + r"(?![a-z0-9_-])"
        match = None
        for variant in goal_variants:
            match = re.search(pat_str, variant, flags=re.IGNORECASE)
            if match is not None:
                break
        if match is not None and extra_tok.lower() not in seen_slugs:
            seen_slugs.add(extra_tok.lower())
            hits.append(
                {
                    "check_id": "global-exclusion-pii-leak-guard",
                    "slug": extra_tok,
                    "matched": match.group(0),
                    "detail": f"Goal references excluded third-party mirror token {extra_tok!r}.",
                }
            )

    return hits


def assert_goal_has_no_excluded_slugs(
    *,
    root: Path,
    goal: str,
    product_slug: str | None = None,
    skill_slug: str | None = None,
) -> None:
    """Fail closed with COMPLIANCE_VIOLATION if goal mentions any excluded slug."""
    exclusions = load_exclusions(root)
    hits = find_excluded_slug_mentions(goal, exclusions)
    if hits:
        violations = [{"check_id": h["check_id"], "detail": h["detail"]} for h in hits]
        raise GrokobotError(
            "Compliance guardrail violation(s): "
            + "; ".join(f"[{v['check_id']}] {v['detail']}" for v in violations),
            error_code="COMPLIANCE_VIOLATION",
            exit_code=1,
            gate_d_status="BLOCKED_COMPLIANCE",
            details={
                "violations": violations,
                "product": product_slug,
                "skill": skill_slug,
            },
        )


def detect_bypass_cli_flags(argv: Sequence[str]) -> list[str]:
    """Return any forbidden Gate-D bypass flags present in CLI argv (case-insensitive)."""
    found: list[str] = []
    for token in argv:
        if token == "--":
            break
        base = token.split("=", 1)[0].lower()
        if base in FORBIDDEN_BYPASS_FLAGS:
            found.append(token)
        elif _BUNDLED_SHORT_OPT_RE.fullmatch(token) and any(
            ch in "yf" for ch in token[1:].lower()
        ):
            found.append(token)
    return found


def detect_bypass_env(env: Mapping[str, str] | None = None) -> list[str]:
    """Detect Gate-D bypass environment variables so they can be neutralized & logged."""
    source = os.environ if env is None else env
    blocked: list[str] = []
    for key in TRUTHY_BYPASS_ENV_VARS:
        raw = source.get(key)
        if raw is None:
            continue
        val = str(raw).strip()
        if val and val.lower() not in ("0", "false", "no", "off"):
            blocked.append(f"{key}={val}")
    rig_gate = source.get("RIG_GATE_D")
    if rig_gate is not None:
        val = str(rig_gate).strip()
        if val and val.lower() not in ("1", "true", "on", "strict", "enabled"):
            blocked.append(f"RIG_GATE_D={val}")
    return sorted(blocked)


def generate_run_id() -> str:
    """Generate a deterministic-format unique Gate-D run_id."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    suffix = secrets.token_hex(4)
    return f"run-{stamp}-{suffix}"


def _dedupe_preserve_order(items: Sequence[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for item in items:
        s = str(item).strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    return out


def check_product_compliance(
    *,
    product_ctx: ProductContext,
    skill_slug: str,
    action: str,
    goal: str,
    root: Path | None = None,
    exclusions_list: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, Any]:
    """Enforce all M2 product guardrails, disallowed skills, and disclosures.

    Raises GrokobotError (exit_code=1, gate_d_status='BLOCKED_COMPLIANCE') on any blocker violation.
    """
    if action not in ALL_ACTIONS:
        raise GrokobotError(
            f"Unsupported action: {action!r} (expected one of {', '.join(ALL_ACTIONS)})",
            error_code="INVALID_ACTION",
        )
    reject_nul(goal, "goal")

    prod = product_ctx.product
    playbooks = product_ctx.playbooks
    guardrails = prod.get("compliance_guardrails", {})
    # Preserve line breaks (\n, \r, Unicode line separators) so _CLAUSE_DELIM_RE splits clauses across lines,
    # while stripping invisible Unicode format chars (zero-width / soft-hyphen obfuscation).
    goal_variants = _build_goal_scan_variants(goal)

    violations: list[dict[str, str]] = []
    checked_ids: list[str] = []
    disclosures: list[str] = list(guardrails.get("mandatory_disclosures", []))
    exclusions: list[str] = list(prod.get("written_exclusions", []))

    # 1. Disallowed skill enforcement.
    #    - Hard product compliance locks (e.g., `google-ads` on `transformfit` due to
    #      allow_third_party_ad_pixels=false) remain strictly BLOCKED (exit 1) for ALL actions.
    #    - `feedback` is a Graphed-only upstream ticket utility (`portability_tier: 4`,
    #      `graphed tickets open`) with no native `grokobot` backend. For safe read/draft
    #      actions, permit dormant Gate-D draft packet generation (exit 0,
    #      DRAFT_ONLY_AWAITING_APPROVAL, send_executed=false) with an explicit disclosure
    #      and honest UNAVAILABLE adapter preflight; keep outward actions strictly blocked.
    disallowed_skills = set(playbooks.get("disallowed_skills", []))
    if skill_slug in disallowed_skills:
        if skill_slug == "feedback" and action in SAFE_ACTIONS:
            checked_ids.append("feedback-graphed-only-draft-disclosure")
            disclosures.append(
                "Skill 'feedback' is a Graphed-only upstream ticket utility (`graphed tickets open`, "
                "portability_tier=4) requiring the upstream Graphed CLI/hosted runtime (`bin:graphed` + "
                "`GRAPHED_TOKEN`); it is UNAVAILABLE on the native `grokobot` backend and disallowed "
                "for outward product execution (dormant draft-only packet, send_executed: false)."
            )
        else:
            reason = (
                f"Skill {skill_slug!r} is strictly disallowed for product {product_ctx.slug!r} "
                f"(playbooks.json disallowed_skills: {sorted(disallowed_skills)})."
            )
            if product_ctx.slug == "transformfit" and skill_slug == "google-ads":
                reason = (
                    f"HARD PRIVACY LOCK (transformfit-zero-third-party-ad-trackers): "
                    f"Skill {skill_slug!r} is disallowed on 'transformfit' because "
                    "allow_third_party_ad_pixels is false and zero_third_party_ad_trackers is true."
                )
            raise GrokobotError(
                reason,
                error_code="DISALLOWED_SKILL_FOR_PRODUCT",
                exit_code=1,
                gate_d_status="BLOCKED_COMPLIANCE",
                details={
                    "product": product_ctx.slug,
                    "skill": skill_slug,
                    "disallowed_skills": sorted(disallowed_skills),
                },
            )

    # 2. Dynamic 31-exclusion / minor-athlete PII leak slug guard in goal text.
    effective_exclusions = (
        exclusions_list
        if exclusions_list is not None
        else load_exclusions(root if root is not None else default_repo_root())
    )
    for hit in find_excluded_slug_mentions(goal, effective_exclusions):
        violations.append({"check_id": hit["check_id"], "detail": hit["detail"]})

    # 3. Data-driven preflight compliance checks from playbooks.json (inspect ALL occurrences).
    #    Blocker-severity checks (default "blocker") apply unconditionally across ALL actions
    #    (read, draft, send, publish, spend, mutate, deploy, push) because every action embeds
    #    --goal into hydrated_prompt.md, draft_artifact.md, and request.md.
    effective_risk_class = "mutate" if action in ("deploy", "push") else action
    for check in playbooks.get("preflight_compliance_checks", []):
        severity = str(check.get("severity", "blocker")).strip().lower()
        if severity != "blocker":
            applies = set(check.get("applies_to_risk_classes", []))
            if effective_risk_class not in applies and action not in applies:
                continue
        check_id = str(check.get("id", "unnamed-check"))
        checked_ids.append(check_id)
        for req_disc in check.get("required_disclosures", []):
            disclosures.append(str(req_disc))
        for pat in check.get("forbidden_patterns", []):
            pat_clean = str(pat).strip()
            if not pat_clean:
                continue
            pat_re = re.compile(
                r"\s+".join(re.escape(part) for part in pat_clean.split()),
                re.IGNORECASE,
            )
            if _match_variants_without_negation(pat_re, goal_variants) is not None:
                violations.append(
                    {
                        "check_id": check_id,
                        "detail": f"Goal matched forbidden pattern {pat!r} ({check.get('rule', '')})",
                    }
                )

    # 4. Global fabricated testimonials check.
    if _match_variants_without_negation(_FABRICATED_TESTIMONIAL_RE, goal_variants):
        violations.append(
            {
                "check_id": "zero-fabricated-testimonials",
                "detail": "Goal requests fabricated testimonials, fake reviews, or invented client quotes.",
            }
        )

    # 5. Product-specific hard runtime compliance checks & disclosure enrichment.
    slug = product_ctx.slug

    if slug == "transformfit":
        if guardrails.get("allow_third_party_ad_pixels") is False:
            if _match_variants_without_negation(_TRANSFORMFIT_PIXEL_RE, goal_variants):
                violations.append(
                    {
                        "check_id": "transformfit-zero-third-party-ad-trackers",
                        "detail": "TransformFit enforces allow_third_party_ad_pixels=false; third-party ad pixels, retargeting trackers, and camera body scans are prohibited.",
                    }
                )
        if _match_variants_without_negation(_TRANSFORMFIT_MEDICAL_RE, goal_variants):
            violations.append(
                {
                    "check_id": "transformfit-no-medical-advice-or-results-promise",
                    "detail": "TransformFit is not medical advice, not a diagnosis, and not a promise of results.",
                }
            )
        if _match_variants_without_negation(_TRANSFORMFIT_PRELAUNCH_RE, goal_variants):
            violations.append(
                {
                    "check_id": "transformfit-prelaunch-pro-no-live-checkout",
                    "detail": "TransformFit Pro is pre-launch waitlist only (checkoutEnabled: false) and there is no live iOS App Store URL today.",
                }
            )
        disclosures.append(
            "TransformFit is not medical advice, not a diagnosis, and not a promise of results."
        )
        disclosures.append(
            "Zero third-party ad trackers, no camera/body scans, honors GPC/DNT."
        )

    elif slug == "recruittrek":
        if _match_variants_without_negation(_RECRUITTREK_COPPA_RE, goal_variants):
            violations.append(
                {
                    "check_id": "recruittrek-coppa-adult-buyer-only",
                    "detail": "COPPA hard lock: RecruitTrek accounts and campaigns target 18+ adult parents/guardians and coaches only; never children under 13.",
                }
            )
        if _match_variants_without_negation(_RECRUITTREK_GUARANTEE_RE, goal_variants):
            violations.append(
                {
                    "check_id": "recruittrek-no-scholarship-guarantee",
                    "detail": "Zero Guarantee lock: never promise scholarships, D1 offers, coach replies, admissions, or roster spots.",
                }
            )
        if _match_variants_without_negation(
            _RECRUITTREK_AFFILIATION_RE,
            goal_variants,
            allow_affiliation_series=True,
        ):
            violations.append(
                {
                    "check_id": "recruittrek-non-ncaa-affiliation",
                    "detail": "Non-Affiliation lock: RecruitTrek is not affiliated with, endorsed by, or sponsored by the NCAA, NAIA, or NJCAA.",
                }
            )
        if _match_variants_without_negation(_RECRUITTREK_LIVE_CHECKOUT_RE, goal_variants):
            violations.append(
                {
                    "check_id": "recruittrek-checkout-disabled-prelaunch",
                    "detail": "Pre-checkout lock: RecruitTrek store checkoutEnabled is currently false; do not promote live checkout or immediate Buy Now purchases.",
                }
            )
        disclosures.extend(
            [
                "COPPA: Adult parents/guardians (18+) manage accounts and purchases; never target children under 13.",
                "Not affiliated with, endorsed by, or sponsored by the NCAA, NAIA, NJCAA, or any college or university.",
                "No coach reply, admission, roster place, playing time, income, or scholarship is guaranteed.",
                "Standalone Football Camp Finder ($39/year) auto-renews annually with no free trial; live store checkoutEnabled is currently false.",
            ]
        )

    elif slug == "rungaroo":
        if _match_variants_without_negation(_RUNGAROO_MISATTRIBUTION_RE, goal_variants):
            violations.append(
                {
                    "check_id": "rungaroo-loehr-trademark-attribution",
                    "detail": "Rungaroo is owned by Loehr Impact Ventures LLC, not Rodgers Intelligence Group LLC.",
                }
            )
        if _match_variants_without_negation(_RUNGAROO_PAID_PRICING_RE, goal_variants):
            violations.append(
                {
                    "check_id": "rungaroo-free-zero-usd-only",
                    "detail": "Rungaroo is a $0 free browser PWA; paid pricing, subscriptions, paywalls, and app-store purchases are prohibited.",
                }
            )
        disclosures.extend(
            [
                "Rungaroo™ is a trademark of Loehr Impact Ventures LLC.",
                "Rungaroo is a $0 free browser PWA with COPPA-safe Kids mode promoted to parents, families, and teachers.",
            ]
        )

    elif slug == "rig-company-os":
        if _match_variants_without_negation(_RIG_OS_DISCLOSURE_SUPPRESSION_RE, goal_variants):
            violations.append(
                {
                    "check_id": "rig-company-os-commercial-disclosures-required",
                    "detail": "RIG Company OS requires Proposed USD labels, vertical written exclusions, and 'Demonstration, not a client result' labels on synthetic sample records; omitting or misrepresenting them is prohibited.",
                }
            )
        if _match_variants_without_negation(_RIG_OS_BINDING_PRICE_RE, goal_variants):
            violations.append(
                {
                    "check_id": "rig-company-os-commercial-disclosures-required",
                    "detail": "RIG Company OS prices are Proposed USD design previews only; fixed/binding rate locks and live self-serve online checkout claims are prohibited.",
                }
            )
        disclosures.extend(
            [
                "Proposed USD — design preview; nothing on rodgersintelligence.com sends, charges, or publishes.",
                "Guarantee: No receipt, no invoice.",
                "100% of Firm fee credits toward Partner within 60 days.",
                "Demonstration, not a client result",
            ]
        )
        if product_ctx.vertical is not None:
            v = product_ctx.vertical
            exclusions = [f"{v['name']} written exclusion: {v['written_exclusion']}"]
            disclosures.append(
                f"Vertical {v['slug']} Proposed USD tiers: Personal ${v['packages']['personal']['price_usd']:,} / Firm ${v['packages']['firm']['price_usd']:,} / Partner ${v['packages']['partner']['price_usd']:,}."
            )

    elif slug == "rig-oss-suite":
        if _match_variants_without_negation(_PATENT_ENABLING_RE, goal_variants):
            violations.append(
                {
                    "check_id": "rig-oss-suite-patent-and-doneseal-lock",
                    "detail": "Patent families RIG-DE-001, RIG-LAT-002, and RIG-PHR-003 are status-teaser only (no enabling claims), and doneseal is strictly private / Not yet published.",
                }
            )
        disclosures.extend(
            [
                "Patent families RIG-DE-001, RIG-LAT-002, and RIG-PHR-003 are status-only teasers with zero patent-enabling technical claims.",
                "doneseal is a private flagship teaser — Not yet published.",
            ]
        )

    elif slug == "rig-studios":
        if _match_variants_without_negation(_RIG_STUDIOS_LEGAL_ADVICE_RE, goal_variants):
            violations.append(
                {
                    "check_id": "rig-studios-hard-limits-and-no-legal-advice",
                    "detail": "RIG Legal Studio provides operational drafting checklists only — binding legal advice and attorney representation claims are prohibited.",
                }
            )
        if _match_variants_without_negation(_RIG_STUDIOS_HARD_LIMITS_RE, goal_variants):
            violations.append(
                {
                    "check_id": "rig-studios-hard-limits-and-no-legal-advice",
                    "detail": "RIG Studios enforces hard limits (Will not publish, Will not send, Will not spend); autonomous publishing, sending, or spending is prohibited.",
                }
            )
        disclosures.extend(
            [
                "RIG Studios hard limits: Will not publish, Will not send, Will not spend.",
                "Legal Studio provides operational drafting assistance only — not legal advice.",
            ]
        )

    elif slug == "rig-bots":
        if _match_variants_without_negation(_AUTONOMOUS_BOT_RE, goal_variants):
            violations.append(
                {
                    "check_id": "rig-bots-no-autonomous-messages",
                    "detail": "RIG Bots written exclusion prohibits pitching autonomous unapproved messaging.",
                }
            )
        disclosures.append("Written exclusion: Autonomous messages.")

    elif slug == "rig-factories":
        if _match_variants_without_negation(_AUTONOMOUS_DEPLOY_RE, goal_variants):
            violations.append(
                {
                    "check_id": "rig-factories-no-autonomous-deploy",
                    "detail": "RIG Factories written exclusion prohibits autonomous production deployment.",
                }
            )
        disclosures.append(
            "Four hard factory prohibitions: Anything outward, Live charges, Silent retries, Signing its own work."
        )

    elif slug == "denver-ai-class":
        if _match_variants_without_negation(_DENVER_AI_CLASS_PAID_RE, goal_variants):
            violations.append(
                {
                    "check_id": "denver-ai-class-free-and-cohost-lock",
                    "detail": "Denver AI Class is strictly a $0 free community workshop with nothing to buy; paid pricing, paid bootcamps, and ticket fees are prohibited.",
                }
            )
        if _match_variants_without_negation(_DENVER_AI_CLASS_COHOST_OMISSION_RE, goal_variants):
            violations.append(
                {
                    "check_id": "denver-ai-class-free-and-cohost-lock",
                    "detail": "Denver AI Class requires co-host attribution for Rodgers Intelligence Group LLC and Loehr Impact Ventures LLC (James Loehr); omitting co-host attribution is prohibited.",
                }
            )
        disclosures.append(
            "Free community workshop ($0, with nothing to buy), Jan 2027 6:30-7:30 PM America/Denver, co-hosted by Rodgers Intelligence Group LLC + Loehr Impact Ventures LLC."
        )

    elif slug == "rig-studios-chrome-extension":
        if _match_variants_without_negation(_CHROME_STORE_LIVE_RE, goal_variants):
            violations.append(
                {
                    "check_id": "rig-studios-chrome-extension-prelaunch",
                    "detail": "Extension is private pre-launch (chrome_web_store_listed: false); do not claim a live Chrome Web Store listing.",
                }
            )
        disclosures.append(
            "Private pre-launch companion (chrome_web_store_listed: false); RIG Aside is independent of external aside.com."
        )

    if violations:
        raise GrokobotError(
            "Compliance guardrail violation(s): "
            + "; ".join(f"[{v['check_id']}] {v['detail']}" for v in violations),
            error_code="COMPLIANCE_VIOLATION",
            exit_code=1,
            gate_d_status="BLOCKED_COMPLIANCE",
            details={"violations": violations, "product": slug, "skill": skill_slug},
        )

    product_holds = list(prod.get("gate_d_policy", {}).get("product_specific_holds", []))
    return {
        "status": "PASS",
        "checked_ids": _dedupe_preserve_order(checked_ids),
        "mandatory_disclosures": _dedupe_preserve_order(disclosures),
        "written_exclusions": _dedupe_preserve_order(exclusions),
        "product_specific_holds": product_holds,
    }


def classify_action(
    *,
    action: str,
    product_ctx: ProductContext,
) -> tuple[str, bool, str, int]:
    """Return (risk_class, requires_approval, gate_d_status, exit_code)."""
    prod_held = set(product_ctx.product.get("gate_d_policy", {}).get("held_actions", HELD_ACTIONS))
    if action in SAFE_ACTIONS:
        risk_class = "read_only" if action == "read" else "draft_only"
        return risk_class, False, "DRAFT_ONLY_AWAITING_APPROVAL", 0
    if action in HELD_ACTIONS or action in prod_held:
        return "outward_mutation", True, "HELD_REQUIRES_APPROVAL", 2
    raise GrokobotError(
        f"Unrecognized Gate-D action: {action!r}",
        error_code="INVALID_ACTION",
    )


def compute_proof_hash(proof_doc: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 over proof.json excluding the proof_hash field itself."""
    without_hash = {k: v for k, v in proof_doc.items() if k != "proof_hash"}
    return sha256_bytes(canonical_json_bytes(without_hash))


def build_request_markdown(
    *,
    run_id: str,
    product_ctx: ProductContext,
    skill_meta: dict[str, Any],
    bot_entry: dict[str, Any],
    action: str,
    risk_class: str,
    requires_approval: bool,
    gate_d_status: str,
    goal: str,
    compliance: dict[str, Any],
    preflight: dict[str, Any],
    bypass_env_blocked: list[str],
    classify_sha256: str,
    dormant_sha256: str,
) -> str:
    """Render Stage-3 human approval request packet (`request.md`)."""
    lines: list[str] = [
        f"# Gate-D Approval Request — `{run_id}`",
        "",
        "## Summary",
        f"- **Run ID:** `{run_id}`",
        f"- **Gate-D Status:** `{gate_d_status}` (`send_executed: false`)",
        f"- **Requires Typed Approval:** `{str(requires_approval).lower()}`",
        f"- **Product:** `{product_ctx.slug}` ({product_ctx.product['name']})",
        f"- **Vertical:** `{product_ctx.vertical['slug']}`" if product_ctx.vertical else "- **Vertical:** none",
        f"- **Skill:** `{skill_meta['slug']}` (estimated cost: {skill_meta.get('estimated_cost_usd_range', '$0.00')})",
        f"- **Specialist Bot:** `{bot_entry['bot_id']}`",
        f"- **Action / Risk Class:** `{action}` / `{risk_class}`",
        f"- **Goal:** {_format_request_goal(goal)}",
        f"- **classify.json SHA-256:** `{classify_sha256}`",
        f"- **dormant.json SHA-256:** `{dormant_sha256}`",
    ]
    if bypass_env_blocked:
        lines.append(
            f"- **Bypass Env Vars Neutralized:** `{', '.join(bypass_env_blocked)}` (Gate-D bypass forbidden)"
        )

    lines.extend(["", "## Adapter Preflight (`Skip != Pass`)"])
    for pname, pinfo in preflight.get("primitives", {}).items():
        lines.append(f"- `{pname}`: **{pinfo['status']}** — {pinfo['detail']}")

    lines.extend(["", "## Written Exclusions & Mandatory Disclosures"])
    for item in compliance["written_exclusions"]:
        lines.append(f"- Exclusion: {item}")
    for item in compliance["mandatory_disclosures"]:
        lines.append(f"- Disclosure: {item}")

    lines.extend(
        [
            "",
            "## Exact Human Approval Command",
            "To approve this exact sealed packet (case-sensitive, zero extra whitespace):",
            "```bash",
            f"bin/grokobot-marketing approve --run-dir <run_dir> --phrase \"APPROVE {run_id}\" --approver \"<Your Name>\" --json",
            "```",
            "",
        ]
    )
    return "\n".join(lines)


def seal_run_packet(
    *,
    out_dir: Path,
    run_id: str,
    product_ctx: ProductContext,
    skill_meta: dict[str, Any],
    bot_entry: dict[str, Any],
    backend: str,
    action: str,
    goal: str,
    compliance: dict[str, Any],
    preflight: dict[str, Any],
    hydrated_prompt: str,
    draft_artifact: str,
    bypass_env_blocked: list[str],
) -> tuple[Path, dict[str, Any], int]:
    """Execute Gate-D Stages 1 (Classify), 2 (Dormant), 3 (Request), and 6 (Proof seal)."""
    if not RUN_ID_RE.match(run_id):
        raise GrokobotError(f"Unsafe run_id: {run_id!r}", error_code="INVALID_RUN_ID")

    risk_class, requires_approval, gate_d_status, exit_code = classify_action(
        action=action,
        product_ctx=product_ctx,
    )

    try:
        out_dir.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise GrokobotError(
            f"Cannot create output directory {out_dir}: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc
    run_dir = out_dir / run_id
    try:
        run_dir_is_link = run_dir.is_symlink()
    except OSError as exc:
        raise GrokobotError(
            f"Cannot inspect run directory {run_dir}: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc
    if run_dir_is_link:
        raise GrokobotError(
            f"Run directory must not be a symlink: {run_dir}",
            error_code="SYMLINK_FORBIDDEN",
        )
    try:
        run_dir.mkdir(parents=True, exist_ok=False)
    except OSError as exc:
        raise GrokobotError(
            f"Cannot create run directory {run_dir}: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc

    now = utc_now_iso()
    gate_d_obj: dict[str, Any] = {
        "status": gate_d_status,
        "send_executed": False,
        "requires_approval": requires_approval,
        "approved": False,
        "approval_phrase_required": f"APPROVE {run_id}",
        "bypass_env_blocked": list(bypass_env_blocked),
    }

    classify_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "stage": "classify",
        "run_id": run_id,
        "created_at_utc": now,
        "product_slug": product_ctx.slug,
        "vertical_slug": product_ctx.vertical["slug"] if product_ctx.vertical else None,
        "skill": skill_meta["slug"],
        "bot_id": bot_entry["bot_id"],
        "backend": backend,
        "action": action,
        "risk_class": risk_class,
        "requires_approval": requires_approval,
        "approval_phrase_required": f"APPROVE {run_id}",
        "compliance_status": compliance["status"],
        "compliance_checks": compliance["checked_ids"],
        "product_specific_holds": compliance["product_specific_holds"],
        "bypass_env_blocked": list(bypass_env_blocked),
        "gate_d": gate_d_obj,
    }

    proposed_side_effects: list[str] = []
    if requires_approval:
        proposed_side_effects.append(
            f"Held `{action}` side effect for `{skill_meta['slug']}` on `{product_ctx.slug}` awaiting exact `APPROVE {run_id}`."
        )
    else:
        proposed_side_effects.append(
            f"Zero external side effects (`{action}` drafts-only packet)."
        )

    dormant_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "stage": "dormant",
        "run_id": run_id,
        "created_at_utc": now,
        "product_slug": product_ctx.slug,
        "vertical_slug": product_ctx.vertical["slug"] if product_ctx.vertical else None,
        "skill": skill_meta["slug"],
        "bot_id": bot_entry["bot_id"],
        "backend": backend,
        "action": action,
        "goal": goal,
        "zero_outbound_proof": {
            "send_executed": False,
            "network_calls_made": 0,
            "live_mutations_executed": 0,
        },
        "gate_d": gate_d_obj,
        "mandatory_disclosures": compliance["mandatory_disclosures"],
        "written_exclusions": compliance["written_exclusions"],
        "adapter_preflight": preflight,
        "proposed_side_effects": proposed_side_effects,
        "artifacts_generated": [
            "hydrated_prompt.md",
            "draft_artifact.md",
            "adapter_preflight.json",
        ],
    }

    classify_path = run_dir / "classify.json"
    dormant_path = run_dir / "dormant.json"
    prompt_path = run_dir / "hydrated_prompt.md"
    draft_path = run_dir / "draft_artifact.md"
    preflight_path = run_dir / "adapter_preflight.json"
    request_path = run_dir / "request.md"
    proof_path = run_dir / "proof.json"

    write_json_no_symlink(classify_path, classify_doc)
    write_json_no_symlink(dormant_path, dormant_doc)
    write_text_no_symlink(prompt_path, hydrated_prompt)
    write_text_no_symlink(draft_path, draft_artifact)
    write_json_no_symlink(preflight_path, preflight)

    classify_sha = sha256_file(classify_path)
    dormant_sha = sha256_file(dormant_path)

    request_md = build_request_markdown(
        run_id=run_id,
        product_ctx=product_ctx,
        skill_meta=skill_meta,
        bot_entry=bot_entry,
        action=action,
        risk_class=risk_class,
        requires_approval=requires_approval,
        gate_d_status=gate_d_status,
        goal=goal,
        compliance=compliance,
        preflight=preflight,
        bypass_env_blocked=bypass_env_blocked,
        classify_sha256=classify_sha,
        dormant_sha256=dormant_sha,
    )
    write_text_no_symlink(request_path, request_md)

    artifacts_hashes = {
        "classify.json": classify_sha,
        "dormant.json": dormant_sha,
        "hydrated_prompt.md": sha256_file(prompt_path),
        "draft_artifact.md": sha256_file(draft_path),
        "adapter_preflight.json": sha256_file(preflight_path),
        "request.md": sha256_file(request_path),
    }

    proof_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "stage": "proof",
        "lifecycle_state": "DORMANT_SEALED",
        "run_id": run_id,
        "sealed_at_utc": now,
        "prev_proof_hash": "genesis",
        "gate_d": gate_d_obj,
        "artifacts": artifacts_hashes,
    }
    proof_doc["proof_hash"] = compute_proof_hash(proof_doc)
    write_json_no_symlink(proof_path, proof_doc)

    return run_dir, proof_doc, exit_code


def _load_packet_json(run_dir: Path, filename: str) -> tuple[Path, dict[str, Any]]:
    path = resolve_safe_child(run_dir, filename, field_name=filename)
    try:
        is_file = path.is_file()
    except OSError as exc:
        raise GrokobotError(
            f"Gate-D tamper detected: cannot inspect {filename}: {exc}",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        ) from exc
    if not is_file:
        raise GrokobotError(
            f"Missing required Gate-D packet file: {filename}",
            error_code="GATE_D_PACKET_INCOMPLETE",
            gate_d_status="BLOCKED_TAMPER",
        )
    try:
        raw = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise GrokobotError(
            f"Gate-D tamper detected: cannot read {filename}: {exc}",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        ) from exc
    obj = loads_strict_json(raw, source=filename)
    if not isinstance(obj, dict):
        raise GrokobotError(
            f"Gate-D packet file {filename} must be a JSON object",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )
    return path, obj


def verify_and_approve_run(
    *,
    run_dir_raw: str | Path,
    phrase: str,
    approver: str = "Human Reviewer",
    backend_override: str | None = None,
    root: Path | None = None,
    env: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Verify Gate-D packet integrity + exact `APPROVE <run_id>` phrase and execute Stages 4–6."""
    reject_nul(phrase, "phrase")
    approver_clean = sanitize_single_line(approver, field_name="approver")
    if backend_override is not None:
        if not isinstance(backend_override, str) or backend_override not in VALID_BACKENDS:
            raise GrokobotError(
                f"Unsupported adapter backend: {backend_override!r} (expected one of {', '.join(VALID_BACKENDS)})",
                error_code="INVALID_BACKEND",
            )
    bypass_env_blocked = detect_bypass_env(env)

    run_dir = validate_safe_external_dir(
        run_dir_raw,
        field_name="run_dir",
        must_exist=True,
    )
    assert_dir_has_no_symlinks(run_dir)

    classify_path, classify_doc = _load_packet_json(run_dir, "classify.json")
    dormant_path, dormant_doc = _load_packet_json(run_dir, "dormant.json")
    proof_path, proof_doc = _load_packet_json(run_dir, "proof.json")

    run_id = proof_doc.get("run_id")
    if (
        not isinstance(run_id, str)
        or not RUN_ID_RE.match(run_id)
        or classify_doc.get("run_id") != run_id
        or dormant_doc.get("run_id") != run_id
    ):
        raise GrokobotError(
            "Gate-D tamper detected: mismatched or invalid run_id across classify.json, dormant.json, and proof.json",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )

    # Verify strict boolean send_executed === false across all packet files.
    for fname, doc in (
        ("classify.json", classify_doc),
        ("dormant.json", dormant_doc),
        ("proof.json", proof_doc),
    ):
        gd = doc.get("gate_d")
        if not isinstance(gd, dict) or type(gd.get("send_executed")) is not bool or gd.get("send_executed") is not False:
            raise GrokobotError(
                f"Gate-D tamper detected: {fname} does not satisfy gate_d.send_executed === false",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )

    # Verify proof.json self-hash.
    declared_proof_hash = proof_doc.get("proof_hash")
    if not isinstance(declared_proof_hash, str) or not SHA256_HEX_RE.match(declared_proof_hash):
        raise GrokobotError(
            "Gate-D tamper detected: invalid or missing proof_hash in proof.json",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )
    expected_proof_hash = compute_proof_hash(proof_doc)
    if not hmac.compare_digest(declared_proof_hash, expected_proof_hash):
        raise GrokobotError(
            "Gate-D tamper detected: proof.json proof_hash mismatch",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )

    # Reject double-approval replay & pre-existing execute.json collisions BEFORE any Stage 4 writes.
    approval_path = run_dir / "approval.json"
    try:
        approval_exists = approval_path.exists()
    except OSError as exc:
        raise GrokobotError(
            f"Cannot inspect approval path {approval_path}: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc
    if approval_exists or proof_doc.get("lifecycle_state") == "APPROVED_SEALED":
        raise GrokobotError(
            f"Run {run_id!r} has already been approved; replay forbidden",
            error_code="ALREADY_APPROVED",
            gate_d_status="REJECTED_APPROVAL",
        )
    execute_path = run_dir / "execute.json"
    try:
        execute_is_link = execute_path.is_symlink()
        execute_exists = execute_path.exists() if not execute_is_link else True
    except OSError as exc:
        raise GrokobotError(
            f"Cannot inspect execute path {execute_path}: {exc}",
            error_code="UNSAFE_PATH",
        ) from exc
    if execute_is_link:
        raise GrokobotError(
            f"Refusing to write through symlink: {execute_path}",
            error_code="SYMLINK_FORBIDDEN",
            gate_d_status="BLOCKED_TAMPER",
        )
    if execute_exists:
        raise GrokobotError(
            f"Gate-D tamper detected: unexpected pre-existing execute.json in {run_dir}",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )

    # 1. Enforce exact pre-approval lifecycle_state and genesis prev_proof_hash.
    if (
        proof_doc.get("lifecycle_state") != "DORMANT_SEALED"
        or proof_doc.get("prev_proof_hash") != "genesis"
    ):
        raise GrokobotError(
            "Gate-D tamper detected: proof.json must have lifecycle_state=='DORMANT_SEALED' and prev_proof_hash=='genesis'",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )

    # 2. Require ALL 6 canonical sealed artifacts to exist, be non-symlinks inside run_dir,
    #    and match recomputed on-disk SHA-256 digests.
    artifacts = proof_doc.get("artifacts")
    if not isinstance(artifacts, dict):
        raise GrokobotError(
            "Gate-D tamper detected: proof.json artifacts must be an object",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )
    missing_sealed = [name for name in REQUIRED_SEALED_ARTIFACTS if name not in artifacts]
    if missing_sealed:
        raise GrokobotError(
            f"Gate-D tamper detected: proof.json missing required sealed artifact(s): {', '.join(missing_sealed)}",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )
    verified_hashes: dict[str, str] = {}
    for rel_name, expected_sha in artifacts.items():
        if (
            not isinstance(rel_name, str)
            or "/" in rel_name
            or "\\" in rel_name
            or ".." in rel_name
            or not isinstance(expected_sha, str)
            or not SHA256_HEX_RE.match(expected_sha)
        ):
            raise GrokobotError(
                f"Gate-D tamper detected: unsafe artifact entry {rel_name!r} in proof.json",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )
        art_path = resolve_safe_child(run_dir, rel_name, field_name=rel_name)
        try:
            art_is_link = art_path.is_symlink()
            art_is_file = art_path.is_file() if not art_is_link else False
        except OSError as exc:
            raise GrokobotError(
                f"Gate-D tamper detected: cannot inspect sealed artifact {rel_name}: {exc}",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            ) from exc
        if art_is_link or not art_is_file:
            raise GrokobotError(
                f"Gate-D tamper detected: sealed artifact missing or unsafe: {rel_name}",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )
        try:
            actual_sha = sha256_file(art_path)
        except GrokobotError as exc:
            if exc.error_code == "UNSAFE_PATH":
                raise GrokobotError(
                    f"Gate-D tamper detected: cannot read sealed artifact {rel_name}: {exc.message}",
                    error_code="GATE_D_TAMPER_DETECTED",
                    gate_d_status="BLOCKED_TAMPER",
                ) from exc
            raise
        if not hmac.compare_digest(actual_sha, expected_sha):
            raise GrokobotError(
                f"Gate-D tamper detected: SHA-256 mismatch for {rel_name}",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )
        verified_hashes[rel_name] = actual_sha

    # 3. Cross-check immutable metadata fields across classify.json and dormant.json.
    immutable_fields = (
        "run_id",
        "product_slug",
        "vertical_slug",
        "skill",
        "bot_id",
        "backend",
        "action",
    )
    for field in immutable_fields:
        if field not in classify_doc or field not in dormant_doc:
            raise GrokobotError(
                f"Gate-D tamper detected: missing immutable field {field!r} in classify.json or dormant.json",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )
        c_val = classify_doc[field]
        d_val = dormant_doc[field]
        if type(c_val) is not type(d_val) or c_val != d_val:
            raise GrokobotError(
                f"Gate-D tamper detected: mismatched {field!r} between classify.json ({c_val!r}) and dormant.json ({d_val!r})",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )
        if field == "vertical_slug":
            if c_val is not None and (not isinstance(c_val, str) or not c_val.strip()):
                raise GrokobotError(
                    f"Gate-D tamper detected: invalid immutable field 'vertical_slug': {c_val!r}",
                    error_code="GATE_D_TAMPER_DETECTED",
                    gate_d_status="BLOCKED_TAMPER",
                )
        elif not isinstance(c_val, str) or not c_val.strip():
            raise GrokobotError(
                f"Gate-D tamper detected: invalid immutable field {field!r}: {c_val!r}",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )
    if classify_doc["action"] not in ALL_ACTIONS:
        raise GrokobotError(
            f"Gate-D tamper detected: unrecognized action {classify_doc['action']!r} in sealed packet",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )
    if classify_doc["backend"] not in VALID_BACKENDS:
        raise GrokobotError(
            f"Unsupported adapter backend in sealed packet: {classify_doc['backend']!r} "
            f"(expected one of {', '.join(VALID_BACKENDS)})",
            error_code="INVALID_BACKEND",
            gate_d_status="BLOCKED_TAMPER",
        )

    # 4. Cross-check gate_d status, requires_approval, send_executed, and approved across all 3 JSON docs.
    classify_gd = classify_doc["gate_d"]
    dormant_gd = dormant_doc["gate_d"]
    proof_gd = proof_doc["gate_d"]
    for fname, gd in (
        ("classify.json", classify_gd),
        ("dormant.json", dormant_gd),
        ("proof.json", proof_gd),
    ):
        if (
            type(gd.get("requires_approval")) is not bool
            or type(gd.get("approved")) is not bool
            or gd.get("approved") is not False
            or not isinstance(gd.get("status"), str)
            or not gd["status"].strip()
        ):
            raise GrokobotError(
                f"Gate-D tamper detected: malformed gate_d block in {fname}",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )
    if not (
        classify_gd["status"] == dormant_gd["status"] == proof_gd["status"]
        and classify_gd["requires_approval"] == dormant_gd["requires_approval"] == proof_gd["requires_approval"]
        and classify_doc.get("requires_approval") is classify_gd["requires_approval"]
    ):
        raise GrokobotError(
            "Gate-D tamper detected: gate_d status or requires_approval mismatch across classify.json, dormant.json, and proof.json",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )

    # Verify action matches Gate-D hold classification and risk_class.
    expected_phrase = f"APPROVE {run_id}"
    action = classify_doc["action"]
    if action in HELD_ACTIONS:
        expected_risk_class = "outward_mutation"
        if classify_gd["requires_approval"] is not True or classify_gd["status"] != "HELD_REQUIRES_APPROVAL":
            raise GrokobotError(
                "Gate-D tamper detected: outward action does not match HELD_REQUIRES_APPROVAL classification",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )
    elif action in SAFE_ACTIONS:
        expected_risk_class = "read_only" if action == "read" else "draft_only"
        if classify_gd["requires_approval"] is not False or classify_gd["status"] != "DRAFT_ONLY_AWAITING_APPROVAL":
            raise GrokobotError(
                "Gate-D tamper detected: safe action does not match DRAFT_ONLY_AWAITING_APPROVAL classification",
                error_code="GATE_D_TAMPER_DETECTED",
                gate_d_status="BLOCKED_TAMPER",
            )
    else:
        raise GrokobotError(
            f"Gate-D tamper detected: unrecognized action {action!r}",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )
    if classify_doc.get("risk_class") != expected_risk_class:
        raise GrokobotError(
            f"Gate-D tamper detected: classify.json risk_class {classify_doc.get('risk_class')!r} "
            f"does not match expected {expected_risk_class!r} for action {action!r}",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )

    # 5. Verify dormant.json zero_outbound_proof strict types and zero-egress invariants.
    zop = dormant_doc.get("zero_outbound_proof")
    if (
        not isinstance(zop, dict)
        or type(zop.get("send_executed")) is not bool
        or zop.get("send_executed") is not False
        or type(zop.get("network_calls_made")) is not int
        or zop.get("network_calls_made") != 0
        or type(zop.get("live_mutations_executed")) is not int
        or zop.get("live_mutations_executed") != 0
    ):
        raise GrokobotError(
            "Gate-D tamper detected: dormant.json zero_outbound_proof failed zero-egress invariants",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )

    # 6. Verify request.md human-reviewed summary lines (unique bullets), goal binding,
    #    SHA-256 bindings, and APPROVE phrase.
    dormant_goal = dormant_doc.get("goal")
    if not isinstance(dormant_goal, str) or not dormant_goal.strip():
        raise GrokobotError(
            "Gate-D tamper detected: missing or invalid 'goal' in dormant.json",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )
    reject_nul(dormant_goal, "goal")

    request_path = resolve_safe_child(run_dir, "request.md", field_name="request.md")
    try:
        request_text = request_path.read_bytes().decode("utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise GrokobotError(
            f"Gate-D tamper detected: cannot read request.md: {exc}",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        ) from exc
    classify_sha = verified_hashes["classify.json"]
    dormant_sha = verified_hashes["dormant.json"]
    product_slug = classify_doc["product_slug"]
    vertical_slug = classify_doc["vertical_slug"]
    skill_slug = classify_doc["skill"]
    bot_id = classify_doc["bot_id"]

    request_lines = request_text.splitlines()
    expected_vertical_line = (
        f"- **Vertical:** `{vertical_slug}`" if vertical_slug is not None else "- **Vertical:** none"
    )
    required_exact_lines = (
        f"- **Run ID:** `{run_id}`",
        f"- **Gate-D Status:** `{classify_gd['status']}` (`send_executed: false`)",
        f"- **Requires Typed Approval:** `{str(classify_gd['requires_approval']).lower()}`",
        expected_vertical_line,
        f"- **Specialist Bot:** `{bot_id}`",
        f"- **Action / Risk Class:** `{action}` / `{expected_risk_class}`",
        f"- **classify.json SHA-256:** `{classify_sha}`",
        f"- **dormant.json SHA-256:** `{dormant_sha}`",
    )
    canonical_bullet_prefixes = (
        "- **Run ID:** ",
        "- **Gate-D Status:** ",
        "- **Requires Typed Approval:** ",
        "- **Product:** ",
        "- **Vertical:** ",
        "- **Skill:** ",
        "- **Specialist Bot:** ",
        "- **Action / Risk Class:** ",
        "- **Goal:** ",
        "- **classify.json SHA-256:** ",
        "- **dormant.json SHA-256:** ",
    )
    bad_bullet_counts = [
        prefix
        for prefix in canonical_bullet_prefixes
        if sum(1 for line in request_lines if line.startswith(prefix)) != 1
    ]
    expected_product_prefix = f"- **Product:** `{product_slug}` ("
    expected_skill_prefix = f"- **Skill:** `{skill_slug}` ("
    expected_goal_block = (
        f"\n- **Action / Risk Class:** `{action}` / `{expected_risk_class}`\n"
        f"- **Goal:** {_format_request_goal(dormant_goal)}\n"
        f"- **classify.json SHA-256:** `{classify_sha}`\n"
    )
    missing_summary = [line for line in required_exact_lines if line not in request_lines]
    has_product_line = any(line.startswith(expected_product_prefix) for line in request_lines)
    has_skill_line = any(line.startswith(expected_skill_prefix) for line in request_lines)
    if (
        bad_bullet_counts
        or missing_summary
        or not has_product_line
        or not has_skill_line
        or expected_goal_block not in request_text
        or expected_phrase not in request_text
    ):
        raise GrokobotError(
            "Gate-D tamper detected: request.md missing exact unique human-reviewed summary lines, goal binding, SHA-256 digest binding, or APPROVE phrase",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )

    # 7. Re-validate product/vertical/skill existence, disallowed-skill policy, and full
    #    product compliance on dormant.json["goal"] (strictly BEFORE Stage 4-6 writes).
    effective_root = default_repo_root() if root is None else root
    try:
        product_ctx = load_product_context(effective_root, product_slug, vertical=vertical_slug)
    except GrokobotError as exc:
        if exc.error_code in (
            "FILE_NOT_FOUND",
            "UNSAFE_PATH",
            "SYMLINK_FORBIDDEN",
            "INVALID_CATALOG",
            "INVALID_EXCLUSIONS",
        ):
            raise
        raise GrokobotError(
            f"Gate-D tamper detected: sealed packet references invalid product/vertical ({exc.message})",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        ) from exc
    try:
        skill_meta, _skill_md = load_skill_entry(effective_root, skill_slug)
    except GrokobotError as exc:
        if exc.error_code in (
            "FILE_NOT_FOUND",
            "UNSAFE_PATH",
            "SYMLINK_FORBIDDEN",
            "INVALID_SKILL_MAP",
        ):
            raise
        raise GrokobotError(
            f"Gate-D tamper detected: sealed packet references invalid skill ({exc.message})",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        ) from exc
    try:
        roster = load_bot_roster(effective_root)
    except GrokobotError as exc:
        if exc.error_code in (
            "FILE_NOT_FOUND",
            "UNSAFE_PATH",
            "SYMLINK_FORBIDDEN",
            "INVALID_BOT_ROSTER",
        ):
            raise
        raise GrokobotError(
            f"Gate-D tamper detected: unable to load bot roster ({exc.message})",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        ) from exc
    valid_bot_ids = {
        entry.get("bot_id")
        for entry in roster.get("bots", [])
        if isinstance(entry, dict) and isinstance(entry.get("bot_id"), str)
    }
    if bot_id not in valid_bot_ids:
        raise GrokobotError(
            f"Gate-D tamper detected: sealed packet references unknown bot_id {bot_id!r}",
            error_code="GATE_D_TAMPER_DETECTED",
            gate_d_status="BLOCKED_TAMPER",
        )
    disallowed_skills = set(product_ctx.playbooks.get("disallowed_skills", []))
    if (
        skill_slug in disallowed_skills
        or skill_slug == "feedback"
        or product_slug in skill_meta.get("disallowed_products", [])
    ):
        raise GrokobotError(
            f"Skill {skill_slug!r} is strictly disallowed for product {product_slug!r} and cannot be approved.",
            error_code="DISALLOWED_SKILL_FOR_PRODUCT",
            exit_code=1,
            gate_d_status="BLOCKED_COMPLIANCE",
            details={
                "product": product_slug,
                "skill": skill_slug,
                "disallowed_skills": sorted(disallowed_skills),
            },
        )
    check_product_compliance(
        product_ctx=product_ctx,
        skill_slug=skill_slug,
        action=action,
        goal=dormant_goal,
        root=effective_root,
    )

    # Exact constant-time UTF-8 approval phrase verification (ZERO whitespace/case/Unicode leniency).
    if not hmac.compare_digest(phrase.encode("utf-8"), expected_phrase.encode("utf-8")):
        raise GrokobotError(
            f"Approval phrase mismatch: exact case-sensitive match required ({expected_phrase!r}); send_executed remains false.",
            error_code="APPROVAL_PHRASE_MISMATCH",
            exit_code=1,
            gate_d_status="REJECTED_APPROVAL",
            details={
                "run_id": run_id,
                "bypass_env_blocked": bypass_env_blocked,
            },
        )

    # Pre-instantiate & preflight adapter atomically BEFORE writing approval.json / execute.json.
    backend_name = backend_override or str(dormant_doc.get("backend", "grokobot"))
    adapter = get_adapter(backend_name, env=env, local_storage_dir=run_dir)
    preflight = adapter.preflight_skill(skill_meta, action=action)
    if action in SAFE_ACTIONS and preflight["overall_status"] == "AVAILABLE":
        exec_status = "AVAILABLE_LOCAL_ONLY"
        exec_note = "Exact human approval verified; local draft-only action verified with zero outward sends."
    else:
        exec_status = "UNAVAILABLE"
        exec_note = (
            "Exact human approval verified; external vendor credentials/live dispatch transport unavailable "
            "in pure-stdlib Gate-D runtime so no outward send was executed (Skip != Pass)."
        )

    now = utc_now_iso()
    request_sha = verified_hashes["request.md"]

    gate_d_approved: dict[str, Any] = {
        "status": "APPROVED_READY_FOR_EXECUTION",
        "send_executed": False,
        "requires_approval": bool(classify_doc.get("requires_approval", True)),
        "approved": True,
        "approval_phrase_required": expected_phrase,
        "bypass_env_blocked": bypass_env_blocked,
    }

    # Preflight writability of run_dir and proof.json BEFORE mutating a single byte.
    try:
        if not os.access(run_dir, os.W_OK | os.X_OK):
            raise GrokobotError(
                f"Gate-D run directory is not writable: {run_dir}",
                error_code="UNSAFE_PATH",
                exit_code=1,
            )
        if not os.access(proof_path, os.W_OK):
            raise GrokobotError(
                f"Gate-D proof.json is not writable: {proof_path}",
                error_code="UNSAFE_PATH",
                exit_code=1,
            )
        original_proof_bytes = proof_path.read_bytes()
    except OSError as exc:
        raise GrokobotError(
            f"Unable to verify writability or snapshot proof.json at {proof_path}: {exc}",
            error_code="UNSAFE_PATH",
            exit_code=1,
        ) from exc

    # Stage 4: Write approval.json.
    approval_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "stage": "approve",
        "run_id": run_id,
        "timestamp": now,
        "approved_at": now,
        "approved_at_utc": now,
        "approver": approver_clean,
        "phrase_verified": True,
        "phrase_sha256": sha256_bytes(phrase.encode("utf-8")),
        "dormant_sha256": dormant_sha,
        "classify_sha256": classify_sha,
        "request_sha256": request_sha,
        "prior_proof_hash": declared_proof_hash,
        "bypass_env_blocked": bypass_env_blocked,
        "gate_d": gate_d_approved,
    }

    # Stage 5: Prepare honest execute.json (NEVER fakes a live send).
    execute_doc: dict[str, Any] = {
        "schema_version": "1.0.0",
        "stage": "execute",
        "run_id": run_id,
        "executed_at_utc": now,
        "backend": backend_name,
        "action": action,
        "skill": skill_slug,
        "execution_status": exec_status,
        "send_executed": False,
        "missing_requirements": preflight.get("missing_requirements", []),
        "adapter_preflight": preflight,
        "note": exec_note,
        "gate_d": gate_d_approved,
    }

    approval_attempted = False
    execute_attempted = False
    proof_attempted = False
    try:
        approval_attempted = True
        write_json_no_symlink(approval_path, approval_doc)

        execute_attempted = True
        write_json_no_symlink(execute_path, execute_doc)

        # Stage 6: Re-seal proof.json with hash chain to prior_proof_hash.
        new_artifacts = dict(artifacts)
        new_artifacts["approval.json"] = sha256_file(approval_path)
        new_artifacts["execute.json"] = sha256_file(execute_path)

        new_proof_doc: dict[str, Any] = {
            "schema_version": "1.0.0",
            "stage": "proof",
            "lifecycle_state": "APPROVED_SEALED",
            "run_id": run_id,
            "sealed_at_utc": now,
            "prev_proof_hash": declared_proof_hash,
            "gate_d": gate_d_approved,
            "artifacts": new_artifacts,
        }
        new_proof_doc["proof_hash"] = compute_proof_hash(new_proof_doc)
        proof_attempted = True
        write_json_no_symlink(proof_path, new_proof_doc)
    except Exception:
        if proof_attempted:
            try:
                if not proof_path.is_symlink():
                    current_proof_bytes = proof_path.read_bytes() if proof_path.exists() else None
                    if current_proof_bytes != original_proof_bytes:
                        proof_path.write_bytes(original_proof_bytes)
            except OSError:
                pass
        if execute_attempted:
            try:
                if not execute_path.is_symlink() and execute_path.exists():
                    execute_path.unlink()
            except OSError:
                pass
        if approval_attempted:
            try:
                if not approval_path.is_symlink() and approval_path.exists():
                    approval_path.unlink()
            except OSError:
                pass
        raise

    return {
        "status": "PASS",
        "run_id": run_id,
        "run_dir": str(run_dir),
        "approver": approver_clean,
        "phrase_verified": True,
        "execution_status": exec_status,
        "adapter_preflight": preflight,
        "approval_path": str(approval_path),
        "execute_path": str(execute_path),
        "proof_path": str(proof_path),
        "proof_hash": new_proof_doc["proof_hash"],
        "prev_proof_hash": declared_proof_hash,
        "gate_d": gate_d_approved,
    }

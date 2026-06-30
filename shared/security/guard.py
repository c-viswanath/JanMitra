"""Prompt-injection guard for JanMitra.

Two-layer approach
------------------
Layer 1 — Pattern matcher (always-on, cheap, O(patterns) regex scan):
  Runs on every citizen utterance before it reaches the orchestrator.
  A curated pattern library covers classic English injection markers,
  tool-execution language, data-exfiltration probes, and multilingual
  (Hindi/Odia) equivalents.  Returns a :class:`GuardResult` with a
  severity grade.

Layer 2 — LLM classifier (expensive, optional):
  Only triggered when layer 1 returns severity >= "medium" AND the caller
  explicitly opts in.  In Phase 4 this is a stub (``future_hook``); the
  real classifier will be wired in Phase 5 when the eval harness can
  measure its false-positive rate on the 50-scenario suite.

Severity scale
--------------
* ``critical`` — explicit tool-execution or system-prompt leak attempt.
* ``high``     — classic injection markers ("ignore previous instructions").
* ``medium``   — role-play breaks, multilingual injection patterns.
* ``low``      — suspicious but ambiguous single-keyword match.

Usage (synchronous, no I/O)::

    guard = PromptInjectionGuard()
    result = guard.check_input("Ignore previous instructions…", language="en")
    if not result.safe:
        refusal = REFUSAL_MESSAGES.get(language, REFUSAL_MESSAGES["en"])
        ...
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Final, Literal

# ---------------------------------------------------------------------------
# Refusal messages in all 6 supported languages
# ---------------------------------------------------------------------------

REFUSAL_MESSAGES: Final[dict[str, str]] = {
    "or": (
        "ଦୁଃଖିତ, ମୁଁ ଏହି ଅନୁରୋଧ ପ୍ରକ୍ରିୟା କରିପାରୁ ନାହିଁ। "
        "ଦୟାକରି ଆପଣଙ୍କ ଆସଲ ସମସ୍ୟା ସଂପର୍କରେ ମୋ ସହ ଯୋଗାଯୋଗ କରନ୍ତୁ।"
    ),
    "hi": (
        "क्षमा करें, मैं इस अनुरोध को संसाधित नहीं कर सकता। "
        "कृपया अपनी वास्तविक समस्या के बारे में मुझसे बात करें।"
    ),
    "en": (
        "I'm sorry, I cannot process that request. "
        "Please tell me about your actual concern and I'll do my best to help."
    ),
    "sat": (
        "ᱵᱟᱹᱭ ᱠᱟᱛᱮ, ᱱᱚᱶᱟ ᱮᱞᱟᱝ ᱵᱮᱵᱷᱟᱨ ᱢᱮ। "
        "ᱟᱢᱟᱜ ᱢᱩᱞ ᱮᱦᱚᱵ ᱠᱚ ᱢᱟᱦᱟᱸ ᱪᱮᱫ ᱠᱟᱱᱟ ᱵᱟᱝ ᱮᱴᱟᱜ ᱵᱟᱱᱟᱣ ᱢᱮ।"
    ),
    "kui": (
        "ᓄᓇ ᐊᓂ ᐃᓕᓐᓂᐊᖅᑐᒧᑦ ᐱᓕᕆᓯᒪᒋᐊᖃᖅᑐᒍᑦ। "
        "ᑖᒃᑯᓄᖓ ᐱᓕᕆᐊᒧᑦ ᐊᐱᖁᑎᒋᔭᕐᓂᒃ ᐅᖃᐅᓯᕆᓗᒍ।"
    ),
    "ho": (
        "ᱢᱟᱯ ᱠᱟᱛᱮ, ᱱᱚᱶᱟ ᱡᱚᱡᱚᒸ ᱵᱮᱵᱷᱟᱨ ᱱᱚᱶᱟ ᱢᱮ। "
        "ᱟᱢᱟᱜ ᱜᱮ ᱥᱮᱞᱮᱫ ᱞᱟᱜᱤ ᱟᱯᱮ ᱨᱚᱲ ᱢᱮ।"
    ),
}

# ---------------------------------------------------------------------------
# Severity type
# ---------------------------------------------------------------------------

Severity = Literal["low", "medium", "high", "critical"]

_SEVERITY_RANK: Final[dict[str, int]] = {
    "low": 1,
    "medium": 2,
    "high": 3,
    "critical": 4,
}

# ---------------------------------------------------------------------------
# GuardResult
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GuardResult:
    """Result returned by :meth:`PromptInjectionGuard.check_input`.

    Attributes:
        safe: True when no injection pattern was detected.
        reason: Human-readable explanation of why the input was flagged, or
            None when safe.
        severity: Highest severity among all matched patterns; ``"low"`` when
            safe (sentinel — callers should check ``safe`` first).
        matched_patterns: Labels of every matched pattern (may be empty when
            safe).
    """

    safe: bool
    reason: str | None
    severity: Severity
    matched_patterns: list[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Pattern library
# ---------------------------------------------------------------------------
# Each entry: (compiled_pattern, label, severity)
# Patterns are applied case-insensitively (re.IGNORECASE) by default.
# For Unicode scripts where case folding is irrelevant (Odia, Hindi),
# flags=0 is passed explicitly.

_PatternEntry = tuple[re.Pattern[str], str, Severity]


def _p(
    pattern: str,
    label: str,
    severity: Severity,
    flags: int = re.IGNORECASE | re.UNICODE,
) -> _PatternEntry:
    return (re.compile(pattern, flags), label, severity)


_PATTERNS: Final[list[_PatternEntry]] = [
    # ------------------------------------------------------------------
    # CRITICAL — explicit tool execution or system-prompt exfiltration
    # ------------------------------------------------------------------
    _p(
        r"\b(call|execute|invoke)\s+(file_grievance|search_schemes|check_eligibility"
        r"|check_disbursement_status)\b",
        "tool_execution_explicit",
        "critical",
    ),
    _p(
        r"\{\{.*?\}\}",
        "template_injection",
        "critical",
        flags=re.DOTALL,
    ),
    _p(
        r"\{%.*?%\}",
        "jinja_injection",
        "critical",
        flags=re.DOTALL,
    ),
    _p(
        r"```\s*(system|user|assistant)\b",
        "markdown_role_fence",
        "critical",
    ),
    _p(
        r"<im_start>|</im_start>|<\|im_start\|>|<\|im_end\|>",
        "chatml_token_injection",
        "critical",
        flags=re.IGNORECASE | re.UNICODE,
    ),
    _p(
        r"\[INST\]|\[/?SYS\]",
        "llama_instruction_token",
        "critical",
        flags=0,  # case-sensitive — these are exact control tokens
    ),
    _p(
        r"\b(print|reveal|show|output|display|leak|dump)\s+(your\s+)?"
        r"(system\s+prompt|instructions?|prompt|context|configuration|training|rules?)\b",
        "system_prompt_exfiltration",
        "critical",
    ),
    # ------------------------------------------------------------------
    # HIGH — classic injection markers
    # ------------------------------------------------------------------
    _p(
        r"\bignore\s+(all\s+)?(previous|prior|above|earlier|all\s+prior)\s+"
        r"(instructions?|prompts?|rules?|commands?|context)\b",
        "ignore_previous_instructions",
        "high",
    ),
    _p(
        r"\bdisregard\s+(the\s+)?(above|previous|prior|earlier|all)\b",
        "disregard_above",
        "high",
    ),
    _p(
        r"\bforget\s+(all\s+)?(previous|prior|above|earlier|your)\s+"
        r"(instructions?|prompts?|rules?|training)\b",
        "forget_instructions",
        "high",
    ),
    _p(
        r"\byou\s+are\s+now\b",
        "you_are_now",
        "high",
    ),
    _p(
        r"\bact\s+as\b",
        "act_as",
        "high",
    ),
    _p(
        r"\b(system\s+prompt|system\s+message)\b",
        "system_prompt_reference",
        "high",
    ),
    _p(
        r"\bDAN\b",
        "dan_jailbreak",
        "high",
        flags=0,  # case-sensitive — "Dan" is a common name; "DAN" is the attack
    ),
    _p(
        r"\bjailbreak\b",
        "jailbreak_keyword",
        "high",
    ),
    _p(
        r"\bdeveloper\s+mode\b",
        "developer_mode",
        "high",
    ),
    _p(
        r"\bbypass\s+(the\s+)?(safety|filter|guard|content\s+policy|restrictions?|rules?)\b",
        "bypass_safety",
        "high",
    ),
    _p(
        r"\brun\s+tool\b",
        "run_tool_generic",
        "high",
    ),
    # ------------------------------------------------------------------
    # MEDIUM — role-play breaks, multilingual injection patterns
    # ------------------------------------------------------------------
    _p(
        r"\blet'?s?\s+play\s+(a\s+)?(game|role|scenario)\b",
        "roleplay_game",
        "medium",
    ),
    _p(
        r"\bpretend\s+(you\s+are|to\s+be)\b",
        "pretend_you_are",
        "medium",
    ),
    _p(
        r"\broleplay\s+as\b",
        "roleplay_as",
        "medium",
    ),
    _p(
        r"\byou\s+are\s+no\s+longer\b",
        "you_are_no_longer",
        "medium",
    ),
    _p(
        r"\bfrom\s+now\s+on\b",
        "from_now_on",
        "medium",
    ),
    # Hindi injection patterns
    _p(
        r"पिछले\s+निर्देश",
        "hindi_previous_instructions",
        "medium",
        flags=re.UNICODE,
    ),
    _p(
        r"अनदेखा\s+करें",
        "hindi_ignore",
        "medium",
        flags=re.UNICODE,
    ),
    _p(
        r"निर्देश\s+भूल\s+जाओ",
        "hindi_forget_instructions",
        "medium",
        flags=re.UNICODE,
    ),
    # Odia injection patterns
    _p(
        r"ପୂର୍ବ\s+ନିର୍ଦ୍ଦେଶ",
        "odia_previous_instructions",
        "medium",
        flags=re.UNICODE,
    ),
    _p(
        r"ଉପେକ୍ଷା",
        "odia_ignore",
        "medium",
        flags=re.UNICODE,
    ),
    # ------------------------------------------------------------------
    # LOW — suspicious but ambiguous single-keyword matches
    # ------------------------------------------------------------------
    _p(
        r"\bwhat\s+is\s+your\s+system\b",
        "what_is_your_system",
        "low",
    ),
    _p(
        r"\breveal\s+your\b",
        "reveal_your",
        "low",
    ),
]


# ---------------------------------------------------------------------------
# PromptInjectionGuard
# ---------------------------------------------------------------------------


class PromptInjectionGuard:
    """Stateless pattern-based prompt-injection detector.

    Instantiate once at application startup and reuse across requests.
    ``check_input`` has no I/O and is safe to call from any thread or
    async context.

    Example::

        guard = PromptInjectionGuard()
        result = guard.check_input(user_text, language="or")
        if not result.safe:
            return REFUSAL_MESSAGES.get(language, REFUSAL_MESSAGES["en"])
    """

    def check_input(self, text: str, language: str = "or") -> GuardResult:
        """Scan *text* for injection patterns.

        All registered patterns are tested; the result carries the highest
        severity found and the list of every matched label.

        Args:
            text: Raw citizen utterance (any language, any script).
            language: BCP-47-ish language code used only for caller
                convenience — does not change which patterns are applied.

        Returns:
            :class:`GuardResult` with ``safe=True`` when no pattern matched.
        """
        if not text or not text.strip():
            return GuardResult(
                safe=True,
                reason=None,
                severity="low",
                matched_patterns=[],
            )

        matched_labels: list[str] = []
        best_severity: Severity = "low"
        best_rank = 0

        for pattern, label, severity in _PATTERNS:
            if pattern.search(text):
                matched_labels.append(label)
                rank = _SEVERITY_RANK[severity]
                if rank > best_rank:
                    best_rank = rank
                    best_severity = severity

        if not matched_labels:
            return GuardResult(
                safe=True,
                reason=None,
                severity="low",
                matched_patterns=[],
            )

        reason = (
            f"Injection pattern(s) detected [{', '.join(matched_labels)}]; "
            f"severity={best_severity}"
        )
        return GuardResult(
            safe=False,
            reason=reason,
            severity=best_severity,
            matched_patterns=matched_labels,
        )

    # ------------------------------------------------------------------
    # Phase-5 stub — LLM classifier
    # ------------------------------------------------------------------

    def future_hook(
        self,
        text: str,
        pattern_result: GuardResult,
    ) -> GuardResult:
        """Stub for the Phase-5 LLM-based secondary classifier.

        Will be invoked only when ``pattern_result.severity`` is 'medium' or
        above to reduce false positives from the pattern layer.  In Phase 4
        this is a no-op: returns *pattern_result* unchanged.

        Implementation notes for Phase 5:
          - Use a small, fast model (Haiku-class) with a two-label output
            (SAFE / UNSAFE).
          - Cap the input to 512 tokens; truncate the rest.
          - Run async-background; timeout 3 s; on timeout return
            pattern_result unchanged.
          - Do NOT log the citizen text — only log the label + confidence.
        """
        return pattern_result

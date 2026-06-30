"""Conversation-level guardrails for JanMitra.

Four hard limits protect citizens from runaway conversations and protect
infrastructure from cost overruns:

  1. ``max_turns``              — total user/assistant turns in a conversation
  2. ``max_cost_inr``           — cumulative INR LLM spend
  3. ``max_total_tokens``       — cumulative input + output tokens
  4. ``max_same_tool_in_a_row`` — consecutive calls to the SAME tool

When any limit is exceeded, :meth:`ConversationGuardrails.check` returns a
:class:`GuardrailVerdict` with ``ok=False``.  The orchestrator then:
  - Appends a polite handoff message in the citizen's language to the
    conversation messages.
  - Sets ``state["handoff"] = True`` so HTTP and CLI callers can mark
    the conversation as ended.
  - Writes an ``audit_log`` row (handled by the orchestrator, not here).

This module is pure Python — no I/O, no async.  Safe to unit-test without
a DB or event loop.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

# ---------------------------------------------------------------------------
# Configuration dataclass
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GuardrailConfig:
    """Immutable configuration for conversation-level limits.

    All limits have conservative pilot-appropriate defaults.  Override at
    construction time when the deployment context warrants it (e.g. a
    dedicated kiosk with a larger token budget).
    """

    max_turns: int = 30
    """Maximum number of user+assistant turns (each ``run_turn`` call = 1)."""

    max_cost_inr: Decimal = field(default=Decimal("8.00"))
    """Maximum cumulative LLM cost in INR for a single conversation.

    Raised from ₹5 to ₹8 so multi-step eligibility flows (get_citizen_profile +
    a few search_schemes + check_eligibility per candidate) don't trip on a
    single inquisitive turn. At gpt-4o-mini rates (~₹0.01-0.02 per call) this
    still bounds a runaway loop to a few hundred LLM calls.
    """

    max_total_tokens: int = 50_000
    """Maximum combined input + output tokens across the conversation."""

    max_same_tool_in_a_row: int = 6
    """Maximum consecutive calls to the same tool name before halting.

    Raised from 3 to 6 because the eligibility flow legitimately calls
    search_schemes and check_eligibility several times in sequence when
    exploring candidate programs for a citizen. A truly stuck loop will
    still get caught well before runaway cost.
    """


# ---------------------------------------------------------------------------
# Verdict dataclass
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class GuardrailVerdict:
    """Result returned by :meth:`ConversationGuardrails.check`."""

    ok: bool
    """True when all limits are within bounds."""

    reason: str | None
    """Human-readable reason for the failure (None when ok=True)."""

    rule_violated: str | None
    """Machine-readable rule name, one of the ``GuardrailConfig`` field names
    (e.g. ``"max_turns"``).  None when ``ok=True``."""


# ---------------------------------------------------------------------------
# Multilingual handoff messages
# ---------------------------------------------------------------------------

HANDOFF_MESSAGES: Final[dict[str, str]] = {
    "or": (
        "ମୁଁ ଆପଣଙ୍କୁ ଏକ ମାନବ ଅଧିକାରୀଙ୍କ ନିକଟକୁ ହସ୍ତାନ୍ତର କରୁଛି। "
        "ଆପଣଙ୍କ ବାର୍ତ୍ତାଳାପ ଇତିହାସ ସଂରକ୍ଷିତ ରହିବ। "
        "ଦୟାକରି ଅପେକ୍ଷା କରନ୍ତୁ।"
    ),
    "hi": (
        "मैं आपको एक मानव अधिकारी के पास भेज रहा हूँ। "
        "आपका बातचीत का इतिहास सुरक्षित रहेगा। "
        "कृपया प्रतीक्षा करें।"
    ),
    "en": (
        "I need to hand you to a human officer. "
        "Your conversation history will be preserved. "
        "Please wait a moment."
    ),
    "sat": (
        "ञाम आपनाञ मानव अफसर रे पाठाव काना। "
        "आपनाञ गपशप इतिहास बाँचाव थाकाना। "
        "काना जोतो थाकेन।"
    ),
    "kui": (
        "ನಾನು ನಿನ್ನನ್ನು ಒಬ್ಬ ಮಾನವ ಅಧಿಕಾರಿಗೆ ವರ್ಗಾಯಿಸುತ್ತಿದ್ದೇನೆ. "
        "ನಿಮ್ಮ ಸಂಭಾಷಣೆ ಉಳಿಸಲಾಗುತ್ತದೆ. "
        "ದಯಮಾಡಿ ನಿರೀಕ್ಷಿಸಿ।"
    ),
    "ho": (
        "ञिञ चेत मानव अफसर ओकोए पाठाव काना। "
        "ञिञ गपशप ताला आरे राखा काना। "
        "काना जोतो थाकेम।"
    ),
}

_DEFAULT_HANDOFF: Final[str] = HANDOFF_MESSAGES["en"]


def get_handoff_message(language: str) -> str:
    """Return a polite handoff message in *language*.

    Falls back to English for unsupported language codes.
    """
    return HANDOFF_MESSAGES.get(language, _DEFAULT_HANDOFF)


# ---------------------------------------------------------------------------
# Guardrails class
# ---------------------------------------------------------------------------


class ConversationGuardrails:
    """Stateless conversation-level limit checker.

    Thread-safe and async-safe (pure Python, no I/O).  Instantiate once and
    reuse across conversations.

    Example::

        guardrails = ConversationGuardrails()
        verdict = guardrails.check(
            turn_count=state["turn_count"],
            total_tokens=state["tokens_in"] + state["tokens_out"],
            total_cost=state["cost_inr"],
            recent_tool_names=["search_schemes", "search_schemes", "search_schemes"],
        )
        if not verdict.ok:
            # append handoff message, set state["handoff"] = True
            ...
    """

    def __init__(self, config: GuardrailConfig | None = None) -> None:
        self.config = config if config is not None else GuardrailConfig()

    def check(
        self,
        *,
        turn_count: int,
        total_tokens: int,
        total_cost: Decimal,
        recent_tool_names: list[str],
    ) -> GuardrailVerdict:
        """Evaluate all four guardrails and return the first violation found.

        Args:
            turn_count: number of completed ``run_turn`` calls so far
                (including the turn that is about to be added; i.e. the
                orchestrator should pass ``current_turn_count + 1`` here).
            total_tokens: cumulative ``tokens_in + tokens_out``.
            total_cost: cumulative LLM cost in INR as a ``Decimal``.
            recent_tool_names: ordered list of tool names from the last N
                assistant messages, newest-last.  The orchestrator extracts
                these from ``tool_use`` content blocks.

        Returns:
            :class:`GuardrailVerdict` with ``ok=True`` if all limits are
            within bounds, or ``ok=False`` with ``reason`` and
            ``rule_violated`` set on the first violated rule.
        """
        if turn_count > self.config.max_turns:
            return GuardrailVerdict(
                ok=False,
                reason=(
                    f"conversation exceeded {self.config.max_turns} turns "
                    f"(current: {turn_count})"
                ),
                rule_violated="max_turns",
            )

        if total_cost > self.config.max_cost_inr:
            return GuardrailVerdict(
                ok=False,
                reason=(
                    f"conversation cost ₹{total_cost} exceeds limit "
                    f"₹{self.config.max_cost_inr}"
                ),
                rule_violated="max_cost_inr",
            )

        if total_tokens > self.config.max_total_tokens:
            return GuardrailVerdict(
                ok=False,
                reason=(
                    f"conversation token count {total_tokens} exceeds limit "
                    f"{self.config.max_total_tokens}"
                ),
                rule_violated="max_total_tokens",
            )

        if recent_tool_names:
            consecutive = _count_trailing_same(recent_tool_names)
            if consecutive >= self.config.max_same_tool_in_a_row:
                tool = recent_tool_names[-1]
                return GuardrailVerdict(
                    ok=False,
                    reason=(
                        f"tool '{tool}' called {consecutive} times in a row "
                        f"(limit: {self.config.max_same_tool_in_a_row})"
                    ),
                    rule_violated="max_same_tool_in_a_row",
                )

        return GuardrailVerdict(ok=True, reason=None, rule_violated=None)


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------


def _count_trailing_same(names: list[str]) -> int:
    """Return the length of the trailing run of equal elements.

    >>> _count_trailing_same(["a", "b", "b", "b"])
    3
    >>> _count_trailing_same(["a"])
    1
    >>> _count_trailing_same([])
    0
    """
    if not names:
        return 0
    last = names[-1]
    count = 0
    for name in reversed(names):
        if name == last:
            count += 1
        else:
            break
    return count

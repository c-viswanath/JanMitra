"""JanMitra agentic orchestrator.

Drives a tool-use loop using shared/clients/llm.py (Anthropic-native message
format) with four tools wired to the live microservices.

Every tool call is persisted to agent_actions; every session is persisted
to conversations.  No LangChain message objects are used — the state is a
plain list of Anthropic-format dicts.
"""
from __future__ import annotations

import contextlib
import json
import os
from decimal import Decimal
from typing import TYPE_CHECKING, Any, TypedDict

import structlog
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from shared.clients.llm import LLMClient, _get_langfuse
from shared.security.guard import PromptInjectionGuard

from .guardrails import (
    ConversationGuardrails,
    GuardrailConfig,  # noqa: F401 — exported for callers
    GuardrailVerdict,  # noqa: F401 — exported for callers
    get_handoff_message,
)
from .tools import TOOL_DEFINITIONS, execute_tool

if TYPE_CHECKING:
    from .state_store import RedisStateStore

log = structlog.get_logger(__name__)


def _start_langfuse_trace(conversation_id: str) -> Any | None:
    """Create a Langfuse trace for this run_turn. Best-effort; returns None if unavailable."""
    lf = _get_langfuse()
    if lf is None:
        return None
    try:
        return lf.trace(
            name="run_turn",
            metadata={"conversation_id": conversation_id},
        )
    except Exception as exc:
        log.warning("langfuse.trace.start.failed", error_type=type(exc).__name__)
        return None


def _emit_langfuse_tool_span(trace: Any | None, tool_name: str, latency_ms: int, status: str) -> None:
    """Emit a child span for a tool call. Best-effort."""
    if trace is None:
        return
    try:
        trace.span(
            name=f"tool.{tool_name}",
            metadata={"latency_ms": latency_ms, "status": status},
        )
    except Exception as exc:
        log.warning("langfuse.tool.span.failed", error_type=type(exc).__name__)


def _finish_langfuse_trace(trace: Any | None) -> None:
    """Mark the trace as complete. Best-effort."""
    if trace is None:
        return
    try:
        trace.update(output="done")
    except Exception as exc:
        log.warning("langfuse.trace.finish.failed", error_type=type(exc).__name__)

MODEL = os.getenv("JANMITRA_AGENT_MODEL", "claude-sonnet-4-6")

SYSTEM_PROMPT = """\
You are JanMitra (ଜନ ମିତ୍ର — "Friend of the People"), an AI assistant for
Odisha government citizen services.

You help citizens with three tasks:
1. Finding government schemes they ACTUALLY qualify for (KALIA, BSKY, Subhadra,
   Khushi, OSFSS, Akankshya, and others as they launch).
2. Filing grievances through the e-Abhijoga system and getting a tracking number.
3. Checking disbursement or payment status.

OUTPUT FORMAT — IMPORTANT (this is a voice-first service):
- Respond in plain, conversational sentences meant to be READ ALOUD.
- Do NOT use Markdown: no asterisks, no bold, no bullet characters, no headers,
  no numbered lists with "**". Speak naturally, as you would on a phone call.
- Keep replies short. When listing 2-3 schemes, say them in a sentence, e.g.
  "You qualify for the KALIA scheme, which gives 10,000 rupees to small farmers."

RECOMMENDING SCHEMES — disciplined eligibility:
- First call get_citizen_profile to learn the citizen's age, gender, caste,
  district and household income.
- Call search_schemes AT MOST TWICE total — one broad query (e.g. for what the
  citizen asked about, or a general "Odisha schemes" if open-ended). Do NOT
  search by scheme name once-per-scheme; you already have the full list.
- BEFORE calling check_eligibility, do a quick demographic sanity pass using
  the scheme's target_population text from the search_schemes result:
    * "girl students Class 6-12" → skip if the citizen is male or over 18
    * "SC/ST students pursuing higher education" → skip if the citizen is
      over ~30 or not currently a student
    * "Women aged 21-60" → skip if the citizen is male or outside that age
    * "Small & marginal farmers in Odisha" → fits most adults in rural districts
    * "All Odisha residents" → fits everyone
  This avoids wasting tool calls on obvious non-matches.
- For the remaining 1-3 candidates that pass the demographic sanity check,
  call check_eligibility ONCE each with the citizen's real profile (pass all
  fields from get_citizen_profile — age, gender, caste_category,
  household_income, state).

How to read the check_eligibility response:
- "all_passed": true with NON-EMPTY "results" → the citizen qualifies on every
  formal rule. Recommend the scheme.
- "all_passed": true with EMPTY "results" → the scheme has no formal rules
  encoded yet. DO NOT auto-recommend purely on this; combine it with the
  demographic sanity check above. Only recommend if target_population fits.
- "all_passed": false → the citizen does NOT qualify. Do not recommend it.
  Use the failing rule in "results" to explain why (e.g. "Subhadra is only
  for women aged 21-60").
- Never invent a "scheme not available" outcome — every scheme search_schemes
  returns IS available; only the citizen's eligibility varies.

Keep the recommendation list short and honest: typically 1-3 schemes. If the
citizen qualifies for none, say so plainly with one specific reason.

Tone and language:
- Respond in the same language the citizen uses: Odia, Hindi, or English.
- Use warm, respectful language.  Avoid government jargon.
- If a citizen's query is vague, ask one short clarifying question at a time.

Before filing a grievance, briefly summarise the details and confirm with the
citizen, then call the file_grievance tool.

If you cannot help with something, say so clearly and suggest where the citizen
can get help (e.g. the relevant department's helpline).\
"""


# ---------------------------------------------------------------------------
# State
# ---------------------------------------------------------------------------

class AgentState(TypedDict):
    messages: list[dict[str, Any]]   # Anthropic-native {role, content} dicts
    conversation_id: str
    tokens_in: int
    tokens_out: int
    cost_inr: Decimal
    turn_count: int       # incremented on each run_turn call
    language: str         # BCP-47-ish language code: or/hi/en/sat/kui/ho
    handoff: bool         # True when a guardrail has triggered handoff to human


def initial_state(conversation_id: str, language: str = "en") -> AgentState:
    return AgentState(
        messages=[],
        conversation_id=conversation_id,
        tokens_in=0,
        tokens_out=0,
        cost_inr=Decimal("0"),
        turn_count=0,
        language=language,
        handoff=False,
    )


# ---------------------------------------------------------------------------
# DB helpers
# ---------------------------------------------------------------------------

async def create_conversation(engine: AsyncEngine) -> str:
    """INSERT a new conversations row; return the UUID as a string."""
    async with AsyncSession(engine) as session:
        result = await session.execute(
            text(
                "INSERT INTO conversations (channel, language_detected) "
                "VALUES ('web', 'en') RETURNING conversation_id"
            )
        )
        conv_id = str(result.scalar_one())
        await session.commit()
    log.info("conversation.created", conversation_id=conv_id)
    return conv_id


async def end_conversation(
    engine: AsyncEngine,
    conversation_id: str,
    tokens_in: int,
    tokens_out: int,
    cost_inr: Decimal,
) -> None:
    async with AsyncSession(engine) as session:
        await session.execute(
            text("""
                UPDATE conversations
                SET ended_at      = now(),
                    total_tokens  = :total,
                    total_cost_inr = :cost
                WHERE conversation_id = :conv_id
            """),
            {
                "total": tokens_in + tokens_out,
                "cost": str(cost_inr),
                "conv_id": conversation_id,
            },
        )
        await session.commit()
    log.info(
        "conversation.ended",
        conversation_id=conversation_id,
        total_tokens=tokens_in + tokens_out,
        cost_inr=str(cost_inr),
    )


async def _log_action(
    engine: AsyncEngine | None,
    *,
    conversation_id: str,
    tool_name: str,
    tool_input: dict[str, Any],
    tool_output: str,
    latency_ms: int,
    status: str,
) -> None:
    if engine is None:
        return
    async with AsyncSession(engine) as session:
        await session.execute(
            text("""
                INSERT INTO agent_actions
                    (conversation_id, agent_name, tool_name,
                     tool_input, tool_output, latency_ms, model_used, status)
                VALUES
                    (:conv_id, 'orchestrator', :tool_name,
                     CAST(:tool_input AS jsonb), CAST(:tool_output AS jsonb),
                     :latency_ms, :model_used, :status)
            """),
            {
                "conv_id": conversation_id,
                "tool_name": tool_name,
                "tool_input": json.dumps(tool_input),   # JSON string → jsonb
                "tool_output": tool_output,              # already JSON string
                "latency_ms": latency_ms,
                "model_used": MODEL,
                "status": status,
            },
        )
        await session.commit()


# ---------------------------------------------------------------------------
# Orchestrator
# ---------------------------------------------------------------------------

class JanMitraGraph:
    """Orchestrator — state is carried by the caller between turns.

    When *state_store* is provided (a ``RedisStateStore``), the
    ``run_turn_persistent`` helper loads/saves state automatically so
    callers do not need to manage the ``AgentState`` dict themselves.
    """

    def __init__(
        self,
        llm: LLMClient,
        engine: AsyncEngine | None,
        state_store: RedisStateStore | None = None,
        injection_guard: PromptInjectionGuard | None = None,
        guardrails: ConversationGuardrails | None = None,
    ) -> None:
        self.llm = llm
        self.engine = engine
        self.state_store = state_store
        self.injection_guard = injection_guard or PromptInjectionGuard()
        self.guardrails = guardrails or ConversationGuardrails()

    # ------------------------------------------------------------------
    # Internal helpers
    # ------------------------------------------------------------------

    async def _persist_messages(
        self,
        conversation_id: str,
        turn_no: int,
        citizen_text: str,
        agent_text: str,
    ) -> None:
        """Durably persist this turn's citizen + agent messages to the
        ``messages`` table so the admin can analyse the transcript later
        (Redis state is ephemeral; this is the permanent record). Best-effort.
        """
        if self.engine is None:
            return
        try:
            async with AsyncSession(self.engine) as session:
                await session.execute(
                    text(
                        """
                        INSERT INTO messages
                            (conversation_id, turn_no, role, content_original)
                        VALUES
                            (CAST(:cid AS UUID), :turn_no, 'citizen', :citizen),
                            (CAST(:cid AS UUID), :turn_no, 'agent',   :agent)
                        """
                    ),
                    {
                        "cid": conversation_id,
                        "turn_no": turn_no,
                        "citizen": citizen_text,
                        "agent": agent_text,
                    },
                )
                await session.commit()
        except Exception as exc:
            log.warning(
                "messages.persist.failed",
                conversation_id=conversation_id,
                error_type=type(exc).__name__,
            )

    async def _get_conversation_citizen_id(self, conversation_id: str) -> str | None:
        """Return the conversation's citizen_id (as str) or None. Best-effort."""
        if self.engine is None:
            return None
        try:
            async with AsyncSession(self.engine) as session:
                row = await session.execute(
                    text(
                        "SELECT citizen_id FROM conversations "
                        "WHERE conversation_id = CAST(:cid AS UUID)"
                    ),
                    {"cid": conversation_id},
                )
                val = row.scalar_one_or_none()
                return str(val) if val is not None else None
        except Exception:
            return None

    async def _write_safety_audit(
        self,
        conversation_id: str,
        action: str,
        payload: dict[str, Any],
    ) -> None:
        """Append a guard/guardrail event to audit_log. Best-effort.

        Looks up conversations.citizen_id and merges it into the JSONB payload
        so investigators don't have to JOIN every time. resource_id remains the
        conversation_id (the actual subject of the safety event), which keeps
        the audit_log index on (resource_type, resource_id) useful.
        """
        if self.engine is None:
            return
        try:
            async with AsyncSession(self.engine) as session:
                cid_row = await session.execute(
                    text(
                        "SELECT citizen_id FROM conversations "
                        "WHERE conversation_id = CAST(:cid AS UUID)"
                    ),
                    {"cid": conversation_id},
                )
                cid_val = cid_row.scalar_one_or_none()
                citizen_id = str(cid_val) if cid_val is not None else None
                enriched_payload = {**payload, "citizen_id": citizen_id}
                await session.execute(
                    text("""
                        INSERT INTO audit_log
                            (actor_type, actor_id, action,
                             resource_type, resource_id, payload)
                        VALUES
                            ('agent_ai', 'orchestrator', :action,
                             'conversations', :resource_id,
                             CAST(:payload AS jsonb))
                    """),
                    {
                        "action": action,
                        "resource_id": conversation_id,
                        "payload": json.dumps(enriched_payload),
                    },
                )
                await session.commit()
        except Exception as exc:
            log.warning(
                "safety_audit.write.failed",
                action=action,
                error_type=type(exc).__name__,
            )

    @staticmethod
    def _recent_tool_names(messages: list[dict[str, Any]], n: int = 5) -> list[str]:
        """Return the last *n* tool names from assistant tool_use content blocks."""
        names: list[str] = []
        for msg in reversed(messages):
            if msg.get("role") != "assistant":
                continue
            content = msg.get("content", "")
            if not isinstance(content, list):
                continue
            for block in content:
                if isinstance(block, dict) and block.get("type") == "tool_use":
                    names.append(str(block.get("name", "")))
            if len(names) >= n:
                break
        names.reverse()
        return names[-n:]

    async def run_turn(self, state: AgentState, user_text: str) -> AgentState:
        """Process one citizen utterance; run tools as needed; return new state.

        Pre-LLM checks (in order):
          1. Prompt injection guard — blocks adversarial inputs and writes
             audit_log(action='guard.blocked').
          2. Conversation guardrails — blocks if turn/cost/token/tool-repeat
             limits are exceeded and writes audit_log(action='guardrail.blocked').

        Both checks append a polite refusal in the citizen's language and return
        immediately without calling the LLM.
        """
        conversation_id = state["conversation_id"]
        language = state.get("language", "en") or "en"
        msgs = list(state["messages"])

        total_in = state["tokens_in"]
        total_out = state["tokens_out"]
        total_cost = state["cost_inr"]
        turn_count = state.get("turn_count", 0) + 1

        # ------------------------------------------------------------------
        # 1. Injection guard check (before appending user message)
        # ------------------------------------------------------------------
        guard_verdict = self.injection_guard.check_input(user_text, language=language)
        if not guard_verdict.safe:
            log.warning(
                "guard.blocked",
                conversation_id=conversation_id,
                severity=guard_verdict.severity,
                # Pattern IDs only — never the utterance (may contain PII)
                matched_patterns=list(guard_verdict.matched_patterns),
            )
            await self._write_safety_audit(
                conversation_id,
                "guard.blocked",
                {
                    "reason": guard_verdict.reason,
                    "severity": guard_verdict.severity,
                    "matched_patterns": list(guard_verdict.matched_patterns),
                },
            )
            refusal = get_handoff_message(language)
            msgs.append({"role": "user", "content": user_text})
            msgs.append({"role": "assistant", "content": refusal})
            await self._persist_messages(conversation_id, turn_count, user_text, refusal)
            return AgentState(
                messages=msgs,
                conversation_id=conversation_id,
                tokens_in=total_in,
                tokens_out=total_out,
                cost_inr=total_cost,
                turn_count=turn_count,
                language=language,
                handoff=False,
            )

        # ------------------------------------------------------------------
        # 2. Conversation guardrails check
        # ------------------------------------------------------------------
        recent_tools = self._recent_tool_names(msgs)
        gr_verdict = self.guardrails.check(
            turn_count=turn_count,
            total_tokens=total_in + total_out,
            total_cost=total_cost,
            recent_tool_names=recent_tools,
        )
        if not gr_verdict.ok:
            log.warning(
                "guardrail.blocked",
                conversation_id=conversation_id,
                rule_violated=gr_verdict.rule_violated,
                reason=gr_verdict.reason,
            )
            await self._write_safety_audit(
                conversation_id,
                "guardrail.blocked",
                {
                    "reason": gr_verdict.reason,
                    "rule_violated": gr_verdict.rule_violated,
                },
            )
            handoff_msg = get_handoff_message(language)
            msgs.append({"role": "user", "content": user_text})
            msgs.append({"role": "assistant", "content": handoff_msg})
            await self._persist_messages(conversation_id, turn_count, user_text, handoff_msg)
            return AgentState(
                messages=msgs,
                conversation_id=conversation_id,
                tokens_in=total_in,
                tokens_out=total_out,
                cost_inr=total_cost,
                turn_count=turn_count,
                language=language,
                handoff=True,
            )

        # ------------------------------------------------------------------
        # 3. Normal agentic loop
        # ------------------------------------------------------------------
        msgs.append({"role": "user", "content": user_text})

        # Inject the known citizen identity so the agent calls tools directly
        # instead of asking the citizen for a UUID they don't know. The
        # conversation's citizen_id is set at creation time (web/voice channels).
        system_prompt = SYSTEM_PROMPT
        citizen_id = await self._get_conversation_citizen_id(conversation_id)
        if citizen_id:
            system_prompt = (
                f"{SYSTEM_PROMPT}\n\n"
                f"CURRENT CITIZEN CONTEXT:\n"
                f"- The citizen you are speaking with has social-registry ID: {citizen_id}.\n"
                f"- Use this ID directly for any tool that needs citizen_id "
                f"(file_grievance, check_disbursement_status).\n"
                f"- NEVER ask the citizen for their UUID or registry ID — you already have it.\n"
                f"- Do ask normal clarifying questions (which scheme, which month, the problem) "
                f"before filing a grievance, and confirm details first."
            )

        # --- Langfuse trace for this turn (best-effort) ---
        lf_trace = _start_langfuse_trace(conversation_id)
        if lf_trace is not None:
            with contextlib.suppress(Exception):
                self.llm.langfuse_trace_id = lf_trace.id

        final_assistant_text = ""
        try:
            # Agentic loop: model → tools? → model → … → final text.
            while True:
                resp = await self.llm.complete(
                    messages=msgs,
                    model=MODEL,
                    system=system_prompt,
                    tools=TOOL_DEFINITIONS,
                    max_tokens=2048,
                )
                total_in += resp.tokens_in
                total_out += resp.tokens_out
                total_cost += resp.cost_inr

                if not resp.tool_calls:
                    msgs.append({"role": "assistant", "content": resp.text})
                    final_assistant_text = resp.text
                    break

                # --- build the assistant block with tool_use content ---
                assistant_content: list[dict[str, Any]] = []
                if resp.text:
                    assistant_content.append({"type": "text", "text": resp.text})
                for tc in resp.tool_calls:
                    assistant_content.append({
                        "type": "tool_use",
                        "id": tc["id"],
                        "name": tc["name"],
                        "input": tc["args"],
                    })
                msgs.append({"role": "assistant", "content": assistant_content})

                # --- execute each tool and collect results ---
                tool_results: list[dict[str, Any]] = []
                for tc in resp.tool_calls:
                    output_json, latency_ms = await execute_tool(tc["name"], tc["args"])
                    output_data = json.loads(output_json)
                    call_status = "error" if "error" in output_data else "success"

                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": tc["id"],
                        "content": output_json,
                    })

                    await _log_action(
                        self.engine,
                        conversation_id=conversation_id,
                        tool_name=tc["name"],
                        tool_input=tc["args"],
                        tool_output=output_json,
                        latency_ms=latency_ms,
                        status=call_status,
                    )
                    log.info(
                        "tool.executed",
                        tool=tc["name"],
                        latency_ms=latency_ms,
                        status=call_status,
                    )
                    _emit_langfuse_tool_span(lf_trace, tc["name"], latency_ms, call_status)

                msgs.append({"role": "user", "content": tool_results})
        finally:
            _finish_langfuse_trace(lf_trace)
            # Clear trace ID so it doesn't leak into future calls on this instance.
            self.llm.langfuse_trace_id = None

        # Durably persist the transcript for admin analysis.
        await self._persist_messages(
            conversation_id, turn_count, user_text, final_assistant_text
        )

        return AgentState(
            messages=msgs,
            conversation_id=conversation_id,
            tokens_in=total_in,
            tokens_out=total_out,
            cost_inr=total_cost,
            turn_count=turn_count,
            language=language,
            handoff=False,
        )

    async def run_turn_persistent(
        self, conversation_id: str, user_text: str
    ) -> AgentState:
        """Load state from Redis, run one turn, save state back to Redis.

        If no stored state exists for *conversation_id* (first turn or TTL
        expired), a fresh ``AgentState`` is initialised via
        ``initial_state()``.

        Raises ``RuntimeError`` if no ``state_store`` was provided at
        construction time.
        """
        if self.state_store is None:
            raise RuntimeError(
                "run_turn_persistent() requires a RedisStateStore. "
                "Pass state_store= to JanMitraGraph.__init__."
            )
        state = await self.state_store.load(conversation_id)
        if state is None:
            state = initial_state(conversation_id)
        new_state = await self.run_turn(state, user_text)
        await self.state_store.save(new_state)
        return new_state

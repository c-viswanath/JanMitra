"""HTTP routes for the JanMitra Orchestrator service."""
from __future__ import annotations

import asyncio
import json
import time
import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

import httpx
import structlog
from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, field_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .deps import GraphDep
from .graph import (
    end_conversation,
    initial_state,
)

log = structlog.get_logger(__name__)

router = APIRouter()

# ---------------------------------------------------------------------------
# Valid channel values from the conversations table CHECK constraint.
# ---------------------------------------------------------------------------
_VALID_CHANNELS = frozenset({"voice", "whatsapp", "sms", "web"})


# ---------------------------------------------------------------------------
# Request / response models
# ---------------------------------------------------------------------------


class ConversationCreateRequest(BaseModel):
    channel: str = "voice"
    citizen_id: uuid.UUID | None = None
    language: str = "or"

    @field_validator("channel")
    @classmethod
    def _validate_channel(cls, v: str) -> str:
        if v not in _VALID_CHANNELS:
            raise ValueError(
                f"channel must be one of {sorted(_VALID_CHANNELS)}, got {v!r}"
            )
        return v


class ConversationCreateResponse(BaseModel):
    conversation_id: uuid.UUID
    channel: str
    language: str
    created_at: datetime


class TurnRequest(BaseModel):
    user_text: str
    language: str = "or"


class ToolCallSummary(BaseModel):
    name: str
    args: dict[str, Any]


class TurnResponse(BaseModel):
    conversation_id: uuid.UUID
    assistant_text: str
    language: str
    tool_calls: list[ToolCallSummary] | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_inr: str | None = None  # Decimal serialised as string


class EndConversationResponse(BaseModel):
    conversation_id: uuid.UUID
    ended_at: datetime
    total_tokens: int
    total_cost_inr: str


class AgentActionSummary(BaseModel):
    action_id: uuid.UUID
    tool_name: str
    status: str
    latency_ms: int | None = None
    created_at: datetime


class TranscriptTurn(BaseModel):
    turn_no: int
    role: str  # citizen | agent | system | tool
    content: str
    created_at: datetime


class ConversationDetailResponse(BaseModel):
    conversation_id: uuid.UUID
    citizen_id: uuid.UUID | None = None
    channel: str
    language_detected: str | None = None
    started_at: datetime
    ended_at: datetime | None = None
    total_tokens: int | None = None
    total_cost_inr: str | None = None
    outcome: str | None = None
    turns: list[TranscriptTurn]
    recent_actions: list[AgentActionSummary]


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _last_assistant_text(messages: list[dict[str, Any]]) -> str:
    """Extract the text of the most-recent assistant message in an AgentState."""
    for msg in reversed(messages):
        if msg.get("role") != "assistant":
            continue
        content = msg.get("content", "")
        if isinstance(content, str):
            return content
        # list of content blocks
        parts = [
            b["text"]
            for b in content
            if isinstance(b, dict) and b.get("type") == "text"
        ]
        if parts:
            return " ".join(parts)
    return ""


def _tool_summaries(messages: list[dict[str, Any]]) -> list[ToolCallSummary]:
    """Collect tool_use blocks from the last assistant turn."""
    summaries: list[ToolCallSummary] = []
    for msg in reversed(messages):
        if msg.get("role") != "assistant":
            continue
        content = msg.get("content", "")
        if not isinstance(content, list):
            break
        for block in content:
            if isinstance(block, dict) and block.get("type") == "tool_use":
                summaries.append(
                    ToolCallSummary(
                        name=str(block.get("name", "")),
                        args=dict(block.get("input", {})),
                    )
                )
        break  # only the last assistant turn
    return summaries


# ---------------------------------------------------------------------------
# POST /conversations
# ---------------------------------------------------------------------------


@router.post("/conversations", response_model=ConversationCreateResponse, status_code=201)
async def post_conversations(
    body: ConversationCreateRequest,
    graph: GraphDep,
) -> ConversationCreateResponse:
    """Create a new conversation row and return its ID."""
    # create_conversation uses the engine attached to the graph.
    async with AsyncSession(graph.engine) as session:
        result = await session.execute(
            text(
                "INSERT INTO conversations (channel, language_detected, citizen_id) "
                "VALUES (:channel, :lang, CAST(:citizen_id AS UUID)) "
                "RETURNING conversation_id, channel, language_detected, started_at"
            ),
            {
                "channel": body.channel,
                "lang": body.language,
                "citizen_id": str(body.citizen_id) if body.citizen_id else None,
            },
        )
        row = result.mappings().one()
        await session.commit()

    log.info(
        "orchestrator.conversation.created",
        conversation_id=str(row["conversation_id"]),
        channel=body.channel,
    )
    return ConversationCreateResponse(
        conversation_id=row["conversation_id"],
        channel=row["channel"],
        language=row["language_detected"] or body.language,
        created_at=row["started_at"],
    )


# ---------------------------------------------------------------------------
# POST /conversations/{conversation_id}/turn
# ---------------------------------------------------------------------------


@router.post(
    "/conversations/{conversation_id}/turn",
    response_model=TurnResponse,
)
async def post_turn(
    conversation_id: uuid.UUID,
    body: TurnRequest,
    graph: GraphDep,
) -> TurnResponse:
    """Process one citizen utterance, run the agentic tool loop, return reply."""
    conv_id_str = str(conversation_id)

    # Verify conversation exists.
    async with AsyncSession(graph.engine) as session:
        chk = await session.execute(
            text(
                "SELECT conversation_id FROM conversations "
                "WHERE conversation_id = :cid"
            ),
            {"cid": conv_id_str},
        )
        if chk.first() is None:
            raise HTTPException(status_code=404, detail="conversation not found")

    # Run the turn — prefer persistent (Redis) if state_store is attached.
    if graph.state_store is not None:
        new_state = await graph.run_turn_persistent(conv_id_str, body.user_text)
    else:
        # Stateless fallback: start from an empty state each call.
        # Callers that need multi-turn memory must deploy with Redis.
        state = initial_state(conv_id_str)
        new_state = await graph.run_turn(state, body.user_text)

    assistant_text = _last_assistant_text(new_state["messages"])
    tool_calls = _tool_summaries(new_state["messages"]) or None

    return TurnResponse(
        conversation_id=conversation_id,
        assistant_text=assistant_text,
        language=body.language,
        tool_calls=tool_calls,
        tokens_in=new_state["tokens_in"],
        tokens_out=new_state["tokens_out"],
        cost_inr=str(new_state["cost_inr"]),
    )


# ---------------------------------------------------------------------------
# POST /conversations/{conversation_id}/end
# ---------------------------------------------------------------------------


@router.post(
    "/conversations/{conversation_id}/end",
    response_model=EndConversationResponse,
)
async def post_end_conversation(
    conversation_id: uuid.UUID,
    graph: GraphDep,
) -> EndConversationResponse:
    """Close a conversation, flush token+cost totals to DB, delete Redis state."""
    conv_id_str = str(conversation_id)

    # Load current token/cost accumulation from Redis (if available) or DB.
    tokens_in = 0
    tokens_out = 0
    cost_inr = Decimal("0")

    if graph.state_store is not None:
        stored = await graph.state_store.load(conv_id_str)
        if stored is not None:
            tokens_in = stored["tokens_in"]
            tokens_out = stored["tokens_out"]
            cost_inr = stored["cost_inr"]
            await graph.state_store.delete(conv_id_str)

    if graph.engine is None:
        raise RuntimeError("Graph engine is None — cannot persist end_conversation")
    await end_conversation(
        graph.engine,
        conv_id_str,
        tokens_in,
        tokens_out,
        cost_inr,
    )

    # Fetch the updated row so we can return ended_at.
    async with AsyncSession(graph.engine) as session:
        result = await session.execute(
            text(
                "SELECT conversation_id, ended_at, total_tokens, total_cost_inr "
                "FROM conversations WHERE conversation_id = :cid"
            ),
            {"cid": conv_id_str},
        )
        row = result.mappings().first()

    if row is None:
        raise HTTPException(status_code=404, detail="conversation not found")

    return EndConversationResponse(
        conversation_id=conversation_id,
        ended_at=row["ended_at"],
        total_tokens=row["total_tokens"] or 0,
        total_cost_inr=str(row["total_cost_inr"] or "0"),
    )


# ---------------------------------------------------------------------------
# GET /conversations/{conversation_id}
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Pydantic models for list + eval endpoints
# ---------------------------------------------------------------------------


class ConversationListItem(BaseModel):
    conversation_id: uuid.UUID
    citizen_id: uuid.UUID | None = None
    channel: str
    language_detected: str | None = None
    started_at: datetime
    ended_at: datetime | None = None
    total_tokens: int | None = None
    total_cost_inr: str | None = None
    last_message_at: datetime | None = None
    tool_count: int = 0
    outcome: str  # 'filed'|'open'|'blocked'|'handed-off'|'resolved'|'failed'|'ended'


class ConversationListResponse(BaseModel):
    items: list[ConversationListItem]
    total: int
    limit: int
    offset: int


class EvalRunItem(BaseModel):
    run_id: uuid.UUID
    run_at: datetime | None = None
    git_sha: str | None = None
    model_version: str | None = None
    prompt_version: str | None = None
    scenario_count: int | None = None
    passed: int | None = None
    failed: int | None = None
    avg_latency_ms: int | None = None
    total_cost_inr: str | None = None
    faithfulness: float | None = None
    answer_relevance: float | None = None
    tool_success_rate: float | None = None
    pass_rate: float | None = None  # derived: passed / scenario_count


class EvalRunDetail(EvalRunItem):
    report: Any = None  # JSONB expanded


# ---------------------------------------------------------------------------
# GET /conversations  — paginated list with filters
# ---------------------------------------------------------------------------


@router.get("/conversations", response_model=ConversationListResponse)
async def list_conversations(
    graph: GraphDep,
    district: str | None = None,
    block: str | None = None,
    channel: str | None = None,
    language: str | None = None,
    status: str | None = Query("all", pattern="^(open|ended|all)$"),
    from_ts: datetime | None = None,
    to_ts: datetime | None = None,
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> ConversationListResponse:
    """Return a paginated list of conversations with derived outcome field.

    Outcome derivation (evaluated in order, first match wins):
    1. 'blocked' — audit_log has a row with action IN ('guard.blocked','guardrail.blocked')
                   for this conversation
    2. 'filed'   — agent_actions has a row with tool_name='file_grievance' AND status='success'
    3. 'resolved'— grievances table has a row with status='resolved' that was filed by this conv
    4. 'ended'   — ended_at is not null (conversation finished without clear outcome)
    5. 'open'    — still in progress
    """
    async with AsyncSession(graph.engine) as session:
        # Build WHERE clauses dynamically — asyncpg nullable param workaround
        conditions: list[str] = []
        params: dict[str, Any] = {"limit": limit, "offset": offset}

        # district/block filter requires a JOIN to social_registry (asyncpg nullable-param
        # pattern: only build the JOIN when the filter is actually provided).
        sr_join = (
            "LEFT JOIN social_registry sr ON sr.citizen_id = c.citizen_id"
            if (district or block)
            else ""
        )

        if channel:
            conditions.append("c.channel = :channel")
            params["channel"] = channel
        if language:
            conditions.append("c.language_detected = :language")
            params["language"] = language
        if status == "open":
            conditions.append("c.ended_at IS NULL")
        elif status == "ended":
            conditions.append("c.ended_at IS NOT NULL")
        if from_ts:
            conditions.append("c.started_at >= :from_ts")
            params["from_ts"] = from_ts
        if to_ts:
            conditions.append("c.started_at <= :to_ts")
            params["to_ts"] = to_ts
        if district:
            conditions.append("sr.district = :district")
            params["district"] = district
        if block:
            conditions.append("sr.block = :block")
            params["block"] = block

        where_clause = ("WHERE " + " AND ".join(conditions)) if conditions else ""

        # Total count
        count_result = await session.execute(
            text(f"SELECT COUNT(*) FROM conversations c {sr_join} {where_clause}"),
            params,
        )
        total: int = count_result.scalar() or 0

        # Main query with aggregated tool_count + last_message_at
        rows_result = await session.execute(
            text(
                f"""
                SELECT
                    c.conversation_id,
                    c.citizen_id,
                    c.channel,
                    c.language_detected,
                    c.started_at,
                    c.ended_at,
                    c.total_tokens,
                    c.total_cost_inr,
                    COUNT(aa.action_id)                     AS tool_count,
                    MAX(aa.created_at)                      AS last_message_at
                FROM conversations c
                {sr_join}
                LEFT JOIN agent_actions aa
                    ON aa.conversation_id = c.conversation_id
                {where_clause}
                GROUP BY c.conversation_id
                ORDER BY c.started_at DESC
                LIMIT :limit OFFSET :offset
                """
            ),
            params,
        )
        rows = rows_result.mappings().all()

        # Bulk-fetch outcomes for returned conversation IDs
        blocked_ids: set[str] = set()
        filed_ids: set[str] = set()
        if rows:
            conv_ids = [str(r["conversation_id"]) for r in rows]
            # 1. Blocked convs
            blocked_result = await session.execute(
                text(
                    """
                    SELECT DISTINCT resource_id
                    FROM audit_log
                    WHERE resource_type = 'conversation'
                      AND action IN ('guard.blocked', 'guardrail.blocked')
                      AND resource_id = ANY(:ids)
                    """
                ),
                {"ids": conv_ids},
            )
            blocked_ids = {r[0] for r in blocked_result.all()}

            # 2. Filed convs (agent_actions with file_grievance success)
            filed_result = await session.execute(
                text(
                    """
                    SELECT DISTINCT conversation_id::text
                    FROM agent_actions
                    WHERE tool_name = 'file_grievance'
                      AND status = 'success'
                      AND conversation_id::text = ANY(:ids)
                    """
                ),
                {"ids": conv_ids},
            )
            filed_ids = {r[0] for r in filed_result.all()}
        else:
            blocked_ids = set()
            filed_ids = set()

    items = []
    for r in rows:
        cid_str = str(r["conversation_id"])
        if cid_str in blocked_ids:
            outcome = "blocked"
        elif cid_str in filed_ids:
            outcome = "filed"
        elif r["ended_at"] is not None:
            outcome = "ended"
        else:
            outcome = "open"

        items.append(
            ConversationListItem(
                conversation_id=r["conversation_id"],
                citizen_id=r["citizen_id"],
                channel=r["channel"],
                language_detected=r["language_detected"],
                started_at=r["started_at"],
                ended_at=r["ended_at"],
                total_tokens=r["total_tokens"],
                total_cost_inr=(
                    str(r["total_cost_inr"]) if r["total_cost_inr"] is not None else None
                ),
                last_message_at=r["last_message_at"],
                tool_count=int(r["tool_count"] or 0),
                outcome=outcome,
            )
        )

    return ConversationListResponse(items=items, total=total, limit=limit, offset=offset)


# ---------------------------------------------------------------------------
# GET /conversations/{conversation_id}/stream  — SSE live transcript
# ---------------------------------------------------------------------------


@router.get("/conversations/{conversation_id}/stream")
async def stream_conversation(
    conversation_id: uuid.UUID,
    graph: GraphDep,
    request: Request,
) -> StreamingResponse:
    """Stream agent_actions for a conversation as Server-Sent Events.

    Implementation note: uses polling (SELECT agent_actions WHERE id > last_seen
    every 500ms) rather than Postgres LISTEN/NOTIFY or Redis pub/sub.
    Rationale for Phase 5: avoids adding a second connection per open stream and
    keeps the pattern stateless for horizontal scaling.  Replace with LISTEN/NOTIFY
    when connection pooling (PgBouncer) is in place.

    Closes automatically when conversations.ended_at IS NOT NULL, when the client
    disconnects (checked via request.is_disconnected()), or after a hard 10-minute
    timeout (1 200 iterations x 500 ms).
    """
    conv_id_str = str(conversation_id)

    from collections.abc import AsyncGenerator

    _MAX_ITERATIONS = 1200  # 1 200 x 0.5 s = 10 minutes hard cap

    async def _event_generator() -> AsyncGenerator[str, None]:
        last_action_id: str | None = None
        # Verify conversation exists before streaming
        async with AsyncSession(graph.engine) as session:
            chk = await session.execute(
                text(
                    "SELECT conversation_id FROM conversations WHERE conversation_id = :cid"
                ),
                {"cid": conv_id_str},
            )
            if chk.first() is None:
                yield "event: error\ndata: {\"detail\": \"conversation not found\"}\n\n"
                return

        for _iteration in range(_MAX_ITERATIONS):
            # --- disconnect check (fast-path — no DB round-trip needed) ---
            if await request.is_disconnected():
                return

            async with AsyncSession(graph.engine) as session:
                # Check if conversation has ended
                ended_result = await session.execute(
                    text(
                        "SELECT ended_at FROM conversations WHERE conversation_id = :cid"
                    ),
                    {"cid": conv_id_str},
                )
                ended_row = ended_result.mappings().first()
                if ended_row is None:
                    yield "event: error\ndata: {\"detail\": \"conversation not found\"}\n\n"
                    return

                # Fetch new actions since last_action_id
                if last_action_id is None:
                    action_rows = await session.execute(
                        text(
                            """
                            SELECT action_id, tool_name, status, latency_ms, created_at
                            FROM agent_actions
                            WHERE conversation_id = :cid
                            ORDER BY created_at ASC
                            """
                        ),
                        {"cid": conv_id_str},
                    )
                else:
                    action_rows = await session.execute(
                        text(
                            """
                            SELECT action_id, tool_name, status, latency_ms, created_at
                            FROM agent_actions
                            WHERE conversation_id = :cid
                              AND created_at > (
                                  SELECT created_at FROM agent_actions
                                  WHERE action_id = CAST(:last_id AS UUID)
                              )
                            ORDER BY created_at ASC
                            """
                        ),
                        {"cid": conv_id_str, "last_id": last_action_id},
                    )
                new_rows = action_rows.mappings().all()

            for row in new_rows:
                last_action_id = str(row["action_id"])
                payload = json.dumps(
                    {
                        "type": "action",
                        "action_id": last_action_id,
                        "tool_name": row["tool_name"],
                        "status": row["status"],
                        "latency_ms": row["latency_ms"],
                        "created_at": row["created_at"].isoformat(),
                    }
                )
                yield f"data: {payload}\n\n"

            if ended_row["ended_at"] is not None and not new_rows:
                # Conversation is closed and no new rows — send close event and stop
                yield 'data: {"type":"done"}\n\n'
                return

            await asyncio.sleep(0.5)

        # Hard timeout reached — inform client and stop
        yield 'data: {"type":"timeout"}\n\n'

    return StreamingResponse(
        _event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------------------------------------------------------------------
# GET /eval-runs
# ---------------------------------------------------------------------------


@router.get("/eval-runs", response_model=list[EvalRunItem])
async def list_eval_runs(
    graph: GraphDep,
    limit: int = Query(20, ge=1, le=100),
) -> list[EvalRunItem]:
    """Return eval_runs rows ordered by run_at DESC with derived pass_rate."""
    async with AsyncSession(graph.engine) as session:
        result = await session.execute(
            text(
                """
                SELECT run_id, run_at, git_sha, model_version, prompt_version,
                       scenario_count, passed, failed, avg_latency_ms,
                       total_cost_inr, faithfulness, answer_relevance, tool_success_rate
                FROM eval_runs
                ORDER BY run_at DESC
                LIMIT :limit
                """
            ),
            {"limit": limit},
        )
        rows = result.mappings().all()

    items = []
    for r in rows:
        pass_rate: float | None = None
        if r["scenario_count"] and r["scenario_count"] > 0 and r["passed"] is not None:
            pass_rate = round(r["passed"] / r["scenario_count"], 4)
        items.append(
            EvalRunItem(
                run_id=r["run_id"],
                run_at=r["run_at"],
                git_sha=r["git_sha"],
                model_version=r["model_version"],
                prompt_version=r["prompt_version"],
                scenario_count=r["scenario_count"],
                passed=r["passed"],
                failed=r["failed"],
                avg_latency_ms=r["avg_latency_ms"],
                total_cost_inr=(
                    str(r["total_cost_inr"]) if r["total_cost_inr"] is not None else None
                ),
                faithfulness=(
                    float(r["faithfulness"]) if r["faithfulness"] is not None else None
                ),
                answer_relevance=(
                    float(r["answer_relevance"])
                    if r["answer_relevance"] is not None
                    else None
                ),
                tool_success_rate=(
                    float(r["tool_success_rate"])
                    if r["tool_success_rate"] is not None
                    else None
                ),
                pass_rate=pass_rate,
            )
        )
    return items


# ---------------------------------------------------------------------------
# GET /eval-runs/{run_id}
# ---------------------------------------------------------------------------


@router.get("/eval-runs/{run_id}", response_model=EvalRunDetail)
async def get_eval_run(
    run_id: uuid.UUID,
    graph: GraphDep,
) -> EvalRunDetail:
    """Return full eval_run row including expanded JSONB report."""
    async with AsyncSession(graph.engine) as session:
        result = await session.execute(
            text(
                """
                SELECT run_id, run_at, git_sha, model_version, prompt_version,
                       scenario_count, passed, failed, avg_latency_ms,
                       total_cost_inr, faithfulness, answer_relevance,
                       tool_success_rate, report
                FROM eval_runs
                WHERE run_id = CAST(:rid AS UUID)
                """
            ),
            {"rid": str(run_id)},
        )
        row = result.mappings().first()

    if row is None:
        raise HTTPException(status_code=404, detail="eval run not found")

    pass_rate: float | None = None
    if row["scenario_count"] and row["scenario_count"] > 0 and row["passed"] is not None:
        pass_rate = round(row["passed"] / row["scenario_count"], 4)

    return EvalRunDetail(
        run_id=row["run_id"],
        run_at=row["run_at"],
        git_sha=row["git_sha"],
        model_version=row["model_version"],
        prompt_version=row["prompt_version"],
        scenario_count=row["scenario_count"],
        passed=row["passed"],
        failed=row["failed"],
        avg_latency_ms=row["avg_latency_ms"],
        total_cost_inr=(
            str(row["total_cost_inr"]) if row["total_cost_inr"] is not None else None
        ),
        faithfulness=(
            float(row["faithfulness"]) if row["faithfulness"] is not None else None
        ),
        answer_relevance=(
            float(row["answer_relevance"]) if row["answer_relevance"] is not None else None
        ),
        tool_success_rate=(
            float(row["tool_success_rate"]) if row["tool_success_rate"] is not None else None
        ),
        report=row["report"],
        pass_rate=pass_rate,
    )


# ---------------------------------------------------------------------------
# GET /conversations/{conversation_id}
# ---------------------------------------------------------------------------


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
)
async def get_conversation(
    conversation_id: uuid.UUID,
    graph: GraphDep,
) -> ConversationDetailResponse:
    """Return a conversation row, its persisted transcript (messages table),
    and its last 10 agent actions. Powers the admin Conversations drawer."""
    conv_id_str = str(conversation_id)

    async with AsyncSession(graph.engine) as session:
        conv_result = await session.execute(
            text(
                "SELECT conversation_id, citizen_id, channel, language_detected, "
                "       started_at, ended_at, total_tokens, total_cost_inr, outcome "
                "FROM conversations WHERE conversation_id = :cid"
            ),
            {"cid": conv_id_str},
        )
        conv_row = conv_result.mappings().first()
        if conv_row is None:
            raise HTTPException(status_code=404, detail="conversation not found")

        # Durably-persisted transcript, ordered by turn then role.
        msg_result = await session.execute(
            text(
                "SELECT turn_no, role, content_original, created_at "
                "FROM messages WHERE conversation_id = :cid "
                "ORDER BY turn_no ASC, "
                "  CASE role WHEN 'citizen' THEN 0 WHEN 'tool' THEN 1 ELSE 2 END, "
                "  created_at ASC"
            ),
            {"cid": conv_id_str},
        )
        turns = [
            TranscriptTurn(
                turn_no=int(m["turn_no"]),
                role=m["role"],
                content=m["content_original"] or "",
                created_at=m["created_at"],
            )
            for m in msg_result.mappings().all()
        ]

        actions_result = await session.execute(
            text(
                "SELECT action_id, tool_name, status, latency_ms, created_at "
                "FROM agent_actions "
                "WHERE conversation_id = :cid "
                "ORDER BY created_at DESC LIMIT 10"
            ),
            {"cid": conv_id_str},
        )
        action_rows = actions_result.mappings().all()

    recent_actions = [
        AgentActionSummary(
            action_id=r["action_id"],
            tool_name=r["tool_name"],
            status=r["status"],
            latency_ms=r["latency_ms"],
            created_at=r["created_at"],
        )
        for r in action_rows
    ]

    return ConversationDetailResponse(
        conversation_id=conv_row["conversation_id"],
        citizen_id=conv_row["citizen_id"],
        channel=conv_row["channel"],
        language_detected=conv_row["language_detected"],
        started_at=conv_row["started_at"],
        ended_at=conv_row["ended_at"],
        total_tokens=conv_row["total_tokens"],
        total_cost_inr=(
            str(conv_row["total_cost_inr"]) if conv_row["total_cost_inr"] is not None else None
        ),
        outcome=conv_row["outcome"],
        turns=turns,
        recent_actions=recent_actions,
    )


# ---------------------------------------------------------------------------
# GET /healthz/aggregate
# ---------------------------------------------------------------------------

import os as _os  # noqa: E402 — late import avoids circular at module level

_DOWNSTREAM_URLS: dict[str, str] = {
    "social_registry": _os.getenv("SOCIAL_REGISTRY_SERVICE_URL", "http://localhost:8001"),
    "scheme": _os.getenv("SCHEME_SERVICE_URL", "http://localhost:8002"),
    "grievance": _os.getenv("GRIEVANCE_SERVICE_URL", "http://localhost:8003"),
    "spar": _os.getenv("SPAR_SERVICE_URL", "http://localhost:8005"),
    "asr_tts": _os.getenv("ASR_TTS_SERVICE_URL", "http://localhost:8008"),
    "voice_gateway": _os.getenv("VOICE_GATEWAY_SERVICE_URL", "http://localhost:8009"),
    "auth": _os.getenv("AUTH_SERVICE_URL", "http://localhost:8010"),
}

# Module-level cache: (timestamp, payload_dict)
_AGG_HEALTH_CACHE: tuple[float, dict[str, str]] | None = None
_AGG_HEALTH_TTL: float = 5.0  # seconds


async def _probe_service(url: str, path: str = "/healthz") -> str:
    """Return 'ok', 'degraded', or 'down' for one downstream service."""
    try:
        async with httpx.AsyncClient(timeout=2.0) as client:
            resp = await client.get(f"{url}{path}")
            if resp.is_success:
                return "ok"
            if resp.status_code >= 500:
                return "degraded"
            # 4xx from healthz — treat as degraded (misconfigured, not down)
            return "degraded"
    except (httpx.ConnectError, httpx.TimeoutException):
        return "down"
    except Exception:
        return "down"


async def _probe_postgres(engine: Any) -> str:
    """Return 'ok' or 'down' for Postgres."""
    try:
        async with AsyncSession(engine) as s:
            await s.execute(text("SELECT 1"))
        return "ok"
    except Exception:
        return "down"


async def _probe_redis(redis: Any) -> str:
    """Return 'ok' or 'down' for Redis."""
    try:
        await redis.ping()
        return "ok"
    except Exception:
        return "down"


@router.get("/healthz/aggregate", include_in_schema=False)
async def healthz_aggregate(request: Request) -> JSONResponse:
    """Aggregate health check for all downstream services + redis + postgres.

    Response shape::

        {
          "orchestrator": "ok",
          "social_registry": "ok|degraded|down",
          "scheme": "ok|degraded|down",
          ...
          "redis": "ok|down",
          "postgres": "ok|down"
        }

    HTTP status:
        200  if all services are 'ok'
        207  if any service is 'degraded'
        503  if any service is 'down'

    Result is cached for 5 seconds to avoid hammering downstreams on every
    dashboard poll.
    """
    global _AGG_HEALTH_CACHE

    now = time.monotonic()
    if _AGG_HEALTH_CACHE is not None:
        cached_at, cached_payload = _AGG_HEALTH_CACHE
        if now - cached_at < _AGG_HEALTH_TTL:
            statuses = cached_payload
            return _build_agg_response(statuses)

    # Probe all services concurrently
    probe_tasks = {
        name: asyncio.create_task(_probe_service(url))
        for name, url in _DOWNSTREAM_URLS.items()
    }
    pg_task = asyncio.create_task(_probe_postgres(request.app.state.engine))
    redis_task = asyncio.create_task(_probe_redis(request.app.state.redis))

    results = await asyncio.gather(*probe_tasks.values(), return_exceptions=True)
    service_statuses: dict[str, str] = {}
    for name, result in zip(probe_tasks.keys(), results, strict=False):
        service_statuses[name] = result if isinstance(result, str) else "down"

    pg_status = await pg_task
    redis_status = await redis_task

    statuses = {
        "orchestrator": "ok",
        **service_statuses,
        "postgres": pg_status,
        "redis": redis_status,
    }

    _AGG_HEALTH_CACHE = (now, statuses)
    log.info("healthz.aggregate", **statuses)
    return _build_agg_response(statuses)


def _build_agg_response(statuses: dict[str, str]) -> JSONResponse:
    values = list(statuses.values())
    if "down" in values:
        http_status = 503
    elif "degraded" in values:
        http_status = 207
    else:
        http_status = 200
    return JSONResponse(content=statuses, status_code=http_status)

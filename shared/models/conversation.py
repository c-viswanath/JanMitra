"""Pydantic models for GROUP 5: AGENT / CONVERSATION.

Mirrors janmitra_schema.sql tables:
  - conversations
  - messages
  - agent_actions

All datetime fields are timezone-aware (UTC by convention).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Type aliases / enum literals (mirror the SQL CHECK constraints exactly)
# ---------------------------------------------------------------------------

ConversationChannel = Literal["voice", "whatsapp", "sms", "web"]
ConversationOutcome = Literal[
    "resolved",
    "grievance_filed",
    "callback_scheduled",
    "escalated_human",
    "abandoned",
]
MessageRole = Literal["citizen", "agent", "system", "tool"]
AgentActionStatus = Literal["success", "error", "timeout"]


# ---------------------------------------------------------------------------
# 5.1  conversations
# ---------------------------------------------------------------------------


class Conversation(BaseModel):
    """Read model for `conversations`."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    conversation_id: uuid.UUID
    citizen_id: uuid.UUID | None = None
    channel: ConversationChannel
    language_detected: str | None = None
    started_at: datetime
    ended_at: datetime | None = None
    duration_seconds: int | None = None
    outcome: ConversationOutcome | None = None
    csat_rating: int | None = Field(default=None, ge=1, le=5)
    recording_url: str | None = None
    total_tokens: int | None = None
    total_cost_inr: Decimal | None = Field(default=None, max_digits=8, decimal_places=4)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ConversationCreate(BaseModel):
    """Create model for `conversations`."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    conversation_id: uuid.UUID | None = None
    citizen_id: uuid.UUID | None = None
    channel: ConversationChannel
    language_detected: str | None = None
    started_at: datetime | None = None
    ended_at: datetime | None = None
    duration_seconds: int | None = None
    outcome: ConversationOutcome | None = None
    csat_rating: int | None = Field(default=None, ge=1, le=5)
    recording_url: str | None = None
    total_tokens: int | None = None
    total_cost_inr: Decimal | None = Field(default=None, max_digits=8, decimal_places=4)
    metadata: dict[str, Any] = Field(default_factory=dict)


# ---------------------------------------------------------------------------
# 5.2  messages
# ---------------------------------------------------------------------------


class Message(BaseModel):
    """Read model for `messages`."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    message_id: uuid.UUID
    conversation_id: uuid.UUID
    turn_no: int
    role: MessageRole
    content_original: str | None = None
    content_en: str | None = None
    audio_url: str | None = None
    asr_confidence: Decimal | None = Field(
        default=None, ge=0, le=1, max_digits=4, decimal_places=3
    )
    created_at: datetime


class MessageCreate(BaseModel):
    """Create model for `messages`."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    message_id: uuid.UUID | None = None
    conversation_id: uuid.UUID
    turn_no: int
    role: MessageRole
    content_original: str | None = None
    content_en: str | None = None
    audio_url: str | None = None
    asr_confidence: Decimal | None = Field(
        default=None, ge=0, le=1, max_digits=4, decimal_places=3
    )
    created_at: datetime | None = None


# ---------------------------------------------------------------------------
# 5.3  agent_actions
# ---------------------------------------------------------------------------


class AgentAction(BaseModel):
    """Read model for `agent_actions`."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    action_id: uuid.UUID
    conversation_id: uuid.UUID
    message_id: uuid.UUID | None = None
    agent_name: str
    tool_name: str
    tool_input: dict[str, Any]
    tool_output: dict[str, Any] | None = None
    reasoning_trace: str | None = None
    model_used: str | None = None
    latency_ms: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_inr: Decimal | None = Field(default=None, max_digits=8, decimal_places=4)
    status: AgentActionStatus | None = None
    error_message: str | None = None
    created_at: datetime


class AgentActionCreate(BaseModel):
    """Create model for `agent_actions`."""

    model_config = ConfigDict(
        from_attributes=True,
        populate_by_name=True,
        str_strip_whitespace=False,
    )

    action_id: uuid.UUID | None = None
    conversation_id: uuid.UUID
    message_id: uuid.UUID | None = None
    agent_name: str
    tool_name: str
    tool_input: dict[str, Any]
    tool_output: dict[str, Any] | None = None
    reasoning_trace: str | None = None
    model_used: str | None = None
    latency_ms: int | None = None
    tokens_in: int | None = None
    tokens_out: int | None = None
    cost_inr: Decimal | None = Field(default=None, max_digits=8, decimal_places=4)
    status: AgentActionStatus | None = None
    error_message: str | None = None
    created_at: datetime | None = None

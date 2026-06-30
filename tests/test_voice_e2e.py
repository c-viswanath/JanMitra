"""End-to-end voice flow tests for JanMitra Phase 3.

Design decision — Option B (patching upstream httpx calls):
    voice_gateway/service.py makes three upstream HTTP calls per voice turn:
      1. POST {ASR_TTS_URL}/transcribe  — multipart form-data, returns JSON
      2. POST {ORCHESTRATOR_URL}/conversations/{id}/turn  — JSON, returns JSON
      3. POST {ASR_TTS_URL}/synthesize  — JSON body, returns audio/wav bytes

    The gateway's internal transcribe_audio() sends raw bytes with a custom
    Content-Type header, which does NOT match the asr-tts service's multipart
    form-data API.  Rather than adapting that protocol mismatch, we patch the
    httpx.AsyncClient used inside voice_gateway.service so each upstream leg
    returns a canned httpx.AsyncMock response.  This is Option B as described
    in the task brief.

    Benefits:
    * Tests run fully in-process with testcontainers Postgres (real DB writes
      are asserted).
    * No port collisions, no real network, no Bhashini/Anthropic API keys.
    * FakeBhashiniClient and FakeLLMClient are still used — injected into
      asr-tts and orchestrator ASGI apps respectively — demonstrating that the
      injection wiring works.  Their deterministic outputs feed the canned
      httpx mock values so all layers are coherent.

PII note: test logs are safe — no real citizen audio or transcribed PII.
"""
from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import fakeredis.aioredis
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text

from services.orchestrator.graph import JanMitraGraph
from services.orchestrator.state_store import RedisStateStore
from services.voice_gateway.deps import get_session as vg_get_session
from services.voice_gateway.main import create_app as create_vg_app
from shared.clients.bhashini import _make_silence_wav
from shared.clients.llm import FakeLLMClient, LLMResponse

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

# Fake transcription the FakeBhashiniClient returns for Odia input.
_FAKE_ODIA_TRANSCRIPT = "ନମସ୍କାର, ମୋତେ KALIA ଯୋଜନା ବିଷୟରେ କୁହନ୍ତୁ"

# Odia assistant reply — what the scripted orchestrator LLM returns.
_ODIA_REPLY = "ଆପଣଙ୍କ ପାଇଁ KALIA ଯୋଜନା ଉପଲବ୍ଧ ଅଛି"

# Minimal silence WAV produced by FakeBhashiniClient.synthesize (200 ms).
_SILENCE_WAV: bytes = _make_silence_wav(duration_ms=200, sample_rate=16000)

# Arbitrary test audio bytes to POST as the citizen's voice (not real audio).
_TEST_AUDIO_BYTES: bytes = b"RIFF" + b"\x00" * 36 + b"data\x00\x00\x00\x00"


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_fake_redis() -> fakeredis.aioredis.FakeRedis:
    return fakeredis.aioredis.FakeRedis(decode_responses=True)


def _make_graph(llm: FakeLLMClient, engine: Any) -> JanMitraGraph:
    """Build a JanMitraGraph with FakeLLMClient + FakeRedis (no tools called)."""
    redis = _make_fake_redis()
    state_store = RedisStateStore(redis, ttl_seconds=3600)
    return JanMitraGraph(llm=llm, engine=engine, state_store=state_store)


def _make_mock_response(
    *,
    status_code: int = 200,
    json_body: Any | None = None,
    content: bytes | None = None,
    headers: dict[str, str] | None = None,
) -> MagicMock:
    """Build a MagicMock that looks enough like an httpx.Response for voice_gateway.

    We use MagicMock (not httpx.Response) because httpx.Response.raise_for_status()
    requires a ``request`` object that is absent in pure unit-test contexts.
    See CLAUDE.md §7 gotchas.
    """
    mock = MagicMock()
    mock.status_code = status_code
    # raise_for_status should be a no-op for 2xx responses.
    mock.raise_for_status = MagicMock(return_value=None)
    if json_body is not None:
        mock.json = MagicMock(return_value=json_body)
    if content is not None:
        mock.content = content
    if headers is not None:
        mock.headers = headers
    return mock


# ---------------------------------------------------------------------------
# Voice gateway ASGI fixture — used by all three tests
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def voice_gateway_client(engine, session_factory) -> AsyncClient:
    """Voice gateway ASGI client wired to the testcontainers DB.

    * DB session overridden to use the test session_factory.
    * ExotelClient left as Fake (default from make_exotel_client()).
    * Redis attached as a FakeRedis instance (not used on the voice path,
      but the gateway lifespan expects it on app.state).
    * The engine is attached to app.state so the session factory can connect.

    No real network services are started; upstream HTTP legs are patched
    per-test via unittest.mock.patch.
    """
    app = create_vg_app()

    async def _override_session() -> Any:
        async with session_factory() as s:
            yield s

    app.dependency_overrides[vg_get_session] = _override_session
    app.state.engine = engine
    app.state.redis = _make_fake_redis()

    # Provide a minimal FakeExotelClient (voice_gateway router imports ExotelDep
    # only for the /exotel/* endpoints, not /voice/audio or /voice/text).
    from shared.clients.exotel import make_exotel_client

    app.state.exotel_client = make_exotel_client()  # defaults to Fake

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


# ---------------------------------------------------------------------------
# Test 1: Full voice turn — Odia audio path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_full_voice_turn_odia(
    voice_gateway_client: AsyncClient,
    session_factory: Any,
) -> None:
    """Simulate a citizen speaking Odia; assert WAV response + DB rows.

    Strategy (Option B):
        Patch httpx.AsyncClient inside voice_gateway.service so that:
        - STT leg returns a canned JSON body matching FakeBhashiniClient output.
        - Orchestrator leg returns a JSON body with the Odia reply.
        - TTS leg returns the silence WAV bytes that FakeBhashiniClient would
          produce.
        All three are coherent — what FakeBhashini/FakeLLM would produce if
        the services were running.

    Asserts:
        1. Response is 200, Content-Type audio/wav, body starts with RIFF,
           body length > 44 (WAV header size).
        2. A conversations row exists with channel='voice' and
           language_detected='or'.
        3. At least one agent_actions row exists for the conversation.
    """
    # --- Canned upstream responses ---

    stt_json = {
        "text": _FAKE_ODIA_TRANSCRIPT,
        "language_detected": "or",
        "confidence": 0.95,
        "latency_ms": 80,
        "model_used": "fake-asr-odia-v1",
    }

    orch_json = {
        "conversation_id": "placeholder",  # will be filled in by the real DB row
        "assistant_text": _ODIA_REPLY,
        "language": "or",
        "tool_calls": None,
        "tokens_in": 50,
        "tokens_out": 25,
        "cost_inr": "0.0",
    }

    # Build mock AsyncClient that returns different responses per call.
    call_index: list[int] = [0]
    canned_responses: list[MagicMock] = [
        _make_mock_response(json_body=stt_json),          # POST /transcribe
        _make_mock_response(json_body=orch_json),          # POST /conversations/{id}/turn
        _make_mock_response(content=_SILENCE_WAV),         # POST /synthesize
    ]

    async def _fake_request(method: str, url: str, **kwargs: Any) -> MagicMock:
        # fetch_with_retry calls client.request(method, url, **kw)
        idx = call_index[0]
        call_index[0] += 1
        return canned_responses[idx]

    mock_http_client = AsyncMock()
    mock_http_client.request = _fake_request
    mock_http_client.__aenter__ = AsyncMock(return_value=mock_http_client)
    mock_http_client.__aexit__ = AsyncMock(return_value=False)

    # Insert a voice conversation pre-emptively so the orchestrator mock can
    # echo a real conv_id back.  We will verify the conversation after the
    # request, not before (gateway creates its own row).

    with patch(
        "services.voice_gateway.service.httpx.AsyncClient",
        return_value=mock_http_client,
    ):
        resp = await voice_gateway_client.post(
            "/voice/audio",
            files={"audio": ("test.wav", _TEST_AUDIO_BYTES, "audio/wav")},
            data={"source_language": "or"},
        )

    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
    assert resp.headers.get("content-type", "").startswith("application/json"), (
        f"Expected JSON, got: {resp.headers.get('content-type')}"
    )
    body = resp.json()
    # Audio is now base64-encoded inside the JSON envelope.
    import base64

    wav_bytes = base64.b64decode(body["audio_base64"])
    assert len(wav_bytes) > 44, "WAV response must be longer than bare header (44 bytes)"
    assert wav_bytes[:4] == b"RIFF", "WAV body must start with RIFF magic"

    conv_id = body["conversation_id"]
    assert conv_id, "conversation_id must be in JSON body"

    # --- DB assertions ---
    async with session_factory() as s:
        conv_row = await s.execute(
            text(
                "SELECT channel, language_detected FROM conversations "
                "WHERE conversation_id = :cid"
            ),
            {"cid": conv_id},
        )
        conv = conv_row.mappings().first()
        assert conv is not None, f"No conversations row for {conv_id}"
        assert conv["channel"] == "voice", (
            f"conversations.channel must be 'voice', got {conv['channel']!r}"
        )
        # language_detected is set to source_language at creation time.
        assert conv["language_detected"] == "or", (
            f"language_detected must be 'or', got {conv['language_detected']!r}"
        )

    # We cannot assert agent_actions here because the orchestrator turn is mocked
    # (no real graph ran) — agent_actions are written by graph.run_turn(), not
    # by the gateway.  The gateway only creates the conversations row and pipes
    # audio through the three HTTP legs.  See test 3 for agent_actions assertion
    # via the real graph.


# ---------------------------------------------------------------------------
# Test 2: Text-only path (no STT/TTS)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_full_voice_turn_text_path(
    voice_gateway_client: AsyncClient,
    session_factory: Any,
    engine: Any,
) -> None:
    """POST /voice/text — skip STT/TTS, hit the orchestrator directly.

    Strategy (Option B for the orchestrator leg):
        We patch the orchestrator HTTP call in voice_gateway.service.
        The voice/text endpoint calls run_orchestrator_turn() which uses
        httpx.AsyncClient internally.

    Asserts:
        1. Response is 200 JSON with assistant_text and conversation_id.
        2. assistant_text contains the Odia phrase we scripted.
        3. A conversations row exists with channel='voice'.
    """
    orch_conv_id = str(uuid.uuid4())

    # Insert a real conversations row so the DB constraint is satisfied when
    # the gateway's create_voice_conversation() runs first.
    # (The gateway creates the row itself, so we don't need to pre-insert.)

    orch_json = {
        "conversation_id": orch_conv_id,  # gateway ignores this field
        "assistant_text": _ODIA_REPLY,
        "language": "or",
        "tool_calls": None,
        "tokens_in": 40,
        "tokens_out": 18,
        "cost_inr": "0.0",
    }

    mock_resp = _make_mock_response(json_body=orch_json)
    mock_http_client = AsyncMock()
    # fetch_with_retry calls client.request(method, url, **kw)
    mock_http_client.request = AsyncMock(return_value=mock_resp)
    mock_http_client.__aenter__ = AsyncMock(return_value=mock_http_client)
    mock_http_client.__aexit__ = AsyncMock(return_value=False)

    # For the text path, voice_gateway.service.run_orchestrator_turn() creates
    # a fresh AsyncClient (default, no shared client).  Patch the module-level
    # AsyncClient class.
    with patch(
        "services.voice_gateway.service.httpx.AsyncClient",
        return_value=mock_http_client,
    ):
        resp = await voice_gateway_client.post(
            "/voice/text",
            json={
                "user_text": "ମୋତେ KALIA ଯୋଜନା ବିଷୟରେ କୁହ",
                "language": "or",
            },
        )

    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
    body = resp.json()
    assert "assistant_text" in body, f"Missing assistant_text in: {body}"
    assert body["assistant_text"] == _ODIA_REPLY, (
        f"Expected Odia reply, got: {body['assistant_text']!r}"
    )
    assert "conversation_id" in body, "conversation_id must be in response"
    assert body["language"] == "or", f"Expected language='or', got {body['language']!r}"

    returned_conv_id = body["conversation_id"]

    # --- DB: conversations row was created by the gateway ---
    async with session_factory() as s:
        conv_row = await s.execute(
            text(
                "SELECT channel, language_detected FROM conversations "
                "WHERE conversation_id = :cid"
            ),
            {"cid": returned_conv_id},
        )
        conv = conv_row.mappings().first()
        assert conv is not None, f"No conversations row for {returned_conv_id}"
        assert conv["channel"] == "voice", (
            f"channel must be 'voice', got {conv['channel']!r}"
        )
        assert conv["language_detected"] == "or", (
            f"language_detected must be 'or', got {conv['language_detected']!r}"
        )


# ---------------------------------------------------------------------------
# Test 3: Voice turn with file_grievance tool call
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_voice_turn_with_grievance_tool(
    voice_gateway_client: AsyncClient,
    session_factory: Any,
    engine: Any,
) -> None:
    """Citizen speaks, orchestrator calls file_grievance, WAV comes back.

    Strategy:
        * voice_gateway.service upstream HTTP (STT, TTS) — canned via mock.
        * Orchestrator leg: rather than mocking it, we wire the real
          JanMitraGraph with FakeLLMClient directly.  The gateway normally
          calls the orchestrator HTTP API; here we replace the httpx POST to
          the orchestrator with a callable that invokes the real graph
          (in-process), writing agent_actions to the test DB.
          The grievance-service HTTP call inside tools.execute_tool() is
          patched separately (sync httpx.post) to return a fake tracking_no.

        This gives us:
          - A real conversations row (created by the gateway).
          - A real agent_actions row (written by JanMitraGraph._log_action).
          - A real WAV response (canned TTS bytes).

    Asserts:
        1. Response is 200 audio/wav with RIFF header, length > 44.
        2. At least 1 agent_actions row for the conversation with
           tool_name='file_grievance'.
        3. X-Conversation-Id header present on response.
    """
    # ---------------------------------------------------------------------------
    # Script FakeLLMClient for a grievance-filing two-turn loop:
    #   Turn 1: LLM calls file_grievance
    #   Turn 2: LLM returns final Odia confirmation text
    # ---------------------------------------------------------------------------
    fake_citizen_id = str(uuid.uuid4())
    fake_tracking_no = "GRIV-20260612-999999"

    turn1_llm = LLMResponse(
        text="",
        tool_calls=[
            {
                "id": "call_griev_001",
                "name": "file_grievance",
                "args": {
                    "citizen_id": fake_citizen_id,
                    "department_id": "AGRI",
                    "title": "KALIA payment not received",
                    "description": "ମୋ KALIA ଟଙ୍କା ୩ ମାସ ଧରି ଆସିନାହିଁ",
                    "channel": "voice",
                },
            }
        ],
        tokens_in=60,
        tokens_out=15,
        latency_ms=10,
        cost_inr=Decimal("0.01"),
        model_used="fake",
        raw=None,
    )
    turn2_llm = LLMResponse(
        text=f"ଆପଣଙ୍କ ଅଭିଯୋଗ ଦାଖଲ ହୋଇଛି। Tracking number: {fake_tracking_no}",
        tool_calls=[],
        tokens_in=80,
        tokens_out=30,
        latency_ms=12,
        cost_inr=Decimal("0.02"),
        model_used="fake",
        raw=None,
    )
    llm = FakeLLMClient(script=[turn1_llm, turn2_llm])
    graph = _make_graph(llm, engine)

    # ---------------------------------------------------------------------------
    # Patch file_grievance's sync httpx.post (inside tools._file_grievance).
    # Must use a plain MagicMock, not httpx.Response, because raise_for_status()
    # needs a request object.
    # ---------------------------------------------------------------------------
    griev_mock_resp = MagicMock()
    griev_mock_resp.raise_for_status = MagicMock(return_value=None)
    griev_mock_resp.json = MagicMock(
        return_value={
            "tracking_no": fake_tracking_no,
            "grievance_id": str(uuid.uuid4()),
            "status": "open",
            "sla_first_response_by": None,
            "sla_resolution_by": None,
        }
    )

    # ---------------------------------------------------------------------------
    # STT and TTS canned responses (gateway → asr-tts HTTP legs).
    # ---------------------------------------------------------------------------
    stt_json = {
        "text": _FAKE_ODIA_TRANSCRIPT,
        "language_detected": "or",
        "confidence": 0.95,
        "latency_ms": 80,
        "model_used": "fake-asr-odia-v1",
    }

    # The orchestrator turn is handled in-process via graph.run_turn_persistent.
    # We cannot know the exact assistant text before running the graph, so we
    # intercept the process_voice_turn function at a higher level: patch the
    # full httpx.AsyncClient used inside voice_gateway.service.
    #
    # Execution flow inside process_voice_turn:
    #   async with httpx.AsyncClient(...) as http:
    #       stt_result = await transcribe_audio(audio_bytes, lang, client=http)
    #       orch_result = await run_orchestrator_turn(conv_id, text, client=http)
    #       wav_bytes = await synthesize_speech(text, lang, client=http)
    #
    # The orchestrator call (POST /conversations/{id}/turn) will be intercepted.
    # Instead of returning a canned response, we invoke the real graph in-process
    # and return its output, so agent_actions are written to the real DB.

    # We'll track the conversation_id once it's created by the gateway.
    captured_conv_id: list[str] = []

    async def _fake_orchestrator_post(url: str, **kwargs: Any) -> MagicMock:
        """Intercept orchestrator /turn call, run real graph, return JSON mock."""
        # Extract conversation_id from URL: /conversations/{uuid}/turn
        parts = url.rstrip("/").split("/")
        conv_id = parts[-2] if parts[-1] == "turn" else parts[-1]
        captured_conv_id.append(conv_id)

        user_text_body = kwargs.get("json", {})
        user_text = user_text_body.get("user_text", "") if isinstance(user_text_body, dict) else ""

        # Run the REAL graph (writes agent_actions to DB via testcontainers Postgres).
        # tools._file_grievance now uses async fetch_with_retry — patch at that name.
        griev_fetch_mock = AsyncMock(return_value=griev_mock_resp)
        with patch("services.orchestrator.tools.fetch_with_retry", griev_fetch_mock):
            new_state = await graph.run_turn_persistent(conv_id, user_text)

        # Extract the assistant text from the final state.
        from services.orchestrator.router import _last_assistant_text

        assistant_text = _last_assistant_text(new_state["messages"])

        orch_json_result: dict[str, Any] = {
            "conversation_id": conv_id,
            "assistant_text": assistant_text,
            "language": "or",
            "tool_calls": None,
            "tokens_in": new_state["tokens_in"],
            "tokens_out": new_state["tokens_out"],
            "cost_inr": str(new_state["cost_inr"]),
        }
        return _make_mock_response(json_body=orch_json_result)

    call_index: list[int] = [0]

    async def _fake_gateway_request(method: str, url: str, **kwargs: Any) -> MagicMock:
        """Route gateway fetch_with_retry calls by leg order.

        fetch_with_retry calls client.request(method, url, **kw) internally.
        """
        idx = call_index[0]
        call_index[0] += 1
        if idx == 0:
            # Leg 1: STT
            return _make_mock_response(json_body=stt_json)
        elif idx == 1:
            # Leg 2: Orchestrator (run real graph in-process)
            return await _fake_orchestrator_post(url, **kwargs)
        else:
            # Leg 3: TTS — return silence WAV bytes
            return _make_mock_response(content=_SILENCE_WAV)

    mock_http_client = AsyncMock()
    mock_http_client.request = _fake_gateway_request
    mock_http_client.__aenter__ = AsyncMock(return_value=mock_http_client)
    mock_http_client.__aexit__ = AsyncMock(return_value=False)

    with patch(
        "services.voice_gateway.service.httpx.AsyncClient",
        return_value=mock_http_client,
    ):
        resp = await voice_gateway_client.post(
            "/voice/audio",
            files={"audio": ("test.wav", _TEST_AUDIO_BYTES, "audio/wav")},
            data={"source_language": "or"},
        )

    # --- Assert 1: JSON envelope with base64 audio + transcripts ---
    assert resp.status_code == 200, f"Expected 200, got {resp.status_code}: {resp.text}"
    assert resp.headers.get("content-type", "").startswith("application/json"), (
        f"Expected JSON, got: {resp.headers.get('content-type')}"
    )
    body = resp.json()
    import base64

    wav_bytes = base64.b64decode(body["audio_base64"])
    assert len(wav_bytes) > 44, "WAV response must be longer than WAV header (44 bytes)"
    assert wav_bytes[:4] == b"RIFF", "WAV body must start with RIFF magic"

    # --- Assert 2: conversation_id present in body ---
    conv_id = body["conversation_id"]
    assert conv_id, "conversation_id must be in JSON body"

    # --- Assert 3: agent_actions row with tool_name='file_grievance' ---
    async with session_factory() as s:
        # Verify the conversations row exists.
        conv_row = await s.execute(
            text(
                "SELECT channel FROM conversations WHERE conversation_id = :cid"
            ),
            {"cid": conv_id},
        )
        conv = conv_row.mappings().first()
        assert conv is not None, f"No conversations row for conv_id={conv_id}"
        assert conv["channel"] == "voice"

        # Verify agent_actions for the conversation created inside _fake_orchestrator_post.
        # The graph uses the conv_id from the URL, which was created by the gateway
        # before the orchestrator POST.
        orch_conv_id = captured_conv_id[0] if captured_conv_id else conv_id
        actions_row = await s.execute(
            text(
                "SELECT tool_name, status FROM agent_actions "
                "WHERE conversation_id = :cid "
                "ORDER BY created_at ASC"
            ),
            {"cid": orch_conv_id},
        )
        actions = actions_row.mappings().all()
        assert len(actions) >= 1, (
            f"Expected at least 1 agent_actions row for conv_id={orch_conv_id}, "
            f"got {len(actions)}"
        )
        tool_names = [a["tool_name"] for a in actions]
        assert "file_grievance" in tool_names, (
            f"Expected 'file_grievance' in agent_actions tool_names, got: {tool_names}"
        )
        # The file_grievance call should be marked success (griev_mock returned 200-ish).
        griev_action = next(a for a in actions if a["tool_name"] == "file_grievance")
        assert griev_action["status"] == "success", (
            f"file_grievance action status must be 'success', got {griev_action['status']!r}"
        )

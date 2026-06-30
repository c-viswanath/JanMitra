"""Thin async client around the local Ollama HTTP API.

Used by the synthetic citizen generator to call an open-source LLM
(`qwen2.5:7b` by default) with JSON-mode responses. The client is
deliberately small: one chat call, one health check, one model-pull
helper. Anything more — streaming UI, embedding API, multi-model
routing — belongs in ``shared/clients/llm.py``.

Why a dedicated client (vs. ``shared/clients/llm.py``)?
    * The shared LLM client wraps Anthropic + Google with cost logging
      in INR. Ollama is local, free, and used only for one-off seed
      data generation. Mixing the two would conflate cost accounting.
    * The Ollama JSON-mode contract (``format: "json"``) is unique to
      Ollama and not relevant to the production providers.

Logging contract: this module NEVER logs the prompt body, the LLM
response, or any record fields. It only logs hashable metadata —
status codes, byte lengths, retry counts. Prompts may carry synthetic
PII-shaped strings (names, addresses) and per project rule we never
log decrypted-looking values.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import structlog

logger = structlog.get_logger(__name__)


class OllamaError(RuntimeError):
    """Raised when the Ollama server cannot be reached or returns garbage."""


class OllamaClient:
    """Async client for the local Ollama HTTP API.

    Parameters
    ----------
    base_url:
        Root URL of the Ollama daemon, e.g. ``http://localhost:11434``.
    model:
        Model tag to call, e.g. ``qwen2.5:7b``.
    timeout_s:
        HTTP timeout for chat calls. Pull/health calls reuse the same
        budget.
    """

    def __init__(
        self,
        base_url: str,
        model: str,
        timeout_s: float = 120.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout_s = timeout_s
        self._client = httpx.AsyncClient(timeout=timeout_s)

    # ------------------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------------------

    async def aclose(self) -> None:
        await self._client.aclose()

    async def __aenter__(self) -> OllamaClient:
        return self

    async def __aexit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: object) -> None:
        await self.aclose()

    # ------------------------------------------------------------------
    # Health / model management
    # ------------------------------------------------------------------

    async def health(self) -> bool:
        """Return True iff GET /api/tags responds 200."""
        try:
            resp = await self._client.get(f"{self.base_url}/api/tags")
            return resp.status_code == 200
        except httpx.HTTPError as e:
            logger.warning("ollama.health.failed", error_class=type(e).__name__)
            return False

    async def ensure_model(self) -> None:
        """Idempotently pull ``self.model`` if it's not already present.

        Calls ``GET /api/tags`` first. If the configured model tag is
        missing, streams ``POST /api/pull`` to completion. The pull
        endpoint emits NDJSON status lines; we drain them and surface
        an exception only on transport error or a terminal ``error``
        line.
        """
        resp = await self._client.get(f"{self.base_url}/api/tags")
        if resp.status_code != 200:
            raise OllamaError(
                f"ollama /api/tags returned {resp.status_code}"
            )
        tags_payload = resp.json() or {}
        present = {m.get("name") for m in tags_payload.get("models", [])}
        if self.model in present:
            logger.info("ollama.model.present", model=self.model)
            return

        logger.info("ollama.model.pull.start", model=self.model)
        async with self._client.stream(
            "POST",
            f"{self.base_url}/api/pull",
            json={"name": self.model, "stream": True},
            timeout=None,  # pulls can take many minutes
        ) as pull_resp:
            if pull_resp.status_code != 200:
                raise OllamaError(
                    f"ollama /api/pull returned {pull_resp.status_code}"
                )
            async for line in pull_resp.aiter_lines():
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    continue
                if "error" in event:
                    raise OllamaError(f"ollama pull error: {event['error']}")
        logger.info("ollama.model.pull.done", model=self.model)

    # ------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------

    async def generate_records(
        self,
        system: str,
        user: str,
        count: int,
        seed: int | None = None,
        json_schema: dict[str, Any] | None = None,
        max_retries: int = 5,
    ) -> list[dict[str, Any]]:
        """Call the model in JSON mode and return the parsed ``records`` list.

        Parameters
        ----------
        system, user:
            System and user prompts. The system prompt specifies the JSON
            contract; the user prompt enumerates the specs.
        count:
            Number of records expected. The function retries up to
            ``max_retries`` times if the model returns the wrong count,
            invalid JSON, or a non-list under ``records``.
        seed:
            Optional deterministic seed forwarded to Ollama. Seed
            behaviour varies per backend; we pass it on supported builds.
        json_schema:
            Optional JSON Schema. When provided, sent as Ollama's
            ``format`` field — Ollama >= 0.5 enforces this server-side
            (structured output). When None, falls back to ``"json"``
            mode (looser, prompt-only enforcement).
        max_retries:
            Default 5. Bumped from 3 because small models (gemma3:4b)
            occasionally drop records mid-batch.

        Returns
        -------
        list[dict]
            Parsed records. Schema validation against the full Pydantic
            write-model is still the caller's job — this method only
            enforces shape (list of dicts of length ``count``).
        """
        attempt_user = user
        last_error = ""
        for attempt in range(max_retries):
            # Tight sampling: low temperature, repeat penalty to break
            # the 4B model out of loops, num_ctx large enough for the
            # system prompt + a small batch + the example.
            options: dict[str, Any] = {
                "temperature": 0.2,
                "top_p": 0.9,
                "repeat_penalty": 1.15,
                "num_predict": 4096,
                "num_ctx": 4096,
            }
            if seed is not None:
                # Bias the seed per attempt so a retry doesn't replay
                # the same broken completion.
                options["seed"] = seed + attempt

            # Structured-output mode when schema given; else loose JSON mode.
            format_field: Any = json_schema if json_schema is not None else "json"

            body = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": attempt_user},
                ],
                "format": format_field,
                "stream": False,
                "options": options,
            }

            try:
                resp = await self._client.post(
                    f"{self.base_url}/api/chat",
                    json=body,
                )
            except httpx.HTTPError as e:
                last_error = f"transport error: {type(e).__name__}"
                logger.warning(
                    "ollama.chat.transport_error",
                    attempt=attempt,
                    error_class=type(e).__name__,
                )
                attempt_user = self._stricter(user, last_error)
                continue

            if resp.status_code != 200:
                last_error = f"http {resp.status_code}"
                logger.warning(
                    "ollama.chat.bad_status",
                    attempt=attempt,
                    status=resp.status_code,
                )
                attempt_user = self._stricter(user, last_error)
                continue

            payload = resp.json() or {}
            content = (payload.get("message") or {}).get("content") or ""
            try:
                parsed = json.loads(content)
            except json.JSONDecodeError as e:
                last_error = f"json decode: {e.msg}"
                logger.warning(
                    "ollama.chat.json_decode_failed",
                    attempt=attempt,
                    content_len=len(content),
                )
                attempt_user = self._stricter(user, last_error)
                continue

            records = parsed.get("records")
            if not isinstance(records, list):
                last_error = "missing or non-list 'records' key"
                logger.warning(
                    "ollama.chat.missing_records",
                    attempt=attempt,
                )
                attempt_user = self._stricter(user, last_error)
                continue

            if len(records) != count:
                last_error = (
                    f"expected {count} records, got {len(records)}"
                )
                logger.warning(
                    "ollama.chat.count_mismatch",
                    attempt=attempt,
                    expected=count,
                    got=len(records),
                )
                attempt_user = self._stricter(user, last_error)
                continue

            if not all(isinstance(r, dict) for r in records):
                last_error = "non-dict entry in 'records'"
                logger.warning("ollama.chat.non_dict_record", attempt=attempt)
                attempt_user = self._stricter(user, last_error)
                continue

            return records

        raise OllamaError(
            f"ollama generate_records exhausted retries: {last_error}"
        )

    @staticmethod
    def _stricter(original_user: str, error: str) -> str:
        """Append a stricter reminder to the user prompt for retry."""
        return (
            original_user
            + "\n\nSTRICT: your previous response had "
            + error
            + ". Output exact schema only."
        )


__all__ = ["OllamaClient", "OllamaError"]

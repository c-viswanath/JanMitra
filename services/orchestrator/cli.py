"""JanMitra orchestrator CLI demo harness.

Commands
--------
    make demo            # interactive conversation loop
    uv run python -m services.orchestrator.cli demo
    uv run python -m services.orchestrator.cli ask "KALIA sche eligible achi ki?"
"""
from __future__ import annotations

import asyncio
import os
from typing import Any

import typer
from dotenv import load_dotenv

# Load .env early so os.getenv() picks up JANMITRA_LOCAL_LLM etc.
# No-op if .env doesn't exist (e.g. production).
load_dotenv()

from shared.clients.db import get_settings, make_engine  # noqa: E402
from shared.clients.llm import LLMClient, make_llm_client  # noqa: E402
from shared.clients.redis_client import make_redis  # noqa: E402
from shared.observability.logging import configure_logging  # noqa: E402


def _make_llm() -> LLMClient:
    # Compare against "1" explicitly — `if os.getenv(...)` is truthy for "0" too.
    if os.getenv("JANMITRA_LOCAL_LLM", "").strip() == "1":
        from ._local_llm import LocalOllamaClient  # DEV ONLY
        return LocalOllamaClient()
    return make_llm_client()


from .graph import (  # noqa: E402
    AgentState,
    JanMitraGraph,
    create_conversation,
    end_conversation,
    initial_state,
)
from .state_store import RedisStateStore  # noqa: E402

app = typer.Typer(
    name="janmitra",
    help="JanMitra AI agent — Odisha government citizen services.",
    add_completion=False,
)


# ---------------------------------------------------------------------------
# Helper: extract final text from an Anthropic-format message dict
# ---------------------------------------------------------------------------
def _message_text(msg: dict[str, Any]) -> str:
    content = msg.get("content", "")
    if isinstance(content, str):
        return content
    # list of content blocks — join text parts
    return " ".join(
        b["text"] for b in content if isinstance(b, dict) and b.get("type") == "text"
    )


# ---------------------------------------------------------------------------
# Interactive demo loop
# ---------------------------------------------------------------------------
async def _run_demo(*, persistent: bool = False) -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, service="orchestrator")
    engine = make_engine()
    llm = _make_llm()

    store: RedisStateStore | None = None
    if persistent:
        redis = make_redis()
        store = RedisStateStore(redis)

    graph = JanMitraGraph(llm=llm, engine=engine, state_store=store)

    conv_id = await create_conversation(engine)
    state: AgentState = initial_state(conv_id)

    typer.echo("")
    typer.echo("=" * 60)
    typer.echo("  JanMitra — Odisha Citizen Services Agent")
    typer.echo(f"  Session: {conv_id[:8]}…   Type 'exit' to quit.")
    typer.echo("=" * 60)
    typer.echo("")
    typer.echo("  Available: scheme search, eligibility check, file grievance.")
    typer.echo("  Try: 'What schemes can a farmer apply for?'")
    typer.echo("       'I want to file a complaint about my ration card.'")
    typer.echo("")

    try:
        while True:
            try:
                user_input = typer.prompt("You")
            except (EOFError, KeyboardInterrupt):
                break

            if user_input.strip().lower() in {"exit", "quit", "bye", "ବିଦାୟ"}:
                break

            try:
                if persistent:
                    state = await graph.run_turn_persistent(conv_id, user_input)
                else:
                    state = await graph.run_turn(state, user_input)
            except Exception as exc:
                typer.echo(
                    f"\n[Error during turn: {type(exc).__name__}. "
                    "Please try again or type 'exit'.]\n",
                    err=True,
                )
                continue

            last = state["messages"][-1]
            text = _message_text(last)
            typer.echo(f"\nJanMitra: {text}\n")

    finally:
        await end_conversation(
            engine,
            conv_id,
            state["tokens_in"],
            state["tokens_out"],
            state["cost_inr"],
        )
        if store is not None:
            await store.delete(conv_id)
        await engine.dispose()
        total_toks = state["tokens_in"] + state["tokens_out"]
        typer.echo(
            f"\n[Session ended — tokens: {total_toks}, cost: ₹{state['cost_inr']}]"
        )


# ---------------------------------------------------------------------------
# One-shot ask
# ---------------------------------------------------------------------------
async def _run_ask(question: str) -> None:
    settings = get_settings()
    configure_logging(level=settings.log_level, service="orchestrator")
    engine = make_engine()
    llm = _make_llm()
    graph = JanMitraGraph(llm=llm, engine=engine)

    conv_id = await create_conversation(engine)
    state: AgentState = initial_state(conv_id)

    state = await graph.run_turn(state, question)

    last = state["messages"][-1]
    typer.echo(_message_text(last))

    await end_conversation(
        engine, conv_id, state["tokens_in"], state["tokens_out"], state["cost_inr"]
    )
    await engine.dispose()


# ---------------------------------------------------------------------------
# CLI commands
# ---------------------------------------------------------------------------

@app.command()
def demo(
    persistent: bool = typer.Option(
        False,
        "--persistent",
        help=(
            "Store conversation state in Redis between turns. "
            "Requires REDIS_URL to be set (or defaults to redis://localhost:6379)."
        ),
    ),
) -> None:
    """Run an interactive JanMitra conversation loop."""
    asyncio.run(_run_demo(persistent=persistent))


@app.command()
def ask(
    question: str = typer.Argument(..., help="Question to ask JanMitra (one-shot)"),
) -> None:
    """Ask JanMitra a single question and print the response."""
    asyncio.run(_run_ask(question))


def main() -> None:
    app()


if __name__ == "__main__":
    main()

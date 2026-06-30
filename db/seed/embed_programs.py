"""Compute multilingual embeddings for every program lacking one.

Uses ``intfloat/multilingual-e5-large`` (1024-dim, multilingual) to encode
each program row's English + Odia name and description as a single
``passage:`` input — the prefix the E5 family requires for the document
side of an asymmetric retrieval pair. Embeddings are normalised so cosine
similarity equals dot product, matching the pgvector ``vector_cosine_ops``
index on ``programs.embedding``.

Usage::

    python -m db.seed.embed_programs [--model intfloat/multilingual-e5-large] \\
        [--batch-size 16]

The script is idempotent: it only encodes rows where ``embedding IS NULL``.
"""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from typing import Any

import numpy as np
import typer
from rich import print as rprint
from rich.progress import (
    BarColumn,
    MofNCompleteColumn,
    Progress,
    TextColumn,
    TimeElapsedColumn,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from shared.clients.db import get_settings, make_engine

app = typer.Typer(add_completion=False, help="Embed programs into pgvector.")

# Local cache for the sentence-transformers model weights. Kept inside the
# repo so the demo box doesn't redownload ~2 GB on every fresh clone.
MODEL_CACHE_DIR = Path("./model-cache").resolve()


def _vector_literal(vec: np.ndarray) -> str:
    """Format a numpy float32 array as a pgvector text literal.

    pgvector accepts ``'[0.1,0.2,...]'`` on insert and casts to ``vector``.
    Using this avoids needing the pgvector asyncpg adapter registration.
    """

    # Use ``repr``-style floats truncated for compactness; vector(1024) of
    # full doubles is ~30 KB per row otherwise.
    return "[" + ",".join(f"{float(x):.6f}" for x in vec) + "]"


def _build_passage(row: dict[str, Any]) -> str:
    """E5 document-side input: ``"passage: " + concatenated fields``."""

    parts = [
        row.get("name_en"),
        row.get("description_en"),
        row.get("name_or"),
        row.get("description_or"),
    ]
    body = " ".join(p for p in parts if p)
    return f"passage: {body}"


async def _fetch_pending(conn: AsyncConnection) -> list[dict[str, Any]]:
    result = await conn.execute(
        text(
            """
            SELECT program_id::text AS program_id,
                   code,
                   name_en,
                   name_or,
                   description_en,
                   description_or
            FROM   programs
            WHERE  embedding IS NULL
            ORDER  BY code
            """
        )
    )
    return [dict(r) for r in result.mappings().all()]


async def _write_embedding(
    conn: AsyncConnection,
    program_id: str,
    vec_literal: str,
) -> None:
    await conn.execute(
        text(
            """
            UPDATE programs
            SET    embedding = CAST(:vec AS vector)
            WHERE  program_id = CAST(:pid AS uuid)
            """
        ),
        {"vec": vec_literal, "pid": program_id},
    )


async def _run(model_name: str, batch_size: int) -> None:
    # Configure HF cache before importing sentence_transformers so the
    # library picks it up on first model load.
    MODEL_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("HF_HOME", str(MODEL_CACHE_DIR))
    os.environ.setdefault("SENTENCE_TRANSFORMERS_HOME", str(MODEL_CACHE_DIR))

    # Imported lazily so `--help` doesn't pay the import cost.
    from sentence_transformers import SentenceTransformer

    rprint("[bold cyan]JanMitra program embedder[/bold cyan]")
    rprint(f"  model      = {model_name}")
    rprint(f"  batch_size = {batch_size}")
    rprint(f"  cache_dir  = {MODEL_CACHE_DIR}")

    settings = get_settings()
    engine = make_engine(settings.database_url)
    try:
        async with engine.connect() as conn:
            pending = await _fetch_pending(conn)

        if not pending:
            rprint("[green]No programs need embedding (all rows have vectors).[/green]")
            return

        rprint(f"  pending rows = {len(pending)}")

        rprint("  loading model...")
        model = SentenceTransformer(
            model_name,
            cache_folder=str(MODEL_CACHE_DIR),
        )

        with Progress(
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            MofNCompleteColumn(),
            TimeElapsedColumn(),
        ) as progress:
            task = progress.add_task("embedding programs", total=len(pending))

            for start in range(0, len(pending), batch_size):
                batch = pending[start : start + batch_size]
                passages = [_build_passage(row) for row in batch]

                vectors = model.encode(
                    passages,
                    normalize_embeddings=True,
                    convert_to_numpy=True,
                    show_progress_bar=False,
                )
                vectors = np.asarray(vectors, dtype=np.float32)

                if vectors.shape[1] != 1024:
                    raise RuntimeError(
                        f"Embedding model returned dim={vectors.shape[1]}, "
                        "expected 1024 for multilingual-e5-large."
                    )

                async with engine.begin() as conn:
                    for row, vec in zip(batch, vectors, strict=True):
                        await _write_embedding(
                            conn,
                            program_id=row["program_id"],
                            vec_literal=_vector_literal(vec),
                        )

                progress.update(task, advance=len(batch))

        rprint(f"[green]Embedded {len(pending)} program rows.[/green]")
    finally:
        await engine.dispose()


@app.command()
def main(
    model: str = typer.Option(
        "intfloat/multilingual-e5-large",
        "--model",
        help="sentence-transformers model id (must produce 1024-dim vectors).",
    ),
    batch_size: int = typer.Option(
        16,
        "--batch-size",
        min=1,
        help="Encoder batch size.",
    ),
) -> None:
    """Encode every program row whose ``embedding`` is NULL."""

    asyncio.run(_run(model_name=model, batch_size=batch_size))


if __name__ == "__main__":
    app()

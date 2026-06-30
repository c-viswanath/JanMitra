"""Dependency injection for orchestrator HTTP service."""
from __future__ import annotations

from typing import Annotated

from fastapi import Depends, Request

from .graph import JanMitraGraph
from .state_store import RedisStateStore


def get_graph(request: Request) -> JanMitraGraph:
    return request.app.state.graph  # type: ignore[no-any-return]


def get_state_store(request: Request) -> RedisStateStore:
    return request.app.state.state_store  # type: ignore[no-any-return]


GraphDep = Annotated[JanMitraGraph, Depends(get_graph)]
StoreDep = Annotated[RedisStateStore, Depends(get_state_store)]

"""Tests for scheme-service.

Happy path + failure modes for:
  - GET /schemes       (list)
  - GET /schemes/{code}  (get by code)
  - GET /schemes/search  (text search)
  - POST /schemes/{code}/eligibility  (JsonLogic evaluation)
"""

from __future__ import annotations

import httpx
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from services.scheme.deps import get_session
from services.scheme.main import create_app


@pytest_asyncio.fixture
async def scheme_client(engine, session_factory) -> httpx.AsyncClient:
    """ASGI test client that overrides the DB session dependency."""
    app = create_app()

    async def _override_session():
        async with session_factory() as s:
            yield s

    app.dependency_overrides[get_session] = _override_session
    app.state.engine = engine

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        yield client


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_list_schemes_returns_seeded_data(scheme_client: httpx.AsyncClient) -> None:
    """Migration seed has 6 programs; list must return them."""
    resp = await scheme_client.get("/schemes")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 6
    codes = {s["code"] for s in data}
    assert "SUBHADRA" in codes
    assert "KALIA" in codes
    assert "BSKY" in codes


@pytest.mark.asyncio
async def test_get_scheme_by_code(scheme_client: httpx.AsyncClient) -> None:
    """GET /schemes/SUBHADRA returns the Subhadra scheme details."""
    resp = await scheme_client.get("/schemes/SUBHADRA")
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == "SUBHADRA"
    assert body["department_id"] == "WCD"
    assert body["benefit_type"] == "cash"
    assert float(body["benefit_amount"]) == 50000.0


@pytest.mark.asyncio
async def test_search_schemes_odia_query(scheme_client: httpx.AsyncClient) -> None:
    """Search should work with both English and transliterated Odia terms."""
    resp = await scheme_client.get("/schemes/search", params={"q": "swasthya"})
    assert resp.status_code == 200
    results = resp.json()
    assert len(results) >= 1
    codes = [r["code"] for r in results]
    assert "BSKY" in codes


@pytest.mark.asyncio
async def test_check_eligibility_subhadra_pass(scheme_client: httpx.AsyncClient) -> None:
    """A female, age 30, income 100000 should pass all 4 Subhadra rules."""
    payload = {
        "citizen_profile": {
            "age": 30,
            "gender": "F",
            "household_income": 100000,
            "state": "Odisha",
        }
    }
    resp = await scheme_client.post("/schemes/SUBHADRA/eligibility", json=payload)
    assert resp.status_code == 200
    body = resp.json()
    assert body["all_passed"] is True


@pytest.mark.asyncio
async def test_check_eligibility_subhadra_fail_gender(scheme_client: httpx.AsyncClient) -> None:
    """A male citizen should fail Subhadra's gender_female rule."""
    payload = {
        "citizen_profile": {
            "age": 30,
            "gender": "M",
            "household_income": 100000,
            "state": "Odisha",
        }
    }
    resp = await scheme_client.post("/schemes/SUBHADRA/eligibility", json=payload)
    assert resp.status_code == 200
    body = resp.json()
    assert body["all_passed"] is False
    failed = [r["rule_name"] for r in body["results"] if not r["passed"]]
    assert "gender_female" in failed


# ---------------------------------------------------------------------------
# Failure modes
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_nonexistent_scheme_returns_404(scheme_client: httpx.AsyncClient) -> None:
    """Unknown scheme code must return 404."""
    resp = await scheme_client.get("/schemes/DOESNOTEXIST")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_eligibility_nonexistent_scheme_returns_404(scheme_client: httpx.AsyncClient) -> None:
    """POST /schemes/GHOST/eligibility must return 404."""
    resp = await scheme_client.post(
        "/schemes/GHOST/eligibility",
        json={"citizen_profile": {"age": 30}},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_search_empty_query_returns_400_or_empty(scheme_client: httpx.AsyncClient) -> None:
    """Empty search query should either 400 or return empty list, never 500."""
    resp = await scheme_client.get("/schemes/search", params={"q": ""})
    assert resp.status_code in (200, 400, 422)
    if resp.status_code == 200:
        assert isinstance(resp.json(), list)

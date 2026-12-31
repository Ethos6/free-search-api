"""Per-engine pacing and the blocked-cooldown floor."""

import time

import pytest

from freesearch.core import EngineHealth
from freesearch.engines import base as engine_base
from freesearch.engines import build_engines
from freesearch.engines.base import Engine, RequestSpec
from freesearch.http import Response
from freesearch.models import SearchRequest

REQ = SearchRequest(q="fastapi tutorial")


class Paced(Engine):
    name = "paced"
    min_interval = 0.2

    def __init__(self) -> None:
        self.calls: list[float] = []

    def build(self, req):
        return RequestSpec(url="https://example.test/search")

    def parse(self, text, req):
        self.calls.append(time.monotonic())
        return []


class FakeClient:
    async def request(self, *args, **kwargs):
        return Response(status=200, text="<html><body></body></html>", url="https://x/", headers={})


@pytest.fixture(autouse=True)
def clear_last_call():
    engine_base._LAST_CALL.clear()
    yield
    engine_base._LAST_CALL.clear()


async def test_min_interval_spaces_two_calls():
    eng = Paced()
    client = FakeClient()
    await eng.search(client, REQ)
    await eng.search(client, REQ)
    assert eng.calls[1] - eng.calls[0] >= 0.2


async def test_no_interval_does_not_wait():
    class Instant(Paced):
        min_interval = 0.0

    eng = Instant()
    client = FakeClient()
    await eng.search(client, REQ)
    await eng.search(client, REQ)
    assert eng.calls[1] - eng.calls[0] < 0.2


def test_brave_is_paced_and_has_a_cooldown_floor():
    brave = build_engines()["brave"]
    assert brave.min_interval >= 5.0
    assert brave.block_cooldown >= 90.0


def test_brave_block_page_marker():
    brave = build_engines()["brave"]
    body = "Your request has been flagged as being suspicious and Brave Search decided to schedule a captcha for you."
    with pytest.raises(Exception) as exc:
        brave.check(Response(status=200, text=body, url="https://search.brave.com/", headers={}))
    assert "block" in str(exc.value).lower() or "captcha" in str(exc.value).lower()


def test_block_cooldown_is_a_floor_not_a_ceiling():
    health = EngineHealth(block_cooldown=90.0)
    health.fail("blocked: HTTP 429", blocked=True)
    first = health.cooldown_until - time.monotonic()
    assert 89 <= first <= 91
    health.fail("blocked: HTTP 429", blocked=True)
    assert health.cooldown_until - time.monotonic() >= 90


def test_engine_without_floor_keeps_exponential_backoff():
    health = EngineHealth()
    health.fail("blocked: HTTP 429", blocked=True)
    assert 59 <= health.cooldown_until - time.monotonic() <= 61

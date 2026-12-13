"""No network calls or real credentials in rotation tests."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from google.genai.errors import ClientError
from langchain_google_genai.chat_models import GoogleRateLimitError

from scout import jobs, models
from scout.gemini import GeminiExhausted, GeminiPool, quota_delay
from scout.schema import SearchPlan

PLAN = SearchPlan(title_variants=["Data Analyst"], country="in", location="Bangalore")


def test_key_list_is_ordered_deduplicated_and_sticky(monkeypatch):
    clients = [Mock() for _ in range(5)]
    for client in clients[:-1]:
        client.with_structured_output.return_value.invoke.side_effect = (
            GoogleRateLimitError("sensitive provider details")
        )
    clients[-1].with_structured_output.return_value.invoke.return_value = PLAN
    factory = Mock(side_effect=clients)
    monkeypatch.setattr(models, "init_chat_model", factory)
    monkeypatch.setenv("SCOUT_MODEL", "google_genai:test")
    monkeypatch.setenv("SCOUT_FALLBACK_MODEL", "")
    monkeypatch.setenv("ADZUNA_APP_ID", "demo")
    monkeypatch.setenv("ADZUNA_APP_KEY", "demo")
    monkeypatch.setenv("GOOGLE_API_KEY", "first,second, first, ,third,fourth,fifth,")
    providers = models.live_models()
    assert [call.kwargs["api_key"] for call in factory.call_args_list] == [
        "first",
        "second",
        "third",
        "fourth",
        "fifth",
    ]
    warnings = []
    for _ in range(2):
        assert (
            models.structured(providers, SearchPlan, "plan", "data", warnings) == PLAN
        )
    assert [m.with_structured_output.call_count for m in clients] == [1, 1, 1, 1, 2]
    assert len(warnings) == 1
    assert "sensitive" not in str(warnings) and "first" not in str(warnings)


def test_wrapped_google_retry_hints():
    response = httpx.Response(429, headers={"retry-after": "12"})
    original = ClientError(
        429,
        {
            "error": {
                "status": "RESOURCE_EXHAUSTED",
                "details": [
                    {
                        "@type": "type.googleapis.com/google.rpc.RetryInfo",
                        "retryDelay": "29.5s",
                    }
                ],
            }
        },
        response=response,
    )
    error = GoogleRateLimitError("wrapped")
    error.__cause__ = original
    assert quota_delay(error) == 29.5
    assert (
        quota_delay(
            httpx.HTTPStatusError(
                "quota",
                request=httpx.Request("POST", "https://example.invalid"),
                response=response,
            )
        )
        == 12
    )
    assert quota_delay(GoogleRateLimitError("no hint")) == 60


def test_all_keys_exhausted_uses_fallback_then_recovers():
    now = 100
    limited, fallback = Mock(), Mock()
    limited.with_structured_output.return_value.invoke.side_effect = [
        GoogleRateLimitError("wait"),
        PLAN,
    ]
    fallback.with_structured_output.return_value.invoke.return_value = PLAN
    pool = GeminiPool([limited], clock=lambda: now)
    for now in (100, 159, 160):
        notes = []
        assert (
            models.structured([pool, fallback], SearchPlan, "plan", "data", notes)
            == PLAN
        )
        assert any("All Gemini keys" in note for note in notes) == (now < 160)
    assert limited.with_structured_output.call_count == 2
    assert fallback.with_structured_output.call_count == 2


def test_tool_selection_rebinds_without_refetching(monkeypatch):
    first, second = Mock(), Mock()
    first.bind_tools.return_value.invoke.side_effect = GoogleRateLimitError("wait")
    second.bind_tools.return_value.invoke.return_value = SimpleNamespace(
        tool_calls=[
            {
                "name": "search_jobs",
                "args": dict(
                    title="Data Analyst", location="Bangalore", country="in", page=3
                ),
            }
        ]
    )
    fetch = Mock(return_value=[])
    monkeypatch.setattr(jobs, "adzuna", fetch)
    state = dict(
        search_plan=PLAN,
        seniority=None,
        work_mode="any",
        search_history=[],
        deduped_postings=[],
    )
    pool = GeminiPool([first, second])
    _, calls = jobs.fetch_live(state, [pool], [])
    assert calls[0]["page"] == 3 and fetch.call_count == 1
    assert first.bind_tools.call_args == second.bind_tools.call_args
    assert (
        first.bind_tools.return_value.invoke.call_args
        == second.bind_tools.return_value.invoke.call_args
    )


@pytest.mark.parametrize(
    "exc",
    [
        ValueError("bad schema"),
        ClientError(403, {"error": {"status": "PERMISSION_DENIED"}}),
    ],
)
def test_unrelated_errors_do_not_rotate(exc):
    pool = GeminiPool(["a", "b"])
    with pytest.raises(type(exc)):
        pool.invoke(Mock(side_effect=exc), [])
    assert pool.invoke(str, []) == "a"


def test_simultaneous_limits_advance_only_once():
    pool = GeminiPool(["a", "b", "c"])
    barrier = Barrier(4, timeout=5)

    def request(key):
        if key == "a":
            barrier.wait()
            raise GoogleRateLimitError("quota")
        return key

    with ThreadPoolExecutor(max_workers=4) as workers:
        assert (
            list(workers.map(lambda _: pool.invoke(request, []), range(4))) == ["b"] * 4
        )
    assert pool.invoke(str, []) == "b"


def test_exhaustion_is_bounded_and_never_leaks_the_provider_error():
    pool = GeminiPool(["a", "b", "c"])
    request = Mock(side_effect=GoogleRateLimitError("private-value"))
    warnings = []
    with pytest.raises(GeminiExhausted):
        pool.invoke(request, warnings)
    assert request.call_count == 3
    assert "private-value" not in str(warnings)
    with pytest.raises(GeminiExhausted):
        pool.invoke(request, warnings)
    assert request.call_count == 3

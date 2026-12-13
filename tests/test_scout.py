from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import pytest
from fastapi.testclient import TestClient
from langchain_core.tools import BaseTool

from scout import api, jobs
from scout.analysis import analyze, merge, pay
from scout.brief import confidence
from scout.graph import Scout
from scout.models import structured
from scout.schema import MarketBrief, Posting, Request, Resume, SearchPlan


def demo(text="Data Analyst, Bangalore", approve=False, **kwargs):
    return Request(
        raw_request=text, mode="demo", enable_plan_approval=approve, **kwargs
    )


def posting(i=0, **kwargs):
    base = dict(
        id=str(i),
        title="Data Analyst",
        company=f"Co {i}",
        location="Bangalore",
        currency="USD",
        url=f"https://jobs.test/{i}",
        age_days=i % 30,
        description="Postgres PostgreSQL Postgres JS JavaScript K8s Kubernetes",
    )
    return Posting(**(base | kwargs))


def test_clear_path():
    result = Scout().start(demo("Senior Data Analyst in Bangalore, remote, USD"))
    assert result["status"] == "completed"
    s = result["state"]
    assert (s["work_mode"], s["seniority"], s["currency"]) == (
        "remote",
        "senior",
        "USD",
    )
    assert not s["clarifying_questions"] and not s["retry_count"]
    assert len(s["deduped_postings"]) == 124
    assert s["merged_analysis"].disclosure_pct == 75
    assert isinstance(s["brief"], MarketBrief)


def test_approval_and_resume():
    provider = Mock(side_effect=jobs.demo_rows)
    agent = Scout(demo_provider=provider)
    result = agent.start(demo("Engineer, Texas", True))
    key = result["thread_id"]
    assert set(result["interrupt_payload"]["questions"]) == {"role", "location"}
    assert not provider.called
    result = agent.resume(key, Resume(answers={"role": "Civil", "location": "Dallas"}))
    edited = result["interrupt_payload"]["plan"]
    assert edited["title_variants"][0] == "Civil Engineer"
    assert not provider.called
    edited.update(
        target_postings=65,
        location="Austin",
        date_range_days=45,
        title_variants=["Site Engineer"],
    )
    result = agent.resume(key, Resume(plan=edited))
    assert result["thread_id"] == key
    assert result["state"]["plan_approved"]
    pauses = [t["node"] for t in result["node_trace"] if t["status"] == "interrupted"]
    assert pauses == ["clarify_request", "approve_plan"]
    assert provider.call_count == 1
    assert agent.get(key)["state"]["search_history"][0]["plan"] == edited
    assert "Dallas" in result["state"]["brief_markdown"]
    with pytest.raises(ValueError):
        agent.resume(key, Resume(plan=edited))


@pytest.mark.parametrize("text", ["Engineer, Texas", "?", "I need someone"])
def test_vague(text):
    agent = Scout()
    result = agent.start(demo(text))
    answers = {k: "not sure" for k in result["interrupt_payload"]["questions"]}
    result = agent.resume(result["thread_id"], Resume(answers=answers))
    assert result["status"] == "completed"
    assert "Assumed" in result["state"]["brief_markdown"]


@pytest.mark.parametrize("size", [0, 3])
def test_low_volume(size):
    engine = Scout(demo_provider=lambda s: ([posting(i) for i in range(size)], []))
    state = engine.start(demo())["state"]
    assert state["retry_count"] == 2
    assert [h["plan"]["date_range_days"] for h in state["search_history"]] == [
        30,
        60,
        90,
    ]
    assert state["merged_analysis"].count == size
    assert all(item.confidence == "Low" for item in state["brief"].insights)
    assert "Low volume" in state["brief_markdown"]
    assert not state["merged_analysis"].percentiles


def test_fan_out_and_global_statistics():
    rows = [posting(i, low=50000 + i * 100, currency="INR") for i in range(240)]
    result = Scout(demo_provider=lambda s: (rows, [])).start(demo())
    s = result["state"]
    assert [x["node"] for x in result["node_trace"]].count("analyze_batch") == 5
    assert len(s["batch_analyses"]) == 5
    m = s["merged_analysis"]
    assert m.skills == {"JavaScript": 240, "PostgreSQL": 240, "Kubernetes": 240}
    assert m.count == sum(m.recency.values()) == 240
    assert [m.percentiles[k] for k in ("p25", "p50", "p75")] == [55975, 61950, 67925]
    assert m.disclosure_pct == 100


def test_pay():
    rows = [
        posting(0, low=20, high=30, period="hourly"),
        posting(1, low=4000, period="monthly"),
        posting(2, low=60000),
        posting(3, low=200, period="daily"),
        posting(4, low=80000, salary_predicted=True),
        posting(5, description="Salary negotiable"),
        posting(6, description="Salary $50k–$70k per year"),
        posting(7, currency="GBP", low=15000),
        posting(8, low=200, period="fortnight"),
    ]
    batch = analyze(0, rows, "USD", [], {})
    assert [r.annual for r in batch.records] == [
        52000,
        48000,
        60000,
        52000,
        None,
        None,
        60000,
        None,
        None,
    ]
    m = merge([batch], "USD")
    assert (
        m.disclosed == 7 and m.paid == 5 and m.disclosure_pct == pytest.approx(700 / 9)
    )
    assert pay(rows[7], None, "USD", {"GBP": 0.75, "USD": 1}) == (True, 20000)


def test_dedupe_and_relevance():
    rows = [
        posting(),
        posting(1, url="http://jobs.test/0/?utm_source=a#x"),
        posting(2, company="CO  0"),
        posting(3, title="Chef"),
        posting(4),
    ]
    assert jobs.unique(rows, ["Data Analyst"]) == [rows[0], rows[4]]


@pytest.mark.parametrize("code", [429, 503, "timeout", 403])
def test_api_errors(code, monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "test")
    monkeypatch.setenv("ADZUNA_APP_KEY", "sensitive")
    plan = SearchPlan(
        title_variants=["Data Analyst"], country="in", location="Bangalore"
    )
    q = jobs.Query(title="Data Analyst", country="in", location="Bangalore", page=1)
    get = Mock()
    if code == "timeout":
        get.side_effect = httpx.ReadTimeout("sensitive")
    else:
        get.return_value = httpx.Response(
            code, request=httpx.Request("GET", "https://jobs.test")
        )
    warnings = []
    assert jobs.adzuna(q, plan, warnings, get=get, sleep=lambda _: None) == []
    assert get.call_count == (1 if code == 403 else 3)
    assert warnings and "sensitive" not in str(warnings)


def test_structured_retry():
    bad, good = Mock(), Mock()
    bad.with_structured_output.return_value.invoke.return_value = {}
    good.with_structured_output.return_value.invoke.return_value = dict(
        title_variants=["Analyst"], location="Austin", country="us"
    )
    warnings = []
    assert (
        structured([bad, good], SearchPlan, "task", "input", warnings).location
        == "Austin"
    )
    assert len(warnings) == 2 and bad.with_structured_output.call_count == 2


def test_model_tool_loop(monkeypatch):
    model = Mock()
    model.with_structured_output.return_value.invoke.side_effect = ValueError("invalid")
    model.bind_tools.return_value.invoke.return_value = SimpleNamespace(
        tool_calls=[
            {
                "name": "search_jobs",
                "args": dict(
                    title="Data Analyst", country="in", location="Bangalore", page=2
                ),
            }
        ]
    )
    fake = Mock(return_value=([posting(i, currency="INR") for i in range(100)]))
    monkeypatch.setattr(jobs, "adzuna", fake)
    s = Scout(model_factory=lambda: [model]).start(
        Request(raw_request="Data Analyst, Bangalore", enable_plan_approval=False)
    )["state"]
    assert isinstance(model.bind_tools.call_args.args[0][0], BaseTool)
    assert fake.call_args.args[0].page == 2
    assert s["merged_analysis"].count == 100 and s["api_warnings"]
    assert model.with_structured_output.call_args.args[0] is MarketBrief


def test_http_and_store(monkeypatch):
    monkeypatch.setattr(api, "engine", Scout())
    monkeypatch.delenv("ADZUNA_APP_ID", raising=False)
    c = TestClient(api.app)
    assert (
        c.post("/api/runs", json={"raw_request": "Data Analyst, Bangalore"}).status_code
        == 503
    )
    assert len(c.get("/api/samples").json()) == 2
    assert c.get("/api/runs/missing").status_code == 404
    assert c.put("/api/preferences/local", json={"currency": "GBP"}).status_code == 200
    assert c.get("/api/preferences/local").json()["currency"] == "GBP"
    ids = set()
    for _ in range(2):
        r = c.post("/api/runs", json=demo(approve=True).model_dump()).json()
        ids.add(r["thread_id"])
        assert r["state"]["currency"] == "GBP"
        path = "/api/runs/" + r["thread_id"]
        assert c.post(path + "/resume", json={"answers": {}}).status_code == 409
        assert (
            c.post(
                path + "/resume", json={"plan": r["interrupt_payload"]["plan"]}
            ).status_code
            == 200
        )
        assert c.get(path).json()["state"]["merged_analysis"]["currency"] == "GBP"
    assert len(ids) == 2


@pytest.mark.parametrize(
    "count,ratio,tag",
    [
        (50, 0.6, "High"),
        (49, 0.6, "Medium"),
        (15, 0.3, "Medium"),
        (14, 1, "Low"),
        (100, 0.29, "Low"),
    ],
)
def test_confidence(count, ratio, tag):
    assert confidence(count, ratio) == tag


def test_source_and_unusable_salaries():
    row = {
        "id": "123",
        "title": "Data Analyst",
        "salary_is_predicted": "1",
        "salary_min": 90000,
        "salary_max": "unknown",
        "description": "Salary negotiable",
        "created": "unknown",
    }
    p = jobs.parse_ad(row, "us")
    assert p.age_days is None and pay(p, None, "USD", {}) == (False, None)
    p = jobs.parse_ad(row | {"description": "Salary $30–$40/hour"}, "us")
    assert pay(p, None, "USD", {}) == (True, 72800)
    p = jobs.parse_ad(row | {"salary_is_predicted": 0}, "us")
    assert pay(p, None, "USD", {}) == (True, 90000)


def test_live_degradation_no_fixture(monkeypatch):
    model = Mock()
    model.with_structured_output.return_value.invoke.side_effect = ValueError()
    model.bind_tools.return_value.invoke.side_effect = ValueError()

    def exhausted(query, plan, warnings, filters):
        warnings.append("Adzuna HTTP 429 on attempt 3.")
        return []

    monkeypatch.setattr(jobs, "adzuna", exhausted)
    s = Scout(model_factory=lambda: [model]).start(
        Request(raw_request="Data Analyst, Bangalore", enable_plan_approval=False)
    )["state"]
    assert s["merged_analysis"].count == 0 and s["retry_count"] == 2
    assert "429" in s["brief_markdown"] and "Synthetic" not in s["brief_markdown"]


def test_checkpoints_and_validation():
    agent = Scout()
    r = agent.start(demo(approve=True))
    key = r["thread_id"]
    assert agent.progress(key)["next"] == ("approve_plan",)
    assert r["node_trace"] == agent.get(key)["node_trace"]
    c = TestClient(api.app)
    assert (
        c.post("/api/runs", json={"raw_request": " ", "mode": "demo"}).status_code
        == 422
    )
    assert (
        c.post(
            "/api/runs", json={"raw_request": "Data Analyst", "batch_size": 51}
        ).status_code
        == 422
    )
    assert c.get("/docs").status_code == 200
    assert "/api/runs" in c.get("/openapi.json").json()["paths"]


def test_evidence_reconciles():
    import json
    from pathlib import Path

    for run in Path("samples").glob("0*"):
        trace = json.loads((run / "trace.json").read_text())
        assert len(trace["evidence"]) == trace["metrics"]["count"]
        assert (
            sum(row["disclosed"] for row in trace["evidence"])
            == trace["metrics"]["disclosed"]
        )
        pauses = [t for t in trace["node_trace"] if t["status"] == "interrupted"]
        assert len(pauses) == (0 if run.name.startswith("01") else 2)

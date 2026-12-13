"""Regression coverage for market routing and evidence-backed recommendations."""

from unittest.mock import Mock

import pytest

from scout import analysis, jobs, planning
from scout.brief import hiring_outlook
from scout.graph import Scout
from scout.schema import Intake, Posting, Request, Resume, SearchPlan


def posting(i=0, **kwargs):
    return Posting(
        **(
            dict(
                id=str(i),
                title="Data Analyst",
                location="Bangalore",
                company=f"Co {i}",
                description="",
                url="",
                age_days=10,
                currency="INR",
            )
            | kwargs
        )
    )


def demo(text="Data Analyst, Bangalore", approval=False):
    return Request(raw_request=text, mode="demo", enable_plan_approval=approval)


@pytest.mark.parametrize(
    ("text", "annual"),
    [
        ("₹8.5–12.5LPA", 1050000),
        ("5 years in SQL. CTC: 10 - 15 lakhs", 1250000),
        ("₹12,00,000 to ₹18,00,000 p.a.", 1500000),
        ("INR 7.5 to 9 Lacs per annum", 825000),
        ("10LPA - 14 LPA", 1200000),
        ("Rs. 1,25,000/- per month", 1500000),
        ("Salary: Rs 40K–60K p.m.", 600000),
        ("CTC ₹12,00,000", 1200000),
        ("Monthly salary: ₹50,000", 600000),
        ("1.25 Cr per annum", 12500000),
        ("₹1.5 lakh/month", 1800000),
        ("₹1 lakh bonus. 15 LPA", 1500000),
        ("Salary ₹20,000", None),
        ("20 LPA to 10 LPA", None),
        ("₹0–12 LPA", None),
        ("INR 10 LPA per month", None),
        ("₹100–$200 per hour", None),
        ("USD 40 per hour", None),
    ],
)
def test_indian_compensation(text, annual):
    row = posting(low=99999, salary_predicted=True, description=text)
    assert analysis.pay(row, None, "INR", {}) == (True, annual)


@pytest.mark.parametrize(
    "text",
    [
        "5 years of experience. Salary negotiable",
        "Salary: 2 years of experience",
        "42 hours per week",
        "1 lakh users",
        "Bonus: ₹50,000 per year",
        "₹1000 monthly allowance",
        "Competitive salary",
        "3–5 yrs. 20% bonus",
    ],
)
def test_exclude_non_pay(text):
    assert analysis.pay(posting(description=text), "15 LPA", "INR", {}) == (False, None)


def test_partial_quote_and_conversion():
    ad = posting(description="₹10–14 LPA")
    assert analysis.pay(ad, "14 LPA", "USD", {"INR": 80, "USD": 1}) == (True, 15000)
    ad = posting(title="Data Analyst | 8 LPA")
    assert analysis.pay(ad, None, "INR", {}) == (True, 800000)


@pytest.mark.parametrize(
    "text,fields",
    [
        ("Senior Engineer in Karnataka", {"role", "location"}),
        ("We are hiring a developer in Texas, USA", {"role", "location"}),
        ("Data Analyst, India", {"location"}),
        ("Data Analyst in Singapore", {"location"}),
        ("Data Analyst, Dubai, UAE", {"location"}),
        ("Software Engineer in Tokyo, Japan", {"location"}),
        ("Data Analyst, Paris, France", set()),
        ("Bangalore", {"role"}),
        ("Data Analyst, Austin, Dallas", {"location"}),
        ("Sales Manager or Account Executive, London", {"role"}),
        ("Remote Software Engineer", {"location"}),
    ],
)
def test_clarity(text, fields):
    result = Scout().start(demo(text, True))
    assert set(result["state"]["clarifying_questions"]) == fields


def test_unsupported_then_corrected():
    provider = Mock(side_effect=jobs.demo_rows)
    agent = Scout(demo_provider=provider)
    paused = agent.start(demo("Data Analyst, Singapore"))
    assert paused["state"]["country"] is None
    key = paused["thread_id"]
    for answer in ("Dubai", "not sure", "whole region", "Berlin, Tokyo"):
        with pytest.raises(ValueError, match="supported"):
            agent.resume(key, Resume(answers={"location": answer}))
        assert not provider.called
    s = agent.resume(key, Resume(answers={"location": "Reading, UK"}))["state"]
    assert (s["country"], s["currency"]) == ("gb", "GBP")
    assert s["search_plan"].location == "Reading, UK"


def test_invented_model_location(monkeypatch):
    parsed = Intake(
        role="Data Analyst",
        location="Austin",
        country="us",
        seniority=None,
        work_mode=None,
        currency=None,
    )
    monkeypatch.setattr(planning, "structured", lambda *args: parsed)
    r = Scout(model_factory=lambda: [Mock()]).start(
        Request(raw_request="Data Analyst, Singapore")
    )
    assert r["interrupt_payload"]["kind"] == "clarify"
    assert r["state"]["country"] is None


@pytest.mark.parametrize(
    "request_text,currency",
    [("Data Analyst, Bangalore", "GBP"), ("Data Analyst, Bangalore, USD", "USD")],
)
def test_edited_market(request_text, currency):
    agent = Scout()
    result = agent.start(demo(request_text, True))
    key = result["thread_id"]
    plan = result["interrupt_payload"]["plan"]
    with pytest.raises(ValueError, match="supported"):
        agent.resume(key, Resume(plan=plan | dict(location="Dubai")))
    with pytest.raises(ValueError, match="supported"):
        agent.resume(key, Resume(plan=plan | dict(location="London")))
    s = agent.resume(key, Resume(plan=plan | dict(location="London", country="gb")))[
        "state"
    ]
    assert s["currency"] == currency


@pytest.mark.parametrize(
    "size,paid,required,show",
    [(20, 9, 10, False), (20, 10, 10, True), (101, 10, 11, False), (101, 11, 11, True)],
)
def test_pay_gate(size, paid, required, show):
    rows = [
        posting(i, low=850000 if i < paid else None, description="Salary ₹55,000")
        for i in range(size)
    ]
    s = Scout(demo_provider=lambda s: (rows, [])).start(demo())["state"]
    m = s["merged_analysis"]
    assert (m.paid, m.disclosed, m.pay_required) == (paid, size, required)
    assert bool(m.percentiles) is show
    assert ("Median" in s["brief_markdown"]) is show
    assert ("850,000" in s["brief"].recommendations.salary_band) is show


@pytest.mark.parametrize(
    "recent,unknown,employers,window,expected",
    [
        (50, 0, 10, 30, "Hard to fill"),
        (49, 0, 10, 30, "Competitive"),
        (50, 0, 2, 30, "Competitive"),
        (50, 0, 10, 7, "Competitive"),
        (5, 21, 10, 30, "Competitive"),
        (5, 0, 10, 30, "Favourable"),
        (12, 0, 10, 90, "Competitive"),
        (0, 100, 10, 30, "Competitive"),
    ],
)
def test_outlook(recent, unknown, employers, window, expected):
    rows = [
        posting(
            i,
            company=f"Co {i % employers}",
            age_days=None if i >= 100 - unknown else 2 if i < recent else 12,
        )
        for i in range(100)
    ]
    m = analysis.merge([analysis.analyze(0, rows, "INR", [], {})], "INR")
    plan = SearchPlan(
        title_variants=["Data Analyst"],
        location="Bangalore",
        country="in",
        date_range_days=window,
    )
    outlook = hiring_outlook(m, plan)
    assert outlook.label == expected and "\n" not in outlook.reason


def test_title_votes():
    rows = [
        posting(i, title=t)
        for i, t in enumerate(
            [
                "BI Analyst",
                "Senior BI Analyst",
                "Data Analyst",
                "BI Analyst / Data Analyst",
                "BI-Analyst",
            ]
        )
    ]
    s = Scout(demo_provider=lambda s: (rows, [])).start(demo())["state"]
    assert s["merged_analysis"].title_counts == {"BI Analyst": 3, "Data Analyst": 2}
    assert s["brief"].recommendations.job_title == "BI Analyst"
    assert s["brief"].insights[-1].posting_count == 3
    assert analysis.title_counts(rows, ["Analyst", "BI Analyst"]) == {
        "BI Analyst": 4,
        "Analyst": 1,
    }


@pytest.mark.parametrize(
    "text",
    [
        "The company manages over $86 billion for investors.",
        "Raised ₹8 crore in funding.",
        "Our annual revenue is $500,000 per year.",
    ],
)
def test_company_money_is_not_pay(text):
    assert analysis.pay(posting(description=text), text, "INR", {}) == (False, None)


def test_go_is_a_language():
    rows = [
        posting(i, description=d)
        for i, d in enumerate(
            [
                "Go-to-Market team",
                "ready to go",
                "expert in Go and SQL",
                "Golang developer",
            ]
        )
    ]
    assert [
        "Go" in r.skills for r in analysis.analyze(0, rows, "INR", [], {}).records
    ] == [False, False, True, True]


def test_live_briefs_reconcile():
    from fastapi.testclient import TestClient

    from scout import api, brief
    from scout.schema import Batch, Evidence, MarketBrief

    samples = TestClient(api.app).get("/api/samples?include_live=true").json()
    live = [sample["state"] for sample in samples if sample["state"]["mode"] == "live"]
    assert len(live) == 2
    for state in live:
        rows = state["evidence"]
        assert len({r["id"] for r in rows}) == len(rows) > 0
        assert all("adzuna." in r["url"] and r["title"] for r in rows)
        records = [Evidence(**{k: r[k] for k in Evidence.model_fields}) for r in rows]
        m = state["merged_analysis"]
        batch = Batch(records=records, index=0, warnings=[])
        assert (
            analysis.merge(
                [batch], m["currency"], state["search_plan"]["title_variants"]
            ).model_dump()
            == m
        )
        b = MarketBrief.model_validate(state["brief"])
        assert brief.markdown(b) == state["brief_markdown"]
        assert b.recommendations.job_title == max(
            m["title_counts"], key=m["title_counts"].get
        )
        assert (m["paid"] >= m["pay_required"]) == bool(m["percentiles"])


def test_synthesis_cannot_change_facts():
    from scout.brief import synthesize

    base = Scout().start(demo())["state"]["brief"]
    invalid = base.model_copy(deep=True)
    invalid.recommendations.salary_band = "USD 1 million"
    client = Mock()
    client.with_structured_output.return_value.invoke.return_value = invalid
    output, warnings = synthesize(base, [client])
    assert output.recommendations == base.recommendations
    assert "template" in warnings[-1]
    client.with_structured_output.return_value.invoke.return_value = base
    assert synthesize(base, [client]) == (base, [])


def test_adzuna_link_redaction():
    url = "https://www.adzuna.com/land/ad/1?se=A%2Bb&utm_source=private&v=2&app_id=test&app_key=secret"
    ad = jobs.parse_ad({"id": 1, "title": "Data Analyst", "redirect_url": url}, "us")
    assert ad.url == "https://www.adzuna.com/land/ad/1?se=A%2Bb&v=2"

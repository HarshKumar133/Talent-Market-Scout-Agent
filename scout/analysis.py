"""Ground model extractions in snippets, then aggregate at posting granularity."""

import json
import math
import os
import re
from collections import Counter

from .models import structured
from .schema import Batch, BatchOutput, Evidence, Metrics

ALIASES = {
    "PostgreSQL": ["Postgres", "PostgreSQL"],
    "JavaScript": ["JS", "JavaScript"],
    "Kubernetes": ["K8s", "Kubernetes"],
    "Power BI": ["PowerBI", "Power BI"],
    "AWS": ["AWS", "Amazon Web Services"],
    "React": ["React", "React.js"],
    **{
        k: [k]
        for k in (
            "Python",
            "Excel",
            "Tableau",
            "SQL",
            "Docker",
            "C++",
            "C#",
            "Java",
            "TypeScript",
            "Azure",
            "Go",
            "Spark",
            "Salesforce",
            "AutoCAD",
            "Figma",
            "Communication",
            "Leadership",
            "R",
            "SQL Server",
        )
    },
}
PATTERNS = {
    k: re.compile(
        r"(?<![\w+#])(?:" + "|".join(map(re.escape, v)) + r")(?![\w+#])", re.I
    )
    for k, v in ALIASES.items()
}
FACTORS = {
    "hour": 2080,
    "hourly": 2080,
    "hr": 2080,
    "daily": 260,
    "day": 260,
    "monthly": 12,
    "month": 12,
    "year": 1,
    "annual": 1,
    "annually": 1,
    "weekly": 52,
    "week": 52,
    "yr": 1,
}
PAY = re.compile(
    r"(?:(USD|GBP|EUR|INR|CAD|AUD|[$£€₹])\s*)?(\d[\d,]*(?:\.\d+)?)\s*(k)?(?:\s*(?:-|–|to)\s*[$£€₹]?(\d[\d,]*(?:\.\d+)?)\s*(k)?)?\s*(?:/|per\s+|a\s+)?\s*(hourly|hour|hr|day|daily|monthly|month|year|yr|annually|annual|week|weekly)\b",
    re.I,
)


def rates(demo):
    if demo:
        return {"USD": 1, "INR": 85, "GBP": 0.8, "EUR": 0.94, "CAD": 1.35, "AUD": 1.5}
    try:
        fx = json.loads(os.getenv("SCOUT_FX", "{}"))
        return {"USD": 1, **{k: float(v) for k, v in fx.items() if 0 < float(v) < 1e6}}
    except (ValueError, TypeError, AttributeError):
        return {}


def pay(p, quote, target, fx):
    source = p.currency
    low, high, period = p.low, p.high, p.period.lower()
    if p.salary_predicted:
        low = high = None
    if low is None and high is None:
        match = PAY.search(quote or p.description)
        if not match:
            return False, None
        symbol, a, k, b, k2, period = match.groups()
        if (
            not symbol
            and not (k or k2)
            and not re.search(r"\b(pay|salary|wage)\b", p.description, re.I)
        ):
            return False, None
        if symbol:
            source = {
                "$": p.currency if p.currency in ("CAD", "AUD") else "USD",
                "₹": "INR",
                "£": "GBP",
                "€": "EUR",
            }.get(symbol, symbol.upper())
        low = float(a.replace(",", "")) * (1000 if k or (k2 and len(a) < 4) else 1)
        high = float(b.replace(",", "")) * (1000 if k2 else 1) if b else low
    nums = [x for x in (low, high) if x is not None]
    if min(nums) <= 0 or period.lower() not in FACTORS:
        return True, None
    value = sum(nums) / len(nums) * FACTORS[period.lower()]
    if source != target:
        if source not in fx or target not in fx:
            return True, None
        value *= fx[target] / fx[source]
    return True, round(value, 2) if math.isfinite(value) and 0 < value < 1e10 else None


def analyze(index, rows, currency, models, fx):
    warnings = []
    snippets = [
        dict(
            id=p.id,
            title=p.title,
            description=p.description[:1200],
            employer=p.company,
            age_days=p.age_days,
        )
        for p in rows
    ]
    result = (
        structured(
            models,
            BatchOutput,
            "For each ad id extract exact skill strings mentioned and the verbatim salary quote including period or null. One record per id. Do not estimate or convert.",
            json.dumps(snippets),
            warnings,
            lambda b: sorted(x.id for x in b.records) == sorted(p.id for p in rows),
        )
        if models
        else None
    )
    extracted = {x.id: x for x in result.records} if result else {}
    records = []
    for p in rows:
        extra = extracted.get(p.id)
        skills = {k for k, pattern in PATTERNS.items() if pattern.search(p.description)}
        quote = None
        if extra:
            if extra.pay_quote and extra.pay_quote in p.description:
                quote = extra.pay_quote
            for skill in extra.skills:
                if (
                    1 < len(skill) <= 50
                    and skill.lower() in p.description.lower()
                    and not any(rx.fullmatch(skill) for rx in PATTERNS.values())
                ):
                    skills.add(skill.capitalize())
        disclosed, value = pay(p, quote, currency, fx)
        records.append(
            Evidence(
                id=p.id,
                employer=p.company,
                skills=sorted(skills),
                age_days=p.age_days,
                disclosed=disclosed,
                annual=value,
            )
        )
    return Batch(index=index, records=records, warnings=warnings)


def merge(batches, currency):
    rows = [
        row for batch in sorted(batches, key=lambda b: b.index) for row in batch.records
    ]
    amounts = sorted(r.annual for r in rows if r.annual is not None)

    def percentile(q):
        x = (len(amounts) - 1) * q / 100
        a = math.floor(x)
        return round(amounts[a] + (amounts[math.ceil(x)] - amounts[a]) * (x - a), 2)

    def age(days):
        if days is None:
            return "Unknown"
        return "0–7 days" if days <= 7 else "8–30 days" if days <= 30 else "31+ days"

    disclosed = sum(r.disclosed for r in rows)
    return Metrics(
        count=len(rows),
        recency=dict(Counter(age(r.age_days) for r in rows)),
        employers=dict(
            Counter(r.employer for r in rows if r.employer != "Unknown").most_common(5)
        ),
        skills=dict(Counter(skill for r in rows for skill in r.skills).most_common(15)),
        disclosed=disclosed,
        disclosure_pct=100 * disclosed / len(rows) if rows else 0,
        paid=len(amounts),
        currency=currency,
        percentiles={f"p{q}": percentile(q) for q in (10, 25, 50, 75, 90)}
        if amounts
        else {},
    )

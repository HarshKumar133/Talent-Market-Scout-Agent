"""Ground model extractions in snippets, then aggregate at posting granularity."""

import json
import math
import os
import re
from collections import Counter

from .compensation import pay
from .jobs import words
from .models import structured
from .schema import Batch, BatchOutput, Evidence, Metrics

ALIASES = {
    "PostgreSQL": ["Postgres", "PostgreSQL"],
    "JavaScript": ["JS", "JavaScript"],
    "Kubernetes": ["K8s", "Kubernetes"],
    "Power BI": ["PowerBI", "Power BI"],
    "Go": ["Go", "Golang"],
    "Generative AI": ["Generative AI", "GenAI"],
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


# Distinguish the programming language from prose and go-to-market teams.
PATTERNS["Go"] = re.compile(r"\b(?:Go(?![-\s]+to\b)|(?i:golang))\b")


def rates(demo):
    if demo:
        return {"USD": 1, "INR": 85, "GBP": 0.8, "EUR": 0.94, "CAD": 1.35, "AUD": 1.5}
    try:
        fx = json.loads(os.getenv("SCOUT_FX", "{}"))
        return {"USD": 1, **{k: float(v) for k, v in fx.items() if 0 < float(v) < 1e6}}
    except (ValueError, TypeError, AttributeError):
        return {}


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
                    and skill.casefold() != "go"
                    and re.search(
                        r"(?<!\w)" + re.escape(skill) + r"(?!\w)", p.description, re.I
                    )
                    and not any(rx.fullmatch(skill) for rx in PATTERNS.values())
                ):
                    skills.add(skill.capitalize())
        disclosed, value = pay(p, quote, currency, fx)
        records.append(
            Evidence(
                id=p.id,
                title=p.title,
                employer=p.company,
                skills=sorted(skills),
                age_days=p.age_days,
                disclosed=disclosed,
                annual=value,
            )
        )
    return Batch(index=index, records=records, warnings=warnings)


def title_counts(rows, variants):
    """Assign at most one vote per ad. Prefer a longer match, then plan order."""
    ranked = sorted(
        ((v, words(v).split()) for v in variants if words(v)),
        key=lambda pair: -len(pair[1]),
    )
    votes = Counter()
    for row in rows:
        title = f" {words(row.title)} "
        for variant, tokens in ranked:
            if f" {' '.join(tokens)} " in title:
                votes[variant] += 1
                break
    return {v: votes[v] for v in variants if votes[v]}


def merge(batches, currency, variants=()):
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
    required = max(10, math.ceil(len(rows) / 10))
    known = [r for r in rows if r.employer and r.employer.casefold() != "unknown"]
    return Metrics(
        pay_required=required,
        employer_count=len({words(r.employer) for r in known}),
        recent_employers=len(
            {
                words(r.employer)
                for r in known
                if r.age_days is not None and r.age_days <= 7
            }
        ),
        title_counts=title_counts(rows, variants),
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
        if len(amounts) >= required
        else {},
    )

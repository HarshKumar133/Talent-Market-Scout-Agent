"""Fact-locked structured synthesis with a deterministic degradation path."""

import re

from .models import structured
from .schema import Insight, MarketBrief, Outlook, Recommendation


def confidence(count, consistency, thin=False):
    if not thin and count >= 50 and consistency >= 0.6:
        return "High"
    if not thin and count >= 15 and consistency >= 0.3:
        return "Medium"
    return "Low"


def facts(s):
    m = s["merged_analysis"]
    n = m.count
    thin = n < s["search_plan"].target_postings
    p = m.percentiles

    def money(k):
        return f"{m.currency} {p[k]:,.2f}"

    def insight(text, count, consistency):
        return Insight(
            finding=text,
            posting_count=count,
            confidence=confidence(count, consistency, thin),
        )

    band = (
        f"{money('p25')} – {money('p75')} annually"
        if p
        else "Insufficient comparable pay data"
    )
    salary = (
        f"Median {money('p50')} per year. Middle 50%: {band}."
        if p
        else "No comparable salaries. Confirm a budget before advertising."
    )
    recent = m.recency.get("0–7 days", 0)
    skills = list(m.skills)[:5]
    top = ", ".join(f"{k} ({v})" for k, v in m.employers.items()) or "unavailable"
    consistency = 1 - m.recency.get("Unknown", 0) / max(n, 1)
    spread = (p["p75"] - p["p25"]) / p["p50"] if p and p["p50"] else 0
    insights = [
        insight(
            f"{n} unique ads, {recent} posted within a week. Top employers: {top}.",
            n,
            consistency,
        ),
        insight(salary, m.paid, min(m.paid / max(n, 1), 1 / (1 + spread))),
    ]
    for skill in skills[:3]:
        count = m.skills[skill]
        insights.append(
            insight(f"{count} of {n} ads mention {skill}.", count, count / n)
        )
    if not skills:
        insights.append(
            insight("No skills could be verified in the available text.", 0, 0)
        )
    if n < 15 or thin:
        outlook = Outlook(
            label="Competitive",
            reason=f"Only {n} ads in scope. Treat competition as uncertain until the sample grows.",
        )
    elif recent >= 50 and recent / n >= 0.4:
        outlook = Outlook(
            label="Hard to fill",
            reason=f"{recent} of {n} ads opened this week, suggesting strong competing demand.",
        )
    elif recent / n < 0.15 and consistency >= 0.8:
        outlook = Outlook(
            label="Favourable",
            reason=f"Just {recent} of {n} ads opened this week, suggesting limited new competition.",
        )
    else:
        outlook = Outlook(
            label="Competitive",
            reason=f"{recent} of {n} ads opened this week. Lead with clear pay and the most requested skills.",
        )
    notes = [
        "Synthetic offline demo. These are illustrative figures."
        if s["mode"] == "demo"
        else "Source: Adzuna search results.",
        *(
            f"{q} → {s['clarifying_answers'].get(k) or '(no answer)'}"
            for k, q in s["clarifying_questions"].items()
        ),
        f"{len(s['raw_postings'])} raw, {len(s['deduped_postings'])} unique relevant, {n} analysed in {len(s['batch_analyses'])} batches.",
        f"Pay disclosed by {m.disclosed}/{n} ({m.disclosure_pct:.2f}%). {m.paid} comparable. Annual factors: 2,080 hours, 260 days, 52 weeks or 12 months.",
        f"{s['retry_count']} search expansions. Outlook reflects posting activity only. Candidate supply is unobserved.",
        *(
            f"Round {i + 1} with {', '.join(h['plan']['title_variants'])} in {h['plan']['location']}, {h['plan']['radius_km']} km, {h['plan']['date_range_days']} days."
            for i, h in enumerate(s["search_history"])
        ),
        *s["assumptions"],
        *s["api_warnings"],
    ]
    first = f"{'The demo includes' if s['mode'] == 'demo' else 'The search found'} {n} relevant ads for {s['role']} in {s['location']}."
    second = f"{m.disclosure_pct:.2f}% disclose pay" + (
        f", with a comparable annual median of {money('p50')}." if p else "."
    )
    if not n:
        second = "There is too little evidence to estimate pay or hiring demand."
    return MarketBrief(
        summary=f"{first} {second}",
        insights=insights,
        recommendations=Recommendation(
            job_title=s["search_plan"].title_variants[0],
            salary_band=band,
            skills=skills,
        ),
        hiring_outlook=outlook,
        run_notes=notes,
    )


def write(s, models):
    base = facts(s)
    warnings = []

    def valid(output):
        return output.model_dump(exclude={"summary"}) == base.model_dump(
            exclude={"summary"}
        ) and output.summary in [base.summary] + [
            base.summary + " " + i.finding for i in base.insights[2:]
        ]

    result = (
        structured(
            models,
            MarketBrief,
            "Return a complete MarketBrief using the verified fields verbatim. Choose the most useful skill finding to append verbatim as a third sentence of the summary, only when supported. Preserve every other field exactly.",
            base.model_dump_json(),
            warnings,
            valid,
        )
        if models
        else None
    )
    brief = result or base
    brief.run_notes.extend(dict.fromkeys(warnings))
    return brief, list(dict.fromkeys(warnings))


def markdown(brief):
    r, o = brief.recommendations, brief.hiring_outlook

    def safe(value):
        return re.sub(r"([<>\[\]*\x60\\])", r"\\\1", " ".join(value.splitlines()))

    lines = ["# Talent market brief", "", safe(brief.summary), "", "## Insights", ""]
    lines.extend(
        f"- **{i.confidence} · {i.posting_count} ads** — {safe(i.finding)}"
        for i in brief.insights
    )
    lines += [
        "",
        "## Recommendations",
        "",
        f"- Title: {safe(r.job_title)}",
        f"- Pay: {r.salary_band}",
        f"- Lead skills: {safe(', '.join(r.skills)) or 'Insufficient evidence'}",
        "",
        "## Hiring outlook",
        "",
        f"**{o.label}** — {o.reason}",
        "",
        "## Run notes",
        "",
    ]
    return "\n".join(lines + [f"- {safe(note)}" for note in brief.run_notes]) + "\n"

"""Fact-locked structured synthesis with a deterministic degradation path."""

import json
import re

from .models import structured
from .schema import Insight, MarketBrief, Outlook, Recommendation


def confidence(count, consistency, thin=False):
    if not thin and count >= 50 and consistency >= 0.6:
        return "High"
    if not thin and count >= 15 and consistency >= 0.3:
        return "Medium"
    return "Low"


def hiring_outlook(m, plan):
    """Compare posting recency only when the sample can support a direction."""
    n = m.count
    dated = n - m.recency.get("Unknown", 0)
    recent = m.recency.get("0–7 days", 0)
    days = plan.date_range_days
    label = "Competitive"
    evidence = f"{recent} of {dated} dated ads were posted within seven days across {m.recent_employers} named employers."
    if n < max(15, plan.target_postings):
        reason = f"Only {n} ads against a minimum of {max(15, plan.target_postings)}. Competition remains uncertain."
    elif dated < 0.8 * n:
        reason = f"Only {dated} of {n} ads have dates. Competition remains uncertain."
    elif days < 14:
        reason = f"The {days}-day search window is too short to compare recent and older demand."
    elif m.employer_count < 5:
        reason = f"Only {m.employer_count} named employers appear in {n} ads. Demand may be concentrated."
    elif (
        recent >= 50
        and recent / dated >= max(0.4, 1.5 * 8 / days)
        and m.recent_employers >= 5
    ):
        label = "Hard to fill"
        reason = "Recent hiring activity spans several employers, suggesting stronger competition."
    elif recent / dated < min(0.15, 0.6 * 8 / days):
        label = "Favourable"
        reason = f"Few new postings relative to the {days}-day window suggest less immediate competition."
    else:
        reason = "The mix of posting dates and employers gives no clear signal of unusually high or low competition."
    return Outlook(label=label, reason=f"{evidence} {reason}" if dated else reason)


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
        else f"Only {m.paid} of {n} ads have comparable salaries. At least {m.pay_required} are required for percentiles and a pay band. Confirm the budget independently."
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
    outlook = hiring_outlook(m, s["search_plan"])
    title = max(m.title_counts, key=m.title_counts.get, default=s["role"])
    votes = m.title_counts.get(title, 0)
    if votes:
        insights.append(
            insight(
                f"“{title}” was a top planned title, matching {votes} of {n} ads.",
                votes,
                votes / n,
            )
        )
    else:
        insights.append(
            insight(
                "No planned title matched as a phrase. The requested title is provisional.",
                0,
                0,
            )
        )
    pay_notes = []
    if p:
        iqr = p["p75"] - p["p25"]
        extremes = sum(
            row.annual is not None
            and not p["p25"] - 1.5 * iqr <= row.annual <= p["p75"] + 1.5 * iqr
            for batch in s["batch_analyses"]
            for row in batch.records
        )
        if extremes:
            pay_notes.append(
                f"Pay values outside the 1.5 IQR fences ({extremes}) remain in the calculation. Review them against the source ads."
            )
    notes = [
        "Synthetic offline demo. These are illustrative figures."
        if s["mode"] == "demo"
        else "Adzuna search results are sorted by date, which can overrepresent recent vacancies.",
        *(
            f"{q} → {s['clarifying_answers'].get(k) or '(no answer)'}"
            for k, q in s["clarifying_questions"].items()
        ),
        f"{len(s['raw_postings'])} raw, {len(s['deduped_postings'])} unique relevant, {n} analysed in {len(s['batch_analyses'])} batches.",
        f"Pay disclosed by {m.disclosed}/{n} ({m.disclosure_pct:.2f}%). {m.paid} comparable. Annual factors: 2,080 hours, 260 days, 52 weeks or 12 months.",
        *pay_notes,
        "Each ad counts once toward the longest matching title phrase. Ties follow plan order.",
        f"{s['retry_count']} search expansions. Outlook reflects posting activity only. Candidate supply is unobserved.",
        *(
            f"Round {i + 1} with {', '.join(h['plan']['title_variants'])} in {h['plan']['location']}, {h['plan']['radius_km']} km, {h['plan']['date_range_days']} days."
            for i, h in enumerate(s["search_history"])
        ),
        *(
            [
                "The expanded search allows a wider area and older ads. Check individual locations before using these figures for a single city."
            ]
            if s["retry_count"]
            else []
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
            job_title=title,
            salary_band=band,
            skills=skills,
        ),
        hiring_outlook=outlook,
        run_notes=notes,
    )


def write(s, models):
    return synthesize(facts(s), models)


def synthesize(base, models):
    """The model may select an evidence-backed emphasis, never edit the facts."""
    warnings = []
    choices = [base.summary] + [
        base.summary + " " + i.finding for i in base.insights[2:] if i.posting_count
    ]

    def valid(output):
        return (
            output.model_dump(exclude={"summary"})
            == base.model_dump(exclude={"summary"})
            and output.summary in choices
        )

    result = (
        structured(
            models,
            MarketBrief,
            "Return the complete supplied brief. Set summary to exactly one string from allowed_summaries. Prefer the most useful supported skill or title finding. Copy every other field from brief exactly, including punctuation, spacing and list order.",
            json.dumps(
                dict(brief=base.model_dump(), allowed_summaries=choices),
                ensure_ascii=False,
            ),
            warnings,
            valid,
        )
        if models
        else None
    )
    if models and not result:
        warnings.append(
            "Used the verified template because the model did not return a valid brief."
        )
    brief = result or base.model_copy(deep=True)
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

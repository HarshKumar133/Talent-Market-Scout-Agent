"""Adzuna transport, bounded model-selected queries and an explicit demo source."""

import json
import os
import re
import time
from datetime import datetime, timezone
from urllib.parse import parse_qsl, unquote_plus, urlencode, urlsplit

import httpx
from langchain_core.tools import tool
from pydantic import Field

from .gemini import GeminiExhausted
from .models import invoke_model, messages
from .schema import Country, Posting, Strict, Text

UNITS = {
    "us": "USD",
    "in": "INR",
    "gb": "GBP",
    "ca": "CAD",
    "au": "AUD",
    "de": "EUR",
    "fr": "EUR",
    "nl": "EUR",
}


def public_url(url):
    """Remove provider attribution containing the app ID before checkpointing."""
    try:
        parts = urlsplit(url)
    except ValueError:
        return ""
    if parts.scheme not in ("https", "http") or not parts.netloc:
        return ""
    # Preserve the encoding of unrelated redirect parameters.
    query = "&".join(
        pair
        for pair in parts.query.split("&")
        if unquote_plus(pair.partition("=")[0]).casefold()
        not in {"utm_source", "app_id", "app_key"}
    )
    return parts._replace(query=query).geturl()


def canonical(url):
    try:
        parts = urlsplit(url)
        query = sorted(
            (k, v)
            for k, v in parse_qsl(parts.query)
            if not k.lower().startswith(("utm_", "ref", "source", "tracking"))
        )
        return (
            (parts.netloc.lower(), parts.path.rstrip("/"), urlencode(query))
            if parts.netloc
            else None
        )
    except ValueError:
        return None


def words(text):
    return " ".join(re.findall(r"[\w+#]+", text.casefold()))


def unique(rows, variants):
    urls, keys, ids = set(), set(), set()
    results = []
    for p in rows:
        title = set(words(p.title).split())
        if not any(set(words(v).split()) <= title for v in variants):
            continue
        key = tuple(map(words, (p.company, p.title, p.location)))
        url = canonical(p.url)
        if (url and url in urls) or key in keys or p.id in ids:
            continue
        keys.add(key)
        ids.add(p.id)
        if url:
            urls.add(url)
        results.append(p)
    return results


def parse_ad(ad, country):
    try:
        posted = datetime.fromisoformat(ad["created"]).astimezone(timezone.utc)
        age = max(0, (datetime.now(timezone.utc) - posted).days)
    except (ValueError, TypeError, KeyError, AttributeError):
        age = None

    def amount(key):
        try:
            n = float(ad.get(key))
            return n if 0 < n < 1e10 else None
        except (TypeError, ValueError):
            return None

    return Posting(
        id=str(ad["id"]),
        title=ad["title"],
        company=(ad.get("company") or {}).get("display_name") or "Unknown",
        location=(ad.get("location") or {}).get("display_name") or "Unknown",
        url=public_url(ad.get("redirect_url") or ""),
        description=(ad.get("description") or "")[:3000],
        age_days=age,
        currency=UNITS[country],
        low=amount("salary_min"),
        high=amount("salary_max"),
        salary_predicted=str(ad.get("salary_is_predicted", 1)).lower()
        not in ("0", "false"),
    )


class Query(Strict):
    title: Text
    location: Text
    country: Country
    page: int = Field(ge=1, le=10)


def adzuna(q, plan, warnings, filters="", get=None, sleep=time.sleep):
    params = {
        "app_id": os.environ["ADZUNA_APP_ID"],
        "app_key": os.environ["ADZUNA_APP_KEY"],
        "what": f"{q.title} {filters}".strip(),
        "where": q.location,
        "results_per_page": 50,
        "max_days_old": plan.date_range_days,
        "distance": plan.radius_km,
        "sort_by": "date",
    }
    endpoint = f"https://api.adzuna.com/v1/api/jobs/{q.country}/search/{q.page}"
    for attempt in range(3):
        try:
            response = (get or httpx.get)(endpoint, params=params, timeout=10)
            response.raise_for_status()
            rows = response.json()["results"]
            if not isinstance(rows, list):
                raise ValueError
            results = []
            for row in rows:
                try:
                    results.append(parse_ad(row, q.country))
                except (ValueError, TypeError, KeyError, AttributeError):
                    warnings.append("Skipped malformed Adzuna record.")
            return results
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            warnings.append(f"Adzuna HTTP {code} on attempt {attempt + 1}.")
            if code != 429 and code < 500:
                break
        except httpx.RequestError as exc:
            warnings.append(f"Adzuna {type(exc).__name__} on attempt {attempt + 1}.")
        except (ValueError, KeyError, TypeError):
            warnings.append("Invalid Adzuna response.")
            break
        if attempt < 2:
            sleep(0.5 * 2**attempt)
    return []


def fetch_live(s, models, warnings):
    plan = s["search_plan"]
    filters = " ".join(x for x in (s["seniority"], s["work_mode"]) if x and x != "any")

    @tool(args_schema=Query)
    def search_jobs(title: str, location: str, country: str, page: int):
        """Search one Adzuna results page (50 ads). Use exactly the plan's country, location and one approved title."""
        return adzuna(
            Query(title=title, location=location, country=country, page=page),
            plan,
            warnings,
            filters,
        )

    calls = []
    data = json.dumps(
        dict(
            plan=plan.model_dump(),
            filters=filters,
            previous=s["search_history"],
            needed=plan.target_postings - len(s["deduped_postings"]),
        )
    )
    prompt = messages(
        "Call search_jobs one or more times to reach needed results. Select title variants and pages (50 ads/page, up to six calls). Prefer the primary title, then synonyms. Use exact approved filters. On expansion retry the first page with wider radius and dates.",
        data,
    )
    for model in models:
        for _ in range(2):
            try:
                result = invoke_model(model, prompt, warnings, tools=[search_jobs])
                for call in result.tool_calls[:6]:
                    if call["name"] != "search_jobs":
                        continue
                    q = Query.model_validate(call["args"])
                    if (
                        q.location == plan.location
                        and q.country == plan.country
                        and q.title in plan.title_variants
                        and q not in calls
                    ):
                        calls.append(q)
            except GeminiExhausted:
                break
            except Exception:
                warnings.append("Model tool selection failed.")
            if calls:
                break
        if calls:
            break
    if not calls:
        warnings.append("No valid tool calls. Using first approved query.")
        calls = [
            Query(
                title=plan.title_variants[0],
                location=plan.location,
                country=plan.country,
                page=1,
            )
        ]
    rows, executed = [], []
    for query in calls:
        executed.append(query.model_dump())
        before = len(warnings)
        found = search_jobs.invoke(query.model_dump())
        rows.extend(found)
        if not found and len(warnings) > before:
            break
        if (
            len(unique(s["deduped_postings"] + rows, plan.title_variants))
            >= plan.target_postings
        ):
            break
    return rows, executed


def demo_rows(s, size=124):
    """Synthetic employers and deterministic pay. Never selected on live failure."""
    plan = s["search_plan"]
    units = UNITS[plan.country]
    base = {
        "INR": 820000,
        "USD": 94000,
        "GBP": 57000,
        "CAD": 97000,
        "AUD": 110000,
        "EUR": 68000,
    }[units]
    stems = [
        "Northstar",
        "Fieldwork",
        "Arcwell",
        "Meridian",
        "Harbour",
        "Alpine",
        "Linden",
        "Juniper",
        "Cedar",
        "Beacon",
        "Orchard",
        "Pine",
        "Everest",
        "Bluebird",
        "Cove",
        "Willow",
    ]
    groups = [
        "Labs",
        "Works",
        "Partners",
        "Studio",
        "Systems",
        "Group",
        "Logic",
        "Digital",
        "Cloud",
        "Insights",
    ]
    rows = []
    # Preserve ad identity and attributes when the graph broadens the query.
    original = (
        s["search_history"][0]["plan"] if s["search_history"] else plan.model_dump()
    )
    titles = original["title_variants"]
    for i in range(min(size, plan.target_postings + 24)):
        tech = "Engineer" in plan.title_variants[0]
        skills = [
            "Python",
            "K8s Kubernetes" if tech else "SQL",
            "JS JavaScript" if tech else "Excel",
            "Postgres PostgreSQL",
            "AWS" if tech else "Tableau",
            "Docker" if tech else "Power BI",
        ]
        description = ", ".join(
            skill
            for j, skill in enumerate(skills)
            if (i * 13 + j * 7) % 100 < 88 - j * 10
        )
        annual = round(base * (0.65 + (i * 37 % 101) / 125))
        rows.append(
            Posting(
                id=f"demo-{i}",
                company=f"{stems[(i // len(titles)) % 16]} {groups[i // (16 * len(titles)) % 10]}",
                title=titles[i % len(titles)],
                location=plan.location,
                url=f"https://example.invalid/jobs/{i}",
                age_days=(i * 7) % original["date_range_days"],
                currency=units,
                low=annual if i % 4 else None,
                description=description,
            )
        )
    return rows + rows[:5], [{"fixture": True, "size": len(rows)}]

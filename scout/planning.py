import re

from .jobs import UNITS
from .models import structured
from .schema import Intake, Preferences, SearchPlan

GENERIC = {
    "",
    "engineer",
    "analyst",
    "developer",
    "manager",
    "specialist",
    "designer",
    "someone",
    "staff",
    "any",
    "unknown",
    "hire",
    "help",
    "a person",
    "something",
    "anyone",
}
BROAD = {
    "",
    "texas",
    "california",
    "florida",
    "new york state",
    "india",
    "usa",
    "us",
    "uk",
    "canada",
    "remote",
    "anywhere",
    "unknown",
}
VAGUE = {
    "",
    "n/a",
    "na",
    "any",
    "anywhere",
    "anything",
    "no idea",
    "whatever",
    "unsure",
    "not sure",
    "idk",
    "i don't know",
    "i dont know",
    "you decide",
    "no preference",
    "same",
    "?",
}
TITLES = {
    "data analyst": [
        "Data Analytics Specialist",
        "BI Analyst",
        "Reporting Analyst",
        "Business Intelligence Analyst",
    ],
    "software engineer": [
        "Software Developer",
        "Application Engineer",
        "Backend Engineer",
        "Full Stack Developer",
    ],
    "civil engineer": [
        "Civil Design Engineer",
        "Structural Engineer",
        "Site Engineer",
        "Project Engineer",
    ],
    "mechanical engineer": [
        "Mechanical Design Engineer",
        "Manufacturing Engineer",
        "Design Engineer",
        "Product Engineer",
    ],
}


def country(location):
    for key, pattern in {
        "in": "bangalore|bengaluru|india|hyderabad|mumbai|delhi|gurugram|chennai|pune|noida|kolkata|gurgaon",
        "gb": "uk|london|manchester|england|britain",
        "ca": "canada|toronto|vancouver|montreal",
        "au": "sydney|australia|melbourne",
        "de": "berlin|germany|munich",
        "fr": "france|paris",
        "nl": "amsterdam|netherlands",
    }.items():
        if re.search(r"\b(" + pattern + r")\b", location, re.I):
            return key
    return "us"


def parse(text, models, warnings):
    result = (
        structured(
            models,
            Intake,
            "Extract the requested role and location as given, missing fields as empty strings. Do not guess a specialty or city. Separate seniority, country, work mode and requested currency. Use null when unspecified.",
            text,
            warnings,
        )
        if models
        else None
    )
    if result:
        return result
    fields = []
    for pattern in (
        "senior|junior|lead|principal|entry.level|mid.level|staff",
        "remote|hybrid|on-site|onsite",
        "usd|inr|gbp|eur|cad|aud",
    ):
        match = re.search(r"\b(" + pattern + r")\b", text, re.I)
        fields.append(match[0].lower() if match else None)
        if match:
            text = text[: match.start()] + text[match.end() :]
    text = re.sub(
        r"^(?:we need|i need|looking for|hire|hiring|find)\s+(?:an? )?",
        "",
        text.strip(),
        flags=re.I,
    )
    parts = [
        x.strip(" -()")
        for x in re.split(r",|\s+in\s+|\s+at\s+", text, flags=re.I)
        if x.strip(" -()")
    ]
    return Intake(
        role=parts[0] if parts else "",
        location=", ".join(parts[1:]),
        country=None,
        seniority=fields[0],
        work_mode="on-site" if fields[1] == "onsite" else fields[1],
        currency=fields[2].upper() if fields[2] else None,
    )


def intake(s, store, models):
    item = store.get(("preferences",), s["user_id"])
    pref = Preferences.model_validate(item.value if item else {})
    warnings = []
    parsed = parse(s["raw_request"], models, warnings)
    role, location = parsed.role[:120].strip(), parsed.location[:120].strip()
    questions = {}
    if role.lower() in GENERIC | VAGUE or not any(c.isalpha() for c in role):
        questions["role"] = (
            f"Which specific role should we search for{', such as Software Engineer or Civil Engineer' if role.lower() == 'engineer' else ''}?"
        )
    if location.lower().split(",")[0] in BROAD | VAGUE or not any(
        c.isalpha() for c in location
    ):
        questions["location"] = (
            f"Which city in {location}, or the whole region?"
            if location
            else "Which city and country should we search?"
        )
    code = parsed.country or country(location)
    return dict(
        role=role,
        location=location,
        country=code,
        preferences=pref,
        currency=parsed.currency or pref.currency or UNITS[code],
        work_mode=parsed.work_mode or pref.work_mode,
        seniority=parsed.seniority,
        clarifying_questions=questions,
        clarifying_answers={},
        is_clear=not questions,
        assumptions=[],
        retry_count=0,
        search_history=[],
        raw_postings=[],
        deduped_postings=[],
        api_warnings=warnings,
        plan_approved=False,
    )


def clarify(s, answers):
    changes = {}
    notes = []
    for key in s["clarifying_questions"]:
        answer = answers.get(key, "").strip()[:120]
        if (
            answer.lower() in VAGUE
            or answer.lower() in GENERIC
            or not any(c.isalpha() for c in answer)
        ):
            answer = (
                "Software Engineer"
                if key == "role"
                else s["location"] or "United States"
            )
            notes.append(f"Vague {key} response. Assumed {answer}.")
        elif key == "location" and answer.lower() in {
            "statewide",
            "whole state",
            "whole region",
            "all of it",
        }:
            answer = s["location"] or "United States"
        elif (
            key == "role"
            and s["role"].lower() == "engineer"
            and answer.lower() in ("software", "civil", "mechanical", "electrical")
        ):
            answer += " Engineer"
        changes[key] = answer
    if "location" in changes:
        code = country(changes["location"])
        changes["country"] = code
        if not s["preferences"].currency and not re.search(
            r"\b(USD|INR|GBP|CAD|AUD|EUR)\b", s["raw_request"], re.I
        ):
            changes["currency"] = UNITS[code]
    return dict(**changes, is_clear=True, clarifying_answers=answers, assumptions=notes)


def plan(s, models, warnings):
    role = s["role"]
    location = re.sub(r"\bBengaluru\b", "Bangalore", s["location"], flags=re.I)
    initial = SearchPlan(
        title_variants=[role] + TITLES.get(role.lower(), [])[:2],
        country=s["country"],
        location=location,
    )
    suggested = (
        structured(
            models,
            SearchPlan,
            "Add up to two exact equivalent job titles to this search. Keep all other constraints and the first title unchanged.",
            initial.model_dump_json(),
            warnings,
            lambda p: (
                p.title_variants[0] == role
                and p.model_dump(exclude={"title_variants"})
                == initial.model_dump(exclude={"title_variants"})
            ),
        )
        if models
        else None
    )
    return suggested or initial


def broaden(p):
    names = p.title_variants.copy()
    title = names[0]
    for variant in TITLES.get(title.lower(), []) + [
        title + " Specialist",
        title + " II",
    ]:
        if variant not in names and len(names) < 8:
            names.append(variant)
            break
    return p.model_copy(
        update=dict(
            title_variants=names,
            radius_km=min(200, p.radius_km + 40),
            date_range_days=min(180, p.date_range_days + 30),
        )
    )

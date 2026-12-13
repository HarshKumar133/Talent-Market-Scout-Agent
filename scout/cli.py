"""Interactive CLI and reproducible fixture runs."""

import argparse
import json
from pathlib import Path

from .graph import Scout
from .models import ConfigurationError
from .schema import Request, Resume, SearchPlan


def save(folder, request, result, trace):
    folder.mkdir(parents=True, exist_ok=True)
    s = result["state"]

    def dump(name, value):
        (folder / (name + ".json")).write_text(
            json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf8"
        )

    sources = {p.id: p for p in s["deduped_postings"]}

    def evidence(row):
        source = sources[row.id]
        value = dict(**row.model_dump(), url=source.url)
        if request.mode == "demo":
            return value
        value["location"] = source.location
        if row.disclosed:
            if source.salary_predicted or (source.low is None and source.high is None):
                value["pay_source"] = "ad_text"
            else:
                value["pay_source"] = "provider_fields"
                value["original_pay"] = dict(
                    low=source.low,
                    high=source.high,
                    period=source.period,
                    currency=source.currency,
                )
        return value

    dump("request", request.model_dump())
    dump("brief", s["brief"].model_dump())
    dump(
        "trace",
        dict(
            thread_id=result["thread_id"],
            node_trace=trace,
            search_history=s["search_history"],
            metrics=s["merged_analysis"].model_dump(),
            evidence=[evidence(r) for b in s["batch_analyses"] for r in b.records],
            assumptions=s["assumptions"],
            api_warnings=s["api_warnings"],
        ),
    )
    if s["clarifying_questions"]:
        dump(
            "clarification_qa",
            dict(questions=s["clarifying_questions"], answers=s["clarifying_answers"]),
        )
    (folder / "brief.md").write_text(s["brief_markdown"], encoding="utf8")


def run(scout, request, folder=None, scripted=None):
    result = scout.start(request)
    while pause := result["interrupt_payload"]:
        if pause["kind"] == "clarify":
            command = Resume(
                answers=scripted
                if scripted is not None
                else {k: input(q + " ") for k, q in pause["questions"].items()}
            )
        else:
            plan = pause["plan"]
            if scripted is None:
                print(json.dumps(plan, indent=2))
                while True:
                    try:
                        edits = json.loads(
                            input("Enter to approve, or JSON edits > ") or "{}"
                        )
                        plan = SearchPlan.model_validate({**plan, **edits})
                        break
                    except (TypeError, ValueError) as exc:
                        print(exc)
            command = Resume(plan=plan)
        result = scout.resume(result["thread_id"], command)
    trace = sorted(result["node_trace"], key=lambda t: t["timestamp"])
    save(folder or Path("runs") / result["thread_id"], request, result, trace)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("request", nargs="?")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--no-approval", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument(
        "--samples",
        action="store_true",
        help="Regenerate both explicit offline examples",
    )
    args = parser.parse_args()
    scout = Scout()
    if args.samples:
        for name, text, answers in [
            ("01_clear_data_analyst_bangalore", "Data Analyst, Bangalore", {}),
            (
                "02_ambiguous_engineer_texas",
                "Engineer, Texas",
                {"role": "Software Engineer", "location": "Austin, Texas"},
            ),
        ]:
            run(
                scout,
                Request(
                    raw_request=text, mode="demo", enable_plan_approval=bool(answers)
                ),
                Path("samples") / name,
                answers,
            )
        return
    try:
        result = run(
            scout,
            Request(
                raw_request=args.request or input("Role, location > "),
                mode="demo" if args.demo else "live",
                enable_plan_approval=not args.no_approval,
            ),
            args.out,
        )
    except (ConfigurationError, ValueError) as exc:
        parser.error(str(exc))
    print(result["state"]["brief_markdown"])
    print("Saved to", args.out or Path("runs") / result["thread_id"])


if __name__ == "__main__":
    main()

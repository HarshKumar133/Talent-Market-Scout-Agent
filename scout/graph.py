"""Explicit LangGraph control flow. A session owns one store and checkpointer."""

from datetime import datetime, timezone
from functools import lru_cache
from threading import Lock
from uuid import uuid4

from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.serde.jsonplus import JsonPlusSerializer
from langgraph.graph import END, START, StateGraph
from langgraph.store.memory import InMemoryStore
from langgraph.types import Command, Send, interrupt

from . import analysis, brief, jobs, planning, schema
from .markets import LOCATION_HELP, country, multiple
from .models import live_models
from .schema import Request, Resume, ScoutState, SearchPlan


def trace(node, count=0, status="completed"):
    return [
        dict(
            node=node,
            status=status,
            timestamp=datetime.now(timezone.utc).isoformat(),
            count=count,
        )
    ]


def route_clarity(s):
    return "plan_search" if s["is_clear"] else "clarify_request"


def route_posting_sufficiency(s):
    if (
        len(s["deduped_postings"]) < s["search_plan"].target_postings
        and s["retry_count"] < 2
    ):
        return "broaden_search"
    return "dispatch_batches"


def fan_out(s):
    return [
        Send(
            "analyze_batch",
            dict(index=i, rows=rows, currency=s["currency"], mode=s["mode"]),
        )
        for i, rows in enumerate(s["posting_batches"])
    ] or "merge_analyses"


def build_graph(store, checkpointer, model_factory, demo_provider):
    def models(s):
        return [] if s["mode"] == "demo" else model_factory()

    def intake(s):
        return dict(**planning.intake(s, store, models(s)), node_trace=trace("intake"))

    def clarify_request(s):
        answers = interrupt({"kind": "clarify", "questions": s["clarifying_questions"]})
        return dict(
            **planning.clarify(s, answers),
            node_trace=trace("clarify_request", len(answers)),
        )

    def plan_search(s):
        warnings = s["api_warnings"].copy()
        plan = planning.plan(s, models(s), warnings)
        return dict(
            search_plan=plan,
            api_warnings=warnings,
            node_trace=trace("plan_search", len(plan.title_variants)),
        )

    def approve_plan(s):
        result = interrupt({"kind": "approve", "plan": s["search_plan"].model_dump()})
        plan = SearchPlan.model_validate(result)
        return dict(
            search_plan=plan,
            role=plan.title_variants[0],
            country=plan.country,
            currency=s["currency"]
            if s["currency_explicit"]
            else jobs.UNITS[plan.country],
            location=plan.location,
            plan_approved=True,
            node_trace=trace("approve_plan", plan.target_postings),
        )

    def fetch_postings(s):
        warnings = s["api_warnings"].copy()
        rows, calls = (
            demo_provider(s)
            if s["mode"] == "demo"
            else jobs.fetch_live(s, models(s), warnings)
        )
        raw = s["raw_postings"] + rows
        plan = s["search_plan"]
        unique = jobs.unique(raw, plan.title_variants)
        history = s["search_history"] + [
            dict(
                plan=plan.model_dump(),
                queries=calls,
                received=len(rows),
                unique=len(unique),
            )
        ]
        return dict(
            raw_postings=raw,
            deduped_postings=unique,
            api_warnings=warnings,
            search_history=history,
            node_trace=trace(
                "fetch_postings", len(unique), "degraded" if warnings else "completed"
            ),
        )

    def broaden_search(s):
        n = s["retry_count"] + 1
        return dict(
            search_plan=planning.broaden(s["search_plan"]),
            retry_count=n,
            node_trace=trace("broaden_search", n),
        )

    def dispatch_batches(s):
        rows, size = s["deduped_postings"], s["batch_size"]
        chunks = [rows[i : i + size] for i in range(0, len(rows), size)]
        notes = s["assumptions"].copy()
        if len(rows) < s["search_plan"].target_postings:
            notes.append(
                f"Low volume after two expansions. Target {s['search_plan'].target_postings} missed. Treat all findings as directional."
            )
        return dict(
            posting_batches=chunks,
            assumptions=notes,
            node_trace=trace("dispatch_batches", len(chunks)),
        )

    def analyze_batch(task):
        batch = analysis.analyze(
            task["index"],
            task["rows"],
            task["currency"],
            models(task),
            analysis.rates(task["mode"] == "demo"),
        )
        return dict(
            batch_analyses=[batch],
            node_trace=trace(
                "analyze_batch",
                len(batch.records),
                "degraded" if batch.warnings else "completed",
            ),
        )

    def merge_analyses(s):
        batches = s["batch_analyses"]
        stats = analysis.merge(batches, s["currency"], s["search_plan"].title_variants)
        warnings = s["api_warnings"] + [w for b in batches for w in b.warnings]
        if stats.paid < stats.disclosed:
            warnings.append(
                "Excluded incomparable pay. Check salary units and SCOUT_FX."
            )
        if stats.currency != jobs.UNITS[s["country"]]:
            warnings.append(
                f"FX units per USD used for conversion: {analysis.rates(s['mode'] == 'demo')}."
            )
        return dict(
            merged_analysis=stats,
            api_warnings=list(dict.fromkeys(warnings)),
            node_trace=trace("merge_analyses", stats.count),
        )

    def write_brief(s):
        output, warnings = brief.write(s, models(s))
        return dict(
            brief=output,
            brief_markdown=brief.markdown(output),
            api_warnings=s["api_warnings"] + warnings,
            node_trace=trace(
                "write_brief",
                len(output.insights),
                "degraded" if warnings else "completed",
            ),
        )

    g = StateGraph(ScoutState)
    for node in (
        intake,
        clarify_request,
        plan_search,
        approve_plan,
        fetch_postings,
        broaden_search,
        dispatch_batches,
        analyze_batch,
        merge_analyses,
        write_brief,
    ):
        g.add_node(node)
    g.add_edge(START, "intake")
    g.add_conditional_edges("intake", route_clarity, ["clarify_request", "plan_search"])
    g.add_edge("clarify_request", "plan_search")
    g.add_conditional_edges(
        "plan_search",
        lambda s: "approve_plan" if s["enable_plan_approval"] else "fetch_postings",
        ["approve_plan", "fetch_postings"],
    )
    g.add_edge("approve_plan", "fetch_postings")
    g.add_conditional_edges(
        "fetch_postings",
        route_posting_sufficiency,
        ["broaden_search", "dispatch_batches"],
    )
    g.add_edge("broaden_search", "fetch_postings")
    g.add_conditional_edges(
        "dispatch_batches", fan_out, ["analyze_batch", "merge_analyses"]
    )
    g.add_edge("analyze_batch", "merge_analyses")
    g.add_edge("merge_analyses", "write_brief")
    g.add_edge("write_brief", END)
    return g.compile(checkpointer=checkpointer, store=store)


class Scout:
    def __init__(self, model_factory=live_models, demo_provider=jobs.demo_rows):
        self.store = InMemoryStore()
        allowed = [
            obj
            for obj in vars(schema).values()
            if isinstance(obj, type) and issubclass(obj, schema.Strict)
        ]
        saver = MemorySaver(serde=JsonPlusSerializer(allowed_msgpack_modules=allowed))
        self.graph = build_graph(
            self.store, saver, lru_cache(maxsize=1)(model_factory), demo_provider
        )
        self.locks = [Lock() for _ in range(64)]

    @staticmethod
    def config(thread):
        return {"configurable": {"thread_id": thread}, "max_concurrency": 4}

    def start(self, request: Request, thread=None):
        thread = thread or str(uuid4())
        self.graph.invoke(request.model_dump(), self.config(thread))
        return self.get(thread)

    def progress(self, thread):
        """Lightweight read of the latest checkpoint while invoke is running."""
        snapshot = self.graph.get_state(self.config(thread))
        state = snapshot.values
        return dict(
            next=snapshot.next[:1],
            node_trace=state.get("node_trace", []),
            state={
                k: state[k]
                for k in (
                    "role",
                    "location",
                    "currency",
                    "work_mode",
                    "seniority",
                    "mode",
                    "retry_count",
                    "search_plan",
                    "search_history",
                    "merged_analysis",
                )
                if k in state
            },
        )

    def get(self, thread):
        snapshot = self.graph.get_state(self.config(thread))
        if not snapshot.values:
            raise KeyError(thread)
        pause = snapshot.interrupts[0].value if snapshot.interrupts else None
        state = snapshot.values
        entries = state.get("node_trace", [])
        if pause:
            entry = trace(snapshot.next[0], status="interrupted")[0]
            entry["timestamp"] = snapshot.created_at
            entries = entries + [entry]
        return dict(
            thread_id=thread,
            status="interrupted"
            if pause
            else "completed"
            if "brief" in state
            else "running",
            interrupt_payload=pause,
            node_trace=entries,
            state=state,
        )

    def resume(self, thread, data: Resume):
        with self.locks[hash(thread) % len(self.locks)]:
            current = self.get(thread)
            pause = current["interrupt_payload"]
            if not pause:
                raise ValueError("Run is already complete.")
            if pause["kind"] == "clarify":
                if (
                    data.answers is None
                    or data.plan
                    or set(data.answers) - set(pause["questions"])
                ):
                    raise ValueError("Provide answers for the current questions.")
                planning.clarify(
                    current["state"], data.answers
                )  # Validate before consuming the pause.
                value = data.answers
            else:
                if data.plan is None or data.answers is not None:
                    raise ValueError("Provide an approved search plan.")
                if country(data.plan.location) != data.plan.country or multiple(
                    data.plan.location
                ):
                    raise ValueError(LOCATION_HELP)
                value = data.plan.model_dump()
            self.graph.invoke(
                Command(
                    resume=value, update={"node_trace": current["node_trace"][-1:]}
                ),
                self.config(thread),
            )
            return self.get(thread)

"""Same-origin API and static app. Run a single worker with the in-memory store."""

import json
import os
from contextlib import contextmanager
from pathlib import Path
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .graph import Scout
from .models import ConfigurationError
from .schema import Preferences, Request, Resume

ROOT = Path(__file__).resolve().parent.parent
engine = Scout()
app = FastAPI(title="Talent Market Scout", version="1.0", docs_url=None, redoc_url=None)


@app.exception_handler(ConfigurationError)
async def missing_config(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=503)


pending = {}


@contextmanager
def tracked(ticket, thread):
    if ticket is None:
        yield
        return
    if ticket in pending:
        raise HTTPException(409, "Progress ticket already in use")
    pending[ticket] = thread
    try:
        yield
    finally:
        pending.pop(ticket, None)


@app.get("/api/progress/{ticket}")
def progress(ticket: UUID):
    thread = pending.get(ticket)
    return engine.progress(thread) if thread else {"next": []}


@app.post("/api/runs")
def start(request: Request, ticket: UUID | None = None):
    thread = str(uuid4())
    with tracked(ticket, thread):
        return engine.start(request, thread)


@app.get("/api/runs/{thread_id}")
def get(thread_id: str):
    try:
        return engine.get(thread_id)
    except KeyError:
        raise HTTPException(404, "Unknown run") from None


@app.post("/api/runs/{thread_id}/resume")
def resume(thread_id: str, data: Resume, ticket: UUID | None = None):
    try:
        with tracked(ticket, thread_id):
            return engine.resume(thread_id, data)
    except KeyError:
        raise HTTPException(404, "Unknown run") from None
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


@app.get("/api/preferences/{user_id}")
def preferences(user_id: str):
    item = engine.store.get(("preferences",), user_id)
    return Preferences.model_validate(item.value) if item else Preferences()


@app.put("/api/preferences/{user_id}")
def update(user_id: str, data: Preferences):
    engine.store.put(("preferences",), user_id, data.model_dump())
    return data


@app.get("/api/samples")
def samples(include_live: bool = False):
    output = []
    directory = ROOT / "samples"
    folders = sorted(directory.glob("0*"))
    if include_live:
        folders.extend(sorted(directory.glob("live_*")))
    for folder in folders:

        def load(name, folder=folder):
            return json.loads((folder / f"{name}.json").read_text(encoding="utf8"))

        trace = load("trace")
        qa = (
            load("clarification_qa")
            if (folder / "clarification_qa.json").exists()
            else {}
        )
        plan = trace["search_history"][-1]["plan"]
        output.append(
            dict(
                thread_id=trace["thread_id"],
                node_trace=trace["node_trace"],
                status="completed",
                interrupt_payload=None,
                state=dict(
                    **load("request"),
                    search_plan=plan,
                    role=plan["title_variants"][0],
                    location=plan["location"],
                    clarifying_questions=qa.get("questions", {}),
                    clarifying_answers=qa.get("answers", {}),
                    merged_analysis=trace["metrics"],
                    evidence=trace.get("evidence", []),
                    search_history=trace["search_history"],
                    retry_count=len(trace["search_history"]) - 1,
                    api_warnings=trace["api_warnings"],
                    assumptions=trace["assumptions"],
                    brief=load("brief"),
                    brief_markdown=(folder / "brief.md").read_text(encoding="utf8"),
                ),
            )
        )
    return output


@app.get("/architecture")
def architecture():
    return FileResponse(ROOT / "WRITEUP.md", media_type="text/plain")


@app.get("/api/config")
def config():
    url = os.getenv("SCOUT_REPO_URL", "")
    return {"repo": url if url.startswith("https://github.com/") else None}


@app.get("/docs", include_in_schema=False)
def documentation():
    return FileResponse(ROOT / "scout" / "docs.html")


dist = ROOT / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")

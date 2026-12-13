"""Same-origin API and static app. Run a single worker with the in-memory store."""

import json
import os
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .graph import Scout
from .models import ConfigurationError
from .schema import Preferences, Request, Resume

ROOT = Path(__file__).resolve().parent.parent
engine = Scout()
app = FastAPI(title="Talent Market Scout", version="1.0")


@app.exception_handler(ConfigurationError)
async def missing_config(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=503)


@app.post("/api/runs")
def start(request: Request):
    return engine.start(request)


@app.get("/api/runs/{thread_id}")
def get(thread_id: str):
    try:
        return engine.get(thread_id)
    except KeyError:
        raise HTTPException(404, "Unknown run") from None


@app.post("/api/runs/{thread_id}/resume")
def resume(thread_id: str, data: Resume):
    try:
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
def samples():
    output = []
    for folder in sorted((ROOT / "samples").glob("0*")):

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


dist = ROOT / "frontend" / "dist"
if dist.is_dir():
    app.mount("/", StaticFiles(directory=dist, html=True), name="frontend")

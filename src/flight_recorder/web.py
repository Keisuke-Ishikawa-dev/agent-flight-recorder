from __future__ import annotations

import os
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .analyzer import TraceAnalyzer
from .models import EventCreate, ReplayRequest, RunCreate, RunPatch, SpanCreate
from .replay import ReplayService
from .storage import TraceStore


def create_app(database_path: str | None = None) -> FastAPI:
    store = TraceStore(database_path or os.getenv("FLIGHT_RECORDER_DB", "data/flight-recorder.db"))
    analyzer = TraceAnalyzer(store)
    replay = ReplayService(store)
    app = FastAPI(title="Agent Flight Recorder", version="0.1.0")
    app.state.store = store
    static_dir = Path(__file__).parent / "static"
    app.mount("/static", StaticFiles(directory=static_dir), name="static")

    @app.get("/")
    async def index() -> FileResponse:
        return FileResponse(static_dir / "index.html")

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/runs")
    async def list_runs() -> list[dict]:
        return store.list_runs()

    @app.post("/api/runs", status_code=201)
    async def create_run(payload: RunCreate) -> dict:
        return store.create_run(payload)

    @app.get("/api/runs/{run_id}")
    async def get_run(run_id: str) -> dict:
        try:
            return store.get_run(run_id)
        except KeyError as exc:
            raise HTTPException(404, "Run not found") from exc

    @app.patch("/api/runs/{run_id}")
    async def patch_run(run_id: str, payload: RunPatch) -> dict:
        try:
            return store.patch_run(run_id, payload)
        except KeyError as exc:
            raise HTTPException(404, "Run not found") from exc

    @app.post("/api/runs/{run_id}/spans", status_code=201)
    async def add_span(run_id: str, payload: SpanCreate) -> dict:
        try:
            store.get_run(run_id)
            return store.add_span(run_id, payload)
        except KeyError as exc:
            raise HTTPException(404, "Run not found") from exc

    @app.post("/api/runs/{run_id}/events", status_code=201)
    async def add_event(run_id: str, payload: EventCreate) -> dict:
        try:
            store.get_run(run_id)
            return store.add_event(run_id, payload)
        except KeyError as exc:
            raise HTTPException(404, "Run not found") from exc

    @app.post("/api/runs/{run_id}/analyze")
    async def analyze_run(run_id: str) -> dict:
        try:
            findings = analyzer.analyze(run_id)
            return {"findings": findings, "run": store.get_run(run_id)}
        except KeyError as exc:
            raise HTTPException(404, "Run not found") from exc

    @app.post("/api/runs/{run_id}/replay", status_code=201)
    async def replay_run(run_id: str, payload: ReplayRequest) -> dict:
        try:
            return replay.replay(run_id, mutate=payload.mutations)
        except KeyError as exc:
            raise HTTPException(404, "Run not found") from exc

    @app.get("/api/compare/{source_run_id}/{target_run_id}")
    async def compare(source_run_id: str, target_run_id: str) -> dict:
        try:
            return replay.compare(source_run_id, target_run_id)
        except KeyError as exc:
            raise HTTPException(404, "Run not found") from exc

    return app


app = create_app()


def main() -> None:
    uvicorn.run("flight_recorder.web:app", host="0.0.0.0", port=8070, reload=False)

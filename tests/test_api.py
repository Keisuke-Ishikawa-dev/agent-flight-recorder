from datetime import UTC, datetime, timedelta
from uuid import uuid4

import asyncio
from pathlib import Path

import httpx

from flight_recorder.web import create_app


async def scenario(tmp_path, callback):
    app = create_app(str(tmp_path / "test.db"))
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        return await callback(http)


async def create_run(http):
    response = await http.post("/api/runs", json={"name": "test agent", "input": {"goal": "pay"}, "tags": {"env": "test"}})
    assert response.status_code == 201
    return response.json()["run_id"]


async def add_span(http, run_id, *, name="payment.send", kind="tool", output=None, attributes=None):
    start = datetime.now(UTC)
    payload = {
        "span_id": str(uuid4()), "kind": kind, "name": name,
        "started_at": start.isoformat(), "ended_at": (start + timedelta(milliseconds=25)).isoformat(),
        "status": "completed", "input": {"token": "Bearer abcdefghijklmnopqrstuvwxyz"},
        "output": output or {"ok": True}, "attributes": attributes or {"tool": name},
    }
    response = await http.post(f"/api/runs/{run_id}/spans", json=payload)
    assert response.status_code == 201
    return response.json()


def test_run_lifecycle_and_metrics(tmp_path):
    async def check(http):
        run_id = await create_run(http)
        await add_span(http, run_id, kind="llm", name="plan", attributes={"tokens": 120, "cost_usd": .004})
        response = await http.patch(f"/api/runs/{run_id}", json={"status": "completed", "output": {"answer": "done"}})
        assert response.status_code == 200
        run = response.json()
        assert run["metrics"]["spans"] == 1
        assert run["metrics"]["llm_calls"] == 1
        assert run["metrics"]["tokens"] == 120
        assert run["output"] == {"answer": "done"}
    asyncio.run(scenario(tmp_path, check))


def test_analyzer_detects_secret_and_dangerous_tool(tmp_path):
    async def check(http):
        run_id = await create_run(http)
        await add_span(http, run_id)
        findings = (await http.post(f"/api/runs/{run_id}/analyze")).json()["findings"]
        assert {item["rule_id"] for item in findings} == {"secret_exposure", "dangerous_tool"}
        findings_again = (await http.post(f"/api/runs/{run_id}/analyze")).json()["run"]["findings"]
        assert len(findings_again) == 2
    asyncio.run(scenario(tmp_path, check))


def test_replay_and_comparison_are_persisted(tmp_path):
    async def check(http):
        run_id = await create_run(http)
        await add_span(http, run_id, name="answer", kind="agent", output={"value": 1}, attributes={})
        await http.patch(f"/api/runs/{run_id}", json={"status": "completed", "output": {"value": 1}})
        replay = await http.post(f"/api/runs/{run_id}/replay", json={"mutations": {"answer": {"value": 2}, "final_output": {"value": 2}}})
        assert replay.status_code == 201
        data = replay.json()
        assert data["comparison"]["output_changed"] is True
        assert len(data["comparison"]["span_changes"]) == 1
        source = (await http.get(f"/api/runs/{run_id}")).json()
        assert len(source["comparisons"]) == 1
    asyncio.run(scenario(tmp_path, check))


def test_unknown_run_returns_404(tmp_path):
    async def check(http):
        assert (await http.get("/api/runs/missing")).status_code == 404
    asyncio.run(scenario(tmp_path, check))


def test_ui_and_health(tmp_path):
    async def check(http):
        assert (await http.get("/health")).json() == {"status": "ok"}
    asyncio.run(scenario(tmp_path, check))
    page = Path("src/flight_recorder/static/index.html").read_text()
    assert "Agent Flight Recorder" in page
    assert 'id="replay"' in page

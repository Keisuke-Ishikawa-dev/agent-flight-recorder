from __future__ import annotations

from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Iterator
from uuid import uuid4

import httpx


class FlightRecorder:
    def __init__(self, endpoint: str = "http://127.0.0.1:8070") -> None:
        self.endpoint = endpoint.rstrip("/")
        self.client = httpx.Client(timeout=10, trust_env=False)

    def start_run(self, name: str, input: dict[str, Any], *, tags: dict[str, str] | None = None, replay_fixture: dict | None = None) -> str:
        response = self.client.post(f"{self.endpoint}/api/runs", json={"name": name, "input": input, "tags": tags or {}, "replay_fixture": replay_fixture or {}})
        response.raise_for_status(); return response.json()["run_id"]

    def finish_run(self, run_id: str, output: dict[str, Any], status: str = "completed") -> dict:
        response = self.client.patch(f"{self.endpoint}/api/runs/{run_id}", json={"status": status, "output": output})
        response.raise_for_status(); return response.json()

    @contextmanager
    def span(self, run_id: str, name: str, kind: str, *, parent_span_id: str | None = None, input: dict | None = None, attributes: dict | None = None) -> Iterator[dict[str, Any]]:
        span_id, started = str(uuid4()), datetime.now(UTC)
        state: dict[str, Any] = {"span_id": span_id, "output": {}, "attributes": attributes or {}}
        try:
            yield state
            status = "completed"
        except Exception as exc:
            state["output"] = {"error": str(exc)}; status = "error"; raise
        finally:
            payload = {"span_id": span_id, "parent_span_id": parent_span_id, "kind": kind, "name": name, "started_at": started.isoformat(), "ended_at": datetime.now(UTC).isoformat(), "status": status, "input": input or {}, "output": state["output"], "attributes": state["attributes"]}
            response = self.client.post(f"{self.endpoint}/api/runs/{run_id}/spans", json=payload); response.raise_for_status()

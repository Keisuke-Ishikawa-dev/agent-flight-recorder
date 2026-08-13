from __future__ import annotations

from copy import deepcopy
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import uuid4

from .models import RunCreate, RunPatch, SpanCreate, Status
from .storage import TraceStore


class ReplayService:
    def __init__(self, store: TraceStore) -> None:
        self.store = store

    def replay(self, source_run_id: str, *, mutate: dict[str, Any] | None = None) -> dict[str, Any]:
        source = self.store.get_run(source_run_id)
        mutation = mutate or {}
        created = self.store.create_run(RunCreate(
            name=f"Replay: {source['name']}", input=source["input"],
            tags={**source["tags"], "replay_of": source_run_id}, replay_fixture=source["replay_fixture"],
        ))
        base = datetime.now(UTC)
        id_map = {span["span_id"]: str(uuid4()) for span in source["spans"]}
        for index, span in enumerate(source["spans"]):
            output = deepcopy(span["output"])
            if span["name"] in mutation:
                output = mutation[span["name"]]
            duration = 1
            if span["ended_at"]:
                duration = max(1, int((datetime.fromisoformat(span["ended_at"]) - datetime.fromisoformat(span["started_at"])).total_seconds() * 1000))
            started = base + timedelta(milliseconds=index * 2)
            self.store.add_span(created["run_id"], SpanCreate(
                span_id=id_map[span["span_id"]], parent_span_id=id_map.get(span["parent_span_id"]),
                kind=span["kind"], name=span["name"], started_at=started,
                ended_at=started + timedelta(milliseconds=duration), status=span["status"],
                input=span["input"], output=output,
                attributes={**span["attributes"], "replayed": True, "source_span_id": span["span_id"]},
            ))
        output = deepcopy(source["output"])
        if "final_output" in mutation:
            output = mutation["final_output"]
        replay = self.store.patch_run(created["run_id"], RunPatch(status=Status.COMPLETED, output=output))
        comparison = self.compare(source_run_id, created["run_id"])
        return {"run": replay, "comparison": self.store.save_comparison(source_run_id, created["run_id"], comparison)}

    def compare(self, source_run_id: str, target_run_id: str) -> dict[str, Any]:
        source, target = self.store.get_run(source_run_id), self.store.get_run(target_run_id)
        source_by_name = {span["name"]: span for span in source["spans"]}
        target_by_name = {span["name"]: span for span in target["spans"]}
        changes = []
        for name in sorted(source_by_name.keys() | target_by_name.keys()):
            left, right = source_by_name.get(name), target_by_name.get(name)
            if not left or not right or left["output"] != right["output"] or left["status"] != right["status"]:
                changes.append({"span": name, "source": left and left["output"], "target": right and right["output"]})
        return {
            "source_run_id": source_run_id, "target_run_id": target_run_id,
            "output_changed": source["output"] != target["output"], "span_changes": changes,
            "metric_delta": {key: target["metrics"][key] - source["metrics"][key] for key in ("duration_ms", "tokens", "cost_usd", "errors")},
        }

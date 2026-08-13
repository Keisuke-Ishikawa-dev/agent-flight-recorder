# Agent Flight Recorder

A local-first investigation console for AI-agent workflows. It records model calls, retrieval steps and tool execution as one trace, detects risky behavior, and deterministically replays the captured workflow without calling an external LLM.

This is not another chat interface. It is a working observability and incident-analysis layer for agent systems.

## What works

- HTTP ingestion API and small synchronous Python SDK
- nested agent, LLM, retrieval, workflow and tool spans
- persistent SQLite storage with WAL enabled
- latency, token, cost, error and call metrics
- detection of secrets, high-impact tools, large outputs and retry storms
- deterministic offline replay from recorded fixtures
- persisted source/replay comparisons and per-span diffs
- responsive trace console with timeline, payload inspector and findings
- deterministic procurement-agent demo; no API keys required
- Docker image, healthcheck and automated tests

## Architecture

```text
agent application
      │ Python SDK / HTTP
      ▼
 ingestion API ─── SQLite trace store
      │                   │
      ├── risk analyzer   ├── runs / spans / events
      └── replay engine   └── findings / comparisons
                │
                ▼
       investigation console
```

Trust boundaries are visible rather than abstracted away: untrusted prompts and retrieved context are stored separately from tool metadata; the analyzer runs before investigation; potentially destructive tool names and exposed credentials become explicit findings. The demo intentionally contains a blocked payment call and a fake bearer token so the controls are observable.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
flight-recorder
```

In another terminal:

```bash
flight-recorder-demo
```

Open <http://127.0.0.1:8070>. Select spans to inspect inputs, outputs and attributes. Use **Analyze risk** to re-run controls and **Replay run** to create an offline copy and comparison.

## Docker

```bash
docker compose up --build
docker compose exec recorder flight-recorder-demo --endpoint http://127.0.0.1:8070
```

## API example

```python
from flight_recorder.sdk import FlightRecorder

recorder = FlightRecorder()
run_id = recorder.start_run("research agent", {"topic": "agent security"})

with recorder.span(run_id, "web.search", "tool", input={"query": "MCP security"}) as span:
    span["output"] = {"results": 4}

recorder.finish_run(run_id, {"status": "ready"})
```

Interactive API documentation is available at `/docs`.

## Replay semantics

Replay is deliberately deterministic: it copies captured span inputs, outputs, hierarchy, status and timing into a new run. Optional mutations make regression scenarios reproducible. It does not silently spend tokens or execute recorded tools again, which makes it safe for incident investigation.

```bash
curl -X POST http://127.0.0.1:8070/api/runs/RUN_ID/replay \
  -H 'content-type: application/json' \
  -d '{"mutations":{"planner.generate":{"decision":"require review"}}}'
```

## Tests

```bash
pytest -q
```

The suite covers run lifecycle, metrics, risk analysis idempotency, deterministic replay, persisted comparisons, error responses and the UI entry point.

## Scope

The current release is intentionally single-node and local-first. Production extensions would include authenticated ingestion keys, tenant isolation, PostgreSQL/ClickHouse storage, OpenTelemetry ingestion, retention controls and an asynchronous analysis queue.

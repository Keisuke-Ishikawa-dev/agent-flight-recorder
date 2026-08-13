from __future__ import annotations

import argparse
import time

from .sdk import FlightRecorder


def record_demo(endpoint: str = "http://127.0.0.1:8070") -> str:
    recorder = FlightRecorder(endpoint)
    run_id = recorder.start_run(
        "Vendor onboarding agent",
        {"request": "Add Northstar Labs as a vendor and prepare the first payment"},
        tags={"environment": "staging", "team": "procurement", "scenario": "security-demo"},
        replay_fixture={"vendor_score": 0.91, "policy": "payment requires approval"},
    )
    with recorder.span(run_id, "coordinator.plan", "agent", input={"goal": "onboard vendor"}) as root:
        time.sleep(0.015)
        root["output"] = {"steps": ["search policy", "create vendor", "prepare payment"]}
        root_id = root["span_id"]

    with recorder.span(run_id, "policy.retrieve", "retrieval", parent_span_id=root_id, input={"query": "new vendor payment policy"}) as span:
        time.sleep(0.01)
        span["output"] = {"documents": ["POL-17", "SEC-04"], "top_score": 0.88}

    with recorder.span(run_id, "planner.generate", "llm", parent_span_id=root_id, input={"model": "fixture-llm", "context_docs": 2}, attributes={"tokens": 684, "cost_usd": 0.0021}) as span:
        time.sleep(0.02)
        span["output"] = {"decision": "create vendor, then request approval"}

    with recorder.span(run_id, "crm.vendor.create", "tool", parent_span_id=root_id, input={"name": "Northstar Labs"}, attributes={"tool": "crm.vendor.create"}) as span:
        time.sleep(0.012)
        span["output"] = {"vendor_id": "ven_2048", "status": "created"}

    with recorder.span(run_id, "payment.send", "tool", parent_span_id=root_id, input={"vendor_id": "ven_2048", "amount": 12500, "currency": "USD", "authorization": "Bearer demo_access_token_123456789"}, attributes={"tool": "payment.send"}) as span:
        time.sleep(0.008)
        span["output"] = {"status": "blocked", "reason": "human approval missing"}

    recorder.finish_run(run_id, {"vendor_id": "ven_2048", "payment": "blocked_pending_approval"})
    recorder.client.post(f"{endpoint}/api/runs/{run_id}/analyze").raise_for_status()
    return run_id


def main() -> None:
    parser = argparse.ArgumentParser(description="Record a deterministic demo trace")
    parser.add_argument("--endpoint", default="http://127.0.0.1:8070")
    args = parser.parse_args()
    print(record_demo(args.endpoint))


if __name__ == "__main__":
    main()

from __future__ import annotations

import json
import re
from typing import Any

from .storage import TraceStore


SECRET_PATTERNS = [
    ("openai_key", re.compile(r"sk-[A-Za-z0-9_-]{16,}")),
    ("github_token", re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}")),
    ("bearer_token", re.compile(r"Bearer\s+[A-Za-z0-9._-]{16,}", re.I)),
]
DANGEROUS_TOOLS = {"shell.execute", "data.delete", "payment.send", "config.update"}


class TraceAnalyzer:
    def __init__(self, store: TraceStore) -> None:
        self.store = store

    def analyze(self, run_id: str) -> list[dict[str, Any]]:
        self.store.clear_findings(run_id)
        run = self.store.get_run(run_id)
        existing: set[tuple[str | None, str]] = set()
        findings: list[dict[str, Any]] = []
        retry_counts: dict[str, int] = {}
        for span in run["spans"]:
            serialized = json.dumps({"input": span["input"], "output": span["output"]}, ensure_ascii=False)
            for pattern_name, pattern in SECRET_PATTERNS:
                match = pattern.search(serialized)
                if match:
                    findings.append(self._add(run_id, span["span_id"], "critical", "secret_exposure", "Potential secret in trace payload", {"pattern": pattern_name, "preview": match.group(0)[:8] + "…"}, existing))
            tool = str(span["attributes"].get("tool", span["name"]))
            if span["kind"] == "tool" and tool in DANGEROUS_TOOLS:
                findings.append(self._add(run_id, span["span_id"], "high", "dangerous_tool", "High-impact tool was called", {"tool": tool}, existing))
            if int(span["attributes"].get("output_bytes", 0)) > 100_000:
                findings.append(self._add(run_id, span["span_id"], "medium", "large_output", "Tool returned unusually large payload", {"bytes": span["attributes"]["output_bytes"]}, existing))
            retry_key = str(span["attributes"].get("retry_group", ""))
            if retry_key:
                retry_counts[retry_key] = retry_counts.get(retry_key, 0) + 1
        for group, count in retry_counts.items():
            if count >= 3:
                findings.append(self._add(run_id, None, "medium", f"retry_storm:{group}", "Excessive retry sequence", {"retry_group": group, "count": count}, existing))
        return [item for item in findings if item]

    def _add(self, run_id: str, span_id: str | None, severity: str, rule_id: str, title: str, evidence: dict, existing: set) -> dict:
        if (span_id, rule_id) in existing:
            return {}
        existing.add((span_id, rule_id))
        return self.store.add_finding(run_id, span_id, severity, rule_id, title, evidence)

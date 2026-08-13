from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from threading import RLock
from typing import Any
from uuid import uuid4

from .models import EventCreate, RunCreate, RunPatch, SpanCreate


class TraceStore:
    def __init__(self, path: str | Path = "data/flight-recorder.db") -> None:
        path_string = str(path)
        if path_string != ":memory:":
            Path(path_string).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(path_string, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.lock = RLock()
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS runs(run_id TEXT PRIMARY KEY,name TEXT,status TEXT,input TEXT,output TEXT,tags TEXT,replay_fixture TEXT,created_at TEXT,ended_at TEXT);
        CREATE TABLE IF NOT EXISTS spans(span_id TEXT PRIMARY KEY,run_id TEXT,parent_span_id TEXT,kind TEXT,name TEXT,started_at TEXT,ended_at TEXT,status TEXT,input TEXT,output TEXT,attributes TEXT);
        CREATE INDEX IF NOT EXISTS spans_run_idx ON spans(run_id,started_at);
        CREATE TABLE IF NOT EXISTS events(event_id TEXT PRIMARY KEY,run_id TEXT,span_id TEXT,timestamp TEXT,event_type TEXT,payload TEXT);
        CREATE TABLE IF NOT EXISTS findings(finding_id TEXT PRIMARY KEY,run_id TEXT,span_id TEXT,severity TEXT,rule_id TEXT,title TEXT,evidence TEXT,created_at TEXT);
        CREATE TABLE IF NOT EXISTS comparisons(comparison_id TEXT PRIMARY KEY,source_run_id TEXT,target_run_id TEXT,result TEXT,created_at TEXT);
        """)

    @staticmethod
    def dump(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)

    @staticmethod
    def load(value: str | None) -> Any:
        return json.loads(value) if value else {}

    def create_run(self, data: RunCreate) -> dict[str, Any]:
        run_id, now = str(uuid4()), datetime.now(UTC).isoformat()
        with self.lock:
            self.db.execute("INSERT INTO runs VALUES(?,?, 'running',?,?,?, ?,?,NULL)",(run_id,data.name,self.dump(data.input),self.dump({}),self.dump(data.tags),self.dump(data.replay_fixture),now));self.db.commit()
        return self.get_run(run_id)

    def patch_run(self, run_id: str, data: RunPatch) -> dict[str, Any]:
        ended = datetime.now(UTC).isoformat() if data.status != "running" else None
        with self.lock:
            cur=self.db.execute("UPDATE runs SET status=?,output=?,ended_at=? WHERE run_id=?",(data.status,self.dump(data.output),ended,run_id));self.db.commit()
        if not cur.rowcount: raise KeyError(run_id)
        return self.get_run(run_id)

    def add_span(self, run_id: str, data: SpanCreate) -> dict[str, Any]:
        with self.lock:
            self.db.execute("INSERT OR REPLACE INTO spans VALUES(?,?,?,?,?,?,?,?,?,?,?)",(data.span_id,run_id,data.parent_span_id,data.kind,data.name,data.started_at.isoformat(),data.ended_at.isoformat() if data.ended_at else None,data.status,self.dump(data.input),self.dump(data.output),self.dump(data.attributes)));self.db.commit()
        return self.get_span(data.span_id)

    def add_event(self, run_id: str, data: EventCreate) -> dict[str, Any]:
        event_id=str(uuid4())
        with self.lock:
            self.db.execute("INSERT INTO events VALUES(?,?,?,?,?,?)",(event_id,run_id,data.span_id,data.timestamp.isoformat(),data.event_type,self.dump(data.payload)));self.db.commit()
        return {"event_id":event_id,"run_id":run_id,**data.model_dump(mode="json")}

    def add_finding(self, run_id:str,span_id:str|None,severity:str,rule_id:str,title:str,evidence:dict)->dict:
        finding_id,now=str(uuid4()),datetime.now(UTC).isoformat()
        with self.lock:self.db.execute("INSERT INTO findings VALUES(?,?,?,?,?,?,?,?)",(finding_id,run_id,span_id,severity,rule_id,title,self.dump(evidence),now));self.db.commit()
        return {"finding_id":finding_id,"run_id":run_id,"span_id":span_id,"severity":severity,"rule_id":rule_id,"title":title,"evidence":evidence,"created_at":now}

    def clear_findings(self, run_id: str) -> None:
        with self.lock:
            self.db.execute("DELETE FROM findings WHERE run_id=?", (run_id,))
            self.db.commit()

    def save_comparison(self, source_run_id: str, target_run_id: str, result: dict[str, Any]) -> dict[str, Any]:
        comparison_id, now = str(uuid4()), datetime.now(UTC).isoformat()
        with self.lock:
            self.db.execute(
                "INSERT INTO comparisons VALUES(?,?,?,?,?)",
                (comparison_id, source_run_id, target_run_id, self.dump(result), now),
            )
            self.db.commit()
        return {"comparison_id": comparison_id, "created_at": now, **result}

    def list_comparisons(self, run_id: str) -> list[dict[str, Any]]:
        rows = self.db.execute(
            "SELECT * FROM comparisons WHERE source_run_id=? OR target_run_id=? ORDER BY created_at DESC",
            (run_id, run_id),
        ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["result"] = self.load(item["result"])
            result.append(item)
        return result

    def list_runs(self)->list[dict]:return [self._run(r,False) for r in self.db.execute("SELECT * FROM runs ORDER BY created_at DESC").fetchall()]
    def get_run(self,run_id:str)->dict:
        row=self.db.execute("SELECT * FROM runs WHERE run_id=?",(run_id,)).fetchone()
        if not row:raise KeyError(run_id)
        run=self._run(row,True);run["spans"]=[self._span(r) for r in self.db.execute("SELECT * FROM spans WHERE run_id=? ORDER BY started_at",(run_id,))];run["events"]=[self._event(r) for r in self.db.execute("SELECT * FROM events WHERE run_id=? ORDER BY timestamp",(run_id,))];run["findings"]=[self._finding(r) for r in self.db.execute("SELECT * FROM findings WHERE run_id=? ORDER BY created_at",(run_id,))];run["comparisons"]=self.list_comparisons(run_id);return run
    def get_span(self,span_id:str)->dict:return self._span(self.db.execute("SELECT * FROM spans WHERE span_id=?",(span_id,)).fetchone())
    def _run(self,r,detail):
        d=dict(r);[d.__setitem__(k,self.load(d[k])) for k in ("input","output","tags","replay_fixture")];d["metrics"]=self.metrics(d["run_id"]);return d
    def _span(self,r):
        if not r:raise KeyError("span")
        d=dict(r);[d.__setitem__(k,self.load(d[k])) for k in ("input","output","attributes")];return d
    def _event(self,r):d=dict(r);d["payload"]=self.load(d["payload"]);return d
    def _finding(self,r):d=dict(r);d["evidence"]=self.load(d["evidence"]);return d
    def metrics(self,run_id):
        spans=[self._span(r) for r in self.db.execute("SELECT * FROM spans WHERE run_id=?",(run_id,))];durations=[]
        for s in spans:
            if s["ended_at"]:durations.append((datetime.fromisoformat(s["ended_at"])-datetime.fromisoformat(s["started_at"])).total_seconds()*1000)
        return {"spans":len(spans),"llm_calls":sum(s["kind"]=="llm" for s in spans),"tool_calls":sum(s["kind"]=="tool" for s in spans),"errors":sum(s["status"]=="error" for s in spans),"duration_ms":sum(durations),"tokens":sum(int(s["attributes"].get("tokens",0)) for s in spans),"cost_usd":sum(float(s["attributes"].get("cost_usd",0)) for s in spans)}

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class SpanKind(StrEnum):
    AGENT = "agent"
    LLM = "llm"
    TOOL = "tool"
    RETRIEVAL = "retrieval"
    WORKFLOW = "workflow"
    CUSTOM = "custom"


class Status(StrEnum):
    RUNNING = "running"
    COMPLETED = "completed"
    ERROR = "error"


class RunCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    input: dict[str, Any] = Field(default_factory=dict)
    tags: dict[str, str] = Field(default_factory=dict)
    replay_fixture: dict[str, Any] = Field(default_factory=dict)


class RunPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Status
    output: dict[str, Any] = Field(default_factory=dict)


class SpanCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    span_id: str = Field(min_length=1)
    parent_span_id: str | None = None
    kind: SpanKind
    name: str = Field(min_length=1, max_length=200)
    started_at: datetime
    ended_at: datetime | None = None
    status: Status = Status.RUNNING
    input: dict[str, Any] = Field(default_factory=dict)
    output: dict[str, Any] = Field(default_factory=dict)
    attributes: dict[str, Any] = Field(default_factory=dict)


class EventCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    span_id: str | None = None
    timestamp: datetime
    event_type: str = Field(min_length=1)
    payload: dict[str, Any] = Field(default_factory=dict)


class ReplayRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mutations: dict[str, Any] = Field(default_factory=dict)

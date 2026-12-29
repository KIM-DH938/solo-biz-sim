# 런타임 이벤트 인스턴스·미결 선택지·모디파이어·로그 모델을 정의하는 모듈
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class Modifier:
    modifier_id: str
    source: str
    target: str
    op: str  # "mul" | "add"
    value: float
    start_week: int
    end_week: int | None  # None이면 영구


@dataclass
class PendingDecision:
    instance_id: str
    event_id: str
    fired_week: int
    deadline_week: int
    priority: int
    choices: list[str]
    default_choice: str


@dataclass
class ScheduledEvent:
    schedule_id: str
    event_id: str
    fire_week: int
    source_instance_id: str


@dataclass
class EventStat:
    count: int = 0
    last_fired_week: int | None = None


@dataclass
class EventInstance:
    instance_id: str
    event_id: str
    fired_week: int
    status: str  # "FIRED" | "PENDING_DECISION" | "RESOLVED" | "SUPPRESSED"
    choice_id: str | None = None
    resolved_week: int | None = None


@dataclass(frozen=True)
class EventLogEntry:
    week: int
    instance_id: str
    event_id: str
    status: str
    choice_id: str | None = None
    effects: list[dict[str, Any]] = field(default_factory=list)

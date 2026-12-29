# 시뮬레이션 스냅샷·원장·리플레이 저장소 추상 인터페이스를 정의하는 모듈
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from bizsim.core.state.action import WeeklyAction
from bizsim.core.state.company import CompanyState
from bizsim.core.state.events import EventLogEntry
from bizsim.core.state.ledger import LedgerEntry
from bizsim.core.state.report import WeekMetrics, WeekReport


@dataclass(frozen=True)
class RunMetadata:
    run_id: str
    parent_run_id: str | None
    branch_week: int | None
    created_at: str
    seed: int
    scenario_id: str
    config_hash: str
    engine_version: str
    status: str


class RunRepository(ABC):
    """시뮬레이션 런의 스냅샷, 의사결정, 원장, 이벤트를 영속화하는 포트."""

    @abstractmethod
    def create_run(
        self,
        state: CompanyState,
        config_bundle: dict[str, Any],
        created_at: str,
        parent_run_id: str | None = None,
        branch_week: int | None = None,
    ) -> None:
        """새 런과 초기 스냅샷(주차 0 또는 분기 주차)을 저장한다."""

    @abstractmethod
    def save_week(
        self,
        run_id: str,
        action: WeeklyAction,
        state: CompanyState,
        report: WeekReport,
        metrics: WeekMetrics | None,
        ledger_entries: list[LedgerEntry],
        event_log: list[EventLogEntry],
    ) -> None:
        """한 주차의 스냅샷·행동·분개·이벤트·지표를 원자적으로 저장한다."""

    @abstractmethod
    def get_run_metadata(self, run_id: str) -> RunMetadata | None:
        """런 메타데이터를 조회한다."""

    @abstractmethod
    def get_config_bundle(self, run_id: str) -> dict[str, Any]:
        """런에 기록된 원본 설정 번들을 반환한다."""

    @abstractmethod
    def list_runs(self) -> list[RunMetadata]:
        """저장된 모든 런 메타데이터를 반환한다."""

    @abstractmethod
    def load_snapshot(self, run_id: str, week: int | None = None) -> CompanyState:
        """특정 주차(None이면 최신 주차)의 상태 스냅샷을 복원한다."""

    @abstractmethod
    def load_snapshot_hash(self, run_id: str, week: int) -> str:
        """저장된 특정 주차의 state_hash를 조회한다."""

    @abstractmethod
    def load_actions(self, run_id: str, up_to_week: int | None = None) -> list[WeeklyAction]:
        """특정 런의 주차별 행동 목록을 시간순으로 조회한다."""

    @abstractmethod
    def load_ledger(self, run_id: str) -> list[LedgerEntry]:
        """런의 전체 현금 분개 원장을 seq 순으로 조회한다."""

    @abstractmethod
    def load_event_log(self, run_id: str) -> list[EventLogEntry]:
        """런의 전체 이벤트 로그를 조회한다."""

    @abstractmethod
    def load_reports(self, run_id: str) -> list[dict[str, Any]]:
        """런의 주차별 리포트 딕셔너리 목록을 조회한다."""

    @abstractmethod
    def get_cached_narrative(self, run_id: str, week: int, request_hash: str) -> dict[str, Any] | None:
        """캐시된 내러티브 응답을 조회한다(Phase 3 리플레이 무호출 보장)."""

    @abstractmethod
    def save_cached_narrative(
        self,
        run_id: str,
        week: int,
        request_hash: str,
        provider: str,
        response: dict[str, Any],
    ) -> None:
        """내러티브 응답을 캐시에 저장한다."""

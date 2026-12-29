# 특정 주차 되감기(분기 생성)와 결정론적 해시 재현 검증을 담당하는 서비스 모듈
from __future__ import annotations

import datetime as dt

from bizsim.adapters.persistence.sqlite_repo import SqliteRepository
from bizsim.core.config.loader import load_config_from_dicts
from bizsim.core.engine import run_week
from bizsim.core.errors import ReplayMismatchError
from bizsim.core.state.company import CompanyState
from bizsim.core.state.serde import state_hash


class ReplayService:
    """스냅샷 되감기 분기와 전체 이력 결정론 재현 검증을 제공한다."""

    def __init__(self, repository: SqliteRepository) -> None:
        self.repository = repository

    def rewind_and_branch(
        self,
        source_run_id: str,
        target_week: int,
        new_run_id: str | None = None,
        expected_config_hash: str | None = None,
    ) -> CompanyState:
        """원본 런을 변경하지 않고 target_week 스냅샷에서 새 분기 런을 생성한다."""
        meta = self.repository.get_run_metadata(source_run_id)
        if meta is None:
            raise KeyError(f"존재하지 않는 원본 런: {source_run_id}")
        if expected_config_hash is not None and meta.config_hash != expected_config_hash:
            raise ReplayMismatchError(
                f"설정 해시 불일치: 원본={meta.config_hash}, 현재={expected_config_hash}"
            )
        branch_id = new_run_id or f"{source_run_id}-w{target_week:02d}-branch"
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
        self.repository.copy_run_prefix(
            source_run_id=source_run_id,
            new_run_id=branch_id,
            up_to_week=target_week,
            created_at=now_iso,
        )
        return self.repository.load_snapshot(branch_id, week=target_week)

    def verify_determinism(self, run_id: str) -> list[tuple[int, str]]:
        """주차 0 스냅샷부터 모든 액션을 재실행해 주별 state_hash 일치를 검증한다."""
        meta = self.repository.get_run_metadata(run_id)
        if meta is None:
            raise KeyError(f"존재하지 않는 런: {run_id}")
        bundle = self.repository.get_config_bundle(run_id)
        config = load_config_from_dicts(bundle["scenario"], bundle["balance"], bundle["events"])
        if config.config_hash != meta.config_hash:
            raise ReplayMismatchError(
                f"저장된 설정 번들 해시({config.config_hash})가 메타 해시({meta.config_hash})와 다릅니다."
            )

        state = self.repository.load_snapshot(run_id, week=0)
        stored_w0 = self.repository.load_snapshot_hash(run_id, week=0)
        actual_w0 = state_hash(state)
        if actual_w0 != stored_w0:
            raise ReplayMismatchError(f"0주차 해시 불일치: expected={stored_w0}, actual={actual_w0}")

        verified: list[tuple[int, str]] = [(0, actual_w0)]
        actions = self.repository.load_actions(run_id)
        for action in actions:
            result = run_week(state, action, config)
            state = result.new_state
            stored_hash = self.repository.load_snapshot_hash(run_id, week=state.week)
            actual_hash = state_hash(state)
            if actual_hash != stored_hash:
                raise ReplayMismatchError(
                    f"{state.week}주차 해시 불일치: expected={stored_hash}, actual={actual_hash}"
                )
            verified.append((state.week, actual_hash))
        return verified

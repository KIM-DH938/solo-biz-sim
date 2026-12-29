# 파산 원인 체인, 흑자 도산 갭, CCC 및 손실 요인을 분석하는 포스트모템 서비스 모듈
from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from bizsim.core.config.loader import load_config_from_dicts
from bizsim.core.ports.repository import RunRepository
from bizsim.core.scoring import (
    compute_ccc_metrics,
    compute_inventory_cost_value,
    compute_net_worth,
    compute_profitable_bankruptcy_gap,
)
from bizsim.core.state.company import RunStatus


@dataclass(frozen=True)
class PostmortemReport:
    run_id: str
    status: str
    final_week: int
    initial_cash: int
    cash_end: int
    receivables_end: int
    inventory_value_end: int
    net_worth_end: int
    operating_profit_cum: int
    profitable_bankruptcy_gap: int
    is_profitable_bankruptcy: bool
    bankruptcy_summary: dict[str, Any] | None
    ccc_metrics: dict[str, float | None]
    top_outflows_recent_6w: list[tuple[str, int]]
    total_lost_sales: int
    total_ad_wasted: int
    events_fired_count: int


class PostmortemService:
    """종료 또는 진행 중 런의 재무·운영·파산 원인 분석 보고서를 생성한다."""

    def __init__(self, repository: RunRepository) -> None:
        self.repository = repository

    def analyze(self, run_id: str) -> PostmortemReport:
        state = self.repository.load_snapshot(run_id)
        bundle = self.repository.get_config_bundle(run_id)
        config = load_config_from_dicts(bundle["scenario"], bundle["balance"], bundle["events"])
        ledger = self.repository.load_ledger(run_id)
        reports = self.repository.load_reports(run_id)
        events = self.repository.load_event_log(run_id)

        op_cum = state.pnl.operating_profit()
        is_prof_bankrupt = (
            state.status == RunStatus.BANKRUPT
            and op_cum > 0
            and state.ledger.receivables_total() > 0
        )

        # 최근 6주 출금 항목별 합계
        min_week = max(1, state.week - 5)
        outflow_by_type: dict[str, int] = {}
        for entry in ledger:
            if entry.week >= min_week and entry.amount < 0:
                key = entry.type.value
                outflow_by_type[key] = outflow_by_type.get(key, 0) + (-entry.amount)
        top_outflows = sorted(outflow_by_type.items(), key=lambda kv: (-kv[1], kv[0]))

        total_lost = sum(
            (r["sales"]["b2c_lost"] if r.get("sales") else 0) for r in reports
        )
        total_wasted = sum(int(r.get("ad_wasted", 0)) for r in reports)
        fired_cnt = sum(1 for e in events if e.status in ("FIRED", "PENDING_DECISION"))

        bankruptcy_summary = (
            None
            if state.bankruptcy is None
            else {
                "week": state.bankruptcy.week,
                "phase": state.bankruptcy.phase,
                "cause": state.bankruptcy.cause_entry_type.value,
                "cash_after": state.bankruptcy.cash_after,
            }
        )

        return PostmortemReport(
            run_id=run_id,
            status=state.status.value,
            final_week=state.week,
            initial_cash=config.scenario.initial.cash,
            cash_end=state.ledger.cash,
            receivables_end=state.ledger.receivables_total(),
            inventory_value_end=compute_inventory_cost_value(state),
            net_worth_end=compute_net_worth(state, config),
            operating_profit_cum=op_cum,
            profitable_bankruptcy_gap=compute_profitable_bankruptcy_gap(state, config),
            is_profitable_bankruptcy=is_prof_bankrupt,
            bankruptcy_summary=bankruptcy_summary,
            ccc_metrics=compute_ccc_metrics(state, config),
            top_outflows_recent_6w=top_outflows,
            total_lost_sales=total_lost,
            total_ad_wasted=total_wasted,
            events_fired_count=fired_cnt,
        )

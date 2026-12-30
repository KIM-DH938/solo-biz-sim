# 주간 50시간 예산, 필수 운영·CS 강제 차감 및 비례/우선순위 재배분을 담당하는 모듈
from __future__ import annotations

from dataclasses import dataclass

from bizsim.core.config.models import Config
from bizsim.core.state.action import TimeAllocation
from bizsim.core.state.company import CompanyState
from bizsim.core.state.report import TimeAllocationFloat

_OTHER_TASKS: tuple[str, ...] = ("qa", "marketing", "b2b", "automation")


@dataclass(frozen=True)
class TimeBudgetSummary:
    hours_total: float
    forced_ops_hours: float
    forced_cs_hours: float
    allocatable_hours: float


@dataclass(frozen=True)
class ResolvedTimeBudget:
    summary: TimeBudgetSummary
    effective: TimeAllocationFloat
    reduced_by_force: dict[str, float]


def compute_staff_bonus_hours(
    state: CompanyState,
    config: Config,
) -> tuple[float, float, float, float]:
    """재직 중인 팀원이 매주 자동 지원하는 (qa, cs, marketing, b2b) 보너스 시간을 합산한다."""
    qa_b = 0.0
    cs_b = 0.0
    mkt_b = 0.0
    b2b_b = 0.0
    for role_id in state.hired_staff:
        role = config.scenario.get_staff_role(role_id)
        if role is None:
            continue
        qa_b += role.bonus_qa_hours
        cs_b += role.bonus_cs_hours
        mkt_b += role.bonus_marketing_hours
        b2b_b += role.bonus_b2b_hours
    return qa_b, cs_b, mkt_b, b2b_b


def compute_time_budget(
    state: CompanyState,
    time_hours_delta: float,
    config: Config,
) -> TimeBudgetSummary:
    """전주 확정 상태 기준으로 당주 가용 시간과 필수 운영·CS 강제 시간을 산출한다."""
    h_total = max(0.0, float(config.scenario.time.weekly_hours) + time_hours_delta)
    saving = state.automation.saving_rate
    ops_cfg = config.balance.ops
    cs_cfg = config.balance.cs

    h_ops = (ops_cfg.fixed_hours + ops_cfg.hours_per_unit * state.last_week_ops.units_shipped) * (1.0 - saving)
    h_ops = min(h_total, max(0.0, h_ops))
    allocatable = max(0.0, h_total - h_ops)

    _, staff_cs, _, _ = compute_staff_bonus_hours(state, config)
    h_cs_req = max(0.0, state.customer.cs_backlog * cs_cfg.hours_per_ticket * (1.0 - saving) - staff_cs)
    h_cs_forced = min(h_cs_req * cs_cfg.forced_ratio, cs_cfg.forced_cap_hours, allocatable)
    return TimeBudgetSummary(
        hours_total=h_total,
        forced_ops_hours=h_ops,
        forced_cs_hours=h_cs_forced,
        allocatable_hours=allocatable,
    )


def resolve_time_allocation(
    state: CompanyState,
    alloc: TimeAllocation,
    time_hours_delta: float,
    config: Config,
) -> ResolvedTimeBudget:
    """대표의 시간 배분에 CS 강제 차감과 time_lock 축소를 반영해 유효 시간을 산출한다."""
    summary = compute_time_budget(state, time_hours_delta, config)
    eff: dict[str, float] = {
        "qa": float(alloc.qa),
        "cs": float(alloc.cs),
        "marketing": float(alloc.marketing),
        "b2b": float(alloc.b2b),
        "automation": float(alloc.automation),
    }
    reduced: dict[str, float] = {k: 0.0 for k in eff}

    # S6a time_lock 등으로 allocatable이 기존 배분 합보다 줄어든 경우 선축소
    total_alloc = sum(eff.values())
    if total_alloc > summary.allocatable_hours and total_alloc > 0.0:
        excess = total_alloc - summary.allocatable_hours
        for k in eff:
            cut = excess * (eff[k] / total_alloc)
            eff[k] -= cut
            reduced[k] += cut

    # CS 강제 시간 충족 처리
    if eff["cs"] < summary.forced_cs_hours:
        deficit = summary.forced_cs_hours - eff["cs"]
        slack = max(0.0, summary.allocatable_hours - sum(eff.values()))
        need_cut = max(0.0, deficit - slack)

        if need_cut > 0.0:
            others_sum = sum(eff[k] for k in _OTHER_TASKS)
            if others_sum <= need_cut:
                for k in _OTHER_TASKS:
                    reduced[k] += eff[k]
                    eff[k] = 0.0
            elif config.balance.cs.force_reduction == "priority":
                rem = need_cut
                for k in config.balance.cs.force_reduction_order:
                    if rem <= 0.0:
                        break
                    take = min(eff[k], rem)
                    eff[k] -= take
                    reduced[k] += take
                    rem -= take
            else:
                for k in _OTHER_TASKS:
                    cut = need_cut * (eff[k] / others_sum)
                    eff[k] -= cut
                    reduced[k] += cut

        eff["cs"] = min(summary.forced_cs_hours, summary.allocatable_hours)

    return ResolvedTimeBudget(
        summary=summary,
        effective=TimeAllocationFloat(
            qa=eff["qa"],
            cs=eff["cs"],
            marketing=eff["marketing"],
            b2b=eff["b2b"],
            automation=eff["automation"],
        ),
        reduced_by_force=reduced,
    )

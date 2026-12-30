# 향후 N주간의 확정 현금흐름(미수금·고정비·PO잔금·누적부가세)을 예측하는 모듈
from __future__ import annotations

from bizsim.core.config.models import Config
from bizsim.core.money import add_vat
from bizsim.core.state.company import CompanyState
from bizsim.core.systems import tax


def forecast_cash_flows(
    state: CompanyState,
    config: Config,
    horizon: int | None = None,
) -> list[tuple[int, int]]:
    """현재 확정된 스케줄과 고정비·누적 부가세만으로 향후 N주 기말 예상 잔고를 산출한다."""
    n_weeks = config.balance.forecast_weeks if horizon is None else max(1, int(horizon))
    vat_rate = config.scenario.vat.rate

    weekly_fixed_gross = 0
    for fc in config.scenario.fixed_costs_weekly:
        gross, _ = add_vat(fc.amount_net, vat_rate) if fc.vat_applicable else (fc.amount_net, 0)
        weekly_fixed_gross += gross
    if state.automation.weekly_subscription_net > 0:
        sub_gross, _ = (
            add_vat(state.automation.weekly_subscription_net, vat_rate)
            if config.balance.automation.subscription_vat_applicable
            else (state.automation.weekly_subscription_net, 0)
        )
        weekly_fixed_gross += sub_gross
    for role_id in state.hired_staff:
        role = config.scenario.get_staff_role(role_id)
        if role is not None and role.weekly_salary_net > 0:
            weekly_fixed_gross += role.weekly_salary_net

    running_cash = state.ledger.cash
    vat_paid = False
    accrued_vat_payable = max(0, tax.compute_vat_payable(state, config))
    result: list[tuple[int, int]] = []

    end_week = min(config.scenario.horizon_weeks, state.week + n_weeks)
    for w in range(state.week + 1, end_week + 1):
        sched_delta = sum(item.amount for item in state.ledger.schedule if item.due_week == w)
        running_cash += sched_delta - weekly_fixed_gross
        if not vat_paid and w in config.scenario.vat.payment_weeks and accrued_vat_payable > 0:
            running_cash -= accrued_vat_payable
            vat_paid = True
        result.append((w, running_cash))
    return result

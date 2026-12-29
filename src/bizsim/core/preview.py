# 의사결정 전 확정 입출금·강제 시간·입고 예정·선택지 실행가능성을 미리 계산하는 모듈
from __future__ import annotations

from bizsim.core.config.models import Config
from bizsim.core.events.effects import estimate_effects_cash_delta
from bizsim.core.forecast import forecast_cash_flows
from bizsim.core.money import split_vat_inclusive
from bizsim.core.state.company import CompanyState, clone_state
from bizsim.core.state.ledger import EntryType
from bizsim.core.state.report import ChoicePreview, DecisionPreview, WeekPreview
from bizsim.core.systems import cashflow, modifiers, tax, time_budget


def preview_week(state: CompanyState, config: Config) -> WeekPreview:
    """다음 주(state.week + 1)의 확정 재무·재고·시간·선택지 정보를 순수 함수로 산출한다."""
    sim = clone_state(state)
    next_week = sim.week + 1
    sim.week = next_week
    sim.ledger.week_entries = []
    cash_start = sim.ledger.cash

    modifiers.expire_modifiers_and_flags(sim, next_week)

    # S2: 확정 입금
    inflows = cashflow.settle_due_inflows(sim, next_week)

    # S3: 확정 강제 출금
    before_s3 = len(sim.ledger.week_entries)
    cashflow.apply_fixed_costs(sim, next_week, config)
    cashflow.settle_due_mandatory_outflows(sim, next_week, exclude_types=(EntryType.PO_BALANCE,))
    cashflow.settle_due_mandatory_outflows(sim, next_week, include_only_types=(EntryType.PO_BALANCE,))
    tax.settle_vat_if_due(sim, next_week, config)

    mandatory_outflows: list[tuple[EntryType, int]] = [
        (entry.type, -entry.amount)
        for entry in sim.ledger.week_entries[before_s3:]
        if entry.amount < 0
    ]
    cash_after_mandatory = sim.ledger.cash
    threshold = config.scenario.bankruptcy.threshold
    will_bankrupt = cash_after_mandatory < threshold

    # S5 예정 입고 계산
    arrivals: list[str] = []
    arriving_qty = 0
    for po in sim.purchase_orders:
        if po.status == "OPEN" and po.arrival_week == next_week:
            arrivals.append(po.po_id)
            arriving_qty += po.qty
    stock_after_arrival = sim.total_sellable_inventory() + arriving_qty

    # 시간 예산 계산
    time_delta = modifiers.effective_value(sim, "time.weekly_hours_delta", 0.0, config)
    tb = time_budget.compute_time_budget(sim, time_delta, config)

    # D2: 미결 이벤트 선택지별 예상 현금효과 및 실행 가능/차단 여부 산출
    decision_previews: list[DecisionPreview] = []
    ordered_pds = sorted(
        sim.pending_decisions,
        key=lambda d: (d.fired_week, -d.priority, d.instance_id),
    )
    warnings: list[str] = []

    for pd in ordered_pds:
        ev_def = config.events.get_event(pd.event_id)
        if ev_def is None or ev_def.decision is None:
            continue
        raw_choices: list[tuple[str, str, int, bool]] = []
        for ch in ev_def.decision.choices:
            delta = estimate_effects_cash_delta(sim, ch.effects, config)
            affordable = (cash_after_mandatory + delta) >= threshold
            raw_choices.append((ch.id, ch.label, delta, affordable))

        all_bankrupt = not any(item[3] for item in raw_choices)
        choice_previews = [
            ChoicePreview(
                choice_id=cid,
                label=label,
                estimated_cash_delta=delta,
                affordable=affordable,
                blocked_by_cash=(not affordable) and (not all_bankrupt),
            )
            for cid, label, delta, affordable in raw_choices
        ]
        decision_previews.append(
            DecisionPreview(
                instance_id=pd.instance_id,
                event_id=pd.event_id,
                event_name=ev_def.name,
                deadline_week=pd.deadline_week,
                default_choice=pd.default_choice,
                choices=choice_previews,
                all_choices_cause_bankruptcy=all_bankrupt,
            )
        )
        if all_bankrupt:
            warnings.append(
                f"이벤트({ev_def.name})는 어떤 선택지를 골라도 잔고가 음수가 되어 파산할 예정입니다."
            )

    if will_bankrupt:
        warnings.append(
            f"당주 강제 출금 후 예상 현금이 {cash_after_mandatory:,}원으로 파산 임계값({threshold:,}원) 미만입니다."
        )

    # E21: 역마진 경고
    if config.scenario.product.price_includes_vat:
        price_net, _ = split_vat_inclusive(state.price, config.scenario.vat.rate)
    else:
        price_net = state.price
    base_unit_cost = config.scenario.suppliers[0].unit_cost_net
    if price_net < base_unit_cost:
        warnings.append(
            f"현재 순판매가({price_net:,}원)가 기본 제조원가({base_unit_cost:,}원)보다 낮은 역마진 상태입니다."
        )

    forecast = forecast_cash_flows(state, config)

    return WeekPreview(
        week=next_week,
        cash_start=cash_start,
        scheduled_inflows=inflows,
        mandatory_outflows=mandatory_outflows,
        cash_after_mandatory=cash_after_mandatory,
        will_bankrupt_before_decision=will_bankrupt,
        arrivals=arrivals,
        sellable_stock_after_arrival=stock_after_arrival,
        hours_total=tb.hours_total,
        forced_ops_hours=tb.forced_ops_hours,
        forced_cs_hours=tb.forced_cs_hours,
        allocatable_hours=tb.allocatable_hours,
        pending_decisions=decision_previews,
        cash_forecast=forecast,
        warnings=warnings,
    )

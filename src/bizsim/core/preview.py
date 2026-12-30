# 의사결정 전 확정 입출금·강제 시간·입고 예정·선택지 실행가능성을 미리 계산하는 모듈
from __future__ import annotations

from bizsim.core.config.models import Config
from bizsim.core.events.effects import estimate_effects_cash_delta
from bizsim.core.forecast import forecast_cash_flows
from bizsim.core.money import krw, split_vat_inclusive, units
from bizsim.core.rng import RngFactory
from bizsim.core.state.action import WeeklyAction
from bizsim.core.state.company import CompanyState, clone_state
from bizsim.core.state.ledger import EntryType
from bizsim.core.state.report import ActionImpactPreview, ChoicePreview, DecisionPreview, WeekPreview
from bizsim.core.systems import (
    cashflow,
    demand,
    marketing,
    modifiers,
    procurement,
    sales,
    tax,
    time_budget,
)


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
    max_factorable = cashflow.compute_factorable_receivables(sim, config)

    # S3: 확정 강제 출금
    before_s3 = len(sim.ledger.week_entries)
    cashflow.apply_fixed_costs(sim, next_week, config)
    cashflow.apply_staff_payroll(sim, next_week, config)
    cashflow.settle_due_mandatory_outflows(sim, next_week, exclude_types=(EntryType.PO_BALANCE,))
    cashflow.settle_due_mandatory_outflows(sim, next_week, include_only_types=(EntryType.PO_BALANCE,))
    tax.settle_vat_if_due(sim, next_week, config)
    cashflow.apply_overdraft_interest(sim, next_week, config)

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
        max_factorable_amount=max_factorable,
    )


def preview_action_impact(
    state: CompanyState,
    action: WeeklyAction,
    config: Config,
    forecast_horizon: int | None = None,
) -> ActionImpactPreview:
    """초안 의사결정의 기대 수요·재고 소진 주수·QA·광고 효율·예상 손익·현금 궤적을 순수 함수로 시뮬레이션한다."""
    sim = clone_state(state)
    next_week = sim.week + 1
    sim.week = next_week
    sim.ledger.week_entries = []
    pnl_start = sim.pnl.operating_profit()

    modifiers.expire_modifiers_and_flags(sim, next_week)

    # S2 + 빠른정산(팩토링)
    cashflow.settle_due_inflows(sim, next_week)
    fac_gross, fac_fee, fac_net = cashflow.apply_factoring(sim, next_week, action.factoring_amount, config)

    # S3 강제 출금 + 팀원 급여 + 마이너스 한도 이자
    cashflow.apply_fixed_costs(sim, next_week, config)
    cashflow.apply_staff_payroll(sim, next_week, config)
    cashflow.settle_due_mandatory_outflows(sim, next_week, exclude_types=(EntryType.PO_BALANCE,))
    cashflow.settle_due_mandatory_outflows(sim, next_week, include_only_types=(EntryType.PO_BALANCE,))
    tax.settle_vat_if_due(sim, next_week, config)
    cashflow.apply_overdraft_interest(sim, next_week, config)
    cash_after_s3 = sim.ledger.cash

    # S5 도착 예정 PO 가상 입고 (기대 재고/미검수 반영)
    arriving_qty = 0
    for po in sim.purchase_orders:
        if po.status == "OPEN" and po.arrival_week == next_week:
            arriving_qty += po.qty
    defect_mult = modifiers.effective_value(sim, "quality.defect_mult", 1.0, config)
    procurement.receive_arriving_pos(sim, next_week, defect_mult, RngFactory(sim.seed), config)
    stock_after_arrival = sim.total_sellable_inventory()
    uninspected_after_arrival = sum(lot.qty_uninspected for lot in sim.inventory)

    # S6a 이벤트 선택지 예상 현금 반영
    dec_delta = 0
    if action.decisions:
        choice_map = {d.instance_id: d.choice_id for d in action.decisions}
        for pd in sim.pending_decisions:
            cid = choice_map.get(pd.instance_id)
            if cid is None:
                continue
            ev_def = config.events.get_event(pd.event_id)
            if ev_def is None or ev_def.decision is None:
                continue
            for ch in ev_def.decision.choices:
                if ch.id == cid:
                    dec_delta += estimate_effects_cash_delta(sim, ch.effects, config)
                    break
    if dec_delta != 0:
        sim.ledger.cash += dec_delta

    # S6b 가격 및 떨이 프로모션 반영
    if action.price is not None:
        sim.price = action.price
    base_price = sim.price
    promo_cfg = config.balance.promotion
    promo_pct = action.promo_discount_pct if (promo_cfg.enabled and action.promo_discount_pct > 0) else 0
    promo_demand_mult = 1.0
    if promo_pct > 0:
        sim.price = max(
            config.scenario.product.min_price,
            krw(base_price * (1.0 - promo_pct / 100.0)),
        )
        promo_demand_mult = 1.0 + promo_cfg.demand_boost_per_10pct * (promo_pct / 10.0)
    effective_price = sim.price

    # S6c 발주 선금/잔금 스케줄 반영, S6d 광고 집행 및 팀원 채용/해고
    procurement.create_purchase_orders(sim, next_week, action.purchase_orders, config)
    ad_res = marketing.execute_ad_spend(sim, next_week, action.ad_budget, config)
    cashflow.apply_staff_changes(sim, next_week, action.hire_staff, action.fire_staff, config)
    projected_cash_after_voluntary = sim.ledger.cash

    # 당주 이후(next_week+1 .. horizon) 궤적 산출 (next_week 확정 잔고 + 이후 스케줄)
    n_weeks = config.balance.forecast_weeks if forecast_horizon is None else max(1, int(forecast_horizon))
    future_fc = forecast_cash_flows(sim, config, horizon=max(1, n_weeks - 1)) if n_weeks > 1 else []
    simulated_forecast: list[tuple[int, int]] = [(next_week, projected_cash_after_voluntary)]
    for w, bal in future_fc:
        if len(simulated_forecast) < n_weeks:
            simulated_forecast.append((w, bal))

    # S7 시간 및 QA 예상 검수량 (팀원 보너스 시간 반영)
    time_delta = modifiers.effective_value(sim, "time.weekly_hours_delta", 0.0, config)
    tb = time_budget.resolve_time_allocation(sim, action.time, time_delta, config)
    staff_qa, _, staff_mkt, _ = time_budget.compute_staff_bonus_hours(sim, config)
    qa_h_per_unit = config.balance.quality.qa_hours_per_unit
    total_qa_h = tb.effective.qa + staff_qa
    qa_capacity = units(total_qa_h / qa_h_per_unit) if (total_qa_h > 0.0 and qa_h_per_unit > 0.0) else 0
    qa_expected_inspected = min(uninspected_after_arrival, qa_capacity)

    # S9 마케팅 및 기대 B2C 수요(노이즈 없는 기대값 expected_lambda 기준)
    mkt = marketing.update_marketing_state(sim, ad_res.ad_spend_net, tb.effective.marketing + staff_mkt, config)
    demand_mult = modifiers.effective_value(sim, "demand.mult", 1.0, config) * promo_demand_mult
    elasticity_mult = modifiers.effective_value(sim, "demand.elasticity_mult", 1.0, config)
    comp_count = modifiers.effective_value(
        sim, "market.competitor_count", float(sim.market.competitor_count_base), config
    )
    comp_price_idx = modifiers.effective_value(
        sim, "market.competitor_price_index", sim.market.competitor_price_index_base, config
    )
    dem_bd, marginal_roas = demand.compute_b2c_demand(
        state=sim,
        week=next_week,
        ad_units=mkt.ad_units,
        marginal_units_per_krw=mkt.marginal_units_per_krw,
        demand_mult=demand_mult,
        elasticity_mult=elasticity_mult,
        competitor_count=comp_count,
        competitor_price_index=comp_price_idx,
        rng=RngFactory(sim.seed),
        config=config,
    )
    exp_b2c_demand = max(0, units(dem_bd.expected_lambda))

    # S10 기대 출고 및 단위 공헌이익·예상 영업이익
    plan = sales.plan_fulfillment(sim, next_week, exp_b2c_demand, config)
    exp_total_demand = exp_b2c_demand + plan.b2b_requested_total
    weeks_of_supply = (stock_after_arrival / exp_total_demand) if exp_total_demand > 0 else None

    vat_rate = config.scenario.vat.rate
    ch = config.scenario.channel
    if config.scenario.product.price_includes_vat:
        price_net_unit, _ = split_vat_inclusive(effective_price, vat_rate)
    else:
        price_net_unit = effective_price
    fee_unit = krw(effective_price * ch.platform_fee_rate)
    if sim.inventory and stock_after_arrival > 0:
        avg_cost = krw(
            sum(lot.sellable_qty() * lot.unit_cost_net for lot in sim.inventory) / stock_after_arrival
        )
    else:
        avg_cost = config.scenario.suppliers[0].unit_cost_net
    unit_cm = price_net_unit - avg_cost - fee_unit - ch.shipping_cost_per_unit_net

    b2b_rev_net = sum(cp.shipped_qty * cp.contract.unit_price_net for cp in plan.b2b_plans)
    b2c_rev_net = plan.b2c_shipped * price_net_unit
    exp_rev_net = b2b_rev_net + b2c_rev_net

    b2b_ship_cost = plan.b2b_shipped_total * config.balance.b2b.shipping_cost_per_unit_net
    b2c_ship_cost = plan.b2c_shipped * ch.shipping_cost_per_unit_net
    b2c_fee_total = plan.b2c_shipped * fee_unit
    cogs_est = (plan.b2b_shipped_total + plan.b2c_shipped) * avg_cost
    ret_est = krw(b2c_rev_net * config.balance.returns.base_rate)
    op_cost_already_in_sim = pnl_start - sim.pnl.operating_profit()  # S2/S3/S6 순비용(고정비+광고+팩토링수수료+이자)
    exp_op_week = (
        exp_rev_net
        - cogs_est
        - b2c_fee_total
        - b2b_ship_cost
        - b2c_ship_cost
        - ret_est
        - op_cost_already_in_sim
    )

    exp_roas: float | None = None
    if ad_res.ad_spend_gross > 0 and dem_bd.expected_lambda > 0.0:
        denom = dem_bd.base_component + dem_bd.awareness_component + dem_bd.ad_units
        ad_share = (dem_bd.ad_units / denom) if denom > 0.0 else 0.0
        ad_attr_units = plan.b2c_shipped * ad_share
        exp_roas = (ad_attr_units * effective_price) / ad_res.ad_spend_gross

    return ActionImpactPreview(
        week=next_week,
        effective_b2c_price=effective_price,
        promo_discount_pct=promo_pct,
        factoring_gross=fac_gross,
        factoring_fee=fac_fee,
        factoring_net_in=fac_net,
        cash_after_mandatory_with_factoring=cash_after_s3,
        projected_cash_after_voluntary=projected_cash_after_voluntary,
        stock_after_arrival=stock_after_arrival,
        uninspected_after_arrival=uninspected_after_arrival,
        qa_capacity_units=qa_capacity,
        qa_expected_inspected=qa_expected_inspected,
        expected_b2c_demand=exp_b2c_demand,
        expected_b2c_sold=plan.b2c_shipped,
        expected_b2c_lost=plan.b2c_lost,
        expected_b2b_requested=plan.b2b_requested_total,
        expected_b2b_shipped=plan.b2b_shipped_total,
        inventory_weeks_of_supply=weeks_of_supply,
        expected_ad_units=mkt.ad_units,
        expected_roas=exp_roas,
        expected_marginal_roas=marginal_roas if ad_res.ad_spend_gross > 0 else None,
        unit_contribution_margin=unit_cm,
        expected_revenue_net=exp_rev_net,
        expected_operating_profit_week=exp_op_week,
        simulated_forecast=tuple(simulated_forecast),
    )

# 52주 시뮬레이션 초기화(new_game)와 1턴 실행 파이프라인(run_week)을 오케스트레이션하는 엔진 모듈
from __future__ import annotations

from bizsim.core.config.models import Config
from bizsim.core.errors import ActionValidationError, GameOverError, InvariantViolation
from bizsim.core.events import engine as events_engine
from bizsim.core.money import krw
from bizsim.core.rng import RngFactory
from bizsim.core.scoring import compute_net_worth
from bizsim.core.state.action import WeeklyAction
from bizsim.core.state.company import (
    AutomationState,
    B2BState,
    CompanyState,
    CustomerState,
    MarketState,
    MarketingState,
    OpsCarryover,
    PnlAccumulator,
    QualityState,
    RunStatus,
    VatState,
    clone_state,
)
from bizsim.core.state.events import EventLogEntry
from bizsim.core.state.inventory import InventoryLot
from bizsim.core.state.ledger import CashLedger, EntryType
from bizsim.core.state.report import (
    DemandBreakdown,
    NarrativeRequest,
    SalesBreakdown,
    TimeAllocationFloat,
    WeekMetrics,
    WeekReport,
    WeekResult,
)
from bizsim.core.systems import (
    automation,
    b2b,
    cashflow,
    customer,
    demand,
    inventory,
    marketing,
    modifiers,
    procurement,
    quality,
    sales,
    tax,
    time_budget,
)
from bizsim.core.validation import validate_action

ENGINE_VERSION = "0.1.0"
_STRUCTURAL_ERROR_CODES = ("V01", "V02", "V03", "V04", "V06", "V06B")


def new_game(config: Config, seed: int, run_id: str) -> CompanyState:
    """설정과 시드로 주차 0의 초기 CompanyState를 생성한다."""
    init = config.scenario.initial
    initial_lots: list[InventoryLot] = []
    next_lot_seq = 1
    for lot_spec in init.inventory:
        initial_lots.append(
            InventoryLot(
                lot_id=f"lot-{next_lot_seq:04d}",
                po_id=None,
                received_week=0,
                unit_cost_net=lot_spec.unit_cost_net,
                latent_defect_rate=lot_spec.latent_defect_rate,
                qty_uninspected=lot_spec.qty_uninspected,
                qty_inspected_ok=lot_spec.qty_inspected_ok,
                qty_scrapped=0,
            )
        )
        next_lot_seq += 1

    return CompanyState(
        run_id=run_id,
        scenario_id=config.scenario.scenario_id,
        config_hash=config.config_hash,
        engine_version=ENGINE_VERSION,
        seed=int(seed),
        week=0,
        status=RunStatus.RUNNING,
        bankruptcy=None,
        ledger=CashLedger(cash=init.cash),
        pnl=PnlAccumulator(),
        vat=VatState(),
        price=config.scenario.product.initial_price,
        inventory=initial_lots,
        purchase_orders=[],
        b2b=B2BState(),
        quality=QualityState(),
        customer=CustomerState(
            rating=init.rating,
            review_count=init.review_count,
            review_count_exact=float(init.review_count),
            cs_backlog=0,
            cs_backlog_age_weeks=0,
        ),
        marketing=MarketingState(adstock=0.0, awareness=init.awareness),
        automation=AutomationState(),
        market=MarketState(
            competitor_count_base=init.competitor_count,
            competitor_price_index_base=init.competitor_price_index,
        ),
        last_week_ops=OpsCarryover(units_shipped=0),
        next_lot_seq=next_lot_seq,
    )


def _assert_invariants(state: CompanyState, cash_start: int) -> None:
    """회계·스케줄·재고 핵심 불변식을 검사해 위반 시 즉시 예외를 발생시킨다."""
    delta = sum(e.amount for e in state.ledger.week_entries)
    if state.ledger.cash != cash_start + delta:
        raise InvariantViolation(
            f"원장 합계 불일치: cash={state.ledger.cash}, expected={cash_start + delta}"
        )
    for item in state.ledger.schedule:
        if item.due_week < state.week + 1:
            raise InvariantViolation(
                f"미처리 과거 스케줄 잔존: {item.flow_id} due_week={item.due_week} (현재 week={state.week})"
            )
    for lot in state.inventory:
        if lot.qty_uninspected < 0 or lot.qty_inspected_ok < 0 or lot.qty_scrapped < 0:
            raise InvariantViolation(f"음수 재고 감지: {lot.lot_id}")


def _build_week_result(
    state: CompanyState,
    config: Config,
    cash_start: int,
    pnl_start: int,
    rating_start: float,
    cs_backlog_start: int,
    eff_hours: TimeAllocationFloat,
    hours_reduced: dict[str, float],
    demand_bd: DemandBreakdown | None,
    sales_bd: SalesBreakdown | None,
    roas: float | None,
    marginal_roas: float | None,
    ad_spend_actual: int,
    ad_wasted: int,
    events_fired: list[str],
    events_suppressed: list[str],
    warnings: list[str],
    event_log: list[EventLogEntry],
    narrative_requests: list[NarrativeRequest],
) -> WeekResult:
    _assert_invariants(state, cash_start)
    op_cum = state.pnl.operating_profit()
    op_week = op_cum - pnl_start
    report = WeekReport(
        week=state.week,
        status=state.status.value,
        cash_start=cash_start,
        cash_end=state.ledger.cash,
        operating_profit_week=op_week,
        operating_profit_cum=op_cum,
        receivables_end=state.ledger.receivables_total(),
        inventory_units_end=state.total_sellable_inventory(),
        net_worth_end=compute_net_worth(state, config),
        effective_hours=eff_hours,
        hours_reduced_by_force=hours_reduced,
        demand=demand_bd,
        sales=sales_bd,
        roas=roas,
        marginal_roas=marginal_roas,
        ad_spend_actual=ad_spend_actual,
        ad_wasted=ad_wasted,
        rating_start=rating_start,
        rating_end=state.customer.rating,
        cs_backlog_start=cs_backlog_start,
        cs_backlog_end=state.customer.cs_backlog,
        events_fired=events_fired,
        events_suppressed=events_suppressed,
        warnings=warnings,
        narrative_requests=narrative_requests,
    )
    return WeekResult(
        new_state=state,
        report=report,
        ledger_entries=list(state.ledger.week_entries),
        event_log=event_log,
    )


def run_week(state: CompanyState, action: WeeklyAction, config: Config) -> WeekResult:
    """1주(S0~S14) 파이프라인을 순수 함수로 실행하고 새 상태와 리포트를 반환한다."""
    # S0: 사전 검증
    if state.status != RunStatus.RUNNING:
        raise GameOverError(f"이미 종료된 게임({state.status.value})에서는 턴을 진행할 수 없습니다.")

    issues = validate_action(state, action, config)
    structural_errors = [
        it for it in issues if it.severity == "error" and it.code in _STRUCTURAL_ERROR_CODES
    ]
    if structural_errors:
        raise ActionValidationError(structural_errors)

    s = clone_state(state)
    # S1: 주차 개시
    week = s.week + 1
    s.week = week
    s.ledger.week_entries = []
    rng = RngFactory(s.seed)

    cash_start = s.ledger.cash
    pnl_start = s.pnl.operating_profit()
    rating_start = s.customer.rating
    cs_backlog_start = s.customer.cs_backlog
    zero_hours = TimeAllocationFloat(0.0, 0.0, 0.0, 0.0, 0.0)
    warnings: list[str] = []
    event_log: list[EventLogEntry] = []

    modifiers.expire_modifiers_and_flags(s, week)

    # S2: 만기 입금 정산 및 긴급 미수금 빠른정산(팩토링)
    cashflow.settle_due_inflows(s, week)
    if action.factoring_amount > 0:
        fac_gross, fac_fee, _ = cashflow.apply_factoring(s, week, action.factoring_amount, config)
        if fac_gross > 0:
            warnings.append(
                f"미수금 빠른정산 {fac_gross:,}원 조기 현금화 완료 (수수료 {fac_fee:,}원 차감)."
            )

    # S3: 강제 출금 (① 고정비/구독료 ② 팀원 급여 ③ 배송비 등 만기 지급금 ④ PO 잔금 ⑤ 반기 부가세 ⑥ 마이너스 이자)
    cashflow.apply_fixed_costs(s, week, config)
    cashflow.apply_staff_payroll(s, week, config)
    cashflow.settle_due_mandatory_outflows(s, week, exclude_types=(EntryType.PO_BALANCE,))
    cashflow.settle_due_mandatory_outflows(s, week, include_only_types=(EntryType.PO_BALANCE,))
    tax.settle_vat_if_due(s, week, config)
    od_interest = cashflow.apply_overdraft_interest(s, week, config)
    if od_interest > 0:
        warnings.append(f"긴급 마이너스 한도 사용으로 주간 이자 {od_interest:,}원이 부과되었습니다.")

    # B1: 파산 판정 #1 (강제 출금 직후)
    if cashflow.check_bankruptcy(s, week, "S3_MANDATORY_OUTFLOW", config):
        return _build_week_result(
            state=s,
            config=config,
            cash_start=cash_start,
            pnl_start=pnl_start,
            rating_start=rating_start,
            cs_backlog_start=cs_backlog_start,
            eff_hours=zero_hours,
            hours_reduced={},
            demand_bd=None,
            sales_bd=None,
            roas=None,
            marginal_roas=None,
            ad_spend_actual=0,
            ad_wasted=0,
            events_fired=[],
            events_suppressed=[],
            warnings=warnings,
            event_log=event_log,
            narrative_requests=[],
        )

    # S5: 도착 PO 입고
    defect_mult = modifiers.effective_value(s, "quality.defect_mult", 1.0, config)
    procurement.receive_arriving_pos(s, week, defect_mult, rng, config)

    # S6a: 미결 이벤트 선택지 해소
    dec_logs, dec_warnings, bankrupt_dec = events_engine.resolve_pending_decisions(
        state=s,
        week=week,
        responses=action.decisions,
        rng=rng,
        config=config,
    )
    event_log.extend(dec_logs)
    warnings.extend(dec_warnings)

    # B2 (선택지 비용으로 즉시 파산)
    if bankrupt_dec or cashflow.check_bankruptcy(s, week, "S6_DECISION", config):
        return _build_week_result(
            state=s,
            config=config,
            cash_start=cash_start,
            pnl_start=pnl_start,
            rating_start=rating_start,
            cs_backlog_start=cs_backlog_start,
            eff_hours=zero_hours,
            hours_reduced={},
            demand_bd=None,
            sales_bd=None,
            roas=None,
            marginal_roas=None,
            ad_spend_actual=0,
            ad_wasted=0,
            events_fired=[],
            events_suppressed=[],
            warnings=warnings,
            event_log=event_log,
            narrative_requests=[],
        )

    # S6b: 판매가 변경
    if action.price is not None:
        s.price = action.price

    # S6c: 자발적 발주 (선금 잔액 부족 시 거부 + 경고, 파산 아님)
    _, po_warnings = procurement.create_purchase_orders(s, week, action.purchase_orders, config)
    warnings.extend(po_warnings)

    # S6d: 광고비 집행 (품절 자동중지 / 잔액 부족 축소) & S6e: 팀원 채용·해고
    ad_res = marketing.execute_ad_spend(s, week, action.ad_budget, config)
    warnings.extend(ad_res.warnings)
    if action.hire_staff or action.fire_staff:
        staff_warnings = cashflow.apply_staff_changes(
            s, week, action.hire_staff, action.fire_staff, config
        )
        warnings.extend(staff_warnings)

    # B2 재확인
    if cashflow.check_bankruptcy(s, week, "S6_DECISION", config):
        return _build_week_result(
            state=s,
            config=config,
            cash_start=cash_start,
            pnl_start=pnl_start,
            rating_start=rating_start,
            cs_backlog_start=cs_backlog_start,
            eff_hours=zero_hours,
            hours_reduced={},
            demand_bd=None,
            sales_bd=None,
            roas=None,
            marginal_roas=None,
            ad_spend_actual=ad_res.ad_spend_gross,
            ad_wasted=0,
            events_fired=[],
            events_suppressed=[],
            warnings=warnings,
            event_log=event_log,
            narrative_requests=[],
        )

    # S7: 시간 예산 확정 (강제 운영·CS 차감 및 비례/우선순위 감액 + 팀원 보너스 시간)
    time_delta = modifiers.effective_value(s, "time.weekly_hours_delta", 0.0, config)
    tb = time_budget.resolve_time_allocation(s, action.time, time_delta, config)
    staff_qa, staff_cs, staff_mkt, staff_b2b = time_budget.compute_staff_bonus_hours(s, config)

    # S8: 품질 검수
    quality.run_qa_inspection(s, week, tb.effective.qa + staff_qa, config)

    # S9: 마케팅·수요·B2B 연산 (재고 떨이 프로모션 일시 할인 반영)
    mkt = marketing.update_marketing_state(s, ad_res.ad_spend_net, tb.effective.marketing + staff_mkt, config)
    saved_base_price = s.price
    promo_cfg = config.balance.promotion
    promo_pct = action.promo_discount_pct if (promo_cfg.enabled and action.promo_discount_pct > 0) else 0
    promo_demand_mult = 1.0
    if promo_pct > 0:
        s.price = max(
            config.scenario.product.min_price,
            krw(saved_base_price * (1.0 - promo_pct / 100.0)),
        )
        promo_demand_mult = 1.0 + promo_cfg.demand_boost_per_10pct * (promo_pct / 10.0)
        warnings.append(f"당주 재고 떨이 프로모션(-{promo_pct}%) 적용: 실효 판매가 {s.price:,}원.")

    demand_mult = modifiers.effective_value(s, "demand.mult", 1.0, config) * promo_demand_mult
    elasticity_mult = modifiers.effective_value(s, "demand.elasticity_mult", 1.0, config)
    comp_count = modifiers.effective_value(
        s, "market.competitor_count", float(s.market.competitor_count_base), config
    )
    comp_price_idx = modifiers.effective_value(
        s, "market.competitor_price_index", s.market.competitor_price_index_base, config
    )
    dem_bd, marginal_roas = demand.compute_b2c_demand(
        state=s,
        week=week,
        ad_units=mkt.ad_units,
        marginal_units_per_krw=mkt.marginal_units_per_krw,
        demand_mult=demand_mult,
        elasticity_mult=elasticity_mult,
        competitor_count=comp_count,
        competitor_price_index=comp_price_idx,
        rng=rng,
        config=config,
    )
    b2b.update_b2b_pipeline(s, week, tb.effective.b2b + staff_b2b, rng, config)

    # S10: 재고 배분 및 FIFO 출고 → 매출·미수금·부가세·수수료·3PL 물류비 기장
    plan = sales.plan_fulfillment(s, week, dem_bd.final_demand, config)
    b2b_dispatch = inventory.dispatch_fifo(s, plan.b2b_shipped_total, config)
    b2c_dispatch = inventory.dispatch_fifo(s, plan.b2c_shipped, config)
    lag_delta = int(round(modifiers.effective_value(s, "channel.settlement_lag_delta", 0.0, config)))
    sales_out = sales.record_sales(
        state=s,
        week=week,
        plan=plan,
        b2b_cogs=b2b_dispatch.cogs,
        b2c_cogs=b2c_dispatch.cogs,
        b2c_defects_shipped=b2c_dispatch.expected_defects,
        settlement_lag_delta=lag_delta,
        ad_spend_gross=ad_res.ad_spend_gross,
        ad_units=mkt.ad_units,
        demand=dem_bd,
        config=config,
    )
    # 1주 프로모션 종료 후 기본 판매가 원복 및 과도한 떨이 시 브랜드 희석 반영
    if promo_pct > 0:
        s.price = saved_base_price
        if promo_pct >= promo_cfg.heavy_discount_threshold_pct and promo_cfg.heavy_discount_rating_delta != 0.0:
            r_cfg = config.balance.reputation
            s.customer.rating = max(
                r_cfg.rating_min,
                min(r_cfg.rating_max, s.customer.rating + promo_cfg.heavy_discount_rating_delta),
            )
    if sales_out.restock_qty > 0:
        inventory.restock_returned(s, sales_out.restock_qty)
    warnings.extend(sales_out.warnings)

    # S11: 사후 상태 갱신 (품질 누적, CS 백로그·이월 페널티, 평점, 자동화, 롤링 이력)
    sold_total = b2b_dispatch.shipped_total + b2c_dispatch.shipped_total
    uninspected_sold = b2b_dispatch.shipped_uninspected + b2c_dispatch.shipped_uninspected
    defects_shipped = b2b_dispatch.expected_defects + b2c_dispatch.expected_defects
    s.quality.uninspected_sold_cum += uninspected_sold
    s.quality.defects_shipped_cum += defects_shipped

    cs_mult = modifiers.effective_value(s, "cs.ticket_mult", 1.0, config)
    cust_out = customer.update_customer_state(
        state=s,
        sold_total=sold_total,
        defects_shipped=defects_shipped,
        cs_hours_effective=tb.effective.cs + staff_cs,
        cs_ticket_mult=cs_mult,
        config=config,
    )
    automation.update_automation(s, tb.effective.automation, config)

    week_metrics = WeekMetrics(
        week=week,
        demand_b2c=dem_bd.final_demand,
        sold_b2c=b2c_dispatch.shipped_total,
        sold_b2b=b2b_dispatch.shipped_total,
        lost_sales=plan.b2c_lost,
        uninspected_sold=uninspected_sold,
        defects_shipped=defects_shipped,
        revenue_gross=sales_out.breakdown.revenue_gross_b2c,
        ad_spend=ad_res.ad_spend_gross,
        ad_wasted=sales_out.ad_wasted,
        cs_tickets_new=cust_out.tickets_new,
        forced_hours=tb.summary.forced_ops_hours + tb.summary.forced_cs_hours,
    )
    s.history.append(week_metrics)
    if len(s.history) > config.balance.history_window:
        s.history = s.history[-config.balance.history_window :]
    s.last_week_ops.units_shipped = sold_total

    # S12: 이벤트 평가 및 즉시 효과 적용 (+ B3 파산 판정)
    fired_ids, suppressed_ids, ev_logs, bankrupt_ev = events_engine.evaluate_week_events(
        state=s,
        week=week,
        rng=rng,
        config=config,
    )
    event_log.extend(ev_logs)

    # S13: 52주차 종료 판정 (미결 선택지 기본값 자동 적용)
    if not bankrupt_ev and week >= config.scenario.horizon_weeks and s.status == RunStatus.RUNNING:
        if s.pending_decisions:
            end_logs, end_warnings, bankrupt_end = events_engine.resolve_pending_decisions(
                state=s,
                week=week,
                responses=(),
                rng=rng,
                config=config,
                force_all_defaults=True,
            )
            event_log.extend(end_logs)
            warnings.extend(end_warnings)
            bankrupt_ev = bankrupt_ev or bankrupt_end
        if not bankrupt_ev and s.status == RunStatus.RUNNING:
            s.status = RunStatus.COMPLETED

    # UI/Phase 3가 사용할 내러티브 요청 메타데이터만 생성 (core는 어댑터 호출 안 함)
    narrative_requests: list[NarrativeRequest] = []
    if sold_total > 0:
        narrative_requests.append(
            NarrativeRequest(
                kind="reviews",
                week=week,
                payload={
                    "product_name": config.scenario.product.name,
                    "rating": s.customer.rating,
                    "sold_units": sold_total,
                    "defects_shipped": defects_shipped,
                    "cs_backlog": s.customer.cs_backlog,
                },
            )
        )
    if fired_ids:
        narrative_requests.append(
            NarrativeRequest(
                kind="market_news",
                week=week,
                payload={
                    "product_name": config.scenario.product.name,
                    "events_fired": list(fired_ids),
                    "competitor_count": int(round(comp_count)),
                    "price": s.price,
                },
            )
        )

    return _build_week_result(
        state=s,
        config=config,
        cash_start=cash_start,
        pnl_start=pnl_start,
        rating_start=rating_start,
        cs_backlog_start=cs_backlog_start,
        eff_hours=tb.effective,
        hours_reduced=tb.reduced_by_force,
        demand_bd=dem_bd,
        sales_bd=sales_out.breakdown,
        roas=sales_out.roas,
        marginal_roas=marginal_roas,
        ad_spend_actual=ad_res.ad_spend_gross,
        ad_wasted=sales_out.ad_wasted,
        events_fired=fired_ids,
        events_suppressed=suppressed_ids,
        warnings=warnings,
        event_log=event_log,
        narrative_requests=narrative_requests,
    )

# B2B·B2C 재고 배분 계획과 매출·미수금·부가세·수수료·3PL 물류비 기장을 담당하는 모듈
from __future__ import annotations

from dataclasses import dataclass

from bizsim.core.config.models import Config
from bizsim.core.money import add_vat, krw, split_vat_inclusive, units
from bizsim.core.state.company import B2BContract, CompanyState
from bizsim.core.state.ledger import EntryType, FlowClass
from bizsim.core.state.report import DemandBreakdown, SalesBreakdown
from bizsim.core.systems import cashflow


@dataclass(frozen=True)
class ContractFulfillmentPlan:
    contract: B2BContract
    requested_qty: int
    shipped_qty: int
    shortfall_qty: int


@dataclass(frozen=True)
class FulfillmentPlan:
    b2b_plans: list[ContractFulfillmentPlan]
    b2b_requested_total: int
    b2b_shipped_total: int
    b2b_shortfall_total: int
    b2c_demand: int
    b2c_shipped: int
    b2c_lost: int


@dataclass(frozen=True)
class SalesRecordOutcome:
    breakdown: SalesBreakdown
    roas: float | None
    ad_wasted: int
    warnings: list[str]
    restock_qty: int = 0


def plan_fulfillment(
    state: CompanyState,
    week: int,
    b2c_demand: int,
    config: Config,
) -> FulfillmentPlan:
    """우선순위(b2b_first / b2c_first)에 따라 B2B 계약과 B2C 수요의 출고 수량을 배분한다."""
    stock = state.total_sellable_inventory()
    active_contracts = [
        c
        for c in state.b2b.contracts
        if c.status == "ACTIVE" and c.start_week <= week <= c.end_week
    ]
    b2b_plans: list[ContractFulfillmentPlan] = []

    if config.balance.b2b.fulfillment_priority == "b2c_first":
        b2c_shipped = min(b2c_demand, stock)
        rem_stock = stock - b2c_shipped
        for c in active_contracts:
            req = c.qty_per_week
            ship = min(req, rem_stock)
            rem_stock -= ship
            b2b_plans.append(ContractFulfillmentPlan(c, req, ship, req - ship))
    else:
        rem_stock = stock
        for c in active_contracts:
            req = c.qty_per_week
            ship = min(req, rem_stock)
            rem_stock -= ship
            b2b_plans.append(ContractFulfillmentPlan(c, req, ship, req - ship))
        b2c_shipped = min(b2c_demand, rem_stock)

    b2b_req_total = sum(p.requested_qty for p in b2b_plans)
    b2b_ship_total = sum(p.shipped_qty for p in b2b_plans)
    b2b_short_total = sum(p.shortfall_qty for p in b2b_plans)
    b2c_lost = b2c_demand - b2c_shipped

    return FulfillmentPlan(
        b2b_plans=b2b_plans,
        b2b_requested_total=b2b_req_total,
        b2b_shipped_total=b2b_ship_total,
        b2b_shortfall_total=b2b_short_total,
        b2c_demand=b2c_demand,
        b2c_shipped=b2c_shipped,
        b2c_lost=b2c_lost,
    )


def record_sales(
    state: CompanyState,
    week: int,
    plan: FulfillmentPlan,
    b2b_cogs: int,
    b2c_cogs: int,
    b2c_defects_shipped: float,
    settlement_lag_delta: int,
    ad_spend_gross: int,
    ad_units: float,
    demand: DemandBreakdown,
    config: Config,
) -> SalesRecordOutcome:
    """확정 출고 수량에 대해 매출·미수금·부가세·수수료·물류비·B2C 반품·B2B 위약금을 기록한다."""
    vat_rate = config.scenario.vat.rate
    ch = config.scenario.channel
    b_cfg = config.balance.b2b
    ret_cfg = config.balance.returns
    warnings: list[str] = []

    # 1. B2B 매출, 화물 물류비 및 납품 부족 페널티
    rev_gross_b2b = 0
    rev_net_b2b = 0
    shipping_net = 0
    for cp in plan.b2b_plans:
        if cp.shipped_qty > 0:
            net = cp.shipped_qty * cp.contract.unit_price_net
            gross, out_vat = add_vat(net, vat_rate)
            rev_net_b2b += net
            rev_gross_b2b += gross
            state.pnl.revenue_net += net
            state.vat.output_vat_accrued += out_vat
            cashflow.schedule(
                state=state,
                created_week=week,
                due_week=week + cp.contract.payment_lag_weeks,
                amount=gross,
                entry_type=EntryType.B2B_SETTLEMENT_IN,
                flow_class=FlowClass.INFLOW,
                ref_id=f"b2b-{cp.contract.contract_id}-w{week:02d}",
                offsettable=True,
                vat_amount=0,
            )
            b2b_ship_net = cp.shipped_qty * b_cfg.shipping_cost_per_unit_net
            if b2b_ship_net > 0:
                b2b_ship_gross, b2b_ship_vat = add_vat(b2b_ship_net, vat_rate)
                shipping_net += b2b_ship_net
                state.pnl.shipping += b2b_ship_net
                cashflow.schedule(
                    state=state,
                    created_week=week,
                    due_week=week + ch.shipping_payment_lag_weeks,
                    amount=-b2b_ship_gross,
                    entry_type=EntryType.SHIPPING,
                    flow_class=FlowClass.MANDATORY,
                    ref_id=f"ship-b2b-{cp.contract.contract_id}-w{week:02d}",
                    offsettable=False,
                    vat_amount=b2b_ship_vat,
                )
        if cp.shortfall_qty > 0:
            penalty = cp.shortfall_qty * b_cfg.shortfall_penalty_per_unit
            cp.contract.shortfall_strikes += 1
            if penalty > 0:
                _, rem = cashflow.offset_receivables(state, penalty)
                if rem > 0:
                    cashflow.schedule(
                        state=state,
                        created_week=week,
                        due_week=week + 1,
                        amount=-rem,
                        entry_type=EntryType.EVENT_COST,
                        flow_class=FlowClass.MANDATORY,
                        ref_id=f"b2b-pen-{cp.contract.contract_id}-w{week:02d}",
                    )
                state.pnl.event_costs += penalty
            warnings.append(
                f"B2B 계약({cp.contract.contract_id}) 납품 부족 {cp.shortfall_qty}개, 위약금 {penalty:,}원 발생."
            )
            if cp.contract.shortfall_strikes >= b_cfg.max_strikes:
                cp.contract.status = "CANCELLED"
                warnings.append(f"B2B 계약({cp.contract.contract_id})이 납품 부족 누적으로 해지되었습니다.")

    # 2. B2C 매출, 기본·불량 반품, 수수료, 3PL 물류·택배비, 정산 스케줄
    rev_gross_b2c = 0
    rev_net_b2c = 0
    fee_net = 0
    b2c_cogs_final = b2c_cogs
    restock_qty = 0
    if plan.b2c_shipped > 0:
        if config.scenario.product.price_includes_vat:
            rev_gross_b2c = plan.b2c_shipped * state.price
            rev_net_b2c, out_vat_b2c = split_vat_inclusive(rev_gross_b2c, vat_rate)
        else:
            rev_net_b2c = plan.b2c_shipped * state.price
            rev_gross_b2c, out_vat_b2c = add_vat(rev_net_b2c, vat_rate)

        fee_base = krw(rev_gross_b2c * ch.platform_fee_rate)
        if ch.fee_rate_excludes_vat:
            fee_net = fee_base
            fee_gross, fee_vat = add_vat(fee_net, vat_rate)
        else:
            fee_gross = fee_base
            fee_net, fee_vat = split_vat_inclusive(fee_gross, vat_rate)

        receivable = rev_gross_b2c - fee_gross

        # B2C 기본 반품률 + 출고 불량 연동 반품 손실 처리
        returned_qty = min(
            plan.b2c_shipped,
            units(plan.b2c_shipped * ret_cfg.base_rate + b2c_defects_shipped * ret_cfg.defect_return_rate),
        )
        if returned_qty > 0:
            if config.scenario.product.price_includes_vat:
                ret_gross = returned_qty * state.price
                ret_net, ret_vat = split_vat_inclusive(ret_gross, vat_rate)
            else:
                ret_net = returned_qty * state.price
                ret_gross, ret_vat = add_vat(ret_net, vat_rate)

            if ch.fee_refunded_on_return:
                ret_fee_base = krw(ret_gross * ch.platform_fee_rate)
                if ch.fee_rate_excludes_vat:
                    ret_fee_net = ret_fee_base
                    ret_fee_gross, ret_fee_vat = add_vat(ret_fee_net, vat_rate)
                else:
                    ret_fee_gross = ret_fee_base
                    ret_fee_net, ret_fee_vat = split_vat_inclusive(ret_fee_gross, vat_rate)
                receivable = max(0, receivable - max(0, ret_gross - ret_fee_gross))
                fee_net -= ret_fee_net
                fee_vat -= ret_fee_vat
            else:
                receivable = max(0, receivable - ret_gross)

            out_vat_b2c -= ret_vat
            state.pnl.refunds_net += ret_net

            ret_ship_net = returned_qty * ret_cfg.round_trip_shipping_net
            if ret_ship_net > 0:
                ret_ship_gross, ret_ship_vat = add_vat(ret_ship_net, vat_rate)
                shipping_net += ret_ship_net
                state.pnl.shipping += ret_ship_net
                cashflow.schedule(
                    state=state,
                    created_week=week,
                    due_week=week + ch.shipping_payment_lag_weeks,
                    amount=-ret_ship_gross,
                    entry_type=EntryType.SHIPPING,
                    flow_class=FlowClass.MANDATORY,
                    ref_id=f"ship-ret-w{week:02d}-b2c",
                    offsettable=False,
                    vat_amount=ret_ship_vat,
                )

            recovered = min(returned_qty, units(returned_qty * ret_cfg.resale_recovery_ratio))
            scrapped = returned_qty - recovered
            avg_unit_cost = krw(b2c_cogs / plan.b2c_shipped)
            canceled_cogs = min(b2c_cogs, returned_qty * avg_unit_cost)
            b2c_cogs_final = b2c_cogs - canceled_cogs
            state.pnl.write_offs += scrapped * avg_unit_cost
            restock_qty = recovered

        effective_lag = max(0, ch.settlement_lag_weeks + int(settlement_lag_delta))
        due_week = week + effective_lag
        if effective_lag == 0:
            cashflow.post(
                state=state,
                week=week,
                phase="S10_SALES",
                entry_type=EntryType.SETTLEMENT_IN,
                amount=receivable,
                ref_id=f"sale-w{week:02d}-b2c",
                memo="B2C 즉시 정산",
            )
            state.vat.input_vat_accrued += fee_vat
        else:
            cashflow.schedule(
                state=state,
                created_week=week,
                due_week=due_week,
                amount=receivable,
                entry_type=EntryType.SETTLEMENT_IN,
                flow_class=FlowClass.INFLOW,
                ref_id=f"sale-w{week:02d}-b2c",
                offsettable=True,
                vat_amount=fee_vat,
            )

        b2c_ship_net = plan.b2c_shipped * ch.shipping_cost_per_unit_net
        if b2c_ship_net > 0:
            shipping_gross, shipping_vat = add_vat(b2c_ship_net, vat_rate)
            shipping_net += b2c_ship_net
            state.pnl.shipping += b2c_ship_net
            cashflow.schedule(
                state=state,
                created_week=week,
                due_week=week + ch.shipping_payment_lag_weeks,
                amount=-shipping_gross,
                entry_type=EntryType.SHIPPING,
                flow_class=FlowClass.MANDATORY,
                ref_id=f"ship-w{week:02d}-b2c",
                offsettable=False,
                vat_amount=shipping_vat,
            )

        state.pnl.revenue_net += rev_net_b2c
        state.pnl.platform_fees += fee_net
        state.vat.output_vat_accrued += out_vat_b2c

    total_cogs = b2b_cogs + b2c_cogs_final
    state.pnl.cogs += total_cogs

    # 3. ROAS 및 품절로 인한 광고 낭비액 산출
    roas: float | None = None
    ad_wasted = 0
    if ad_spend_gross > 0:
        if plan.b2c_demand > 0 and plan.b2c_lost > 0:
            ad_wasted = krw(ad_spend_gross * (plan.b2c_lost / plan.b2c_demand))
        denom = demand.base_component + demand.awareness_component + ad_units
        if plan.b2c_shipped > 0 and denom > 0.0:
            ad_share = ad_units / denom
            ad_attr_rev = plan.b2c_shipped * ad_share * state.price
            roas = ad_attr_rev / ad_spend_gross
        else:
            roas = 0.0

    breakdown = SalesBreakdown(
        b2b_requested=plan.b2b_requested_total,
        b2b_shipped=plan.b2b_shipped_total,
        b2b_shortfall=plan.b2b_shortfall_total,
        b2c_demand=plan.b2c_demand,
        b2c_sold=plan.b2c_shipped,
        b2c_lost=plan.b2c_lost,
        revenue_gross_b2c=rev_gross_b2c,
        revenue_net_b2c=rev_net_b2c,
        revenue_gross_b2b=rev_gross_b2b,
        revenue_net_b2b=rev_net_b2b,
        cogs=total_cogs,
        platform_fee_net=fee_net,
        shipping_net=shipping_net,
    )
    return SalesRecordOutcome(
        breakdown=breakdown,
        roas=roas,
        ad_wasted=ad_wasted,
        warnings=warnings,
        restock_qty=restock_qty,
    )

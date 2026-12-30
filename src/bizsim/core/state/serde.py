# 상태·행동·리포트의 결정론적 직렬화와 상태 해시 산출을 담당하는 모듈
from __future__ import annotations

import hashlib
import json
from typing import Any

from bizsim.core.state.action import (
    DecisionResponse,
    NegotiatedTerms,
    PurchaseOrderRequest,
    TimeAllocation,
    WeeklyAction,
)
from bizsim.core.state.company import (
    AutomationState,
    B2BContract,
    B2BState,
    BankruptcyInfo,
    CompanyState,
    CustomerState,
    FlagValue,
    MarketState,
    MarketingState,
    OpsCarryover,
    PnlAccumulator,
    QualityState,
    RunStatus,
    VatState,
)
from bizsim.core.state.events import EventLogEntry, EventStat, Modifier, PendingDecision, ScheduledEvent
from bizsim.core.state.inventory import InventoryLot, PurchaseOrder
from bizsim.core.state.ledger import CashLedger, EntryType, FlowClass, LedgerEntry, ScheduledCashFlow
from bizsim.core.state.report import WeekMetrics, WeekReport


def state_to_dict(state: CompanyState) -> dict[str, Any]:
    """CompanyState를 JSON 직렬화 가능한 딕셔너리로 변환한다."""
    return {
        "run_id": state.run_id,
        "scenario_id": state.scenario_id,
        "config_hash": state.config_hash,
        "engine_version": state.engine_version,
        "seed": int(state.seed),
        "week": int(state.week),
        "status": state.status.value,
        "bankruptcy": (
            None
            if state.bankruptcy is None
            else {
                "week": int(state.bankruptcy.week),
                "phase": state.bankruptcy.phase,
                "cause_entry_type": state.bankruptcy.cause_entry_type.value,
                "cash_after": int(state.bankruptcy.cash_after),
            }
        ),
        "ledger": {
            "cash": int(state.ledger.cash),
            "next_seq": int(state.ledger.next_seq),
            "schedule": [
                {
                    "flow_id": f.flow_id,
                    "created_week": int(f.created_week),
                    "due_week": int(f.due_week),
                    "amount": int(f.amount),
                    "type": f.type.value,
                    "flow_class": f.flow_class.value,
                    "ref_id": f.ref_id,
                    "offsettable": bool(f.offsettable),
                    "vat_amount": int(f.vat_amount),
                }
                for f in state.ledger.schedule
            ],
            "week_entries": [
                {
                    "seq": int(e.seq),
                    "week": int(e.week),
                    "phase": e.phase,
                    "type": e.type.value,
                    "amount": int(e.amount),
                    "balance_after": int(e.balance_after),
                    "ref_id": e.ref_id,
                    "memo": e.memo,
                }
                for e in state.ledger.week_entries
            ],
        },
        "pnl": {
            "revenue_net": int(state.pnl.revenue_net),
            "event_gains": int(state.pnl.event_gains),
            "cogs": int(state.pnl.cogs),
            "platform_fees": int(state.pnl.platform_fees),
            "shipping": int(state.pnl.shipping),
            "ad_spend": int(state.pnl.ad_spend),
            "fixed_costs": int(state.pnl.fixed_costs),
            "refunds_net": int(state.pnl.refunds_net),
            "write_offs": int(state.pnl.write_offs),
            "event_costs": int(state.pnl.event_costs),
        },
        "vat": {
            "output_vat_accrued": int(state.vat.output_vat_accrued),
            "input_vat_accrued": int(state.vat.input_vat_accrued),
            "paid_history": [[int(w), int(amt)] for w, amt in state.vat.paid_history],
        },
        "price": int(state.price),
        "inventory": [
            {
                "lot_id": lot.lot_id,
                "po_id": lot.po_id,
                "received_week": int(lot.received_week),
                "unit_cost_net": int(lot.unit_cost_net),
                "latent_defect_rate": float(lot.latent_defect_rate),
                "qty_uninspected": int(lot.qty_uninspected),
                "qty_inspected_ok": int(lot.qty_inspected_ok),
                "qty_scrapped": int(lot.qty_scrapped),
            }
            for lot in state.inventory
        ],
        "purchase_orders": [
            {
                "po_id": po.po_id,
                "supplier_id": po.supplier_id,
                "ordered_week": int(po.ordered_week),
                "qty": int(po.qty),
                "unit_cost_net": int(po.unit_cost_net),
                "total_net": int(po.total_net),
                "total_vat": int(po.total_vat),
                "deposit_amount": int(po.deposit_amount),
                "balance_amount": int(po.balance_amount),
                "deposit_vat": int(po.deposit_vat),
                "balance_vat": int(po.balance_vat),
                "arrival_week": int(po.arrival_week),
                "status": po.status,
                "delay_weeks": int(po.delay_weeks),
                "negotiated_ref": po.negotiated_ref,
                "balance_flow_id": po.balance_flow_id,
            }
            for po in state.purchase_orders
        ],
        "b2b": {
            "pipeline": float(state.b2b.pipeline),
            "contracts": [
                {
                    "contract_id": c.contract_id,
                    "start_week": int(c.start_week),
                    "end_week": int(c.end_week),
                    "qty_per_week": int(c.qty_per_week),
                    "unit_price_net": int(c.unit_price_net),
                    "payment_lag_weeks": int(c.payment_lag_weeks),
                    "shortfall_strikes": int(c.shortfall_strikes),
                    "status": c.status,
                }
                for c in state.b2b.contracts
            ],
        },
        "quality": {
            "uninspected_sold_cum": int(state.quality.uninspected_sold_cum),
            "defects_shipped_cum": float(state.quality.defects_shipped_cum),
        },
        "customer": {
            "rating": float(state.customer.rating),
            "review_count": int(state.customer.review_count),
            "review_count_exact": float(state.customer.review_count_exact),
            "cs_backlog": int(state.customer.cs_backlog),
            "cs_backlog_age_weeks": int(state.customer.cs_backlog_age_weeks),
        },
        "marketing": {
            "adstock": float(state.marketing.adstock),
            "awareness": float(state.marketing.awareness),
        },
        "automation": {
            "hours_cum": float(state.automation.hours_cum),
            "level": int(state.automation.level),
            "saving_rate": float(state.automation.saving_rate),
            "weekly_subscription_net": int(state.automation.weekly_subscription_net),
        },
        "market": {
            "competitor_count_base": int(state.market.competitor_count_base),
            "competitor_price_index_base": float(state.market.competitor_price_index_base),
        },
        "last_week_ops": {"units_shipped": int(state.last_week_ops.units_shipped)},
        "modifiers": [
            {
                "modifier_id": m.modifier_id,
                "source": m.source,
                "target": m.target,
                "op": m.op,
                "value": float(m.value),
                "start_week": int(m.start_week),
                "end_week": None if m.end_week is None else int(m.end_week),
            }
            for m in state.modifiers
        ],
        "pending_decisions": [
            {
                "instance_id": d.instance_id,
                "event_id": d.event_id,
                "fired_week": int(d.fired_week),
                "deadline_week": int(d.deadline_week),
                "priority": int(d.priority),
                "choices": list(d.choices),
                "default_choice": d.default_choice,
            }
            for d in state.pending_decisions
        ],
        "scheduled_events": [
            {
                "schedule_id": s.schedule_id,
                "event_id": s.event_id,
                "fire_week": int(s.fire_week),
                "source_instance_id": s.source_instance_id,
            }
            for s in state.scheduled_events
        ],
        "event_stats": {
            k: {"count": int(v.count), "last_fired_week": None if v.last_fired_week is None else int(v.last_fired_week)}
            for k, v in sorted(state.event_stats.items())
        },
        "flags": {
            k: {"value": int(v.value), "expires_week": None if v.expires_week is None else int(v.expires_week)}
            for k, v in sorted(state.flags.items())
        },
        "history": [metrics_to_dict(m) for m in state.history],
        "hired_staff": list(state.hired_staff),
        "next_po_seq": int(state.next_po_seq),
        "next_lot_seq": int(state.next_lot_seq),
        "next_flow_seq": int(state.next_flow_seq),
        "next_contract_seq": int(state.next_contract_seq),
        "next_modifier_seq": int(state.next_modifier_seq),
        "next_scheduled_event_seq": int(state.next_scheduled_event_seq),
    }


def state_from_dict(data: dict[str, Any]) -> CompanyState:
    """딕셔너리에서 CompanyState를 복원한다(금액 필드는 정수 강제)."""
    b_raw = data.get("bankruptcy")
    bankruptcy = (
        None
        if b_raw is None
        else BankruptcyInfo(
            week=int(b_raw["week"]),
            phase=str(b_raw["phase"]),
            cause_entry_type=EntryType(b_raw["cause_entry_type"]),
            cash_after=int(b_raw["cash_after"]),
        )
    )
    l_raw = data["ledger"]
    ledger = CashLedger(
        cash=int(l_raw["cash"]),
        next_seq=int(l_raw["next_seq"]),
        schedule=[
            ScheduledCashFlow(
                flow_id=str(f["flow_id"]),
                created_week=int(f["created_week"]),
                due_week=int(f["due_week"]),
                amount=int(f["amount"]),
                type=EntryType(f["type"]),
                flow_class=FlowClass(f["flow_class"]),
                ref_id=str(f["ref_id"]),
                offsettable=bool(f.get("offsettable", False)),
                vat_amount=int(f.get("vat_amount", 0)),
            )
            for f in l_raw["schedule"]
        ],
        week_entries=[
            LedgerEntry(
                seq=int(e["seq"]),
                week=int(e["week"]),
                phase=str(e["phase"]),
                type=EntryType(e["type"]),
                amount=int(e["amount"]),
                balance_after=int(e["balance_after"]),
                ref_id=e.get("ref_id"),
                memo=str(e["memo"]),
            )
            for e in l_raw["week_entries"]
        ],
    )
    p_raw = data["pnl"]
    pnl = PnlAccumulator(
        revenue_net=int(p_raw["revenue_net"]),
        event_gains=int(p_raw.get("event_gains", 0)),
        cogs=int(p_raw["cogs"]),
        platform_fees=int(p_raw["platform_fees"]),
        shipping=int(p_raw["shipping"]),
        ad_spend=int(p_raw["ad_spend"]),
        fixed_costs=int(p_raw["fixed_costs"]),
        refunds_net=int(p_raw["refunds_net"]),
        write_offs=int(p_raw["write_offs"]),
        event_costs=int(p_raw["event_costs"]),
    )
    v_raw = data["vat"]
    vat = VatState(
        output_vat_accrued=int(v_raw["output_vat_accrued"]),
        input_vat_accrued=int(v_raw["input_vat_accrued"]),
        paid_history=[(int(w), int(amt)) for w, amt in v_raw["paid_history"]],
    )
    inventory = [
        InventoryLot(
            lot_id=str(lot["lot_id"]),
            po_id=lot.get("po_id"),
            received_week=int(lot["received_week"]),
            unit_cost_net=int(lot["unit_cost_net"]),
            latent_defect_rate=float(lot["latent_defect_rate"]),
            qty_uninspected=int(lot["qty_uninspected"]),
            qty_inspected_ok=int(lot["qty_inspected_ok"]),
            qty_scrapped=int(lot.get("qty_scrapped", 0)),
        )
        for lot in data["inventory"]
    ]
    purchase_orders = [
        PurchaseOrder(
            po_id=str(po["po_id"]),
            supplier_id=str(po["supplier_id"]),
            ordered_week=int(po["ordered_week"]),
            qty=int(po["qty"]),
            unit_cost_net=int(po["unit_cost_net"]),
            total_net=int(po["total_net"]),
            total_vat=int(po["total_vat"]),
            deposit_amount=int(po["deposit_amount"]),
            balance_amount=int(po["balance_amount"]),
            deposit_vat=int(po["deposit_vat"]),
            balance_vat=int(po["balance_vat"]),
            arrival_week=int(po["arrival_week"]),
            status=str(po["status"]),
            delay_weeks=int(po.get("delay_weeks", 0)),
            negotiated_ref=po.get("negotiated_ref"),
            balance_flow_id=po.get("balance_flow_id"),
        )
        for po in data["purchase_orders"]
    ]
    b2b_raw = data["b2b"]
    b2b = B2BState(
        pipeline=float(b2b_raw["pipeline"]),
        contracts=[
            B2BContract(
                contract_id=str(c["contract_id"]),
                start_week=int(c["start_week"]),
                end_week=int(c["end_week"]),
                qty_per_week=int(c["qty_per_week"]),
                unit_price_net=int(c["unit_price_net"]),
                payment_lag_weeks=int(c["payment_lag_weeks"]),
                shortfall_strikes=int(c["shortfall_strikes"]),
                status=str(c["status"]),
            )
            for c in b2b_raw["contracts"]
        ],
    )
    q_raw = data["quality"]
    quality = QualityState(
        uninspected_sold_cum=int(q_raw["uninspected_sold_cum"]),
        defects_shipped_cum=float(q_raw["defects_shipped_cum"]),
    )
    c_raw = data["customer"]
    customer = CustomerState(
        rating=float(c_raw["rating"]),
        review_count=int(c_raw["review_count"]),
        review_count_exact=float(c_raw["review_count_exact"]),
        cs_backlog=int(c_raw["cs_backlog"]),
        cs_backlog_age_weeks=int(c_raw["cs_backlog_age_weeks"]),
    )
    m_raw = data["marketing"]
    marketing = MarketingState(adstock=float(m_raw["adstock"]), awareness=float(m_raw["awareness"]))
    a_raw = data["automation"]
    automation = AutomationState(
        hours_cum=float(a_raw["hours_cum"]),
        level=int(a_raw["level"]),
        saving_rate=float(a_raw["saving_rate"]),
        weekly_subscription_net=int(a_raw["weekly_subscription_net"]),
    )
    mk_raw = data["market"]
    market = MarketState(
        competitor_count_base=int(mk_raw["competitor_count_base"]),
        competitor_price_index_base=float(mk_raw["competitor_price_index_base"]),
    )
    ops = OpsCarryover(units_shipped=int(data["last_week_ops"]["units_shipped"]))
    modifiers = [
        Modifier(
            modifier_id=str(m["modifier_id"]),
            source=str(m["source"]),
            target=str(m["target"]),
            op=str(m["op"]),
            value=float(m["value"]),
            start_week=int(m["start_week"]),
            end_week=None if m["end_week"] is None else int(m["end_week"]),
        )
        for m in data["modifiers"]
    ]
    pending_decisions = [
        PendingDecision(
            instance_id=str(d["instance_id"]),
            event_id=str(d["event_id"]),
            fired_week=int(d["fired_week"]),
            deadline_week=int(d["deadline_week"]),
            priority=int(d["priority"]),
            choices=[str(x) for x in d["choices"]],
            default_choice=str(d["default_choice"]),
        )
        for d in data["pending_decisions"]
    ]
    scheduled_events = [
        ScheduledEvent(
            schedule_id=str(s["schedule_id"]),
            event_id=str(s["event_id"]),
            fire_week=int(s["fire_week"]),
            source_instance_id=str(s["source_instance_id"]),
        )
        for s in data["scheduled_events"]
    ]
    event_stats = {
        str(k): EventStat(
            count=int(v["count"]),
            last_fired_week=None if v["last_fired_week"] is None else int(v["last_fired_week"]),
        )
        for k, v in data["event_stats"].items()
    }
    flags = {
        str(k): FlagValue(
            value=int(v["value"]),
            expires_week=None if v["expires_week"] is None else int(v["expires_week"]),
        )
        for k, v in data["flags"].items()
    }
    history = [metrics_from_dict(m) for m in data["history"]]

    return CompanyState(
        run_id=str(data["run_id"]),
        scenario_id=str(data["scenario_id"]),
        config_hash=str(data["config_hash"]),
        engine_version=str(data["engine_version"]),
        seed=int(data["seed"]),
        week=int(data["week"]),
        status=RunStatus(data["status"]),
        bankruptcy=bankruptcy,
        ledger=ledger,
        pnl=pnl,
        vat=vat,
        price=int(data["price"]),
        inventory=inventory,
        purchase_orders=purchase_orders,
        b2b=b2b,
        quality=quality,
        customer=customer,
        marketing=marketing,
        automation=automation,
        market=market,
        last_week_ops=ops,
        modifiers=modifiers,
        pending_decisions=pending_decisions,
        scheduled_events=scheduled_events,
        event_stats=event_stats,
        flags=flags,
        history=history,
        hired_staff=[str(s) for s in data.get("hired_staff", [])],
        next_po_seq=int(data["next_po_seq"]),
        next_lot_seq=int(data["next_lot_seq"]),
        next_flow_seq=int(data["next_flow_seq"]),
        next_contract_seq=int(data["next_contract_seq"]),
        next_modifier_seq=int(data["next_modifier_seq"]),
        next_scheduled_event_seq=int(data["next_scheduled_event_seq"]),
    )


def metrics_to_dict(m: WeekMetrics) -> dict[str, Any]:
    return {
        "week": int(m.week),
        "demand_b2c": int(m.demand_b2c),
        "sold_b2c": int(m.sold_b2c),
        "sold_b2b": int(m.sold_b2b),
        "lost_sales": int(m.lost_sales),
        "uninspected_sold": int(m.uninspected_sold),
        "defects_shipped": float(m.defects_shipped),
        "revenue_gross": int(m.revenue_gross),
        "ad_spend": int(m.ad_spend),
        "ad_wasted": int(m.ad_wasted),
        "cs_tickets_new": int(m.cs_tickets_new),
        "forced_hours": float(m.forced_hours),
    }


def metrics_from_dict(data: dict[str, Any]) -> WeekMetrics:
    return WeekMetrics(
        week=int(data["week"]),
        demand_b2c=int(data["demand_b2c"]),
        sold_b2c=int(data["sold_b2c"]),
        sold_b2b=int(data["sold_b2b"]),
        lost_sales=int(data["lost_sales"]),
        uninspected_sold=int(data["uninspected_sold"]),
        defects_shipped=float(data["defects_shipped"]),
        revenue_gross=int(data["revenue_gross"]),
        ad_spend=int(data["ad_spend"]),
        ad_wasted=int(data["ad_wasted"]),
        cs_tickets_new=int(data["cs_tickets_new"]),
        forced_hours=float(data["forced_hours"]),
    )


def action_to_dict(action: WeeklyAction) -> dict[str, Any]:
    return {
        "week": int(action.week),
        "time": {
            "qa": int(action.time.qa),
            "cs": int(action.time.cs),
            "marketing": int(action.time.marketing),
            "b2b": int(action.time.b2b),
            "automation": int(action.time.automation),
        },
        "price": None if action.price is None else int(action.price),
        "ad_budget": int(action.ad_budget),
        "purchase_orders": [
            {
                "supplier_id": po.supplier_id,
                "qty": int(po.qty),
                "negotiated_terms": (
                    None
                    if po.negotiated_terms is None
                    else {
                        "unit_cost_net": int(po.negotiated_terms.unit_cost_net),
                        "lead_time_weeks": int(po.negotiated_terms.lead_time_weeks),
                        "ref_id": po.negotiated_terms.ref_id,
                    }
                ),
            }
            for po in action.purchase_orders
        ],
        "decisions": [
            {"instance_id": d.instance_id, "choice_id": d.choice_id} for d in action.decisions
        ],
        "factoring_amount": int(action.factoring_amount),
        "promo_discount_pct": int(action.promo_discount_pct),
        "hire_staff": list(action.hire_staff),
        "fire_staff": list(action.fire_staff),
    }


def action_from_dict(data: dict[str, Any]) -> WeeklyAction:
    t = data["time"]
    pos = tuple(
        PurchaseOrderRequest(
            supplier_id=str(p["supplier_id"]),
            qty=int(p["qty"]),
            negotiated_terms=(
                None
                if p.get("negotiated_terms") is None
                else NegotiatedTerms(
                    unit_cost_net=int(p["negotiated_terms"]["unit_cost_net"]),
                    lead_time_weeks=int(p["negotiated_terms"]["lead_time_weeks"]),
                    ref_id=str(p["negotiated_terms"]["ref_id"]),
                )
            ),
        )
        for p in data.get("purchase_orders", [])
    )
    decs = tuple(
        DecisionResponse(instance_id=str(d["instance_id"]), choice_id=str(d["choice_id"]))
        for d in data.get("decisions", [])
    )
    return WeeklyAction(
        week=int(data["week"]),
        time=TimeAllocation(
            qa=int(t["qa"]),
            cs=int(t["cs"]),
            marketing=int(t["marketing"]),
            b2b=int(t["b2b"]),
            automation=int(t["automation"]),
        ),
        price=None if data.get("price") is None else int(data["price"]),
        ad_budget=int(data.get("ad_budget", 0)),
        purchase_orders=pos,
        decisions=decs,
        factoring_amount=int(data.get("factoring_amount", 0)),
        promo_discount_pct=int(data.get("promo_discount_pct", 0)),
        hire_staff=tuple(str(s) for s in data.get("hire_staff", [])),
        fire_staff=tuple(str(s) for s in data.get("fire_staff", [])),
    )


def report_to_dict(report: WeekReport) -> dict[str, Any]:
    return {
        "week": int(report.week),
        "status": report.status,
        "cash_start": int(report.cash_start),
        "cash_end": int(report.cash_end),
        "operating_profit_week": int(report.operating_profit_week),
        "operating_profit_cum": int(report.operating_profit_cum),
        "receivables_end": int(report.receivables_end),
        "inventory_units_end": int(report.inventory_units_end),
        "net_worth_end": int(report.net_worth_end),
        "effective_hours": {
            "qa": float(report.effective_hours.qa),
            "cs": float(report.effective_hours.cs),
            "marketing": float(report.effective_hours.marketing),
            "b2b": float(report.effective_hours.b2b),
            "automation": float(report.effective_hours.automation),
        },
        "hours_reduced_by_force": {k: float(v) for k, v in report.hours_reduced_by_force.items()},
        "demand": None
        if report.demand is None
        else {
            "base_component": float(report.demand.base_component),
            "awareness_component": float(report.demand.awareness_component),
            "ad_units": float(report.demand.ad_units),
            "price_mult": float(report.demand.price_mult),
            "rating_mult": float(report.demand.rating_mult),
            "competition_mult": float(report.demand.competition_mult),
            "seasonality_mult": float(report.demand.seasonality_mult),
            "event_mult": float(report.demand.event_mult),
            "expected_lambda": float(report.demand.expected_lambda),
            "noise_factor": float(report.demand.noise_factor),
            "final_demand": int(report.demand.final_demand),
        },
        "sales": None
        if report.sales is None
        else {
            "b2b_requested": int(report.sales.b2b_requested),
            "b2b_shipped": int(report.sales.b2b_shipped),
            "b2b_shortfall": int(report.sales.b2b_shortfall),
            "b2c_demand": int(report.sales.b2c_demand),
            "b2c_sold": int(report.sales.b2c_sold),
            "b2c_lost": int(report.sales.b2c_lost),
            "revenue_gross_b2c": int(report.sales.revenue_gross_b2c),
            "revenue_net_b2c": int(report.sales.revenue_net_b2c),
            "revenue_gross_b2b": int(report.sales.revenue_gross_b2b),
            "revenue_net_b2b": int(report.sales.revenue_net_b2b),
            "cogs": int(report.sales.cogs),
            "platform_fee_net": int(report.sales.platform_fee_net),
            "shipping_net": int(report.sales.shipping_net),
        },
        "roas": None if report.roas is None else float(report.roas),
        "marginal_roas": None if report.marginal_roas is None else float(report.marginal_roas),
        "ad_spend_actual": int(report.ad_spend_actual),
        "ad_wasted": int(report.ad_wasted),
        "rating_start": float(report.rating_start),
        "rating_end": float(report.rating_end),
        "cs_backlog_start": int(report.cs_backlog_start),
        "cs_backlog_end": int(report.cs_backlog_end),
        "events_fired": list(report.events_fired),
        "events_suppressed": list(report.events_suppressed),
        "warnings": list(report.warnings),
        "narrative_requests": [
            {"kind": r.kind, "week": int(r.week), "payload": r.payload}
            for r in report.narrative_requests
        ],
    }


def event_log_to_dict(entry: EventLogEntry) -> dict[str, Any]:
    return {
        "week": int(entry.week),
        "instance_id": entry.instance_id,
        "event_id": entry.event_id,
        "status": entry.status,
        "choice_id": entry.choice_id,
        "effects": entry.effects,
    }


def canonical_json(obj: Any) -> str:
    """키 정렬과 고정 구분자로 정규화된 JSON 문자열을 생성한다."""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def state_hash(state: CompanyState) -> str:
    """CompanyState의 결정론적 SHA-256 해시를 반환한다."""
    raw = canonical_json(state_to_dict(state))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()

# 기업 전체 상태(CompanyState) 및 하위 도메인 상태 모델을 정의하는 모듈
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from bizsim.core.state.events import EventStat, Modifier, PendingDecision, ScheduledEvent
from bizsim.core.state.inventory import InventoryLot, PurchaseOrder
from bizsim.core.state.ledger import CashLedger, EntryType, ScheduledCashFlow
from bizsim.core.state.report import WeekMetrics


class RunStatus(str, Enum):
    RUNNING = "RUNNING"
    BANKRUPT = "BANKRUPT"
    COMPLETED = "COMPLETED"


@dataclass(frozen=True)
class BankruptcyInfo:
    week: int
    phase: str
    cause_entry_type: EntryType
    cash_after: int


@dataclass
class PnlAccumulator:
    """발생주의 누적 손익 (D1: 모든 항목은 반드시 VAT 제외 순매출·순비용 기준)."""

    revenue_net: int = 0
    event_gains: int = 0
    cogs: int = 0
    platform_fees: int = 0
    shipping: int = 0
    ad_spend: int = 0
    fixed_costs: int = 0
    refunds_net: int = 0
    write_offs: int = 0
    event_costs: int = 0

    def operating_profit(self) -> int:
        return (
            self.revenue_net
            + self.event_gains
            - self.cogs
            - self.platform_fees
            - self.shipping
            - self.ad_spend
            - self.fixed_costs
            - self.refunds_net
            - self.write_offs
            - self.event_costs
        )


@dataclass
class VatState:
    output_vat_accrued: int = 0
    input_vat_accrued: int = 0
    paid_history: list[tuple[int, int]] = field(default_factory=list)


@dataclass
class QualityState:
    uninspected_sold_cum: int = 0
    defects_shipped_cum: float = 0.0


@dataclass
class CustomerState:
    rating: float = 4.3
    review_count: int = 0
    review_count_exact: float = 0.0
    cs_backlog: int = 0
    cs_backlog_age_weeks: int = 0


@dataclass
class MarketingState:
    adstock: float = 0.0
    awareness: float = 0.0


@dataclass
class AutomationState:
    hours_cum: float = 0.0
    level: int = 0
    saving_rate: float = 0.0
    weekly_subscription_net: int = 0


@dataclass
class MarketState:
    competitor_count_base: int = 3
    competitor_price_index_base: float = 1.0


@dataclass
class B2BContract:
    contract_id: str
    start_week: int
    end_week: int
    qty_per_week: int
    unit_price_net: int
    payment_lag_weeks: int
    shortfall_strikes: int = 0
    status: str = "ACTIVE"  # "ACTIVE" | "CANCELLED" | "DONE"


@dataclass
class B2BState:
    pipeline: float = 0.0
    contracts: list[B2BContract] = field(default_factory=list)


@dataclass
class OpsCarryover:
    units_shipped: int = 0


@dataclass
class FlagValue:
    value: int
    expires_week: int | None = None


@dataclass
class CompanyState:
    run_id: str
    scenario_id: str
    config_hash: str
    engine_version: str
    seed: int
    week: int
    status: RunStatus
    bankruptcy: BankruptcyInfo | None

    ledger: CashLedger
    pnl: PnlAccumulator
    vat: VatState

    price: int
    inventory: list[InventoryLot]
    purchase_orders: list[PurchaseOrder]
    b2b: B2BState
    quality: QualityState
    customer: CustomerState
    marketing: MarketingState
    automation: AutomationState
    market: MarketState
    last_week_ops: OpsCarryover

    modifiers: list[Modifier] = field(default_factory=list)
    pending_decisions: list[PendingDecision] = field(default_factory=list)
    scheduled_events: list[ScheduledEvent] = field(default_factory=list)
    event_stats: dict[str, EventStat] = field(default_factory=dict)
    flags: dict[str, FlagValue] = field(default_factory=dict)
    history: list[WeekMetrics] = field(default_factory=list)
    hired_staff: list[str] = field(default_factory=list)

    # 결정론적 ID 발급용 단조 시퀀스
    next_po_seq: int = 1
    next_lot_seq: int = 1
    next_flow_seq: int = 1
    next_contract_seq: int = 1
    next_modifier_seq: int = 1
    next_scheduled_event_seq: int = 1

    def total_sellable_inventory(self) -> int:
        return sum(lot.sellable_qty() for lot in self.inventory)


def clone_state(state: CompanyState) -> CompanyState:
    """copy.deepcopy 대신 고속 명시적 복제로 불변성(순수 함수)을 보장한다."""
    ledger = CashLedger(
        cash=state.ledger.cash,
        next_seq=state.ledger.next_seq,
        schedule=[
            ScheduledCashFlow(
                flow_id=f.flow_id,
                created_week=f.created_week,
                due_week=f.due_week,
                amount=f.amount,
                type=f.type,
                flow_class=f.flow_class,
                ref_id=f.ref_id,
                offsettable=f.offsettable,
                vat_amount=f.vat_amount,
            )
            for f in state.ledger.schedule
        ],
        week_entries=list(state.ledger.week_entries),
    )
    pnl = PnlAccumulator(
        revenue_net=state.pnl.revenue_net,
        event_gains=state.pnl.event_gains,
        cogs=state.pnl.cogs,
        platform_fees=state.pnl.platform_fees,
        shipping=state.pnl.shipping,
        ad_spend=state.pnl.ad_spend,
        fixed_costs=state.pnl.fixed_costs,
        refunds_net=state.pnl.refunds_net,
        write_offs=state.pnl.write_offs,
        event_costs=state.pnl.event_costs,
    )
    vat = VatState(
        output_vat_accrued=state.vat.output_vat_accrued,
        input_vat_accrued=state.vat.input_vat_accrued,
        paid_history=list(state.vat.paid_history),
    )
    inventory = [
        InventoryLot(
            lot_id=lot.lot_id,
            po_id=lot.po_id,
            received_week=lot.received_week,
            unit_cost_net=lot.unit_cost_net,
            latent_defect_rate=lot.latent_defect_rate,
            qty_uninspected=lot.qty_uninspected,
            qty_inspected_ok=lot.qty_inspected_ok,
            qty_scrapped=lot.qty_scrapped,
        )
        for lot in state.inventory
    ]
    purchase_orders = [
        PurchaseOrder(
            po_id=po.po_id,
            supplier_id=po.supplier_id,
            ordered_week=po.ordered_week,
            qty=po.qty,
            unit_cost_net=po.unit_cost_net,
            total_net=po.total_net,
            total_vat=po.total_vat,
            deposit_amount=po.deposit_amount,
            balance_amount=po.balance_amount,
            deposit_vat=po.deposit_vat,
            balance_vat=po.balance_vat,
            arrival_week=po.arrival_week,
            status=po.status,
            delay_weeks=po.delay_weeks,
            negotiated_ref=po.negotiated_ref,
            balance_flow_id=po.balance_flow_id,
        )
        for po in state.purchase_orders
    ]
    b2b = B2BState(
        pipeline=state.b2b.pipeline,
        contracts=[
            B2BContract(
                contract_id=c.contract_id,
                start_week=c.start_week,
                end_week=c.end_week,
                qty_per_week=c.qty_per_week,
                unit_price_net=c.unit_price_net,
                payment_lag_weeks=c.payment_lag_weeks,
                shortfall_strikes=c.shortfall_strikes,
                status=c.status,
            )
            for c in state.b2b.contracts
        ],
    )
    return CompanyState(
        run_id=state.run_id,
        scenario_id=state.scenario_id,
        config_hash=state.config_hash,
        engine_version=state.engine_version,
        seed=state.seed,
        week=state.week,
        status=state.status,
        bankruptcy=state.bankruptcy,
        ledger=ledger,
        pnl=pnl,
        vat=vat,
        price=state.price,
        inventory=inventory,
        purchase_orders=purchase_orders,
        b2b=b2b,
        quality=QualityState(
            uninspected_sold_cum=state.quality.uninspected_sold_cum,
            defects_shipped_cum=state.quality.defects_shipped_cum,
        ),
        customer=CustomerState(
            rating=state.customer.rating,
            review_count=state.customer.review_count,
            review_count_exact=state.customer.review_count_exact,
            cs_backlog=state.customer.cs_backlog,
            cs_backlog_age_weeks=state.customer.cs_backlog_age_weeks,
        ),
        marketing=MarketingState(
            adstock=state.marketing.adstock,
            awareness=state.marketing.awareness,
        ),
        automation=AutomationState(
            hours_cum=state.automation.hours_cum,
            level=state.automation.level,
            saving_rate=state.automation.saving_rate,
            weekly_subscription_net=state.automation.weekly_subscription_net,
        ),
        market=MarketState(
            competitor_count_base=state.market.competitor_count_base,
            competitor_price_index_base=state.market.competitor_price_index_base,
        ),
        last_week_ops=OpsCarryover(units_shipped=state.last_week_ops.units_shipped),
        modifiers=[
            Modifier(
                modifier_id=m.modifier_id,
                source=m.source,
                target=m.target,
                op=m.op,
                value=m.value,
                start_week=m.start_week,
                end_week=m.end_week,
            )
            for m in state.modifiers
        ],
        pending_decisions=[
            PendingDecision(
                instance_id=d.instance_id,
                event_id=d.event_id,
                fired_week=d.fired_week,
                deadline_week=d.deadline_week,
                priority=d.priority,
                choices=list(d.choices),
                default_choice=d.default_choice,
            )
            for d in state.pending_decisions
        ],
        scheduled_events=[
            ScheduledEvent(
                schedule_id=se.schedule_id,
                event_id=se.event_id,
                fire_week=se.fire_week,
                source_instance_id=se.source_instance_id,
            )
            for se in state.scheduled_events
        ],
        event_stats={
            k: EventStat(count=v.count, last_fired_week=v.last_fired_week)
            for k, v in state.event_stats.items()
        },
        flags={
            k: FlagValue(value=v.value, expires_week=v.expires_week)
            for k, v in state.flags.items()
        },
        history=[
            WeekMetrics(
                week=m.week,
                demand_b2c=m.demand_b2c,
                sold_b2c=m.sold_b2c,
                sold_b2b=m.sold_b2b,
                lost_sales=m.lost_sales,
                uninspected_sold=m.uninspected_sold,
                defects_shipped=m.defects_shipped,
                revenue_gross=m.revenue_gross,
                ad_spend=m.ad_spend,
                ad_wasted=m.ad_wasted,
                cs_tickets_new=m.cs_tickets_new,
                forced_hours=m.forced_hours,
            )
            for m in state.history
        ],
        hired_staff=list(state.hired_staff),
        next_po_seq=state.next_po_seq,
        next_lot_seq=state.next_lot_seq,
        next_flow_seq=state.next_flow_seq,
        next_contract_seq=state.next_contract_seq,
        next_modifier_seq=state.next_modifier_seq,
        next_scheduled_event_seq=state.next_scheduled_event_seq,
    )

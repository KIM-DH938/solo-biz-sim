# 주간 리포트, 의사결정 미리보기, 롤링 지표 모델을 정의하는 모듈
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from bizsim.core.state.events import EventLogEntry
from bizsim.core.state.ledger import EntryType, LedgerEntry


@dataclass(frozen=True)
class TimeAllocationFloat:
    qa: float
    cs: float
    marketing: float
    b2b: float
    automation: float


@dataclass
class WeekMetrics:
    week: int
    demand_b2c: int
    sold_b2c: int
    sold_b2b: int
    lost_sales: int
    uninspected_sold: int
    defects_shipped: float
    revenue_gross: int
    ad_spend: int
    ad_wasted: int
    cs_tickets_new: int
    forced_hours: float


@dataclass(frozen=True)
class ChoicePreview:
    choice_id: str
    label: str
    estimated_cash_delta: int
    affordable: bool
    blocked_by_cash: bool


@dataclass(frozen=True)
class DecisionPreview:
    instance_id: str
    event_id: str
    event_name: str
    deadline_week: int
    default_choice: str
    choices: list[ChoicePreview]
    all_choices_cause_bankruptcy: bool


@dataclass(frozen=True)
class WeekPreview:
    week: int
    cash_start: int
    scheduled_inflows: int
    mandatory_outflows: list[tuple[EntryType, int]]
    cash_after_mandatory: int
    will_bankrupt_before_decision: bool
    arrivals: list[str]
    sellable_stock_after_arrival: int
    hours_total: float
    forced_ops_hours: float
    forced_cs_hours: float
    allocatable_hours: float
    pending_decisions: list[DecisionPreview]
    cash_forecast: list[tuple[int, int]]
    warnings: list[str] = field(default_factory=list)
    max_factorable_amount: int = 0


@dataclass(frozen=True)
class ActionImpactPreview:
    """의사결정 제출 전 CFO 참모용 실시간 예상 수요·재고·QA·광고·손익·현금흐름 미리보기."""

    week: int
    effective_b2c_price: int
    promo_discount_pct: int
    factoring_gross: int
    factoring_fee: int
    factoring_net_in: int
    cash_after_mandatory_with_factoring: int
    projected_cash_after_voluntary: int
    stock_after_arrival: int
    uninspected_after_arrival: int
    qa_capacity_units: int
    qa_expected_inspected: int
    expected_b2c_demand: int
    expected_b2c_sold: int
    expected_b2c_lost: int
    expected_b2b_requested: int
    expected_b2b_shipped: int
    inventory_weeks_of_supply: float | None
    expected_ad_units: float
    expected_roas: float | None
    expected_marginal_roas: float | None
    unit_contribution_margin: int
    expected_revenue_net: int
    expected_operating_profit_week: int
    simulated_forecast: tuple[tuple[int, int], ...]


@dataclass(frozen=True)
class DemandBreakdown:
    base_component: float
    awareness_component: float
    ad_units: float
    price_mult: float
    rating_mult: float
    competition_mult: float
    seasonality_mult: float
    event_mult: float
    expected_lambda: float
    noise_factor: float
    final_demand: int


@dataclass(frozen=True)
class SalesBreakdown:
    b2b_requested: int
    b2b_shipped: int
    b2b_shortfall: int
    b2c_demand: int
    b2c_sold: int
    b2c_lost: int
    revenue_gross_b2c: int
    revenue_net_b2c: int
    revenue_gross_b2b: int
    revenue_net_b2b: int
    cogs: int
    platform_fee_net: int
    shipping_net: int


@dataclass(frozen=True)
class NarrativeRequest:
    kind: str  # "reviews" | "market_news" | "negotiation"
    week: int
    payload: dict[str, Any]


@dataclass(frozen=True)
class WeekReport:
    week: int
    status: str
    cash_start: int
    cash_end: int
    operating_profit_week: int
    operating_profit_cum: int
    receivables_end: int
    inventory_units_end: int
    net_worth_end: int
    effective_hours: TimeAllocationFloat
    hours_reduced_by_force: dict[str, float]
    demand: DemandBreakdown | None
    sales: SalesBreakdown | None
    roas: float | None
    marginal_roas: float | None
    ad_spend_actual: int
    ad_wasted: int
    rating_start: float
    rating_end: float
    cs_backlog_start: int
    cs_backlog_end: int
    events_fired: list[str]
    events_suppressed: list[str]
    warnings: list[str]
    narrative_requests: list[NarrativeRequest] = field(default_factory=list)


@dataclass(frozen=True)
class WeekResult:
    new_state: Any  # CompanyState (순환 임포트 회피)
    report: WeekReport
    ledger_entries: list[LedgerEntry]
    event_log: list[EventLogEntry]

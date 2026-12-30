# 시나리오·밸런스·이벤트 설정의 불변 데이터 모델을 정의하는 모듈
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class InitialInventorySpec:
    unit_cost_net: int
    latent_defect_rate: float
    qty_uninspected: int
    qty_inspected_ok: int


@dataclass(frozen=True)
class InitialSpec:
    cash: int
    inventory: tuple[InitialInventorySpec, ...]
    rating: float
    review_count: int
    awareness: float
    competitor_count: int
    competitor_price_index: float


@dataclass(frozen=True)
class BankruptcySpec:
    threshold: int


@dataclass(frozen=True)
class ProductSpec:
    sku: str
    name: str
    initial_price: int
    price_includes_vat: bool
    min_price: int
    max_price: int
    price_step: int
    market_ref_price: int


@dataclass(frozen=True)
class VolumeDiscountSpec:
    min_qty: int
    discount: float


@dataclass(frozen=True)
class SupplierSpec:
    id: str
    name: str
    unit_cost_net: int
    moq: int
    lead_time_weeks: int
    deposit_ratio: float
    base_defect_rate: float
    lot_noise_sigma: float
    factory_credit_ratio: float
    factory_credit_lag_weeks: int
    max_delay_weeks: int
    volume_discounts: tuple[VolumeDiscountSpec, ...]


@dataclass(frozen=True)
class ChannelSpec:
    platform_fee_rate: float
    fee_rate_excludes_vat: bool
    settlement_lag_weeks: int
    shipping_cost_per_unit_net: int
    shipping_payment_lag_weeks: int
    fee_refunded_on_return: bool


@dataclass(frozen=True)
class FixedCostSpec:
    id: str
    label: str
    amount_net: int
    vat_applicable: bool


@dataclass(frozen=True)
class VatSpec:
    rate: float
    mode: str  # "output_minus_input" | "simple_output"
    payment_weeks: tuple[int, ...]
    rounding_unit: int
    refund_if_negative: bool
    refund_lag_weeks: int


@dataclass(frozen=True)
class TimeSpec:
    weekly_hours: int


@dataclass(frozen=True)
class NegotiationBoundsSpec:
    min_cost_multiplier: float
    max_cost_multiplier: float
    min_lead_time_weeks: int
    max_lead_time_weeks: int


@dataclass(frozen=True)
class FinancingSpec:
    factoring_enabled: bool = False
    factoring_fee_rate: float = 0.04
    factoring_max_ratio: float = 0.80
    overdraft_weekly_interest_rate: float = 0.0


@dataclass(frozen=True)
class StaffRoleSpec:
    id: str
    name: str
    role_title: str
    weekly_salary_net: int
    hire_fee_net: int
    bonus_qa_hours: float
    bonus_cs_hours: float
    bonus_marketing_hours: float
    bonus_b2b_hours: float


@dataclass(frozen=True)
class ScenarioConfig:
    scenario_id: str
    horizon_weeks: int
    initial: InitialSpec
    bankruptcy: BankruptcySpec
    product: ProductSpec
    suppliers: tuple[SupplierSpec, ...]
    channel: ChannelSpec
    fixed_costs_weekly: tuple[FixedCostSpec, ...]
    vat: VatSpec
    time: TimeSpec
    negotiation_bounds: NegotiationBoundsSpec
    financing: FinancingSpec = FinancingSpec()
    staff_catalog: tuple[StaffRoleSpec, ...] = ()

    def get_staff_role(self, role_id: str) -> StaffRoleSpec | None:
        for role in self.staff_catalog:
            if role.id == role_id:
                return role
        return None

    def get_supplier(self, supplier_id: str) -> SupplierSpec | None:
        for supplier in self.suppliers:
            if supplier.id == supplier_id:
                return supplier
        return None


@dataclass(frozen=True)
class DemandBalance:
    base_weekly: float
    elasticity: float
    price_ratio_min: float
    price_ratio_max: float
    noise_sigma: float
    seasonality: tuple[float, ...]


@dataclass(frozen=True)
class ReputationBalance:
    rating_min: float
    rating_max: float
    rating_pivot: float
    k_rating: float
    trust_min: float
    trust_reviews: float
    review_rate: float
    base_review_score: float
    k_defect: float
    k_cs: float
    k_cs_carry: float
    max_cs_carry_penalty: float
    rating_memory: float
    prior_weight: float


@dataclass(frozen=True)
class CompetitionBalance:
    share_coef: float


@dataclass(frozen=True)
class AdsBalance:
    carryover: float
    max_units: float
    saturation_spend: float
    auto_pause_on_stockout: bool
    vat_applicable: bool


@dataclass(frozen=True)
class AwarenessBalance:
    decay: float
    mkt_coef: float
    mkt_alpha: float
    wom_coef: float
    max: float
    stockout_decay_base: float
    stockout_decay_ratio: float


@dataclass(frozen=True)
class ReturnsBalance:
    base_rate: float
    defect_return_rate: float
    round_trip_shipping_net: int
    resale_recovery_ratio: float


@dataclass(frozen=True)
class QualityBalance:
    qa_hours_per_unit: float
    catch_efficiency: float
    sell_inspected_first: bool
    max_defect_rate: float


@dataclass(frozen=True)
class CsBalance:
    rate_per_sale: float
    per_defect: float
    hours_per_ticket: float
    forced_ratio: float
    forced_cap_hours: float
    force_reduction: str  # "proportional" | "priority"
    force_reduction_order: tuple[str, ...]
    backlog_age_threshold: int


@dataclass(frozen=True)
class OpsBalance:
    fixed_hours: float
    hours_per_unit: float


@dataclass(frozen=True)
class AutomationBalance:
    thresholds: tuple[float, ...]
    savings: tuple[float, ...]
    saving_cap: float
    subscription_weekly: tuple[int, ...]
    subscription_vat_applicable: bool


@dataclass(frozen=True)
class B2BBalance:
    decay: float
    leads_per_hour: float
    p_max: float
    k: float
    min_pipeline_for_deal: float
    max_active_contracts: int
    qty_min: int
    qty_max: int
    duration_weeks: int
    discount: float
    payment_lag_weeks: int
    shipping_cost_per_unit_net: int
    pipeline_after_deal: float
    shortfall_penalty_per_unit: int
    max_strikes: int
    fulfillment_priority: str  # "b2b_first" | "b2c_first"


@dataclass(frozen=True)
class ModifierBounds:
    min_competitor_price_index: float
    min_competitor_count: float
    min_demand_mult: float
    min_elasticity_mult: float
    min_defect_mult: float
    min_cs_ticket_mult: float


@dataclass(frozen=True)
class PromotionBalance:
    enabled: bool = False
    allowed_discounts: tuple[int, ...] = (0,)
    demand_boost_per_10pct: float = 0.0
    heavy_discount_threshold_pct: int = 30
    heavy_discount_rating_delta: float = 0.0


@dataclass(frozen=True)
class BalanceConfig:
    history_window: int
    rolling_window_weeks: int
    forecast_weeks: int
    max_events_per_week: int
    demand: DemandBalance
    reputation: ReputationBalance
    competition: CompetitionBalance
    ads: AdsBalance
    awareness: AwarenessBalance
    quality: QualityBalance
    returns: ReturnsBalance
    cs: CsBalance
    ops: OpsBalance
    automation: AutomationBalance
    b2b: B2BBalance
    modifiers: ModifierBounds
    promotion: PromotionBalance = PromotionBalance()


@dataclass(frozen=True)
class LinearTerm:
    metric: str
    coef: float


@dataclass(frozen=True)
class LinearExpr:
    const: float
    terms: tuple[LinearTerm, ...]


@dataclass(frozen=True)
class HazardSpec:
    base: float
    terms: tuple[LinearTerm, ...]
    cap: float


@dataclass(frozen=True)
class ChoiceSpec:
    id: str
    label: str
    effects: tuple[dict[str, Any], ...]


@dataclass(frozen=True)
class DecisionSpec:
    deadline_weeks: int
    default_choice: str
    choices: tuple[ChoiceSpec, ...]


@dataclass(frozen=True)
class EventDefinition:
    id: str
    name: str
    category: str
    priority: int
    exclusive_group: str | None
    cooldown_weeks: int
    max_occurrences: int | None
    min_week: int
    trigger: dict[str, Any]
    hazard: HazardSpec
    on_fire: tuple[dict[str, Any], ...]
    decision: DecisionSpec | None


@dataclass(frozen=True)
class EventsConfig:
    events: tuple[EventDefinition, ...]

    def get_event(self, event_id: str) -> EventDefinition | None:
        for ev in self.events:
            if ev.id == event_id:
                return ev
        return None


@dataclass(frozen=True)
class Config:
    scenario: ScenarioConfig
    balance: BalanceConfig
    events: EventsConfig
    config_hash: str
    raw_bundle: dict[str, Any]

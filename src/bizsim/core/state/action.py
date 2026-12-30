# 대표의 주간 의사결정 입력(WeeklyAction) 모델을 정의하는 모듈
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TimeAllocation:
    qa: int = 0
    cs: int = 0
    marketing: int = 0
    b2b: int = 0
    automation: int = 0

    def total(self) -> int:
        return self.qa + self.cs + self.marketing + self.b2b + self.automation


@dataclass(frozen=True)
class NegotiatedTerms:
    """Phase 3 공장장 협상 결과(설계된 허용 범위로 클램프 후 기록)."""

    unit_cost_net: int
    lead_time_weeks: int
    ref_id: str


@dataclass(frozen=True)
class PurchaseOrderRequest:
    supplier_id: str
    qty: int
    negotiated_terms: NegotiatedTerms | None = None


@dataclass(frozen=True)
class DecisionResponse:
    instance_id: str
    choice_id: str


@dataclass(frozen=True)
class WeeklyAction:
    week: int
    time: TimeAllocation = TimeAllocation()
    price: int | None = None
    ad_budget: int = 0
    purchase_orders: tuple[PurchaseOrderRequest, ...] = ()
    decisions: tuple[DecisionResponse, ...] = ()
    factoring_amount: int = 0
    promo_discount_pct: int = 0
    hire_staff: tuple[str, ...] = ()
    fire_staff: tuple[str, ...] = ()

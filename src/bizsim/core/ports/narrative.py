# Phase 3 LLM 내러티브 및 공장장 협상 어댑터 추상 인터페이스를 정의하는 모듈
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class NegotiationContext:
    week: int
    supplier_id: str
    supplier_name: str
    qty: int
    base_unit_cost_net: int
    base_lead_time_weeks: int
    proposed_unit_cost_net: int
    min_unit_cost_net: int
    max_unit_cost_net: int
    min_lead_time_weeks: int
    max_lead_time_weeks: int
    seed: int


@dataclass(frozen=True)
class NegotiationResult:
    offered_unit_cost_net: int
    offered_lead_time_weeks: int
    accepted: bool
    dialogue: str
    provider: str


@dataclass(frozen=True)
class ReviewContext:
    week: int
    product_name: str
    rating: float
    sold_units: int
    defects_shipped: float
    cs_backlog: int
    seed: int


@dataclass(frozen=True)
class ReviewText:
    stars: int
    title: str
    body: str


@dataclass(frozen=True)
class NewsContext:
    week: int
    product_name: str
    events_fired: tuple[str, ...]
    competitor_count: int
    price: int
    seed: int
    extra: dict[str, Any]


@dataclass(frozen=True)
class NewsItem:
    headline: str
    body: str
    provider: str


class NarrativePort(ABC):
    """공장장 협상·고객 리뷰·시장 뉴스 생성을 위한 확장 포트."""

    @abstractmethod
    def negotiate(self, ctx: NegotiationContext) -> NegotiationResult:
        """공장장과의 단가·리드타임 협상 결과를 반환한다."""

    @abstractmethod
    def customer_reviews(self, ctx: ReviewContext) -> list[ReviewText]:
        """주간 고객 리뷰 텍스트를 생성한다(시뮬레이션 수치에 영향 없음)."""

    @abstractmethod
    def market_news(self, ctx: NewsContext) -> NewsItem:
        """주간 시장 뉴스를 생성한다(시뮬레이션 수치에 영향 없음)."""

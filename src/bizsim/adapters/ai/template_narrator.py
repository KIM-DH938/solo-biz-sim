# API 키 없이 오프라인으로 결정론적 내러티브를 생성하는 기본 어댑터 모듈
from __future__ import annotations

from bizsim.core.ports.narrative import (
    NarrativePort,
    NegotiationContext,
    NegotiationResult,
    NewsContext,
    NewsItem,
    ReviewContext,
    ReviewText,
)
from bizsim.core.rng import RngFactory


class TemplateNarrator(NarrativePort):
    """외부 LLM 없이 로컬 템플릿과 시드로 협상·리뷰·뉴스를 생성한다."""

    PROVIDER = "template"

    def negotiate(self, ctx: NegotiationContext) -> NegotiationResult:
        clamped_price = max(
            ctx.min_unit_cost_net,
            min(ctx.max_unit_cost_net, ctx.proposed_unit_cost_net),
        )
        midpoint = (ctx.base_unit_cost_net + clamped_price) // 2
        offered_cost = max(ctx.min_unit_cost_net, min(ctx.max_unit_cost_net, midpoint))
        accepted = ctx.proposed_unit_cost_net >= offered_cost
        dialogue = (
            f"{ctx.supplier_name} 공장장: {ctx.qty}개 기준 단가 {offered_cost:,}원, "
            f"납기 {ctx.base_lead_time_weeks}주 조건이라면 진행 가능합니다."
        )
        return NegotiationResult(
            offered_unit_cost_net=offered_cost,
            offered_lead_time_weeks=ctx.base_lead_time_weeks,
            accepted=accepted,
            dialogue=dialogue,
            provider=self.PROVIDER,
        )

    def customer_reviews(self, ctx: ReviewContext) -> list[ReviewText]:
        rng = RngFactory(ctx.seed).stream(ctx.week, "template:reviews")
        defect_rate = (ctx.defects_shipped / ctx.sold_units) if ctx.sold_units > 0 else 0.0
        reviews: list[ReviewText] = []
        if defect_rate >= 0.04 or ctx.cs_backlog >= 30:
            pool = [
                ReviewText(2, "마감 불량과 CS 지연", f"{ctx.product_name} 필터 결합이 헐겁고 문의 답변도 늦습니다."),
                ReviewText(1, "초기 불량 교환 요청", "전원 소음이 심해 교환 문의 남겼는데 처리가 안 됩니다."),
            ]
            reviews.append(rng.choice(pool))
        else:
            pool = [
                ReviewText(5, "주방 냄새가 확실히 줄어요", f"{ctx.product_name} 흡입력이 기대 이상이고 깔끔합니다."),
                ReviewText(4, "가성비 괜찮은 탁상 후드", "필터 교체가 쉬워서 자취방에서 유용하게 쓰고 있습니다."),
            ]
            reviews.append(rng.choice(pool))
        return reviews

    def market_news(self, ctx: NewsContext) -> NewsItem:
        joined = ", ".join(ctx.events_fired) if ctx.events_fired else "평온한 주간"
        headline = f"[{ctx.week}주차 시장 브리핑] {ctx.product_name} 카테고리 주요 동향 ({joined})"
        body = (
            f"현재 경쟁 셀러 수는 {ctx.competitor_count}곳이며, "
            f"기준 판매가는 {ctx.price:,}원 선에서 형성되어 있습니다."
        )
        return NewsItem(headline=headline, body=body, provider=self.PROVIDER)

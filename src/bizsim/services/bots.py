# 밸런스 검증을 위한 3종 자동 플레이 봇(Passive, Reckless, Balanced) 전략 모듈
from __future__ import annotations

import math
from abc import ABC, abstractmethod

from bizsim.core.config.models import Config
from bizsim.core.preview import preview_week
from bizsim.core.state.action import (
    DecisionResponse,
    PurchaseOrderRequest,
    TimeAllocation,
    WeeklyAction,
)
from bizsim.core.state.company import CompanyState
from bizsim.core.state.report import DecisionPreview
from bizsim.core.systems import procurement


def _pick_safe_choice(dp: DecisionPreview, preferred_order: tuple[str, ...]) -> str:
    """차단되지 않은 선택지 중 선호 순위에 따라 안전한 선택지를 고른다(D2 준수)."""
    by_id = {c.choice_id: c for c in dp.choices}
    for cid in preferred_order:
        ch = by_id.get(cid)
        if ch is not None and not ch.blocked_by_cash:
            return cid
    for ch in dp.choices:
        if not ch.blocked_by_cash:
            return ch.choice_id
    return dp.default_choice


class StrategyBot(ABC):
    name: str

    @abstractmethod
    def decide(self, state: CompanyState, config: Config) -> WeeklyAction:
        """현재 상태와 설정을 보고 다음 주 WeeklyAction을 결정한다."""


class PassiveBot(StrategyBot):
    """최소 발주·광고 0·마케팅/B2B/자동화 미투자 보수적 방치 봇."""

    name = "PassiveBot"

    def decide(self, state: CompanyState, config: Config) -> WeeklyAction:
        preview = preview_week(state, config)
        avail_h = int(math.floor(preview.allocatable_hours))
        cs_h = min(avail_h, int(math.ceil(preview.forced_cs_hours)))
        qa_h = min(max(0, avail_h - cs_h), 5)

        decisions = tuple(
            DecisionResponse(
                dp.instance_id,
                _pick_safe_choice(dp, ("hold", "wait", "ignore")),
            )
            for dp in preview.pending_decisions
        )

        # 초기 1회만 최소 발주 후 재고 소진 시 재발주하지 않아 매출 침체 유도
        pos: tuple[PurchaseOrderRequest, ...] = ()
        supplier = config.scenario.suppliers[0]
        if state.week == 0 and not state.purchase_orders:
            _, _, _, dep, _, _, _ = procurement.estimate_po_amounts(supplier, supplier.moq, config)
            if preview.cash_after_mandatory - dep >= 0:
                pos = (PurchaseOrderRequest(supplier.id, supplier.moq),)

        return WeeklyAction(
            week=state.week + 1,
            time=TimeAllocation(qa=qa_h, cs=cs_h, marketing=0, b2b=0, automation=0),
            price=None,
            ad_budget=0,
            purchase_orders=pos,
            decisions=decisions,
        )


class RecklessBot(StrategyBot):
    """공격적 대량 발주·고광고·품질검수 방치로 흑자 도산·불량 위기를 유발하는 봇."""

    name = "RecklessBot"

    def decide(self, state: CompanyState, config: Config) -> WeeklyAction:
        preview = preview_week(state, config)
        avail_h = int(math.floor(preview.allocatable_hours))
        cs_h = min(avail_h, int(math.ceil(preview.forced_cs_hours)))
        rem = max(0, avail_h - cs_h)
        mkt_h = int(rem * 0.7)
        b2b_h = rem - mkt_h

        decisions = tuple(
            DecisionResponse(
                dp.instance_id,
                _pick_safe_choice(dp, ("air_freight", "differentiate", "replace", "ignore", "hold", "wait")),
            )
            for dp in preview.pending_decisions
        )
        dec_delta = 0
        for resp in decisions:
            for dp in preview.pending_decisions:
                if dp.instance_id == resp.instance_id:
                    for ch in dp.choices:
                        if ch.choice_id == resp.choice_id:
                            dec_delta += ch.estimated_cash_delta

        cash_left = preview.cash_after_mandatory + dec_delta
        supplier = config.scenario.suppliers[0]
        pos: list[PurchaseOrderRequest] = []
        open_qty = sum(po.qty for po in state.purchase_orders if po.status == "OPEN")
        stock = preview.sellable_stock_after_arrival

        # 초반 및 재고 300 미만마다 대량 발주 (2~3배 MOQ로 잔금 폭탄 유발)
        if state.week == 0 or (stock + open_qty < supplier.moq * 2 and open_qty == 0):
            for mult in (3, 2, 1):
                qty = supplier.moq * mult
                _, _, _, dep, _, _, _ = procurement.estimate_po_amounts(supplier, qty, config)
                if cash_left - dep >= 500_000:
                    pos.append(PurchaseOrderRequest(supplier.id, qty))
                    cash_left -= dep
                    break

        ad_budget = 0
        if stock > 0 and cash_left > 200_000:
            ad_budget = min(1_200_000, cash_left - 100_000)

        return WeeklyAction(
            week=state.week + 1,
            time=TimeAllocation(qa=0, cs=cs_h, marketing=mkt_h, b2b=b2b_h, automation=0),
            price=None,
            ad_budget=max(0, ad_budget),
            purchase_orders=tuple(pos),
            decisions=decisions,
        )


class BalancedBot(StrategyBot):
    """현금흐름 예측·적정 재고·품질검수·자동화를 균형 관리하는 견실 경영 봇."""

    name = "BalancedBot"

    def decide(self, state: CompanyState, config: Config) -> WeeklyAction:
        preview = preview_week(state, config)
        avail_h = int(math.floor(preview.allocatable_hours))
        cs_h = min(avail_h, int(math.ceil(preview.forced_cs_hours)) + (2 if state.customer.cs_backlog > 0 else 0))
        cs_h = min(avail_h, cs_h)
        rem = max(0, avail_h - cs_h)

        # 미검수 재고에 비례한 QA 배분으로 불량 폭증 사전 차단
        uninsp_qty = sum(lot.qty_uninspected for lot in state.inventory) + sum(
            po.qty for po in state.purchase_orders if po.status == "OPEN" and po.arrival_week == state.week + 1
        )
        qa_needed = int(math.ceil(uninsp_qty * config.balance.quality.qa_hours_per_unit))
        qa_h = min(rem, min(20, qa_needed))
        rem -= qa_h

        # 자동화 레벨 2(60h)까지 우선 투자해 영구 시간 절감 확보
        auto_target = config.balance.automation.thresholds[1] if len(config.balance.automation.thresholds) >= 2 else 20.0
        auto_h = 0
        if state.automation.hours_cum < auto_target and rem > 0:
            auto_h = min(rem, 10)
            rem -= auto_h

        mkt_h = int(rem * 0.7)
        b2b_h = rem - mkt_h

        decisions = tuple(
            DecisionResponse(
                dp.instance_id,
                _pick_safe_choice(dp, ("replace", "split", "price_match", "wait", "hold", "ignore")),
            )
            for dp in preview.pending_decisions
        )
        dec_delta = 0
        for resp in decisions:
            for dp in preview.pending_decisions:
                if dp.instance_id == resp.instance_id:
                    for ch in dp.choices:
                        if ch.choice_id == resp.choice_id:
                            dec_delta += ch.estimated_cash_delta

        cash_left = preview.cash_after_mandatory + dec_delta
        min_forecast_cash = min((bal for _, bal in preview.cash_forecast), default=cash_left) + dec_delta
        supplier = config.scenario.suppliers[0]

        stock = preview.sellable_stock_after_arrival
        open_qty = sum(po.qty for po in state.purchase_orders if po.status == "OPEN" and po.arrival_week > state.week + 1)
        recent_sales = (
            sum(m.sold_b2c + m.sold_b2b for m in state.history[-4:]) / max(1, len(state.history[-4:]))
            if state.history
            else config.balance.demand.base_weekly
        )
        weeks_remaining = config.scenario.horizon_weeks - state.week
        pos: list[PurchaseOrderRequest] = []

        # 마지막 4주는 불필요한 잔금 부담을 피하기 위해 신규 발주 중단
        if weeks_remaining > supplier.lead_time_weeks + 2:
            reorder_point = max(140, int(recent_sales * 4.5))
            if (stock + open_qty) < reorder_point:
                qty = supplier.moq
                _, _, _, dep, bal, _, _ = procurement.estimate_po_amounts(supplier, qty, config)
                safety_buffer = 2_500_000
                # 선금 지급 후 당주 안전 잔고 및 잔금 고려 예측 잔고 확인
                if cash_left - dep >= safety_buffer and (min_forecast_cash - dep - bal) >= -3_000_000:
                    pos.append(PurchaseOrderRequest(supplier.id, qty))
                    cash_left -= dep

        # 재고가 충분하고 현금 여유가 있을 때만 ROAS 효율 구간(20~40만 원) 광고 집행
        ad_budget = 0
        if stock >= 40 and cash_left >= 4_500_000:
            ad_budget = 350_000
        elif stock >= 20 and cash_left >= 3_500_000:
            ad_budget = 200_000

        return WeeklyAction(
            week=state.week + 1,
            time=TimeAllocation(qa=qa_h, cs=cs_h, marketing=mkt_h, b2b=b2b_h, automation=auto_h),
            price=None,
            ad_budget=ad_budget,
            purchase_orders=tuple(pos),
            decisions=decisions,
        )

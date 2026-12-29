# 광고비 집행(품절 시 자동중지 포함), 애드스톡 및 브랜드 인지도 갱신을 담당하는 모듈
from __future__ import annotations

import math
from dataclasses import dataclass

from bizsim.core.config.models import Config
from bizsim.core.money import split_vat_inclusive
from bizsim.core.state.company import CompanyState
from bizsim.core.state.ledger import EntryType
from bizsim.core.systems import cashflow


@dataclass(frozen=True)
class AdSpendResult:
    ad_spend_gross: int
    ad_spend_net: int
    paused_by_stockout: bool
    warnings: list[str]


@dataclass(frozen=True)
class MarketingUpdate:
    ad_units: float
    marginal_units_per_krw: float
    awareness_end: float


def execute_ad_spend(
    state: CompanyState,
    week: int,
    ad_budget: int,
    config: Config,
) -> AdSpendResult:
    """광고 예산을 집행한다(재고 0 품절 시 설정에 따라 자동 중지, 잔액 부족 시 축소)."""
    warnings: list[str] = []
    budget = max(0, int(ad_budget))
    if budget == 0:
        return AdSpendResult(0, 0, False, warnings)

    ads_cfg = config.balance.ads
    if state.total_sellable_inventory() <= 0 and ads_cfg.auto_pause_on_stockout:
        warnings.append("판매 가능 재고가 0개여서 광고비 집행이 자동 중지되었습니다.")
        return AdSpendResult(0, 0, True, warnings)

    threshold = config.scenario.bankruptcy.threshold
    available = max(0, state.ledger.cash - threshold)
    actual_gross = budget
    if actual_gross > available:
        actual_gross = available
        warnings.append(
            f"잔액 부족으로 광고비가 {budget:,}원에서 {actual_gross:,}원으로 축소 집행되었습니다."
        )
    if actual_gross <= 0:
        return AdSpendResult(0, 0, False, warnings)

    vat_rate = config.scenario.vat.rate
    if ads_cfg.vat_applicable:
        ad_net, ad_vat = split_vat_inclusive(actual_gross, vat_rate)
    else:
        ad_net, ad_vat = actual_gross, 0

    cashflow.post(
        state=state,
        week=week,
        phase="S6_DECISION",
        entry_type=EntryType.AD_SPEND,
        amount=-actual_gross,
        ref_id=f"ad-w{week:02d}",
        memo=f"{week}주차 광고비 집행",
    )
    state.pnl.ad_spend += ad_net
    state.vat.input_vat_accrued += ad_vat
    return AdSpendResult(actual_gross, ad_net, False, warnings)


def update_marketing_state(
    state: CompanyState,
    ad_spend_net: int,
    marketing_hours: float,
    config: Config,
) -> MarketingUpdate:
    """애드스톡과 브랜드 인지도를 갱신하고 광고 유입 수량 기대값을 반환한다."""
    ads_cfg = config.balance.ads
    aw_cfg = config.balance.awareness

    adstock = float(ad_spend_net) + ads_cfg.carryover * state.marketing.adstock
    state.marketing.adstock = adstock

    exp_term = math.exp(-adstock / ads_cfg.saturation_spend)
    ad_units = ads_cfg.max_units * (1.0 - exp_term)
    marginal_units = (ads_cfg.max_units / ads_cfg.saturation_spend) * exp_term

    base_weekly = config.balance.demand.base_weekly
    wom_gain = (
        aw_cfg.wom_coef * state.last_week_ops.units_shipped / base_weekly
        if base_weekly > 0.0
        else 0.0
    )
    mkt_gain = aw_cfg.mkt_coef * (marketing_hours ** aw_cfg.mkt_alpha) if marketing_hours > 0.0 else 0.0

    # 품절 발생 주간 검색 순위 추락 페널티 (전주 품절률 연동)
    stockout_penalty = 0.0
    if state.history:
        prev_m = state.history[-1]
        if prev_m.lost_sales > 0 and prev_m.demand_b2c > 0:
            prev_lost_ratio = prev_m.lost_sales / prev_m.demand_b2c
            stockout_penalty = aw_cfg.stockout_decay_base + aw_cfg.stockout_decay_ratio * prev_lost_ratio

    effective_decay = min(1.0, aw_cfg.decay + stockout_penalty)
    awareness = state.marketing.awareness * (1.0 - effective_decay) + mkt_gain + wom_gain
    awareness = max(0.0, min(aw_cfg.max, awareness))
    state.marketing.awareness = awareness

    return MarketingUpdate(
        ad_units=ad_units,
        marginal_units_per_krw=marginal_units,
        awareness_end=awareness,
    )

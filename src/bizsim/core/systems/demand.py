# 가격 탄력성·평점 신뢰도·경쟁도·계절성·로그정규 노이즈 기반 B2C 수요 연산 모듈
from __future__ import annotations

import math

from bizsim.core.config.models import Config
from bizsim.core.money import units
from bizsim.core.rng import RngFactory
from bizsim.core.state.company import CompanyState
from bizsim.core.state.report import DemandBreakdown


def compute_b2c_demand(
    state: CompanyState,
    week: int,
    ad_units: float,
    marginal_units_per_krw: float,
    demand_mult: float,
    elasticity_mult: float,
    competitor_count: float,
    competitor_price_index: float,
    rng: RngFactory,
    config: Config,
) -> tuple[DemandBreakdown, float]:
    """당주 B2C 수요와 분해 지표, 한계 ROAS를 산출한다."""
    d_cfg = config.balance.demand
    r_cfg = config.balance.reputation
    c_cfg = config.balance.competition

    ref_price = config.scenario.product.market_ref_price * competitor_price_index
    raw_ratio = state.price / ref_price if ref_price > 0.0 else 1.0
    clamped_ratio = max(d_cfg.price_ratio_min, min(d_cfg.price_ratio_max, raw_ratio))
    elasticity = d_cfg.elasticity * elasticity_mult
    price_mult = clamped_ratio ** (-elasticity)

    trust = r_cfg.trust_min + (1.0 - r_cfg.trust_min) * min(
        1.0, state.customer.review_count / r_cfg.trust_reviews
    )
    rating_mult = math.exp(r_cfg.k_rating * (state.customer.rating - r_cfg.rating_pivot)) * trust

    comp_mult = 1.0 / (1.0 + c_cfg.share_coef * competitor_count)

    season_idx = min(len(d_cfg.seasonality) - 1, max(0, week - 1))
    season_mult = d_cfg.seasonality[season_idx]

    base_component = d_cfg.base_weekly
    awareness_component = d_cfg.base_weekly * state.marketing.awareness
    combined_mult = price_mult * rating_mult * comp_mult * season_mult * demand_mult
    expected_lambda = (base_component + awareness_component + ad_units) * combined_mult

    half = 1.0 / (1.0 + 1.0)
    if d_cfg.noise_sigma > 0.0:
        z = rng.stream(week, "demand").gauss(0.0, 1.0)
        noise_factor = math.exp(d_cfg.noise_sigma * z - half * d_cfg.noise_sigma * d_cfg.noise_sigma)
    else:
        noise_factor = 1.0

    final_demand = max(0, units(expected_lambda * noise_factor))
    marginal_roas = state.price * combined_mult * marginal_units_per_krw

    breakdown = DemandBreakdown(
        base_component=base_component,
        awareness_component=awareness_component,
        ad_units=ad_units,
        price_mult=price_mult,
        rating_mult=rating_mult,
        competition_mult=comp_mult,
        seasonality_mult=season_mult,
        event_mult=demand_mult,
        expected_lambda=expected_lambda,
        noise_factor=noise_factor,
        final_demand=final_demand,
    )
    return breakdown, marginal_roas

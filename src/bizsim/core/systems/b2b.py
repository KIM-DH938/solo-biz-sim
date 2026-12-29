# B2B 영업 파이프라인 관리, 신규 계약 성사 및 만료 처리를 담당하는 시스템 모듈
from __future__ import annotations

import math

from bizsim.core.config.models import Config
from bizsim.core.money import krw, split_vat_inclusive
from bizsim.core.rng import RngFactory
from bizsim.core.state.company import B2BContract, CompanyState


def update_b2b_pipeline(
    state: CompanyState,
    week: int,
    b2b_hours: float,
    rng: RngFactory,
    config: Config,
) -> list[B2BContract]:
    """만료 계약을 종료하고 B2B 파이프라인을 갱신해 신규 계약 성사 여부를 판정한다."""
    for contract in state.b2b.contracts:
        if contract.status == "ACTIVE" and contract.end_week < week:
            contract.status = "DONE"

    b_cfg = config.balance.b2b
    r_cfg = config.balance.reputation

    pipeline = state.b2b.pipeline * (1.0 - b_cfg.decay) + b2b_hours * b_cfg.leads_per_hour
    new_contracts: list[B2BContract] = []

    active_count = sum(1 for c in state.b2b.contracts if c.status == "ACTIVE")
    within_horizon = (week + b_cfg.duration_weeks) <= config.scenario.horizon_weeks
    can_pitch = (
        active_count < b_cfg.max_active_contracts
        and within_horizon
        and pipeline >= b_cfg.min_pipeline_for_deal
        and pipeline > 0.0
        and b2b_hours > 0.0
    )
    if can_pitch:
        rating_factor = max(0.0, min(1.0, state.customer.rating / r_cfg.rating_pivot))
        effective_pipe = pipeline - b_cfg.min_pipeline_for_deal
        p_deal = b_cfg.p_max * (1.0 - math.exp(-effective_pipe / b_cfg.k)) * rating_factor
        u = rng.stream(week, "b2b").random()
        if u < p_deal:
            qty = rng.stream(week, "b2b:qty").randint(b_cfg.qty_min, b_cfg.qty_max)
            if config.scenario.product.price_includes_vat:
                price_net, _ = split_vat_inclusive(state.price, config.scenario.vat.rate)
            else:
                price_net = state.price
            unit_price_net = krw(price_net * (1.0 - b_cfg.discount))
            cid = f"b2b-{state.next_contract_seq:04d}"
            state.next_contract_seq += 1
            contract = B2BContract(
                contract_id=cid,
                start_week=week + 1,
                end_week=week + b_cfg.duration_weeks,
                qty_per_week=qty,
                unit_price_net=unit_price_net,
                payment_lag_weeks=b_cfg.payment_lag_weeks,
                shortfall_strikes=0,
                status="ACTIVE",
            )
            state.b2b.contracts.append(contract)
            new_contracts.append(contract)
            pipeline *= b_cfg.pipeline_after_deal

    state.b2b.pipeline = pipeline
    return new_contracts

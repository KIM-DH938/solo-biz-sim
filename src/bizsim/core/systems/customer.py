# CS 티켓 발생, 미처리 백로그 이월(증발 금지) 및 평점·리뷰 갱신을 담당하는 모듈
from __future__ import annotations

import math
from dataclasses import dataclass

from bizsim.core.config.models import Config
from bizsim.core.money import units
from bizsim.core.state.company import CompanyState


@dataclass(frozen=True)
class CustomerUpdate:
    tickets_new: int
    tickets_resolved: int
    backlog_carryover: int
    backlog_end: int
    rating_end: float


def update_customer_state(
    state: CompanyState,
    sold_total: int,
    defects_shipped: float,
    cs_hours_effective: float,
    cs_ticket_mult: float,
    config: Config,
) -> CustomerUpdate:
    """CS 백로그 처리·이월과 리뷰 평점 및 이월 백로그 하락 페널티(D4)를 반영한다."""
    cs_cfg = config.balance.cs
    rep_cfg = config.balance.reputation

    backlog_start = state.customer.cs_backlog
    hours_per_ticket = cs_cfg.hours_per_ticket * (1.0 - state.automation.saving_rate)
    if hours_per_ticket > 0.0:
        eps = 1e-9  # allow-literal: floating point floor epsilon
        capacity = int(math.floor(cs_hours_effective / hours_per_ticket + eps))
    else:
        capacity = backlog_start

    resolved = min(backlog_start, max(0, capacity))
    # D4: 30시간 상한 초과분 포함 미처리 CS 백로그는 증발 없이 다음 주 이월
    carryover = backlog_start - resolved

    raw_new = (sold_total * cs_cfg.rate_per_sale + defects_shipped * cs_cfg.per_defect) * cs_ticket_mult
    tickets_new = units(raw_new)
    backlog_end = carryover + tickets_new
    state.customer.cs_backlog = backlog_end

    if backlog_end >= cs_cfg.backlog_age_threshold:
        state.customer.cs_backlog_age_weeks += 1
    else:
        state.customer.cs_backlog_age_weeks = 0

    unresolved_ratio = (carryover / backlog_start) if backlog_start > 0 else 0.0
    rating = state.customer.rating

    if sold_total > 0:
        reviews_n = sold_total * rep_cfg.review_rate
        defect_ratio = defects_shipped / sold_total
        score_t = rep_cfg.base_review_score - rep_cfg.k_defect * defect_ratio - rep_cfg.k_cs * unresolved_ratio
        score_t = max(rep_cfg.rating_min, min(rep_cfg.rating_max, score_t))
        weight = min(state.customer.review_count_exact, rep_cfg.rating_memory) + rep_cfg.prior_weight
        rating = (rating * weight + score_t * reviews_n) / (weight + reviews_n)
        state.customer.review_count_exact += reviews_n
        state.customer.review_count = int(state.customer.review_count_exact)

    # D4: 미처리 이월 백로그가 존재하면 판매 0인 주에도 직접 평점 하락 페널티 적용
    if carryover > 0:
        carry_penalty = min(rep_cfg.k_cs_carry * carryover, rep_cfg.max_cs_carry_penalty)
        rating -= carry_penalty

    rating = max(rep_cfg.rating_min, min(rep_cfg.rating_max, rating))
    state.customer.rating = rating

    return CustomerUpdate(
        tickets_new=tickets_new,
        tickets_resolved=resolved,
        backlog_carryover=carryover,
        backlog_end=backlog_end,
        rating_end=rating,
    )

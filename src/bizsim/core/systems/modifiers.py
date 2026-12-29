# 활성 모디파이어 합성·만료·추가·제거를 담당하는 시스템 모듈
from __future__ import annotations

from bizsim.core.config.models import Config
from bizsim.core.state.company import CompanyState
from bizsim.core.state.events import Modifier


def expire_modifiers_and_flags(state: CompanyState, week: int) -> None:
    """만료된 모디파이어와 플래그를 정리한다."""
    state.modifiers = [m for m in state.modifiers if m.end_week is None or m.end_week >= week]
    for name in sorted(state.flags.keys()):
        fv = state.flags[name]
        if fv.expires_week is not None and fv.expires_week < week:
            fv.value = 0
            fv.expires_week = None


def add_modifier(
    state: CompanyState,
    source: str,
    target: str,
    op: str,
    value: float,
    start_week: int,
    duration_weeks: int | None,
) -> Modifier:
    """새 모디파이어를 결정론적 ID로 상태에 추가한다."""
    mod_id = f"mod-{state.next_modifier_seq:04d}"
    state.next_modifier_seq += 1
    end_week = None if duration_weeks is None else start_week + duration_weeks - 1
    mod = Modifier(
        modifier_id=mod_id,
        source=source,
        target=target,
        op=op,
        value=float(value),
        start_week=start_week,
        end_week=end_week,
    )
    state.modifiers.append(mod)
    return mod


def remove_modifiers_by_source(state: CompanyState, source: str) -> int:
    """특정 출처의 모디파이어를 모두 제거하고 제거 건수를 반환한다."""
    before = len(state.modifiers)
    state.modifiers = [m for m in state.modifiers if m.source != source]
    return before - len(state.modifiers)


def effective_value(state: CompanyState, target: str, base: float, config: Config) -> float:
    """(base + Σ add) × Π mul 규칙으로 모디파이어 합성값을 계산하고 하한을 적용한다."""
    add_sum = 0.0
    mul_prod = 1.0
    for mod in state.modifiers:
        if mod.target != target:
            continue
        if mod.op == "add":
            add_sum += mod.value
        elif mod.op == "mul":
            mul_prod *= mod.value
    result = (base + add_sum) * mul_prod
    bounds = config.balance.modifiers
    if target == "demand.mult":
        return max(bounds.min_demand_mult, result)
    if target == "demand.elasticity_mult":
        return max(bounds.min_elasticity_mult, result)
    if target == "quality.defect_mult":
        return max(bounds.min_defect_mult, result)
    if target == "market.competitor_count":
        return max(bounds.min_competitor_count, result)
    if target == "market.competitor_price_index":
        return max(bounds.min_competitor_price_index, result)
    if target == "cs.ticket_mult":
        return max(bounds.min_cs_ticket_mult, result)
    return result

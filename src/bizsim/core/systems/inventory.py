# FIFO 재고 출고, 재고 폐기 및 재고 가치 계산을 담당하는 시스템 모듈
from __future__ import annotations

from dataclasses import dataclass

from bizsim.core.config.models import Config
from bizsim.core.money import units
from bizsim.core.state.company import CompanyState


@dataclass(frozen=True)
class DispatchResult:
    shipped_total: int
    shipped_inspected: int
    shipped_uninspected: int
    cogs: int
    expected_defects: float


def dispatch_fifo(
    state: CompanyState,
    requested_qty: int,
    config: Config,
) -> DispatchResult:
    """로트 FIFO 순서로 재고를 출고하고 COGS와 출고 잔존 불량 수를 반환한다."""
    remaining = max(0, int(requested_qty))
    if remaining == 0:
        return DispatchResult(0, 0, 0, 0, 0.0)

    q_cfg = config.balance.quality
    catch_eff = q_cfg.catch_efficiency
    inspected_first = q_cfg.sell_inspected_first

    shipped_insp = 0
    shipped_uninsp = 0
    cogs = 0
    defects = 0.0

    for lot in state.inventory:
        if remaining <= 0:
            break
        d_lot = lot.latent_defect_rate
        denom = 1.0 - d_lot * catch_eff
        inspected_residual = (d_lot * (1.0 - catch_eff) / denom) if denom > 0.0 else 0.0

        order = ("inspected", "uninspected") if inspected_first else ("uninspected", "inspected")
        for bucket in order:
            if remaining <= 0:
                break
            if bucket == "inspected" and lot.qty_inspected_ok > 0:
                take = min(lot.qty_inspected_ok, remaining)
                lot.qty_inspected_ok -= take
                remaining -= take
                shipped_insp += take
                cogs += take * lot.unit_cost_net
                defects += take * inspected_residual
            elif bucket == "uninspected" and lot.qty_uninspected > 0:
                take = min(lot.qty_uninspected, remaining)
                lot.qty_uninspected -= take
                remaining -= take
                shipped_uninsp += take
                cogs += take * lot.unit_cost_net
                defects += take * d_lot

    return DispatchResult(
        shipped_total=shipped_insp + shipped_uninsp,
        shipped_inspected=shipped_insp,
        shipped_uninspected=shipped_uninsp,
        cogs=cogs,
        expected_defects=defects,
    )


def writeoff_inventory(state: CompanyState, scope: str, ratio: float) -> tuple[int, int]:
    """지정 범위 재고를 비율만큼 폐기하고 (폐기 수량, 원가 손실액)을 반환한다."""
    clamped = max(0.0, min(1.0, float(ratio)))
    scrapped_total = 0
    writeoff_cost = 0
    for lot in state.inventory:
        if scope in ("uninspected", "all") and lot.qty_uninspected > 0:
            drop = min(lot.qty_uninspected, units(lot.qty_uninspected * clamped))
            lot.qty_uninspected -= drop
            lot.qty_scrapped += drop
            scrapped_total += drop
            writeoff_cost += drop * lot.unit_cost_net
        if scope == "all" and lot.qty_inspected_ok > 0:
            drop = min(lot.qty_inspected_ok, units(lot.qty_inspected_ok * clamped))
            lot.qty_inspected_ok -= drop
            lot.qty_scrapped += drop
            scrapped_total += drop
            writeoff_cost += drop * lot.unit_cost_net
    state.pnl.write_offs += writeoff_cost
    return scrapped_total, writeoff_cost


def restock_returned(state: CompanyState, qty: int) -> int:
    """재판매 가능한 반품 수량을 최신 로트의 검수 통과 재고로 환입한다."""
    add_qty = max(0, int(qty))
    if add_qty <= 0 or not state.inventory:
        return 0
    state.inventory[-1].qty_inspected_ok += add_qty
    return add_qty

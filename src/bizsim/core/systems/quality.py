# 품질 검수 처리, 불량 적발 폐기 및 공장 크레딧 스케줄링을 담당하는 시스템 모듈
from __future__ import annotations

from dataclasses import dataclass

from bizsim.core.config.models import Config
from bizsim.core.money import add_vat, krw, units
from bizsim.core.state.company import CompanyState
from bizsim.core.state.ledger import EntryType, FlowClass
from bizsim.core.systems import cashflow


@dataclass(frozen=True)
class InspectionSummary:
    inspected_qty: int
    passed_qty: int
    scrapped_qty: int
    credit_scheduled: int


def run_qa_inspection(
    state: CompanyState,
    week: int,
    qa_hours: float,
    config: Config,
) -> InspectionSummary:
    """유효 QA 시간을 사용해 미검수 재고를 FIFO 순으로 검수하고 적발 불량을 폐기한다."""
    q_cfg = config.balance.quality
    capacity = units(qa_hours / q_cfg.qa_hours_per_unit) if qa_hours > 0.0 else 0
    if capacity <= 0:
        return InspectionSummary(0, 0, 0, 0)

    remaining = capacity
    total_inspected = 0
    total_passed = 0
    total_scrapped = 0
    total_credit = 0
    vat_rate = config.scenario.vat.rate

    # PO → supplier 조회용 매핑
    po_supplier = {po.po_id: po.supplier_id for po in state.purchase_orders}
    default_supplier = config.scenario.suppliers[0]

    for lot in state.inventory:
        if remaining <= 0:
            break
        if lot.qty_uninspected <= 0:
            continue
        take = min(lot.qty_uninspected, remaining)
        found = min(take, units(take * lot.latent_defect_rate * q_cfg.catch_efficiency))
        passed = take - found

        lot.qty_uninspected -= take
        lot.qty_inspected_ok += passed
        lot.qty_scrapped += found

        remaining -= take
        total_inspected += take
        total_passed += passed
        total_scrapped += found

        if found > 0:
            writeoff_net = found * lot.unit_cost_net
            sup_id = po_supplier.get(lot.po_id) if lot.po_id else None
            supplier = config.scenario.get_supplier(sup_id) if sup_id else default_supplier
            if supplier is None:
                supplier = default_supplier
            credit_net = krw(writeoff_net * supplier.factory_credit_ratio)
            # 순폐기 손실(원가 − 공장 보상 순액)을 VAT 제외 손익에 반영
            state.pnl.write_offs += writeoff_net - credit_net
            if credit_net > 0:
                credit_gross, credit_vat = add_vat(credit_net, vat_rate)
                cashflow.schedule(
                    state=state,
                    created_week=week,
                    due_week=week + supplier.factory_credit_lag_weeks,
                    amount=credit_gross,
                    entry_type=EntryType.SCRAP_CREDIT,
                    flow_class=FlowClass.INFLOW,
                    ref_id=lot.lot_id,
                    offsettable=False,
                    vat_amount=-credit_vat,
                )
                total_credit += credit_gross

    return InspectionSummary(
        inspected_qty=total_inspected,
        passed_qty=total_passed,
        scrapped_qty=total_scrapped,
        credit_scheduled=total_credit,
    )

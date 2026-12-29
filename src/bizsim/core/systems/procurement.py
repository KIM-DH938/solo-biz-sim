# 공장 발주 생성, 선금·잔금 스케줄, 납기 지연·분할 및 입고를 담당하는 시스템 모듈
from __future__ import annotations

import math

from bizsim.core.config.models import Config, SupplierSpec
from bizsim.core.money import add_vat, krw
from bizsim.core.rng import RngFactory
from bizsim.core.state.action import PurchaseOrderRequest
from bizsim.core.state.company import CompanyState
from bizsim.core.state.inventory import InventoryLot, PurchaseOrder
from bizsim.core.state.ledger import EntryType, FlowClass
from bizsim.core.systems import cashflow


def compute_unit_cost_net(
    supplier: SupplierSpec,
    qty: int,
    config: Config,
    negotiated_unit_cost_net: int | None = None,
) -> int:
    """볼륨 할인과 협상 단가 클램프를 반영한 개당 순매입원가를 계산한다."""
    best_discount = 0.0
    for tier in supplier.volume_discounts:
        if qty >= tier.min_qty and tier.discount > best_discount:
            best_discount = tier.discount
    base_cost = krw(supplier.unit_cost_net * (1.0 - best_discount))
    if negotiated_unit_cost_net is None:
        return base_cost
    bounds = config.scenario.negotiation_bounds
    min_c = krw(base_cost * bounds.min_cost_multiplier)
    max_c = krw(base_cost * bounds.max_cost_multiplier)
    return max(min_c, min(max_c, int(negotiated_unit_cost_net)))


def estimate_po_amounts(
    supplier: SupplierSpec,
    qty: int,
    config: Config,
    negotiated_unit_cost_net: int | None = None,
) -> tuple[int, int, int, int, int, int, int]:
    """(unit_cost_net, total_net, total_vat, deposit_amt, balance_amt, deposit_vat, balance_vat)를 계산한다."""
    unit_cost = compute_unit_cost_net(supplier, qty, config, negotiated_unit_cost_net)
    total_net = unit_cost * qty
    total_gross, total_vat = add_vat(total_net, config.scenario.vat.rate)
    deposit_amt = krw(total_gross * supplier.deposit_ratio)
    balance_amt = total_gross - deposit_amt
    deposit_vat = krw(total_vat * supplier.deposit_ratio)
    balance_vat = total_vat - deposit_vat
    return unit_cost, total_net, total_vat, deposit_amt, balance_amt, deposit_vat, balance_vat


def create_purchase_orders(
    state: CompanyState,
    week: int,
    requests: tuple[PurchaseOrderRequest, ...],
    config: Config,
) -> tuple[list[PurchaseOrder], list[str]]:
    """발주 요청을 생성하고 선금을 즉시 출금하며 잔금을 입고 주에 스케줄링한다."""
    created: list[PurchaseOrder] = []
    warnings: list[str] = []
    threshold = config.scenario.bankruptcy.threshold
    bounds = config.scenario.negotiation_bounds

    for req in requests:
        supplier = config.scenario.get_supplier(req.supplier_id)
        if supplier is None:
            warnings.append(f"알 수 없는 공급사({req.supplier_id}) 발주가 무시되었습니다.")
            continue
        neg_cost = req.negotiated_terms.unit_cost_net if req.negotiated_terms else None
        lead_time = supplier.lead_time_weeks
        neg_ref = None
        if req.negotiated_terms is not None:
            lead_time = max(
                bounds.min_lead_time_weeks,
                min(bounds.max_lead_time_weeks, req.negotiated_terms.lead_time_weeks),
            )
            neg_ref = req.negotiated_terms.ref_id

        unit_cost, total_net, total_vat, dep_amt, bal_amt, dep_vat, bal_vat = estimate_po_amounts(
            supplier=supplier,
            qty=req.qty,
            config=config,
            negotiated_unit_cost_net=neg_cost,
        )
        if state.ledger.cash - dep_amt < threshold:
            warnings.append(
                f"자발적 발주({req.supplier_id}, {req.qty}개)의 선금 {dep_amt:,}원이 잔고를 초과해 거부되었습니다."
            )
            continue

        po_id = f"po-{state.next_po_seq:04d}"
        state.next_po_seq += 1
        arrival_week = week + lead_time

        cashflow.post(
            state=state,
            week=week,
            phase="S6_DECISION",
            entry_type=EntryType.PO_DEPOSIT,
            amount=-dep_amt,
            ref_id=po_id,
            memo=f"공장 발주 선금 ({po_id}, {req.qty}개)",
        )
        state.vat.input_vat_accrued += dep_vat

        bal_flow = cashflow.schedule(
            state=state,
            created_week=week,
            due_week=arrival_week,
            amount=-bal_amt,
            entry_type=EntryType.PO_BALANCE,
            flow_class=FlowClass.MANDATORY,
            ref_id=po_id,
            offsettable=False,
            vat_amount=bal_vat,
        )

        po = PurchaseOrder(
            po_id=po_id,
            supplier_id=supplier.id,
            ordered_week=week,
            qty=req.qty,
            unit_cost_net=unit_cost,
            total_net=total_net,
            total_vat=total_vat,
            deposit_amount=dep_amt,
            balance_amount=bal_amt,
            deposit_vat=dep_vat,
            balance_vat=bal_vat,
            arrival_week=arrival_week,
            status="OPEN",
            delay_weeks=0,
            negotiated_ref=neg_ref,
            balance_flow_id=bal_flow.flow_id if bal_flow else None,
        )
        state.purchase_orders.append(po)
        created.append(po)
    return created, warnings


def receive_arriving_pos(
    state: CompanyState,
    week: int,
    defect_mult: float,
    rng: RngFactory,
    config: Config,
) -> list[InventoryLot]:
    """당주 도착 PO를 InventoryLot으로 입고한다."""
    arrived_lots: list[InventoryLot] = []
    max_defect = config.balance.quality.max_defect_rate
    half = 1.0 / (1.0 + 1.0)
    for po in state.purchase_orders:
        if po.status != "OPEN" or po.arrival_week != week:
            continue
        supplier = config.scenario.get_supplier(po.supplier_id)
        base_rate = supplier.base_defect_rate if supplier else 0.0
        sigma = supplier.lot_noise_sigma if supplier else 0.0
        if sigma > 0.0:
            z = rng.stream(week, f"lot:{po.po_id}").gauss(0.0, 1.0)
            lot_noise = math.exp(sigma * z - half * sigma * sigma)
        else:
            lot_noise = 1.0
        latent_rate = min(max_defect, max(0.0, base_rate * defect_mult * lot_noise))

        lot_id = f"lot-{state.next_lot_seq:04d}"
        state.next_lot_seq += 1
        lot = InventoryLot(
            lot_id=lot_id,
            po_id=po.po_id,
            received_week=week,
            unit_cost_net=po.unit_cost_net,
            latent_defect_rate=latent_rate,
            qty_uninspected=po.qty,
            qty_inspected_ok=0,
            qty_scrapped=0,
        )
        po.status = "RECEIVED"
        state.inventory.append(lot)
        arrived_lots.append(lot)
    return arrived_lots


def select_target_po(state: CompanyState, scope: str) -> PurchaseOrder | None:
    """OPEN 상태 PO 중 대상(largest_open 등)을 결정론적으로 선택한다."""
    open_pos = [po for po in state.purchase_orders if po.status == "OPEN"]
    if not open_pos:
        return None
    if scope == "largest_open":
        open_pos.sort(key=lambda x: (-x.qty, x.po_id))
        return open_pos[0]
    open_pos.sort(key=lambda x: (x.arrival_week, x.po_id))
    return open_pos[0]


def delay_po(state: CompanyState, week: int, scope: str, delta_weeks: int, config: Config) -> bool:
    """대상 PO의 입고 주와 잔금 만기 주를 함께 이동한다."""
    po = select_target_po(state, scope)
    if po is None:
        return False
    supplier = config.scenario.get_supplier(po.supplier_id)
    max_delay = supplier.max_delay_weeks if supplier else 0
    new_delay = max(0, min(max_delay, po.delay_weeks + delta_weeks))
    effective_delta = new_delay - po.delay_weeks
    new_arrival = max(week + 1, po.arrival_week + effective_delta)
    po.delay_weeks = new_delay
    po.arrival_week = new_arrival
    if po.balance_flow_id is not None:
        for item in state.ledger.schedule:
            if item.flow_id == po.balance_flow_id:
                item.due_week = new_arrival
                break
        state.ledger.schedule.sort(key=lambda x: (x.due_week, x.flow_id))
    return True


def split_po(
    state: CompanyState,
    week: int,
    scope: str,
    first_ratio: float,
    first_delay: int,
    second_delay: int,
) -> bool:
    """대상 OPEN PO를 두 개로 분할하고 잔금 스케줄도 비례 분할한다."""
    po = select_target_po(state, scope)
    if po is None or po.qty <= 1:
        return False
    q1 = max(1, min(po.qty - 1, krw(po.qty * first_ratio)))
    q2 = po.qty - q1
    ratio1 = q1 / po.qty

    dep1 = krw(po.deposit_amount * ratio1)
    dep2 = po.deposit_amount - dep1
    bal1 = krw(po.balance_amount * ratio1)
    bal2 = po.balance_amount - bal1
    dvat1 = krw(po.deposit_vat * ratio1)
    dvat2 = po.deposit_vat - dvat1
    bvat1 = krw(po.balance_vat * ratio1)
    bvat2 = po.balance_vat - bvat1
    net1 = po.unit_cost_net * q1
    net2 = po.total_net - net1
    tvat1 = krw(po.total_vat * ratio1)
    tvat2 = po.total_vat - tvat1

    arr1 = max(week + 1, po.arrival_week + first_delay)
    arr2 = max(week + 1, po.arrival_week + second_delay)

    # 기존 잔금 스케줄 제거
    if po.balance_flow_id is not None:
        state.ledger.schedule = [f for f in state.ledger.schedule if f.flow_id != po.balance_flow_id]
    po.status = "SPLIT"

    for q, net, tvat, dep, bal, dvat, bvat, arr in (
        (q1, net1, tvat1, dep1, bal1, dvat1, bvat1, arr1),
        (q2, net2, tvat2, dep2, bal2, dvat2, bvat2, arr2),
    ):
        new_id = f"po-{state.next_po_seq:04d}"
        state.next_po_seq += 1
        bf = cashflow.schedule(
            state=state,
            created_week=week,
            due_week=arr,
            amount=-bal,
            entry_type=EntryType.PO_BALANCE,
            flow_class=FlowClass.MANDATORY,
            ref_id=new_id,
            offsettable=False,
            vat_amount=bvat,
        )
        state.purchase_orders.append(
            PurchaseOrder(
                po_id=new_id,
                supplier_id=po.supplier_id,
                ordered_week=po.ordered_week,
                qty=q,
                unit_cost_net=po.unit_cost_net,
                total_net=net,
                total_vat=tvat,
                deposit_amount=dep,
                balance_amount=bal,
                deposit_vat=dvat,
                balance_vat=bvat,
                arrival_week=arr,
                status="OPEN",
                delay_weeks=po.delay_weeks,
                negotiated_ref=po.negotiated_ref,
                balance_flow_id=bf.flow_id if bf else None,
            )
        )
    return True

# 재고 로트와 발주서 상태 모델을 정의하는 모듈
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class PurchaseOrder:
    po_id: str
    supplier_id: str
    ordered_week: int
    qty: int
    unit_cost_net: int
    total_net: int
    total_vat: int
    deposit_amount: int
    balance_amount: int
    deposit_vat: int
    balance_vat: int
    arrival_week: int
    status: str  # "OPEN" | "RECEIVED" | "SPLIT"
    delay_weeks: int = 0
    negotiated_ref: str | None = None
    balance_flow_id: str | None = None


@dataclass
class InventoryLot:
    lot_id: str
    po_id: str | None
    received_week: int
    unit_cost_net: int
    latent_defect_rate: float
    qty_uninspected: int
    qty_inspected_ok: int
    qty_scrapped: int = 0

    def sellable_qty(self) -> int:
        """현재 로트에서 판매 가능한 수량(미검수+검수완료)을 반환한다."""
        return self.qty_uninspected + self.qty_inspected_ok

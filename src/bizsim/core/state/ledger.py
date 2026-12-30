# 현금 원장과 정산·지급 스케줄 큐 모델을 정의하는 모듈
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum


class EntryType(str, Enum):
    SETTLEMENT_IN = "SETTLEMENT_IN"
    B2B_SETTLEMENT_IN = "B2B_SETTLEMENT_IN"
    FIXED_COST = "FIXED_COST"
    VAT_PAYMENT = "VAT_PAYMENT"
    VAT_REFUND = "VAT_REFUND"
    PO_DEPOSIT = "PO_DEPOSIT"
    PO_BALANCE = "PO_BALANCE"
    SHIPPING = "SHIPPING"
    AD_SPEND = "AD_SPEND"
    REFUND_OUT = "REFUND_OUT"
    EVENT_COST = "EVENT_COST"
    EVENT_GAIN = "EVENT_GAIN"
    SCRAP_CREDIT = "SCRAP_CREDIT"
    AUTOMATION_SUBSCRIPTION = "AUTOMATION_SUBSCRIPTION"
    FACTORING_IN = "FACTORING_IN"
    FINANCING_COST = "FINANCING_COST"
    STAFF_PAYROLL = "STAFF_PAYROLL"


class FlowClass(str, Enum):
    INFLOW = "INFLOW"
    MANDATORY = "MANDATORY"
    VOLUNTARY = "VOLUNTARY"


@dataclass(frozen=True)
class LedgerEntry:
    seq: int
    week: int
    phase: str
    type: EntryType
    amount: int
    balance_after: int
    ref_id: str | None
    memo: str


@dataclass
class ScheduledCashFlow:
    flow_id: str
    created_week: int
    due_week: int
    amount: int
    type: EntryType
    flow_class: FlowClass
    ref_id: str
    offsettable: bool = False
    vat_amount: int = 0  # 지급 시점 매입세액 인식이 필요한 스케줄용


@dataclass
class CashLedger:
    cash: int
    next_seq: int = 1
    schedule: list[ScheduledCashFlow] = field(default_factory=list)
    week_entries: list[LedgerEntry] = field(default_factory=list)

    def receivables_total(self) -> int:
        """현재 스케줄 큐에 잡힌 B2C·B2B 미수금 합계를 반환한다."""
        return sum(
            item.amount
            for item in self.schedule
            if item.type in (EntryType.SETTLEMENT_IN, EntryType.B2B_SETTLEMENT_IN) and item.amount > 0
        )

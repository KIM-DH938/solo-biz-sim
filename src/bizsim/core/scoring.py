# 순자산 평가(원가 기준), 흑자 도산 갭 및 현금전환주기(CCC) 산출 모듈
from __future__ import annotations

from bizsim.core.config.models import Config
from bizsim.core.state.company import CompanyState
from bizsim.core.state.ledger import EntryType, FlowClass
from bizsim.core.systems import tax


def compute_inventory_cost_value(state: CompanyState) -> int:
    """판매 가능 재고의 원가 평가 합계를 반환한다(D1)."""
    return sum(lot.sellable_qty() * lot.unit_cost_net for lot in state.inventory)


def compute_open_po_prepayments(state: CompanyState) -> int:
    """미입고(OPEN) 발주의 기납부 선급금 합계를 반환한다."""
    return sum(po.deposit_amount for po in state.purchase_orders if po.status == "OPEN")


def compute_accrued_other_liabilities(state: CompanyState) -> int:
    """미래 강제 출금 스케줄 중 이미 발생한 채무(PO 잔금 제외)를 반환한다."""
    return sum(
        -item.amount
        for item in state.ledger.schedule
        if item.flow_class == FlowClass.MANDATORY
        and item.type != EntryType.PO_BALANCE
        and item.amount < 0
    )


def compute_net_worth(state: CompanyState, config: Config) -> int:
    """순자산 = 현금 + 미수금 + 재고원가 + 선급금 - 미납부가세 - 확정미지급금."""
    cash = state.ledger.cash
    receivables = state.ledger.receivables_total()
    inv_val = compute_inventory_cost_value(state)
    prepayments = compute_open_po_prepayments(state)
    vat_liab = max(0, tax.compute_vat_payable(state, config))
    other_liab = compute_accrued_other_liabilities(state)
    return cash + receivables + inv_val + prepayments - vat_liab - other_liab


def compute_profitable_bankruptcy_gap(state: CompanyState, config: Config) -> int:
    """흑자 도산 갭 = 누적 영업이익(VAT 제외) - (현재 현금 - 초기 자본금)."""
    cash_change = state.ledger.cash - config.scenario.initial.cash
    return state.pnl.operating_profit() - cash_change


def compute_ccc_metrics(state: CompanyState, config: Config) -> dict[str, float | None]:
    """주 단위 DIO, DSO, DPO 및 현금전환주기(CCC = DIO + DSO - DPO)를 계산한다."""
    weeks = max(1, state.week)
    weekly_cogs = state.pnl.cogs / weeks
    weekly_rev_net = state.pnl.revenue_net / weeks
    weekly_purchases = (
        sum(po.total_net for po in state.purchase_orders if po.status != "SPLIT") / weeks
    )

    inv_val = compute_inventory_cost_value(state)
    receivables = state.ledger.receivables_total()
    payables = compute_accrued_other_liabilities(state) + sum(
        po.balance_amount for po in state.purchase_orders if po.status == "OPEN"
    )

    dio = (inv_val / weekly_cogs) if weekly_cogs > 0.0 else None
    dso = (receivables / weekly_rev_net) if weekly_rev_net > 0.0 else None
    dpo = (payables / weekly_purchases) if weekly_purchases > 0.0 else None
    ccc = (
        (dio + dso - dpo)
        if (dio is not None and dso is not None and dpo is not None)
        else None
    )
    return {
        "dio_weeks": dio,
        "dso_weeks": dso,
        "dpo_weeks": dpo,
        "ccc_weeks": ccc,
    }

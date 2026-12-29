# 부가가치세 산출, 납부 및 환급·이월 처리를 담당하는 시스템 모듈
from __future__ import annotations

from bizsim.core.config.models import Config
from bizsim.core.money import floor_to
from bizsim.core.state.company import CompanyState
from bizsim.core.state.ledger import EntryType, FlowClass
from bizsim.core.systems import cashflow


def compute_vat_payable(state: CompanyState, config: Config) -> int:
    """설정된 VAT 모드에 따라 현재 누적된 납부(또는 음수 환급) 세액을 산출한다."""
    vat_cfg = config.scenario.vat
    if vat_cfg.mode == "simple_output":
        raw = state.vat.output_vat_accrued
    else:
        raw = state.vat.output_vat_accrued - state.vat.input_vat_accrued
    return floor_to(raw, vat_cfg.rounding_unit)


def settle_vat_if_due(state: CompanyState, week: int, config: Config) -> int:
    """납부 주차(예: 26주·52주)이면 직전 주까지 누적된 부가세를 일괄 출금한다."""
    vat_cfg = config.scenario.vat
    if week not in vat_cfg.payment_weeks:
        return 0
    payable = compute_vat_payable(state, config)
    if payable > 0:
        cashflow.post(
            state=state,
            week=week,
            phase="S3_MANDATORY_OUTFLOW",
            entry_type=EntryType.VAT_PAYMENT,
            amount=-payable,
            ref_id=f"vat-w{week:02d}",
            memo=f"{week}주차 반기 부가가치세 납부",
        )
        state.vat.paid_history.append((week, payable))
        state.vat.output_vat_accrued = 0
        state.vat.input_vat_accrued = 0
        return payable

    if payable < 0:
        refund_amt = -payable
        if vat_cfg.refund_if_negative:
            cashflow.schedule(
                state=state,
                created_week=week,
                due_week=week + vat_cfg.refund_lag_weeks,
                amount=refund_amt,
                entry_type=EntryType.VAT_REFUND,
                flow_class=FlowClass.INFLOW,
                ref_id=f"vat-refund-w{week:02d}",
            )
            state.vat.paid_history.append((week, payable))
            state.vat.output_vat_accrued = 0
            state.vat.input_vat_accrued = 0
        else:
            # 환급 미사용 시 초과 매입세액을 다음 기간으로 이월
            state.vat.output_vat_accrued = 0
            state.vat.input_vat_accrued = refund_amt
        return 0

    state.vat.output_vat_accrued = 0
    state.vat.input_vat_accrued = 0
    return 0

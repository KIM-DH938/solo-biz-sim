# 현금 원장 기장, 정산·지급 스케줄 큐 처리, 미수금 상계 및 파산 판정을 담당하는 모듈
from __future__ import annotations

from bizsim.core.config.models import Config
from bizsim.core.money import add_vat
from bizsim.core.state.company import BankruptcyInfo, CompanyState, RunStatus
from bizsim.core.state.ledger import EntryType, FlowClass, LedgerEntry, ScheduledCashFlow


def post(
    state: CompanyState,
    week: int,
    phase: str,
    entry_type: EntryType,
    amount: int,
    ref_id: str | None,
    memo: str,
) -> LedgerEntry | None:
    """현금 잔고를 유일한 경로로 증감하고 원장 분개를 기록한다."""
    int_amount = int(amount)
    if int_amount == 0:
        return None
    state.ledger.cash += int_amount
    entry = LedgerEntry(
        seq=state.ledger.next_seq,
        week=week,
        phase=phase,
        type=entry_type,
        amount=int_amount,
        balance_after=state.ledger.cash,
        ref_id=ref_id,
        memo=memo,
    )
    state.ledger.next_seq += 1
    state.ledger.week_entries.append(entry)
    return entry


def schedule(
    state: CompanyState,
    created_week: int,
    due_week: int,
    amount: int,
    entry_type: EntryType,
    flow_class: FlowClass,
    ref_id: str,
    offsettable: bool = False,
    vat_amount: int = 0,
) -> ScheduledCashFlow | None:
    """미래 현금 흐름을 스케줄 큐에 정렬 상태로 등록한다."""
    int_amount = int(amount)
    if int_amount == 0:
        return None
    flow_id = f"cf-{state.next_flow_seq:05d}"
    state.next_flow_seq += 1
    item = ScheduledCashFlow(
        flow_id=flow_id,
        created_week=created_week,
        due_week=due_week,
        amount=int_amount,
        type=entry_type,
        flow_class=flow_class,
        ref_id=ref_id,
        offsettable=offsettable,
        vat_amount=int(vat_amount),
    )
    state.ledger.schedule.append(item)
    state.ledger.schedule.sort(key=lambda x: (x.due_week, x.flow_id))
    return item


def settle_due_inflows(state: CompanyState, week: int) -> int:
    """당주 만기 입금(INFLOW) 스케줄을 flow_id 순으로 현금화한다."""
    due: list[ScheduledCashFlow] = []
    remaining: list[ScheduledCashFlow] = []
    for item in state.ledger.schedule:
        if item.due_week == week and item.flow_class == FlowClass.INFLOW:
            due.append(item)
        else:
            remaining.append(item)
    due.sort(key=lambda x: x.flow_id)
    state.ledger.schedule = remaining

    total_in = 0
    for item in due:
        post(
            state=state,
            week=week,
            phase="S2_INFLOW",
            entry_type=item.type,
            amount=item.amount,
            ref_id=item.ref_id,
            memo=f"만기 입금 정산 ({item.flow_id})",
        )
        if item.vat_amount != 0:
            state.vat.input_vat_accrued += item.vat_amount
        total_in += item.amount
    return total_in


def apply_fixed_costs(state: CompanyState, week: int, config: Config) -> int:
    """주간 고정비 및 자동화 구독료를 출금하고 VAT 제외 손익과 매입세액을 반영한다."""
    vat_rate = config.scenario.vat.rate
    total_out = 0
    for fc in config.scenario.fixed_costs_weekly:
        net = fc.amount_net
        gross, vat = add_vat(net, vat_rate) if fc.vat_applicable else (net, 0)
        post(
            state=state,
            week=week,
            phase="S3_MANDATORY_OUTFLOW",
            entry_type=EntryType.FIXED_COST,
            amount=-gross,
            ref_id=fc.id,
            memo=fc.label,
        )
        state.pnl.fixed_costs += net
        state.vat.input_vat_accrued += vat
        total_out += gross

    sub_net = state.automation.weekly_subscription_net
    if sub_net > 0:
        sub_gross, sub_vat = (
            add_vat(sub_net, vat_rate)
            if config.balance.automation.subscription_vat_applicable
            else (sub_net, 0)
        )
        post(
            state=state,
            week=week,
            phase="S3_MANDATORY_OUTFLOW",
            entry_type=EntryType.AUTOMATION_SUBSCRIPTION,
            amount=-sub_gross,
            ref_id=f"auto-lv-{state.automation.level}",
            memo=f"자동화 레벨 {state.automation.level} 주간 구독료",
        )
        state.pnl.fixed_costs += sub_net
        state.vat.input_vat_accrued += sub_vat
        total_out += sub_gross
    return total_out


def settle_due_mandatory_outflows(
    state: CompanyState,
    week: int,
    exclude_types: tuple[EntryType, ...] = (),
    include_only_types: tuple[EntryType, ...] | None = None,
) -> int:
    """당주 만기 강제 출금(MANDATORY) 스케줄을 집행한다."""
    due: list[ScheduledCashFlow] = []
    remaining: list[ScheduledCashFlow] = []
    for item in state.ledger.schedule:
        is_match = item.due_week == week and item.flow_class == FlowClass.MANDATORY
        if is_match and exclude_types and item.type in exclude_types:
            is_match = False
        if is_match and include_only_types is not None and item.type not in include_only_types:
            is_match = False
        if is_match:
            due.append(item)
        else:
            remaining.append(item)
    due.sort(key=lambda x: x.flow_id)
    state.ledger.schedule = remaining

    total_out = 0
    for item in due:
        post(
            state=state,
            week=week,
            phase="S3_MANDATORY_OUTFLOW",
            entry_type=item.type,
            amount=item.amount,
            ref_id=item.ref_id,
            memo=f"만기 강제 출금 ({item.flow_id})",
        )
        if item.vat_amount != 0:
            state.vat.input_vat_accrued += item.vat_amount
        total_out += -item.amount
    return total_out


def offset_receivables(state: CompanyState, amount_to_deduct: int) -> tuple[int, int]:
    """상계 가능한 미정산 미수금에서 우선 차감하고 (상계액, 미상계 잔액)을 반환한다."""
    remaining = max(0, int(amount_to_deduct))
    offset_done = 0
    new_schedule: list[ScheduledCashFlow] = []
    for item in state.ledger.schedule:
        if remaining > 0 and item.offsettable and item.amount > 0:
            take = min(item.amount, remaining)
            item.amount -= take
            remaining -= take
            offset_done += take
            if item.amount > 0:
                new_schedule.append(item)
        else:
            new_schedule.append(item)
    state.ledger.schedule = new_schedule
    return offset_done, remaining


def delay_pending_receivables(
    state: CompanyState,
    week: int,
    window_weeks: int,
    delay_weeks: int,
) -> tuple[int, int]:
    """향후 window_weeks 이내 만기인 B2C 미정산 미수금의 입금 예정일을 delay_weeks만큼 보류한다."""
    horizon = week + max(1, int(window_weeks))
    shift = max(1, int(delay_weeks))
    held_count = 0
    held_amount = 0
    for item in state.ledger.schedule:
        if (
            item.type == EntryType.SETTLEMENT_IN
            and item.flow_class == FlowClass.INFLOW
            and item.amount > 0
            and week < item.due_week <= horizon
        ):
            item.due_week += shift
            held_count += 1
            held_amount += item.amount
    if held_count > 0:
        state.ledger.schedule.sort(key=lambda x: (x.due_week, x.flow_id))
    return held_count, held_amount


def check_bankruptcy(state: CompanyState, week: int, phase: str, config: Config) -> bool:
    """현금 잔고가 임계값 미만이면 즉시 파산 상태로 전환하고 원인을 기록한다."""
    threshold = config.scenario.bankruptcy.threshold
    if state.ledger.cash >= threshold:
        return False
    cause = EntryType.FIXED_COST
    for entry in state.ledger.week_entries:
        if entry.balance_after < threshold and entry.amount < 0:
            cause = entry.type
            break
    else:
        if state.ledger.week_entries:
            cause = state.ledger.week_entries[-1].type
    state.status = RunStatus.BANKRUPT
    state.bankruptcy = BankruptcyInfo(
        week=week,
        phase=phase,
        cause_entry_type=cause,
        cash_after=state.ledger.cash,
    )
    return True

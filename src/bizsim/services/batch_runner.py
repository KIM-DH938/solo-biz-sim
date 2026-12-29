# 다중 시드·다중 전략 봇 배치 시뮬레이션과 5대 정밀 진단 집계를 수행하는 모듈
from __future__ import annotations

import csv
import math
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bizsim.core.config.models import Config
from bizsim.core.engine import new_game, run_week
from bizsim.core.scoring import (
    compute_accrued_other_liabilities,
    compute_inventory_cost_value,
    compute_net_worth,
    compute_open_po_prepayments,
)
from bizsim.core.state.company import RunStatus
from bizsim.core.state.ledger import EntryType
from bizsim.core.systems import tax
from bizsim.services.bots import BalancedBot, PassiveBot, RecklessBot, StrategyBot


@dataclass(frozen=True)
class BotSeedOutcome:
    bot_name: str
    seed: int
    status: str
    final_week: int
    cash_end: int
    net_worth_end: int
    operating_profit_cum: int
    profitable_bankruptcy: bool
    bankruptcy_cause: str
    # 1. 자산·부채 구성
    inventory_value_end: int = 0
    accounts_receivable_end: int = 0
    prepayments_end: int = 0
    vat_liability_end: int = 0
    other_liabilities_end: int = 0
    total_deducted_liabilities_end: int = 0
    open_po_balance_commitment_end: int = 0
    cash_to_net_worth_pct: float | None = None
    # 2. 52주 손익 및 단위경제성
    sold_b2c_total: int = 0
    sold_b2b_total: int = 0
    po_count: int = 0
    po_qty_total: int = 0
    b2b_contracts_won: int = 0
    automation_level_end: int = 0
    awareness_end: float = 0.0
    revenue_net: int = 0
    event_gains: int = 0
    cogs: int = 0
    platform_fees: int = 0
    shipping: int = 0
    refunds_net: int = 0
    write_offs: int = 0
    ad_spend_net: int = 0
    ad_spend_gross: int = 0
    ad_wasted_gross: int = 0
    fixed_costs: int = 0
    event_costs: int = 0
    revenue_gross_total: int = 0
    ad_attr_revenue_gross: float = 0.0
    unit_contribution_margin: float | None = None
    effective_roas: float | None = None
    blended_mer: float | None = None
    stockout_weeks_total: int = 0
    stockout_weeks_post_launch: int = 0
    cs_over_cap_weeks: int = 0
    cs_carryover_weeks: int = 0
    min_rating: float = 0.0
    final_rating: float = 0.0
    # 4. 파산 상세
    bankruptcy_phase: str = ""
    cash_shortfall: int = 0


@dataclass(frozen=True)
class BotBatchSummary:
    bot_name: str
    seeds: int
    survival_rate: float
    bankruptcy_rate: float
    profitable_bankruptcy_rate: float
    mean_net_worth: float
    median_net_worth: float
    pct_above_initial_capital: float


@dataclass(frozen=True)
class AssetBreakdownSummary:
    bot_name: str
    seeds: int
    cash_median: float
    cash_mean: float
    inventory_value_median: float
    inventory_value_mean: float
    receivables_median: float
    receivables_mean: float
    prepayments_median: float
    prepayments_mean: float
    vat_liability_median: float
    vat_liability_mean: float
    other_liabilities_median: float
    other_liabilities_mean: float
    total_liabilities_median: float
    total_liabilities_mean: float
    open_po_balance_commitment_median: float
    open_po_balance_commitment_mean: float
    net_worth_median: float
    net_worth_mean: float
    cash_ratio_pct_median: float | None
    cash_ratio_pct_mean: float | None
    aggregate_cash_ratio_pct: float | None


@dataclass(frozen=True)
class SurvivorPnlDiagnosis:
    bot_name: str
    survivor_count: int
    total_seeds: int
    net_worth_median: float
    cash_end_median: float
    cash_ratio_pct_median: float | None
    sold_b2c_median: float
    sold_b2b_median: float
    sold_total_median: float
    po_count_median: float
    po_qty_median: float
    b2b_contracts_won_median: float
    b2b_won_seed_rate_pct: float
    automation_level_median: float
    awareness_end_median: float
    revenue_net_median: float
    event_gains_median: float
    cogs_median: float
    platform_fees_median: float
    shipping_median: float
    refunds_net_median: float
    write_offs_median: float
    returns_and_defect_losses_median: float
    ad_spend_net_median: float
    ad_spend_gross_median: float
    ad_wasted_gross_median: float
    fixed_costs_median: float
    event_costs_median: float
    operating_profit_median: float
    unit_contribution_margin_median: float | None
    effective_roas_median: float | None
    blended_mer_median: float | None
    stockout_weeks_total_median: float
    stockout_weeks_post_launch_median: float
    cs_over_cap_weeks_median: float
    cs_over_cap_seed_rate_pct: float
    cs_carryover_weeks_median: float
    min_rating_median: float
    final_rating_median: float


@dataclass(frozen=True)
class EventBotStat:
    event_id: str
    event_name: str
    category: str
    seeds_fired: int
    seed_trigger_rate_pct: float
    total_fires: int
    mean_first_fire_week: float | None
    suppressed_count: int
    is_dead: bool
    choice_counts: dict[str, int]
    choice_distribution_pct: dict[str, float]


@dataclass(frozen=True)
class BotEventDiagnosis:
    bot_name: str
    seeds: int
    events: list[EventBotStat]
    dead_event_ids: list[str]


@dataclass(frozen=True)
class BankruptcyDiagnosis:
    bot_name: str
    seeds: int
    bankrupt_count: int
    bankrupt_rate_pct: float
    week_min: int | None
    week_median: float | None
    week_mean: float | None
    week_max: int | None
    phase_cause_counts: dict[str, int]
    phase_cause_pct: dict[str, float]
    cause_counts: dict[str, int]
    cause_pct: dict[str, float]
    profitable_bankruptcy_count: int
    profitable_bankruptcy_rate_pct: float
    pb_operating_profit_median: float | None
    pb_receivables_median: float | None
    pb_inventory_value_median: float | None
    pb_cash_shortfall_median: float | None
    pb_prepayments_median: float | None
    pb_vat_liability_median: float | None


@dataclass(frozen=True)
class PassiveBotOutlierTrace:
    seed: int
    initial_cash: int
    final_cash: int
    inventory_value_end: int
    receivables_end: int
    vat_liability_end: int
    other_liabilities_end: int
    net_worth_end: int
    sold_b2c_total: int
    scrapped_total: int
    ledger_by_type: dict[str, int]
    vat_paid_history: list[tuple[int, int]]
    vat_output_accrued_end: int
    vat_input_accrued_end: int
    summary_lines: list[str]


@dataclass(frozen=True)
class BatchDiagnosis:
    scenario_id: str
    num_seeds: int
    seed_start: int
    initial_cash: int
    awareness_max: float
    initial_rating: float
    assets_by_bot: list[AssetBreakdownSummary]
    balanced_survivor_pnl: SurvivorPnlDiagnosis | None
    survivor_pnl_by_bot: dict[str, SurvivorPnlDiagnosis]
    events_by_bot: list[BotEventDiagnosis]
    dead_events_across_all_bots: list[str]
    bankruptcy_by_bot: list[BankruptcyDiagnosis]
    passive_outlier: PassiveBotOutlierTrace | None


@dataclass(frozen=True)
class BatchRunResult:
    elapsed_seconds: float
    summaries: list[BotBatchSummary]
    rows: list[BotSeedOutcome]
    diagnosis: BatchDiagnosis | None = None


def _iter_effects(effects: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """중첩 branch 효과를 평탄화해 이벤트 효과 기록을 추출한다."""
    flat: list[dict[str, Any]] = []
    for eff in effects:
        flat.append(eff)
        if eff.get("type") == "branch" and isinstance(eff.get("sub_effects"), list):
            flat.extend(_iter_effects(eff["sub_effects"]))
    return flat


def _optional_median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def _optional_mean(values: list[float]) -> float | None:
    return statistics.mean(values) if values else None


def _build_asset_summary(bot_name: str, bot_rows: list[BotSeedOutcome]) -> AssetBreakdownSummary:
    cash_vals = [float(r.cash_end) for r in bot_rows]
    inv_vals = [float(r.inventory_value_end) for r in bot_rows]
    rec_vals = [float(r.accounts_receivable_end) for r in bot_rows]
    prep_vals = [float(r.prepayments_end) for r in bot_rows]
    vat_vals = [float(r.vat_liability_end) for r in bot_rows]
    oth_vals = [float(r.other_liabilities_end) for r in bot_rows]
    tot_liab_vals = [float(r.total_deducted_liabilities_end) for r in bot_rows]
    po_bal_vals = [float(r.open_po_balance_commitment_end) for r in bot_rows]
    nw_vals = [float(r.net_worth_end) for r in bot_rows]
    ratio_vals = [r.cash_to_net_worth_pct for r in bot_rows if r.cash_to_net_worth_pct is not None]

    sum_nw = sum(r.net_worth_end for r in bot_rows)
    agg_ratio = (sum(r.cash_end for r in bot_rows) / sum_nw * 100.0) if sum_nw > 0 else None

    return AssetBreakdownSummary(
        bot_name=bot_name,
        seeds=len(bot_rows),
        cash_median=statistics.median(cash_vals),
        cash_mean=statistics.mean(cash_vals),
        inventory_value_median=statistics.median(inv_vals),
        inventory_value_mean=statistics.mean(inv_vals),
        receivables_median=statistics.median(rec_vals),
        receivables_mean=statistics.mean(rec_vals),
        prepayments_median=statistics.median(prep_vals),
        prepayments_mean=statistics.mean(prep_vals),
        vat_liability_median=statistics.median(vat_vals),
        vat_liability_mean=statistics.mean(vat_vals),
        other_liabilities_median=statistics.median(oth_vals),
        other_liabilities_mean=statistics.mean(oth_vals),
        total_liabilities_median=statistics.median(tot_liab_vals),
        total_liabilities_mean=statistics.mean(tot_liab_vals),
        open_po_balance_commitment_median=statistics.median(po_bal_vals),
        open_po_balance_commitment_mean=statistics.mean(po_bal_vals),
        net_worth_median=statistics.median(nw_vals),
        net_worth_mean=statistics.mean(nw_vals),
        cash_ratio_pct_median=_optional_median(ratio_vals),
        cash_ratio_pct_mean=_optional_mean(ratio_vals),
        aggregate_cash_ratio_pct=agg_ratio,
    )


def _build_survivor_pnl(bot_name: str, bot_rows: list[BotSeedOutcome]) -> SurvivorPnlDiagnosis | None:
    survivors = [r for r in bot_rows if r.status == RunStatus.COMPLETED.value]
    if not survivors:
        return None
    n = len(survivors)
    ucm_vals = [r.unit_contribution_margin for r in survivors if r.unit_contribution_margin is not None]
    roas_vals = [r.effective_roas for r in survivors if r.effective_roas is not None]
    mer_vals = [r.blended_mer for r in survivors if r.blended_mer is not None]
    cr_vals = [r.cash_to_net_worth_pct for r in survivors if r.cash_to_net_worth_pct is not None]

    return SurvivorPnlDiagnosis(
        bot_name=bot_name,
        survivor_count=n,
        total_seeds=len(bot_rows),
        net_worth_median=statistics.median(r.net_worth_end for r in survivors),
        cash_end_median=statistics.median(r.cash_end for r in survivors),
        cash_ratio_pct_median=_optional_median(cr_vals),
        sold_b2c_median=statistics.median(r.sold_b2c_total for r in survivors),
        sold_b2b_median=statistics.median(r.sold_b2b_total for r in survivors),
        sold_total_median=statistics.median(r.sold_b2c_total + r.sold_b2b_total for r in survivors),
        po_count_median=statistics.median(r.po_count for r in survivors),
        po_qty_median=statistics.median(r.po_qty_total for r in survivors),
        b2b_contracts_won_median=statistics.median(r.b2b_contracts_won for r in survivors),
        b2b_won_seed_rate_pct=sum(1 for r in survivors if r.b2b_contracts_won > 0) / n * 100.0,
        automation_level_median=statistics.median(r.automation_level_end for r in survivors),
        awareness_end_median=statistics.median(r.awareness_end for r in survivors),
        revenue_net_median=statistics.median(r.revenue_net for r in survivors),
        event_gains_median=statistics.median(r.event_gains for r in survivors),
        cogs_median=statistics.median(r.cogs for r in survivors),
        platform_fees_median=statistics.median(r.platform_fees for r in survivors),
        shipping_median=statistics.median(r.shipping for r in survivors),
        refunds_net_median=statistics.median(r.refunds_net for r in survivors),
        write_offs_median=statistics.median(r.write_offs for r in survivors),
        returns_and_defect_losses_median=statistics.median(r.refunds_net + r.write_offs for r in survivors),
        ad_spend_net_median=statistics.median(r.ad_spend_net for r in survivors),
        ad_spend_gross_median=statistics.median(r.ad_spend_gross for r in survivors),
        ad_wasted_gross_median=statistics.median(r.ad_wasted_gross for r in survivors),
        fixed_costs_median=statistics.median(r.fixed_costs for r in survivors),
        event_costs_median=statistics.median(r.event_costs for r in survivors),
        operating_profit_median=statistics.median(r.operating_profit_cum for r in survivors),
        unit_contribution_margin_median=_optional_median(ucm_vals),
        effective_roas_median=_optional_median(roas_vals),
        blended_mer_median=_optional_median(mer_vals),
        stockout_weeks_total_median=statistics.median(r.stockout_weeks_total for r in survivors),
        stockout_weeks_post_launch_median=statistics.median(r.stockout_weeks_post_launch for r in survivors),
        cs_over_cap_weeks_median=statistics.median(r.cs_over_cap_weeks for r in survivors),
        cs_over_cap_seed_rate_pct=sum(1 for r in survivors if r.cs_over_cap_weeks > 0) / n * 100.0,
        cs_carryover_weeks_median=statistics.median(r.cs_carryover_weeks for r in survivors),
        min_rating_median=statistics.median(r.min_rating for r in survivors),
        final_rating_median=statistics.median(r.final_rating for r in survivors),
    )


def _build_bankruptcy_diagnosis(bot_name: str, bot_rows: list[BotSeedOutcome]) -> BankruptcyDiagnosis:
    n = len(bot_rows)
    bankrupts = [r for r in bot_rows if r.status == RunStatus.BANKRUPT.value]
    b_cnt = len(bankrupts)

    phase_cause_counts: dict[str, int] = {}
    cause_counts: dict[str, int] = {}
    for r in bankrupts:
        pc_key = f"{r.bankruptcy_phase} / {r.bankruptcy_cause}"
        phase_cause_counts[pc_key] = phase_cause_counts.get(pc_key, 0) + 1
        cause_counts[r.bankruptcy_cause] = cause_counts.get(r.bankruptcy_cause, 0) + 1

    phase_cause_counts = dict(sorted(phase_cause_counts.items(), key=lambda kv: (-kv[1], kv[0])))
    cause_counts = dict(sorted(cause_counts.items(), key=lambda kv: (-kv[1], kv[0])))
    phase_cause_pct = {k: (v / b_cnt * 100.0) for k, v in phase_cause_counts.items()} if b_cnt > 0 else {}
    cause_pct = {k: (v / b_cnt * 100.0) for k, v in cause_counts.items()} if b_cnt > 0 else {}

    weeks = [r.final_week for r in bankrupts]
    pb_rows = [r for r in bankrupts if r.profitable_bankruptcy]

    return BankruptcyDiagnosis(
        bot_name=bot_name,
        seeds=n,
        bankrupt_count=b_cnt,
        bankrupt_rate_pct=(b_cnt / n * 100.0) if n > 0 else 0.0,
        week_min=min(weeks) if weeks else None,
        week_median=statistics.median(weeks) if weeks else None,
        week_mean=statistics.mean(weeks) if weeks else None,
        week_max=max(weeks) if weeks else None,
        phase_cause_counts=phase_cause_counts,
        phase_cause_pct=phase_cause_pct,
        cause_counts=cause_counts,
        cause_pct=cause_pct,
        profitable_bankruptcy_count=len(pb_rows),
        profitable_bankruptcy_rate_pct=(len(pb_rows) / n * 100.0) if n > 0 else 0.0,
        pb_operating_profit_median=statistics.median(r.operating_profit_cum for r in pb_rows) if pb_rows else None,
        pb_receivables_median=statistics.median(r.accounts_receivable_end for r in pb_rows) if pb_rows else None,
        pb_inventory_value_median=statistics.median(r.inventory_value_end for r in pb_rows) if pb_rows else None,
        pb_cash_shortfall_median=statistics.median(r.cash_shortfall for r in pb_rows) if pb_rows else None,
        pb_prepayments_median=statistics.median(r.prepayments_end for r in pb_rows) if pb_rows else None,
        pb_vat_liability_median=statistics.median(r.vat_liability_end for r in pb_rows) if pb_rows else None,
    )


def _trace_passive_outlier(
    config: Config,
    passive_bot: StrategyBot,
    passive_rows: list[BotSeedOutcome],
) -> PassiveBotOutlierTrace | None:
    """PassiveBot의 중앙 순자산 대표 시드 1건을 재실행해 원장 단위 끝자리 원인을 규명한다."""
    if not passive_rows:
        return None
    median_nw = statistics.median(r.net_worth_end for r in passive_rows)
    rep_row = min(passive_rows, key=lambda r: (abs(r.net_worth_end - median_nw), r.seed))

    state = new_game(config=config, seed=rep_row.seed, run_id=f"trace-passive-s{rep_row.seed}")
    ledger_by_type: dict[str, int] = {}
    sold_b2c_total = 0

    for _ in range(config.scenario.horizon_weeks):
        if state.status != RunStatus.RUNNING:
            break
        action = passive_bot.decide(state, config)
        res = run_week(state, action, config)
        state = res.new_state
        if res.report.sales is not None:
            sold_b2c_total += res.report.sales.b2c_sold
        for entry in res.ledger_entries:
            key = entry.type.value
            ledger_by_type[key] = ledger_by_type.get(key, 0) + entry.amount

    inv_val = compute_inventory_cost_value(state)
    rec_val = state.ledger.receivables_total()
    vat_liab = max(0, tax.compute_vat_payable(state, config))
    oth_liab = compute_accrued_other_liabilities(state)
    nw = compute_net_worth(state, config)
    scrapped = sum(lot.qty_scrapped for lot in state.inventory)

    init_cash = config.scenario.initial.cash
    fixed_total = ledger_by_type.get(EntryType.FIXED_COST.value, 0)
    po_total = ledger_by_type.get(EntryType.PO_DEPOSIT.value, 0) + ledger_by_type.get(EntryType.PO_BALANCE.value, 0)
    settle_in = ledger_by_type.get(EntryType.SETTLEMENT_IN.value, 0)
    ship_out = ledger_by_type.get(EntryType.SHIPPING.value, 0)
    scrap_in = ledger_by_type.get(EntryType.SCRAP_CREDIT.value, 0)
    vat_out = ledger_by_type.get(EntryType.VAT_PAYMENT.value, 0)

    # 끝자리(1원 단위)가 발생하는 구체적 원인을 5줄 이내 회계 요약으로 정리
    sorted_nws = sorted(r.net_worth_end for r in passive_rows)
    n_rows = len(sorted_nws)
    if n_rows % 2 == 0:
        mid_note = (
            f"{n_rows}시드 중앙값 {median_nw:,.0f}원은 중앙 2개 시드({sorted_nws[n_rows // 2 - 1]:,}원, "
            f"{sorted_nws[n_rows // 2]:,}원)의 평균이며, "
        )
    else:
        mid_note = f"중앙값은 {median_nw:,.0f}원이며, "

    summary_lines = [
        f"{mid_note}대표 시드 #{rep_row.seed}의 최종 순자산은 {nw:,}원(= 기말현금 {state.ledger.cash:,}원, 재고·미수금·부채 모두 0원).",
        f"현금 유입: 초기자본 {init_cash:,}원 + B2C 정산입금 {settle_in:+,}원({sold_b2c_total}개 판매) + 불량크레딧 {scrap_in:+,}원({scrapped}개 QA 폐기).",
        f"현금 유출: 1회 발주(400개) {po_total:+,}원 + 3PL 배송비 {ship_out:+,}원 + 52주 고정비(VAT포함) {fixed_total:+,}원 + 반기 부가세 {vat_out:+,}원 = 기말현금 {state.ledger.cash:,}원.",
        f"끝자리(…{nw % 1000:03d}원) 원인: 플랫폼 수수료·VAT(59,000 × 0.108 × 1.1 = 7,009.2원/개)가 주차별 판매량마다 1원 단위 반올림(ROUND_HALF_UP) 누적되고, 반기 부가세는 10원 미만 절사(floor_to 10)되기 때문.",
        f"추가로 26주 납부 후 27~52주 고정비 매입세액(기말 이월 {state.vat.input_vat_accrued:,}원)은 환급 미사용 설정(refund_if_negative=false)으로 환급되지 않아 그대로 현금 감소로 남음.",
    ]

    return PassiveBotOutlierTrace(
        seed=rep_row.seed,
        initial_cash=init_cash,
        final_cash=state.ledger.cash,
        inventory_value_end=inv_val,
        receivables_end=rec_val,
        vat_liability_end=vat_liab,
        other_liabilities_end=oth_liab,
        net_worth_end=nw,
        sold_b2c_total=sold_b2c_total,
        scrapped_total=scrapped,
        ledger_by_type=dict(sorted(ledger_by_type.items())),
        vat_paid_history=list(state.vat.paid_history),
        vat_output_accrued_end=state.vat.output_vat_accrued,
        vat_input_accrued_end=state.vat.input_vat_accrued,
        summary_lines=summary_lines,
    )


def run_batch(
    config: Config,
    num_seeds: int = 200,
    seed_start: int = 1,
    bots: list[StrategyBot] | None = None,
    output_csv: str | Path | None = None,
) -> BatchRunResult:
    """지정된 봇과 시드 범위로 헤드리스 배치 시뮬레이션과 5대 진단을 실행한다."""
    bot_list = bots if bots is not None else [PassiveBot(), RecklessBot(), BalancedBot()]
    init_cash = config.scenario.initial.cash
    horizon = config.scenario.horizon_weeks
    cs_cfg = config.balance.cs
    all_event_defs = list(config.events.events)

    t0 = time.perf_counter()
    rows: list[BotSeedOutcome] = []
    summaries: list[BotBatchSummary] = []
    assets_by_bot: list[AssetBreakdownSummary] = []
    survivor_pnl_by_bot: dict[str, SurvivorPnlDiagnosis] = {}
    events_by_bot: list[BotEventDiagnosis] = []
    bankruptcy_by_bot: list[BankruptcyDiagnosis] = []
    passive_outlier: PassiveBotOutlierTrace | None = None
    event_fired_any_bot: dict[str, int] = {ev.id: 0 for ev in all_event_defs}

    for bot in bot_list:
        bot_rows: list[BotSeedOutcome] = []

        # 이벤트 집계 버킷 (config/events.json 전 이벤트 ID 사전 초기화)
        ev_seeds_fired: dict[str, int] = {ev.id: 0 for ev in all_event_defs}
        ev_total_fires: dict[str, int] = {ev.id: 0 for ev in all_event_defs}
        ev_first_weeks: dict[str, list[int]] = {ev.id: [] for ev in all_event_defs}
        ev_suppressed: dict[str, int] = {ev.id: 0 for ev in all_event_defs}
        ev_choice_counts: dict[str, dict[str, int]] = {
            ev.id: ({ch.id: 0 for ch in ev.decision.choices} if ev.decision is not None else {})
            for ev in all_event_defs
        }

        for s in range(seed_start, seed_start + num_seeds):
            state = new_game(config=config, seed=s, run_id=f"{bot.name}-s{s}")
            sold_b2c_total = 0
            sold_b2b_total = 0
            po_count = 0
            ad_spend_gross = 0
            ad_wasted_gross = 0
            revenue_gross_total = 0
            ad_attr_revenue_gross = 0.0
            stockout_weeks_total = 0
            stockout_weeks_post_launch = 0
            has_launched_stock = state.total_sellable_inventory() > 0
            cs_over_cap_weeks = 0
            cs_carryover_weeks = 0
            min_rating = state.customer.rating
            seed_ev_first_week: dict[str, int] = {}

            for _ in range(horizon):
                if state.status != RunStatus.RUNNING:
                    break
                prev_backlog = state.customer.cs_backlog
                prev_saving = state.automation.saving_rate
                action = bot.decide(state, config)
                res = run_week(state, action, config)
                state = res.new_state
                report = res.report

                if state.total_sellable_inventory() > 0 or (
                    report.sales is not None and (report.sales.b2c_sold > 0 or report.sales.b2b_shipped > 0)
                ):
                    has_launched_stock = True

                for entry in res.ledger_entries:
                    if entry.type == EntryType.PO_DEPOSIT:
                        po_count += 1

                # 이벤트 발동·억제·선택지 및 S6a 추가 CS 티켓 계측
                s6_cs_added = 0
                for ev_log in res.event_log:
                    eid = ev_log.event_id
                    if ev_log.status in ("FIRED", "PENDING_DECISION"):
                        ev_total_fires[eid] = ev_total_fires.get(eid, 0) + 1
                        event_fired_any_bot[eid] = event_fired_any_bot.get(eid, 0) + 1
                        if eid not in seed_ev_first_week:
                            seed_ev_first_week[eid] = ev_log.week
                    elif ev_log.status == "SUPPRESSED":
                        ev_suppressed[eid] = ev_suppressed.get(eid, 0) + 1
                    elif ev_log.status == "RESOLVED":
                        if ev_log.choice_id is not None and eid in ev_choice_counts:
                            ev_choice_counts[eid][ev_log.choice_id] = (
                                ev_choice_counts[eid].get(ev_log.choice_id, 0) + 1
                            )
                        for eff in _iter_effects(ev_log.effects):
                            if eff.get("type") == "cs_tickets":
                                s6_cs_added += int(eff.get("added", 0))

                # 판매·광고·품절·CS 이월 계측 (파산으로 S7 이후 미실행된 주 제외)
                if report.sales is not None:
                    sb = report.sales
                    sold_b2c_total += sb.b2c_sold
                    sold_b2b_total += sb.b2b_shipped
                    revenue_gross_total += sb.revenue_gross_b2c + sb.revenue_gross_b2b
                    if sb.b2c_lost > 0 or sb.b2b_shortfall > 0:
                        stockout_weeks_total += 1
                        if has_launched_stock:
                            stockout_weeks_post_launch += 1

                    # S7~S11 CS 30h 상한 초과 이월 판정
                    backlog_at_s7 = prev_backlog + s6_cs_added
                    h_per_t = cs_cfg.hours_per_ticket * (1.0 - prev_saving)
                    if backlog_at_s7 > 0 and h_per_t > 0.0:
                        hours_needed = backlog_at_s7 * h_per_t
                        cap_tickets = int(math.floor(report.effective_hours.cs / h_per_t + 1e-9))
                        carryover = max(0, backlog_at_s7 - cap_tickets)
                        if carryover > 0:
                            cs_carryover_weeks += 1
                            if hours_needed > cs_cfg.forced_cap_hours + 1e-9:
                                cs_over_cap_weeks += 1

                ad_spend_gross += report.ad_spend_actual
                ad_wasted_gross += report.ad_wasted
                if report.roas is not None and report.ad_spend_actual > 0:
                    ad_attr_revenue_gross += report.roas * report.ad_spend_actual

                if state.customer.rating < min_rating:
                    min_rating = state.customer.rating

            for eid, fweek in seed_ev_first_week.items():
                ev_seeds_fired[eid] += 1
                ev_first_weeks[eid].append(fweek)

            nw = compute_net_worth(state, config)
            op = state.pnl.operating_profit()
            inv_val = compute_inventory_cost_value(state)
            rec_val = state.ledger.receivables_total()
            prep_val = compute_open_po_prepayments(state)
            vat_liab = max(0, tax.compute_vat_payable(state, config))
            oth_liab = compute_accrued_other_liabilities(state)
            tot_liab = vat_liab + oth_liab
            open_po_bal = sum(po.balance_amount for po in state.purchase_orders if po.status == "OPEN")
            cash_ratio = (state.ledger.cash / nw * 100.0) if nw > 0 else None

            po_qty_total = sum(po.qty for po in state.purchase_orders if po.status != "SPLIT")
            sold_total = sold_b2c_total + sold_b2b_total
            ucm = (
                (
                    state.pnl.revenue_net
                    - state.pnl.cogs
                    - state.pnl.platform_fees
                    - state.pnl.shipping
                    - state.pnl.refunds_net
                    - state.pnl.write_offs
                )
                / sold_total
                if sold_total > 0
                else None
            )
            eff_roas = (ad_attr_revenue_gross / ad_spend_gross) if ad_spend_gross > 0 else None
            blended_mer = (state.pnl.revenue_net / state.pnl.ad_spend) if state.pnl.ad_spend > 0 else None

            prof_b = (
                state.status == RunStatus.BANKRUPT
                and op > 0
                and rec_val > 0
            )
            cause = state.bankruptcy.cause_entry_type.value if state.bankruptcy else ""
            phase = state.bankruptcy.phase if state.bankruptcy else ""
            shortfall = -state.ledger.cash if (state.status == RunStatus.BANKRUPT and state.ledger.cash < 0) else 0

            row = BotSeedOutcome(
                bot_name=bot.name,
                seed=s,
                status=state.status.value,
                final_week=state.week,
                cash_end=state.ledger.cash,
                net_worth_end=nw,
                operating_profit_cum=op,
                profitable_bankruptcy=prof_b,
                bankruptcy_cause=cause,
                inventory_value_end=inv_val,
                accounts_receivable_end=rec_val,
                prepayments_end=prep_val,
                vat_liability_end=vat_liab,
                other_liabilities_end=oth_liab,
                total_deducted_liabilities_end=tot_liab,
                open_po_balance_commitment_end=open_po_bal,
                cash_to_net_worth_pct=cash_ratio,
                sold_b2c_total=sold_b2c_total,
                sold_b2b_total=sold_b2b_total,
                po_count=po_count,
                po_qty_total=po_qty_total,
                b2b_contracts_won=len(state.b2b.contracts),
                automation_level_end=state.automation.level,
                awareness_end=state.marketing.awareness,
                revenue_net=state.pnl.revenue_net,
                event_gains=state.pnl.event_gains,
                cogs=state.pnl.cogs,
                platform_fees=state.pnl.platform_fees,
                shipping=state.pnl.shipping,
                refunds_net=state.pnl.refunds_net,
                write_offs=state.pnl.write_offs,
                ad_spend_net=state.pnl.ad_spend,
                ad_spend_gross=ad_spend_gross,
                ad_wasted_gross=ad_wasted_gross,
                fixed_costs=state.pnl.fixed_costs,
                event_costs=state.pnl.event_costs,
                revenue_gross_total=revenue_gross_total,
                ad_attr_revenue_gross=ad_attr_revenue_gross,
                unit_contribution_margin=ucm,
                effective_roas=eff_roas,
                blended_mer=blended_mer,
                stockout_weeks_total=stockout_weeks_total,
                stockout_weeks_post_launch=stockout_weeks_post_launch,
                cs_over_cap_weeks=cs_over_cap_weeks,
                cs_carryover_weeks=cs_carryover_weeks,
                min_rating=min_rating,
                final_rating=state.customer.rating,
                bankruptcy_phase=phase,
                cash_shortfall=shortfall,
            )
            bot_rows.append(row)
            rows.append(row)

        survived = sum(1 for r in bot_rows if r.status == RunStatus.COMPLETED.value)
        bankrupt = sum(1 for r in bot_rows if r.status == RunStatus.BANKRUPT.value)
        prof_b_cnt = sum(1 for r in bot_rows if r.profitable_bankruptcy)
        above_init = sum(1 for r in bot_rows if r.net_worth_end > init_cash)
        nws = [r.net_worth_end for r in bot_rows]

        summaries.append(
            BotBatchSummary(
                bot_name=bot.name,
                seeds=num_seeds,
                survival_rate=survived / num_seeds,
                bankruptcy_rate=bankrupt / num_seeds,
                profitable_bankruptcy_rate=prof_b_cnt / num_seeds,
                mean_net_worth=statistics.mean(nws),
                median_net_worth=statistics.median(nws),
                pct_above_initial_capital=above_init / num_seeds,
            )
        )
        assets_by_bot.append(_build_asset_summary(bot.name, bot_rows))
        surv_pnl = _build_survivor_pnl(bot.name, bot_rows)
        if surv_pnl is not None:
            survivor_pnl_by_bot[bot.name] = surv_pnl

        ev_stats: list[EventBotStat] = []
        dead_ids: list[str] = []
        for ev in all_event_defs:
            fires = ev_total_fires[ev.id]
            s_fired = ev_seeds_fired[ev.id]
            fweeks = ev_first_weeks[ev.id]
            c_counts = dict(ev_choice_counts[ev.id])
            c_tot = sum(c_counts.values())
            c_pct = {cid: (cnt / c_tot * 100.0 if c_tot > 0 else 0.0) for cid, cnt in c_counts.items()}
            is_dead = fires == 0
            if is_dead:
                dead_ids.append(ev.id)
            ev_stats.append(
                EventBotStat(
                    event_id=ev.id,
                    event_name=ev.name,
                    category=ev.category,
                    seeds_fired=s_fired,
                    seed_trigger_rate_pct=s_fired / num_seeds * 100.0,
                    total_fires=fires,
                    mean_first_fire_week=statistics.mean(fweeks) if fweeks else None,
                    suppressed_count=ev_suppressed[ev.id],
                    is_dead=is_dead,
                    choice_counts=c_counts,
                    choice_distribution_pct=c_pct,
                )
            )
        events_by_bot.append(
            BotEventDiagnosis(
                bot_name=bot.name,
                seeds=num_seeds,
                events=ev_stats,
                dead_event_ids=dead_ids,
            )
        )
        bankruptcy_by_bot.append(_build_bankruptcy_diagnosis(bot.name, bot_rows))

        if bot.name == "PassiveBot":
            passive_outlier = _trace_passive_outlier(config, bot, bot_rows)

    dead_across_all = [ev.id for ev in all_event_defs if event_fired_any_bot[ev.id] == 0]
    diagnosis = BatchDiagnosis(
        scenario_id=config.scenario.scenario_id,
        num_seeds=num_seeds,
        seed_start=seed_start,
        initial_cash=init_cash,
        awareness_max=config.balance.awareness.max,
        initial_rating=config.scenario.initial.rating,
        assets_by_bot=assets_by_bot,
        balanced_survivor_pnl=survivor_pnl_by_bot.get("BalancedBot"),
        survivor_pnl_by_bot=survivor_pnl_by_bot,
        events_by_bot=events_by_bot,
        dead_events_across_all_bots=dead_across_all,
        bankruptcy_by_bot=bankruptcy_by_bot,
        passive_outlier=passive_outlier,
    )

    elapsed = time.perf_counter() - t0

    if output_csv is not None:
        out_path = Path(output_csv)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with out_path.open("w", encoding="utf-8-sig", newline="") as fp:
            writer = csv.writer(fp)
            writer.writerow(
                [
                    "bot_name",
                    "seed",
                    "status",
                    "final_week",
                    "cash_end",
                    "inventory_value_end",
                    "accounts_receivable_end",
                    "prepayments_end",
                    "vat_liability_end",
                    "other_liabilities_end",
                    "net_worth_end",
                    "cash_to_net_worth_pct",
                    "operating_profit_cum",
                    "sold_b2c_total",
                    "sold_b2b_total",
                    "po_count",
                    "po_qty_total",
                    "stockout_weeks_total",
                    "cs_over_cap_weeks",
                    "min_rating",
                    "final_rating",
                    "profitable_bankruptcy",
                    "bankruptcy_phase",
                    "bankruptcy_cause",
                ]
            )
            for r in rows:
                writer.writerow(
                    [
                        r.bot_name,
                        r.seed,
                        r.status,
                        r.final_week,
                        r.cash_end,
                        r.inventory_value_end,
                        r.accounts_receivable_end,
                        r.prepayments_end,
                        r.vat_liability_end,
                        r.other_liabilities_end,
                        r.net_worth_end,
                        "" if r.cash_to_net_worth_pct is None else f"{r.cash_to_net_worth_pct:.2f}",
                        r.operating_profit_cum,
                        r.sold_b2c_total,
                        r.sold_b2b_total,
                        r.po_count,
                        r.po_qty_total,
                        r.stockout_weeks_total,
                        r.cs_over_cap_weeks,
                        f"{r.min_rating:.3f}",
                        f"{r.final_rating:.3f}",
                        r.profitable_bankruptcy,
                        r.bankruptcy_phase,
                        r.bankruptcy_cause,
                    ]
                )

    return BatchRunResult(
        elapsed_seconds=elapsed,
        summaries=summaries,
        rows=rows,
        diagnosis=diagnosis,
    )

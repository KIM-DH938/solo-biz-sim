# 배치 시뮬레이션 5대 밸런스 정밀 진단 결과를 터미널 요약과 마크다운 리포트로 렌더링하는 모듈
from __future__ import annotations

import datetime as dt
from pathlib import Path

from bizsim.services.batch_runner import (
    BatchDiagnosis,
    BatchRunResult,
    EventBotStat,
)


def _fmt_krw(val: float | int | None) -> str:
    if val is None:
        return "-"
    return f"{val:,.0f}원"


def _fmt_signed_krw(val: float | int | None) -> str:
    if val is None:
        return "-"
    return f"{val:+,.0f}원"


def _fmt_pct(val: float | None) -> str:
    if val is None:
        return "-"
    return f"{val:.1f}%"


def _fmt_num(val: float | None, digits: int = 1) -> str:
    if val is None:
        return "-"
    return f"{val:,.{digits}f}"


def _format_choices(ev: EventBotStat) -> str:
    if not ev.choice_counts:
        return "선택지 없음(자동)"
    total = sum(ev.choice_counts.values())
    if total == 0:
        return "미해소(0회)"
    parts = [
        f"`{cid}` {ev.choice_distribution_pct[cid]:.1f}%({cnt})"
        for cid, cnt in ev.choice_counts.items()
    ]
    return ", ".join(parts)


def render_terminal_diagnosis(result: BatchRunResult) -> str:
    """터미널 출력용 5대 진단 요약 문자열을 생성한다."""
    diag = result.diagnosis
    if diag is None:
        return ""

    lines: list[str] = []
    lines.append("\n================ 5대 밸런스 정밀 진단 요약 ================")

    lines.append("\n[1] 종료(또는 파산) 시점 자산 구성 분해 (중앙값 / 평균)")
    for a in diag.assets_by_bot:
        lines.append(
            f"  - {a.bot_name:<12} 순자산 {_fmt_krw(a.net_worth_median)} ({_fmt_krw(a.net_worth_mean)}) | "
            f"현금 {_fmt_krw(a.cash_median)} | 재고 {_fmt_krw(a.inventory_value_median)} | "
            f"미수금 {_fmt_krw(a.receivables_median)} | 선급금 {_fmt_krw(a.prepayments_median)} | "
            f"차감부채 {_fmt_krw(a.total_liabilities_median)} | 현금비중 중앙 {_fmt_pct(a.cash_ratio_pct_median)}"
        )

    bal = diag.balanced_survivor_pnl
    if bal is not None:
        lines.append(
            f"\n[2] BalancedBot 생존 시드({bal.survivor_count}/{bal.total_seeds}) 52주 손익·단위경제성 (중앙값)"
        )
        lines.append(
            f"  - 판매량 B2C {bal.sold_b2c_median:,.0f}개 / B2B {bal.sold_b2b_median:,.0f}개 "
            f"(합계 {bal.sold_total_median:,.0f}개) | 발주 {bal.po_count_median:.1f}회 ({bal.po_qty_median:,.0f}개)"
        )
        lines.append(
            f"  - 순매출 {_fmt_krw(bal.revenue_net_median)} | COGS {_fmt_krw(bal.cogs_median)} | "
            f"수수료 {_fmt_krw(bal.platform_fees_median)} | 3PL물류 {_fmt_krw(bal.shipping_median)} | "
            f"반품·불량 {_fmt_krw(bal.returns_and_defect_losses_median)} | 광고 {_fmt_krw(bal.ad_spend_net_median)} | "
            f"고정비 {_fmt_krw(bal.fixed_costs_median)} | 이벤트비용 {_fmt_krw(bal.event_costs_median)} | "
            f"영업이익 {_fmt_signed_krw(bal.operating_profit_median)}"
        )
        lines.append(
            f"  - 대당 공헌이익 {_fmt_krw(bal.unit_contribution_margin_median)} | "
            f"실질 ROAS {_fmt_num(bal.effective_roas_median, 2)}x (MER {_fmt_num(bal.blended_mer_median, 2)}x) | "
            f"품절 {bal.stockout_weeks_total_median:.1f}주(출시후 {bal.stockout_weeks_post_launch_median:.1f}주) | "
            f"CS 30h초과 이월 {bal.cs_over_cap_weeks_median:.1f}회(발생시드 {bal.cs_over_cap_seed_rate_pct:.1f}%) | "
            f"평점 최저 {bal.min_rating_median:.2f} / 종료 {bal.final_rating_median:.2f}"
        )

    lines.append("\n[3] 이벤트별 발동률 요약")
    for bev in diag.events_by_bot:
        dead_txt = ", ".join(bev.dead_event_ids) if bev.dead_event_ids else "없음"
        ev_parts = [f"{e.event_id}={e.seed_trigger_rate_pct:.1f}%({e.total_fires}회)" for e in bev.events]
        lines.append(f"  - {bev.bot_name:<12} " + " | ".join(ev_parts) + f" | 사문화: {dead_txt}")
    if diag.dead_events_across_all_bots:
        lines.append(
            f"  [경고] 3봇 전체 사문화(0% 발동) 이벤트: {', '.join(diag.dead_events_across_all_bots)}"
        )

    lines.append("\n[4] 파산 및 흑자 도산 정밀 분석")
    for bd in diag.bankruptcy_by_bot:
        if bd.bankrupt_count == 0:
            lines.append(f"  - {bd.bot_name:<12} 파산 0건 (0.0%)")
            continue
        top_cause = ", ".join(
            f"{k} {bd.phase_cause_pct[k]:.1f}%({v})" for k, v in bd.phase_cause_counts.items()
        )
        lines.append(
            f"  - {bd.bot_name:<12} 파산 {bd.bankrupt_count}건({bd.bankrupt_rate_pct:.1f}%) | "
            f"주차 최소 {bd.week_min} / 중앙 {_fmt_num(bd.week_median)} / 평균 {_fmt_num(bd.week_mean)} / 최대 {bd.week_max}"
        )
        lines.append(f"      사유: {top_cause}")
        if bd.profitable_bankruptcy_count > 0:
            lines.append(
                f"      흑자도산({bd.profitable_bankruptcy_count}건) 중앙 스냅샷: "
                f"누적영업이익 {_fmt_signed_krw(bd.pb_operating_profit_median)} | "
                f"미수금 {_fmt_krw(bd.pb_receivables_median)} | 재고 {_fmt_krw(bd.pb_inventory_value_median)} | "
                f"현금부족액 {_fmt_krw(bd.pb_cash_shortfall_median)}"
            )

    if diag.passive_outlier is not None:
        lines.append(f"\n[5] PassiveBot 끝자리 추적 (대표 시드 #{diag.passive_outlier.seed})")
        for sline in diag.passive_outlier.summary_lines:
            lines.append(f"  - {sline}")

    return "\n".join(lines)


def render_diagnosis_markdown(result: BatchRunResult) -> str:
    """마크다운 형식의 5대 밸런스 정밀 진단 리포트를 생성한다."""
    diag = result.diagnosis
    if diag is None:
        raise ValueError("BatchRunResult에 diagnosis 데이터가 없습니다.")

    today = dt.date.today().isoformat()
    lines: list[str] = []
    lines.append(f"# 밸런스 정밀 진단 리포트 (`{diag.scenario_id}`)")
    lines.append("")
    lines.append(f"- 생성일: {today}")
    lines.append(
        f"- 실험 조건: 3봇 × {diag.num_seeds}시드 (seed {diag.seed_start}..{diag.seed_start + diag.num_seeds - 1}), "
        f"초기자본 {diag.initial_cash:,}원, 실행 시간 {result.elapsed_seconds:.2f}초"
    )
    lines.append("- 집계 기준: 현재 설정(`config/*.json`)과 3종 기준 봇으로 결정론적 배치 실행 후 5대 진단 지표를 산출한다.")
    lines.append("")

    # 0. 전체 요약표
    lines.append(f"## 0. 3봇 × {diag.num_seeds}시드 기본 성적 요약")
    lines.append("")
    lines.append("| 봇 | 시드 수 | 생존율 | 파산율 | 흑자도산율 | 중앙 순자산 | 평균 순자산 | 초기자본 초과율 |")
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for s in result.summaries:
        lines.append(
            f"| {s.bot_name} | {s.seeds} | {s.survival_rate*100:.1f}% | {s.bankruptcy_rate*100:.1f}% | "
            f"{s.profitable_bankruptcy_rate*100:.1f}% | {_fmt_krw(s.median_net_worth)} | "
            f"{_fmt_krw(s.mean_net_worth)} | {s.pct_above_initial_capital*100:.1f}% |"
        )
    lines.append("")

    # 1. 자산 구성 분해
    lines.append("## 1. 종료(또는 파산) 시점 자산 구성 분해")
    lines.append("")
    lines.append(
        "순자산 산식(`scoring.compute_net_worth`) = `현금 + 재고원가 + 정산대기 미수금 + 미입고 선급금 − 미납 부가세 − 기타 확정 미지급금`. "
        "미결제 발주 잔금 약정은 향후 재고 입고와 맞교환되므로 순자산 차감 항목에는 포함되지 않으나 참고 열로 함께 표기한다."
    )
    lines.append("")
    lines.append("### 1-1. 중앙값 기준")
    lines.append("")
    lines.append(
        "| 봇 | 현금 잔고 | 재고 원가 | 정산대기 미수금 | 미입고 선급금 | 미납 부가세 | 기타 미지급 | 차감부채 계 | 최종 순자산 | 순자산 대비 현금비중 | (참고) 미결제 PO잔금 |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for a in diag.assets_by_bot:
        lines.append(
            f"| {a.bot_name} | {_fmt_krw(a.cash_median)} | {_fmt_krw(a.inventory_value_median)} | "
            f"{_fmt_krw(a.receivables_median)} | {_fmt_krw(a.prepayments_median)} | "
            f"{_fmt_krw(a.vat_liability_median)} | {_fmt_krw(a.other_liabilities_median)} | "
            f"{_fmt_krw(a.total_liabilities_median)} | {_fmt_krw(a.net_worth_median)} | "
            f"{_fmt_pct(a.cash_ratio_pct_median)} | {_fmt_krw(a.open_po_balance_commitment_median)} |"
        )
    lines.append("")

    lines.append("### 1-2. 평균 기준")
    lines.append("")
    lines.append(
        "| 봇 | 현금 잔고 | 재고 원가 | 정산대기 미수금 | 미입고 선급금 | 미납 부가세 | 기타 미지급 | 차감부채 계 | 최종 순자산 | 시드별 현금비중 평균 | 합산 현금/순자산 |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|")
    for a in diag.assets_by_bot:
        lines.append(
            f"| {a.bot_name} | {_fmt_krw(a.cash_mean)} | {_fmt_krw(a.inventory_value_mean)} | "
            f"{_fmt_krw(a.receivables_mean)} | {_fmt_krw(a.prepayments_mean)} | "
            f"{_fmt_krw(a.vat_liability_mean)} | {_fmt_krw(a.other_liabilities_mean)} | "
            f"{_fmt_krw(a.total_liabilities_mean)} | {_fmt_krw(a.net_worth_mean)} | "
            f"{_fmt_pct(a.cash_ratio_pct_mean)} | {_fmt_pct(a.aggregate_cash_ratio_pct)} |"
        )
    lines.append("")

    # 2. BalancedBot 52주 손익 및 단위경제성
    lines.append("## 2. BalancedBot 52주 손익(P&L) 및 단위 경제성 해부")
    lines.append("")
    bal = diag.balanced_survivor_pnl
    if bal is None:
        lines.append("생존한 BalancedBot 시드가 없어 손익 해부를 산출할 수 없다.")
    else:
        lines.append(
            f"대상 표본은 52주 완주에 성공한 `BalancedBot` **{bal.survivor_count}개 시드(전체 {bal.total_seeds}개 중 {bal.survivor_count/bal.total_seeds*100:.1f}%)**이며, 모든 금액은 D1 규칙에 따른 **VAT 제외 순액**의 시드별 중앙값이다."
        )
        lines.append("")
        lines.append("### 2-1. 판매·발주·운영 볼륨 (생존 시드 중앙값)")
        lines.append("")
        lines.append("| 지표 | 중앙값 | 비고 |")
        lines.append("|---|---:|---|")
        lines.append(f"| 누적 B2C 판매량 | {bal.sold_b2c_median:,.0f}개 | |")
        lines.append(f"| 누적 B2B 판매량 | {bal.sold_b2b_median:,.0f}개 | B2B 1건 이상 성사 시드 {bal.b2b_won_seed_rate_pct:.1f}% (계약 수 중앙 {bal.b2b_contracts_won_median:.1f}건) |")
        lines.append(f"| 총 누적 판매량 (B2C + B2B) | {bal.sold_total_median:,.0f}개 | |")
        lines.append(f"| 총 발주 횟수 / 수량 | {bal.po_count_median:.1f}회 / {bal.po_qty_median:,.0f}개 | MOQ 400개 기준 |")
        lines.append(
            f"| 종료 시점 자동화 레벨 / 인지도 | Lv.{bal.automation_level_median:.0f} / {bal.awareness_end_median:.2f} | 인지도 상한 {diag.awareness_max:.2f} |"
        )
        lines.append(
            f"| 생존 시드 중앙 순자산 / 기말 현금 | {_fmt_krw(bal.net_worth_median)} / {_fmt_krw(bal.cash_end_median)} | 생존 시드 현금 비중 중앙 {_fmt_pct(bal.cash_ratio_pct_median)} |"
        )
        lines.append("")

        lines.append("### 2-2. 52주 손익계산서 (VAT 제외, 생존 시드 항목별 중앙값)")
        lines.append("")
        lines.append("| 손익 항목 | 중앙값 | 순매출 대비 비율 |")
        lines.append("|---|---:|---:|")
        rev = bal.revenue_net_median if bal.revenue_net_median > 0 else 1.0
        pnl_rows = [
            ("순매출 (B2C + B2B, VAT 제외)", bal.revenue_net_median, 100.0),
            ("이벤트 기타 수익 (`event_gains`)", bal.event_gains_median, bal.event_gains_median / rev * 100.0),
            ("(-) 매출원가 (COGS)", -bal.cogs_median, -bal.cogs_median / rev * 100.0),
            ("(-) 플랫폼 판매수수료 (VAT 제외)", -bal.platform_fees_median, -bal.platform_fees_median / rev * 100.0),
            ("(-) 3PL 물류·택배비 (VAT 제외)", -bal.shipping_median, -bal.shipping_median / rev * 100.0),
            ("(-) 반품·불량 손실 계 (`refunds_net + write_offs`)", -bal.returns_and_defect_losses_median, -bal.returns_and_defect_losses_median / rev * 100.0),
            ("    └ 반품 순매출 차감 (`refunds_net`)", -bal.refunds_net_median, -bal.refunds_net_median / rev * 100.0),
            ("    └ 불량 폐기 순손실 (`write_offs`, 공장크레딧 차감 후)", -bal.write_offs_median, -bal.write_offs_median / rev * 100.0),
            ("(-) 광고비 (VAT 제외)", -bal.ad_spend_net_median, -bal.ad_spend_net_median / rev * 100.0),
            ("(-) 고정비 + 자동화 구독료 (VAT 제외)", -bal.fixed_costs_median, -bal.fixed_costs_median / rev * 100.0),
            ("(-) 이벤트 현금비용 (`event_costs`)", -bal.event_costs_median, -bal.event_costs_median / rev * 100.0),
            ("**최종 누적 영업이익 (VAT 제외)**", bal.operating_profit_median, bal.operating_profit_median / rev * 100.0),
        ]
        for label, amt, pct in pnl_rows:
            lines.append(f"| {label} | {_fmt_signed_krw(amt)} | {pct:+.1f}% |")
        lines.append("")

        lines.append("### 2-3. 단위 경제성·품질·CS 지표 (생존 시드 중앙값)")
        lines.append("")
        lines.append("| 핵심 지표 | 중앙값 | 해석 |")
        lines.append("|---|---:|---|")
        lines.append(
            f"| 대당 실질 공헌이익 | {_fmt_krw(bal.unit_contribution_margin_median)} | `(순매출 − COGS − 수수료 − 3PL − 반품·불량) / 누적 판매량` |"
        )
        lines.append(
            f"| 광고 귀속 실질 ROAS | {_fmt_num(bal.effective_roas_median, 2)}x | 총 광고집행액(VAT포함) 중앙 {_fmt_krw(bal.ad_spend_gross_median)}, 품절 낭비 {_fmt_krw(bal.ad_wasted_gross_median)} |"
        )
        lines.append(
            f"| 광고비 대비 전체 순매출 배수 (MER) | {_fmt_num(bal.blended_mer_median, 2)}x | `순매출 / VAT 제외 광고비` |"
        )
        lines.append(
            f"| 총 품절 발생 주수 (초기 3주 포함 / 출시 후) | {bal.stockout_weeks_total_median:.1f}주 / {bal.stockout_weeks_post_launch_median:.1f}주 | 초기 1~3주 리드타임 품절 3주 포함 |"
        )
        lines.append(
            f"| CS 30시간 상한 초과(이월 발생) 횟수 | {bal.cs_over_cap_weeks_median:.1f}회 | 1회 이상 발생 시드 비율 {bal.cs_over_cap_seed_rate_pct:.1f}% (전체 이월 주수 중앙 {bal.cs_carryover_weeks_median:.1f}주) |"
        )
        lines.append(
            f"| 시뮬레이션 중 최저 평점 / 종료 시점 평점 | {bal.min_rating_median:.2f} / {bal.final_rating_median:.2f} | 초기 평점 {diag.initial_rating:.2f} 대비 |"
        )
    lines.append("")

    # 3. 이벤트별 실제 발동률 및 선택지 분포
    lines.append("## 3. 이벤트별 실제 발동률 및 선택지 분포")
    lines.append("")
    if diag.dead_events_across_all_bots:
        lines.append(
            f"> [!WARNING]\n> **3봇 전체 사문화(Dead) 이벤트 (발동률 0.0%):** "
            + ", ".join(f"`{eid}`" for eid in diag.dead_events_across_all_bots)
        )
        lines.append("")

    for bev in diag.events_by_bot:
        lines.append(f"### 3-{diag.events_by_bot.index(bev) + 1}. `{bev.bot_name}` ({bev.seeds}시드)")
        lines.append("")
        lines.append(
            "| 이벤트 ID | 이벤트명 | 발동 시드 비율 | 총 발동 횟수 | 평균 최초 발동 주 | 억제(SUPPRESSED) | 선택지 분포 | 상태 |"
        )
        lines.append("|---|---|---:|---:|---:|---:|---|---|")
        for ev in bev.events:
            first_w = f"W{ev.mean_first_fire_week:.1f}" if ev.mean_first_fire_week is not None else "-"
            status_tag = "⚠️ **사문화(Dead, 0%)**" if ev.is_dead else "정상"
            lines.append(
                f"| `{ev.event_id}` | {ev.event_name} | {ev.seed_trigger_rate_pct:.1f}% ({ev.seeds_fired}/{bev.seeds}) | "
                f"{ev.total_fires}회 | {first_w} | {ev.suppressed_count}회 | {_format_choices(ev)} | {status_tag} |"
            )
        lines.append("")

    # 4. 흑자 도산 및 파산 원인 정밀 분석
    lines.append("## 4. 흑자 도산 및 파산 원인 정밀 분석")
    lines.append("")
    lines.append("### 4-1. 봇별 파산 주차 분포 및 결정타 사유")
    lines.append("")
    lines.append(
        "| 봇 | 파산 건수(비율) | 파산 주차 (최소 / 중앙 / 평균 / 최대) | 파이프라인 지점 및 출금 사유 비중 |"
    )
    lines.append("|---|---:|---|---|")
    for bd in diag.bankruptcy_by_bot:
        if bd.bankrupt_count == 0:
            lines.append(f"| {bd.bot_name} | 0건 (0.0%) | - | 파산 없음 |")
            continue
        w_str = f"W{bd.week_min} / W{bd.week_median:.1f} / W{bd.week_mean:.1f} / W{bd.week_max}"
        causes_str = ", ".join(
            f"`{k}` {bd.phase_cause_pct[k]:.1f}%({v})" for k, v in bd.phase_cause_counts.items()
        )
        lines.append(
            f"| {bd.bot_name} | {bd.bankrupt_count}건 ({bd.bankrupt_rate_pct:.1f}%) | {w_str} | {causes_str} |"
        )
    lines.append("")

    lines.append("### 4-2. 흑자 도산 시점 스냅샷 중앙값 (누적 영업이익 > 0 및 미수금 > 0)")
    lines.append("")
    lines.append(
        "| 봇 | 흑자도산 건수(전체 대비) | 당시 누적 영업이익 | 묶여 있던 미수금 | 보유 재고 원가 | 미입고 선급금 | 미납 부가세 | 부족했던 현금액 |"
    )
    lines.append("|---|---:|---:|---:|---:|---:|---:|---:|")
    for bd in diag.bankruptcy_by_bot:
        if bd.profitable_bankruptcy_count == 0:
            lines.append(f"| {bd.bot_name} | 0건 (0.0%) | - | - | - | - | - | - |")
            continue
        lines.append(
            f"| {bd.bot_name} | {bd.profitable_bankruptcy_count}건 ({bd.profitable_bankruptcy_rate_pct:.1f}%) | "
            f"{_fmt_signed_krw(bd.pb_operating_profit_median)} | {_fmt_krw(bd.pb_receivables_median)} | "
            f"{_fmt_krw(bd.pb_inventory_value_median)} | {_fmt_krw(bd.pb_prepayments_median)} | "
            f"{_fmt_krw(bd.pb_vat_liability_median)} | {_fmt_krw(bd.pb_cash_shortfall_median)} |"
        )
    lines.append("")

    # 5. PassiveBot 끝자리 검증
    lines.append("## 5. 이상치 1건 추적 — PassiveBot 끝자리 검증")
    lines.append("")
    po = diag.passive_outlier
    if po is None:
        lines.append("PassiveBot 데이터가 없어 추적을 생략한다.")
    else:
        for idx, sline in enumerate(po.summary_lines, start=1):
            lines.append(f"{idx}. {sline}")
        lines.append("")
        lines.append(f"### 대표 시드 #{po.seed} 현금 원장 항목별 합계 (1원 단위 대사)")
        lines.append("")
        lines.append("| 원장 항목 | 52주 현금 합계 |")
        lines.append("|---|---:|")
        lines.append(f"| 기초 현금 (초기자본) | {_fmt_signed_krw(po.initial_cash)} |")
        for k, v in po.ledger_by_type.items():
            lines.append(f"| `{k}` | {_fmt_signed_krw(v)} |")
        lines.append(f"| **기말 현금 잔고** | **{_fmt_krw(po.final_cash)}** |")
        lines.append(f"| **최종 순자산** | **{_fmt_krw(po.net_worth_end)}** |")
        lines.append("")

    return "\n".join(lines)


def write_diagnosis_markdown(result: BatchRunResult, output_path: str | Path) -> Path:
    """마크다운 진단 리포트를 UTF-8 파일로 저장하고 경로를 반환한다."""
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    content = render_diagnosis_markdown(result)
    path.write_text(content, encoding="utf-8")
    return path

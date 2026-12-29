# 배치 러너 5대 밸런스 정밀 진단 지표 및 마크다운 리포트 생성 단위 테스트 모듈
from __future__ import annotations

from pathlib import Path

import pytest

from bizsim.core.config.models import Config
from bizsim.services.batch_runner import run_batch
from bizsim.services.diagnosis_report import (
    render_diagnosis_markdown,
    render_terminal_diagnosis,
    write_diagnosis_markdown,
)


def test_diagnosis_asset_and_pnl_identities(default_config: Config) -> None:
    """모든 시드의 순자산 항등식과 VAT 제외 손익 항등식이 1원 단위까지 정확히 성립한다."""
    res = run_batch(default_config, num_seeds=10, seed_start=1)
    assert res.diagnosis is not None
    diag = res.diagnosis

    for row in res.rows:
        # 1. 순자산 항등식 검증 (int)
        reconstructed_nw = (
            row.cash_end
            + row.inventory_value_end
            + row.accounts_receivable_end
            + row.prepayments_end
            - row.vat_liability_end
            - row.other_liabilities_end
        )
        assert reconstructed_nw == row.net_worth_end
        assert row.total_deducted_liabilities_end == row.vat_liability_end + row.other_liabilities_end
        if row.net_worth_end > 0:
            assert row.cash_to_net_worth_pct == pytest.approx(row.cash_end / row.net_worth_end * 100.0)

        # 2. VAT 제외 영업이익 항등식 검증 (int)
        reconstructed_op = (
            row.revenue_net
            + row.event_gains
            - row.cogs
            - row.platform_fees
            - row.shipping
            - row.refunds_net
            - row.write_offs
            - row.ad_spend_net
            - row.fixed_costs
            - row.event_costs
        )
        assert reconstructed_op == row.operating_profit_cum

    # BalancedBot 생존 손익 진단 존재 확인
    bal = diag.balanced_survivor_pnl
    assert bal is not None
    assert bal.survivor_count > 0
    assert bal.net_worth_median > 0
    assert bal.unit_contribution_margin_median is not None
    assert diag.awareness_max == default_config.balance.awareness.max
    assert bal.min_rating_median <= bal.final_rating_median + 1e-9 or bal.min_rating_median <= 5.0


def test_diagnosis_events_and_dead_event_flag(default_config: Config) -> None:
    """config/events.json의 모든 이벤트 ID가 봇별로 누락 없이 집계되고 사문화 경고가 정확하다."""
    res = run_batch(default_config, num_seeds=10, seed_start=1)
    assert res.diagnosis is not None
    expected_ids = [ev.id for ev in default_config.events.events]

    for bev in res.diagnosis.events_by_bot:
        actual_ids = [e.event_id for e in bev.events]
        assert actual_ids == expected_ids
        for ev in bev.events:
            assert ev.is_dead == (ev.total_fires == 0)
            if ev.is_dead:
                assert ev.event_id in bev.dead_event_ids
                assert ev.mean_first_fire_week is None
            resolved_total = sum(ev.choice_counts.values())
            if resolved_total > 0:
                assert sum(ev.choice_distribution_pct.values()) == pytest.approx(100.0)


def test_diagnosis_bankruptcy_and_passive_outlier_trace(default_config: Config, tmp_path: Path) -> None:
    """파산 원인 비중 합계 100%, PassiveBot 1원 단위 원장 대사, 마크다운/터미널 출력을 검증한다."""
    res = run_batch(default_config, num_seeds=10, seed_start=1)
    assert res.diagnosis is not None
    diag = res.diagnosis

    # 파산 비중 합계 검증
    by_bot = {b.bot_name: b for b in diag.bankruptcy_by_bot}
    reckless = by_bot["RecklessBot"]
    assert reckless.bankrupt_count == 10
    assert reckless.week_min is not None and reckless.week_max is not None
    assert reckless.week_min <= reckless.week_median <= reckless.week_max
    assert sum(reckless.phase_cause_pct.values()) == pytest.approx(100.0)
    assert sum(reckless.cause_pct.values()) == pytest.approx(100.0)

    # PassiveBot 1원 단위 대사 및 5줄 이내 요약 검증
    po = diag.passive_outlier
    assert po is not None
    assert po.initial_cash + sum(po.ledger_by_type.values()) == po.final_cash
    assert (
        po.final_cash
        + po.inventory_value_end
        + po.receivables_end
        - po.vat_liability_end
        - po.other_liabilities_end
        == po.net_worth_end
    )
    assert 1 <= len(po.summary_lines) <= 5

    # 터미널 & 마크다운 렌더링 검증
    term_txt = render_terminal_diagnosis(res)
    assert "5대 밸런스 정밀 진단 요약" in term_txt
    md_path = write_diagnosis_markdown(res, tmp_path / "diag.md")
    md_txt = md_path.read_text(encoding="utf-8")
    assert "## 1. 종료(또는 파산) 시점 자산 구성 분해" in md_txt
    assert "## 2. BalancedBot 52주 손익(P&L) 및 단위 경제성 해부" in md_txt
    assert "## 3. 이벤트별 실제 발동률 및 선택지 분포" in md_txt
    assert "## 4. 흑자 도산 및 파산 원인 정밀 분석" in md_txt
    assert "## 5. 이상치 1건 추적 — PassiveBot 끝자리 검증" in md_txt
    assert render_diagnosis_markdown(res) == md_txt

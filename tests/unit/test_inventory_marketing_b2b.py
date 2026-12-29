# FIFO 검수우선 출고, QA 공장 크레딧, 품절 광고 자동중지/낭비, B2B 계약 단위 테스트 모듈
from __future__ import annotations

from typing import Any

from bizsim.core.engine import new_game, run_week
from bizsim.core.state.action import TimeAllocation, WeeklyAction
from bizsim.core.state.company import B2BContract
from bizsim.core.state.inventory import InventoryLot
from bizsim.core.state.ledger import EntryType
from tests.conftest import make_config


def test_fifo_inspected_first(tight_bundle: dict[str, Any]) -> None:
    """로트 FIFO 순서 및 로트 내 검수 통과 재고 우선 출고를 검증한다."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={"initial": {"cash": 50_000_000, "inventory": []}, "fixed_costs_weekly": []},
        balance_patch={"demand": {"base_weekly": 40}},
    )
    state = new_game(cfg, seed=1, run_id="t-fifo")
    state.inventory = [
        InventoryLot("lot-1", None, 0, 3000, 0.1, qty_uninspected=20, qty_inspected_ok=10),
        InventoryLot("lot-2", None, 1, 5000, 0.1, qty_uninspected=50, qty_inspected_ok=50),
    ]
    res = run_week(state, WeeklyAction(week=1), cfg)
    # lot-1 전량(검수 10 + 미검수 20 = 30) 소진 후 lot-2 검수분 10개 출고
    assert res.new_state.inventory[0].qty_inspected_ok == 0
    assert res.new_state.inventory[0].qty_uninspected == 0
    assert res.new_state.inventory[1].qty_inspected_ok == 40
    assert res.new_state.inventory[1].qty_uninspected == 50
    assert res.report.sales is not None
    assert res.report.sales.cogs == 30 * 3000 + 10 * 5000


def test_qa_inspection_scraps_and_schedules_credit(tight_bundle: dict[str, Any]) -> None:
    """QA 검수로 불량 적발 시 폐기되고 공장 크레딧이 예정 주차에 입금된다."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={"initial": {"cash": 50_000_000, "inventory": []}, "fixed_costs_weekly": []},
        balance_patch={
            "demand": {"base_weekly": 0},
            "quality": {"qa_hours_per_unit": 0.1, "catch_efficiency": 1.0},
        },
    )
    state = new_game(cfg, seed=1, run_id="t-qa")
    state.inventory = [
        InventoryLot("lot-1", None, 0, 4000, 0.10, qty_uninspected=100, qty_inspected_ok=0)
    ]
    # 10시간 투입 → 100개 검수, 불량률 10% × 효율 100% → 10개 폐기, 90개 통과
    res1 = run_week(state, WeeklyAction(week=1, time=TimeAllocation(qa=10)), cfg)
    lot = res1.new_state.inventory[0]
    assert lot.qty_uninspected == 0
    assert lot.qty_inspected_ok == 90
    assert lot.qty_scrapped == 10
    credits = [f for f in res1.new_state.ledger.schedule if f.type == EntryType.SCRAP_CREDIT]
    assert len(credits) == 1
    assert credits[0].due_week == 3
    assert credits[0].amount == 10 * 4000 // 2  # factory_credit_ratio=0.5


def test_stockout_lost_sales_and_ad_waste(tight_bundle: dict[str, Any]) -> None:
    """재고 0이면 광고 자동 중지, 일부 품절이면 놓친 수요 비율만큼 광고 낭비액 산출."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={"initial": {"cash": 50_000_000, "inventory": []}, "fixed_costs_weekly": []},
        balance_patch={"demand": {"base_weekly": 100}, "ads": {"auto_pause_on_stockout": True}},
    )
    # 재고 0 → 광고 자동 중지
    state0 = new_game(cfg, seed=1, run_id="t-ad-0")
    res0 = run_week(state0, WeeklyAction(week=1, ad_budget=500_000), cfg)
    assert res0.report.ad_spend_actual == 0
    assert res0.new_state.ledger.cash == 50_000_000
    assert any("자동 중지" in w for w in res0.report.warnings)

    # 일부 품절 (수요 100 이상, 재고 50)
    state1 = new_game(cfg, seed=1, run_id="t-ad-part")
    state1.inventory = [InventoryLot("lot-1", None, 0, 4000, 0.0, 0, 50)]
    res1 = run_week(state1, WeeklyAction(week=1, ad_budget=500_000), cfg)
    assert res1.report.ad_spend_actual == 500_000
    assert res1.report.sales is not None
    assert res1.report.sales.b2c_sold == 50
    assert res1.report.sales.b2c_lost > 0
    assert res1.report.ad_wasted > 0


def test_b2b_contract_and_shortfall_cancellation(tight_bundle: dict[str, Any]) -> None:
    """B2B 납품 부족 시 위약금 발생 및 2회 누적 시 계약 해지를 검증한다."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={"initial": {"cash": 50_000_000, "inventory": []}, "fixed_costs_weekly": []},
        balance_patch={"demand": {"base_weekly": 0}, "b2b": {"max_strikes": 2, "shortfall_penalty_per_unit": 5000}},
    )
    state = new_game(cfg, seed=1, run_id="t-b2b")
    state.b2b.contracts.append(
        B2BContract("b2b-0001", start_week=1, end_week=8, qty_per_week=50, unit_price_net=8000, payment_lag_weeks=6)
    )
    res1 = run_week(state, WeeklyAction(week=1), cfg)
    assert res1.new_state.b2b.contracts[0].shortfall_strikes == 1
    assert res1.new_state.b2b.contracts[0].status == "ACTIVE"

    res2 = run_week(res1.new_state, WeeklyAction(week=2), cfg)
    assert res2.new_state.b2b.contracts[0].shortfall_strikes == 2
    assert res2.new_state.b2b.contracts[0].status == "CANCELLED"

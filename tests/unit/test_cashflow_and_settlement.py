# 정산 지연, 정산 보류 모디파이어, PO 선금/잔금/지연/분할 단위 테스트 모듈
from __future__ import annotations

from typing import Any

from bizsim.core.engine import new_game, run_week
from bizsim.core.money import add_vat, krw
from bizsim.core.state.action import PurchaseOrderRequest, WeeklyAction
from bizsim.core.state.ledger import EntryType
from bizsim.core.systems import modifiers, procurement
from tests.conftest import make_config


def test_settlement_lag_exact_week(tight_bundle: dict[str, Any]) -> None:
    """5주차 매출은 6·7주차 현금에 반영되지 않고 8주차 S2에서 정확히 gross - fee - fee_vat 입금."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={
            "initial": {"cash": 50_000_000, "inventory": []},
            "channel": {
                "platform_fee_rate": 0.10,
                "fee_rate_excludes_vat": True,
                "settlement_lag_weeks": 3,
                "shipping_cost_per_unit_net": 0,
            },
            "fixed_costs_weekly": [],
            "vat": {"rate": 0.10, "payment_weeks": [26, 52]},
            "product": {"initial_price": 10000},
        },
        balance_patch={"demand": {"base_weekly": 100}},
    )
    state = new_game(cfg, seed=1, run_id="t-lag")
    # 1~4주는 재고 0 → 매출 0
    for w in range(1, 5):
        state = run_week(state, WeeklyAction(week=w), cfg).new_state

    # 5주차 시작 직전에 재고 100개 투입
    from bizsim.core.state.inventory import InventoryLot

    state.inventory.append(
        InventoryLot("lot-manual", None, 4, 4000, 0.0, 0, 100, 0)
    )
    res5 = run_week(state, WeeklyAction(week=5), cfg)
    state = res5.new_state
    assert res5.report.sales is not None
    assert res5.report.sales.b2c_sold == 100
    assert state.ledger.cash == 50_000_000

    # 6, 7주 현금 불변
    res6 = run_week(state, WeeklyAction(week=6), cfg)
    state = res6.new_state
    assert state.ledger.cash == 50_000_000
    res7 = run_week(state, WeeklyAction(week=7), cfg)
    state = res7.new_state
    assert state.ledger.cash == 50_000_000

    # 8주 S2에서 정확히 gross - fee - fee_vat 입금
    gross = 100 * 10000
    fee = krw(gross * 0.10)
    fee_gross, _ = add_vat(fee, 0.10)
    expected_inflow = gross - fee_gross

    res8 = run_week(state, WeeklyAction(week=8), cfg)
    assert res8.new_state.ledger.cash == 50_000_000 + expected_inflow
    inflow_entries = [e for e in res8.ledger_entries if e.type == EntryType.SETTLEMENT_IN]
    assert len(inflow_entries) == 1
    assert inflow_entries[0].phase == "S2_INFLOW"
    assert inflow_entries[0].amount == expected_inflow


def test_settlement_hold_modifier(tight_bundle: dict[str, Any]) -> None:
    """settlement_lag_delta=+2 기간 매출은 t+5에 입금된다."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={
            "initial": {
                "cash": 50_000_000,
                "inventory": [
                    {"unit_cost_net": 4000, "latent_defect_rate": 0.0, "qty_uninspected": 0, "qty_inspected_ok": 100}
                ],
            },
            "fixed_costs_weekly": [],
            "channel": {"settlement_lag_weeks": 3},
        },
        balance_patch={"demand": {"base_weekly": 100}},
    )
    state = new_game(cfg, seed=1, run_id="t-hold")
    modifiers.add_modifier(state, "hold#1", "channel.settlement_lag_delta", "add", 2.0, 1, 2)

    state = run_week(state, WeeklyAction(week=1), cfg).new_state
    for w in (2, 3, 4, 5):
        state = run_week(state, WeeklyAction(week=w), cfg).new_state
        assert state.ledger.cash == 50_000_000

    state = run_week(state, WeeklyAction(week=6), cfg).new_state
    assert state.ledger.cash == 50_000_000 + 100 * 10000


def test_po_deposit_and_balance_timing(tight_bundle: dict[str, Any]) -> None:
    """t주 발주 시 선금 50%, t+3주 S3에 잔금 50% 출금 후 같은 t+3주에 판매 가능."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={
            "initial": {"cash": 50_000_000, "inventory": []},
            "suppliers": [
                {
                    "id": "factory_a",
                    "name": "공장",
                    "unit_cost_net": 4000,
                    "moq": 100,
                    "lead_time_weeks": 3,
                    "deposit_ratio": 0.5,
                    "base_defect_rate": 0.0,
                    "lot_noise_sigma": 0.0,
                    "factory_credit_ratio": 0.5,
                    "factory_credit_lag_weeks": 2,
                    "max_delay_weeks": 6,
                    "volume_discounts": [],
                }
            ],
            "fixed_costs_weekly": [],
        },
        balance_patch={"demand": {"base_weekly": 100}},
    )
    state = new_game(cfg, seed=1, run_id="t-po")
    # 1주차에 200개 발주 (총 800,000, 선금 400,000, 잔금 400,000)
    res1 = run_week(
        state,
        WeeklyAction(week=1, purchase_orders=(PurchaseOrderRequest("factory_a", 200),)),
        cfg,
    )
    state = res1.new_state
    assert state.ledger.cash == 50_000_000 - 400_000
    assert res1.report.sales is not None and res1.report.sales.b2c_sold == 0

    for w in (2, 3):
        res = run_week(state, WeeklyAction(week=w), cfg)
        state = res.new_state
        assert state.ledger.cash == 49_600_000
        assert res.report.sales is not None and res.report.sales.b2c_sold == 0

    # 4주차(1+3): 잔금 400,000 출금 + 200개 입고 → 같은 주에 100개 판매!
    res4 = run_week(state, WeeklyAction(week=4), cfg)
    state = res4.new_state
    assert state.ledger.cash == 49_200_000
    assert res4.report.sales is not None and res4.report.sales.b2c_sold == 100
    assert state.total_sellable_inventory() == 100


def test_po_delay_moves_balance(tight_bundle: dict[str, Any]) -> None:
    """PO 2주 지연 시 입고 주와 잔금 만기 주가 동시에 t+5로 이동한다."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={
            "initial": {"cash": 50_000_000, "inventory": []},
            "suppliers": [
                {
                    "id": "factory_a",
                    "name": "공장",
                    "unit_cost_net": 4000,
                    "moq": 100,
                    "lead_time_weeks": 3,
                    "deposit_ratio": 0.5,
                    "base_defect_rate": 0.0,
                    "lot_noise_sigma": 0.0,
                    "factory_credit_ratio": 0.5,
                    "factory_credit_lag_weeks": 2,
                    "max_delay_weeks": 6,
                    "volume_discounts": [],
                }
            ],
            "fixed_costs_weekly": [],
        },
        balance_patch={"demand": {"base_weekly": 50}},
    )
    state = new_game(cfg, seed=1, run_id="t-delay")
    state = run_week(
        state,
        WeeklyAction(week=1, purchase_orders=(PurchaseOrderRequest("factory_a", 200),)),
        cfg,
    ).new_state

    # 2주 지연 적용 (원래 4주 → 6주)
    assert procurement.delay_po(state, week=1, scope="largest_open", delta_weeks=2, config=cfg)
    assert state.purchase_orders[0].arrival_week == 6
    bal_flows = [f for f in state.ledger.schedule if f.type == EntryType.PO_BALANCE]
    assert len(bal_flows) == 1 and bal_flows[0].due_week == 6

    for w in (2, 3, 4, 5):
        state = run_week(state, WeeklyAction(week=w), cfg).new_state
        assert state.ledger.cash == 49_600_000
    state = run_week(state, WeeklyAction(week=6), cfg).new_state
    assert state.ledger.cash == 49_200_000
    assert state.total_sellable_inventory() == 150

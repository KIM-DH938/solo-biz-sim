# 부가세 반기 납부(모드 A/B, 이월/환급)와 D1 VAT 제외 영업이익 단위 테스트 모듈
from __future__ import annotations

from typing import Any

from bizsim.core.engine import new_game, run_week
from bizsim.core.money import split_vat_inclusive
from bizsim.core.state.action import WeeklyAction
from bizsim.core.state.ledger import EntryType
from tests.conftest import make_config


def test_vat_paid_on_week_26_and_52(tight_bundle: dict[str, Any]) -> None:
    """26·52주 외에는 VAT 출금 0이며, 26주 납부액은 1~25주 누적분(모드 A/B 각각 검증)."""
    for mode in ("output_minus_input", "simple_output"):
        cfg = make_config(
            tight_bundle,
            scenario_patch={
                "initial": {
                    "cash": 500_000_000,
                    "inventory": [
                        {
                            "unit_cost_net": 4000,
                            "latent_defect_rate": 0.0,
                            "qty_uninspected": 0,
                            "qty_inspected_ok": 10_000,
                        }
                    ],
                },
                "product": {"initial_price": 11000, "price_includes_vat": True},
                "fixed_costs_weekly": [
                    {"id": "rent", "label": "보관료", "amount_net": 100000, "vat_applicable": True}
                ],
                "vat": {
                    "rate": 0.10,
                    "mode": mode,
                    "payment_weeks": [26, 52],
                    "rounding_unit": 10,
                    "refund_if_negative": False,
                    "refund_lag_weeks": 4,
                },
            },
            balance_patch={"demand": {"base_weekly": 100}},
        )
        state = new_game(cfg, seed=7, run_id=f"t-vat-{mode}")
        vat_weeks: list[int] = []
        paid_w26 = 0
        for w in range(1, 53):
            res = run_week(state, WeeklyAction(week=w), cfg)
            state = res.new_state
            vat_entries = [e for e in res.ledger_entries if e.type == EntryType.VAT_PAYMENT]
            if vat_entries:
                vat_weeks.append(w)
                if w == 26:
                    paid_w26 = -vat_entries[0].amount

        assert vat_weeks == [26, 52]
        # 주당 매출세액 = 100 * 1,000 = 100,000 / 주당 고정비 매입세액 = 10,000
        # 26주 S3 시점: 매출세액은 1~25주분(25 * 100,000 = 2,500,000), 고정비 매입세액은 1~26주분(26 * 10,000 = 260,000)
        if mode == "simple_output":
            assert paid_w26 == 25 * 100_000
        else:
            assert paid_w26 == 25 * 100_000 - 26 * 10_000


def test_operating_profit_excludes_vat(tight_bundle: dict[str, Any]) -> None:
    """D1: 주간 영업이익은 매출·수수료·배송비·광고비·고정비 모두 VAT 제외 순액으로 계산한다."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={
            "initial": {
                "cash": 100_000_000,
                "inventory": [
                    {
                        "unit_cost_net": 22000,
                        "latent_defect_rate": 0.0,
                        "qty_uninspected": 0,
                        "qty_inspected_ok": 100,
                    }
                ],
            },
            "product": {
                "initial_price": 59000,
                "price_includes_vat": True,
                "min_price": 39000,
                "max_price": 89000,
                "market_ref_price": 59000,
            },
            "channel": {
                "platform_fee_rate": 0.10,
                "fee_rate_excludes_vat": True,
                "settlement_lag_weeks": 3,
                "shipping_cost_per_unit_net": 4500,
            },
            "fixed_costs_weekly": [
                {"id": "wh", "label": "3PL", "amount_net": 100000, "vat_applicable": True}
            ],
            "vat": {"rate": 0.10, "mode": "output_minus_input", "payment_weeks": [26, 52]},
        },
        balance_patch={"demand": {"base_weekly": 10}, "ads": {"vat_applicable": True}},
    )
    state = new_game(cfg, seed=1, run_id="t-d1-pnl")
    res = run_week(state, WeeklyAction(week=1, ad_budget=110_000), cfg)
    assert res.report.sales is not None
    sold = res.report.sales.b2c_sold
    assert sold > 10  # 광고 집행으로 추가 수요 발생

    gross_rev = sold * 59000
    rev_net, _ = split_vat_inclusive(gross_rev, 0.10)
    fee_net = round(gross_rev * 0.10)  # 10% of gross_rev (fee_rate_excludes_vat=True)
    ship_net = sold * 4500
    cogs = sold * 22000
    ad_net, _ = split_vat_inclusive(110_000, 0.10)
    fixed_net = 100_000

    expected_op = rev_net - cogs - fee_net - ship_net - ad_net - fixed_net
    assert res.report.operating_profit_week == expected_op
    assert res.report.operating_profit_cum == expected_op
    # 현금 출금은 VAT 포함(고정비 110,000 + 광고비 110,000 = 220,000)으로 차감
    assert res.new_state.ledger.cash == 100_000_000 - 220_000

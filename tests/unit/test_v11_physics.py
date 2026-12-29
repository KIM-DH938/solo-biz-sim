# v1.1 현실화 물리 법칙(카피캣 역설 제거, B2B 상한·물류비, B2C 반품 손실, 품절 인지도 급락) 단위 테스트 모듈
from __future__ import annotations

from typing import Any

import pytest

from bizsim.core.config.models import Config
from bizsim.core.engine import new_game, run_week
from bizsim.core.events.effects import apply_effects
from bizsim.core.rng import RngFactory
from bizsim.core.state.action import TimeAllocation, WeeklyAction
from bizsim.core.state.company import B2BContract
from bizsim.core.state.inventory import InventoryLot
from bizsim.core.state.ledger import EntryType
from bizsim.core.state.report import WeekMetrics
from bizsim.core.systems import b2b, demand, marketing, modifiers
from tests.conftest import make_config


def test_copycat_price_match_never_increases_demand_above_pre_event(default_config: Config) -> None:
    """v1.1 과제1: 카피캣 발동 시 수요가 확실히 하락하며 price_match 후에도 이벤트 전 수요를 넘지 않는다."""
    state = new_game(default_config, seed=42, run_id="t-copycat")
    rng = RngFactory(42)

    def calc_lambda(st: Any) -> float:
        dm = modifiers.effective_value(st, "demand.mult", 1.0, default_config)
        em = modifiers.effective_value(st, "demand.elasticity_mult", 1.0, default_config)
        cc = modifiers.effective_value(
            st, "market.competitor_count", float(st.market.competitor_count_base), default_config
        )
        cpi = modifiers.effective_value(
            st, "market.competitor_price_index", st.market.competitor_price_index_base, default_config
        )
        bd, _ = demand.compute_b2c_demand(st, 10, 0.0, 0.0, dm, em, cc, cpi, rng, default_config)
        return bd.expected_lambda

    lambda_before = calc_lambda(state)
    ev = default_config.events.get_event("copycat_entry")
    assert ev is not None and ev.decision is not None

    apply_effects(state, 10, "S12_EVENT", "copycat_entry#10", None, ev.on_fire, rng, default_config)
    lambda_after_fire = calc_lambda(state)
    # 카피캣 발동 시 최소 30% 이상 수요 하락
    assert lambda_after_fire <= lambda_before * 0.70

    pm_choice = next(c for c in ev.decision.choices if c.id == "price_match")
    apply_effects(state, 11, "S6_DECISION", "copycat_entry#10", "price_match", pm_choice.effects, rng, default_config)
    lambda_after_match = calc_lambda(state)
    # price_match는 하락폭 일부만 방어하며 이벤트 전보다 절대 높을 수 없음
    assert lambda_after_fire < lambda_after_match < lambda_before * 0.85


def test_b2b_contract_cap_entry_barrier_and_freight(tight_bundle: dict[str, Any]) -> None:
    """v1.1 과제2: B2B 진입 장벽(min_pipeline_for_deal), 동시 계약 상한, 화물 물류비를 검증한다."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={"initial": {"cash": 50_000_000, "inventory": []}, "fixed_costs_weekly": []},
        balance_patch={
            "demand": {"base_weekly": 0},
            "b2b": {
                "decay": 0.0,
                "leads_per_hour": 1.0,
                "p_max": 1.0,
                "k": 1.0,
                "min_pipeline_for_deal": 20.0,
                "max_active_contracts": 1,
                "shipping_cost_per_unit_net": 2000,
            },
        },
    )
    state = new_game(cfg, seed=1, run_id="t-b2b-v11")
    rng = RngFactory(1)

    # 1) 진입 장벽(20.0) 미만이면 p_max=1.0이어도 계약 성사 불가
    new_c1 = b2b.update_b2b_pipeline(state, week=1, b2b_hours=10.0, rng=rng, config=cfg)
    assert len(new_c1) == 0

    # 2) 진입 장벽 돌파 시 계약 1건 성사
    new_c2 = b2b.update_b2b_pipeline(state, week=2, b2b_hours=15.0, rng=rng, config=cfg)
    assert len(new_c2) == 1

    # 3) max_active_contracts=1이므로 활성 계약이 있으면 파이프라인이 높아도 추가 성사 차단
    state.b2b.pipeline = 100.0
    new_c3 = b2b.update_b2b_pipeline(state, week=3, b2b_hours=10.0, rng=rng, config=cfg)
    assert len(new_c3) == 0

    # 4) B2B 출고 시 건당 화물 물류비(2,000원)가 손익 및 스케줄에 반영
    state.inventory = [InventoryLot("lot-1", None, 0, 4000, 0.0, 0, 200)]
    state.b2b.contracts = [B2BContract("b2b-1", 1, 8, 50, 8000, 4)]
    res = run_week(state, WeeklyAction(week=1), cfg)
    assert res.new_state.pnl.shipping == 50 * 2000
    ship_flows = [f for f in res.new_state.ledger.schedule if f.type == EntryType.SHIPPING]
    assert len(ship_flows) == 1 and ship_flows[0].amount == -(50 * 2000)


def test_b2c_baseline_and_defect_returns(tight_bundle: dict[str, Any]) -> None:
    """v1.1 과제3: B2C 기본 반품률 + 불량 연동 반품 시 refunds_net, 왕복택배비, 폐기손실, 환입을 검증한다."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={
            "initial": {
                "cash": 50_000_000,
                "inventory": [
                    {"unit_cost_net": 20000, "latent_defect_rate": 0.10, "qty_uninspected": 100, "qty_inspected_ok": 0}
                ],
            },
            "product": {"initial_price": 55000, "min_price": 30000, "max_price": 80000, "market_ref_price": 55000},
            "channel": {"platform_fee_rate": 0.10, "shipping_cost_per_unit_net": 4500},
            "vat": {"rate": 0.10, "payment_weeks": [26, 52]},
            "fixed_costs_weekly": [],
        },
        balance_patch={
            "demand": {"base_weekly": 100},
            "returns": {
                "base_rate": 0.04,
                "defect_return_rate": 0.80,
                "round_trip_shipping_net": 6000,
                "resale_recovery_ratio": 0.50,
            },
        },
    )
    state = new_game(cfg, seed=1, run_id="t-ret")
    res = run_week(state, WeeklyAction(week=1), cfg)
    st = res.new_state
    # 100개 출고, 미검수 불량률 10% → 불량 10개. 반품 = round(100*0.04 + 10*0.80) = 12개
    # 반품 순매출 = 12 * 50,000 = 600,000원
    assert st.pnl.refunds_net == 600_000
    # 12개 중 50%(6개) 재판매 환입, 6개 폐기 → write_offs = 6 * 20,000 = 120,000원
    assert st.pnl.write_offs == 120_000
    assert st.total_sellable_inventory() == 6
    # 물류비 = 출고 100*4,500 + 반품 왕복 12*6,000 = 522,000원
    assert st.pnl.shipping == 100 * 4500 + 12 * 6000


def test_stockout_awareness_penalty(tight_bundle: dict[str, Any]) -> None:
    """v1.1 과제4: 전주 품절 발생 시 검색 순위 추락 페널티로 인지도가 크게 하락한다."""
    cfg = make_config(
        tight_bundle,
        balance_patch={
            "awareness": {
                "decay": 0.10,
                "mkt_coef": 0.0,
                "mkt_alpha": 1.0,
                "wom_coef": 0.0,
                "max": 1.0,
                "stockout_decay_base": 0.15,
                "stockout_decay_ratio": 0.25,
            }
        },
    )
    state_ok = new_game(cfg, seed=1, run_id="ok")
    state_ok.marketing.awareness = 0.60
    state_ok.history.append(WeekMetrics(1, 50, 50, 0, 0, 0, 0.0, 500_000, 0, 0, 0, 0.0))
    marketing.update_marketing_state(state_ok, 0, 0.0, cfg)
    assert state_ok.marketing.awareness == pytest.approx(0.60 * 0.90)

    state_so = new_game(cfg, seed=1, run_id="so")
    state_so.marketing.awareness = 0.60
    state_so.history.append(WeekMetrics(1, 50, 0, 0, 50, 0, 0.0, 0, 0, 0, 0, 0.0))
    marketing.update_marketing_state(state_so, 0, 0.0, cfg)
    # 감쇠 = 0.10 + 0.15 + 0.25 * (50/50) = 0.50 → 0.60 * 0.50 = 0.30
    assert state_so.marketing.awareness == pytest.approx(0.30)


def test_hold_receivables_freezes_pending_settlements(tight_bundle: dict[str, Any]) -> None:
    """v1.1: hold_receivables 효과는 향후 window_weeks 내 기존 B2C 미정산 미수금의 입금을 보류한다."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={"initial": {"cash": 10_000_000, "inventory": []}, "fixed_costs_weekly": []},
    )
    state = new_game(cfg, seed=1, run_id="t-hold-rec")
    from bizsim.core.state.ledger import FlowClass, ScheduledCashFlow

    state.ledger.schedule = [
        ScheduledCashFlow("cf-1", 1, 4, 2_000_000, EntryType.SETTLEMENT_IN, FlowClass.INFLOW, "s1", True),
        ScheduledCashFlow("cf-2", 2, 5, 3_000_000, EntryType.SETTLEMENT_IN, FlowClass.INFLOW, "s2", True),
        ScheduledCashFlow("cf-3", 2, 9, 1_000_000, EntryType.SETTLEMENT_IN, FlowClass.INFLOW, "s3", True),
    ]
    recs, bankrupt = apply_effects(
        state=state,
        week=3,
        phase="S12_EVENT",
        instance_id="hold#3",
        choice_id=None,
        effects=[{"type": "hold_receivables", "window_weeks": 3, "delay_weeks": 4}],
        rng=RngFactory(1),
        config=cfg,
    )
    assert not bankrupt
    assert recs[0]["held_count"] == 2
    assert recs[0]["held_amount"] == 5_000_000
    by_id = {f.flow_id: f.due_week for f in state.ledger.schedule}
    assert by_id["cf-1"] == 8
    assert by_id["cf-2"] == 9
    assert by_id["cf-3"] == 9  # window_weeks(3) 밖은 미변경

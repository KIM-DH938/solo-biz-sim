# 이벤트 그룹 배제/캡, 기한 기본 선택, 리콜 미수금 상계, 미등록 지표 검증 및 독립 RNG 스트림 테스트 모듈
from __future__ import annotations

from typing import Any

import pytest

from bizsim.core.engine import new_game, run_week
from bizsim.core.errors import ConfigError
from bizsim.core.state.action import DecisionResponse, WeeklyAction
from bizsim.core.state.events import PendingDecision
from bizsim.core.state.inventory import InventoryLot
from bizsim.core.state.ledger import EntryType, FlowClass, ScheduledCashFlow
from bizsim.core.state.report import WeekMetrics
from tests.conftest import make_config


def test_event_exclusive_group_and_cap(tight_bundle: dict[str, Any]) -> None:
    """같은 exclusive_group 이벤트 2개가 조건 충족하면 우선순위 1개만 발동하고 나머지는 SUPPRESSED."""
    events = [
        {
            "id": "ev_high",
            "name": "높은 우선순위",
            "category": "market",
            "priority": 90,
            "exclusive_group": "grp_a",
            "cooldown_weeks": 5,
            "max_occurrences": 2,
            "min_week": 1,
            "trigger": {"metric": "cash.balance", "op": ">=", "value": 0},
            "hazard": {"base": 1.0, "terms": [], "cap": 1.0},
            "on_fire": [],
            "decision": None,
        },
        {
            "id": "ev_low",
            "name": "낮은 우선순위",
            "category": "market",
            "priority": 50,
            "exclusive_group": "grp_a",
            "cooldown_weeks": 5,
            "max_occurrences": 2,
            "min_week": 1,
            "trigger": {"metric": "cash.balance", "op": ">=", "value": 0},
            "hazard": {"base": 1.0, "terms": [], "cap": 1.0},
            "on_fire": [],
            "decision": None,
        },
    ]
    cfg = make_config(tight_bundle, events_list=events)
    state = new_game(cfg, seed=1, run_id="t-ev-grp")
    res1 = run_week(state, WeeklyAction(week=1), cfg)
    assert res1.report.events_fired == ["ev_high"]
    assert res1.report.events_suppressed == ["ev_low"]
    # SUPPRESSED는 쿨다운 미적용 → 2주차에 ev_high가 쿨다운이므로 ev_low 발동!
    res2 = run_week(res1.new_state, WeeklyAction(week=2), cfg)
    assert res2.report.events_fired == ["ev_low"]


def test_default_choice_on_deadline(tight_bundle: dict[str, Any]) -> None:
    """기한 도래 시 응답을 누락하면 default_choice가 적용되고 경고가 기록된다."""
    events = [
        {
            "id": "ev_dec",
            "name": "선택 이벤트",
            "category": "quality",
            "priority": 80,
            "exclusive_group": None,
            "cooldown_weeks": 10,
            "max_occurrences": 1,
            "min_week": 1,
            "trigger": {"metric": "cash.balance", "op": ">=", "value": 0},
            "hazard": {"base": 1.0, "terms": [], "cap": 1.0},
            "on_fire": [],
            "decision": {
                "deadline_weeks": 1,
                "default_choice": "ignore",
                "choices": [
                    {"id": "fix", "label": "수정", "effects": [{"type": "rating_delta", "value": 0.2}]},
                    {"id": "ignore", "label": "무시", "effects": [{"type": "rating_delta", "value": -0.5}]},
                ],
            },
        }
    ]
    cfg = make_config(tight_bundle, events_list=events)
    state = new_game(cfg, seed=1, run_id="t-default")
    res1 = run_week(state, WeeklyAction(week=1), cfg)
    assert len(res1.new_state.pending_decisions) == 1

    # 2주차에 decisions 누락 → default_choice("ignore") 적용
    res2 = run_week(res1.new_state, WeeklyAction(week=2), cfg)
    assert len(res2.new_state.pending_decisions) == 0
    assert res2.new_state.customer.rating == pytest.approx(3.8)
    assert any("기본 선택(ignore)" in w for w in res2.report.warnings)


def test_refund_offsets_receivable(tight_bundle: dict[str, Any]) -> None:
    """리콜 환불 시 미정산 미수금에서 먼저 상계하고 부족분만 현금 출금한다."""
    events = [
        {
            "id": "ev_recall",
            "name": "리콜 테스트",
            "category": "quality",
            "priority": 80,
            "exclusive_group": None,
            "cooldown_weeks": 10,
            "max_occurrences": 1,
            "min_week": 1,
            "trigger": {"metric": "flags.never", "op": "==", "value": 1},
            "hazard": {"base": 0.0, "terms": [], "cap": 0.0},
            "on_fire": [],
            "decision": {
                "deadline_weeks": 1,
                "default_choice": "recall",
                "choices": [
                    {
                        "id": "recall",
                        "label": "리콜",
                        "effects": [
                            {"type": "refund_units", "units": {"const": 50, "terms": []}}
                        ],
                    }
                ],
            },
        }
    ]
    cfg = make_config(
        tight_bundle,
        scenario_patch={
            "initial": {"cash": 5_000_000, "inventory": []},
            "fixed_costs_weekly": [],
            "product": {"initial_price": 10000},
        },
        balance_patch={"demand": {"base_weekly": 0}},
        events_list=events,
    )
    state = new_game(cfg, seed=1, run_id="t-refund")
    # 미수금 300,000원만 존재, 환불액 = 50 * 10,000 = 500,000원 → 300,000원 상계 + 200,000원 현금 출금
    state.ledger.schedule.append(
        ScheduledCashFlow("cf-test", 0, 3, 300_000, EntryType.SETTLEMENT_IN, FlowClass.INFLOW, "sale", True)
    )
    state.pending_decisions.append(
        PendingDecision("ev_recall#0", "ev_recall", 0, 1, 80, ["recall"], "recall")
    )
    state.history.append(WeekMetrics(0, 50, 50, 0, 0, 50, 0.0, 500_000, 0, 0, 0, 0.0))

    res = run_week(
        state,
        WeeklyAction(week=1, decisions=(DecisionResponse("ev_recall#0", "recall"),)),
        cfg,
    )
    assert res.new_state.ledger.receivables_total() == 0
    assert res.new_state.ledger.cash == 5_000_000 - 200_000


def test_unknown_metric_rejected(tight_bundle: dict[str, Any]) -> None:
    """이벤트가 미등록 metric을 참조하면 설정 로드 시 즉시 ConfigError가 발생한다."""
    bad_events = [
        {
            "id": "bad_ev",
            "name": "잘못된 이벤트",
            "category": "market",
            "priority": 50,
            "exclusive_group": None,
            "cooldown_weeks": 1,
            "max_occurrences": 1,
            "min_week": 1,
            "trigger": {"metric": "unknown.nonexistent_metric", "op": ">", "value": 0},
            "hazard": {"base": 0.5, "terms": [], "cap": 0.5},
            "on_fire": [],
            "decision": None,
        }
    ]
    with pytest.raises(ConfigError):
        make_config(tight_bundle, events_list=bad_events)


def test_independent_rng_streams_when_event_added(tight_bundle: dict[str, Any]) -> None:
    """새 이벤트를 events.json에 추가해도 기존 수요 난수 흐름이 밀리지 않는다(H9)."""
    cfg_a = make_config(
        tight_bundle,
        scenario_patch={"initial": {"cash": 50_000_000}, "fixed_costs_weekly": []},
        balance_patch={"demand": {"noise_sigma": 0.2}},
        events_list=[],
    )
    extra_event = {
        "id": "benign_event",
        "name": "무영향 이벤트",
        "category": "market",
        "priority": 10,
        "exclusive_group": None,
        "cooldown_weeks": 0,
        "max_occurrences": None,
        "min_week": 1,
        "trigger": {"metric": "cash.balance", "op": ">=", "value": 0},
        "hazard": {"base": 0.5, "terms": [], "cap": 0.5},
        "on_fire": [],
        "decision": None,
    }
    cfg_b = make_config(
        tight_bundle,
        scenario_patch={"initial": {"cash": 50_000_000}, "fixed_costs_weekly": []},
        balance_patch={"demand": {"noise_sigma": 0.2}},
        events_list=[extra_event],
    )
    sa = new_game(cfg_a, seed=99, run_id="a")
    sb = new_game(cfg_b, seed=99, run_id="b")
    for w in range(1, 10):
        ra = run_week(sa, WeeklyAction(week=w), cfg_a)
        rb = run_week(sb, WeeklyAction(week=w), cfg_b)
        sa, sb = ra.new_state, rb.new_state
        assert ra.report.demand is not None and rb.report.demand is not None
        assert ra.report.demand.final_demand == rb.report.demand.final_demand

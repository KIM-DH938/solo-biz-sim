# 엣지 케이스, 이벤트 전체 Effect 타입, 검증 규칙 V01~V06, CCC 지표 및 어댑터 커버리지 테스트 모듈
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from bizsim.adapters.ai.template_narrator import TemplateNarrator
from bizsim.adapters.persistence.sqlite_repo import SqliteRepository
from bizsim.core.config.models import Config
from bizsim.core.engine import new_game, run_week
from bizsim.core.errors import ActionValidationError, ConfigError, ReplayMismatchError
from bizsim.core.money import floor_to, krw, round_to_step, split_vat_inclusive, units
from bizsim.core.ports.narrative import NegotiationContext, NewsContext, ReviewContext
from bizsim.core.scoring import compute_ccc_metrics, compute_profitable_bankruptcy_gap
from bizsim.core.state.action import (
    DecisionResponse,
    NegotiatedTerms,
    PurchaseOrderRequest,
    TimeAllocation,
    WeeklyAction,
)
from bizsim.core.state.company import RunStatus
from bizsim.core.state.events import PendingDecision
from bizsim.core.state.inventory import InventoryLot
from bizsim.core.state.ledger import EntryType
from bizsim.core.validation import validate_action
from bizsim.services.game_service import GameService
from bizsim.services.replay_service import ReplayService
from tests.conftest import make_config


def test_money_edge_cases() -> None:
    """money.py의 반올림, 절사(양수/음수), VAT 0%, 가격 스텝 반올림 경계값을 검증한다."""
    assert krw(100) == 100
    assert krw(100.5) == 101
    assert units(-5.2) == 0
    assert units(3) == 3
    assert floor_to(129, 10) == 120
    assert floor_to(-129, 10) == -120
    assert floor_to(129, 1) == 129
    assert split_vat_inclusive(10000, 0.0) == (10000, 0)
    assert round_to_step(58760, 500, 39000, 89000) == 59000
    assert round_to_step(1000, 500, 39000, 89000) == 39000


def test_validation_rules_v01_to_v06(default_config: Config) -> None:
    """V01~V06 입력 검증 규칙의 모든 오류 분기를 검증한다."""
    state = new_game(default_config, seed=1, run_id="t-val")

    # V01: 잘못된 주차
    issues = validate_action(state, WeeklyAction(week=2), default_config)
    assert any(i.code == "V01" for i in issues)

    # V02: 음수 시간 & 가용 시간 초과
    issues = validate_action(state, WeeklyAction(week=1, time=TimeAllocation(qa=-1, cs=100)), default_config)
    assert any(i.code == "V02" for i in issues)

    # V03: 가격 범위 초과 & 단위 위반
    issues1 = validate_action(state, WeeklyAction(week=1, price=1000), default_config)
    assert any(i.code == "V03" for i in issues1)
    issues2 = validate_action(state, WeeklyAction(week=1, price=59100), default_config)
    assert any(i.code == "V03" for i in issues2)

    # V04: 음수 광고비, 미존재 공급사, MOQ 미만
    issues3 = validate_action(
        state,
        WeeklyAction(
            week=1,
            ad_budget=-100,
            purchase_orders=(
                PurchaseOrderRequest("unknown_factory", 500),
                PurchaseOrderRequest("factory_a", 10),
            ),
        ),
        default_config,
    )
    assert sum(1 for i in issues3 if i.code == "V04") == 3

    # V06: 미결 아닌 이벤트 응답, 중복 응답
    issues4 = validate_action(
        state,
        WeeklyAction(
            week=1,
            decisions=(
                DecisionResponse("fake#1", "a"),
                DecisionResponse("fake#1", "b"),
            ),
        ),
        default_config,
    )
    assert sum(1 for i in issues4 if i.code == "V06") == 2


def test_priority_force_reduction_and_time_lock(tight_bundle: dict[str, Any]) -> None:
    """priority 모드 CS 강제 차감과 time_lock으로 인한 가용시간 축소를 검증한다."""
    events = [
        {
            "id": "ev_lock",
            "name": "시간 잠금",
            "category": "cs",
            "priority": 80,
            "exclusive_group": None,
            "cooldown_weeks": 5,
            "max_occurrences": 1,
            "min_week": 1,
            "trigger": {"metric": "flags.never", "op": "==", "value": 1},
            "hazard": {"base": 0.0, "terms": [], "cap": 0.0},
            "on_fire": [],
            "decision": {
                "deadline_weeks": 1,
                "default_choice": "lock",
                "choices": [
                    {"id": "lock", "label": "잠금", "effects": [{"type": "time_lock", "hours": 10, "weeks": 1}]}
                ],
            },
        }
    ]
    cfg = make_config(
        tight_bundle,
        balance_patch={"cs": {"force_reduction": "priority", "force_reduction_order": ["automation", "b2b", "marketing", "qa"]}},
        events_list=events,
    )
    state = new_game(cfg, seed=1, run_id="t-prio")
    state.customer.cs_backlog = 80  # 강제 20h
    state.pending_decisions.append(PendingDecision("ev_lock#0", "ev_lock", 0, 1, 80, ["lock"], "lock"))
    # 가용시간 45h → time_lock(-10h)로 35h 축소 후 CS 20h 강제
    res = run_week(
        state,
        WeeklyAction(
            week=1,
            time=TimeAllocation(qa=15, cs=0, marketing=10, b2b=10, automation=10),
            decisions=(DecisionResponse("ev_lock#0", "lock"),),
        ),
        cfg,
    )
    assert res.report.effective_hours.cs == pytest.approx(20.0)
    assert res.report.effective_hours.automation == pytest.approx(0.0)
    assert res.report.effective_hours.qa > 0.0


def test_all_event_effects_and_po_split(tight_bundle: dict[str, Any]) -> None:
    """schedule_cash, set_price_ratio, po_split, inventory_writeoff, consume_inventory(부족 조달), set_flag, spawn_event, branch 검증."""
    events = [
        {
            "id": "ev_spawned",
            "name": "후속 이벤트",
            "category": "channel",
            "priority": 100,
            "exclusive_group": None,
            "cooldown_weeks": 1,
            "max_occurrences": 2,
            "min_week": 1,
            "trigger": {"metric": "flags.never", "op": "==", "value": 1},
            "hazard": {"base": 0.0, "terms": [], "cap": 0.0},
            "on_fire": [
                {"type": "schedule_cash", "amount": {"const": -100_000, "terms": []}, "due_in_weeks": 1, "entry_type": "EVENT_COST"}
            ],
            "decision": None,
        },
        {
            "id": "ev_combo",
            "name": "복합 효과 테스트",
            "category": "supply",
            "priority": 90,
            "exclusive_group": None,
            "cooldown_weeks": 10,
            "max_occurrences": 1,
            "min_week": 1,
            "trigger": {"metric": "flags.never", "op": "==", "value": 1},
            "hazard": {"base": 0.0, "terms": [], "cap": 0.0},
            "on_fire": [],
            "decision": {
                "deadline_weeks": 1,
                "default_choice": "all",
                "choices": [
                    {
                        "id": "all",
                        "label": "복합 실행",
                        "effects": [
                            {"type": "set_price_ratio", "ratio": 0.9},
                            {"type": "po_split", "scope": "largest_open", "first_ratio": 0.5, "first_delay": 0, "second_delay": 2},
                            {"type": "inventory_writeoff", "scope": "all", "ratio": 0.5},
                            {"type": "consume_inventory", "units": {"const": 100, "terms": []}},
                            {"type": "set_flag", "flag": "custom_flag", "value": 1, "duration_weeks": 2},
                            {"type": "spawn_event", "event_id": "ev_spawned", "probability": 1.0, "delay_weeks": 1},
                            {
                                "type": "branch",
                                "outcomes": [
                                    {"p": 1.0, "effects": [{"type": "cs_tickets", "amount": {"const": 5, "terms": []}}]}
                                ],
                            },
                        ],
                    }
                ],
            },
        },
    ]
    cfg = make_config(
        tight_bundle,
        scenario_patch={"initial": {"cash": 50_000_000, "inventory": []}, "fixed_costs_weekly": []},
        balance_patch={"demand": {"base_weekly": 0}},
        events_list=events,
    )
    state = new_game(cfg, seed=1, run_id="t-combo")
    state.inventory = [InventoryLot("lot-1", None, 0, 4000, 0.0, 20, 20)]
    # 1주차 발주 (200개, 3주차 입고 예정)
    state = run_week(
        state,
        WeeklyAction(week=1, purchase_orders=(PurchaseOrderRequest("factory_a", 200),)),
        cfg,
    ).new_state

    state.pending_decisions.append(PendingDecision("ev_combo#1", "ev_combo", 1, 2, 90, ["all"], "all"))
    res2 = run_week(
        state,
        WeeklyAction(week=2, decisions=(DecisionResponse("ev_combo#1", "all"),)),
        cfg,
    )
    st2 = res2.new_state
    assert st2.price == 9000
    assert sum(1 for po in st2.purchase_orders if po.status == "OPEN") == 2
    assert st2.flags["custom_flag"].value == 1
    # S6a에서 branch가 CS 티켓 5건을 추가 → S7에서 강제 CS 시간(5 * 0.25h = 1.25h)이 자동 투입되어 해소됨
    assert res2.report.effective_hours.cs == pytest.approx(1.25)
    # 3주차에 spawn된 ev_spawned가 자동 발동되고 4주차에 100,000원 강제 출금
    res3 = run_week(st2, WeeklyAction(week=3), cfg)
    assert "ev_spawned" in res3.report.events_fired
    res4 = run_week(res3.new_state, WeeklyAction(week=4), cfg)
    assert any(e.type == EntryType.EVENT_COST and e.amount == -100_000 for e in res4.ledger_entries)


def test_vat_refund_when_negative_and_negotiated_terms_clamp(tight_bundle: dict[str, Any]) -> None:
    """매입세액 초과 시 VAT 환급 스케줄과 협상 단가/리드타임 클램프를 검증한다."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={
            "initial": {"cash": 100_000_000, "inventory": []},
            "fixed_costs_weekly": [{"id": "fc", "label": "고정비", "amount_net": 100_000, "vat_applicable": True}],
            "vat": {"rate": 0.10, "mode": "output_minus_input", "payment_weeks": [2], "refund_if_negative": True, "refund_lag_weeks": 2},
        },
        balance_patch={"demand": {"base_weekly": 0}},
    )
    state = new_game(cfg, seed=1, run_id="t-vat-ref")
    # 협상 단가를 허용 범위 밖(1원, 리드타임 99주)으로 입력해도 설정 범위로 클램프
    neg = NegotiatedTerms(unit_cost_net=1, lead_time_weeks=99, ref_id="neg-1")
    res1 = run_week(
        state,
        WeeklyAction(week=1, purchase_orders=(PurchaseOrderRequest("factory_a", 100, negotiated_terms=neg),)),
        cfg,
    )
    po = res1.new_state.purchase_orders[0]
    assert po.unit_cost_net == 3400  # 4000 * 0.85
    assert po.arrival_week == 1 + 6  # max_lead_time_weeks = 6

    res2 = run_week(res1.new_state, WeeklyAction(week=2), cfg)
    refunds = [f for f in res2.new_state.ledger.schedule if f.type == EntryType.VAT_REFUND]
    assert len(refunds) == 1 and refunds[0].due_week == 4


def test_template_narrator_and_narrative_cache(default_config: Config, tmp_path: Path) -> None:
    """TemplateNarrator 오프라인 동작 및 GameService 내러티브 캐시(재호출 0회)를 검증한다."""
    narrator = TemplateNarrator()
    neg = narrator.negotiate(
        NegotiationContext(1, "factory_a", "공장", 400, 22000, 3, 20000, 18700, 25300, 2, 6, 42)
    )
    assert 18700 <= neg.offered_unit_cost_net <= 25300
    revs = narrator.customer_reviews(ReviewContext(1, "미니 후드", 4.3, 30, 0.5, 2, 42))
    assert len(revs) == 1
    news = narrator.market_news(NewsContext(1, "미니 후드", ("defect_surge",), 4, 59000, 42, {}))
    assert "미니 후드" in news.headline

    repo = SqliteRepository(tmp_path / "sim.sqlite")
    svc = GameService(repo, narrator=narrator)
    st = svc.start_new_run(default_config, seed=42, run_id="n-test")
    # 1주 발주 → 4주차 판매 발생 → 내러티브 캐시 2회 조회 동일성 확인
    svc.submit_week("n-test", WeeklyAction(week=1, purchase_orders=(PurchaseOrderRequest("factory_a", 400),)))
    for w in (2, 3):
        svc.submit_week("n-test", WeeklyAction(week=w))
    res4 = svc.submit_week("n-test", WeeklyAction(week=4))
    out1 = svc.resolve_narratives("n-test", res4)
    out2 = svc.resolve_narratives("n-test", res4)
    assert out1 == out2

    # CCC & 흑자도산 갭 검증
    ccc = compute_ccc_metrics(res4.new_state, default_config)
    assert "ccc_weeks" in ccc
    gap = compute_profitable_bankruptcy_gap(res4.new_state, default_config)
    assert isinstance(gap, int)

    # ReplayService 설정 해시 불일치 차단 검증
    replay = ReplayService(repo)
    with pytest.raises(ReplayMismatchError):
        replay.rewind_and_branch("n-test", target_week=2, expected_config_hash="wrong-hash")


def test_config_loader_error_cases(tight_bundle: dict[str, Any]) -> None:
    """설정 검증기의 주요 ConfigError 경로(잘못된 확률 합, 미등록 모디파이어, 잘못된 가격)를 검증한다."""
    with pytest.raises(ConfigError):
        make_config(tight_bundle, scenario_patch={"product": {"initial_price": 99999}})

    with pytest.raises(ConfigError):
        make_config(
            tight_bundle,
            events_list=[
                {
                    "id": "bad_mod",
                    "name": "잘못된 모디파이어",
                    "category": "market",
                    "priority": 10,
                    "exclusive_group": None,
                    "cooldown_weeks": 1,
                    "max_occurrences": 1,
                    "min_week": 1,
                    "trigger": {"metric": "cash.balance", "op": ">=", "value": 0},
                    "hazard": {"base": 0.1, "terms": [], "cap": 0.1},
                    "on_fire": [{"type": "modifier", "target": "not.a.target", "op": "mul", "value": 2.0}],
                    "decision": None,
                }
            ],
        )

    with pytest.raises(ConfigError):
        make_config(
            tight_bundle,
            events_list=[
                {
                    "id": "bad_branch",
                    "name": "확률 합 오류",
                    "category": "market",
                    "priority": 10,
                    "exclusive_group": None,
                    "cooldown_weeks": 1,
                    "max_occurrences": 1,
                    "min_week": 1,
                    "trigger": {"metric": "cash.balance", "op": ">=", "value": 0},
                    "hazard": {"base": 0.1, "terms": [], "cap": 0.1},
                    "on_fire": [{"type": "branch", "outcomes": [{"p": 0.4, "effects": []}, {"p": 0.4, "effects": []}]}],
                    "decision": None,
                }
            ],
        )

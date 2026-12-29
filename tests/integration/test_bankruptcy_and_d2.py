# 흑자 도산, 파산 3지점 판정, 자발적 지출 거부 및 D2 이벤트 선택지 차단/불가피 파산 통합 테스트 모듈
from __future__ import annotations

from typing import Any

import pytest

from bizsim.core.config.models import Config
from bizsim.core.engine import new_game, run_week
from bizsim.core.errors import ActionValidationError, GameOverError
from bizsim.core.preview import preview_week
from bizsim.core.state.action import DecisionResponse, PurchaseOrderRequest, WeeklyAction
from bizsim.core.state.company import RunStatus
from bizsim.core.state.events import PendingDecision
from bizsim.core.state.ledger import EntryType
from bizsim.core.validation import validate_action
from tests.conftest import make_config


def test_profitable_bankruptcy(tight_config: Config) -> None:
    """설계서 §6 흑자 도산 검증표와 정확히 일치: 3주차 S3에서 잔고 -200,000 파산, 누적 영업이익 +100만, 미수금 300만."""
    state = new_game(tight_config, seed=42, run_id="t-prof-bankrupt")

    # 1주차: 1,000개 발주 (총 400만, 선금 200만, 잔금 200만 3주차 도래)
    res1 = run_week(
        state,
        WeeklyAction(week=1, purchase_orders=(PurchaseOrderRequest("factory_a", 1000),)),
        tight_config,
    )
    state = res1.new_state
    assert state.status == RunStatus.RUNNING
    assert state.ledger.cash == 2_600_000
    assert res1.report.operating_profit_week == 500_000
    assert res1.report.operating_profit_cum == 500_000

    # 2주차: 고정비 40만 출금, 150개 판매 → 미수금 총 300만
    res2 = run_week(state, WeeklyAction(week=2), tight_config)
    state = res2.new_state
    assert state.status == RunStatus.RUNNING
    assert state.ledger.cash == 2_200_000
    assert res2.report.operating_profit_week == 500_000
    assert res2.report.operating_profit_cum == 1_000_000
    assert state.ledger.receivables_total() == 3_000_000

    # 3주차: 고정비 40만 + PO 잔금 200만 출금 → 잔고 -200,000 즉시 파산!
    res3 = run_week(state, WeeklyAction(week=3), tight_config)
    state = res3.new_state
    assert state.status == RunStatus.BANKRUPT
    assert state.ledger.cash == -200_000
    assert state.bankruptcy is not None
    assert state.bankruptcy.week == 3
    assert state.bankruptcy.phase == "S3_MANDATORY_OUTFLOW"
    assert state.bankruptcy.cause_entry_type == EntryType.PO_BALANCE
    # 누적 영업이익 +60만(3주 고정비 40만 차감 반영) > 0, 미수금 300만 > 0 → 전형적 흑자 도산
    assert state.pnl.operating_profit() > 0
    assert state.ledger.receivables_total() == 3_000_000


def test_profitable_bankruptcy_mini_hood_scenario(default_config: Config) -> None:
    """D3 기본 미니 후드 시나리오(초기자본 2,000만, MOQ 400=968만, 초기재고 0)에서 과잉 발주 시 흑자 도산 발생."""
    state = new_game(default_config, seed=10, run_id="t-hood-pb")
    # 1주: 400개 발주 (선금 484만, 잔금 484만 4주 도착)
    state = run_week(
        state,
        WeeklyAction(week=1, purchase_orders=(PurchaseOrderRequest("factory_a", 400),)),
        default_config,
    ).new_state
    assert state.total_sellable_inventory() == 0
    # 2~4주 대기 (4주차에 잔금 484만 출금 + 400개 입고 후 판매 개시)
    for w in (2, 3, 4):
        state = run_week(state, WeeklyAction(week=w), default_config).new_state
    assert state.status == RunStatus.RUNNING
    # 5주차에 무리하게 1,000개 추가 발주 (5% 볼륨할인 적용 공급가 20,900 × 1000 × 1.1 = 2,299만 → 선금 1,149.5만? 잔액 부족이면 800개)
    # 700개 발주: 22,000 * 700 * 1.1 = 16,940,000 → 선금 8,470,000 / 잔금 8,470,000 (8주차 도래)
    state = run_week(
        state,
        WeeklyAction(week=5, ad_budget=500_000, purchase_orders=(PurchaseOrderRequest("factory_a", 700),)),
        default_config,
    ).new_state
    # 6~8주 진행 (고광고로 판매는 발생해 미수금이 쌓이지만 8주 PO 잔금 847만 출금 시 파산)
    for w in (6, 7, 8):
        if state.status != RunStatus.RUNNING:
            break
        state = run_week(state, WeeklyAction(week=w, ad_budget=800_000), default_config).new_state

    assert state.status == RunStatus.BANKRUPT
    assert state.ledger.receivables_total() > 0


def test_bankruptcy_immediate_halt(tight_bundle: dict[str, Any]) -> None:
    """고정비로 cash = -1이 되면 즉시 파산하며, 이후 run_week 호출 시 GameOverError 발생."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={
            "initial": {"cash": 399_999, "inventory": []},
            "fixed_costs_weekly": [
                {"id": "fc", "label": "고정비", "amount_net": 400_000, "vat_applicable": False}
            ],
        },
    )
    state = new_game(cfg, seed=1, run_id="t-halt")
    res = run_week(state, WeeklyAction(week=1), cfg)
    assert res.new_state.status == RunStatus.BANKRUPT
    assert res.new_state.ledger.cash == -1
    assert res.new_state.bankruptcy is not None
    assert res.new_state.bankruptcy.cause_entry_type == EntryType.FIXED_COST

    with pytest.raises(GameOverError):
        run_week(res.new_state, WeeklyAction(week=2), cfg)


def test_bankruptcy_from_event_effect(tight_bundle: dict[str, Any]) -> None:
    """S12 이벤트 현금 페널티로 잔고 음수 시 즉시 파산(phase=S12_EVENT)하고 후속 효과 중단."""
    events = [
        {
            "id": "fatal_fine",
            "name": "치명적 과태료",
            "category": "channel",
            "priority": 100,
            "exclusive_group": None,
            "cooldown_weeks": 5,
            "max_occurrences": 1,
            "min_week": 1,
            "trigger": {"metric": "cash.balance", "op": ">=", "value": 0},
            "hazard": {"base": 1.0, "terms": [], "cap": 1.0},
            "on_fire": [
                {
                    "type": "cash",
                    "amount": {"const": -10_000_000, "terms": []},
                    "entry_type": "EVENT_COST",
                    "memo": "대형 과태료",
                },
                # 파산 직후 즉시 중단되므로 이 평점 효과는 실행되지 않아야 함
                {"type": "rating_delta", "value": -2.0},
            ],
            "decision": None,
        }
    ]
    cfg = make_config(
        tight_bundle,
        scenario_patch={"initial": {"cash": 1_000_000, "inventory": []}, "fixed_costs_weekly": []},
        events_list=events,
    )
    state = new_game(cfg, seed=1, run_id="t-ev-bankrupt")
    res = run_week(state, WeeklyAction(week=1), cfg)
    assert res.new_state.status == RunStatus.BANKRUPT
    assert res.new_state.bankruptcy is not None
    assert res.new_state.bankruptcy.phase == "S12_EVENT"
    assert res.new_state.bankruptcy.cause_entry_type == EntryType.EVENT_COST
    # 후속 rating_delta(-2.0) 미적용 확인
    assert res.new_state.customer.rating == pytest.approx(4.3)


def test_voluntary_outflow_rejected(tight_bundle: dict[str, Any]) -> None:
    """발주 선금이 잔고 초과 시 validate_action은 V05 오류, 엔진 직접 호출 시 PO 거부+경고(파산 아님)."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={
            "initial": {"cash": 1_000_000, "inventory": []},
            "fixed_costs_weekly": [],
        },
    )
    state = new_game(cfg, seed=1, run_id="t-vol")
    # 1,000개 발주 → 선금 2,000,000원 > 잔고 1,000,000원
    action = WeeklyAction(week=1, purchase_orders=(PurchaseOrderRequest("factory_a", 1000),))

    issues = validate_action(state, action, cfg)
    assert any(it.code == "V05" and it.severity == "error" for it in issues)

    # 엔진 직접 호출 시 파산시키지 않고 PO 거부 + warning 기록
    res = run_week(state, action, cfg)
    assert res.new_state.status == RunStatus.RUNNING
    assert res.new_state.ledger.cash == 1_000_000
    assert len(res.new_state.purchase_orders) == 0
    assert any("거부" in w for w in res.report.warnings)


def test_d2_event_choice_unaffordable_blocked_when_alternative_exists(tight_bundle: dict[str, Any]) -> None:
    """D2: 잔고로 실행 가능한 선택지가 1개 이상 있으면 잔고 부족 선택지는 사전 차단된다."""
    events = [
        {
            "id": "choice_test",
            "name": "비용 선택 테스트",
            "category": "market",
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
                "default_choice": "cheap",
                "choices": [
                    {
                        "id": "expensive",
                        "label": "고가 대응(200만)",
                        "effects": [{"type": "cash", "amount": {"const": -2_000_000, "terms": []}}],
                    },
                    {
                        "id": "cheap",
                        "label": "무비용 관망",
                        "effects": [],
                    },
                ],
            },
        }
    ]
    cfg = make_config(
        tight_bundle,
        scenario_patch={"initial": {"cash": 1_000_000, "inventory": []}, "fixed_costs_weekly": []},
        events_list=events,
    )
    state = new_game(cfg, seed=1, run_id="t-d2-block")
    state.pending_decisions.append(
        PendingDecision("choice_test#0", "choice_test", 0, 1, 80, ["expensive", "cheap"], "cheap")
    )

    prev = preview_week(state, cfg)
    dp = prev.pending_decisions[0]
    assert dp.all_choices_cause_bankruptcy is False
    by_id = {c.choice_id: c for c in dp.choices}
    assert by_id["expensive"].blocked_by_cash is True
    assert by_id["cheap"].blocked_by_cash is False

    bad_action = WeeklyAction(week=1, decisions=(DecisionResponse("choice_test#0", "expensive"),))
    issues = validate_action(state, bad_action, cfg)
    assert any(it.code == "V06B" and it.severity == "error" for it in issues)

    with pytest.raises(ActionValidationError):
        run_week(state, bad_action, cfg)

    good_action = WeeklyAction(week=1, decisions=(DecisionResponse("choice_test#0", "cheap"),))
    res = run_week(state, good_action, cfg)
    assert res.new_state.status == RunStatus.RUNNING


def test_d2_event_choice_all_unaffordable_allows_inevitable_bankruptcy(tight_bundle: dict[str, Any]) -> None:
    """D2: 어떤 선택지를 골라도 잔고가 음수가 되는 불가피 상황에서는 선택을 허용하고 즉시 파산 판정."""
    events = [
        {
            "id": "inevitable_crisis",
            "name": "불가피 손해배상",
            "category": "quality",
            "priority": 90,
            "exclusive_group": None,
            "cooldown_weeks": 5,
            "max_occurrences": 1,
            "min_week": 1,
            "trigger": {"metric": "flags.never", "op": "==", "value": 1},
            "hazard": {"base": 0.0, "terms": [], "cap": 0.0},
            "on_fire": [],
            "decision": {
                "deadline_weeks": 1,
                "default_choice": "pay_min",
                "choices": [
                    {
                        "id": "pay_full",
                        "label": "전액 배상(500만)",
                        "effects": [{"type": "cash", "amount": {"const": -5_000_000, "terms": []}}],
                    },
                    {
                        "id": "pay_min",
                        "label": "최소 합의(200만)",
                        "effects": [{"type": "cash", "amount": {"const": -2_000_000, "terms": []}}],
                    },
                ],
            },
        }
    ]
    cfg = make_config(
        tight_bundle,
        scenario_patch={"initial": {"cash": 1_000_000, "inventory": []}, "fixed_costs_weekly": []},
        events_list=events,
    )
    state = new_game(cfg, seed=1, run_id="t-d2-inev")
    state.pending_decisions.append(
        PendingDecision("inevitable_crisis#0", "inevitable_crisis", 0, 1, 90, ["pay_full", "pay_min"], "pay_min")
    )

    prev = preview_week(state, cfg)
    dp = prev.pending_decisions[0]
    assert dp.all_choices_cause_bankruptcy is True
    assert all(not c.blocked_by_cash for c in dp.choices)

    action = WeeklyAction(week=1, decisions=(DecisionResponse("inevitable_crisis#0", "pay_min"),))
    issues = validate_action(state, action, cfg)
    assert not any(it.severity == "error" for it in issues)

    res = run_week(state, action, cfg)
    assert res.new_state.status == RunStatus.BANKRUPT
    assert res.new_state.bankruptcy is not None
    assert res.new_state.bankruptcy.phase == "S6_DECISION"
    assert res.new_state.ledger.cash == -1_000_000

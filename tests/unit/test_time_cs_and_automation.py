# 시간 예산, CS 30시간 상한·이월·평점 페널티(D4), 3PL 시간 0(D4), 자동화 영구 절감 단위 테스트 모듈
from __future__ import annotations

from typing import Any

import pytest

from bizsim.core.engine import new_game, run_week
from bizsim.core.preview import preview_week
from bizsim.core.state.action import TimeAllocation, WeeklyAction
from tests.conftest import make_config


def test_cs_forced_hours_reduce_others(tight_bundle: dict[str, Any]) -> None:
    """백로그 120건 → 강제 CS 30h, 부족분이 나머지 업무에서 비례 감액된다."""
    cfg = make_config(tight_bundle)
    state = new_game(cfg, seed=1, run_id="t-cs-force")
    state.customer.cs_backlog = 120  # 120 * 0.25h = 30h

    # 가용 시간 = 50 - 5(ops fixed) = 45h
    action = WeeklyAction(
        week=1,
        time=TimeAllocation(qa=15, cs=0, marketing=15, b2b=10, automation=5),
    )
    res = run_week(state, action, cfg)
    eff = res.report.effective_hours
    assert eff.cs == pytest.approx(30.0)
    # 45h에서 30h 차감 → 나머지 4개 합계 15h (각 1/3로 비례 축소)
    assert eff.qa == pytest.approx(5.0)
    assert eff.marketing == pytest.approx(5.0)
    assert eff.b2b == pytest.approx(10.0 / 3.0)
    assert eff.automation == pytest.approx(5.0 / 3.0)


def test_cs_backlog_over_30h_carries_over_and_penalizes_rating(tight_bundle: dict[str, Any]) -> None:
    """D4: 30시간 상한을 초과한 미처리 CS 백로그는 증발 없이 다음 주 이월되고 평점이 하락한다."""
    cfg = make_config(
        tight_bundle,
        scenario_patch={"initial": {"inventory": [], "rating": 4.5}},
        balance_patch={
            "reputation": {"k_cs_carry": 0.005, "max_cs_carry_penalty": 0.35},
            "cs": {"hours_per_ticket": 0.25, "forced_cap_hours": 30.0},
        },
    )
    state = new_game(cfg, seed=1, run_id="t-cs-carry")
    # 200건 → 50h 필요, 상한 30h → 120건만 처리되고 80건 이월
    state.customer.cs_backlog = 200
    res = run_week(state, WeeklyAction(week=1, time=TimeAllocation(cs=30)), cfg)

    assert res.new_state.customer.cs_backlog == 80
    assert res.report.cs_backlog_end == 80
    # 이월 80건 × 0.005 = 0.40 → 상한 0.35 하락 (4.5 → 4.15)
    assert res.new_state.customer.rating == pytest.approx(4.15)


def test_3pl_zero_packaging_time_and_variable_shipping_cost(default_config: Any) -> None:
    """D4: 3PL 위탁 기본으로 출고량과 무관하게 포장·출고 시간은 0이며 건당 변동비가 차감된다."""
    assert default_config.balance.ops.hours_per_unit == 0.0
    state = new_game(default_config, seed=1, run_id="t-3pl")
    state.last_week_ops.units_shipped = 500
    prev = preview_week(state, default_config)
    # 500개 출고했어도 고정 운영시간(5h) 외 포장·출고 추가 시간은 0
    assert prev.forced_ops_hours == pytest.approx(default_config.balance.ops.fixed_hours)
    assert default_config.scenario.channel.shipping_cost_per_unit_net == 4500


def test_automation_threshold_permanent(tight_bundle: dict[str, Any]) -> None:
    """자동화 누적 20h 도달 다음 주부터 필수 운영시간 10% 영구 절감(이후 투자 0이어도 유지)."""
    cfg = make_config(tight_bundle)
    state = new_game(cfg, seed=1, run_id="t-auto")
    prev1 = preview_week(state, cfg)
    assert prev1.forced_ops_hours == pytest.approx(5.0)

    # 1주차에 20시간 자동화 투자 → 레벨 1(10% 절감) 달성
    state = run_week(state, WeeklyAction(week=1, time=TimeAllocation(automation=20)), cfg).new_state
    assert state.automation.level == 1
    assert state.automation.saving_rate == pytest.approx(0.10)

    # 2주차 자동화 0시간 투자해도 영구 절감 유지 (5.0 * 0.9 = 4.5h)
    prev2 = preview_week(state, cfg)
    assert prev2.forced_ops_hours == pytest.approx(4.5)
    state = run_week(state, WeeklyAction(week=2, time=TimeAllocation(automation=0)), cfg).new_state
    assert state.automation.saving_rate == pytest.approx(0.10)
    prev3 = preview_week(state, cfg)
    assert prev3.forced_ops_hours == pytest.approx(4.5)

# v1.3 픽셀 오피스, 팀원 채용·급여·보너스 시간, 세부 업무 카드, 사무실 진화 및 업적 검증 테스트 모듈
from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from bizsim.core.engine import new_game, run_week
from bizsim.core.forecast import forecast_cash_flows
from bizsim.core.preview import preview_week
from bizsim.core.state.action import TimeAllocation, WeeklyAction
from bizsim.core.state.company import RunStatus
from bizsim.core.state.ledger import EntryType
from bizsim.interfaces.web.controller import WebDashboardController
from bizsim.interfaces.web.game_content import (
    TASK_DECK,
    aggregate_tasks_to_hours,
    evaluate_achievements,
    evaluate_office_tier,
    recommended_default_tasks,
)
from bizsim.interfaces.web.pixel_office import render_pixel_office_html
from bizsim.services.config_io import default_config_dir, load_config_from_dir


def test_staff_hiring_payroll_bonus_hours_and_firing_mechanics() -> None:
    """팀원 채용비 출금, 주간 급여 강제 출금, CS 강제 시간 해방, 예측 반영 및 해고 로직을 검증한다."""
    cfg = load_config_from_dir(default_config_dir() / "scenarios" / "starter")
    st0 = new_game(cfg, seed=42, run_id="t-staff")
    st0.customer.cs_backlog = 40  # CS 강제 시간 발생 유도

    prev_before = preview_week(st0, cfg)
    assert prev_before.forced_cs_hours > 10.0

    # W1: CS 알바 지수 채용(채용비 10만) + QA 검수원 철수 채용(채용비 15만)
    res1 = run_week(
        st0,
        WeeklyAction(
            week=1,
            time=TimeAllocation(marketing=5),
            hire_staff=("cs_parttime", "qa_inspector"),
        ),
        cfg,
    )
    st1 = res1.new_state
    assert st1.status == RunStatus.RUNNING
    assert set(st1.hired_staff) == {"cs_parttime", "qa_inspector"}
    hire_entries = [e for e in res1.ledger_entries if e.type == EntryType.STAFF_PAYROLL]
    assert sum(-e.amount for e in hire_entries) == 250_000

    # 철수 QA +10h 보너스로 CEO QA=0이어도 미검수 재고가 자동 검수됨
    uninsp_w1 = sum(l.qty_uninspected for l in st1.inventory)
    assert uninsp_w1 < 50

    # 지수 CS +10h 보너스로 다음 주(W2) 강제 CS 시간이 크게 감소하며, forecast에 주급 56만이 반영됨
    st1.customer.cs_backlog = 40
    prev_after = preview_week(st1, cfg)
    assert prev_after.forced_cs_hours < prev_before.forced_cs_hours - 9.0
    fc = forecast_cash_flows(st1, cfg, horizon=2)
    assert fc[0][1] < st1.ledger.cash

    # W2: 주급 560,000원 강제 출금 확인 + 철수 해고
    res2 = run_week(st1, WeeklyAction(week=2, fire_staff=("qa_inspector",)), cfg)
    payroll_w2 = [
        e for e in res2.ledger_entries if e.phase == "S3_MANDATORY_OUTFLOW" and e.type == EntryType.STAFF_PAYROLL
    ]
    assert sum(-e.amount for e in payroll_w2) == 560_000
    assert res2.new_state.hired_staff == ["cs_parttime"]


def test_task_deck_office_tiers_achievements_and_pixel_office_html() -> None:
    """세부 업무 카드 시간 집계, 사무실 Lv.1->3 진화, 업적 및 픽셀 오피스 HTML 생성을 검증한다."""
    rec = recommended_default_tasks(free_hours=40, uninspected_qty=100, cs_backlog=6, automation_level=0)
    hours = aggregate_tasks_to_hours(rec)
    assert sum(hours.values()) <= 40
    assert hours["qa"] > 0 and hours["cs_extra"] > 0 and hours["automation"] > 0
    assert len(TASK_DECK) >= 12

    cfg = load_config_from_dir(default_config_dir() / "scenarios" / "starter")
    st = new_game(cfg, seed=1, run_id="t-tier")
    assert evaluate_office_tier(st, net_worth=25_000_000).level == 1
    st.hired_staff.append("cs_parttime")
    assert evaluate_office_tier(st, net_worth=25_000_000).level == 2
    st.hired_staff.append("marketer")
    assert evaluate_office_tier(st, net_worth=25_000_000).level == 3

    achs = evaluate_achievements(st, net_worth=25_000_000, ledger=[], sold_total=10)
    unlocked_ids = {a.id for a in achs if a.unlocked}
    assert {"first_sale", "first_hire", "office_lv2", "office_lv3"}.issubset(unlocked_ids)

    html_doc = render_pixel_office_html(
        {
            "office_level": 3,
            "office_short": "단독사옥",
            "week": 10,
            "season_label": "극성수기",
            "hired_staff": ["cs_parttime", "marketer"],
            "inventory_units": 300,
            "inventory_uninspected": 80,
            "has_cash_cliff": False,
            "overdraft_used": 0,
            "cs_backlog": 4,
            "open_po_qty": 400,
            "last_op_profit": 1_200_000,
            "active_stations": ["marketing", "qa"],
            "dialogues": [{"speaker_id": "cfo", "speaker_name": "민수", "speaker_role": "CFO", "mood": "happy", "text": "테스트"}],
        }
    )
    assert "officeCanvas" in html_doc
    assert "portraitCanvas" in html_doc
    assert "MINI HOOD HQ" in html_doc


def test_streamlit_v13_pixel_office_task_cards_and_hiring_e2e(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Streamlit AppTest로 v1.3 도트 오피스, 팀원 채용 체크박스, 세부 업무 카드로 1턴 실행을 무에러 검증한다."""
    db_file = tmp_path / "v13_app.sqlite"
    monkeypatch.setenv("BIZSIM_WEB_DB", str(db_file))
    root_entry = Path(__file__).resolve().parents[2] / "streamlit_app.py"

    at = AppTest.from_file(str(root_entry), default_timeout=25)
    at.run()
    assert not at.exception

    # 입문 모드로 시작
    at.sidebar.button(key="sb_start_new_btn").click().run()
    assert not at.exception
    rid = at.session_state["active_run_id"]
    assert rid is not None

    # CS 알바 지수 채용 체크 후 1턴 실행
    at.checkbox(key=f"hr_{rid}_w1_cs_parttime").set_value(True).run()
    assert not at.exception
    at.button(key=f"submit_turn_{rid}_w1").click().run()
    assert not at.exception

    ctrl = WebDashboardController(db_path=db_file)
    st1 = ctrl.game_service.get_state(rid)
    assert st1.week == 1
    assert "cs_parttime" in st1.hired_staff

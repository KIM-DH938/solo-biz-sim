# Phase 2 웹 컨트롤러·뷰모델·차트·Streamlit AppTest 스모크 테스트 모듈
from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from bizsim.core.forecast import forecast_cash_flows
from bizsim.core.state.company import RunStatus
from bizsim.interfaces.web.charts import (
    build_asset_composition_chart,
    build_cash_cliff_chart,
    build_profit_vs_cash_chart,
)
from bizsim.interfaces.web.controller import WebDashboardController


def test_web_controller_lifecycle_forecast_and_turn_submission(tmp_path: Path) -> None:
    """새 게임 시작 -> 콕핏 뷰모델(8주 예측 1원 대사) -> 1턴 제출 -> 저장 목록/분석 뷰모델을 검증한다."""
    ctrl = WebDashboardController(db_path=tmp_path / "web.sqlite")

    scenarios = ctrl.list_scenarios()
    assert len(scenarios) >= 3
    assert any(s.scenario_id == "oem_mini_hood_v1" for s in scenarios)

    st0 = ctrl.start_new_run(company_name="테스트후드", seed=42, scenario_id="oem_mini_hood_v1")
    assert st0.week == 0
    assert st0.ledger.cash == 20_000_000

    saved = ctrl.list_saved_runs()
    assert len(saved) == 1
    assert saved[0].company_name == "테스트후드"
    assert saved[0].run_id == st0.run_id

    vm0 = ctrl.build_cockpit_vm(st0.run_id, forecast_horizon=8)
    assert vm0.current_week == 0
    assert vm0.next_week == 1
    assert vm0.cash == 20_000_000
    assert vm0.net_worth == 20_000_000
    assert vm0.cash_low_warning is False
    assert vm0.time_budget.forced_cs_locked == 0
    assert vm0.time_budget.free_hours == 45

    # core/forecast.py 결과와 1원 단위 일치 검증
    raw_fc = forecast_cash_flows(vm0.state, vm0.config, horizon=8)
    assert [(r.week, r.ending_cash) for r in vm0.forecast_rows] == raw_fc

    # MOQ 400개 발주 초안 검증 (선금 50% = 4,840,000원, 3주 뒤 잔금 = 4,840,000원)
    draft = ctrl.evaluate_draft_action(
        run_id=st0.run_id,
        price=59_000,
        po_qty=400,
        ad_budget=0,
        qa_hours=0,
        cs_extra_hours=0,
        marketing_hours=15,
        b2b_hours=15,
        automation_hours=15,
    )
    assert draft.can_submit is True
    assert draft.po_estimate is not None
    assert draft.po_estimate.deposit_amount == 4_840_000
    assert draft.po_estimate.balance_amount == 4_840_000
    assert draft.po_estimate.arrival_week == 4

    # 1턴 실행 및 영속화 확인
    res, _ = ctrl.submit_turn(st0.run_id, draft.action)
    assert res.new_state.week == 1
    assert res.new_state.status == RunStatus.RUNNING
    assert len(res.new_state.purchase_orders) == 1

    vm1 = ctrl.build_cockpit_vm(st0.run_id, forecast_horizon=8)
    assert vm1.current_week == 1
    assert vm1.cash_delta_prev_week is not None
    assert vm1.cash_delta_prev_week < 0
    assert len(vm1.open_pos) == 1
    assert "400개" in vm1.open_po_summary_text

    # 분석 뷰모델 & 차트 빌더 스모크
    analytics = ctrl.build_analytics_vm(st0.run_id)
    assert len(analytics.timeseries_rows) == 2  # W0, W1
    assert len(analytics.weekly_log_rows) == 1  # W1
    assert len(analytics.ledger_rows) >= 2

    fig1 = build_cash_cliff_chart(vm1.forecast_rows, draft.simulated_forecast)
    fig2 = build_profit_vs_cash_chart(analytics.timeseries_rows)
    fig3 = build_asset_composition_chart(analytics.timeseries_rows)
    assert len(fig1.data) >= 3
    assert len(fig2.data) == 3
    assert len(fig3.data) == 5


def test_web_controller_validation_v05_blocking_and_rewind_branching(tmp_path: Path) -> None:
    """자발적 지출 초과(V05) 사전 차단 및 동일 주차 반복 리플레이 분기(충돌 방지)를 검증한다."""
    ctrl = WebDashboardController(db_path=tmp_path / "web_branch.sqlite")
    st0 = ctrl.start_new_run(company_name="분기테스트", seed=7)

    # 2,000만 원 자본에서 2,000개 발주(선금 약 2,178만 원) → V05 오류로 사전 차단
    over_draft = ctrl.evaluate_draft_action(
        run_id=st0.run_id,
        price=59_000,
        po_qty=2000,
        ad_budget=0,
        qa_hours=0,
        cs_extra_hours=0,
        marketing_hours=10,
        b2b_hours=10,
        automation_hours=10,
    )
    assert over_draft.can_submit is False
    assert any(err.code == "V05" for err in over_draft.errors)

    # 2주 진행 후 W01로 두 번 분기해도 고유 run_id로 충돌 없이 생성됨
    for _ in range(2):
        ev = ctrl.evaluate_draft_action(
            run_id=st0.run_id,
            price=59_000,
            po_qty=400 if ctrl.game_service.get_state(st0.run_id).week == 0 else 0,
            ad_budget=0,
            qa_hours=0,
            cs_extra_hours=0,
            marketing_hours=10,
            b2b_hours=10,
            automation_hours=10,
        )
        ctrl.submit_turn(st0.run_id, ev.action)

    b1 = ctrl.rewind_run(st0.run_id, target_week=1)
    b2 = ctrl.rewind_run(st0.run_id, target_week=1)
    assert b1.run_id != b2.run_id
    assert b1.week == 1 and b2.week == 1
    assert len(ctrl.list_saved_runs()) == 3


def test_web_controller_bankruptcy_postmortem_and_balanced_bot_benchmark(tmp_path: Path) -> None:
    """파산 런의 사후 분석, 파산 3주 전 원클릭 되감기, BalancedBot 동일 시드 맞대결을 검증한다."""
    ctrl = WebDashboardController(db_path=tmp_path / "web_pm.sqlite")
    st0 = ctrl.start_new_run(company_name="무모한실험", seed=11)

    # Reckless 패턴(1,200개 대량 발주)으로 W4 PO_BALANCE 파산 유도
    for w in range(1, 10):
        cur = ctrl.game_service.get_state(st0.run_id)
        if cur.status != RunStatus.RUNNING:
            break
        po_q = 1200 if w == 1 else 0
        draft = ctrl.evaluate_draft_action(
            run_id=st0.run_id,
            price=59_000,
            po_qty=po_q,
            ad_budget=0,
            qa_hours=0,
            cs_extra_hours=0,
            marketing_hours=10,
            b2b_hours=10,
            automation_hours=0,
        )
        ctrl.submit_turn(st0.run_id, draft.action)

    pm = ctrl.build_postmortem_vm(st0.run_id)
    assert pm.report.status == RunStatus.BANKRUPT.value
    assert pm.report.bankruptcy_summary is not None
    assert pm.report.bankruptcy_summary["cause"] == "PO_BALANCE"
    assert pm.cash_shortfall > 0
    assert pm.rewind_3w_target == max(0, pm.report.final_week - 3)
    assert pm.can_rewind_3w is True

    # 파산 3주 전 원클릭 되감기 검증
    rewound = ctrl.rewind_run(st0.run_id, pm.rewind_3w_target)
    assert rewound.status == RunStatus.RUNNING
    assert rewound.week == pm.rewind_3w_target

    # 동일 시드 BalancedBot 맞대결 검증
    comp = ctrl.run_balanced_bot_benchmark(st0.run_id)
    assert comp.seed == 11
    assert comp.user_status == RunStatus.BANKRUPT.value
    assert comp.bot_final_week >= 1
    assert len(comp.verdict) > 0


def test_web_controller_event_d2_blocking_and_inevitable_bankruptcy(tmp_path: Path) -> None:
    """D2 규칙: 잔고 부족 선택지는 차단(V06B)되고, 모든 선택지가 파산 유발 시 경고와 함께 허용된다."""
    from bizsim.core.state.events import PendingDecision

    ctrl = WebDashboardController(db_path=tmp_path / "web_d2.sqlite")
    st0 = ctrl.start_new_run(company_name="이벤트검증", seed=5)

    # 1) copycat_entry 미결 상태 + 현금 1,000,000원 -> differentiate(-150만) 차단, price_match/hold 허용
    st_mod = ctrl.game_service.get_state(st0.run_id)
    st_mod.ledger.cash = 1_000_000
    st_mod.pending_decisions.append(
        PendingDecision(
            instance_id="copycat_entry#0",
            event_id="copycat_entry",
            fired_week=0,
            deadline_week=1,
            priority=70,
            choices=["price_match", "ip_report", "differentiate", "hold"],
            default_choice="hold",
        )
    )
    # 스냅샷 갱신(테스트용)
    from bizsim.core.state.serde import canonical_json, state_hash, state_to_dict

    with ctrl.repo._connect() as conn:
        conn.execute(
            "UPDATE snapshots SET state_json = ?, state_hash = ? WHERE run_id = ? AND week = 0",
            (canonical_json(state_to_dict(st_mod)), state_hash(st_mod), st0.run_id),
        )

    vm = ctrl.build_cockpit_vm(st0.run_id)
    assert len(vm.event_cards) == 1
    card = vm.event_cards[0]
    assert card.all_choices_cause_bankruptcy is False
    by_id = {c.choice_id: c for c in card.choices}
    assert by_id["differentiate"].blocked_by_cash is True
    assert by_id["hold"].blocked_by_cash is False

    # 차단된 선택지 강제 제출 시 V06B로 사전 차단
    blocked_eval = ctrl.evaluate_draft_action(
        run_id=st0.run_id,
        price=59_000,
        po_qty=0,
        ad_budget=0,
        qa_hours=0,
        cs_extra_hours=0,
        marketing_hours=5,
        b2b_hours=5,
        automation_hours=0,
        decision_choices={"copycat_entry#0": "differentiate"},
    )
    assert blocked_eval.can_submit is False
    assert any(err.code == "V06B" for err in blocked_eval.errors)

    # 허용된 선택지 선택 시 제출 가능
    ok_eval = ctrl.evaluate_draft_action(
        run_id=st0.run_id,
        price=59_000,
        po_qty=0,
        ad_budget=0,
        qa_hours=0,
        cs_extra_hours=0,
        marketing_hours=5,
        b2b_hours=5,
        automation_hours=0,
        decision_choices={"copycat_entry#0": "price_match"},
    )
    assert ok_eval.can_submit is True


def test_streamlit_app_smoke_initial_screen_one_turn_rewind_and_benchmark(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Streamlit AppTest로 초기 화면, 새 게임, MOQ 발주 + 1턴 실행, 봇 비교, 타임머신 되감기까지 무에러 검증한다."""
    db_file = tmp_path / "apptest.sqlite"
    monkeypatch.setenv("BIZSIM_WEB_DB", str(db_file))
    app_path = Path(__file__).resolve().parents[2] / "src" / "bizsim" / "interfaces" / "web" / "app.py"

    at = AppTest.from_file(str(app_path), default_timeout=25)
    at.run()
    assert not at.exception

    # 1) 사이드바 '새 게임 시작' 클릭
    at.sidebar.button(key="sb_start_new_btn").click().run()
    assert not at.exception
    active_run_id = at.session_state["active_run_id"]
    assert active_run_id is not None

    # 2) W01 MOQ 400개 발주 선택 후 '이번 주 실행' 클릭
    at.select_slider(key=f"po_qty_{active_run_id}_w1").set_value(400).run()
    assert not at.exception
    at.button(key=f"submit_turn_{active_run_id}_w1").click().run()
    assert not at.exception

    # DB에 W01 스냅샷 및 발주 1건 정상 저장 확인
    ctrl = WebDashboardController(db_path=db_file)
    st1 = ctrl.game_service.get_state(active_run_id)
    assert st1.week == 1
    assert st1.status == RunStatus.RUNNING
    assert len(st1.purchase_orders) == 1
    assert st1.purchase_orders[0].qty == 400

    # 3) 동일 시드 BalancedBot 맞대결 버튼 클릭 검증
    at.button(key=f"run_bot_bench_{active_run_id}_w1").click().run()
    assert not at.exception

    # 4) 사이드바 타임머신 W00 분기 되감기 검증
    at.sidebar.button(key="sb_rewind_btn").click().run()
    assert not at.exception
    branched_id = at.session_state["active_run_id"]
    assert branched_id != active_run_id
    assert ctrl.game_service.get_state(branched_id).week == 0


def test_web_controller_json_backup_export_and_deterministic_import(tmp_path: Path) -> None:
    """클라우드 재시작 대비 JSON 세이브 내보내기 -> 신규 DB 결정론적 복원 시 1원 단위 일치를 검증한다."""
    ctrl1 = WebDashboardController(db_path=tmp_path / "cloud_before.sqlite")
    st0 = ctrl1.start_new_run(company_name="모바일백업", seed=77)

    for w in range(1, 5):
        draft = ctrl1.evaluate_draft_action(
            run_id=st0.run_id,
            price=59_000,
            po_qty=400 if w == 1 else 0,
            ad_budget=200_000 if w >= 4 else 0,
            qa_hours=5,
            cs_extra_hours=0,
            marketing_hours=15,
            b2b_hours=10,
            automation_hours=10,
        )
        ctrl1.submit_turn(st0.run_id, draft.action)

    orig_state = ctrl1.game_service.get_state(st0.run_id)
    backup_json = ctrl1.export_run_backup(st0.run_id)

    # 완전히 새로운 빈 SQLite DB(클라우드 컨테이너 재시작 시뮬레이션)로 복원
    ctrl2 = WebDashboardController(db_path=tmp_path / "cloud_after.sqlite")
    restored = ctrl2.import_run_backup(backup_json)

    assert restored.week == orig_state.week == 4
    assert restored.ledger.cash == orig_state.ledger.cash
    assert restored.pnl.operating_profit() == orig_state.pnl.operating_profit()
    assert restored.total_sellable_inventory() == orig_state.total_sellable_inventory()
    assert restored.customer.rating == pytest.approx(orig_state.customer.rating)
    assert "[복원]" in ctrl2.get_company_name(restored.run_id)

    # 복원된 런에서도 과거 주차(W02) 타임머신 되감기 정상 동작 확인
    rewound = ctrl2.rewind_run(restored.run_id, target_week=2)
    assert rewound.week == 2

    # 잘못된 포맷 JSON 거부 확인
    with pytest.raises(ValueError):
        ctrl2.import_run_backup('{"format": "wrong"}')


def test_root_streamlit_cloud_entrypoint_smoke(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Streamlit Community Cloud 루트 진입점(streamlit_app.py)이 예외 없이 정상 렌더링됨을 검증한다."""
    db_file = tmp_path / "cloud_entry.sqlite"
    monkeypatch.setenv("BIZSIM_WEB_DB", str(db_file))
    root_entry = Path(__file__).resolve().parents[2] / "streamlit_app.py"

    at = AppTest.from_file(str(root_entry), default_timeout=25)
    at.run()
    assert not at.exception

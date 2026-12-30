# v1.2 세밀 경영 기능(미수금 빠른정산, 마이너스 한도 이자, 공장 2원화, 떨이 프로모션, CFO 예측, 3종 난이도) 검증 테스트 모듈
from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest
from streamlit.testing.v1 import AppTest

from bizsim.core.engine import new_game, run_week
from bizsim.core.preview import preview_action_impact, preview_week
from bizsim.core.state.action import PurchaseOrderRequest, TimeAllocation, WeeklyAction
from bizsim.core.state.company import RunStatus
from bizsim.core.state.ledger import EntryType, FlowClass, ScheduledCashFlow
from bizsim.interfaces.web.controller import WebDashboardController
from bizsim.services.config_io import default_config_dir, load_config_from_dir


def test_all_difficulty_scenarios_validate_against_json_schemas() -> None:
    """starter, standard, v1 하드코어 3종 시나리오 설정 파일이 모두 JSON Schema와 로더 검증을 통과한다."""
    cfg_root = default_config_dir()
    schema_dir = cfg_root / "schemas"
    schemas = {
        name: json.loads((schema_dir / f"{name}.schema.json").read_text(encoding="utf-8"))
        for name in ("scenario", "balance", "events")
    }
    for sub in (cfg_root / "scenarios" / "starter", cfg_root / "scenarios" / "standard", cfg_root):
        for name, schema in schemas.items():
            data = json.loads((sub / f"{name}.json").read_text(encoding="utf-8"))
            jsonschema.validate(instance=data, schema=schema)
        loaded = load_config_from_dir(sub)
        assert loaded.scenario.horizon_weeks == 52


def test_factoring_rescues_profitable_bankruptcy_and_charges_fee() -> None:
    """미수금 빠른정산(팩토링)이 S3 PO 잔금 파산을 방어하고 수수료를 정확히 차감하며 미래 미수금을 축소한다."""
    cfg = load_config_from_dir(default_config_dir() / "scenarios" / "standard")
    st = new_game(cfg, seed=42, run_id="t-fac")

    # 잔고 100만, 당주(W1) PO 잔금 484만(마통 -300만 초과 -> 그대로면 파산), W2/W3 미수금 총 600만
    st.ledger.cash = 1_000_000
    st.ledger.schedule = [
        ScheduledCashFlow("cf-po", 0, 1, -4_840_000, EntryType.PO_BALANCE, FlowClass.MANDATORY, "po-1"),
        ScheduledCashFlow("cf-rec1", 0, 2, 3_000_000, EntryType.SETTLEMENT_IN, FlowClass.INFLOW, "s1", True),
        ScheduledCashFlow("cf-rec2", 0, 3, 3_000_000, EntryType.SETTLEMENT_IN, FlowClass.INFLOW, "s2", True),
    ]

    prev = preview_week(st, cfg)
    assert prev.will_bankrupt_before_decision is True
    assert prev.max_factorable_amount == 4_800_000  # 600만 * 80%

    # 1) 팩토링 없이 진행하면 S3 파산
    res_no_fac = run_week(st, WeeklyAction(week=1), cfg)
    assert res_no_fac.new_state.status == RunStatus.BANKRUPT

    # 2) 빠른정산 400만 신청 시 수수료 4%(16만) 차감 후 +384만 조기 입금 -> 생존!
    res_fac = run_week(st, WeeklyAction(week=1, factoring_amount=4_000_000), cfg)
    assert res_fac.new_state.status == RunStatus.RUNNING
    assert res_fac.new_state.ledger.receivables_total() == 2_000_000
    fac_entries = [e for e in res_fac.ledger_entries if e.type == EntryType.FACTORING_IN]
    fee_entries = [e for e in res_fac.ledger_entries if e.type == EntryType.FINANCING_COST]
    assert len(fac_entries) == 1 and fac_entries[0].amount == 4_000_000
    assert any(e.amount == -160_000 for e in fee_entries)


def test_overdraft_cushion_survives_negative_cash_and_charges_weekly_interest() -> None:
    """긴급 마이너스 한도(-300만) 내에서는 음수 잔고여도 생존하되 주간 금융 이자가 자동 차감된다."""
    cfg = load_config_from_dir(default_config_dir() / "scenarios" / "standard")
    st = new_game(cfg, seed=7, run_id="t-od")
    st.ledger.cash = -1_000_000

    res = run_week(st, WeeklyAction(week=1), cfg)
    assert res.new_state.status == RunStatus.RUNNING
    interest_entries = [
        e for e in res.ledger_entries if e.type == EntryType.FINANCING_COST and "이자" in e.memo
    ]
    assert len(interest_entries) == 1 and interest_entries[0].amount < 0


def test_dual_supplier_fast_factory_and_flash_sale_promo_preserve_list_price() -> None:
    """김포 소량 급행 공장(MOQ 120, 2주 납기) 발주와 1주 떨이 프로모션(-20% 후 정가 원복)을 검증한다."""
    cfg = load_config_from_dir(default_config_dir() / "scenarios" / "starter")
    st = new_game(cfg, seed=13, run_id="t-dual-promo")
    orig_price = st.price

    # 김포 급행 공장 MOQ 120 + 50단위(150개) 발주 & -20% 떨이 프로모션
    act_base = WeeklyAction(week=1, time=TimeAllocation(marketing=10))
    act_promo = WeeklyAction(
        week=1,
        time=TimeAllocation(marketing=10),
        purchase_orders=(PurchaseOrderRequest("factory_fast", 150),),
        promo_discount_pct=20,
    )

    imp_base = preview_action_impact(st, act_base, cfg)
    imp_promo = preview_action_impact(st, act_promo, cfg)
    assert imp_promo.effective_b2c_price < imp_base.effective_b2c_price
    assert imp_promo.expected_b2c_demand > imp_base.expected_b2c_demand

    res_promo = run_week(st, act_promo, cfg)
    # 1주 프로모션 종료 후 기본 정가는 원복되어야 함
    assert res_promo.new_state.price == orig_price
    assert len(res_promo.new_state.purchase_orders) == 1
    po = res_promo.new_state.purchase_orders[0]
    assert po.supplier_id == "factory_fast"
    assert po.qty == 150
    assert po.arrival_week == 3  # 1주차 발주 + 2주 리드타임 = 3주차 입고


def test_web_controller_three_scenarios_cfo_hud_and_mobile_apptest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """웹 컨트롤러의 3종 난이도, 급행 공장·CFO 참모 예측, Starter 모드 AppTest 1턴 진행을 검증한다."""
    db_file = tmp_path / "v12_web.sqlite"
    ctrl = WebDashboardController(db_path=db_file)
    scens = ctrl.list_scenarios()
    assert [s.scenario_id for s in scens] == [
        "oem_mini_hood_starter",
        "oem_mini_hood_standard",
        "oem_mini_hood_v1",
    ]

    st0 = ctrl.start_new_run(company_name="입문실험", seed=42, scenario_id="oem_mini_hood_starter")
    assert st0.ledger.cash == 25_000_000
    assert st0.total_sellable_inventory() == 150

    vm0 = ctrl.build_cockpit_vm(st0.run_id)
    assert vm0.overdraft_limit == 5_000_000
    assert vm0.factoring_enabled is True
    assert vm0.promotion_enabled is True
    assert len(vm0.suppliers) == 2

    ev = ctrl.evaluate_draft_action(
        run_id=st0.run_id,
        price=59_000,
        po_qty=150,
        ad_budget=200_000,
        qa_hours=8,
        cs_extra_hours=0,
        marketing_hours=15,
        b2b_hours=10,
        automation_hours=10,
        supplier_id="factory_fast",
        promo_discount_pct=10,
    )
    assert ev.can_submit is True
    assert ev.impact is not None
    assert ev.impact.expected_b2c_sold > 0
    assert ev.impact.qa_expected_inspected > 0
    assert ev.po_estimate is not None and ev.po_estimate.arrival_week == 3

    # Streamlit AppTest로 입문 모드 시작 + 1턴 실행 무에러 검증
    monkeypatch.setenv("BIZSIM_WEB_DB", str(tmp_path / "v12_app.sqlite"))
    app_path = Path(__file__).resolve().parents[2] / "streamlit_app.py"
    at = AppTest.from_file(str(app_path), default_timeout=25)
    at.run()
    assert not at.exception
    at.sidebar.button(key="sb_start_new_btn").click().run()
    assert not at.exception
    rid = at.session_state["active_run_id"]
    assert rid is not None
    at.button(key=f"submit_turn_{rid}_w1").click().run()
    assert not at.exception

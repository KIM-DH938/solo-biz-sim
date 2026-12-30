# CEO War Room 대시보드의 사이드바·모바일 반응형 KPI·이벤트·의사결정·분석·포스트모템 UI 컴포넌트 모듈
from __future__ import annotations

import html
import random

import pandas as pd
import streamlit as st
import streamlit.components.v1 as components

from bizsim.core.errors import ActionValidationError
from bizsim.core.state.company import RunStatus
from bizsim.interfaces.web.charts import (
    PLOTLY_MOBILE_CONFIG,
    build_asset_composition_chart,
    build_cash_cliff_chart,
    build_profit_vs_cash_chart,
)
from bizsim.interfaces.web.controller import (
    AnalyticsVM,
    BenchmarkComparisonVM,
    CockpitVM,
    DraftActionEvaluation,
    PostmortemVM,
    WebDashboardController,
)
from bizsim.interfaces.web.game_content import (
    TASK_BY_ID,
    TASK_DECK,
    aggregate_tasks_to_hours,
    recommended_default_tasks,
)
from bizsim.interfaces.web.pixel_office import render_pixel_office_html
from bizsim.interfaces.web.styles import fmt_krw, fmt_krw_compact, status_korean

_TIME_TASKS: tuple[tuple[str, str], ...] = (
    ("qa", "품질 검수 (QA)"),
    ("cs_extra", "CS 추가 대응"),
    ("marketing", "마케팅·콘텐츠"),
    ("b2b", "B2B 영업"),
    ("automation", "업무 자동화"),
)


def _clamp_time_slider(changed_key: str, all_keys: list[str], max_total: int) -> None:
    """슬라이더 합계가 가용 자유 시간을 초과하지 않도록 변경된 슬라이더를 즉시 제한한다."""
    other_sum = sum(int(st.session_state.get(k, 0)) for k in all_keys if k != changed_key)
    allowed = max(0, max_total - other_sum)
    if int(st.session_state.get(changed_key, 0)) > allowed:
        st.session_state[changed_key] = allowed


def _apply_time_preset(all_keys: list[str], values: list[int], max_total: int) -> None:
    """시간 배분 프리셋을 자유 시간 한도 내로 적용한다."""
    rem = max(0, max_total)
    for k, v in zip(all_keys, values):
        take = min(rem, max(0, v))
        st.session_state[k] = take
        rem -= take


def _set_widget_value(key: str, value: int) -> None:
    """원터치 프리셋 버튼 클릭 시 세션 위젯 값을 갱신한다."""
    st.session_state[key] = value


def _build_po_qty_options(moq: int) -> list[int]:
    """공장 MOQ부터 50개 단위 정밀 구간을 포함한 발주 수량 선택지를 생성한다."""
    opts: list[int] = [0, moq]
    first_grid = ((moq // 50) + 1) * 50
    q = first_grid
    fine_limit = max(moq + 300, 500)
    while q <= fine_limit:
        if q not in opts:
            opts.append(q)
        q += 50
    coarse_limit = max(moq * 4, 1600)
    q = ((fine_limit // 100) + 1) * 100
    while q <= coarse_limit:
        if q not in opts:
            opts.append(q)
        q += 100 if q < 1000 else 200
    return opts


def render_sidebar(controller: WebDashboardController) -> str | None:
    """사이드바(새 게임 시작, 저장된 게임 불러오기, 타임머신, JSON 백업·복원)를 렌더링한다."""
    st.sidebar.markdown("## 🧭 CEO 관제실 메뉴")

    active_run_id: str | None = st.session_state.get("active_run_id")
    scenarios = controller.list_scenarios()
    saved_runs = controller.list_saved_runs()

    # 1) 새 게임 시작
    with st.sidebar.expander("🚀 새 게임 시작", expanded=(active_run_id is None)):
        scen_map = {s.scenario_id: s for s in scenarios}
        selected_scen = st.selectbox(
            "난이도 · 시나리오 선택",
            options=[s.scenario_id for s in scenarios],
            format_func=lambda sid: scen_map[sid].difficulty_label,
            key="sb_scenario_id",
        )
        st.caption(scen_map[selected_scen].description)
        company_name = st.text_input(
            "회사명",
            value=st.session_state.get("sb_company_name", "스마트후드랩"),
            max_chars=30,
            key="sb_company_name",
        )
        if "sb_seed_value" not in st.session_state:
            st.session_state["sb_seed_value"] = 42

        scol1, scol2 = st.columns([2, 1])
        with scol1:
            seed_val = st.number_input(
                "Random Seed",
                min_value=1,
                max_value=999_999,
                step=1,
                key="sb_seed_value",
            )
        with scol2:
            st.markdown("<div style='height: 1.7rem;'></div>", unsafe_allow_html=True)
            if st.button("🎲 랜덤", width="stretch", key="sb_random_seed_btn"):
                st.session_state["sb_seed_value"] = random.randint(1, 99_999)
                st.rerun()

        if st.button("새 게임 시작", type="primary", width="stretch", key="sb_start_new_btn"):
            state = controller.start_new_run(
                company_name=company_name,
                seed=int(seed_val),
                scenario_id=selected_scen,
            )
            st.session_state["active_run_id"] = state.run_id
            st.session_state["last_turn_narratives"] = []
            st.toast(f"'{company_name}' 경영을 시작했습니다 (Seed #{seed_val}).")
            st.rerun()

    # 2) 저장된 게임 불러오기
    st.sidebar.markdown("---")
    st.sidebar.markdown("### 💾 저장된 게임 불러오기")
    if not saved_runs:
        st.sidebar.caption("저장된 플레이 기록이 없습니다. 위에서 새 게임을 시작하세요.")
    else:
        run_map = {r.run_id: r for r in saved_runs}
        run_ids = [r.run_id for r in saved_runs]
        default_idx = run_ids.index(active_run_id) if active_run_id in run_ids else 0

        def _fmt_run(rid: str) -> str:
            item = run_map[rid]
            badge = {"RUNNING": "▶", "COMPLETED": "🏆", "BANKRUPT": "💥"}.get(item.status, "•")
            return f"{badge} {item.company_name} | W{item.week:02d} | S#{item.seed} | {fmt_krw_compact(item.net_worth)}"

        picked_id = st.sidebar.selectbox(
            "플레이 기록 선택",
            options=run_ids,
            index=default_idx,
            format_func=_fmt_run,
            key="sb_saved_run_select",
        )
        if st.sidebar.button("선택한 게임 이어하기", width="stretch", key="sb_load_run_btn"):
            st.session_state["active_run_id"] = picked_id
            st.session_state["last_turn_narratives"] = []
            st.rerun()

    # 3) 타임머신 (주차 되감기 & 분기)
    active_state = None
    if active_run_id is not None:
        try:
            active_state = controller.game_service.get_state(active_run_id)
        except KeyError:
            st.session_state["active_run_id"] = None
            return None

        st.sidebar.markdown("---")
        st.sidebar.markdown("### ⏪ 타임머신 (Replay & Branch)")
        if active_state.week == 0:
            st.sidebar.caption("1주 이상 진행한 뒤 과거 주차로 되감기 분기를 만들 수 있습니다.")
        else:
            rewind_options = list(range(0, active_state.week))
            default_rw = max(0, active_state.week - 1)
            target_week = st.sidebar.selectbox(
                "되감기 목표 주차",
                options=rewind_options,
                index=rewind_options.index(default_rw),
                format_func=lambda w: "W00 (초기 상태)" if w == 0 else f"W{w:02d} 종료 시점",
                key=f"sb_rewind_week_{active_run_id}",
            )
            if st.sidebar.button(
                f"W{target_week:02d}로 분기 되감기",
                width="stretch",
                key="sb_rewind_btn",
            ):
                branched = controller.rewind_run(active_run_id, int(target_week))
                st.session_state["active_run_id"] = branched.run_id
                st.session_state["last_turn_narratives"] = []
                st.toast(f"W{target_week:02d} 스냅샷에서 새 분기 런을 생성했습니다.")
                st.rerun()

    # 4) 클라우드 세이브 백업·복원 (모바일·무료 클라우드 재시작 대비)
    st.sidebar.markdown("---")
    with st.sidebar.expander("☁️ 세이브 파일 백업 · 복원 (JSON)", expanded=False):
        st.caption("무료 클라우드 서버는 장시간 미사용 시 초기화될 수 있으므로 중요 플레이는 휴대폰에 JSON으로 저장해 두세요.")
        if active_run_id is not None and active_state is not None:
            backup_str = controller.export_run_backup(active_run_id)
            st.download_button(
                "💾 현재 플레이 JSON 백업 저장",
                data=backup_str.encode("utf-8"),
                file_name=f"{active_run_id}_W{active_state.week:02d}.json",
                mime="application/json",
                width="stretch",
                key=f"sb_export_{active_run_id}_w{active_state.week}",
            )

        uploaded = st.file_uploader(
            "백업 파일(.json) 선택",
            type=["json"],
            key="sb_import_uploader",
        )
        if uploaded is not None:
            if st.button("📥 선택한 세이브 복원하기", width="stretch", key="sb_import_btn"):
                try:
                    raw = uploaded.getvalue().decode("utf-8")
                    restored = controller.import_run_backup(raw)
                    st.session_state["active_run_id"] = restored.run_id
                    st.session_state["last_turn_narratives"] = []
                    st.toast(f"W{restored.week:02d} 상태로 세이브를 복원했습니다.")
                    st.rerun()
                except Exception as exc:
                    st.error(f"세이브 복원 실패: {exc}")

    if active_run_id is not None and active_state is not None:
        st.sidebar.markdown("---")
        st.sidebar.caption(
            f"활성 런 · `{active_run_id}`\n\n"
            f"시나리오 · `{active_state.scenario_id}` | Seed · `{active_state.seed}`\n\n"
            f"자동화 Lv.{active_state.automation.level} (절감 {active_state.automation.saving_rate*100:.0f}%) | "
            f"B2B 파이프라인 {active_state.b2b.pipeline:.1f}"
        )

    return st.session_state.get("active_run_id")


def render_mobile_quick_menu(controller: WebDashboardController, vm: CockpitVM) -> None:
    """모바일 세로 화면에서 사이드바를 열지 않고도 세션·타임머신·백업을 조작하는 빠른 메뉴를 렌더링한다."""
    with st.expander("📱 빠른 메뉴 (세션 전환 · 타임머신 · JSON 백업)", expanded=False):
        q1, q2 = st.columns(2)
        with q1:
            saved = controller.list_saved_runs()
            if saved:
                run_map = {r.run_id: r for r in saved}
                ids = [r.run_id for r in saved]
                idx = ids.index(vm.run_id) if vm.run_id in ids else 0
                picked = st.selectbox(
                    "저장된 게임 전환",
                    options=ids,
                    index=idx,
                    format_func=lambda rid: f"{run_map[rid].company_name} (W{run_map[rid].week:02d} · {fmt_krw_compact(run_map[rid].net_worth)})",
                    key=f"qm_switch_{vm.run_id}",
                )
                if picked != vm.run_id and st.button("이 게임으로 전환", width="stretch", key=f"qm_go_{vm.run_id}"):
                    st.session_state["active_run_id"] = picked
                    st.session_state["last_turn_narratives"] = []
                    st.rerun()

            backup_str = controller.export_run_backup(vm.run_id)
            st.download_button(
                "💾 현재 세이브 휴대폰에 저장 (.json)",
                data=backup_str.encode("utf-8"),
                file_name=f"{vm.run_id}_W{vm.current_week:02d}.json",
                mime="application/json",
                width="stretch",
                key=f"qm_export_{vm.run_id}_w{vm.current_week}",
            )

        with q2:
            if vm.available_rewind_weeks:
                rw_opts = list(vm.available_rewind_weeks)
                rw_target = st.selectbox(
                    "빠른 타임머신 되감기",
                    options=rw_opts,
                    index=len(rw_opts) - 1,
                    format_func=lambda w: "W00 (초기)" if w == 0 else f"W{w:02d} 시점",
                    key=f"qm_rw_sel_{vm.run_id}_w{vm.current_week}",
                )
                if st.button(
                    f"⏪ W{rw_target:02d}로 분기 되감기",
                    width="stretch",
                    key=f"qm_rw_btn_{vm.run_id}_w{vm.current_week}",
                ):
                    branched = controller.rewind_run(vm.run_id, int(rw_target))
                    st.session_state["active_run_id"] = branched.run_id
                    st.session_state["last_turn_narratives"] = []
                    st.toast(f"W{rw_target:02d} 분기로 이동했습니다.")
                    st.rerun()
            else:
                st.caption("1주 이상 진행 후 타임머신 되감기가 활성화됩니다.")

            if st.button("🚀 새 랜덤 시드로 바로 시작", width="stretch", key=f"qm_new_{vm.run_id}"):
                new_seed = random.randint(1, 99_999)
                new_st = controller.start_new_run(
                    company_name=vm.company_name,
                    seed=new_seed,
                    scenario_id=vm.state.scenario_id,
                )
                st.session_state["active_run_id"] = new_st.run_id
                st.session_state["last_turn_narratives"] = []
                st.toast(f"새 게임 시작 (Seed #{new_seed}).")
                st.rerun()

            if not vm.factoring_enabled:
                st.caption("현재 하드코어(v1.1) 런입니다. 빠른정산·급행공장·마통을 쓰려면 아래 버튼으로 입문 모드를 시작하세요.")
                if st.button("🟢 경영 입문(v1.2)으로 새로 시작", type="primary", width="stretch", key=f"qm_starter_{vm.run_id}"):
                    new_seed = random.randint(1, 99_999)
                    new_st = controller.start_new_run(
                        company_name=vm.company_name,
                        seed=new_seed,
                        scenario_id="oem_mini_hood_starter",
                    )
                    st.session_state["active_run_id"] = new_st.run_id
                    st.session_state["last_turn_narratives"] = []
                    st.toast(f"경영 입문(v1.2) 모드를 시작했습니다 (Seed #{new_seed}).")
                    st.rerun()


def render_welcome_screen(controller: WebDashboardController) -> None:
    """활성 런이 없을 때 난이도 선택이 포함된 CEO War Room 초기 시작 화면을 렌더링한다."""
    scenarios = controller.list_scenarios()
    scen_map = {s.scenario_id: s for s in scenarios}
    st.markdown(
        """
        <div class="wr-header">
          <div>
            <div class="wr-title">🏢 1인 소기업 CEO 경영 관제실</div>
            <div class="wr-subtitle">52주 턴제 자금흐름·빠른정산·공장 2원화·CFO 참모 실전 시뮬레이터 (v1.2)</div>
          </div>
          <div class="wr-pill-group">
            <span class="wr-pill wr-pill-running">v1.3 PIXEL</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    chosen_sid = st.radio(
        "난이도 모드 선택",
        options=[s.scenario_id for s in scenarios],
        index=0,
        format_func=lambda sid: f"{scen_map[sid].difficulty_label} — {scen_map[sid].description}",
        key="welcome_scenario_id",
    )
    scen = scen_map[chosen_sid]
    od_txt = f"마통 -{scen.overdraft_limit // 10000:,}만" if scen.overdraft_limit > 0 else "무차입(0원 파산)"
    fac_txt = "빠른정산 ON" if scen.factoring_enabled else "빠른정산 불가"
    inv_txt = f"초기재고 {scen.initial_inventory_qty:,}개" if scen.initial_inventory_qty > 0 else "초기재고 0개"

    st.markdown(
        f"""
        <div class="wr-kpi-grid">
          <div class="wr-kpi-card wr-kpi-ok wr-kpi-span-mobile">
            <div class="wr-kpi-label">{html.escape(scen.difficulty_label)} · 초기 자본금</div>
            <div class="wr-kpi-value">{fmt_krw(scen.initial_cash)}</div>
            <div class="wr-kpi-sub">{html.escape(scen.product_name)} · {inv_txt} · {od_txt}</div>
          </div>
          <div class="wr-kpi-card wr-kpi-ok">
            <div class="wr-kpi-label">판매가 / 원가</div>
            <div class="wr-kpi-value">{scen.initial_price:,}원</div>
            <div class="wr-kpi-sub">메인 원가 {scen.unit_cost_net:,}원</div>
          </div>
          <div class="wr-kpi-card wr-kpi-ok">
            <div class="wr-kpi-label">공급 공장 · MOQ</div>
            <div class="wr-kpi-value">{scen.supplier_count}곳 · {scen.moq:,}개</div>
            <div class="wr-kpi-sub">{'소량 급행 공장(2주) 지원' if scen.supplier_count > 1 else '단일 공장 (3주)'}</div>
          </div>
          <div class="wr-kpi-card wr-kpi-ok">
            <div class="wr-kpi-label">현금 방어 수단</div>
            <div class="wr-kpi-value">{fac_txt}</div>
            <div class="wr-kpi-sub">{od_txt}</div>
          </div>
          <div class="wr-kpi-card wr-kpi-ok">
            <div class="wr-kpi-label">대표 시간 제약</div>
            <div class="wr-kpi-value">주 50시간</div>
            <div class="wr-kpi-sub">CS 강제 차감 · 자동화 절감</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown("### 🚀 바로 경영 시작")
    with st.form("welcome_quick_start"):
        wc1, wc2 = st.columns([1.6, 1])
        with wc1:
            cname = st.text_input("회사명", value="스마트후드랩", max_chars=30)
        with wc2:
            seed = st.number_input("Random Seed", min_value=1, max_value=999_999, value=42, step=1)
        submitted = st.form_submit_button("▶ 1주차 경영 개시", type="primary", width="stretch")
        if submitted:
            st_new = controller.start_new_run(company_name=cname, seed=int(seed), scenario_id=scen.scenario_id)
            st.session_state["active_run_id"] = st_new.run_id
            st.session_state["last_turn_narratives"] = []
            st.rerun()

    st.caption("📱 안드로이드 Chrome 메뉴(⋮) → '설치 및 바로가기 만들기'를 누르면 홈 화면에서 앱처럼 바로 실행할 수 있습니다.")


def render_header(vm: CockpitVM) -> None:
    """상단 관제실 타이틀과 상태 배지를 렌더링한다."""
    pill_cls = {
        "RUNNING": "wr-pill-running",
        "BANKRUPT": "wr-pill-bankrupt",
        "COMPLETED": "wr-pill-completed",
    }.get(vm.state.status.value, "")
    safe_company = html.escape(vm.company_name)
    safe_prod = html.escape(vm.config.scenario.product.name)
    st.markdown(
        f"""
        <div class="wr-header">
          <div>
            <div class="wr-title">🏢 {safe_company} — CEO 관제실</div>
            <div class="wr-subtitle">{safe_prod} · Seed #{vm.state.seed} · 판매가 {vm.state.price:,}원</div>
          </div>
          <div class="wr-pill-group">
            <span class="wr-pill {pill_cls}">{status_korean(vm.state.status.value)}</span>
            <span class="wr-pill">W{vm.current_week:02d} / {vm.horizon_weeks}</span>
            <span class="wr-pill wr-pill-running">v1.3 PIXEL</span>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_kpi_strip(vm: CockpitVM) -> None:
    """데스크톱 5열 / 안드로이드 모바일 2열(현금 상단 강조) 반응형 핵심 KPI 스트립을 렌더링한다."""
    week_main = f"W{vm.current_week:02d} / {vm.horizon_weeks}"
    next_hint = (
        f"다음 의사결정 W{vm.next_week:02d}"
        if vm.state.status == RunStatus.RUNNING
        else status_korean(vm.state.status.value)
    )

    cash_cls = "wr-kpi-danger" if (vm.cash_low_warning or vm.overdraft_used > 0) else "wr-kpi-ok"
    cash_val_cls = "wr-kpi-value-danger" if (vm.cash_low_warning or vm.overdraft_used > 0) else ""
    if vm.cash_delta_prev_week is None:
        cash_delta_html = "초기 자본금 기준"
    else:
        dcls = "wr-delta-pos" if vm.cash_delta_prev_week >= 0 else "wr-delta-neg"
        cash_delta_html = f"전주 <span class='{dcls}'>{fmt_krw(vm.cash_delta_prev_week, signed=True)}</span>"
    if vm.overdraft_used > 0:
        warn_tag = f" · 🚨 마통 사용 ({fmt_krw_compact(vm.available_liquidity)} 남음)"
    elif vm.cash_low_warning:
        warn_tag = " · ⚠️ 500만 미만"
    else:
        warn_tag = ""
    od_sub = f" · 마통 한도 {fmt_krw_compact(vm.overdraft_limit)}" if vm.overdraft_limit > 0 else ""

    if vm.net_worth_delta_prev_week is None:
        nw_delta_html = f"영업이익 {fmt_krw_compact(vm.operating_profit_cum, signed=True)}"
    else:
        dcls = "wr-delta-pos" if vm.net_worth_delta_prev_week >= 0 else "wr-delta-neg"
        nw_delta_html = f"전주 <span class='{dcls}'>{fmt_krw_compact(vm.net_worth_delta_prev_week, signed=True)}</span>"

    inv_cls = "wr-kpi-warn" if (vm.inventory_units == 0 and not vm.open_pos) else "wr-kpi-ok"
    cs_warn = vm.time_budget.forced_cs_hours >= 15.0 or vm.rating < 4.10
    r_cls = "wr-kpi-warn" if cs_warn else "wr-kpi-ok"

    st.markdown(
        f"""
        <div class="wr-kpi-grid">
          <div class="wr-kpi-card wr-kpi-ok">
            <div class="wr-kpi-label">현재 주차 · 시즌</div>
            <div class="wr-kpi-value">{week_main}</div>
            <div class="wr-kpi-sub"><b>{vm.season_label}</b> (×{vm.season_index:.2f})<br/>{next_hint}</div>
          </div>
          <div class="wr-kpi-card {cash_cls} wr-kpi-span-mobile">
            <div class="wr-kpi-label">현금 잔고{warn_tag}</div>
            <div class="wr-kpi-value {cash_val_cls}">{fmt_krw(vm.cash)}</div>
            <div class="wr-kpi-sub">{cash_delta_html}{od_sub}<br/>미수금 {fmt_krw_compact(vm.receivables)} · 부가세 {fmt_krw_compact(vm.vat_payable)}</div>
          </div>
          <div class="wr-kpi-card wr-kpi-ok">
            <div class="wr-kpi-label">순자산</div>
            <div class="wr-kpi-value">{fmt_krw_compact(vm.net_worth)}</div>
            <div class="wr-kpi-sub">{nw_delta_html}<br/>영업이익 {fmt_krw_compact(vm.operating_profit_cum, signed=True)}</div>
          </div>
          <div class="wr-kpi-card {inv_cls}">
            <div class="wr-kpi-label">재고 · 입고 대기 PO</div>
            <div class="wr-kpi-value">{vm.inventory_units:,}개</div>
            <div class="wr-kpi-sub">검수 {vm.inventory_inspected:,} / 미검수 {vm.inventory_uninspected:,}<br/><b>{html.escape(vm.open_po_summary_text)}</b></div>
          </div>
          <div class="wr-kpi-card {r_cls}">
            <div class="wr-kpi-label">평점 · CS 부하</div>
            <div class="wr-kpi-value">★ {vm.rating:.2f}</div>
            <div class="wr-kpi-sub">리뷰 {vm.review_count:,} · 인지도 {vm.awareness:.2f}<br/>백로그 <b>{vm.cs_backlog}건</b> · 강제 <b>{vm.time_budget.forced_cs_hours:.1f}h</b></div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_pending_events(vm: CockpitVM) -> dict[str, str]:
    """대기 중인 돌발 이벤트를 모바일 친화 카드 형태로 표시하고 선택된 choice_id 매핑을 반환한다."""
    selected: dict[str, str] = {}
    if not vm.event_cards:
        return selected

    st.markdown('<div class="wr-section-title">🚨 돌발 이벤트 긴급 대응 필요</div>', unsafe_allow_html=True)
    for card in vm.event_cards:
        box_cls = "wr-event-box wr-event-bankrupt" if card.all_choices_cause_bankruptcy else "wr-event-box"
        st.markdown(
            f"""
            <div class="{box_cls}">
              <div class="wr-event-title">⚡ {html.escape(card.event_name)} ({card.instance_id}) · 기한 W{card.deadline_week:02d}</div>
              <div style="font-size:0.82rem; color:#E2E8F0;">
                미응답 시 기본 선택(<code>{card.default_choice}</code>)이 자동 적용됩니다.
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if card.all_choices_cause_bankruptcy:
            st.error(
                "D2 불가피 파산 경고 — 모든 선택지가 현금 잔고를 0원 미만으로 떨어뜨립니다. "
                "어느 선택지를 고르더라도 당주 이벤트 처리 직후 즉시 파산 판정됩니다."
            )

        cards_html: list[str] = ['<div class="wr-choice-grid">']
        selectable_ids: list[str] = []
        choice_labels: dict[str, str] = {}
        for ch in card.choices:
            r_str = f"평점 {ch.rating_delta:+.2f}" if ch.rating_delta is not None else ""
            t_str = (
                f"시간 -{ch.time_lock_hours:.0f}h({ch.time_lock_weeks}주)"
                if ch.time_lock_hours is not None
                else ""
            )
            if ch.blocked_by_cash:
                badge = '<span class="wr-tag wr-tag-block">🚫 잔고 차단</span>'
                c_cls = "wr-choice-card wr-choice-blocked"
            elif not ch.affordable and card.all_choices_cause_bankruptcy:
                badge = '<span class="wr-tag wr-tag-block">💥 파산 유발</span>'
                c_cls = "wr-choice-card"
            else:
                badge = '<span class="wr-tag wr-tag-ok">선택 가능</span>'
                c_cls = "wr-choice-card"

            meta_tags = [f"<span class='wr-tag'>현금 {fmt_krw(ch.estimated_cash_delta, signed=True)}</span>"]
            if r_str:
                meta_tags.append(f"<span class='wr-tag wr-tag-warn'>{r_str}</span>")
            if t_str:
                meta_tags.append(f"<span class='wr-tag wr-tag-warn'>{t_str}</span>")
            for tag in ch.effect_tags:
                meta_tags.append(f"<span class='wr-tag'>{html.escape(tag)}</span>")

            cards_html.append(
                f"""
                <div class="{c_cls}">
                  <div class="wr-choice-head"><span>{html.escape(ch.label)}</span>{badge}</div>
                  <div class="wr-choice-meta">{''.join(meta_tags)}</div>
                </div>
                """
            )
            if not ch.blocked_by_cash:
                selectable_ids.append(ch.choice_id)
                parts = [ch.label, f"현금 {fmt_krw_compact(ch.estimated_cash_delta, signed=True)}"]
                if r_str:
                    parts.append(r_str)
                if t_str:
                    parts.append(t_str)
                if not ch.affordable and card.all_choices_cause_bankruptcy:
                    parts.append("[파산 유발]")
                choice_labels[ch.choice_id] = " · ".join(parts)
        cards_html.append("</div>")
        st.markdown("".join(cards_html), unsafe_allow_html=True)

        if selectable_ids:
            default_idx = (
                selectable_ids.index(card.default_choice)
                if card.default_choice in selectable_ids
                else 0
            )
            chosen = st.radio(
                f"'{card.event_name}' 대응 선택",
                options=selectable_ids,
                index=default_idx,
                format_func=lambda cid: choice_labels[cid],
                key=f"ev_choice_{vm.run_id}_w{vm.next_week}_{card.instance_id}",
            )
            selected[card.instance_id] = chosen
    return selected


def _apply_task_deck_preset(prefix: str, target_ids: list[str]) -> None:
    """세부 업무 카드 체크박스 상태를 지정한 조합으로 일괄 반영한다."""
    tset = set(target_ids)
    for card in TASK_DECK:
        st.session_state[f"task_{prefix}_{card.id}"] = card.id in tset


def render_pixel_office_panel(
    vm: CockpitVM,
    active_stations: list[str],
    preview_hired_staff: list[str],
    ceo_bubble: str = "열일중!",
) -> None:
    """움직이는 도트 오피스 캔버스, 포켓몬풍 NPC 대화창, 사무실 성장 게이지 및 업적 배지를 렌더링한다."""
    office = vm.office_tier
    office_level = office.level if office is not None else 1
    office_short_map = {1: "원룸창고", 2: "공유오피스", 3: "단독사옥"}
    last_op = int(vm.last_report.get("operating_profit_week", 0)) if vm.last_report else 0
    open_po_qty = sum(p.qty for p in vm.open_pos)

    payload = {
        "office_level": office_level,
        "office_short": office_short_map.get(office_level, "OFFICE"),
        "week": vm.current_week,
        "season_label": vm.season_label,
        "hired_staff": preview_hired_staff,
        "inventory_units": vm.inventory_units,
        "inventory_uninspected": vm.inventory_uninspected,
        "has_cash_cliff": vm.has_cash_cliff,
        "overdraft_used": vm.overdraft_used,
        "cs_backlog": vm.cs_backlog,
        "open_po_qty": open_po_qty,
        "last_op_profit": last_op,
        "active_stations": active_stations or ["desk"],
        "ceo_bubble": ceo_bubble,
        "dialogues": [
            {
                "speaker_id": d.speaker_id,
                "speaker_name": d.speaker_name,
                "speaker_role": d.speaker_role,
                "mood": d.mood,
                "text": d.text,
            }
            for d in vm.dialogues
        ],
    }
    components.html(render_pixel_office_html(payload), height=320, scrolling=False)

    if office is not None:
        unlocked_cnt = sum(1 for a in vm.achievements if a.unlocked)
        total_ach = len(vm.achievements)
        st.progress(
            min(1.0, max(0.0, office.progress_ratio)),
            text=f"🏢 {office.name} · {office.next_goal_text}",
        )
        with st.expander(f"🏆 경영 업적 ({unlocked_cnt} / {total_ach} 달성) · 팀원 {len(vm.hired_staff_ids)}명", expanded=False):
            ach_html = ['<div class="wr-ach-strip">']
            for a in vm.achievements:
                cls = "wr-ach-badge wr-ach-unlocked" if a.unlocked else "wr-ach-badge"
                mark = "✓ " if a.unlocked else "🔒 "
                ach_html.append(
                    f'<span class="{cls}" title="{html.escape(a.desc)}">{mark}{a.icon} {html.escape(a.title)}</span>'
                )
            ach_html.append("</div>")
            st.markdown("".join(ach_html), unsafe_allow_html=True)


def render_cockpit_tab(controller: WebDashboardController, vm: CockpitVM) -> None:
    """메인 1-Screen Cockpit(도트 오피스, KPI, 이벤트, 세부 업무 카드, 팀원 채용, 현금 절벽 차트)을 렌더링한다."""
    # 1. 도트 오피스 프리뷰용 현재 선택 업무/팀원 상태 선읽기
    wk_prefix = f"{vm.run_id}_w{vm.next_week}"
    preview_stations: list[str] = []
    preview_bubble = "열일중!"
    for card in TASK_DECK:
        if st.session_state.get(f"task_{wk_prefix}_{card.id}", False):
            if card.station not in preview_stations:
                preview_stations.append(card.station)
            preview_bubble = card.bubble
    preview_hired = list(vm.hired_staff_ids)
    for role in vm.staff_roles:
        h_key = f"hr_{wk_prefix}_{role.role_id}"
        if h_key in st.session_state:
            want_hired = bool(st.session_state[h_key])
            if want_hired and role.role_id not in preview_hired:
                preview_hired.append(role.role_id)
            elif not want_hired and role.role_id in preview_hired:
                preview_hired.remove(role.role_id)

    render_pixel_office_panel(vm, preview_stations, preview_hired, ceo_bubble=preview_bubble)
    render_kpi_strip(vm)

    if vm.state.status != RunStatus.RUNNING:
        st.info("이미 종료된 게임입니다. '최종 분석 & AI 맞대결' 탭에서 결과를 확인하거나 타임머신으로 되감아 보세요.")
        return

    selected_decisions = render_pending_events(vm)

    left_col, right_col = st.columns([1.22, 1.08], gap="large")

    with right_col:
        st.markdown(f'<div class="wr-section-title">🎛️ W{vm.next_week:02d} 주간 의사결정</div>', unsafe_allow_html=True)

        prod = vm.config.scenario.product
        wk_prefix = f"{vm.run_id}_w{vm.next_week}"
        ad_key = f"ad_{wk_prefix}"

        pcol1, pcol2 = st.columns(2)
        with pcol1:
            price_val = st.number_input(
                f"판매가 ({prod.price_step:,}원 단위)",
                min_value=prod.min_price,
                max_value=prod.max_price,
                value=int(vm.state.price),
                step=prod.price_step,
                key=f"price_{wk_prefix}",
            )
        with pcol2:
            if ad_key not in st.session_state:
                st.session_state[ad_key] = 0 if vm.preview.sellable_stock_after_arrival == 0 else 200_000
            ad_val = st.number_input(
                "주간 광고비 (원)",
                min_value=0,
                max_value=5_000_000,
                step=50_000,
                key=ad_key,
            )

        # 모바일 엄지 원터치 광고비 프리셋
        ap1, ap2, ap3, ap4 = st.columns(4)
        for col, amt, lbl in (
            (ap1, 0, "광고 0원"),
            (ap2, 200_000, "20만"),
            (ap3, 350_000, "35만"),
            (ap4, 500_000, "50만"),
        ):
            with col:
                st.button(
                    lbl,
                    width="stretch",
                    key=f"ad_pre_{wk_prefix}_{amt}",
                    on_click=_set_widget_value,
                    args=(ad_key, amt),
                )

        if vm.preview.sellable_stock_after_arrival == 0 and vm.config.balance.ads.auto_pause_on_stockout:
            st.caption("입고 후 판매 가능 재고가 0개이므로 광고비는 자동 일시중지(0원 집행)됩니다.")

        # 1주 재고 떨이 프로모션 (활성 시나리오에서만 표시)
        promo_pct = 0
        if vm.promotion_enabled and len(vm.promo_discounts) > 1:
            promo_pct = int(
                st.radio(
                    "🔥 이번 주 재고 떨이 프로모션 (1주 한정, 다음 주 정가 복귀)",
                    options=list(vm.promo_discounts),
                    index=0,
                    horizontal=True,
                    format_func=lambda p: "정가 (0%)" if p == 0 else f"-{p}% 떨이",
                    key=f"promo_{wk_prefix}",
                )
            )

        # 공장 2원화 선택 + 50개 단위 세밀 발주
        sup_map = {s.supplier_id: s for s in vm.suppliers}
        if len(vm.suppliers) > 1:
            selected_sup_id = st.radio(
                "🏭 발주 공장 선택 (저단가 대량 vs 소량 급행)",
                options=[s.supplier_id for s in vm.suppliers],
                index=0,
                format_func=lambda sid: (
                    f"{sup_map[sid].name} · 단가 {sup_map[sid].unit_cost_net:,}원 · MOQ {sup_map[sid].moq}개"
                ),
                key=f"sup_{wk_prefix}",
            )
            sup_vm = sup_map[selected_sup_id]
        else:
            sup_vm = vm.suppliers[0]
            selected_sup_id = sup_vm.supplier_id

        po_options = _build_po_qty_options(sup_vm.moq)
        po_key = f"po_qty_{wk_prefix}"
        if po_key in st.session_state and st.session_state[po_key] not in po_options:
            st.session_state[po_key] = 0
        po_qty = st.select_slider(
            f"신규 공장 발주 수량 (50개 단위 정밀 조절 · MOQ {sup_vm.moq:,}개 · {sup_vm.lead_time_weeks}주 납기)",
            options=po_options,
            value=0,
            format_func=lambda q: "발주 안 함 (0개)" if q == 0 else f"{q:,}개",
            key=po_key,
        )

        # 긴급 현금 방어: 미수금 빠른정산(팩토링)
        factoring_val = 0
        if vm.factoring_enabled:
            max_fac = vm.max_factorable_amount
            fee_pct = vm.factoring_fee_rate * 100.0
            st.markdown(f"#### 💳 미수금 빠른정산 (팩토링 · 수수료 {fee_pct:.1f}%)")
            if max_fac <= 0:
                st.caption("즉시 현금화할 정산대기 미수금이 아직 없습니다.")
            else:
                fac_key = f"fac_{wk_prefix}"
                if fac_key not in st.session_state:
                    st.session_state[fac_key] = 0
                if int(st.session_state[fac_key]) > max_fac:
                    st.session_state[fac_key] = max_fac
                fac_step = min(100_000, max_fac)
                factoring_val = int(
                    st.slider(
                        f"즉시 조기 정산 신청액 (최대 {fmt_krw(max_fac)})",
                        min_value=0,
                        max_value=max_fac,
                        step=fac_step,
                        key=fac_key,
                    )
                )
                fc1, fc2, fc3 = st.columns(3)
                for fcol, famt, flbl in (
                    (fc1, 0, "미사용"),
                    (fc2, (max_fac // 2 // fac_step) * fac_step, "50% 정산"),
                    (fc3, max_fac, "최대 정산"),
                ):
                    with fcol:
                        st.button(
                            flbl,
                            width="stretch",
                            key=f"fac_pre_{wk_prefix}_{flbl}",
                            on_click=_set_widget_value,
                            args=(fac_key, famt),
                        )

        # 세부 회사 업무 카드 보드 (실제 1인 기업 할 일 선택 -> 5대 시간 카테고리 자동 집계)
        tb = vm.time_budget
        st.markdown("#### 📋 이번 주 대표 할 일 보드 (업무 카드 선택)")
        auto_next = (
            f"자동화 Lv.{tb.automation_level + 1}까지 {max(0.0, tb.next_automation_threshold - tb.automation_hours_cum):.0f}h"
            if tb.next_automation_threshold is not None
            else "자동화 최고 레벨"
        )
        staff_bonus_parts: list[str] = []
        if vm.staff_bonus_cs > 0:
            staff_bonus_parts.append(f"지수 CS +{vm.staff_bonus_cs:.0f}h")
        if vm.staff_bonus_qa > 0:
            staff_bonus_parts.append(f"철수 QA +{vm.staff_bonus_qa:.0f}h")
        if vm.staff_bonus_mkt > 0:
            staff_bonus_parts.append(f"유진 마케팅 +{vm.staff_bonus_mkt:.0f}h/B2B +{vm.staff_bonus_b2b:.0f}h")
        staff_bonus_html = (
            f"<div class='wr-lock-row' style='color:#6EE7B7;'><span>👥 팀원 자동 지원</span><span class='wr-mono'>{' · '.join(staff_bonus_parts)}</span></div>"
            if staff_bonus_parts
            else ""
        )
        st.markdown(
            f"""
            <div class="wr-lock-box">
              <div class="wr-lock-row"><span>총 가용 시간</span><span class="wr-mono"><b>{tb.hours_total:.1f}h</b></span></div>
              <div class="wr-lock-row"><span>🔒 고정 운영 (자동화 Lv.{tb.automation_level} · {tb.automation_saving_rate*100:.0f}% 절감)</span><span class="wr-mono">-{tb.forced_ops_hours:.1f}h</span></div>
              <div class="wr-lock-row"><span>🔒 CS 백로그({vm.cs_backlog}건) 강제 차감</span><span class="wr-mono">-{tb.forced_cs_locked}h (필요 {tb.forced_cs_hours:.1f}h)</span></div>
              {staff_bonus_html}
              <div class="wr-lock-row" style="border-top:1px solid #24324D; margin-top:4px; padding-top:4px; color:#38BDF8;">
                <span><b>이번 주 업무 카드 배분 가능 시간</b></span><span class="wr-mono"><b>{tb.free_hours}h</b></span>
              </div>
            </div>
            """,
            unsafe_allow_html=True,
        )

        # 주차 첫 진입 시 상황에 맞는 추천 업무 카드 자동 세팅
        task_init_key = f"task_init_{wk_prefix}"
        rec_ids = recommended_default_tasks(
            free_hours=tb.free_hours,
            uninspected_qty=vm.inventory_uninspected,
            cs_backlog=vm.cs_backlog,
            automation_level=tb.automation_level,
        )
        if task_init_key not in st.session_state:
            _apply_task_deck_preset(wk_prefix, rec_ids)
            st.session_state[task_init_key] = True

        tb1, tb2 = st.columns(2)
        with tb1:
            st.button(
                "✨ 상황별 추천 스케줄",
                width="stretch",
                key=f"preset_rec_{wk_prefix}",
                on_click=_apply_task_deck_preset,
                args=(wk_prefix, rec_ids),
            )
        with tb2:
            st.button(
                "🧹 업무 전부 해제",
                width="stretch",
                key=f"preset_clear_{wk_prefix}",
                on_click=_apply_task_deck_preset,
                args=(wk_prefix, []),
            )

        # 현재 선택된 카드 합산 시간 계산 (초과 방지용)
        currently_checked = [
            c.id for c in TASK_DECK if st.session_state.get(f"task_{wk_prefix}_{c.id}", False)
        ]
        used_by_cards = sum(TASK_BY_ID[cid].hours for cid in currently_checked)
        rem_for_cards = max(0, tb.free_hours - used_by_cards)

        # 부서별로 세부 업무 카드 표시
        dept_order = ("품질·생산실", "CS·고객실", "마케팅 스튜디오", "B2B 영업실", "자동화·경영실")
        selected_task_ids: list[str] = []
        for dept_name in dept_order:
            dept_cards = [c for c in TASK_DECK if c.dept == dept_name]
            st.caption(f"**{dept_name}**")
            dcols = st.columns(2)
            for idx, card in enumerate(dept_cards):
                tkey = f"task_{wk_prefix}_{card.id}"
                is_checked = bool(st.session_state.get(tkey, False))
                too_heavy = (not is_checked) and (card.hours > rem_for_cards)
                with dcols[idx % 2]:
                    checked = st.checkbox(
                        f"{card.icon} {card.title} ({card.hours}h)",
                        key=tkey,
                        disabled=too_heavy,
                        help=card.subtitle,
                    )
                    if checked:
                        selected_task_ids.append(card.id)

        allocated_map = aggregate_tasks_to_hours(selected_task_ids)

        # 고급 사용자용 직접 슬라이더 미세 조정 옵션
        manual_key = f"manual_time_{wk_prefix}"
        with st.expander("🎛️ 고급 · 시간 직접 미세 조정 (슬라이더)", expanded=False):
            use_manual = st.toggle("업무 카드 대신 슬라이더 직접 배분 사용", value=False, key=manual_key)
            if use_manual:
                slider_keys = [f"t_{wk_prefix}_{tkey}" for tkey, _ in _TIME_TASKS]
                if slider_keys[0] not in st.session_state:
                    _apply_time_preset(
                        slider_keys,
                        [
                            allocated_map["qa"],
                            allocated_map["cs_extra"],
                            allocated_map["marketing"],
                            allocated_map["b2b"],
                            allocated_map["automation"],
                        ],
                        tb.free_hours,
                    )
                manual_map: dict[str, int] = {}
                for (tkey, tlabel), skey in zip(_TIME_TASKS, slider_keys):
                    if tb.free_hours <= 0:
                        st.number_input(tlabel, min_value=0, max_value=0, value=0, disabled=True, key=f"{skey}_ro")
                        manual_map[tkey] = 0
                    else:
                        if int(st.session_state.get(skey, 0)) > tb.free_hours:
                            st.session_state[skey] = tb.free_hours
                        manual_map[tkey] = int(
                            st.slider(
                                tlabel,
                                min_value=0,
                                max_value=tb.free_hours,
                                step=1,
                                key=skey,
                                on_change=_clamp_time_slider,
                                args=(skey, slider_keys, tb.free_hours),
                            )
                        )
                allocated_map = manual_map

        used_free = sum(allocated_map.values())
        rem_free = max(0, tb.free_hours - used_free)
        st.progress(
            min(1.0, used_free / tb.free_hours) if tb.free_hours > 0 else 1.0,
            text=f"업무 배분 {used_free}h / {tb.free_hours}h (잔여 {rem_free}h · {auto_next})",
        )

        # 👥 팀원 채용·관리 데스크 (HR)
        hire_list: list[str] = []
        fire_list: list[str] = []
        if vm.staff_roles:
            st.markdown(f"#### 👥 팀원 채용 · 인사 관리 (현재 주급 합계 {fmt_krw(vm.weekly_payroll_total)})")
            role_icons = {"cs_parttime": "🎧", "qa_inspector": "🔍", "marketer": "🎬"}
            for role in vm.staff_roles:
                ricon = role_icons.get(role.role_id, "👤")
                h_key = f"hr_{wk_prefix}_{role.role_id}"
                if h_key not in st.session_state:
                    st.session_state[h_key] = role.is_hired
                st_cls = "wr-staff-card wr-staff-hired" if role.is_hired else "wr-staff-card"
                badge = "재직 중" if role.is_hired else f"채용비 {role.hire_fee_net // 10000:,}만"
                st.markdown(
                    f"""
                    <div class="{st_cls}">
                      <b>{ricon} {html.escape(role.name)} · {html.escape(role.role_title)}</b>
                      <span class="wr-tag {'wr-tag-ok' if role.is_hired else ''}" style="float:right;">{badge}</span><br/>
                      <span style="color:#94A3B8;">주급 {role.weekly_salary_net:,}원 · 자동 지원: <b style="color:#6EE7B7;">{html.escape(role.bonus_summary)}</b></span>
                    </div>
                    """,
                    unsafe_allow_html=True,
                )
                want_hired = st.checkbox(
                    f"{role.name} ({'재직 유지 — 해제 시 계약 종료' if role.is_hired else '이번 주 채용하기'})",
                    key=h_key,
                )
                if want_hired and not role.is_hired:
                    hire_list.append(role.role_id)
                elif not want_hired and role.is_hired:
                    fire_list.append(role.role_id)

        horizon_weeks = int(st.session_state.get("forecast_horizon_weeks", 8))
        eval_res: DraftActionEvaluation = controller.evaluate_draft_action(
            run_id=vm.run_id,
            price=int(price_val),
            po_qty=int(po_qty),
            ad_budget=int(ad_val),
            qa_hours=allocated_map["qa"],
            cs_extra_hours=allocated_map["cs_extra"],
            marketing_hours=allocated_map["marketing"],
            b2b_hours=allocated_map["b2b"],
            automation_hours=allocated_map["automation"],
            decision_choices=selected_decisions,
            forecast_horizon=horizon_weeks,
            supplier_id=selected_sup_id,
            factoring_amount=factoring_val,
            promo_discount_pct=promo_pct,
            hire_staff=tuple(hire_list),
            fire_staff=tuple(fire_list),
        )

        if eval_res.po_estimate is not None:
            pe = eval_res.po_estimate
            st.info(
                f"📦 **발주 요약 · {pe.supplier_name} ({pe.qty:,}개 · 단가 {pe.unit_cost_net:,}원)**\n\n"
                f"- 즉시 선금 50% (W{vm.next_week:02d}): **{fmt_krw(pe.deposit_amount)}**\n"
                f"- 입고 잔금 50% (W{pe.arrival_week:02d}): **{fmt_krw(pe.balance_amount)}**\n"
                f"- 총 발주액 (VAT 포함): {fmt_krw(pe.total_net + pe.total_vat)}"
            )

        # 실시간 CFO 참모 예측 HUD
        if eval_res.impact is not None:
            imp = eval_res.impact
            wos_str = (
                f"{imp.inventory_weeks_of_supply:.1f}주치"
                if imp.inventory_weeks_of_supply is not None
                else ("재고 0개" if imp.stock_after_arrival == 0 else "수요 없음")
            )
            roas_str = f"ROAS {imp.expected_roas:.2f}x" if imp.expected_roas is not None else "광고 미집행"
            qa_str = f"{imp.qa_expected_inspected:,}/{imp.uninspected_after_arrival:,}개"
            lost_badge = f" · 품절 -{imp.expected_b2c_lost:,}" if imp.expected_b2c_lost > 0 else ""
            tips_html = "".join(f"<div class='wr-cfo-tip'>💡 {html.escape(tip)}</div>" for tip in eval_res.cfo_advice)
            st.markdown(
                f"""
                <div class="wr-cfo-box">
                  <div class="wr-cfo-title">🎯 CFO 실시간 예측 참모 (W{vm.next_week:02d} 기대값 · 노이즈 제외)</div>
                  <div class="wr-cfo-grid">
                    <div class="wr-cfo-cell">
                      <div class="wr-cfo-label">예상 판매 (실효가 {imp.effective_b2c_price:,}원)</div>
                      <div class="wr-cfo-val">B2C {imp.expected_b2c_sold:,} · B2B {imp.expected_b2b_shipped:,}</div>
                      <div class="wr-cfo-sub">예상 수요 {imp.expected_b2c_demand:,}개{lost_badge}</div>
                    </div>
                    <div class="wr-cfo-cell">
                      <div class="wr-cfo-label">재고 소진 주수 (입고 후 {imp.stock_after_arrival:,}개)</div>
                      <div class="wr-cfo-val">{wos_str}</div>
                      <div class="wr-cfo-sub">대당 공헌이익 {imp.unit_contribution_margin:,}원</div>
                    </div>
                    <div class="wr-cfo-cell">
                      <div class="wr-cfo-label">QA 검수 / 광고 효과</div>
                      <div class="wr-cfo-val">QA {qa_str}</div>
                      <div class="wr-cfo-sub">광고 +{imp.expected_ad_units:.0f}개 · {roas_str}</div>
                    </div>
                    <div class="wr-cfo-cell">
                      <div class="wr-cfo-label">당주 예상 순매출 / 영업이익</div>
                      <div class="wr-cfo-val">{fmt_krw_compact(imp.expected_revenue_net)} / {fmt_krw_compact(imp.expected_operating_profit_week, signed=True)}</div>
                      <div class="wr-cfo-sub">빠른정산 순유입 {fmt_krw_compact(imp.factoring_net_in, signed=True)}</div>
                    </div>
                  </div>
                  {tips_html}
                </div>
                """,
                unsafe_allow_html=True,
            )

        sim_min = min((b for _, b in eval_res.simulated_forecast), default=eval_res.projected_cash_end_next_week)
        cliff_note = (
            f"<div class='wr-lock-row' style='color:#FCA5A5;'><span>🚨 향후 {horizon_weeks}주 최저 예상 잔고 (파산선 {fmt_krw_compact(vm.bankruptcy_threshold)})</span><span class='wr-mono'><b>{fmt_krw(sim_min)}</b></span></div>"
            if sim_min < vm.bankruptcy_threshold
            else ""
        )
        fac_row = (
            f"<div class='wr-lock-row' style='color:#6EE7B7;'><span>빠른정산 조기 현금화 (수수료 차감 후)</span><span class='wr-mono'>{fmt_krw(eval_res.impact.factoring_net_in, signed=True)}</span></div>"
            if (eval_res.impact is not None and eval_res.impact.factoring_net_in > 0)
            else ""
        )
        st.markdown(
            f"""
            <div class="wr-lock-box">
              <div class="wr-lock-row"><span>강제 출금 후 현금</span><span class="wr-mono">{fmt_krw(vm.preview.cash_after_mandatory)}</span></div>
              {fac_row}
              <div class="wr-lock-row"><span>이벤트 현금 영향</span><span class="wr-mono">{fmt_krw(eval_res.decision_cash_delta, signed=True)}</span></div>
              <div class="wr-lock-row"><span>자발적 지출 (선금+광고)</span><span class="wr-mono">{fmt_krw(-eval_res.voluntary_outflow_total, signed=True)}</span></div>
              <div class="wr-lock-row" style="border-top:1px solid #24324D; margin-top:4px; padding-top:4px; color:#F8FAFC;">
                <span><b>W{vm.next_week:02d} 직후 예상 현금</b></span>
                <span class="wr-mono"><b>{fmt_krw(eval_res.projected_cash_end_next_week)}</b></span>
              </div>
              {cliff_note}
            </div>
            """,
            unsafe_allow_html=True,
        )

        for err in eval_res.errors:
            st.error(f"[{err.code}] {err.message}")
        for warn in eval_res.warnings:
            st.warning(f"[{warn.code}] {warn.message}")

        will_bankrupt_even_with_fac = (
            eval_res.impact is not None
            and eval_res.impact.cash_after_mandatory_with_factoring < vm.bankruptcy_threshold
        )
        submit_label = (
            f"💥 W{vm.next_week:02d} 실행 (파산 예정 확인)"
            if will_bankrupt_even_with_fac
            else f"▶ W{vm.next_week:02d} 이번 주 실행 (Next Week)"
        )
        if st.button(
            submit_label,
            type="primary",
            disabled=not eval_res.can_submit,
            width="stretch",
            key=f"submit_turn_{wk_prefix}",
        ):
            try:
                res, narratives = controller.submit_turn(vm.run_id, eval_res.action)
                st.session_state["last_turn_narratives"] = narratives
                st.toast(f"W{res.report.week:02d} 경영 완료 ({status_korean(res.report.status)}).")
                st.rerun()
            except ActionValidationError as exc:
                for issue in exc.issues:
                    st.error(f"[{issue.code}] {issue.message}")

    with left_col:
        hcol1, hcol2 = st.columns([2.6, 1.2])
        with hcol1:
            st.markdown('<div class="wr-section-title">📉 현금흐름 절벽 예측</div>', unsafe_allow_html=True)
        with hcol2:
            horizon_choice = st.selectbox(
                "예측 기간",
                options=[4, 6, 8],
                index=2,
                format_func=lambda n: f"향후 {n}주",
                key="forecast_horizon_weeks",
                label_visibility="collapsed",
            )

        fc_rows = (
            vm.forecast_rows
            if horizon_choice == len(vm.forecast_rows)
            else tuple(controller.build_cockpit_vm(vm.run_id, forecast_horizon=horizon_choice).forecast_rows)
        )
        threshold = vm.config.scenario.bankruptcy.threshold
        base_cliff_weeks = [r.week for r in fc_rows if r.ending_cash < threshold]
        sim_cliff_weeks = [w for w, b in eval_res.simulated_forecast if b < threshold]

        if base_cliff_weeks or sim_cliff_weeks:
            cliff_w = base_cliff_weeks[0] if base_cliff_weeks else sim_cliff_weeks[0]
            min_sim = min(
                [r.ending_cash for r in fc_rows] + [b for _, b in eval_res.simulated_forecast]
            )
            title_txt = (
                "🚨 흑자 도산 위험 경고"
                if (vm.operating_profit_cum > 0 or vm.receivables > 0)
                else "🚨 현금 절벽 파산 위험 경고"
            )
            src_txt = "확정 스케줄 기준" if base_cliff_weeks else "초안 발주·지출 반영 시"
            th_label = fmt_krw_compact(threshold) if threshold < 0 else "0원"
            st.markdown(
                f"""
                <div class="wr-alert-cliff">
                  <strong>{title_txt} ({src_txt} · W{cliff_w:02d} 파산선 {th_label} 하회 예상)</strong><br/>
                  최저 예상 잔고 <b>{fmt_krw(min_sim)}</b> | 미수금 <b>{fmt_krw(vm.receivables)}</b> | 누적 영업이익 <b>{fmt_krw(vm.operating_profit_cum, signed=True)}</b>
                </div>
                """,
                unsafe_allow_html=True,
            )

        for wmsg in vm.preview.warnings:
            st.warning(wmsg)

        fig_cliff = build_cash_cliff_chart(
            forecast_rows=fc_rows,
            simulated_forecast=eval_res.simulated_forecast,
            bankruptcy_threshold=threshold,
        )
        st.plotly_chart(fig_cliff, width="stretch", config=PLOTLY_MOBILE_CONFIG)

        with st.expander("📋 주차별 확정 현금흐름 상세 표", expanded=False):
            fc_df = pd.DataFrame(
                [
                    {
                        "주차": f"W{r.week:02d}",
                        "예정 유입": r.inflows,
                        "발주 잔금": -r.po_balance_out,
                        "고정비·기타": -(r.fixed_out + r.other_sched_out),
                        "반기 부가세": -r.vat_out,
                        "예상 잔고": r.ending_cash,
                        "상태": "🚨 절벽" if r.is_cliff else "정상",
                    }
                    for r in fc_rows
                ]
            )
            st.dataframe(fc_df, width="stretch", hide_index=True)

        if vm.open_pos:
            st.markdown('<div class="wr-section-title">🚢 입고 대기 발주 (Open PO)</div>', unsafe_allow_html=True)
            po_df = pd.DataFrame(
                [
                    {
                        "PO ID": p.po_id,
                        "수량": f"{p.qty:,}개",
                        "입고 예정": f"W{p.arrival_week:02d}" + (f" (+{p.delay_weeks}주)" if p.delay_weeks > 0 else ""),
                        "강제 잔금": fmt_krw(p.balance_amount),
                    }
                    for p in vm.open_pos
                ]
            )
            st.dataframe(po_df, width="stretch", hide_index=True)

        if vm.last_report is not None:
            rep = vm.last_report
            st.markdown(f'<div class="wr-section-title">📰 직전 주차(W{int(rep["week"]):02d}) 브리핑</div>', unsafe_allow_html=True)
            sales = rep.get("sales") or {}
            m1, m2 = st.columns(2)
            m1.metric("주간 영업이익", fmt_krw_compact(rep.get("operating_profit_week", 0), signed=True))
            m2.metric(
                "B2C 판매 / 품절",
                f"{sales.get('b2c_sold', 0):,}개",
                f"품절 {sales.get('b2c_lost', 0):,}개" if sales.get("b2c_lost", 0) > 0 else "품절 없음",
                delta_color="inverse" if sales.get("b2c_lost", 0) > 0 else "off",
            )
            m3, m4 = st.columns(2)
            m3.metric("B2B 출고", f"{sales.get('b2b_shipped', 0):,}개")
            m4.metric(
                "광고비 / 낭비",
                fmt_krw_compact(rep.get("ad_spend_actual", 0)),
                f"낭비 {fmt_krw_compact(rep.get('ad_wasted', 0))}" if rep.get("ad_wasted", 0) > 0 else "낭비 없음",
            )

            for rwarn in rep.get("warnings", []):
                st.caption(f"⚠️ {rwarn}")

            narratives = st.session_state.get("last_turn_narratives") or []
            for nar in narratives:
                if nar.get("kind") == "market_news":
                    st.info(f"🗞️ **{nar.get('headline', '')}** — {nar.get('body', '')}")
                elif nar.get("kind") == "reviews" and nar.get("items"):
                    with st.expander("💬 최근 고객 리뷰", expanded=False):
                        for rv in nar["items"]:
                            st.markdown(f"- **{'★' * int(rv['stars'])} {rv['title']}** — {rv['body']}")


def render_analytics_tab(analytics: AnalyticsVM) -> None:
    """분석 탭(영업이익 vs 현금 괴리 차트, 자산 구성 추이, 손익계산서, 운영 로그, B2B/원장)을 렌더링한다."""
    st.markdown('<div class="wr-section-title">📈 재무 괴리 및 자산 구성 추이</div>', unsafe_allow_html=True)
    ch1, ch2 = st.columns(2, gap="medium")
    with ch1:
        st.plotly_chart(build_profit_vs_cash_chart(analytics.timeseries_rows), width="stretch", config=PLOTLY_MOBILE_CONFIG)
    with ch2:
        st.plotly_chart(build_asset_composition_chart(analytics.timeseries_rows), width="stretch", config=PLOTLY_MOBILE_CONFIG)

    st.markdown('<div class="wr-section-title">📑 누적 손익계산서 (D1 · VAT 제외)</div>', unsafe_allow_html=True)
    pnl_df = pd.DataFrame(
        [{"손익 항목": k, "금액": fmt_krw(v, signed=True)} for k, v in analytics.pnl_summary.items()]
    )
    pcol1, pcol2 = st.columns([1.1, 1.3], gap="medium")
    with pcol1:
        st.dataframe(pnl_df, width="stretch", hide_index=True)
    with pcol2:
        st.markdown("**🤝 B2B 계약 현황**")
        if analytics.b2b_contract_rows:
            st.dataframe(pd.DataFrame(analytics.b2b_contract_rows), width="stretch", hide_index=True)
        else:
            st.caption("아직 성사된 B2B 계약이 없습니다.")

    st.markdown('<div class="wr-section-title">🧾 주차별 의사결정 · 이벤트 · 단위 경제성 로그</div>', unsafe_allow_html=True)
    if analytics.weekly_log_rows:
        st.dataframe(pd.DataFrame(analytics.weekly_log_rows), width="stretch", hide_index=True)
    else:
        st.caption("1주차를 실행하면 주차별 로그가 누적됩니다.")

    e1, e2 = st.columns(2)
    with e1:
        with st.expander(f"💳 전체 현금 원장 ({len(analytics.ledger_rows)}건)", expanded=False):
            if analytics.ledger_rows:
                st.dataframe(pd.DataFrame(analytics.ledger_rows), width="stretch", hide_index=True)
            else:
                st.caption("기록된 현금 분개가 없습니다.")
    with e2:
        with st.expander(f"⚡ 전체 이벤트 이력 ({len(analytics.event_rows)}건)", expanded=False):
            if analytics.event_rows:
                st.dataframe(pd.DataFrame(analytics.event_rows), width="stretch", hide_index=True)
            else:
                st.caption("발동된 이벤트가 없습니다.")


def _render_benchmark_table(comp: BenchmarkComparisonVM) -> None:
    """사용자 성적과 BalancedBot 동일 시드 성적 맞대결 비교표를 렌더링한다."""
    if "CEO 승리" in comp.verdict:
        st.success(f"🏆 {comp.verdict}")
    elif "BalancedBot 우세" in comp.verdict:
        st.warning(f"🤖 {comp.verdict}")
    else:
        st.info(f"🤝 {comp.verdict}")

    rows = [
        {
            "비교 지표": "생존 여부",
            comp.user_label: f"{status_korean(comp.user_status)} (W{comp.user_final_week:02d})",
            comp.bot_label: f"{status_korean(comp.bot_status)} (W{comp.bot_final_week:02d})",
            "격차": f"{comp.user_final_week - comp.bot_final_week:+d}주",
        },
        {
            "비교 지표": "최종 순자산",
            comp.user_label: fmt_krw(comp.user_net_worth),
            comp.bot_label: fmt_krw(comp.bot_net_worth),
            "격차": fmt_krw(comp.user_net_worth - comp.bot_net_worth, signed=True),
        },
        {
            "비교 지표": "기말 현금",
            comp.user_label: fmt_krw(comp.user_cash_end),
            comp.bot_label: fmt_krw(comp.bot_cash_end),
            "격차": fmt_krw(comp.user_cash_end - comp.bot_cash_end, signed=True),
        },
        {
            "비교 지표": "누적 영업이익",
            comp.user_label: fmt_krw(comp.user_operating_profit, signed=True),
            comp.bot_label: fmt_krw(comp.bot_operating_profit, signed=True),
            "격차": fmt_krw(comp.user_operating_profit - comp.bot_operating_profit, signed=True),
        },
        {
            "비교 지표": "최저 / 종료 평점",
            comp.user_label: f"{comp.user_min_rating:.2f} / {comp.user_final_rating:.2f}",
            comp.bot_label: f"{comp.bot_min_rating:.2f} / {comp.bot_final_rating:.2f}",
            "격차": f"{comp.user_min_rating - comp.bot_min_rating:+.2f}",
        },
        {
            "비교 지표": "총 판매량",
            comp.user_label: f"{comp.user_sold_total:,}개",
            comp.bot_label: f"{comp.bot_sold_total:,}개",
            "격차": f"{comp.user_sold_total - comp.bot_sold_total:+,}개",
        },
        {
            "비교 지표": "흑자 도산",
            comp.user_label: "흑자 도산" if comp.user_profitable_bankruptcy else "해당 없음",
            comp.bot_label: "흑자 도산" if comp.bot_profitable_bankruptcy else "해당 없음",
            "격차": "-",
        },
    ]
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)


def render_postmortem_section(controller: WebDashboardController, pm: PostmortemVM) -> None:
    """게임 종료 사후 분석(Postmortem), 파산 3주 전 원클릭 되감기, BalancedBot 맞대결을 렌더링한다."""
    rep = pm.report
    is_bankrupt = rep.status == RunStatus.BANKRUPT.value
    is_completed = rep.status == RunStatus.COMPLETED.value

    if is_completed:
        st.success(
            f"🏆 **52주 완주 성공!** '{pm.company_name}' 최종 순자산 **{fmt_krw(rep.net_worth_end)}** "
            f"(초기자본 대비 {fmt_krw(rep.net_worth_end - rep.initial_cash, signed=True)})"
        )
    elif is_bankrupt:
        kind_label = "💥 흑자 도산 (Profitable Bankruptcy)" if rep.is_profitable_bankruptcy else "💥 적자 파산"
        bs = rep.bankruptcy_summary or {}
        st.error(
            f"**{kind_label} — W{rep.final_week:02d} 자금 경색 파산**\n\n"
            f"- 파산 지점: `{bs.get('phase', '-')}` / 결정타: `{bs.get('cause', '-')}`\n"
            f"- 부족 현금액: **{fmt_krw(pm.cash_shortfall)}** (잔고 {fmt_krw(rep.cash_end)})\n"
            f"- 당시 누적 영업이익: **{fmt_krw(rep.operating_profit_cum, signed=True)}** | 미수금: **{fmt_krw(rep.receivables_end)}** | 재고: **{fmt_krw(rep.inventory_value_end)}**"
        )
        if pm.can_rewind_3w:
            if st.button(
                f"⏪ 파산 3주 전(W{pm.rewind_3w_target:02d})으로 원클릭 되감기",
                type="primary",
                width="stretch",
                key=f"rewind_3w_{pm.run_id}",
            ):
                branched = controller.rewind_run(pm.run_id, pm.rewind_3w_target)
                st.session_state["active_run_id"] = branched.run_id
                st.session_state["last_turn_narratives"] = []
                st.toast(f"W{pm.rewind_3w_target:02d} 시점으로 분기 되감기를 완료했습니다.")
                st.rerun()
    else:
        st.info(f"현재 W{rep.final_week:02d} 진행 중 중간 진단입니다.")

    st.markdown(
        f"""
        <div class="wr-kpi-grid">
          <div class="wr-kpi-card wr-kpi-ok wr-kpi-span-mobile">
            <div class="wr-kpi-label">최종 순자산</div>
            <div class="wr-kpi-value">{fmt_krw(rep.net_worth_end)}</div>
            <div class="wr-kpi-sub">초기자본 대비 {fmt_krw(rep.net_worth_end - rep.initial_cash, signed=True)}</div>
          </div>
          <div class="wr-kpi-card wr-kpi-ok">
            <div class="wr-kpi-label">기말 현금</div>
            <div class="wr-kpi-value">{fmt_krw_compact(rep.cash_end)}</div>
            <div class="wr-kpi-sub">미수금 {fmt_krw_compact(rep.receivables_end)}</div>
          </div>
          <div class="wr-kpi-card wr-kpi-ok">
            <div class="wr-kpi-label">누적 영업이익</div>
            <div class="wr-kpi-value">{fmt_krw_compact(rep.operating_profit_cum, signed=True)}</div>
            <div class="wr-kpi-sub">VAT 제외 순액</div>
          </div>
          <div class="wr-kpi-card wr-kpi-ok">
            <div class="wr-kpi-label">흑자 도산 갭</div>
            <div class="wr-kpi-value">{fmt_krw_compact(rep.profitable_bankruptcy_gap, signed=True)}</div>
            <div class="wr-kpi-sub">영업이익 − 현금증감</div>
          </div>
          <div class="wr-kpi-card wr-kpi-ok">
            <div class="wr-kpi-label">최저 / 종료 평점</div>
            <div class="wr-kpi-value">{pm.min_rating:.2f} / {pm.final_rating:.2f}</div>
            <div class="wr-kpi-sub">판매 {pm.sold_b2c_total + pm.sold_b2b_total:,}개</div>
          </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    st.markdown('<div class="wr-section-title">🔬 현금전환주기(CCC) 및 최근 6주 주요 출금</div>', unsafe_allow_html=True)
    d1, d2 = st.columns(2)
    with d1:
        ccc = rep.ccc_metrics
        ccc_rows = [
            {"지표": "재고회전기간 (DIO)", "값": f"{ccc['dio_weeks']:.2f}주" if ccc.get("dio_weeks") is not None else "-"},
            {"지표": "매출채권회수기간 (DSO)", "값": f"{ccc['dso_weeks']:.2f}주" if ccc.get("dso_weeks") is not None else "-"},
            {"지표": "매입채무지급기간 (DPO)", "값": f"{ccc['dpo_weeks']:.2f}주" if ccc.get("dpo_weeks") is not None else "-"},
            {"지표": "현금전환주기 (CCC)", "값": f"{ccc['ccc_weeks']:.2f}주" if ccc.get("ccc_weeks") is not None else "-"},
            {"지표": "품절 손실 / 광고 낭비", "값": f"{rep.total_lost_sales:,}개 / {fmt_krw(rep.total_ad_wasted)}"},
            {"지표": "반품·불량 / 실질 MER", "값": f"{fmt_krw(pm.returns_and_defect_loss)} / " + (f"{pm.blended_mer:.2f}x" if pm.blended_mer else "-")},
        ]
        st.dataframe(pd.DataFrame(ccc_rows), width="stretch", hide_index=True)
    with d2:
        if rep.top_outflows_recent_6w:
            out_df = pd.DataFrame(
                [{"최근 6주 출금 항목": k, "출금 합계": fmt_krw(v)} for k, v in rep.top_outflows_recent_6w]
            )
            st.dataframe(out_df, width="stretch", hide_index=True)
        else:
            st.caption("최근 6주 출금 내역이 없습니다.")

    st.markdown(f'<div class="wr-section-title">🤖 BalancedBot 동일 시드 맞대결 (Seed #{pm.seed})</div>', unsafe_allow_html=True)
    cache: dict[str, BenchmarkComparisonVM] = st.session_state.setdefault("benchmark_cache", {})
    cache_key = f"{pm.run_id}_w{rep.final_week}"

    if st.button(
        f"⚔️ 동일 시드(Seed #{pm.seed})로 BalancedBot과 1판 맞대결",
        type="primary" if (is_bankrupt or is_completed) else "secondary",
        width="stretch",
        key=f"run_bot_bench_{cache_key}",
    ):
        with st.spinner("동일 시드·동일 설정으로 BalancedBot 52주 실행 중..."):
            cache[cache_key] = controller.run_balanced_bot_benchmark(pm.run_id)

    if cache_key in cache:
        _render_benchmark_table(cache[cache_key])
    else:
        st.caption("버튼을 누르면 방금 플레이한 것과 완전히 같은 Seed로 BalancedBot을 즉시 1판 돌려 성적을 비교합니다.")

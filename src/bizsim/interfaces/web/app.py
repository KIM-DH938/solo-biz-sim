# 가상 1인 소기업 경영 시뮬레이터 Streamlit CEO War Room 진입점 모듈
from __future__ import annotations

import os
import sys
from pathlib import Path

# PYTHONPATH 미설정 환경에서도 `streamlit run` 단독 실행 지원
_SRC_DIR = str(Path(__file__).resolve().parents[3])
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

import streamlit as st

from bizsim.core.state.company import RunStatus
from bizsim.interfaces.web.components import (
    render_analytics_tab,
    render_cockpit_tab,
    render_header,
    render_mobile_quick_menu,
    render_postmortem_section,
    render_sidebar,
    render_welcome_screen,
)
from bizsim.interfaces.web.controller import WebDashboardController, default_web_db_path
from bizsim.interfaces.web.styles import WAR_ROOM_CSS


def _get_controller() -> WebDashboardController:
    db_override = os.environ.get("BIZSIM_WEB_DB")
    db_path = Path(db_override) if db_override else default_web_db_path()
    return WebDashboardController(db_path=db_path)


def main() -> None:
    """Streamlit CEO War Room 대시보드를 렌더링한다."""
    st.set_page_config(
        page_title="1인 소기업 CEO 관제실",
        page_icon="🏢",
        layout="wide",
        initial_sidebar_state="auto",
    )
    st.markdown(WAR_ROOM_CSS, unsafe_allow_html=True)
    st.link_button(
        "🎮 새 풀스크린 모바일 도트 RPG 버전 바로 열기 (사장님 키우기 RPG)",
        "https://kim-dh938.github.io/solo-biz-sim/",
        type="primary",
        use_container_width=True,
    )

    controller = _get_controller()
    active_run_id = render_sidebar(controller)

    if active_run_id is None:
        render_welcome_screen(controller)
        return

    horizon = int(st.session_state.get("forecast_horizon_weeks", 8))
    vm = controller.build_cockpit_vm(active_run_id, forecast_horizon=horizon)
    render_header(vm)
    render_mobile_quick_menu(controller, vm)

    if vm.state.status in (RunStatus.BANKRUPT, RunStatus.COMPLETED):
        tab_pm, tab_analytics, tab_snap = st.tabs(
            [
                "🏁 최종 분석 & AI 맞대결",
                "📊 재무 & 운영 로그",
                "🔎 최종 스냅샷",
            ]
        )
        with tab_pm:
            pm = controller.build_postmortem_vm(active_run_id)
            render_postmortem_section(controller, pm)
        with tab_analytics:
            analytics = controller.build_analytics_vm(active_run_id)
            render_analytics_tab(analytics)
        with tab_snap:
            render_cockpit_tab(controller, vm)
    else:
        tab_cockpit, tab_analytics, tab_pm = st.tabs(
            [
                "🎯 주간 관제실",
                "📊 재무 & 로그",
                "🏁 진단 & AI 비교",
            ]
        )
        with tab_cockpit:
            render_cockpit_tab(controller, vm)
        with tab_analytics:
            analytics = controller.build_analytics_vm(active_run_id)
            render_analytics_tab(analytics)
        with tab_pm:
            pm = controller.build_postmortem_vm(active_run_id)
            render_postmortem_section(controller, pm)


if __name__ == "__main__":
    main()

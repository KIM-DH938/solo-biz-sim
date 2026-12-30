# CEO War Room 대시보드용 Plotly 인터랙티브 재무·현금흐름 차트 빌더 모듈(모바일 터치 스크롤 최적화)
from __future__ import annotations

from typing import Any, Sequence

import plotly.graph_objects as go

from bizsim.interfaces.web.controller import ForecastWeekRow

_DARK_BG = "#0F172A"
_PAPER_BG = "#111A2E"
_GRID_COLOR = "rgba(148, 163, 184, 0.14)"
_TEXT_COLOR = "#E2E8F0"
_MUTED_TEXT = "#94A3B8"

# 모바일 터치 시 차트 줌 갇힘을 방지하고 반응형 렌더링을 보장하는 Plotly 설정
PLOTLY_MOBILE_CONFIG: dict[str, Any] = {
    "displayModeBar": False,
    "scrollZoom": False,
    "responsive": True,
}


def _apply_war_room_layout(fig: go.Figure, title: str, height: int = 345) -> go.Figure:
    fig.update_layout(
        title=dict(text=title, font=dict(size=13, color=_TEXT_COLOR), x=0.01, xanchor="left"),
        height=height,
        dragmode=False,
        paper_bgcolor=_PAPER_BG,
        plot_bgcolor=_DARK_BG,
        font=dict(color=_TEXT_COLOR, family="Inter, Malgun Gothic, sans-serif", size=11),
        margin=dict(l=8, r=8, t=38, b=58),
        legend=dict(
            orientation="h",
            yanchor="top",
            y=-0.16,
            xanchor="center",
            x=0.5,
            bgcolor="rgba(0,0,0,0)",
            font=dict(size=10, color=_MUTED_TEXT),
        ),
        hovermode="x unified",
        xaxis=dict(
            gridcolor=_GRID_COLOR,
            zeroline=False,
            tickfont=dict(color=_MUTED_TEXT, size=10),
            fixedrange=True,
        ),
        yaxis=dict(
            gridcolor=_GRID_COLOR,
            zeroline=True,
            zerolinecolor="rgba(239, 68, 68, 0.55)",
            zerolinewidth=1.5,
            tickformat=",.0s",
            ticksuffix="원",
            tickfont=dict(color=_MUTED_TEXT, size=10),
            fixedrange=True,
        ),
    )
    return fig


def build_cash_cliff_chart(
    forecast_rows: Sequence[ForecastWeekRow],
    simulated_forecast: Sequence[tuple[int, int]] | None = None,
    bankruptcy_threshold: int = 0,
) -> go.Figure:
    """향후 4~8주 예정 유입 vs 강제 유출 막대와 예상 현금 잔고 꺾은선 복합 차트를 생성한다."""
    fig = go.Figure()
    if not forecast_rows:
        fig.add_annotation(
            text="남은 예측 주차가 없습니다.",
            xref="paper",
            yref="paper",
            x=0.5,
            y=0.5,
            showarrow=False,
            font=dict(color=_MUTED_TEXT, size=13),
        )
        return _apply_war_room_layout(fig, "향후 현금흐름 절벽 예측", height=330)

    weeks = [f"W{r.week:02d}" for r in forecast_rows]
    inflows = [r.inflows for r in forecast_rows]
    po_out = [-r.po_balance_out for r in forecast_rows]
    fixed_out = [-(r.fixed_out + r.other_sched_out) for r in forecast_rows]
    vat_out = [-r.vat_out for r in forecast_rows]
    ending_cash = [r.ending_cash for r in forecast_rows]

    fig.add_trace(
        go.Bar(
            name="예정 유입",
            x=weeks,
            y=inflows,
            marker_color="#10B981",
            opacity=0.85,
            hovertemplate="%{y:+,}원<extra>예정 유입</extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            name="PO 잔금",
            x=weeks,
            y=po_out,
            marker_color="#EF4444",
            opacity=0.88,
            hovertemplate="%{y:+,}원<extra>발주 잔금</extra>",
        )
    )
    fig.add_trace(
        go.Bar(
            name="고정비·물류",
            x=weeks,
            y=fixed_out,
            marker_color="#F59E0B",
            opacity=0.82,
            hovertemplate="%{y:+,}원<extra>고정비·기타</extra>",
        )
    )
    if any(v < 0 for v in vat_out):
        fig.add_trace(
            go.Bar(
                name="반기 부가세",
                x=weeks,
                y=vat_out,
                marker_color="#A855F7",
                opacity=0.90,
                hovertemplate="%{y:+,}원<extra>반기 부가세</extra>",
            )
        )

    line_colors = ["#EF4444" if c < bankruptcy_threshold else "#38BDF8" for c in ending_cash]
    fig.add_trace(
        go.Scatter(
            name="확정 예상 잔고",
            x=weeks,
            y=ending_cash,
            mode="lines+markers+text",
            line=dict(color="#38BDF8", width=2.8),
            marker=dict(size=8, color=line_colors, line=dict(color="#0F172A", width=1.4)),
            text=[f"{c / 10000:,.0f}만" for c in ending_cash],
            textposition="top center",
            textfont=dict(size=10, color="#E2E8F0"),
            hovertemplate="%{y:,}원<extra>확정 예상 잔고</extra>",
        )
    )

    if simulated_forecast:
        sim_map = dict(simulated_forecast)
        sim_vals = [sim_map.get(r.week, r.ending_cash) for r in forecast_rows]
        if sim_vals != ending_cash:
            sim_colors = ["#F87171" if c < bankruptcy_threshold else "#FDE047" for c in sim_vals]
            fig.add_trace(
                go.Scatter(
                    name="초안 반영 잔고",
                    x=weeks,
                    y=sim_vals,
                    mode="lines+markers",
                    line=dict(color="#FDE047", width=2.3, dash="dash"),
                    marker=dict(size=6, color=sim_colors),
                    hovertemplate="%{y:,}원<extra>초안 반영 잔고</extra>",
                )
            )

    thresh_label = (
        f"파산선({bankruptcy_threshold // 10000:,}만)"
        if bankruptcy_threshold < 0
        else "파산선(0원)"
    )
    fig.add_hline(
        y=bankruptcy_threshold,
        line_dash="dot",
        line_color="#EF4444",
        line_width=1.6,
        annotation_text=thresh_label,
        annotation_position="bottom right",
        annotation_font=dict(color="#FCA5A5", size=10),
    )
    if bankruptcy_threshold < 0:
        fig.add_hline(
            y=0,
            line_dash="dash",
            line_color="#F59E0B",
            line_width=1.2,
            annotation_text="마이너스 구간(이자 발생)",
            annotation_position="top right",
            annotation_font=dict(color="#FCD34D", size=9),
        )

    min_val = min(ending_cash + ([v for _, v in simulated_forecast] if simulated_forecast else []))
    if min_val < bankruptcy_threshold:
        fig.add_hrect(
            y0=min_val * 1.15 - 500_000,
            y1=bankruptcy_threshold,
            fillcolor="rgba(239, 68, 68, 0.12)",
            line_width=0,
            layer="below",
        )

    fig.update_layout(barmode="relative")
    return _apply_war_room_layout(
        fig,
        f"향후 {len(forecast_rows)}주 현금흐름 절벽 예측",
        height=355,
    )


def build_profit_vs_cash_chart(timeseries_rows: Sequence[dict[str, Any]]) -> go.Figure:
    """주차별 누적 영업이익(VAT 제외)과 실제 현금 잔고의 괴리를 겹쳐 그린다."""
    fig = go.Figure()
    if not timeseries_rows:
        return _apply_war_room_layout(fig, "누적 영업이익 vs 현금 잔고", height=330)

    weeks = [f"W{int(r['week']):02d}" for r in timeseries_rows]
    op_cum = [int(r["operating_profit_cum"]) for r in timeseries_rows]
    cash_vals = [int(r["cash"]) for r in timeseries_rows]
    gap_vals = [int(r["gap"]) for r in timeseries_rows]

    fig.add_trace(
        go.Bar(
            name="흑자 도산 갭",
            x=weeks,
            y=gap_vals,
            marker_color="rgba(245, 158, 11, 0.35)",
            hovertemplate="%{y:+,}원<extra>흑자 도산 갭</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            name="누적 영업이익",
            x=weeks,
            y=op_cum,
            mode="lines+markers",
            line=dict(color="#10B981", width=2.6),
            marker=dict(size=5),
            hovertemplate="%{y:+,}원<extra>누적 영업이익</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            name="실제 현금 잔고",
            x=weeks,
            y=cash_vals,
            mode="lines+markers",
            line=dict(color="#38BDF8", width=2.8),
            marker=dict(size=5),
            hovertemplate="%{y:,}원<extra>실제 현금 잔고</extra>",
        )
    )
    fig.add_hline(y=0, line_dash="dot", line_color="#EF4444", line_width=1.3)
    return _apply_war_room_layout(fig, "장부 흑자 vs 실제 현금 괴리", height=345)


def build_asset_composition_chart(timeseries_rows: Sequence[dict[str, Any]]) -> go.Figure:
    """주차별 현금·재고 원가·정산대기 미수금·선급금 누적 영역 차트와 순자산 추이를 생성한다."""
    fig = go.Figure()
    if not timeseries_rows:
        return _apply_war_room_layout(fig, "주차별 자산 구성 추이", height=330)

    weeks = [f"W{int(r['week']):02d}" for r in timeseries_rows]
    cash_pos = [max(0, int(r["cash"])) for r in timeseries_rows]
    inv_vals = [int(r["inventory_value"]) for r in timeseries_rows]
    rec_vals = [int(r["receivables"]) for r in timeseries_rows]
    prep_vals = [int(r["prepayments"]) for r in timeseries_rows]
    nw_vals = [int(r["net_worth"]) for r in timeseries_rows]

    fig.add_trace(
        go.Scatter(
            name="현금",
            x=weeks,
            y=cash_pos,
            mode="lines",
            stackgroup="assets",
            line=dict(width=0.8, color="#38BDF8"),
            fillcolor="rgba(56, 189, 248, 0.55)",
            hovertemplate="%{y:,}원<extra>현금</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            name="미수금",
            x=weeks,
            y=rec_vals,
            mode="lines",
            stackgroup="assets",
            line=dict(width=0.8, color="#F59E0B"),
            fillcolor="rgba(245, 158, 11, 0.52)",
            hovertemplate="%{y:,}원<extra>미수금</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            name="재고 원가",
            x=weeks,
            y=inv_vals,
            mode="lines",
            stackgroup="assets",
            line=dict(width=0.8, color="#8B5CF6"),
            fillcolor="rgba(139, 92, 246, 0.48)",
            hovertemplate="%{y:,}원<extra>재고 원가</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            name="선급금",
            x=weeks,
            y=prep_vals,
            mode="lines",
            stackgroup="assets",
            line=dict(width=0.8, color="#14B8A6"),
            fillcolor="rgba(20, 184, 166, 0.42)",
            hovertemplate="%{y:,}원<extra>선급금</extra>",
        )
    )
    fig.add_trace(
        go.Scatter(
            name="순자산",
            x=weeks,
            y=nw_vals,
            mode="lines+markers",
            line=dict(color="#F8FAFC", width=2.2, dash="dot"),
            marker=dict(size=4),
            hovertemplate="%{y:,}원<extra>순자산</extra>",
        )
    )
    return _apply_war_room_layout(fig, "주차별 자산 구성 추이", height=345)

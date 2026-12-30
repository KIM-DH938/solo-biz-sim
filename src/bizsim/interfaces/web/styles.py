# CEO War Room 다크 관제실(데스크톱·안드로이드 모바일 반응형) 스타일 CSS 및 한국어 포맷터 모듈
from __future__ import annotations

WAR_ROOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@500;700&display=swap');

html, body, [class*="css"] {
    font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Malgun Gothic', sans-serif;
    -webkit-tap-highlight-color: transparent;
}

.block-container {
    padding-top: 1.1rem;
    padding-bottom: 2.5rem;
    max-width: 1460px;
}

/* 헤더 배너 */
.wr-header {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
    padding: 0.8rem 1.1rem;
    background: linear-gradient(135deg, #111C33 0%, #0D1526 100%);
    border: 1px solid #1E2D4A;
    border-radius: 10px;
    margin-bottom: 0.85rem;
}
.wr-title {
    font-size: 1.28rem;
    font-weight: 700;
    color: #F1F5F9;
    letter-spacing: -0.02em;
    margin: 0;
}
.wr-subtitle {
    font-size: 0.8rem;
    color: #94A3B8;
    margin-top: 0.2rem;
}
.wr-pill-group {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
}
.wr-pill {
    display: inline-block;
    padding: 0.2rem 0.6rem;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 600;
    font-family: 'JetBrains Mono', monospace;
    border: 1px solid #334155;
    background: #17233B;
    color: #CBD5E1;
}
.wr-pill-running { border-color: #0EA5E9; color: #38BDF8; background: rgba(14, 165, 233, 0.12); }
.wr-pill-bankrupt { border-color: #EF4444; color: #FCA5A5; background: rgba(239, 68, 68, 0.15); }
.wr-pill-completed { border-color: #10B981; color: #6EE7B7; background: rgba(16, 185, 129, 0.15); }

/* 반응형 핵심 KPI 그리드 (데스크톱 5열 / 모바일 2열 + 현금 강조 2칸) */
.wr-kpi-grid {
    display: grid;
    grid-template-columns: repeat(5, minmax(0, 1fr));
    gap: 0.65rem;
    margin-bottom: 0.85rem;
}
.wr-kpi-card {
    background: #111A2E;
    border: 1px solid #1E2D4A;
    border-radius: 10px;
    padding: 0.8rem 0.9rem;
    min-height: 104px;
    transition: border-color 0.15s ease, transform 0.15s ease;
}
.wr-kpi-card:hover {
    border-color: #334155;
    transform: translateY(-1px);
}
.wr-kpi-danger {
    background: linear-gradient(180deg, rgba(127, 29, 29, 0.34) 0%, #171324 100%);
    border: 1px solid #EF4444;
    box-shadow: 0 0 18px rgba(239, 68, 68, 0.2);
}
.wr-kpi-warn {
    border: 1px solid #F59E0B;
}
.wr-kpi-ok {
    border-top: 2px solid #38BDF8;
}
.wr-kpi-label {
    font-size: 0.72rem;
    font-weight: 600;
    color: #94A3B8;
    text-transform: uppercase;
    letter-spacing: 0.02em;
    margin-bottom: 0.3rem;
}
.wr-kpi-value {
    font-size: 1.32rem;
    font-weight: 700;
    color: #F8FAFC;
    font-family: 'JetBrains Mono', 'Inter', monospace;
    line-height: 1.2;
    word-break: keep-all;
}
.wr-kpi-value-danger {
    color: #FCA5A5;
}
.wr-kpi-sub {
    font-size: 0.76rem;
    color: #94A3B8;
    margin-top: 0.32rem;
    line-height: 1.35;
}
.wr-delta-pos { color: #34D399; font-weight: 600; }
.wr-delta-neg { color: #F87171; font-weight: 600; }

/* 경고 배너 */
.wr-alert-cliff {
    background: linear-gradient(90deg, rgba(185, 28, 28, 0.28) 0%, rgba(127, 29, 29, 0.16) 100%);
    border: 1px solid #EF4444;
    border-left: 5px solid #EF4444;
    border-radius: 8px;
    padding: 0.8rem 0.95rem;
    margin: 0.6rem 0 0.85rem 0;
    color: #FEE2E2;
    font-size: 0.88rem;
    line-height: 1.45;
}
.wr-alert-cliff strong { color: #FCA5A5; }

/* 이벤트 대응 카드 및 반응형 선택지 카드 */
.wr-event-box {
    background: linear-gradient(135deg, rgba(180, 83, 9, 0.22) 0%, #131B2E 100%);
    border: 1px solid #F59E0B;
    border-left: 5px solid #F59E0B;
    border-radius: 10px;
    padding: 0.85rem 1rem;
    margin-bottom: 0.65rem;
}
.wr-event-bankrupt {
    border-color: #EF4444;
    border-left-color: #EF4444;
    background: linear-gradient(135deg, rgba(185, 28, 28, 0.26) 0%, #1A1324 100%);
}
.wr-event-title {
    font-size: 1rem;
    font-weight: 700;
    color: #FDE68A;
    margin-bottom: 0.2rem;
}
.wr-choice-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(230px, 1fr));
    gap: 0.5rem;
    margin-bottom: 0.65rem;
}
.wr-choice-card {
    background: #0F172A;
    border: 1px solid #24324D;
    border-radius: 8px;
    padding: 0.65rem 0.8rem;
    font-size: 0.82rem;
}
.wr-choice-blocked {
    opacity: 0.62;
    border-color: #7F1D1D;
    background: rgba(127, 29, 29, 0.14);
}
.wr-choice-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.4rem;
    font-weight: 700;
    color: #F1F5F9;
    margin-bottom: 0.3rem;
}
.wr-choice-meta {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    color: #CBD5E1;
    font-family: 'JetBrains Mono', monospace;
    font-size: 0.76rem;
}
.wr-tag {
    display: inline-block;
    padding: 0.12rem 0.45rem;
    border-radius: 6px;
    background: #1E293B;
    color: #CBD5E1;
    font-size: 0.74rem;
}
.wr-tag-ok { background: rgba(16, 185, 129, 0.16); color: #6EE7B7; }
.wr-tag-block { background: rgba(239, 68, 68, 0.2); color: #FCA5A5; }
.wr-tag-warn { background: rgba(245, 158, 11, 0.2); color: #FCD34D; }

/* 시간 잠금 / 현금 요약 박스 */
.wr-lock-box {
    background: #0F172A;
    border: 1px solid #24324D;
    border-radius: 8px;
    padding: 0.68rem 0.85rem;
    margin-bottom: 0.7rem;
    font-size: 0.84rem;
}
.wr-lock-row {
    display: flex;
    justify-content: space-between;
    gap: 0.5rem;
    padding: 0.18rem 0;
    color: #CBD5E1;
}
.wr-mono {
    font-family: 'JetBrains Mono', monospace;
}

/* CFO 실시간 참모 예측 HUD */
.wr-cfo-box {
    background: linear-gradient(135deg, rgba(14, 165, 233, 0.12) 0%, #0F172A 100%);
    border: 1px solid #0EA5E9;
    border-radius: 10px;
    padding: 0.72rem 0.85rem;
    margin: 0.65rem 0;
}
.wr-cfo-title {
    font-size: 0.86rem;
    font-weight: 700;
    color: #38BDF8;
    margin-bottom: 0.45rem;
}
.wr-cfo-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.45rem;
    margin-bottom: 0.45rem;
}
.wr-cfo-cell {
    background: rgba(15, 23, 42, 0.82);
    border: 1px solid #1E2D4A;
    border-radius: 7px;
    padding: 0.48rem 0.6rem;
}
.wr-cfo-label {
    font-size: 0.7rem;
    color: #94A3B8;
}
.wr-cfo-val {
    font-size: 0.94rem;
    font-weight: 700;
    color: #F8FAFC;
    font-family: 'JetBrains Mono', monospace;
}
.wr-cfo-sub {
    font-size: 0.71rem;
    color: #CBD5E1;
}
.wr-cfo-tip {
    font-size: 0.78rem;
    color: #E2E8F0;
    padding: 0.22rem 0;
    line-height: 1.4;
}

/* 업적·팀원·업무 카드 뱃지 */
.wr-ach-strip {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    margin: 0.35rem 0 0.75rem 0;
}
.wr-ach-badge {
    padding: 0.2rem 0.5rem;
    border-radius: 6px;
    font-size: 0.73rem;
    border: 1px solid #334155;
    background: #0F172A;
    color: #64748B;
}
.wr-ach-unlocked {
    border-color: #FACC15;
    background: rgba(250, 204, 21, 0.14);
    color: #FEF08A;
    font-weight: 600;
}
.wr-staff-card {
    background: #0F172A;
    border: 1px solid #24324D;
    border-radius: 8px;
    padding: 0.55rem 0.75rem;
    margin-bottom: 0.4rem;
    font-size: 0.8rem;
}
.wr-staff-hired {
    border-color: #10B981;
    background: rgba(16, 185, 129, 0.10);
}

/* 섹션 카드 타이틀 */
.wr-section-title {
    font-size: 0.98rem;
    font-weight: 700;
    color: #E2E8F0;
    border-bottom: 1px solid #1E2D4A;
    padding-bottom: 0.35rem;
    margin: 0.45rem 0 0.65rem 0;
}

/* 터치 친화 버튼·슬라이더·탭 */
div.stButton > button, div.stDownloadButton > button {
    min-height: 44px;
    border-radius: 8px;
    font-weight: 600;
}
div[data-baseweb="slider"] div[role="slider"] {
    width: 22px !important;
    height: 22px !important;
}

/* 안드로이드·모바일 세로 화면(<=768px) 최적화 */
@media (max-width: 768px) {
    .block-container {
        padding-top: 0.6rem;
        padding-left: 0.65rem;
        padding-right: 0.65rem;
        padding-bottom: 3rem;
    }
    .wr-header {
        padding: 0.7rem 0.85rem;
    }
    .wr-title {
        font-size: 1.05rem;
    }
    .wr-subtitle {
        font-size: 0.74rem;
    }
    .wr-kpi-grid {
        grid-template-columns: repeat(2, minmax(0, 1fr));
        gap: 0.5rem;
    }
    .wr-kpi-span-mobile {
        grid-column: 1 / -1;
        order: -1;
    }
    .wr-kpi-card {
        padding: 0.65rem 0.75rem;
        min-height: 82px;
    }
    .wr-kpi-value {
        font-size: 1.12rem;
    }
    .wr-kpi-sub {
        font-size: 0.72rem;
    }
    .wr-choice-grid {
        grid-template-columns: 1fr;
    }
    div.stButton > button, div.stDownloadButton > button {
        min-height: 48px;
        font-size: 0.95rem;
    }
    button[data-baseweb="tab"] {
        padding-left: 0.65rem !important;
        padding-right: 0.65rem !important;
        font-size: 0.84rem !important;
    }
}
</style>
"""


def fmt_krw(value: int | float | None, signed: bool = False) -> str:
    """원화 금액을 천 단위 쉼표 표기로 포맷한다."""
    if value is None:
        return "-"
    num = int(round(value))
    return f"{num:+,}원" if signed else f"{num:,}원"


def fmt_krw_compact(value: int | float | None, signed: bool = False) -> str:
    """대시보드 카드용 축약 원화 표기(만 원 단위 병기)."""
    if value is None:
        return "-"
    num = int(round(value))
    sign = "+" if (signed and num > 0) else ("-" if num < 0 else "")
    abs_v = abs(num)
    if abs_v >= 100_000_000:
        return f"{sign}{abs_v / 100_000_000:.2f}억"
    if abs_v >= 10_000:
        return f"{sign}{abs_v / 10_000:,.0f}만"
    return f"{sign}{abs_v:,}원"


def status_korean(status: str) -> str:
    """런 상태 코드를 한국어 배지 라벨로 변환한다."""
    mapping = {
        "RUNNING": "경영 진행중",
        "BANKRUPT": "파산 종료",
        "COMPLETED": "52주 완주",
    }
    return mapping.get(status, status)

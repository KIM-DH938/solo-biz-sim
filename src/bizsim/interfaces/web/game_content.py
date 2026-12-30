# 세부 회사 업무 카드 덱, 사무실 성장 단계, 업적 시스템 및 포켓몬풍 NPC 대사 생성 모듈
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

from bizsim.core.config.models import Config
from bizsim.core.state.company import CompanyState, RunStatus
from bizsim.core.state.ledger import EntryType, LedgerEntry


@dataclass(frozen=True)
class TaskCard:
    id: str
    dept: str
    icon: str
    title: str
    subtitle: str
    hours: int
    category: str  # "qa" | "cs_extra" | "marketing" | "b2b" | "automation"
    station: str  # pixel office station target
    bubble: str


@dataclass(frozen=True)
class OfficeTierInfo:
    level: int
    name: str
    subtitle: str
    next_goal_text: str
    progress_ratio: float


@dataclass(frozen=True)
class AchievementBadge:
    id: str
    icon: str
    title: str
    desc: str
    unlocked: bool


@dataclass(frozen=True)
class NpcDialogue:
    speaker_id: str  # "ceo" | "cfo" | "factory" | "buyer" | "cs_parttime" | "qa_inspector" | "marketer" | "customer"
    speaker_name: str
    speaker_role: str
    mood: str  # "normal" | "happy" | "warn" | "panic"
    text: str


TASK_DECK: tuple[TaskCard, ...] = (
    # 품질·생산실 (QA)
    TaskCard(
        id="qa_sample",
        dept="품질·생산실",
        icon="📦",
        title="입고 박스 샘플링 검수",
        subtitle="QA +4h · 미검수 재고 기본 불량 점검",
        hours=4,
        category="qa",
        station="qa",
        bubble="샘플 검수!",
    ),
    TaskCard(
        id="qa_deep",
        dept="품질·생산실",
        icon="🔬",
        title="로트 집중 전수 검수",
        subtitle="QA +10h · 불량 폭증·반품 손실 선제 차단",
        hours=10,
        category="qa",
        station="qa",
        bubble="전수 검수!",
    ),
    # CS·고객실 (CS 추가)
    TaskCard(
        id="cs_review",
        dept="CS·고객실",
        icon="💌",
        title="구매 리뷰 정성 답글",
        subtitle="CS +3h · 잔여 백로그 정리 및 평점 방어",
        hours=3,
        category="cs_extra",
        station="cs",
        bubble="리뷰 답글!",
    ),
    TaskCard(
        id="cs_happycall",
        dept="CS·고객실",
        icon="📞",
        title="클레임 해피콜 집중 대응",
        subtitle="CS +7h · 폭증한 CS 백로그 긴급 진화",
        hours=7,
        category="cs_extra",
        station="cs",
        bubble="CS 진화!",
    ),
    # 마케팅 스튜디오 (Marketing)
    TaskCard(
        id="mkt_reels",
        dept="마케팅 스튜디오",
        icon="🎬",
        title="릴스·쇼츠 숏폼 촬영",
        subtitle="마케팅 +5h · 인지도 빠르게 끌어올리기",
        hours=5,
        category="marketing",
        station="marketing",
        bubble="릴스 촬영!",
    ),
    TaskCard(
        id="mkt_detail",
        dept="마케팅 스튜디오",
        icon="🖼️",
        title="상세페이지 GIF·카피 리뉴얼",
        subtitle="마케팅 +8h · 브랜드 매력·전환율 강화",
        hours=8,
        category="marketing",
        station="marketing",
        bubble="상페 개선!",
    ),
    TaskCard(
        id="mkt_seed",
        dept="마케팅 스튜디오",
        icon="🎁",
        title="인플루언서·체험단 시딩",
        subtitle="마케팅 +12h · 대규모 입소문 집중 공략",
        hours=12,
        category="marketing",
        station="marketing",
        bubble="바이럴 시딩!",
    ),
    # B2B 영업실 (B2B)
    TaskCard(
        id="b2b_email",
        dept="B2B 영업실",
        icon="📧",
        title="편집샵 입점 제안서 발송",
        subtitle="B2B +4h · 법인 영업 파이프라인 축적",
        hours=4,
        category="b2b",
        station="b2b",
        bubble="제안서 발송!",
    ),
    TaskCard(
        id="b2b_sample",
        dept="B2B 영업실",
        icon="🚚",
        title="바이어 샘플 발송·콜드콜",
        subtitle="B2B +8h · 대형 도매 계약 성사 가속",
        hours=8,
        category="b2b",
        station="b2b",
        bubble="바이어 콜!",
    ),
    TaskCard(
        id="b2b_meeting",
        dept="B2B 영업실",
        icon="👔",
        title="유통 MD 오프라인 미팅 출장",
        subtitle="B2B +12h · 계약 확률 집중 부스트",
        hours=12,
        category="b2b",
        station="b2b",
        bubble="MD 미팅!",
    ),
    # 자동화·경영실 (Automation)
    TaskCard(
        id="auto_sheet",
        dept="자동화·경영실",
        icon="📊",
        title="송장·재고 엑셀 매크로",
        subtitle="자동화 +5h · 향후 주간 운영시간 영구 절감",
        hours=5,
        category="automation",
        station="automation",
        bubble="엑셀 자동화!",
    ),
    TaskCard(
        id="auto_bot",
        dept="자동화·경영실",
        icon="🤖",
        title="CS 챗봇·발주 알림 구축",
        subtitle="자동화 +10h · 자동화 레벨업 가속",
        hours=10,
        category="automation",
        station="automation",
        bubble="봇 코딩중!",
    ),
)

TASK_BY_ID: dict[str, TaskCard] = {t.id: t for t in TASK_DECK}


def aggregate_tasks_to_hours(selected_ids: Sequence[str]) -> dict[str, int]:
    """선택된 세부 업무 카드 목록을 5대 시간 카테고리 합계로 변환한다."""
    totals = {"qa": 0, "cs_extra": 0, "marketing": 0, "b2b": 0, "automation": 0}
    for tid in selected_ids:
        card = TASK_BY_ID.get(tid)
        if card is not None:
            totals[card.category] += card.hours
    return totals


def recommended_default_tasks(
    free_hours: int,
    uninspected_qty: int,
    cs_backlog: int,
    automation_level: int,
) -> list[str]:
    """현재 회사 상황에 맞춰 1주차/다음 주 추천 업무 카드 조합을 자유 시간 한도 내로 구성한다."""
    picks: list[str] = []
    rem = max(0, free_hours)

    def _try_add(tid: str) -> None:
        nonlocal rem
        card = TASK_BY_ID[tid]
        if card.hours <= rem and tid not in picks:
            picks.append(tid)
            rem -= card.hours

    if cs_backlog >= 12:
        _try_add("cs_happycall")
    elif cs_backlog >= 4:
        _try_add("cs_review")

    if uninspected_qty >= 80:
        _try_add("qa_deep")
    elif uninspected_qty > 0:
        _try_add("qa_sample")

    if automation_level < 2:
        _try_add("auto_bot")
    _try_add("mkt_reels")
    _try_add("mkt_detail")
    _try_add("b2b_sample")
    _try_add("b2b_email")
    return picks


def evaluate_office_tier(state: CompanyState, net_worth: int) -> OfficeTierInfo:
    """순자산·누적 순매출·팀원 수에 따라 3단계 도트 사무실 성장 등급을 산출한다."""
    rev = state.pnl.revenue_net
    staff_cnt = len(state.hired_staff)

    if net_worth >= 45_000_000 or rev >= 90_000_000 or staff_cnt >= 2:
        return OfficeTierInfo(
            level=3,
            name="Lv.3 단독 브랜드 사옥 & 물류센터",
            subtitle="촬영 스튜디오 · 파렛트 창고 · 쇼룸 완비!",
            next_goal_text="최고 등급 달성 (52주 순자산 극대화 도전!)",
            progress_ratio=1.0,
        )
    if net_worth >= 30_000_000 or rev >= 35_000_000 or staff_cnt >= 1:
        p_nw = max(0.0, min(1.0, (net_worth - 20_000_000) / 25_000_000))
        p_rev = max(0.0, min(1.0, rev / 90_000_000))
        p_staff = min(1.0, staff_cnt / 2.0)
        return OfficeTierInfo(
            level=2,
            name="Lv.2 성수동 공유오피스",
            subtitle="전용 팀원 데스크 · 커피 머신 · 미팅룸 입주!",
            next_goal_text="Lv.3 사옥 조건 · 순자산 4,500만 또는 매출 9,000만 또는 팀원 2명",
            progress_ratio=max(p_nw, p_rev, p_staff),
        )
    p_nw = max(0.0, min(1.0, (net_worth - 20_000_000) / 10_000_000))
    p_rev = max(0.0, min(1.0, rev / 35_000_000))
    return OfficeTierInfo(
        level=1,
        name="Lv.1 원룸 자취방 창고",
        subtitle="침대 옆에 택배 박스가 쌓이는 1인 창업 시작점",
        next_goal_text="Lv.2 공유오피스 조건 · 순자산 3,000만 또는 매출 3,500만 또는 첫 팀원 채용",
        progress_ratio=max(0.05, p_nw, p_rev),
    )


def evaluate_achievements(
    state: CompanyState,
    net_worth: int,
    ledger: Sequence[LedgerEntry],
    sold_total: int,
) -> list[AchievementBadge]:
    """플레이 이력에서 10종 경영 업적 달성 여부를 계산한다."""
    tier = evaluate_office_tier(state, net_worth)
    used_factoring = any(e.type == EntryType.FACTORING_IN for e in ledger)
    return [
        AchievementBadge("first_sale", "🌱", "첫 주문 개시", "첫 상품 판매 달성", sold_total >= 1),
        AchievementBadge("sold_1000", "📦", "1,000개 완판", "누적 판매 1,000개 돌파", sold_total >= 1000),
        AchievementBadge("b2b_deal", "🤝", "첫 법인 납품", "B2B 도매 계약 1건 성사", len(state.b2b.contracts) >= 1),
        AchievementBadge("first_hire", "👥", "첫 팀원 합류", "팀원 1명 이상 채용", len(state.hired_staff) >= 1),
        AchievementBadge("office_lv2", "🏢", "공유오피스 입주", "사무실 Lv.2 승급", tier.level >= 2),
        AchievementBadge("office_lv3", "🏰", "단독 사옥 확장", "사무실 Lv.3 최고 등급", tier.level >= 3),
        AchievementBadge("auto_lv2", "🤖", "자동화 마스터", "업무 자동화 Lv.2 이상", state.automation.level >= 2),
        AchievementBadge("brand_star", "⭐", "명품 브랜드", "평점 4.40 이상 & 리뷰 30건+", state.customer.rating >= 4.40 and state.customer.review_count >= 30),
        AchievementBadge("cash_rescue", "💳", "흑자도산 방어", "미수금 빠른정산 활용 생존", used_factoring and state.status != RunStatus.BANKRUPT),
        AchievementBadge("survive_52", "🏆", "52주 완주 CEO", "1년 생존 및 경영 완주", state.status == RunStatus.COMPLETED),
    ]


def build_npc_dialogues(
    state: CompanyState,
    config: Config,
    office: OfficeTierInfo,
    has_cash_cliff: bool,
    first_cliff_week: int | None,
    max_factorable: int,
    pending_event_ids: Sequence[str],
    last_report: dict[str, Any] | None,
) -> list[NpcDialogue]:
    """현재 회사 상황에 반응하는 포켓몬 RPG풍 NPC 대사 목록을 생성한다."""
    dialogues: list[NpcDialogue] = []
    next_week = state.week + 1

    # 1) 긴급 이벤트 캐릭터 대사 최우선
    if "factory_delay" in pending_event_ids:
        dialogues.append(
            NpcDialogue(
                "factory",
                "김 공장장",
                "화성 OEM 공장",
                "warn",
                "사장님, 죄송하게 됐수다! 부품 수급이 꼬여서 이번 발주가 2주 밀렸어요. 기다리실지, 특송 태울지 빨리 결정해 주셔야 합니다!",
            )
        )
    if "defect_surge" in pending_event_ids:
        dialogues.append(
            NpcDialogue(
                "customer",
                "화난 구매자",
                "스마트스토어 리뷰",
                "panic",
                "아니 필터 후드 모터에서 윙윙 소음이 심해요! 검수 안 하고 보내신 건가요? 환불이든 교환이든 당장 처리해 주세요!",
            )
        )
    if "copycat_entry" in pending_event_ids:
        dialogues.append(
            NpcDialogue(
                "cfo",
                "민수 세무사",
                "전담 CFO 참모",
                "warn",
                "대표님 비상입니다! 우리 미니 후드 디자인을 똑같이 베낀 저가 카피캣이 나타났어요. 가격 방어할지, 침해 신고할지 선택하세요!",
            )
        )

    # 2) 민수 세무사 (CFO) 현금·부가세 브리핑
    vat_due_soon = any(0 <= (vw - next_week) <= 2 for vw in config.scenario.vat.payment_weeks)
    if has_cash_cliff and first_cliff_week is not None:
        fac_hint = (
            f" 지금 빠른정산으로 최대 {max_factorable // 10000:,}만 원 당겨올 수 있어요!"
            if max_factorable > 0
            else " 발주나 광고비를 줄여 현금을 지켜야 합니다!"
        )
        dialogues.append(
            NpcDialogue(
                "cfo",
                "민수 세무사",
                "전담 CFO 참모",
                "panic",
                f"대표님! W{first_cliff_week:02d}에 현금이 파산선 아래로 꽂힐 예정입니다!{fac_hint}",
            )
        )
    elif state.ledger.cash < 0:
        dialogues.append(
            NpcDialogue(
                "cfo",
                "민수 세무사",
                "전담 CFO 참모",
                "warn",
                f"현재 마이너스 통장 {-state.ledger.cash // 10000:,}만 원 사용 중입니다. 매주 이자가 나가니 빠른정산이나 떨이 세일로 빨리 흑자 전환하시죠!",
            )
        )
    elif vat_due_soon:
        dialogues.append(
            NpcDialogue(
                "cfo",
                "민수 세무사",
                "전담 CFO 참모",
                "warn",
                "곧 반기 부가세 일괄 납부 주차가 다가옵니다! 통장에 세금 낼 현금 여유를 꼭 남겨 두세요.",
            )
        )
    else:
        dialogues.append(
            NpcDialogue(
                "cfo",
                "민수 세무사",
                "전담 CFO 참모",
                "happy" if state.pnl.operating_profit() > 0 else "normal",
                f"W{next_week:02d} 자금 점검 완료! 현재 현금 {state.ledger.cash // 10000:,}만 원, 미수금 {state.ledger.receivables_total() // 10000:,}만 원입니다. 오늘 업무 카드를 골라 볼까요?",
            )
        )

    # 3) 재고·공장장 대사
    stock = state.total_sellable_inventory()
    open_pos = [p for p in state.purchase_orders if p.status == "OPEN"]
    if stock == 0 and not open_pos:
        dialogues.append(
            NpcDialogue(
                "factory",
                "김 공장장",
                "화성 OEM 공장",
                "warn",
                "창고가 텅 비었네요! 메인 공장은 3주 걸리니 급하시면 김포 소량 급행 공장(2주 납기)도 같이 활용해 보세요.",
            )
        )
    elif open_pos:
        soon = min(open_pos, key=lambda p: p.arrival_week)
        dialogues.append(
            NpcDialogue(
                "factory",
                "김 공장장",
                "생산·물류 파트너",
                "normal",
                f"주문하신 {soon.qty:,}개 열심히 생산 중입니다! W{soon.arrival_week:02d}에 창고 도착 예정이니 잔금 {soon.balance_amount // 10000:,}만 원 챙겨 두세요.",
            )
        )

    # 4) B2B 바이어 대사
    active_b2b = [c for c in state.b2b.contracts if c.status == "ACTIVE"]
    if active_b2b:
        c = active_b2b[0]
        dialogues.append(
            NpcDialogue(
                "buyer",
                "박 과장",
                "대형 리빙 편집샵 MD",
                "happy",
                f"대표님 제품 반응 좋습니다! W{c.end_week:02d}까지 매주 {c.qty_per_week}개 납품 잘 부탁드려요. 결품만 안 나게 신경 써 주세요!",
            )
        )
    elif state.b2b.pipeline >= 10.0:
        dialogues.append(
            NpcDialogue(
                "buyer",
                "박 과장",
                "대형 리빙 편집샵 MD",
                "normal",
                f"보내주신 제안서 잘 봤습니다(관심도 {state.b2b.pipeline:.0f}). 샘플 미팅 한 번만 더 진행하면 정식 입점 계약서 쓰시죠!",
            )
        )

    # 5) 재직 중인 팀원 대사
    staff_lines = {
        "cs_parttime": (
            "지수",
            "CS 전담 알바",
            "대표님! 문의 전화랑 톡톡 답변은 제가 10시간치씩 먼저 쳐내고 있어요. 대표님은 큰 그림에 집중하세요!",
        ),
        "qa_inspector": (
            "철수",
            "품질 검수원",
            "창고 검수대 이상 무! 제가 매주 10시간씩 불량 필터 걸러내고 있으니 안심하고 파셔도 됩니다.",
        ),
        "marketer": (
            "유진",
            "콘텐츠 마케터",
            "대표님, 이번 주 릴스 편집 끝냈어요! 인지도랑 B2B 문의도 슬슬 같이 올라오고 있습니다!",
        ),
    }
    for sid in state.hired_staff:
        if sid in staff_lines:
            sname, srole, stext = staff_lines[sid]
            dialogues.append(NpcDialogue(sid, sname, srole, "happy", stext))

    # 6) 대표(나) 코멘트
    if last_report and int(last_report.get("operating_profit_week", 0)) > 500_000:
        dialogues.append(
            NpcDialogue(
                "ceo",
                "대표 (나)",
                office.name,
                "happy",
                f"오! 지난주 영업이익 +{int(last_report['operating_profit_week']) // 10000:,}만 원 흑자! 이 기세로 {office.name}에서 더 키워 보자!",
            )
        )
    elif state.week == 0:
        dialogues.append(
            NpcDialogue(
                "ceo",
                "대표 (나)",
                office.name,
                "normal",
                "드디어 내 브랜드 1주차 시작! 아래 업무 카드를 골라 이번 주 스케줄을 짜고, 현금 흐름만 안 마르게 버텨 보자!",
            )
        )

    return dialogues

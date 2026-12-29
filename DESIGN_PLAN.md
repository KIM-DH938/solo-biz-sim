# DESIGN_PLAN.md — 가상 1인 소기업 경영 시뮬레이터 (52주 턴제)

- 문서 상태: **승인 완료 v1.0 (D1~D5 확정 반영)**
- 작성일: 2026-12-28
- 프로젝트 경로: `C:\Users\김대\Desktop\antigravity\codex\solo-biz-sim`
- 대상 런타임: Python 3.11+
- 상태: 대표 승인 완료. Phase 1 구현 진행 중.

---

## 0. 요구사항 정밀화 및 발견된 허점 (설계에 반영한 보완 사항)

요구사항을 그대로 구현하면 모호하거나 모순이 생기는 지점을 먼저 정리한다. 아래 보완은 본 설계에 이미 반영되어 있다.

| # | 원 요구사항 | 허점 | 설계 보완 |
|---|---|---|---|
| H1 | 파이프라인 중 "파산 판정"은 1회 | 의사결정 단계(이벤트 선택지 비용)·이벤트 단계(즉시 페널티)에서 현금이 음수가 되어도 판정을 놓친다 | **현금이 움직이는 모든 지점 직후 파산 판정**. 단, 대표의 자발적 지출(발주 선금·광고비)은 사전 검증으로 거부하여 "실수로 인한 파산"과 "구조적 파산"을 구분한다 (→ 결정 항목 D2) |
| H2 | "3주 뒤 정산" | 판매 주 포함 여부가 불명확 | 주차 `t`에 인식된 매출은 **주차 `t+3`의 입금 단계(Step 2)** 에 현금화. 즉 `t+1, t+2` 두 주 동안은 순수 미수금 상태 |
| H3 | "리드타임 3주" | 입고 주에 판매 가능한지 불명확 | 주차 `t` 발주 → 주차 `t+3` Step 3에서 잔금 출금 → Step 5에서 입고 → **같은 주 판매 가능** |
| H4 | 입고 잔금 vs 고정비 순서 | 잔금을 못 내면 입고분으로 판매할 수 없는데 파산 여부 판단 시점이 모호 | 잔금은 **강제 출금**으로 분류, 고정비와 같은 단계에서 출금 후 판정. "물건은 도착했으나 잔금이 없어 파산"이 흑자 도산의 핵심 시나리오가 된다 |
| H5 | "26주마다 부가세" | 52주차 납부 여부, 납부 대상 기간 불명확 | 납부 주 = `[26, 52]`. 각 납부는 **직전 주까지 누적된** 부가세를 대상으로 한다. 52주차 판매분 부가세는 최종 순자산에서 부채로 차감 |
| H6 | "월 판매량 급증" | 시뮬레이터에 '월' 단위가 없다 | 모든 '월' 조건은 **최근 4주 롤링 윈도우**로 정의 (`sales.units_4w`) |
| H7 | "CS 폭증 시 필수 시간 선차감" | 당주 판매에서 발생한 CS로 당주 시간을 깎으면 순환 참조(시간→판매→CS→시간) | **전주 말 CS 백로그 기준**으로 당주 강제 시간을 산출. 대표는 의사결정 전에 강제 차감 시간을 정확히 알 수 있다 (미리보기 API) |
| H8 | 순자산 극대화 목표 | 순자산의 정의가 없다 | §4.9에 평가식 정의 (현금 + 미수금 + 재고원가 + 선급금 − 미납 부가세 − 확정 미지급금) |
| H9 | 결정론 + 이벤트 확률 | 이벤트를 하나 추가하면 이후 모든 난수가 밀리는 문제 | RNG를 `(seed, week, stream_name)` 해시로 **스트림 분리**. 이벤트별 독립 스트림 사용 |
| H10 | LLM이 협상 결과를 생성 | LLM 출력이 상태를 바꾸면 리플레이가 깨진다 | LLM 결과는 **WeeklyAction(기록되는 입력)** 으로만 엔진에 들어가며 설정된 범위로 클램프. 리플레이 시 API 재호출 없음 |
| H11 | 품절 + 광고 | 재고 0에서 광고비 소진 여부 미정 | 판매 가능 재고 0이면 광고 자동 중지(설정 가능), 일부 품절 시 "광고 낭비액"을 리포트에 산출 |
| H12 | 이벤트 동시 다발 | 우선순위·상호배제 규칙 없음 | `priority`, `exclusive_group`, `max_events_per_week`, 동일 상태 스냅샷 기준 일괄 평가 (§3.4) |

---

## 1. 전체 시스템 아키텍처 및 디렉토리 구조

### 1.1 계층 구조

```mermaid
flowchart TD
    subgraph Interfaces["interfaces (UI 계층)"]
        CLI["cli"]
        WEB["web (Phase 2)"]
    end
    subgraph Services["services (유스케이스 계층)"]
        GS["GameService"]
        RS["ReplayService"]
        PM["PostmortemService"]
        BOT["BatchRunner (밸런스 검증)"]
    end
    subgraph Core["core (순수 파이썬, stdlib만)"]
        ENG["engine.run_week"]
        SYS["systems/*"]
        EVT["events/*"]
        ST["state/*"]
        CFG["config/*"]
        PORT["ports (ABC)"]
    end
    subgraph Adapters["adapters (외부 의존 구현)"]
        SQL["SqliteRepository"]
        NULLAI["TemplateNarrator (기본)"]
        GEM["GeminiNarrator (Phase 3)"]
    end
    CLI --> GS
    WEB --> GS
    WEB --> RS
    GS --> ENG
    RS --> ENG
    GS --> PORT
    SQL -. implements .-> PORT
    NULLAI -. implements .-> PORT
    GEM -. implements .-> PORT
```

의존 방향 규칙. `interfaces → services → core ← adapters`. core는 어떤 바깥 계층도 import하지 않는다 (아키텍처 테스트로 강제, §6).

### 1.2 디렉토리 구조와 단일 책임

```text
solo-biz-sim/
├─ DESIGN_PLAN.md                 # 본 문서
├─ README.md                      # 설치·실행 방법
├─ pyproject.toml                 # core 런타임 의존성 0개. extras: [dev]=pytest,jsonschema / [web] / [ai]
├─ .gitignore                     # runs/, .env, __pycache__
├─ .env.example                   # GEMINI_API_KEY= (Phase 3 전용, 실제 키 커밋 금지)
├─ config/
│  ├─ scenario.json               # 초기 조건, 상품, 공장, 채널, 고정비, 세금 (시나리오 교체 단위)
│  ├─ balance.json                # 수요·탄력성·평점·광고·품질·CS·시간·자동화 계수
│  ├─ events.json                 # 이벤트 정의 (Trigger-Effect)
│  └─ schemas/
│     ├─ scenario.schema.json     # JSON Schema (문서화 + 테스트 시 검증)
│     ├─ balance.schema.json
│     └─ events.schema.json
├─ src/bizsim/
│  ├─ core/
│  │  ├─ __init__.py              # 공개 API: new_game, preview_week, validate_action, run_week
│  │  ├─ errors.py                # ConfigError, ActionValidationError, InvariantViolation
│  │  ├─ money.py                 # KRW 정수 연산, 반올림 규칙, VAT 분리 함수
│  │  ├─ rng.py                   # (seed, week, stream) → random.Random 결정론적 스트림
│  │  ├─ config/
│  │  │  ├─ models.py             # 설정의 frozen dataclass 표현
│  │  │  └─ loader.py             # dict → Config 변환, 검증, metric/effect 이름 실존 확인, config_hash
│  │  ├─ state/
│  │  │  ├─ company.py            # CompanyState 및 하위 상태
│  │  │  ├─ ledger.py             # CashLedger, LedgerEntry, ScheduledCashFlow
│  │  │  ├─ inventory.py          # InventoryLot, PurchaseOrder
│  │  │  ├─ action.py             # WeeklyAction, TimeAllocation, PurchaseOrderRequest, DecisionResponse
│  │  │  ├─ events.py             # EventInstance, PendingDecision, Modifier
│  │  │  ├─ report.py             # WeekReport, WeekPreview, WeekMetrics
│  │  │  └─ serde.py              # to_dict/from_dict, canonical JSON, state_hash
│  │  ├─ systems/                 # 각 파일 = 하나의 도메인 규칙. 서로 직접 호출하지 않고 engine이 순서대로 호출
│  │  │  ├─ cashflow.py           # post(), schedule(), settle_due(), check_bankruptcy()
│  │  │  ├─ tax.py                # 매출세액·매입세액 누적, 납부액 산출
│  │  │  ├─ procurement.py        # 발주 생성, 선금/잔금 스케줄, 지연 적용, 입고
│  │  │  ├─ inventory.py          # FIFO 출고, 검수 처리, 폐기
│  │  │  ├─ time_budget.py        # 가용 시간, 강제 운영/CS 시간, 재배분
│  │  │  ├─ marketing.py          # 애드스톡, 인지도
│  │  │  ├─ demand.py             # B2C 수요 기대값 및 노이즈
│  │  │  ├─ b2b.py                # 파이프라인, 계약 성사, 계약 납품
│  │  │  ├─ sales.py              # 판매 확정, 매출/미수금/부가세/수수료 기록
│  │  │  ├─ quality.py            # 로트 불량률, 출고 불량 수
│  │  │  ├─ customer.py           # CS 티켓, 백로그, 평점
│  │  │  ├─ automation.py         # 누적 시간, 레벨, 절감률
│  │  │  └─ modifiers.py          # 활성 모디파이어 합성·만료
│  │  ├─ events/
│  │  │  ├─ metrics.py            # 조건식에서 쓰는 지표 레지스트리 (닫힌 목록)
│  │  │  ├─ conditions.py         # 구조화 조건 평가기 (eval 금지)
│  │  │  ├─ expressions.py        # LinearExpr 평가 (상수 + Σ coef·metric)
│  │  │  ├─ effects.py            # Effect 타입별 핸들러 레지스트리
│  │  │  └─ engine.py             # 트리거 평가, 충돌 해결, 선택지 해소, 지연 이벤트 큐
│  │  ├─ engine.py                # run_week 파이프라인 오케스트레이션 (유일한 순서 정의 장소)
│  │  ├─ preview.py               # preview_week: 의사결정 전 확정 정보 계산 (순수)
│  │  ├─ forecast.py              # 향후 N주 확정 현금흐름 예측 (순수)
│  │  ├─ validation.py            # validate_action
│  │  ├─ scoring.py               # 순자산, 발생주의 손익, CCC 지표
│  │  └─ ports/
│  │     ├─ repository.py         # RunRepository ABC (스냅샷 저장/조회)
│  │     └─ narrative.py          # NarrativePort ABC (AI 어댑터 인터페이스)
│  ├─ services/
│  │  ├─ game_service.py          # 새 게임, 턴 진행, 저장 (core + repository 조합)
│  │  ├─ replay_service.py        # 특정 주 되감기 → 분기 생성, 재현 검증
│  │  ├─ postmortem_service.py    # 파산 원인 체인, 주요 지표 시계열 분석
│  │  ├─ batch_runner.py          # 스크립트 봇으로 다중 시드 일괄 실행 (밸런스 검증)
│  │  └─ bots.py                  # PassiveBot, RecklessBot, BalancedBot 전략
│  ├─ adapters/
│  │  ├─ persistence/sqlite_repo.py   # sqlite3 기반 RunRepository 구현
│  │  └─ ai/
│  │     ├─ template_narrator.py      # API 키 없이 동작하는 템플릿 기반 NarrativePort (기본값)
│  │     └─ gemini_narrator.py        # Phase 3. google-genai SDK 사용
│  └─ interfaces/
│     ├─ cli/main.py              # 대화형 CLI (new / play / status / rewind / report)
│     └─ web/app.py               # Phase 2 대시보드
├─ tests/
│  ├─ fixtures/                   # 테스트 전용 축소 시나리오 (VAT 0, 노이즈 0 등)
│  ├─ unit/                       # systems/* 단위 테스트
│  ├─ integration/                # run_week 다주차 시나리오, 흑자 도산, 결정론
│  └─ architecture/               # import 허용목록, 매직넘버 린트
└─ runs/                          # (gitignore) 실행 산출물. runs/YYYY-MM-DD/<run_id>/sim.sqlite
```

### 1.3 Core 공개 API (시그니처 수준)

```python
def new_game(config: Config, seed: int, run_id: str) -> CompanyState
def preview_week(state: CompanyState, config: Config) -> WeekPreview
def validate_action(state: CompanyState, action: WeeklyAction, config: Config) -> list[ValidationIssue]
def run_week(state: CompanyState, action: WeeklyAction, config: Config) -> WeekResult
#   WeekResult = (new_state: CompanyState, report: WeekReport,
#                 ledger_entries: list[LedgerEntry], event_log: list[EventLogEntry])
```

- `run_week`는 **순수 함수**다. 입력 `state`를 변경하지 않고(deep copy 후 작업) 새 상태를 반환한다.
- 출력은 `(state, action, config)`만으로 완전히 결정된다. 시계·환경변수·파일·네트워크 접근 없음.

---

## 2. 핵심 데이터 모델

### 2.1 공통 규칙

| 항목 | 규칙 |
|---|---|
| 금액 | `int` (원 단위). float 금액 금지. 비율 곱셈 후 `money.krw(x)`로 단일 반올림(ROUND_HALF_UP) |
| 비율·계수 | `float` |
| 시간 | 입력은 `int` 시간, 내부 유효 시간은 `float` |
| 수량 | `int` (개). 기대값 계산 결과는 `money.units(x)`로 반올림 |
| 주차 | `int`. 0 = 게임 시작 전 상태, 1..52 = 진행 주차 |
| 식별자 | 결정론적 문자열 (`po-0007`, `lot-0007`, `defect_surge#14`). uuid 금지 |
| 컬렉션 | `list`(순서 보장) 또는 `dict`(삽입 순서). `set` 순회 금지 |

### 2.2 CompanyState

```python
class RunStatus(Enum): RUNNING, BANKRUPT, COMPLETED

@dataclass
class CompanyState:
    # 메타
    run_id: str
    scenario_id: str
    config_hash: str               # 설정 변경 시 리플레이 차단용
    engine_version: str
    seed: int
    week: int                      # 마지막으로 완료된 주차 (0..52)
    status: RunStatus
    bankruptcy: BankruptcyInfo | None

    # 재무
    ledger: CashLedger             # 현금 잔고 + 정산/지급 스케줄 큐
    pnl: PnlAccumulator            # 발생주의 누적 손익 (흑자 도산 비교용)
    vat: VatState

    # 운영
    price: int                     # 현재 판매가 (VAT 포함)
    inventory: list[InventoryLot]
    purchase_orders: list[PurchaseOrder]
    b2b: B2BState
    quality: QualityState
    customer: CustomerState
    marketing: MarketingState
    automation: AutomationState
    market: MarketState
    last_week_ops: OpsCarryover    # 다음 주 강제 시간 산출용 (전주 출고량 등)

    # 이벤트
    modifiers: list[Modifier]
    pending_decisions: list[PendingDecision]
    scheduled_events: list[ScheduledEvent]     # spawn_event 지연 발동 큐
    event_stats: dict[str, EventStat]          # event_id → 발동 횟수, 마지막 발동 주
    flags: dict[str, FlagValue]                # 이벤트가 설정하는 상태 플래그

    # 롤링 지표
    history: list[WeekMetrics]     # 최근 balance.history_window(기본 8)주

@dataclass
class BankruptcyInfo:
    week: int
    phase: str                     # "MANDATORY_OUTFLOW" | "DECISION" | "EVENT" ...
    cause_entry_type: EntryType    # 파산을 일으킨 마지막 출금 유형
    cash_after: int                # 음수
```

하위 상태.

```python
@dataclass
class PnlAccumulator:              # 모두 VAT 제외 금액, 누적
    revenue_net: int
    cogs: int
    platform_fees: int
    shipping: int
    ad_spend: int
    fixed_costs: int
    refunds_net: int
    write_offs: int
    event_costs: int
    def operating_profit(self) -> int

@dataclass
class VatState:
    output_vat_accrued: int        # 미납 매출세액
    input_vat_accrued: int         # 미공제 매입세액
    paid_history: list[tuple[int, int]]    # (week, amount)

@dataclass
class QualityState:
    uninspected_sold_cum: int
    defects_shipped_cum: float

@dataclass
class CustomerState:
    rating: float                  # 1.0 ~ 5.0
    review_count: int
    cs_backlog: int                # 미처리 CS 티켓
    cs_backlog_age_weeks: int      # 백로그가 임계치 이상으로 유지된 연속 주

@dataclass
class MarketingState:
    adstock: float                 # 원 단위 누적 광고 효과량
    awareness: float               # 0 ~ awareness_max

@dataclass
class AutomationState:
    hours_cum: float
    level: int                     # 0..len(thresholds)
    saving_rate: float             # 운영·CS 필수 시간 절감률 (영구)

@dataclass
class MarketState:
    competitor_count_base: int
    competitor_price_index_base: float     # 1.0 = 기준 시장가

@dataclass
class B2BState:
    pipeline: float
    contracts: list[B2BContract]

@dataclass
class B2BContract:
    contract_id: str
    start_week: int
    end_week: int
    qty_per_week: int
    unit_price_net: int            # VAT 별도
    payment_lag_weeks: int
    shortfall_strikes: int
    status: str                    # ACTIVE | CANCELLED | DONE

@dataclass
class OpsCarryover:
    units_shipped: int             # 전주 B2C+B2B 출고량
```

### 2.3 CashLedger / 정산 스케줄 큐

```python
class EntryType(Enum):
    SETTLEMENT_IN, B2B_SETTLEMENT_IN, FIXED_COST, VAT_PAYMENT, VAT_REFUND,
    PO_DEPOSIT, PO_BALANCE, SHIPPING, AD_SPEND, REFUND_OUT,
    EVENT_COST, EVENT_GAIN, SCRAP_CREDIT, AUTOMATION_SUBSCRIPTION

class FlowClass(Enum):
    INFLOW          # 입금
    MANDATORY       # 강제 출금 → 음수 시 즉시 파산
    VOLUNTARY       # 자발적 출금 → 사전 검증으로 거부

@dataclass(frozen=True)
class LedgerEntry:
    seq: int                       # 런 전체 단조 증가
    week: int
    phase: str                     # 파이프라인 단계명
    type: EntryType
    amount: int                    # 부호 있음 (+입금, −출금)
    balance_after: int
    ref_id: str | None             # po-0003, sale-0012-b2c, defect_surge#14 ...
    memo: str

@dataclass
class ScheduledCashFlow:
    flow_id: str
    created_week: int
    due_week: int
    amount: int                    # 부호 있음
    type: EntryType
    flow_class: FlowClass
    ref_id: str
    offsettable: bool              # 환불 시 상계 가능한 미수금 여부

@dataclass
class CashLedger:
    cash: int
    next_seq: int
    schedule: list[ScheduledCashFlow]      # (due_week, flow_id) 정렬 유지
    week_entries: list[LedgerEntry]        # 당주 분개만 상태에 보관, 전체는 DB에 저장
```

불변식 (InvariantViolation으로 검사).

- `cash`는 `cashflow.post()`를 통해서만 변경된다.
- `cash == 직전 주 cash + Σ week_entries.amount`
- `schedule`의 모든 `due_week >= state.week + 1` (미처리 과거 항목 없음)
- 미수금 합계 = `Σ amount for schedule if type in {SETTLEMENT_IN, B2B_SETTLEMENT_IN}`

### 2.4 InventoryLot / PurchaseOrder

```python
@dataclass
class PurchaseOrder:
    po_id: str
    supplier_id: str
    ordered_week: int
    qty: int
    unit_cost_net: int             # VAT 별도, 볼륨 할인 반영 후
    total_net: int
    total_vat: int
    deposit_amount: int            # (total_net + total_vat) × deposit_ratio
    balance_amount: int            # 나머지
    arrival_week: int              # ordered_week + lead_time + Σ 지연
    status: str                    # OPEN | RECEIVED | SPLIT
    delay_weeks: int
    negotiated_ref: str | None     # Phase 3 협상 결과 참조

@dataclass
class InventoryLot:
    lot_id: str
    po_id: str | None              # 초기 재고는 None
    received_week: int
    unit_cost_net: int
    latent_defect_rate: float      # 입고 시 확정 (공장 기본값 × 모디파이어)
    qty_uninspected: int
    qty_inspected_ok: int          # 검수 통과 재고
    qty_scrapped: int              # 검수 중 발견되어 폐기된 수량
```

- 판매 가능 재고 = `Σ (qty_uninspected + qty_inspected_ok)`
- 출고 순서. 로트 FIFO, 로트 내에서는 `sell_inspected_first`(기본 true) 설정에 따름.

### 2.5 WeeklyAction (대표 의사결정 입력)

```python
@dataclass(frozen=True)
class TimeAllocation:
    qa: int
    cs: int
    marketing: int
    b2b: int
    automation: int

@dataclass(frozen=True)
class PurchaseOrderRequest:
    supplier_id: str
    qty: int
    negotiated_terms: NegotiatedTerms | None   # Phase 3 전용, 범위 검증됨

@dataclass(frozen=True)
class DecisionResponse:
    instance_id: str               # "defect_surge#14"
    choice_id: str                 # "recall" | "replace" | "ignore"

@dataclass(frozen=True)
class WeeklyAction:
    week: int                      # state.week + 1 과 일치해야 함
    time: TimeAllocation
    price: int | None              # None = 유지
    ad_budget: int                 # 0 이상
    purchase_orders: tuple[PurchaseOrderRequest, ...]
    decisions: tuple[DecisionResponse, ...]
```

검증 규칙 (`validate_action`).

| 코드 | 규칙 |
|---|---|
| V01 | `week == state.week + 1`, `state.status == RUNNING` |
| V02 | 각 시간 ≥ 0, `Σ time ≤ preview.allocatable_hours` |
| V03 | `price`가 `[min_price, max_price]` 범위이고 `price_step` 배수 |
| V04 | 발주 수량 ≥ MOQ, 존재하는 supplier_id |
| V05 | `Σ PO 선금 + ad_budget ≤ preview.cash_after_mandatory + 선택지 확정 현금효과` (자발적 지출 한도) |
| V06 | `decisions`는 미결 PendingDecision의 instance_id와 유효 choice_id만 허용 (누락 시 경고 후 기본 선택). 단, D2 확정에 따라 잔고로 실행 가능한 선택지가 1개 이상 있으면 잔고 음수를 초래하는 선택지는 사전 차단하며, 어떤 선택지를 골라도 잔고가 음수가 되는 불가피 상황에서는 선택을 허용하고 S6a/B2에서 즉시 파산 판정한다 |

### 2.6 EventDefinition 및 런타임 이벤트 모델

```python
@dataclass(frozen=True)
class EventDefinition:
    id: str
    name: str
    category: str                  # quality | market | supply | channel | cs
    priority: int                  # 높을수록 먼저 평가
    exclusive_group: str | None    # 같은 주에 같은 그룹은 1개만 발동
    cooldown_weeks: int
    max_occurrences: int | None
    min_week: int
    trigger: Condition             # 구조화 조건 트리
    hazard: HazardSpec             # 조건 충족 시 주간 발동 확률
    on_fire: tuple[Effect, ...]    # 발동 즉시 효과
    decision: DecisionSpec | None

@dataclass(frozen=True)
class HazardSpec:
    base: float
    terms: tuple[LinearTerm, ...]  # p = clamp(base + Σ coef·metric, 0, cap)
    cap: float

@dataclass(frozen=True)
class DecisionSpec:
    deadline_weeks: int            # 1 = 다음 주 행동에서 반드시 응답
    default_choice: str
    choices: tuple[ChoiceSpec, ...]

@dataclass(frozen=True)
class ChoiceSpec:
    id: str
    label: str
    effects: tuple[Effect, ...]

# Condition = All(list) | Any(list) | Not(Condition) | Leaf(metric, op, value)
# Effect = 판별 필드 "type"을 가진 tagged union (§5.4 목록)

@dataclass
class EventInstance:               # 이벤트 로그 + 미결 관리
    instance_id: str
    event_id: str
    fired_week: int
    status: str                    # FIRED | PENDING_DECISION | RESOLVED | SUPPRESSED
    choice_id: str | None
    resolved_week: int | None

@dataclass
class PendingDecision:
    instance_id: str
    event_id: str
    deadline_week: int
    choices: list[str]
    default_choice: str

@dataclass
class Modifier:
    modifier_id: str
    source: str                    # instance_id
    target: str                    # 등록된 모디파이어 키 (예: "demand.mult")
    op: str                        # "mul" | "add"
    value: float
    start_week: int
    end_week: int | None           # None = 영구
```

모디파이어 합성 규칙. `effective(target) = (base + Σ add) × Π mul`. 등록된 키 목록 (닫힌 목록).

| 키 | 기본값 출처 | 용도 |
|---|---|---|
| `demand.mult` | 1.0 | 전체 B2C 수요 배수 |
| `demand.elasticity_mult` | 1.0 | 가격 탄력성 배수 |
| `quality.defect_mult` | 1.0 | 신규·기존 로트 불량률 배수 |
| `market.competitor_count` | 상태 base | 경쟁자 수 |
| `market.competitor_price_index` | 상태 base | 경쟁 가격 지수 |
| `time.weekly_hours_delta` | 0 | 가용 시간 증감 (이벤트 시간 잠금) |
| `channel.settlement_lag_delta` | 0 | 신규 매출 정산 지연 추가 주 |
| `cs.ticket_mult` | 1.0 | CS 발생률 배수 |

### 2.7 WeekMetrics / WeekReport / WeekPreview

```python
@dataclass
class WeekMetrics:                 # history 롤링 윈도우 원소
    week: int
    demand_b2c: int
    sold_b2c: int
    sold_b2b: int
    lost_sales: int
    uninspected_sold: int
    defects_shipped: float
    revenue_gross: int
    ad_spend: int
    ad_wasted: int
    cs_tickets_new: int
    forced_hours: float

@dataclass
class WeekPreview:                 # 의사결정 전 확정 정보
    week: int
    cash_start: int
    scheduled_inflows: int
    mandatory_outflows: list[tuple[EntryType, int]]
    cash_after_mandatory: int
    will_bankrupt_before_decision: bool
    arrivals: list[str]            # 이번 주 입고될 po_id
    sellable_stock_after_arrival: int
    hours_total: float
    forced_ops_hours: float
    forced_cs_hours: float
    allocatable_hours: float
    pending_decisions: list[PendingDecision]
    cash_forecast_6w: list[tuple[int, int]]    # (week, 확정 흐름만 반영한 예상 잔고)

@dataclass
class WeekReport:
    week: int
    status: RunStatus
    cash_start: int
    cash_end: int
    operating_profit_week: int
    operating_profit_cum: int
    receivables_end: int
    inventory_units_end: int
    effective_hours: TimeAllocation(float)
    hours_reduced_by_force: dict[str, float]
    demand: DemandBreakdown        # 각 승수(P, R, C, S, M)와 노이즈
    sales: SalesBreakdown
    roas: float | None
    marginal_roas: float | None
    rating_start: float
    rating_end: float
    events_fired: list[str]
    events_suppressed: list[str]
    warnings: list[str]            # 광고 자동중지, 자발 지출 트림 등
    narrative_requests: list[NarrativeRequest]  # UI가 AI 어댑터에 넘길 요청 (core는 호출하지 않음)
```

### 2.8 영속화 스키마 (SQLite, adapters 계층)

```sql
-- 실행(분기 포함) 메타
CREATE TABLE runs (
  run_id TEXT PRIMARY KEY, parent_run_id TEXT, branch_week INTEGER,
  created_at TEXT, seed INTEGER, scenario_id TEXT, config_hash TEXT,
  config_json TEXT, engine_version TEXT, status TEXT
);
CREATE TABLE snapshots (run_id TEXT, week INTEGER, state_json TEXT, state_hash TEXT,
  PRIMARY KEY (run_id, week));
CREATE TABLE actions (run_id TEXT, week INTEGER, action_json TEXT, PRIMARY KEY (run_id, week));
CREATE TABLE ledger_entries (run_id TEXT, seq INTEGER, week INTEGER, phase TEXT, type TEXT,
  amount INTEGER, balance_after INTEGER, ref_id TEXT, memo TEXT, PRIMARY KEY (run_id, seq));
CREATE TABLE event_log (run_id TEXT, week INTEGER, instance_id TEXT, event_id TEXT,
  status TEXT, choice_id TEXT, effects_json TEXT);
CREATE TABLE weekly_metrics (run_id TEXT, week INTEGER, metrics_json TEXT, report_json TEXT,
  PRIMARY KEY (run_id, week));
CREATE TABLE narratives (run_id TEXT, week INTEGER, request_hash TEXT, provider TEXT,
  response_json TEXT, PRIMARY KEY (run_id, week, request_hash));   -- Phase 3 캐시
```

- `state_hash = sha256(canonical_json(state))` (sort_keys, 구분자 고정, float는 `repr`).
- 저장 위치는 `runs/YYYY-MM-DD/<run_id>/sim.sqlite` + 사용한 설정 사본 `config_snapshot.json`.
- **되감기(Replay)** = `snapshots(run_id, k)`를 읽어 `parent_run_id=run_id, branch_week=k`인 새 런 생성. 원본은 불변.
- **재현 검증** = 주차 0 스냅샷 + `actions` 재적용 → 모든 주차 `state_hash` 일치 확인.

---

## 3. 1턴(`run_week`) 실행 파이프라인

### 3.1 순서도

```mermaid
flowchart TD
    S0["S0 사전검증<br/>status, week, action 구조"] --> S1["S1 주차 개시<br/>week+=1, RNG 스트림 파생, 모디파이어 만료"]
    S1 --> S2["S2 입금<br/>due_week==week 인 INFLOW 정산"]
    S2 --> S3["S3 강제 출금<br/>고정비 → 만기 지급금(배송비 등) → PO 잔금 → 부가세(26·52주)"]
    S3 --> B1{"파산 판정 #1<br/>cash < 0 ?"}
    B1 -- 예 --> END["S14 스냅샷 저장<br/>status=BANKRUPT"]
    B1 -- 아니오 --> S5["S5 입고<br/>도착 PO → InventoryLot 생성"]
    S5 --> S6["S6 의사결정 반영<br/>a 이벤트 선택지 해소 → b 가격 → c 발주 선금 → d 광고비"]
    S6 --> B2{"파산 판정 #2<br/>(선택지 비용)"}
    B2 -- 예 --> END
    B2 -- 아니오 --> S7["S7 시간 예산 확정<br/>강제 운영·CS 차감 → 재배분 → 유효시간"]
    S7 --> S8["S8 검수 처리<br/>QA 시간 → 로트 검수/폐기"]
    S8 --> S9["S9 수요 연산<br/>애드스톡·인지도 갱신 → B2C 수요, B2B 성사"]
    S9 --> S10["S10 판매 확정<br/>B2B/B2C 배분, FIFO 출고, 매출·미수금·VAT·수수료·배송비 스케줄"]
    S10 --> S11["S11 사후 상태 갱신<br/>불량 출고 → CS 티켓/백로그 → 평점 → 자동화 → history"]
    S11 --> S12["S12 이벤트 트리거<br/>지연 이벤트 + 조건 이벤트 일괄 평가 → on_fire 효과"]
    S12 --> B3{"파산 판정 #3"}
    B3 -- 예 --> END
    B3 -- 아니오 --> S13["S13 종료 판정<br/>week==52 → COMPLETED, 미결 선택지 기본값 처리, 최종 순자산"]
    S13 --> END
```

### 3.2 단계별 상세

| 단계 | 처리 | 현금 분류 | 비고 |
|---|---|---|---|
| S0 | `validate_action` 재실행. 구조적 오류(V01~V04)면 `ActionValidationError` raise | - | UI 검증을 우회해도 엔진이 방어 |
| S1 | `week += 1`. `rng = RngFactory(seed)`. `end_week < week`인 모디파이어 제거 | - | |
| S2 | `schedule`에서 `due_week == week AND flow_class == INFLOW` 항목을 `flow_id` 순으로 `post` | INFLOW | 미수금 → 현금 |
| S3 | ① 고정비 합계 ② `due_week == week`인 MANDATORY 스케줄(배송비, 이벤트 분할 페널티) ③ `arrival_week == week`인 PO 잔금 ④ `week ∈ vat.payment_weeks`이면 부가세 납부 | MANDATORY | 항목별 분개 기록, 판정은 단계 끝에서 1회 (원인 = 음수 전환 시점의 entry) |
| B1 | `cash < bankruptcy.threshold(=0)`이면 `BANKRUPT`. 이후 단계 생략 후 S14 | - | |
| S5 | 도착 PO마다 `InventoryLot` 생성. `latent_defect_rate = supplier.base_defect_rate × effective(quality.defect_mult) × lot_noise` | - | lot_noise는 스트림 `lot:<po_id>` |
| S6a | PendingDecision 해소. 응답 없거나 기한 도래 시 `default_choice`. 효과 적용 순서 = (fired_week, priority desc, instance_id) | 효과 내 cash는 MANDATORY | 선택한 결과의 비용은 강제 |
| S6b | 가격 변경 반영 | - | 이미 생성된 미수금은 판매 당시 가격 유지 |
| S6c | 발주 생성. 선금 `post`, 잔금은 `arrival_week`에 MANDATORY 스케줄 등록 | VOLUNTARY | 잔액 부족 시 해당 PO 거부 + warning (확률적 선택지 결과로 V05 예측이 빗나간 경우만 발생) |
| S6d | 판매가능 재고 0 이고 `ads.auto_pause_on_stockout`이면 광고 미집행. 아니면 `post(-ad_budget)` | VOLUNTARY | 잔액 부족 시 가능한 만큼 축소 |
| B2 | 파산 판정 | - | |
| S7 | §4.6 공식으로 강제 시간 산출 및 재배분 | - | |
| S8 | 유효 QA 시간 → 검수 수량, 발견 불량 폐기, 공장 크레딧 스케줄 | INFLOW(크레딧) | |
| S9 | 애드스톡·인지도 갱신 후 수요 기대값 λ, 노이즈 적용. B2B 파이프라인 갱신·계약 성사 판정 | - | 스트림 `demand`, `b2b` |
| S10 | 재고 배분 (`fulfillment_priority`). 매출 인식, 미수금 스케줄(`week + lag + settlement_lag_delta`), 매출세액 누적, 수수료, 배송비 MANDATORY 스케줄(`week + shipping_payment_lag`) | 스케줄만 생성 | 판매 자체는 당주 현금 변동 없음 |
| S11 | 불량 출고 → CS 티켓 → 백로그 처리 → 리뷰·평점 → 자동화 누적/레벨업 → `history` push → `last_week_ops` 갱신 | - | |
| S12 | §3.4 알고리즘 | 효과 내 cash는 MANDATORY | 효과마다 즉시 판정 |
| S13 | `week == 52`이면 미결 선택지 기본값 적용 후 `COMPLETED`, `scoring.net_worth` 기록 | - | |
| S14 | `WeekResult` 반환. 저장은 services가 repository로 수행 (core는 I/O 없음) | - | |

### 3.3 왜 요구 순서와 일부 다른가

요구 순서(입금 → 고정비/세금 → 파산 → 의사결정 → 수요/판매 → 이벤트 → 스냅샷)는 그대로 유지한다. 추가한 것은 세 가지뿐이다.

1. **S5 입고**를 의사결정 직전에 둔다. 대표가 입고 수량을 보고 가격·광고를 정할 수 있어야 하기 때문이다.
2. **S6 직후, S12 직후 파산 판정**을 추가한다 (H1).
3. **S7~S8(시간·검수)** 을 수요 연산 앞에 둔다. 검수 결과가 당주 판매 로트의 불량률을 결정하기 때문이다.

### 3.4 이벤트 평가 알고리즘 (S12)

```text
frozen = S11 종료 시점 상태의 읽기 전용 뷰      # 모든 조건은 동일 스냅샷 기준 → 평가 순서 무관
fired_groups = {}, fired_count = 0

1) 지연 이벤트: scheduled_events 중 fire_week == week 인 것 → 트리거·확률 생략, 캡은 카운트만
2) 후보 = [e for e in events
           if week >= e.min_week
           and not on_cooldown(e) and occurrences(e) < e.max_occurrences
           and not has_pending_decision(e.id)
           and eval(e.trigger, frozen)]
3) 후보 정렬: (priority desc, id asc)
4) 각 후보 e에 대해:
     u = rng.stream(week, "event:" + e.id).random()     # 이벤트별 독립 스트림
     p = clamp(e.hazard.base + Σ coef·metric(frozen), 0, e.hazard.cap)
     if u >= p: continue
     if e.exclusive_group in fired_groups or fired_count >= max_events_per_week:
         log SUPPRESSED; continue        # 쿨다운 미적용, 다음 주 재평가 가능
     apply(e.on_fire) — 효과 1개마다 cash 변동 시 파산 판정, 파산이면 즉시 중단
     if e.decision: pending_decisions.append(...)
     fired_groups.add(group); fired_count += 1; event_stats 갱신
```

---

## 4. 핵심 비즈니스 연산 공식 초안

모든 기호의 값은 `balance.json` 또는 `scenario.json`에서 온다. 괄호 안은 제안 기본값.

### 4.1 마케팅 (애드스톡 · 인지도)

```text
ad_eff_t   = 실제 집행 광고비 (VAT 제외)
A_t        = ad_eff_t + δ_ad · A_{t-1}                          δ_ad = ad_carryover (0.5)
U_ad,t     = U_max · (1 − exp(−A_t / K_ad))                    U_max = ad_max_units (80/주), K_ad = ad_saturation_spend (500,000원)

aw_t = clamp( aw_{t-1}·(1 − δ_aw)
              + m_coef · h_mkt^α_mkt
              + wom_coef · sold_{t-1} / D_base ,  0, aw_max )
       δ_aw = awareness_decay (0.08), m_coef (0.015), α_mkt (0.7), wom_coef (0.01), aw_max (1.5)
```

- 시간 투입은 `h^0.7`로 체감한다. 10시간 → 5.0, 20시간 → 8.1 단위.
- 애드스톡 덕분에 광고를 끊어도 효과가 몇 주 잔존한다.

### 4.2 가격 탄력성 및 B2C 수요

```text
ref_price_t = market_ref_price · effective(market.competitor_price_index)
ε_t         = ε_base · effective(demand.elasticity_mult)                   ε_base (1.8)
P_t         = clamp(price_t / ref_price_t, r_min, r_max) ^ (−ε_t)          r_min 0.5, r_max 2.0

trust_t     = τ_min + (1 − τ_min) · min(1, review_count / N_trust)         τ_min 0.6, N_trust 50
R_t         = exp(k_r · (rating_t − rating_pivot)) · trust_t               k_r 0.8, pivot 4.3
C_t         = 1 / (1 + c_share · effective(market.competitor_count))       c_share 0.15
S_t         = seasonality[week]                                            기본 전부 1.0
M_t         = effective(demand.mult)

λ_t = (D_base · (1 + aw_t) + U_ad,t) · P_t · R_t · C_t · S_t · M_t          D_base (40/주)
D_t = max(0, round(λ_t · exp(σ·z − σ²/2)))     z ~ N(0,1) 스트림 "demand", σ = demand_noise_sigma (0.2)
```

- `exp(σz − σ²/2)`는 평균 1인 로그정규 노이즈라 기대 수요를 왜곡하지 않는다.
- 탄력성 1.8이면 가격 10% 인상 시 수요 약 16% 감소, 매출액 약 8% 감소. 단, 단위 마진 증가로 이익은 늘 수 있는 구간이 존재한다.

### 4.3 판매 확정, 품절, 광고 낭비

```text
stock      = 판매 가능 재고 (S8 이후)
b2b_need   = Σ active contract.qty_per_week
fulfillment_priority = "b2b_first" (기본) | "b2c_first"
b2b_ship   = min(b2b_need, stock)                       (b2b_first 기준)
sold_b2c   = min(D_t, stock − b2b_ship)
lost       = D_t − sold_b2c

ad_share       = U_ad,t / (D_base·(1+aw_t) + U_ad,t)
ad_attr_units  = sold_b2c · ad_share
ROAS_t         = ad_attr_units · price_t / ad_spend_gross_t
marginal_ROAS  = price_t · P·R·C·S·M · (U_max / K_ad) · exp(−A_t / K_ad)    # 원당 추가 매출, 체감 확인용
ad_wasted_t    = ad_spend_t · (lost / D_t)        # 품절로 놓친 수요 비율만큼 낭비로 집계 (D_t > 0일 때)
```

### 4.4 매출·정산·수수료 (B2C)

```text
gross        = price · sold_b2c                      # VAT 포함
output_vat   = gross · vat_rate / (1 + vat_rate)
revenue_net  = gross − output_vat
fee          = gross · platform_fee_rate             (0.108)
fee_vat      = fee · vat_rate  (fee_rate_excludes_vat = true일 때)
receivable   = gross − fee − fee_vat  → due_week = week + settlement_lag_weeks(3) + settlement_lag_delta
shipping     = sold_b2c · fulfillment_shipping_cost_per_unit_net(4,500) · (1 + vat_rate) → due_week = week + shipping_payment_lag(1), MANDATORY  # D4: 3PL 물류+택배 변동비
COGS         = Σ (출고 로트 unit_cost_net × 수량)    # FIFO
주간 영업이익(D1) = revenue_net − COGS − platform_fees_net − shipping_net − ad_spend_net − fixed_costs_net − refunds_net − write_offs − event_costs_net  # 반드시 VAT 제외 순매출·순비용 기준
```

B2B는 `gross = unit_price_net · qty · (1 + vat_rate)`, 수수료 0, `due_week = week + contract.payment_lag_weeks` (기본 6).

### 4.5 품질 · 검수 · 불량

```text
inspect_capacity  = h_qa / qa_hours_per_unit                 (0.02h/개 = 시간당 50개)
검수 대상         = 미검수 재고를 로트 FIFO 순으로 inspect_capacity 만큼
found_defects     = inspected · d_lot · catch_eff             catch_eff (0.85)
→ 폐기 수량 qty_scrapped += found_defects, 원가는 write_offs
→ 공장 크레딧 = found · unit_cost_net · factory_credit_ratio(0.5), due_week = week + 2 (INFLOW)

d_lot (잠재 불량률)    = base_defect_rate(0.03) · effective(quality.defect_mult) · lot_noise
잔존 불량률 (출고 시)
  검수 통과분   = d_lot · (1 − catch_eff) / (1 − d_lot · catch_eff)
  미검수분      = d_lot
defects_shipped_t = Σ 출고수량_i × 잔존불량률_i
uninspected_ratio_4w = Σ uninspected_sold (4주) / max(1, Σ sold (4주))
```

"검수 부족 + 판매량 돌파 → 불량 폭증"은 공식이 아니라 **이벤트**(`defect_surge`)가 `quality.defect_mult` 모디파이어를 올리는 방식으로 표현한다. 공식은 평시 품질, 이벤트는 임계 붕괴를 담당한다.

### 4.6 시간 예산 (주 50시간)

```text
H_total   = weekly_hours(50) + effective(time.weekly_hours_delta)
s         = automation.saving_rate
H_ops     = (ops_fixed_hours(5) + ops_hours_per_unit(0.0) · units_shipped_{t-1}) · (1 − s)   # D4: 포장·출고는 3PL 위탁 기본(hours_per_unit=0.0)
H_cs_req  = cs_backlog_{start} · hours_per_ticket(0.25) · (1 − s)
H_cs_forced = min(H_cs_req · cs_forced_ratio(1.0), cs_forced_cap(30))
allocatable = max(0, H_total − H_ops)                      # 대표가 배분 가능한 총량 (V02)

재배분:
  if alloc.cs < H_cs_forced:
      deficit = H_cs_forced − alloc.cs
      나머지 4개 항목(qa, marketing, b2b, automation)에서 deficit 만큼 감액
        - "proportional"(기본): 각 항목 배분 비율대로 감액
        - "priority": force_reduction_order 순서대로 0이 될 때까지 감액
      eff.cs = H_cs_forced
  if 4개 항목 합 < deficit: eff 전부 0, eff.cs = allocatable (강제 상한)
```

`H_ops`·`H_cs_forced`는 전주 값으로만 계산되므로 `preview_week`가 의사결정 전에 정확히 보여준다.

### 4.7 CS · 평점

```text
tickets_new = (sold · cs_rate(0.03) + defects_shipped · cs_per_defect(1.0)) · effective(cs.ticket_mult) + 이벤트 추가분
capacity    = eff.cs / (hours_per_ticket · (1 − s))
resolved    = min(backlog_start, capacity)
carryover   = backlog_start − resolved                    # D4: 30시간 상한 초과분도 절대 증발하지 않고 이월
backlog_end = carryover + tickets_new
unresolved_ratio = carryover / max(1, backlog_start)
backlog_penalty  = k_cs_carry(0.005) · carryover          # D4: 이월 미처리 백로그 직접 평점 하락 페널티 (상한 max_cs_carry_penalty 0.35)

reviews_n   = sold · review_rate(0.08)                    # 실수, 누적 시 내부 float 카운터 → 표시용 int
score_t     = clamp(base_review_score(4.6)
                    − k_def(30) · defects_shipped / max(1, sold)
                    − k_cs(0.8) · unresolved_ratio, 1, 5)
W           = min(review_count, rating_memory(200)) + prior_weight(10)
rating_t    = (rating_{t-1} · W + score_t · reviews_n) / (W + reviews_n)   # sold == 0이면 리뷰 가중평균 생략
rating_t    = clamp(rating_t − min(backlog_penalty, max_cs_carry_penalty) + Σ 이벤트 rating_delta, 1, 5)
```

- `rating_memory` 상한으로 평점이 누적 평균처럼 굳지 않고 최근 품질을 반영한다.
- 불량률 5%이면 리뷰 점수가 1.5점 하락 (4.6 → 3.1).

### 4.8 자동화

```text
hours_cum += eff.automation
level = max{ i : hours_cum ≥ thresholds[i] }            thresholds (20, 60, 120)
saving_rate = savings[level]                            savings (0.10, 0.25, 0.40), 상한 0.6
레벨업 시 고정비 += subscription_weekly[level]           (0, 30,000, 50,000원) → 다음 주부터 적용
```

절감은 다음 주 S7부터 적용되고 영구적이다. 자동화에는 시간뿐 아니라 구독료라는 현금 트레이드오프가 있다.

### 4.9 B2B 영업

```text
pipeline_t = pipeline_{t-1} · (1 − b2b_decay(0.15)) + eff.b2b · leads_per_hour(1.0)
p_deal     = b2b_p_max(0.35) · (1 − exp(−pipeline_t / b2b_k(30))) · clamp(rating_t / rating_pivot, 0, 1)
성사 시 (u < p_deal, 스트림 "b2b"):
  qty_per_week = b2b_qty_range 내 균등 정수 (50~150), duration = b2b_duration_weeks (8)
  unit_price_net = round(price_net · (1 − b2b_discount(0.25)))
  pipeline_t ×= b2b_pipeline_after_deal(0.3)
납품 부족 시: 부족분 × b2b_shortfall_penalty_per_unit (2,000원) 미수금에서 상계, strikes+1, strikes ≥ 2 → 계약 해지
```

### 4.10 부가세 산출

```text
[모드 A: output_minus_input, 권장]
output_vat_accrued += 판매 매출세액 − 환불 매출세액
input_vat_accrued  += PO·배송비·수수료·광고비·과세 고정비의 매입세액 (지급 시점 인식)
납부 주(26, 52)의 S3:
  payable = floor_to(output_vat_accrued − input_vat_accrued, vat_rounding_unit(10))
  payable > 0 → VAT_PAYMENT(MANDATORY) 출금
  payable < 0 → refund_if_negative ? VAT_REFUND 스케줄(due +4주) : 다음 기간 이월
  누적값 리셋 (이월분 제외)

[모드 B: simple_output]
payable = floor_to(Σ gross_sales · vat_rate / (1 + vat_rate), 10)    # 매입세액 공제 없음
```

결정 항목 D1에서 선택한다. 종합소득세는 다음 해 5월 납부라 52주 범위 밖으로 제외한다.

### 4.11 순자산 (최종 점수) 및 흑자 도산 지표

```text
NetWorth = cash
         + Σ 미수금 (B2C + B2B)
         + Σ 판매가능재고 × unit_cost_net           # 원가 평가
         + Σ OPEN PO의 기납부 선금
         − (output_vat_accrued − input_vat_accrued)⁺
         − Σ 미래 MANDATORY 스케줄 중 이미 발생한 채무 (배송비, 확정 페널티)
         (미래 PO 잔금은 재고 수취와 맞교환이므로 차감하지 않음)

흑자도산 갭       = pnl.operating_profit_cum − (cash − initial_cash)
현금전환주기 CCC  = DIO + DSO − DPO
  DIO = 평균재고원가 / 주간COGS,  DSO = 평균미수금 / 주간순매출, DPO = 평균미지급금 / 주간매입
```

---

## 5. 설정 파일 스키마 예시

형식은 **JSON** (core가 stdlib만으로 읽기 위함). 로드 시 `loader.py`가 (1) 필수 키, (2) 범위, (3) 이벤트가 참조하는 metric·modifier·effect 이름의 실존 여부를 검증하고 실패 시 즉시 `ConfigError`를 낸다.

### 5.1 `config/scenario.json` (기본 시나리오 확정값 — D3)

```json
{
  "scenario_id": "oem_mini_hood_v1",
  "horizon_weeks": 52,
  "initial": {
    "cash": 20000000,
    "inventory": [],
    "rating": 4.3,
    "review_count": 0,
    "awareness": 0.0,
    "competitor_count": 3,
    "competitor_price_index": 1.0
  },
  "bankruptcy": { "threshold": 0 },
  "product": {
    "sku": "HOOD-MINI-01",
    "name": "탁상용 카본 필터 미니 후드",
    "initial_price": 59000,
    "price_includes_vat": true,
    "min_price": 39000,
    "max_price": 89000,
    "price_step": 500,
    "market_ref_price": 59000
  },
  "suppliers": [
    {
      "id": "factory_a",
      "unit_cost_net": 22000,
      "moq": 400,
      "lead_time_weeks": 3,
      "deposit_ratio": 0.5,
      "base_defect_rate": 0.03,
      "lot_noise_sigma": 0.25,
      "factory_credit_ratio": 0.5,
      "volume_discounts": [ { "min_qty": 1000, "discount": 0.05 }, { "min_qty": 2000, "discount": 0.10 } ]
    }
  ],
  "channel": {
    "platform_fee_rate": 0.108,
    "fee_rate_excludes_vat": true,
    "settlement_lag_weeks": 3,
    "shipping_cost_per_unit_net": 4500,
    "shipping_payment_lag_weeks": 1,
    "fee_refunded_on_return": true
  },
  "fixed_costs_weekly": [
    { "id": "warehouse_3pl_base", "amount_net": 150000, "vat_applicable": true },
    { "id": "server_saas",        "amount_net": 40000,  "vat_applicable": true },
    { "id": "bookkeeping",        "amount_net": 50000,  "vat_applicable": true },
    { "id": "misc",               "amount_net": 60000,  "vat_applicable": false }
  ],
  "vat": {
    "rate": 0.10,
    "mode": "output_minus_input",
    "payment_weeks": [26, 52],
    "rounding_unit": 10,
    "refund_if_negative": false
  },
  "time": { "weekly_hours": 50 }
}
```

단위 경제성 검산 (판매가 59,000원 기준, D1 VAT 제외 손익). 순매출 53,636 − 수수료 6,372 − 3PL 물류·택배비 4,500 − 제조 원가 22,000 = **개당 공헌이익 약 20,764원 (순매출 대비 38.7%)**. 주 고정비 30만 원을 덮으려면 주 15개 판매가 손익분기점이다. 1회 최소 발주(400개)는 공급가 880만 원 + VAT 88만 원 = **968만 원**(선금 484만 원 / 잔금 484만 원)으로 초기 자본금 2,000만 원의 48.4%를 점유한다.

### 5.2 `config/balance.json` (발췌)

```json
{
  "history_window": 8,
  "max_events_per_week": 2,
  "demand": {
    "base_weekly": 28, "elasticity": 1.8, "price_ratio_min": 0.5, "price_ratio_max": 2.0,
    "noise_sigma": 0.2, "seasonality": "flat"
  },
  "reputation": {
    "rating_pivot": 4.3, "k_rating": 0.8, "trust_min": 0.6, "trust_reviews": 50,
    "review_rate": 0.08, "base_review_score": 4.6, "k_defect": 30.0, "k_cs": 0.8,
    "k_cs_carry": 0.005, "max_cs_carry_penalty": 0.35,
    "rating_memory": 200, "prior_weight": 10
  },
  "competition": { "share_coef": 0.15 },
  "ads": {
    "carryover": 0.5, "max_units": 45, "saturation_spend": 800000,
    "auto_pause_on_stockout": true, "vat_applicable": true
  },
  "awareness": { "decay": 0.08, "mkt_coef": 0.015, "mkt_alpha": 0.7, "wom_coef": 0.01, "max": 1.5 },
  "quality": { "qa_hours_per_unit": 0.05, "catch_efficiency": 0.85, "sell_inspected_first": true },
  "cs": { "rate_per_sale": 0.04, "per_defect": 1.2, "hours_per_ticket": 0.25,
          "forced_ratio": 1.0, "forced_cap_hours": 30, "force_reduction": "proportional",
          "force_reduction_order": ["automation", "b2b", "marketing", "qa"],
          "backlog_age_threshold": 10 },
  "ops": { "fixed_hours": 5.0, "hours_per_unit": 0.0 },
  "automation": { "thresholds": [20, 60, 120], "savings": [0.10, 0.25, 0.40],
                  "saving_cap": 0.6, "subscription_weekly": [0, 30000, 50000] },
  "b2b": { "decay": 0.15, "leads_per_hour": 1.0, "p_max": 0.35, "k": 30,
           "qty_min": 30, "qty_max": 80, "duration_weeks": 8, "discount": 0.25,
           "payment_lag_weeks": 6, "pipeline_after_deal": 0.3,
           "shortfall_penalty_per_unit": 5000, "max_strikes": 2,
           "fulfillment_priority": "b2b_first" }
}
```

### 5.3 `config/events.json` 핵심 이벤트 3종

공통 구문.
- 조건 `Condition` = `{"all": [...]}` | `{"any": [...]}` | `{"not": {...}}` | `{"metric": str, "op": ">"|">="|"<"|"<="|"=="|"!=", "value": number}`
- 수식 `LinearExpr` = `{"const": number, "terms": [{"metric": str, "coef": number}]}` (eval 없음, 선형결합만 허용)

#### (1) 불량률 폭증 — 검수 누적 부족 × 판매량 돌파

```json
{
  "id": "defect_surge",
  "name": "불량률 폭증",
  "category": "quality",
  "priority": 90,
  "exclusive_group": "quality_crisis",
  "cooldown_weeks": 8,
  "max_occurrences": 2,
  "min_week": 4,
  "trigger": {
    "all": [
      { "metric": "quality.uninspected_ratio_4w", "op": ">=", "value": 0.6 },
      { "metric": "sales.units_4w", "op": ">=", "value": 140 }
    ]
  },
  "hazard": {
    "base": 0.2,
    "terms": [ { "metric": "quality.uninspected_ratio_4w", "coef": 0.5 } ],
    "cap": 0.7
  },
  "on_fire": [
    { "type": "modifier", "target": "quality.defect_mult", "op": "mul", "value": 3.0, "duration_weeks": 4 },
    { "type": "cs_tickets", "amount": { "const": 0, "terms": [ { "metric": "quality.defects_shipped_4w", "coef": 1.5 } ] } }
  ],
  "decision": {
    "deadline_weeks": 1,
    "default_choice": "ignore",
    "choices": [
      {
        "id": "recall",
        "label": "최근 4주 미검수 출고분 전량 리콜",
        "effects": [
          { "type": "refund_units", "units": { "const": 0, "terms": [ { "metric": "quality.uninspected_sold_4w", "coef": 1.0 } ] } },
          { "type": "cash", "amount": { "const": 0, "terms": [ { "metric": "quality.uninspected_sold_4w", "coef": -3000 } ] }, "entry_type": "EVENT_COST", "memo": "반품 회수 택배비" },
          { "type": "inventory_writeoff", "scope": "uninspected", "ratio": 1.0 },
          { "type": "remove_modifiers", "source": "self" },
          { "type": "time_lock", "hours": 12, "weeks": 1 },
          { "type": "rating_delta", "value": 0.1 }
        ]
      },
      {
        "id": "replace",
        "label": "불량 신고 고객만 교환",
        "effects": [
          { "type": "consume_inventory", "units": { "const": 0, "terms": [ { "metric": "quality.defects_shipped_4w", "coef": 1.0 } ] } },
          { "type": "cash", "amount": { "const": 0, "terms": [ { "metric": "quality.defects_shipped_4w", "coef": -6000 } ] }, "entry_type": "EVENT_COST", "memo": "왕복 배송비" },
          { "type": "time_lock", "hours": 8, "weeks": 1 },
          { "type": "rating_delta", "value": -0.05 }
        ]
      },
      {
        "id": "ignore",
        "label": "무대응",
        "effects": [
          { "type": "rating_delta", "value": -0.4 },
          { "type": "cs_tickets", "amount": { "const": 0, "terms": [ { "metric": "quality.defects_shipped_4w", "coef": 2.0 } ] } },
          { "type": "spawn_event", "event_id": "platform_penalty", "probability": 0.35, "delay_weeks": 2 }
        ]
      }
    ]
  }
}
```

#### (2) 카피캣 진입 — 4주 판매량 급증

```json
{
  "id": "copycat_entry",
  "name": "카피캣 경쟁자 진입",
  "category": "market",
  "priority": 70,
  "exclusive_group": "market_shock",
  "cooldown_weeks": 12,
  "max_occurrences": 2,
  "min_week": 6,
  "trigger": {
    "all": [
      { "metric": "sales.units_4w", "op": ">=", "value": 180 },
      { "metric": "sales.growth_4w", "op": ">=", "value": 1.3 },
      { "metric": "flags.copycat_active", "op": "==", "value": 0 }
    ]
  },
  "hazard": {
    "base": 0.15,
    "terms": [ { "metric": "sales.units_4w", "coef": 0.0003 } ],
    "cap": 0.6
  },
  "on_fire": [
    { "type": "modifier", "target": "market.competitor_count", "op": "add", "value": 1, "duration_weeks": 16 },
    { "type": "modifier", "target": "market.competitor_price_index", "op": "mul", "value": 0.85, "duration_weeks": 16 },
    { "type": "set_flag", "flag": "copycat_active", "value": 1, "duration_weeks": 16 }
  ],
  "decision": {
    "deadline_weeks": 1,
    "default_choice": "hold",
    "choices": [
      { "id": "price_match", "label": "가격 10% 인하 맞대응",
        "effects": [ { "type": "set_price_ratio", "ratio": 0.9 } ] },
      { "id": "ip_report", "label": "디자인권 침해 신고",
        "effects": [
          { "type": "cash", "amount": { "const": -800000, "terms": [] }, "entry_type": "EVENT_COST", "memo": "변리 비용" },
          { "type": "time_lock", "hours": 10, "weeks": 1 },
          { "type": "branch", "outcomes": [
              { "p": 0.35, "effects": [ { "type": "remove_modifiers", "source": "self" }, { "type": "set_flag", "flag": "copycat_active", "value": 0 } ] },
              { "p": 0.65, "effects": [] }
          ] }
        ] },
      { "id": "differentiate", "label": "프리미엄 패키지 리뉴얼",
        "effects": [
          { "type": "cash", "amount": { "const": -1500000, "terms": [] }, "entry_type": "EVENT_COST", "memo": "패키지 디자인·금형" },
          { "type": "modifier", "target": "demand.elasticity_mult", "op": "mul", "value": 0.8, "duration_weeks": 16 }
        ] },
      { "id": "hold", "label": "관망", "effects": [] }
    ]
  }
}
```

#### (3) 공장 납기 지연 — 대량 발주 미입고 중

```json
{
  "id": "factory_delay",
  "name": "공장 생산 라인 지연",
  "category": "supply",
  "priority": 80,
  "exclusive_group": "supply_shock",
  "cooldown_weeks": 10,
  "max_occurrences": 2,
  "min_week": 2,
  "trigger": {
    "all": [ { "metric": "procurement.open_po_qty", "op": ">=", "value": 800 } ]
  },
  "hazard": { "base": 0.10, "terms": [], "cap": 0.10 },
  "on_fire": [
    { "type": "po_delay", "scope": "largest_open", "weeks": 2 }
  ],
  "decision": {
    "deadline_weeks": 1,
    "default_choice": "wait",
    "choices": [
      { "id": "wait", "label": "지연 수용 (잔금도 2주 뒤로)", "effects": [] },
      { "id": "air_freight", "label": "항공 특송으로 원래 납기 복구",
        "effects": [
          { "type": "po_delay", "scope": "largest_open", "weeks": -2 },
          { "type": "cash", "amount": { "const": 0, "terms": [ { "metric": "procurement.largest_open_po_qty", "coef": -800 } ] }, "entry_type": "EVENT_COST", "memo": "항공 운임" }
        ] },
      { "id": "split", "label": "절반 원래 납기, 절반 +3주 분할 선적",
        "effects": [ { "type": "po_split", "scope": "largest_open", "first_ratio": 0.5, "first_delay": -2, "second_delay": 1 } ] }
    ]
  }
}
```

(참고 이벤트, 상세 생략) `platform_settlement_hold` — CS 백로그 ≥ 60 또는 평점 < 3.5일 때 플랫폼이 정산을 2주 보류(`channel.settlement_lag_delta +2`, 4주간). 흑자 도산을 직접 유발하는 채널 리스크.

### 5.4 Effect 타입 레지스트리 (닫힌 목록)

| type | 파라미터 | 동작 |
|---|---|---|
| `cash` | amount(LinearExpr), entry_type, memo | 즉시 분개 (MANDATORY), 직후 파산 판정 |
| `schedule_cash` | amount, due_in_weeks, entry_type | 스케줄 큐 등록 |
| `modifier` | target, op, value, duration_weeks | Modifier 추가 |
| `remove_modifiers` | source(`self` 또는 instance_id) | 해당 출처 모디파이어 제거 |
| `rating_delta` | value | 평점 가감 후 클램프 |
| `cs_tickets` | amount(LinearExpr) | 백로그 추가 |
| `time_lock` | hours, weeks | `time.weekly_hours_delta` 음수 모디파이어 (당주부터) |
| `inventory_writeoff` | scope(`uninspected`/`all`/`lot`), ratio | 재고 감소, write_offs 계상 |
| `consume_inventory` | units | FIFO 차감, COGS 아닌 event_costs로 계상 (재고 부족 시 부족분 × 원가 현금 구매) |
| `refund_units` | units | 환불액 = units × 최근 4주 평균 판매가. **미정산 미수금에서 먼저 상계**, 잔액은 현금 출금. 매출세액·수수료 역분개 |
| `set_price_ratio` | ratio | 가격 × ratio, price_step 반올림, 범위 클램프 |
| `po_delay` | scope, weeks | arrival_week 및 잔금 due_week 동시 이동 (최소 week+1) |
| `po_split` | scope, first_ratio, first_delay, second_delay | PO를 두 개로 분할, 선금·잔금 비례 분할 |
| `set_flag` | flag, value, duration_weeks | flags 갱신 (만료 시 0) |
| `spawn_event` | event_id, probability, delay_weeks | 확률 통과 시 scheduled_events 등록 (스트림 `spawn:<instance>`) |
| `branch` | outcomes[{p, effects}] | Σp = 1 검증, 스트림 `branch:<instance>:<choice>` |

### 5.5 Metric 레지스트리 (조건·수식에서 참조 가능한 닫힌 목록)

`cash.balance`, `cash.runway_weeks`, `sales.units_1w`, `sales.units_4w`, `sales.growth_4w`(직전 4주 대비), `sales.lost_4w`, `quality.uninspected_ratio_4w`, `quality.uninspected_sold_4w`, `quality.defects_shipped_4w`, `cs.backlog`, `cs.backlog_age_weeks`, `rating.value`, `rating.review_count`, `procurement.open_po_qty`, `procurement.largest_open_po_qty`, `market.competitor_count`, `automation.level`, `flags.<name>`, `event.<id>.count`, `event.<id>.weeks_since`.

---

## 6. 단계별 개발 로드맵 및 완료 기준(DoD)

### Phase 1 — Headless 엔진 + CLI + 단위 테스트

작업 순서.
1. `money`, `rng`, `config` 로더·스키마 → 2. state 모델·serde → 3. `cashflow`, `procurement`, `tax` → 4. `time_budget`, `inventory`, `quality` → 5. `marketing`, `demand`, `sales`, `customer`, `automation`, `b2b` → 6. 이벤트 엔진 → 7. `engine.run_week`, `preview`, `forecast`, `validation`, `scoring` → 8. SQLite 저장소, `GameService`, `ReplayService` → 9. CLI → 10. 봇·배치 실행기로 밸런스 1차 튜닝.

**필수 테스트 목록 (모두 통과해야 DoD 충족)**

| 영역 | 테스트 | 검증 내용 |
|---|---|---|
| 정산 지연 | `test_settlement_lag_exact_week` | 5주차 매출 → 6·7주차 현금 불변, 8주차 S2에서 정확히 `gross − fee − fee_vat` 입금 |
| | `test_settlement_hold_modifier` | `settlement_lag_delta=+2` 기간 매출은 t+5에 입금 |
| 흑자 도산 | `test_profitable_bankruptcy` | 아래 픽스처에서 3주차 BANKRUPT, 원인 PO_BALANCE, 누적 영업이익 > 0, 미수금 > 0 |
| 파산 | `test_bankruptcy_immediate_halt` | 고정비로 cash = −1 → 해당 주 BANKRUPT, 이후 `run_week` 호출 시 예외 |
| | `test_bankruptcy_from_event_effect` | S12 `cash` 효과로 음수 → BANKRUPT, phase = EVENT |
| | `test_voluntary_outflow_rejected` | 선금이 잔고 초과 시 V05 오류, 엔진 직접 호출 시 PO 거부 + warning, 파산 아님 |
| 발주 | `test_po_deposit_and_balance_timing` | t에 선금 50%, t+3 S3에 잔금 50%, t+3 판매 가능 |
| | `test_po_delay_moves_balance` | 지연 2주 시 잔금도 t+5 |
| 세금 | `test_vat_paid_on_week_26_and_52` | 그 외 주 VAT 출금 0, 26주 납부액 = 1~25주 누적 (모드 A/B 각각) |
| 시간 | `test_cs_forced_hours_reduce_others` | 백로그 120 → 강제 30h, 배분 비례 감액 결과 수치 일치 |
| | `test_automation_threshold_permanent` | 누적 20h 도달 다음 주부터 H_ops 10% 감소, 이후 투자 0이어도 유지 |
| 재고 | `test_fifo_inspected_first` | 로트 순서와 검수분 우선 출고 |
| | `test_stockout_lost_sales_and_ad_waste` | 재고 0 → 광고 자동중지 / 일부 품절 → ad_wasted 계산 |
| 이벤트 | `test_event_exclusive_group_and_cap` | 같은 그룹 2개 조건 충족 → 1개만, 나머지 SUPPRESSED |
| | `test_default_choice_on_deadline` | 응답 누락 → default_choice 적용 |
| | `test_refund_offsets_receivable` | 리콜 환불이 미수금에서 먼저 상계 |
| 결정론 | `test_determinism_hash_sequence` | 시드 3개 × 52주 × 2회 실행 → 주별 state_hash 완전 일치 |
| | `test_replay_from_snapshot` | 20주 스냅샷에서 동일 행동 재적용 → 21~52주 해시 일치 |
| 설정 | `test_unknown_metric_rejected` | 이벤트가 미등록 metric 참조 시 ConfigError |
| 아키텍처 | `test_core_import_allowlist` | core는 stdlib 허용목록(dataclasses, enum, typing, math, random, hashlib, json, copy, decimal, abc, collections, functools, itertools)만 import |
| | `test_no_magic_numbers_in_core` | AST 검사. core/systems·events의 숫자 리터럴은 0, 1, −1만 허용 (예외는 `# allow-literal: 사유` 주석) |
| | `test_money_fields_are_int` | serde 왕복 후 금액 필드 전부 int |

**흑자 도산 테스트 픽스처 (tests/fixtures/scenario_tight.json)**

조건. 초기 현금 5,000,000 / 초기 재고 500개(원가 4,000) / 판매가 10,000 / 수요 고정 150개(노이즈 0, 모든 승수 1.0) / 고정비 주 400,000 / VAT·수수료·배송비 0 / 1주차에 1,000개 발주(4,000,000, 선금 2,000,000).

| 주 | S2 입금 | S3 출금 | S6 출금 | 기말 현금 | 주간 영업이익 | 누적 영업이익 |
|---|---|---|---|---|---|---|
| 1 | 0 | 400,000 | 선금 2,000,000 | 2,600,000 | +500,000 | +500,000 |
| 2 | 0 | 400,000 | 0 | 2,200,000 | +500,000 | +1,000,000 |
| 3 | 0 | 400,000 + 잔금 2,000,000 | - | **−200,000 → 파산** | - | +1,000,000 |

판정. 누적 영업이익 +100만 원, 미수금 300만 원이 있는데도 3주차 S3에서 파산. (1주차 매출의 첫 입금은 4주차)

**Phase 1 DoD**
- [ ] 위 필수 테스트 전부 통과, `core/` 라인 커버리지 ≥ 90%
- [ ] `python -m bizsim.interfaces.cli new --seed 42` 로 52주 완주 가능. 매 턴 preview(강제 시간, 확정 입출금, 6주 현금 예측) 표시
- [ ] `save / load / rewind --week N / report` 명령 동작. rewind는 분기 런 생성
- [ ] 결과가 `runs/YYYY-MM-DD/<run_id>/`에 저장
- [ ] 배치 실행기. 봇 3종 × 시드 200개 일괄 실행 30초 이내, 결과 CSV 출력
- [ ] 1차 밸런스 목표 (튜닝 대상). PassiveBot(발주 최소) 순자산 < 초기자본 / RecklessBot(1주차 최대 발주 + 고광고) 파산율 ≥ 60% / BalancedBot 순자산 > 초기자본 비율 ≥ 50%
- [ ] API 키, 네트워크 없이 전 기능 동작

### Phase 2 — 웹 대시보드 + 차트 + 리플레이

- 화면 구성. ① 현황 KPI(현금, 미수금, 재고, 평점, 가용 시간, 런웨이) ② 의사결정 폼(시간 슬라이더, 가격, 광고, 발주, 이벤트 선택) + 실시간 preview ③ 차트(현금 잔고 vs 누적 영업이익 — 흑자도산 갭 시각화 / 주간 입출금 워터폴 / 6주 확정 현금흐름 예측 / 수요 분해 승수 / ROAS·한계 ROAS) ④ 리플레이(주차 슬라이더, 분기 생성, 두 분기 겹쳐보기) ⑤ 포스트모템(파산·부진 원인 체인. 최근 6주 최대 출금 항목, 관련 이벤트, CCC 추이)

**Phase 2 DoD**
- [ ] 웹 계층에 비즈니스 로직 0줄. services 호출만 (코드 리뷰 + import 검사)
- [ ] CLI로 만든 런을 웹에서 열어 동일 수치 표시 (패리티 테스트)
- [ ] 임의 주차 되감기 → 분기 진행 → 원본과 비교 차트 동작
- [ ] 52주 런 로딩 2초 이내

### Phase 3 — LLM 에이전트 어댑터

```python
class NarrativePort(ABC):
    @abstractmethod
    def negotiate(self, ctx: NegotiationContext) -> NegotiationResult: ...
    #   ctx: 공급사 프로필, 발주 수량, 대표 제안가, 허용 범위(min/max 단가, 리드타임 범위)
    #   result: 제시 단가, 리드타임, 대사(text). 엔진 측에서 범위 클램프 후 NegotiatedTerms로 변환
    @abstractmethod
    def customer_reviews(self, ctx: ReviewContext) -> list[ReviewText]: ...
    #   ctx: 주간 평점 점수, 불량 수, CS 미처리율 → 텍스트만 반환 (수치 영향 없음)
    @abstractmethod
    def market_news(self, ctx: NewsContext) -> NewsItem: ...
    #   ctx: 발동 이벤트, 시장 상태 → 뉴스 헤드라인·본문 (수치 영향 없음)
```

- 기본 구현 `TemplateNarrator`. 템플릿과 시드 기반 선택으로 오프라인 동작. Phase 1부터 존재.
- `GeminiNarrator`. 환경변수 `GEMINI_API_KEY`가 있고 사용자가 `--enable-llm`을 명시했을 때만 활성. 구조화 출력(JSON 스키마) 강제.

**Phase 3 DoD**
- [ ] 키 없음 / 타임아웃(10초) / 스키마 불일치 시 TemplateNarrator로 자동 폴백, 게임 진행 차단 없음
- [ ] 모든 응답은 `narratives` 테이블에 캐시. 리플레이 시 API 재호출 0회 (테스트로 검증)
- [ ] 협상 결과는 `NegotiatedTerms`로 WeeklyAction에 기록되고 설정 범위 밖 값은 클램프됨 (속성 기반 테스트)
- [ ] 런당 최대 호출 수·예상 비용 표시 후 사용자 승인 (유료 API 사용 규칙 준수)
- [ ] core에 `google-genai` import 없음 (아키텍처 테스트 유지)

---

## 7. 개발 시 절대 금지 사항 및 엣지 케이스 체크리스트

### 7.1 Anti-patterns

| # | 금지 | 이유 / 대안 |
|---|---|---|
| A1 | 금액에 float 사용 | 누적 오차로 해시 불일치. int + `money.krw()` 단일 반올림 |
| A2 | `random.random()`, `random.seed()` 전역 사용, `time.time()`·`datetime.now()` 사용 | 결정론 파괴. `rng.stream(week, name)`만 사용 |
| A3 | 파이썬 `hash()`로 시드 파생 | 문자열 해시는 프로세스마다 다름. `hashlib.sha256` 사용 |
| A4 | 조건식 문자열을 `eval()` / `exec()` | 보안·결정론 위험. 구조화 Condition + LinearExpr만 허용 |
| A5 | `cash` 직접 대입 | 원장 불일치. `cashflow.post()`만 사용 |
| A6 | engine에 `if event_id == "defect_surge"` 같은 이벤트별 분기 | 확장 불가. 모든 효과는 Effect 레지스트리 경유 |
| A7 | core에서 `print`, `input`, 파일·DB·네트워크 접근, UI/LLM 라이브러리 import | 계층 위반. ports + services로 |
| A8 | 입력 state in-place 변경 | 리플레이·비교 불가. deep copy 후 새 상태 반환 |
| A9 | 스냅샷에 없는 숨은 상태 (모듈 전역 캐시, 클래스 변수) | 되감기 후 결과가 달라짐 |
| A10 | `set` 순회, 정렬 키 없는 정렬 | 순서 비결정. list 또는 명시적 정렬 키 |
| A11 | 매직 넘버 | 모든 계수는 설정 파일. 아키텍처 테스트로 강제 |
| A12 | LLM 출력으로 상태 직접 변경 | 반드시 WeeklyAction 경유 + 범위 클램프 + 기록 |
| A13 | 예외 삼키기 (`except: pass`) | 불변식 위반은 즉시 `InvariantViolation` |
| A14 | 시스템 모듈 간 상호 호출 | 순서 의존이 숨겨짐. 순서는 `engine.py` 한 곳에서만 정의 |
| A15 | 설정 변경 후 기존 런 리플레이 | `config_hash` 불일치 시 차단 |

### 7.2 엣지 케이스 체크리스트

| # | 상황 | 처리 정책 |
|---|---|---|
| E1 | 품절 상태에서 광고 집행 | 판매가능 재고 0 → 자동 중지(설정). 일부 품절 → 집행하되 `ad_wasted` 리포트 |
| E2 | 같은 주 이벤트 다수 발동 | priority 순, exclusive_group 1개, 주당 최대 2개, 탈락분 SUPPRESSED(쿨다운 미적용) |
| E3 | 이벤트 현금 효과 연쇄 중 파산 | 효과 1개마다 판정, 파산 즉시 나머지 효과·이벤트 중단, 로그에 중단 지점 기록 |
| E4 | 입고 잔금 + 고정비 동시 만기, 잔액 부족 | 파산 (입고 재고로 판매 불가). preview에서 사전 경고 |
| E5 | 26주 부가세 납부 시 매출 대부분이 미수금 | 그대로 납부, 부족하면 파산. 흑자 도산 시나리오의 핵심 |
| E6 | 부가세 음수 (매입세액 > 매출세액) | `refund_if_negative` 설정에 따라 환급 스케줄 또는 이월 |
| E7 | 가격 변경 직후 환불 | 환불은 최근 4주 평균 판매가 기준. 미수금은 판매 시점 금액 유지 |
| E8 | 환불액 > 미정산 미수금 | 미수금 상계 후 잔액만 현금 출금 (MANDATORY) |
| E9 | 리콜 대상이 여러 로트에 걸침 | 로트별 출고 이력이 아닌 4주 롤링 지표 기반 근사로 처리 (Phase 1 단순화, 문서화) |
| E10 | 강제 CS 시간 > 가용 시간 | 다른 업무 0, CS = allocatable, 처리 못 한 티켓은 백로그 이월, `cs_backlog_age_weeks` 증가 |
| E11 | 시간 배분 합 > 가용 시간 | V02 검증 오류. 엔진 직접 호출 시 ActionValidationError |
| E12 | 판매 0개 주 | 평점·리뷰 갱신 생략 (0 나눗셈 방지), ROAS = None |
| E13 | 수요 노이즈로 음수 | `max(0, ·)` 클램프 |
| E14 | 자동화 절감률 누적 1.0 초과 | `saving_cap` (0.6) 상한 |
| E15 | 지연 효과로 arrival_week가 과거 | 최소 `week + 1`로 클램프 |
| E16 | 동일 PO에 지연 이벤트 중복 | 누적 `delay_weeks` 상한 (설정, 기본 6) |
| E17 | 52주차 미결 선택지·미입고 PO·미수금 | 기본 선택지 적용, PO 선금과 미수금은 순자산에 자산 계상 |
| E18 | 파산 후 `run_week` 호출 | `GameOverError`. 리플레이 분기만 허용 |
| E19 | 확률 분기 결과로 V05 예측 초과 | 자발 지출 트림 순서. 광고 축소 → 최근 PO 거부, warning 기록 |
| E20 | B2B 계약 수량 > 재고 | 부분 납품, 부족분 페널티 상계, 2회 누적 시 해지 |
| E21 | 가격이 원가 미만 | 허용하되 preview에 "역마진" 경고 |
| E22 | 같은 이벤트 미결 상태에서 재발동 조건 충족 | 미결 해소 전 재발동 금지 |
| E23 | 설정 파일 누락 키 / 범위 위반 | 로드 단계 ConfigError, 게임 시작 불가 |
| E24 | 반올림 누적 | 거래 단위 반올림, 부가세는 납부 시 10원 미만 절사. 테스트에서 원장 합계 = 잔고 검증 |

---

## 8. 대표 의사결정 확정 내역 (승인 완료)

2026-12-28 대표 검토를 거쳐 아래 5개 항목이 확정되었다.

- **D1 (부가세·회계):** 일반과세자 방식(판매가 VAT 포함, 납부액 = 매출세액 − 매입세액, 재고 원가 평가) 확정. **주간 손익(영업이익)은 반드시 VAT 제외 순매출·순비용 기준으로 산출한다.**
- **D2 (파산 판정):** 강제 출금 음수 시 즉시 파산, 자발적 지출 사전 거부 확정. **이벤트 선택지 중 잔고 부족으로 실행 불가한 옵션은 사전 차단하되, 어떤 선택지를 골라도 잔고가 음수가 되는 상황(또는 강제 페널티)에서는 선택을 허용하고 즉시 파산 판정한다.**
- **D3 (기본 시나리오):** 탁상용 카본 필터 미니 후드(`oem_mini_hood_v1`), 판매가 59,000원(VAT 포함), 제조 원가 22,000원(VAT 별도), MOQ 400개(발주 880만 원 + VAT = 968만 원, 선금 50% / 잔금 50%), **초기 재고 0개 유지**.
- **D4 (시간 강제 차감):** CS 강제 상한 30시간 및 비례 감액 확정. **30시간 초과 미처리 백로그는 증발 없이 다음 주 이월 + 평점 하락 페널티를 적용한다.** 포장·출고 시간은 Phase 1에서 3PL 위탁 기본(`hours_per_unit = 0.0`, 건당 물류·택배비 변동비 차감)으로 단순화한다.
- **D5 (2단계 UI):** **Streamlit 확정.** `core/` 엔진의 UI 독립성을 철저히 유지한다.

---

> 승인 완료. Phase 1 구현 착수.

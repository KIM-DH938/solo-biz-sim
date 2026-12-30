# Streamlit 대시보드의 상태 조회·검증·예측·리플레이·봇 대결을 조율하는 컨트롤러 및 뷰모델 모듈
from __future__ import annotations

import datetime as dt
import json
import math
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from bizsim.adapters.persistence.sqlite_repo import SqliteRepository
from bizsim.core.config.loader import load_config_from_dicts
from bizsim.core.config.models import Config
from bizsim.core.errors import ValidationIssue
from bizsim.core.forecast import forecast_cash_flows
from bizsim.core.preview import preview_action_impact
from bizsim.core.scoring import (
    compute_accrued_other_liabilities,
    compute_inventory_cost_value,
    compute_net_worth,
    compute_open_po_prepayments,
    compute_profitable_bankruptcy_gap,
)
from bizsim.core.state.action import (
    DecisionResponse,
    PurchaseOrderRequest,
    TimeAllocation,
    WeeklyAction,
)
from bizsim.core.state.company import CompanyState, RunStatus
from bizsim.core.state.ledger import EntryType
from bizsim.core.state.report import (
    ActionImpactPreview,
    ChoicePreview,
    DecisionPreview,
    WeekPreview,
    WeekResult,
)
from bizsim.core.state.serde import action_from_dict, action_to_dict
from bizsim.core.systems import procurement, tax, time_budget
from bizsim.interfaces.web.game_content import (
    AchievementBadge,
    NpcDialogue,
    OfficeTierInfo,
    build_npc_dialogues,
    evaluate_achievements,
    evaluate_office_tier,
)
from bizsim.services.batch_runner import BotSeedOutcome, run_batch
from bizsim.services.bots import BalancedBot
from bizsim.services.config_io import default_config_dir, load_config_from_dir
from bizsim.services.game_service import GameService
from bizsim.services.postmortem_service import PostmortemReport, PostmortemService
from bizsim.services.replay_service import ReplayService

CASH_WARNING_THRESHOLD = 5_000_000


def default_web_db_path() -> Path:
    """웹 대시보드 기본 SQLite 저장소 경로를 반환한다(클라우드 읽기 전용 마운트 시 temp 폴백)."""
    primary = Path(__file__).resolve().parents[4] / "runs" / "web" / "sim.sqlite"
    try:
        primary.parent.mkdir(parents=True, exist_ok=True)
        probe = primary.parent / ".write_probe"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return primary
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "solo-biz-sim" / "sim.sqlite"
        fallback.parent.mkdir(parents=True, exist_ok=True)
        return fallback


def _meta_path_for_db(db_path: Path) -> Path:
    return db_path.parent / "web_meta.json"


def _slugify_company(name: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z가-힣_-]+", "-", name.strip()).strip("-")
    return cleaned[:24] if cleaned else "ceo"


def _season_label(season_index: float) -> str:
    if season_index >= 1.40:
        return "극성수기"
    if season_index >= 1.10:
        return "성수기"
    if season_index >= 0.80:
        return "평수기"
    return "비수기"


def _describe_choice_effects(effects: tuple[dict[str, Any], ...]) -> tuple[float | None, float | None, int | None, list[str]]:
    """이벤트 설정 딕셔너리에서 평점·시간·주요 효과 요약 태그를 추출한다."""
    rating_delta: float | None = None
    time_lock_hours: float | None = None
    time_lock_weeks: int | None = None
    tags: list[str] = []

    for eff in effects:
        etype = str(eff.get("type", ""))
        if etype == "rating_delta":
            val = float(eff.get("value", 0.0))
            rating_delta = (rating_delta or 0.0) + val
        elif etype == "time_lock":
            hrs = float(eff.get("hours", 0.0))
            wks = int(eff.get("weeks", 1))
            time_lock_hours = (time_lock_hours or 0.0) + hrs
            time_lock_weeks = max(time_lock_weeks or 0, wks)
        elif etype == "set_price_ratio":
            ratio = float(eff.get("ratio", 1.0))
            pct = round((ratio - 1.0) * 100)
            tags.append(f"판매가 {pct:+d}% 조정")
        elif etype == "po_delay":
            wks = int(eff.get("weeks", 0))
            tags.append(f"발주 납기 {wks:+d}주")
        elif etype == "po_split":
            tags.append("분할 선적(50% 정시 / 50% 지연)")
        elif etype == "refund_units":
            tags.append("최근 4주 미검수 출고분 환불")
        elif etype == "inventory_writeoff":
            tags.append("미검수 재고 전량 폐기")
        elif etype == "consume_inventory":
            tags.append("불량 교환용 재고 차감")
        elif etype == "remove_modifiers":
            tags.append("이벤트 악영향 조기 해제")
        elif etype == "spawn_event":
            prob = int(round(float(eff.get("probability", 0.0)) * 100))
            tags.append(f"후속 페널티 위험 {prob}%")
        elif etype == "branch":
            outcomes = eff.get("outcomes", [])
            if outcomes:
                p0 = int(round(float(outcomes[0].get("p", 0.0)) * 100))
                tags.append(f"성공 확률 {p0}% 분기")
        elif etype == "modifier":
            target = str(eff.get("target", ""))
            dur = int(eff.get("duration_weeks", 0))
            if target == "demand.elasticity_mult":
                tags.append(f"가격민감도 완화({dur}주)")
            elif target == "demand.mult":
                tags.append(f"수요 변동({dur}주)")
        elif etype == "cs_tickets":
            tags.append("추가 CS 티켓 급증")
    return rating_delta, time_lock_hours, time_lock_weeks, tags


@dataclass(frozen=True)
class ScenarioOption:
    scenario_id: str
    product_name: str
    initial_cash: int
    initial_price: int
    unit_cost_net: int
    moq: int
    lead_time_weeks: int
    config_dir: Path
    difficulty_label: str = "하드코어 v1.1"
    description: str = ""
    overdraft_limit: int = 0
    factoring_enabled: bool = False
    supplier_count: int = 1
    initial_inventory_qty: int = 0


@dataclass(frozen=True)
class SupplierOptionVM:
    supplier_id: str
    name: str
    unit_cost_net: int
    moq: int
    lead_time_weeks: int
    base_defect_rate: float
    deposit_ratio: float


@dataclass(frozen=True)
class StaffRoleVM:
    role_id: str
    name: str
    role_title: str
    weekly_salary_net: int
    hire_fee_net: int
    bonus_qa_hours: float
    bonus_cs_hours: float
    bonus_marketing_hours: float
    bonus_b2b_hours: float
    bonus_summary: str
    is_hired: bool


@dataclass(frozen=True)
class RunListItem:
    run_id: str
    company_name: str
    scenario_id: str
    seed: int
    week: int
    horizon_weeks: int
    status: str
    cash: int
    net_worth: int
    created_at: str
    parent_run_id: str | None = None
    branch_week: int | None = None


@dataclass(frozen=True)
class ForecastWeekRow:
    week: int
    inflows: int
    po_balance_out: int
    fixed_out: int
    vat_out: int
    other_sched_out: int
    total_outflows: int
    net_delta: int
    ending_cash: int
    is_cliff: bool


@dataclass(frozen=True)
class OpenPoItem:
    po_id: str
    supplier_id: str
    qty: int
    arrival_week: int
    balance_amount: int
    delay_weeks: int


@dataclass(frozen=True)
class TimeBudgetVM:
    hours_total: float
    forced_ops_hours: float
    forced_cs_hours: float
    allocatable_hours: float
    allocatable_int: int
    forced_cs_locked: int
    free_hours: int
    automation_level: int
    automation_hours_cum: float
    automation_saving_rate: float
    next_automation_threshold: float | None


@dataclass(frozen=True)
class ChoiceCardVM:
    choice_id: str
    label: str
    estimated_cash_delta: int
    affordable: bool
    blocked_by_cash: bool
    rating_delta: float | None
    time_lock_hours: float | None
    time_lock_weeks: int | None
    effect_tags: tuple[str, ...]


@dataclass(frozen=True)
class EventDecisionCardVM:
    instance_id: str
    event_id: str
    event_name: str
    category: str
    deadline_week: int
    default_choice: str
    all_choices_cause_bankruptcy: bool
    choices: tuple[ChoiceCardVM, ...]


@dataclass(frozen=True)
class CockpitVM:
    run_id: str
    company_name: str
    state: CompanyState
    config: Config
    preview: WeekPreview
    current_week: int
    next_week: int
    horizon_weeks: int
    season_index: float
    season_label: str
    cash: int
    cash_low_warning: bool
    cash_delta_prev_week: int | None
    net_worth: int
    net_worth_delta_prev_week: int | None
    inventory_units: int
    inventory_inspected: int
    inventory_uninspected: int
    inventory_value: int
    receivables: int
    prepayments: int
    vat_payable: int
    operating_profit_cum: int
    profitable_bankruptcy_gap: int
    open_pos: tuple[OpenPoItem, ...]
    open_po_summary_text: str
    rating: float
    review_count: int
    cs_backlog: int
    awareness: float
    awareness_max: float
    time_budget: TimeBudgetVM
    forecast_rows: tuple[ForecastWeekRow, ...]
    has_cash_cliff: bool
    first_cliff_week: int | None
    min_forecast_cash: int
    is_profitable_cliff_risk: bool
    event_cards: tuple[EventDecisionCardVM, ...]
    last_report: dict[str, Any] | None
    available_rewind_weeks: tuple[int, ...]
    bankruptcy_threshold: int = 0
    overdraft_limit: int = 0
    overdraft_used: int = 0
    available_liquidity: int = 0
    factoring_enabled: bool = False
    factoring_fee_rate: float = 0.0
    max_factorable_amount: int = 0
    overdraft_weekly_interest_rate: float = 0.0
    promotion_enabled: bool = False
    promo_discounts: tuple[int, ...] = (0,)
    suppliers: tuple[SupplierOptionVM, ...] = ()
    office_tier: OfficeTierInfo | None = None
    achievements: tuple[AchievementBadge, ...] = ()
    dialogues: tuple[NpcDialogue, ...] = ()
    staff_roles: tuple[StaffRoleVM, ...] = ()
    hired_staff_ids: tuple[str, ...] = ()
    weekly_payroll_total: int = 0
    staff_bonus_qa: float = 0.0
    staff_bonus_cs: float = 0.0
    staff_bonus_mkt: float = 0.0
    staff_bonus_b2b: float = 0.0


@dataclass(frozen=True)
class DraftPoEstimate:
    supplier_id: str
    supplier_name: str
    qty: int
    unit_cost_net: int
    total_net: int
    total_vat: int
    deposit_amount: int
    balance_amount: int
    arrival_week: int


@dataclass(frozen=True)
class DraftActionEvaluation:
    action: WeeklyAction
    po_estimate: DraftPoEstimate | None
    decision_cash_delta: int
    effective_ad_budget: int
    voluntary_outflow_total: int
    projected_cash_end_next_week: int
    simulated_forecast: tuple[tuple[int, int], ...]
    errors: tuple[ValidationIssue, ...]
    warnings: tuple[ValidationIssue, ...]
    can_submit: bool
    impact: ActionImpactPreview | None = None
    cfo_advice: tuple[str, ...] = ()


@dataclass(frozen=True)
class AnalyticsVM:
    run_id: str
    company_name: str
    timeseries_rows: list[dict[str, Any]]
    weekly_log_rows: list[dict[str, Any]]
    b2b_contract_rows: list[dict[str, Any]]
    ledger_rows: list[dict[str, Any]]
    event_rows: list[dict[str, Any]]
    pnl_summary: dict[str, int]


@dataclass(frozen=True)
class PostmortemVM:
    run_id: str
    company_name: str
    seed: int
    scenario_id: str
    report: PostmortemReport
    min_rating: float
    final_rating: float
    sold_b2c_total: int
    sold_b2b_total: int
    returns_and_defect_loss: int
    blended_mer: float | None
    cash_shortfall: int
    rewind_3w_target: int
    can_rewind_3w: bool


@dataclass(frozen=True)
class BenchmarkComparisonVM:
    seed: int
    user_label: str
    bot_label: str
    user_status: str
    bot_status: str
    user_final_week: int
    bot_final_week: int
    user_net_worth: int
    bot_net_worth: int
    user_cash_end: int
    bot_cash_end: int
    user_operating_profit: int
    bot_operating_profit: int
    user_min_rating: float
    bot_min_rating: float
    user_final_rating: float
    bot_final_rating: float
    user_profitable_bankruptcy: bool
    bot_profitable_bankruptcy: bool
    user_sold_total: int
    bot_sold_total: int
    verdict: str
    bot_outcome: BotSeedOutcome


class WebDashboardController:
    """Streamlit UI와 기존 서비스·코어 엔진 사이의 순수 파이썬 컨트롤러."""

    def __init__(
        self,
        db_path: str | Path | None = None,
        config_dir: str | Path | None = None,
    ) -> None:
        self.db_path = default_web_db_path() if db_path is None else Path(db_path)
        self.config_dir = default_config_dir() if config_dir is None else Path(config_dir)
        self.repo = SqliteRepository(self.db_path)
        self.game_service = GameService(self.repo)
        self.replay_service = ReplayService(self.repo)
        self.postmortem_service = PostmortemService(self.repo)

    # ---------- 메타데이터(회사명) 저장 ----------

    def _load_meta(self) -> dict[str, dict[str, Any]]:
        mpath = _meta_path_for_db(self.db_path)
        if not mpath.exists():
            return {}
        try:
            return json.loads(mpath.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}

    def _save_meta(self, meta: dict[str, dict[str, Any]]) -> None:
        mpath = _meta_path_for_db(self.db_path)
        mpath.parent.mkdir(parents=True, exist_ok=True)
        mpath.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    def get_company_name(self, run_id: str) -> str:
        meta = self._load_meta()
        entry = meta.get(run_id)
        if entry and entry.get("company_name"):
            return str(entry["company_name"])
        return run_id

    def _set_company_name(self, run_id: str, company_name: str) -> None:
        meta = self._load_meta()
        meta[run_id] = {"company_name": company_name.strip() or run_id}
        self._save_meta(meta)

    # ---------- 시나리오 및 세션 관리 ----------

    def _build_scenario_option(self, cfg_dir: Path) -> ScenarioOption:
        cfg = load_config_from_dir(cfg_dir)
        sup = cfg.scenario.suppliers[0]
        sid = cfg.scenario.scenario_id
        init_inv = sum(l.qty_inspected_ok + l.qty_uninspected for l in cfg.scenario.initial.inventory)
        od_limit = max(0, -cfg.scenario.bankruptcy.threshold)
        label_map = {
            "oem_mini_hood_starter": (
                "🟢 경영 입문 (추천)",
                "초기자본 2,500만 · 초기재고 150개 · 급행공장(MOQ 120) · 빠른정산 · 마통 500만",
            ),
            "oem_mini_hood_standard": (
                "🟡 현실 표준 (실전)",
                "초기자본 2,000만 · 초기재고 0개 · 급행공장(MOQ 150) · 빠른정산 · 마통 300만",
            ),
            "oem_mini_hood_v1": (
                "🔴 극한 하드코어 v1.1",
                "무차입(0원 파산) · 단일공장(MOQ 400) · 빠른정산 불가 · 봇 생존율 63% 원본",
            ),
        }
        diff_label, desc = label_map.get(
            sid,
            (sid, f"자본 {cfg.scenario.initial.cash:,}원 · MOQ {sup.moq}개"),
        )
        return ScenarioOption(
            scenario_id=sid,
            product_name=cfg.scenario.product.name,
            initial_cash=cfg.scenario.initial.cash,
            initial_price=cfg.scenario.product.initial_price,
            unit_cost_net=sup.unit_cost_net,
            moq=sup.moq,
            lead_time_weeks=sup.lead_time_weeks,
            config_dir=cfg_dir,
            difficulty_label=diff_label,
            description=desc,
            overdraft_limit=od_limit,
            factoring_enabled=cfg.scenario.financing.factoring_enabled,
            supplier_count=len(cfg.scenario.suppliers),
            initial_inventory_qty=init_inv,
        )

    def list_scenarios(self) -> list[ScenarioOption]:
        """난이도별 사용 가능한 시나리오 목록(입문 -> 표준 -> 하드코어 v1.1)을 반환한다."""
        options: list[ScenarioOption] = []
        scenarios_root = self.config_dir / "scenarios"
        for sub_name in ("starter", "standard"):
            sub_dir = scenarios_root / sub_name
            if (sub_dir / "scenario.json").exists():
                options.append(self._build_scenario_option(sub_dir))
        options.append(self._build_scenario_option(self.config_dir))
        return options

    def _make_unique_run_id(self, prefix: str) -> str:
        existing = {m.run_id for m in self.repo.list_runs()}
        if prefix not in existing:
            return prefix
        idx = 2
        while f"{prefix}-{idx}" in existing:
            idx += 1
        return f"{prefix}-{idx}"

    def start_new_run(
        self,
        company_name: str,
        seed: int,
        scenario_id: str | None = None,
    ) -> CompanyState:
        """새 시뮬레이션 런을 시작하고 SQLite에 초기 스냅샷을 저장한다."""
        if scenario_id is None:
            cfg = load_config_from_dir(self.config_dir)
        else:
            opt_map = {opt.scenario_id: opt for opt in self.list_scenarios()}
            matched = opt_map.get(scenario_id)
            if matched is None:
                raise ValueError(f"지원하지 않는 시나리오 ID: {scenario_id}")
            cfg = load_config_from_dir(matched.config_dir)
        clean_name = company_name.strip() or "나의 1인 제조사"
        stamp = dt.datetime.now().strftime("%m%d-%H%M%S")
        raw_id = f"{_slugify_company(clean_name)}-{stamp}-s{int(seed)}"
        run_id = self._make_unique_run_id(raw_id)
        state = self.game_service.start_new_run(config=cfg, seed=int(seed), run_id=run_id)
        self._set_company_name(run_id, clean_name)
        return state

    def list_saved_runs(self) -> list[RunListItem]:
        """SQLite에 저장된 모든 플레이 및 리플레이 분기 목록을 반환한다."""
        items: list[RunListItem] = []
        for meta in self.repo.list_runs():
            try:
                st = self.repo.load_snapshot(meta.run_id)
                cfg = self.game_service.load_config_for_run(meta.run_id)
                nw = compute_net_worth(st, cfg)
                horizon = cfg.scenario.horizon_weeks
            except Exception:
                continue
            items.append(
                RunListItem(
                    run_id=meta.run_id,
                    company_name=self.get_company_name(meta.run_id),
                    scenario_id=meta.scenario_id,
                    seed=meta.seed,
                    week=st.week,
                    horizon_weeks=horizon,
                    status=st.status.value,
                    cash=st.ledger.cash,
                    net_worth=nw,
                    created_at=meta.created_at,
                    parent_run_id=meta.parent_run_id,
                    branch_week=meta.branch_week,
                )
            )
        return items

    def rewind_run(self, source_run_id: str, target_week: int) -> CompanyState:
        """ReplayService를 통해 특정 과거 주차로 분기 되감기한 새 런을 생성한다."""
        base_id = f"{source_run_id}-w{target_week:02d}-b"
        existing = {m.run_id for m in self.repo.list_runs()}
        idx = 1
        while f"{base_id}{idx}" in existing:
            idx += 1
        branch_id = f"{base_id}{idx}"
        branched = self.replay_service.rewind_and_branch(
            source_run_id=source_run_id,
            target_week=int(target_week),
            new_run_id=branch_id,
        )
        src_name = self.get_company_name(source_run_id)
        base_name = re.sub(r"\s*\[W\d+\s*분기\d*\]$", "", src_name).strip()
        suffix = f"[W{target_week:02d} 분기]" if idx == 1 else f"[W{target_week:02d} 분기{idx}]"
        self._set_company_name(branch_id, f"{base_name} {suffix}")
        return branched

    # ---------- 클라우드 세이브 백업(JSON 내보내기/복원) ----------

    def export_run_backup(self, run_id: str) -> str:
        """결정론적 재현에 필요한 설정·시드·전체 주간 의사결정을 JSON 백업 문자열로 내보낸다."""
        meta = self.repo.get_run_metadata(run_id)
        if meta is None:
            raise KeyError(f"존재하지 않는 런: {run_id}")
        state = self.repo.load_snapshot(run_id)
        bundle = self.repo.get_config_bundle(run_id)
        actions = self.repo.load_actions(run_id)
        payload = {
            "format": "bizsim_save_v1",
            "exported_at": dt.datetime.now(dt.timezone.utc).isoformat(),
            "company_name": self.get_company_name(run_id),
            "scenario_id": meta.scenario_id,
            "seed": meta.seed,
            "final_week": state.week,
            "status": state.status.value,
            "config_bundle": bundle,
            "actions": [action_to_dict(a) for a in actions],
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)

    def import_run_backup(self, raw_json: str) -> CompanyState:
        """JSON 백업 파일에서 설정·시드·의사결정을 결정론적으로 재생해 런 전체를 복원한다."""
        try:
            data = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise ValueError("유효한 JSON 세이브 파일이 아닙니다.") from exc

        if not isinstance(data, dict) or data.get("format") != "bizsim_save_v1":
            raise ValueError("지원하지 않는 세이브 파일 형식입니다(bizsim_save_v1 필요).")

        bundle = data.get("config_bundle")
        if not isinstance(bundle, dict) or not all(k in bundle for k in ("scenario", "balance", "events")):
            raise ValueError("세이브 파일에 시나리오 설정 번들이 누락되었습니다.")

        cfg = load_config_from_dicts(bundle["scenario"], bundle["balance"], bundle["events"])
        seed = int(data["seed"])
        orig_name = str(data.get("company_name") or "복원된 기업").strip()
        base_name = re.sub(r"\s*\[복원\]$", "", orig_name).strip() or "복원된 기업"
        stamp = dt.datetime.now().strftime("%m%d-%H%M%S")
        run_id = self._make_unique_run_id(f"{_slugify_company(base_name)}-imp-{stamp}-s{seed}")

        state = self.game_service.start_new_run(config=cfg, seed=seed, run_id=run_id)
        self._set_company_name(run_id, f"{base_name} [복원]")

        for raw_act in data.get("actions", []):
            act = action_from_dict(raw_act)
            res = self.game_service.submit_week(
                run_id=run_id,
                action=act,
                strict_voluntary_check=False,
            )
            state = res.new_state
            if state.status != RunStatus.RUNNING:
                break
        return state

    # ---------- 8주 현금흐름 절벽 분해 (core/forecast.py 기반) ----------

    def _build_forecast_rows(
        self,
        state: CompanyState,
        config: Config,
        horizon: int = 8,
    ) -> list[ForecastWeekRow]:
        """core/forecast.py의 확정 예측 잔고를 유입·강제유출 항목별로 분해한다."""
        raw_forecast = forecast_cash_flows(state, config, horizon=horizon)
        accrued_vat = max(0, tax.compute_vat_payable(state, config))
        vat_applied = False
        threshold = config.scenario.bankruptcy.threshold
        prev_cash = state.ledger.cash
        rows: list[ForecastWeekRow] = []

        for week, ending_cash in raw_forecast:
            inflows = sum(
                item.amount
                for item in state.ledger.schedule
                if item.due_week == week and item.amount > 0
            )
            po_bal = sum(
                -item.amount
                for item in state.ledger.schedule
                if item.due_week == week and item.type == EntryType.PO_BALANCE and item.amount < 0
            )
            other_sched = sum(
                -item.amount
                for item in state.ledger.schedule
                if item.due_week == week and item.type != EntryType.PO_BALANCE and item.amount < 0
            )
            vat_out = 0
            if not vat_applied and week in config.scenario.vat.payment_weeks and accrued_vat > 0:
                vat_out = accrued_vat
                vat_applied = True

            # core/forecast.py와 1원 단위 일치하도록 고정비+구독료(VAT포함) 잔여분 추출
            fixed_out = max(0, prev_cash + inflows - po_bal - other_sched - vat_out - ending_cash)
            total_out = po_bal + fixed_out + vat_out + other_sched
            rows.append(
                ForecastWeekRow(
                    week=week,
                    inflows=inflows,
                    po_balance_out=po_bal,
                    fixed_out=fixed_out,
                    vat_out=vat_out,
                    other_sched_out=other_sched,
                    total_outflows=total_out,
                    net_delta=ending_cash - prev_cash,
                    ending_cash=ending_cash,
                    is_cliff=ending_cash < threshold,
                )
            )
            prev_cash = ending_cash
        return rows

    # ---------- 메인 콕핏 뷰모델 ----------

    def build_cockpit_vm(self, run_id: str, forecast_horizon: int = 8) -> CockpitVM:
        """메인 1-Screen Cockpit 렌더링에 필요한 모든 지표·예측·이벤트 정보를 조합한다."""
        state = self.game_service.get_state(run_id)
        config = self.game_service.load_config_for_run(run_id)
        preview = self.game_service.get_preview(run_id)

        next_week = min(config.scenario.horizon_weeks, state.week + 1)
        seas_tuple = config.balance.demand.seasonality
        seas_idx = seas_tuple[next_week - 1] if len(seas_tuple) >= next_week else 1.0

        cash_delta: int | None = None
        nw_delta: int | None = None
        net_worth = compute_net_worth(state, config)
        if state.week >= 1:
            prev_snap = self.repo.load_snapshot(run_id, week=state.week - 1)
            cash_delta = state.ledger.cash - prev_snap.ledger.cash
            nw_delta = net_worth - compute_net_worth(prev_snap, config)

        inv_insp = sum(lot.qty_inspected_ok for lot in state.inventory)
        inv_uninsp = sum(lot.qty_uninspected for lot in state.inventory)
        inv_units = inv_insp + inv_uninsp
        inv_value = compute_inventory_cost_value(state)

        open_pos = sorted(
            (
                OpenPoItem(
                    po_id=po.po_id,
                    supplier_id=po.supplier_id,
                    qty=po.qty,
                    arrival_week=po.arrival_week,
                    balance_amount=po.balance_amount,
                    delay_weeks=po.delay_weeks,
                )
                for po in state.purchase_orders
                if po.status == "OPEN"
            ),
            key=lambda p: (p.arrival_week, p.po_id),
        )
        if open_pos:
            first_po = open_pos[0]
            if len(open_pos) == 1:
                open_po_text = f"{first_po.qty:,}개, W{first_po.arrival_week:02d} 입고"
            else:
                total_po_qty = sum(p.qty for p in open_pos)
                open_po_text = f"총 {total_po_qty:,}개 ({len(open_pos)}건, 최근 W{first_po.arrival_week:02d})"
        else:
            open_po_text = "입고 대기 PO 없음"

        avail_int = int(math.floor(preview.allocatable_hours))
        cs_locked = min(avail_int, int(math.ceil(preview.forced_cs_hours)))
        free_hours = max(0, avail_int - cs_locked)

        next_auto_th: float | None = None
        for th in config.balance.automation.thresholds:
            if state.automation.hours_cum < th:
                next_auto_th = th
                break

        time_vm = TimeBudgetVM(
            hours_total=preview.hours_total,
            forced_ops_hours=preview.forced_ops_hours,
            forced_cs_hours=preview.forced_cs_hours,
            allocatable_hours=preview.allocatable_hours,
            allocatable_int=avail_int,
            forced_cs_locked=cs_locked,
            free_hours=free_hours,
            automation_level=state.automation.level,
            automation_hours_cum=state.automation.hours_cum,
            automation_saving_rate=state.automation.saving_rate,
            next_automation_threshold=next_auto_th,
        )

        forecast_rows = self._build_forecast_rows(state, config, horizon=forecast_horizon)
        cliff_weeks = [r.week for r in forecast_rows if r.is_cliff]
        has_cliff = bool(cliff_weeks)
        first_cliff = cliff_weeks[0] if cliff_weeks else None
        min_fc_cash = min((r.ending_cash for r in forecast_rows), default=state.ledger.cash)
        is_prof_cliff = has_cliff and (
            state.pnl.operating_profit() > 0 or state.ledger.receivables_total() > 0
        )

        event_cards: list[EventDecisionCardVM] = []
        for dp in preview.pending_decisions:
            ev_def = config.events.get_event(dp.event_id)
            choice_def_map = (
                {c.id: c for c in ev_def.decision.choices}
                if (ev_def is not None and ev_def.decision is not None)
                else {}
            )
            card_choices: list[ChoiceCardVM] = []
            for ch in dp.choices:
                cdef = choice_def_map.get(ch.choice_id)
                r_delta, t_hrs, t_wks, tags = (
                    _describe_choice_effects(cdef.effects)
                    if cdef is not None
                    else (None, None, None, [])
                )
                card_choices.append(
                    ChoiceCardVM(
                        choice_id=ch.choice_id,
                        label=ch.label,
                        estimated_cash_delta=ch.estimated_cash_delta,
                        affordable=ch.affordable,
                        blocked_by_cash=ch.blocked_by_cash,
                        rating_delta=r_delta,
                        time_lock_hours=t_hrs,
                        time_lock_weeks=t_wks,
                        effect_tags=tuple(tags),
                    )
                )
            event_cards.append(
                EventDecisionCardVM(
                    instance_id=dp.instance_id,
                    event_id=dp.event_id,
                    event_name=dp.event_name,
                    category=ev_def.category if ev_def is not None else "general",
                    deadline_week=dp.deadline_week,
                    default_choice=dp.default_choice,
                    all_choices_cause_bankruptcy=dp.all_choices_cause_bankruptcy,
                    choices=tuple(card_choices),
                )
            )

        reports = self.repo.load_reports(run_id)
        last_report = reports[-1] if reports else None
        rewind_weeks = tuple(range(0, state.week)) if state.week > 0 else ()
        ledger = self.repo.load_ledger(run_id)
        sold_total = sum(
            int((r.get("sales") or {}).get("b2c_sold", 0)) + int((r.get("sales") or {}).get("b2b_shipped", 0))
            for r in reports
        )

        threshold = config.scenario.bankruptcy.threshold
        fin = config.scenario.financing
        promo = config.balance.promotion
        supplier_vms = tuple(
            SupplierOptionVM(
                supplier_id=s.id,
                name=s.name,
                unit_cost_net=s.unit_cost_net,
                moq=s.moq,
                lead_time_weeks=s.lead_time_weeks,
                base_defect_rate=s.base_defect_rate,
                deposit_ratio=s.deposit_ratio,
            )
            for s in config.scenario.suppliers
        )

        staff_vms: list[StaffRoleVM] = []
        weekly_payroll = 0
        for role in config.scenario.staff_catalog:
            is_hired = role.id in state.hired_staff
            if is_hired:
                weekly_payroll += role.weekly_salary_net
            b_parts: list[str] = []
            if role.bonus_qa_hours > 0:
                b_parts.append(f"QA +{role.bonus_qa_hours:.0f}h")
            if role.bonus_cs_hours > 0:
                b_parts.append(f"CS +{role.bonus_cs_hours:.0f}h")
            if role.bonus_marketing_hours > 0:
                b_parts.append(f"마케팅 +{role.bonus_marketing_hours:.0f}h")
            if role.bonus_b2b_hours > 0:
                b_parts.append(f"B2B +{role.bonus_b2b_hours:.0f}h")
            staff_vms.append(
                StaffRoleVM(
                    role_id=role.id,
                    name=role.name,
                    role_title=role.role_title,
                    weekly_salary_net=role.weekly_salary_net,
                    hire_fee_net=role.hire_fee_net,
                    bonus_qa_hours=role.bonus_qa_hours,
                    bonus_cs_hours=role.bonus_cs_hours,
                    bonus_marketing_hours=role.bonus_marketing_hours,
                    bonus_b2b_hours=role.bonus_b2b_hours,
                    bonus_summary=" · ".join(b_parts),
                    is_hired=is_hired,
                )
            )

        s_qa, s_cs, s_mkt, s_b2b = time_budget.compute_staff_bonus_hours(state, config)
        office_tier = evaluate_office_tier(state, net_worth)
        achievements = tuple(evaluate_achievements(state, net_worth, ledger, sold_total))
        pending_eids = [ev.event_id for ev in event_cards]
        dialogues = tuple(
            build_npc_dialogues(
                state=state,
                config=config,
                office=office_tier,
                has_cash_cliff=has_cliff,
                first_cliff_week=first_cliff,
                max_factorable=preview.max_factorable_amount,
                pending_event_ids=pending_eids,
                last_report=last_report,
            )
        )

        return CockpitVM(
            run_id=run_id,
            company_name=self.get_company_name(run_id),
            state=state,
            config=config,
            preview=preview,
            current_week=state.week,
            next_week=next_week,
            horizon_weeks=config.scenario.horizon_weeks,
            season_index=seas_idx,
            season_label=_season_label(seas_idx),
            cash=state.ledger.cash,
            cash_low_warning=state.ledger.cash < CASH_WARNING_THRESHOLD,
            cash_delta_prev_week=cash_delta,
            net_worth=net_worth,
            net_worth_delta_prev_week=nw_delta,
            inventory_units=inv_units,
            inventory_inspected=inv_insp,
            inventory_uninspected=inv_uninsp,
            inventory_value=inv_value,
            receivables=state.ledger.receivables_total(),
            prepayments=compute_open_po_prepayments(state),
            vat_payable=max(0, tax.compute_vat_payable(state, config)),
            operating_profit_cum=state.pnl.operating_profit(),
            profitable_bankruptcy_gap=compute_profitable_bankruptcy_gap(state, config),
            open_pos=tuple(open_pos),
            open_po_summary_text=open_po_text,
            rating=state.customer.rating,
            review_count=state.customer.review_count,
            cs_backlog=state.customer.cs_backlog,
            awareness=state.marketing.awareness,
            awareness_max=config.balance.awareness.max,
            time_budget=time_vm,
            forecast_rows=tuple(forecast_rows),
            has_cash_cliff=has_cliff,
            first_cliff_week=first_cliff,
            min_forecast_cash=min_fc_cash,
            is_profitable_cliff_risk=is_prof_cliff,
            event_cards=tuple(event_cards),
            last_report=last_report,
            available_rewind_weeks=rewind_weeks,
            bankruptcy_threshold=threshold,
            overdraft_limit=max(0, -threshold),
            overdraft_used=max(0, -state.ledger.cash),
            available_liquidity=state.ledger.cash - threshold,
            factoring_enabled=fin.factoring_enabled,
            factoring_fee_rate=fin.factoring_fee_rate,
            max_factorable_amount=preview.max_factorable_amount,
            overdraft_weekly_interest_rate=fin.overdraft_weekly_interest_rate,
            promotion_enabled=promo.enabled,
            promo_discounts=promo.allowed_discounts,
            suppliers=supplier_vms,
            office_tier=office_tier,
            achievements=achievements,
            dialogues=dialogues,
            staff_roles=tuple(staff_vms),
            hired_staff_ids=tuple(state.hired_staff),
            weekly_payroll_total=weekly_payroll,
            staff_bonus_qa=s_qa,
            staff_bonus_cs=s_cs,
            staff_bonus_mkt=s_mkt,
            staff_bonus_b2b=s_b2b,
        )

    # ---------- 실시간 의사결정 미리보기·검증 및 턴 실행 ----------

    def evaluate_draft_action(
        self,
        run_id: str,
        price: int,
        po_qty: int,
        ad_budget: int,
        qa_hours: int,
        cs_extra_hours: int,
        marketing_hours: int,
        b2b_hours: int,
        automation_hours: int,
        decision_choices: dict[str, str] | None = None,
        forecast_horizon: int = 8,
        supplier_id: str | None = None,
        factoring_amount: int = 0,
        promo_discount_pct: int = 0,
        hire_staff: tuple[str, ...] = (),
        fire_staff: tuple[str, ...] = (),
    ) -> DraftActionEvaluation:
        """사용자의 초안 의사결정을 core/validation·preview_action_impact로 즉시 검증·예측한다."""
        from bizsim.core.validation import validate_action

        state = self.game_service.get_state(run_id)
        config = self.game_service.load_config_for_run(run_id)
        preview = self.game_service.get_preview(run_id)

        next_week = state.week + 1
        avail_int = int(math.floor(preview.allocatable_hours))
        cs_locked = min(avail_int, int(math.ceil(preview.forced_cs_hours)))
        total_cs_h = cs_locked + max(0, int(cs_extra_hours))

        supplier = (
            config.scenario.get_supplier(supplier_id)
            if supplier_id is not None
            else config.scenario.suppliers[0]
        )
        if supplier is None:
            supplier = config.scenario.suppliers[0]

        po_estimate: DraftPoEstimate | None = None
        po_requests: tuple[PurchaseOrderRequest, ...] = ()
        if int(po_qty) > 0:
            unit_c, tot_net, tot_vat, dep_amt, bal_amt, _, _ = procurement.estimate_po_amounts(
                supplier, int(po_qty), config
            )
            po_estimate = DraftPoEstimate(
                supplier_id=supplier.id,
                supplier_name=supplier.name,
                qty=int(po_qty),
                unit_cost_net=unit_c,
                total_net=tot_net,
                total_vat=tot_vat,
                deposit_amount=dep_amt,
                balance_amount=bal_amt,
                arrival_week=next_week + supplier.lead_time_weeks,
            )
            po_requests = (PurchaseOrderRequest(supplier_id=supplier.id, qty=int(po_qty)),)

        dec_map = decision_choices or {}
        decisions_list: list[DecisionResponse] = []
        decision_cash_delta = 0
        for dp in preview.pending_decisions:
            chosen = dec_map.get(dp.instance_id)
            if chosen is not None:
                decisions_list.append(DecisionResponse(instance_id=dp.instance_id, choice_id=chosen))
                for ch in dp.choices:
                    if ch.choice_id == chosen:
                        decision_cash_delta += ch.estimated_cash_delta
                        break

        price_arg = None if int(price) == state.price else int(price)
        action = WeeklyAction(
            week=next_week,
            time=TimeAllocation(
                qa=max(0, int(qa_hours)),
                cs=total_cs_h,
                marketing=max(0, int(marketing_hours)),
                b2b=max(0, int(b2b_hours)),
                automation=max(0, int(automation_hours)),
            ),
            price=price_arg,
            ad_budget=max(0, int(ad_budget)),
            purchase_orders=po_requests,
            decisions=tuple(decisions_list),
            factoring_amount=max(0, int(factoring_amount)),
            promo_discount_pct=int(promo_discount_pct),
            hire_staff=tuple(hire_staff),
            fire_staff=tuple(fire_staff),
        )

        issues = validate_action(state, action, config)
        errors = tuple(it for it in issues if it.severity == "error")
        warnings = tuple(it for it in issues if it.severity == "warning")

        impact = preview_action_impact(
            state=state,
            action=action,
            config=config,
            forecast_horizon=forecast_horizon,
        )

        effective_ad = (
            0
            if (preview.sellable_stock_after_arrival == 0 and config.balance.ads.auto_pause_on_stockout)
            else max(0, int(ad_budget))
        )
        dep_amt = po_estimate.deposit_amount if po_estimate is not None else 0
        hire_fee_total = sum(
            (config.scenario.get_staff_role(rid).hire_fee_net if config.scenario.get_staff_role(rid) else 0)
            for rid in hire_staff
        )
        voluntary_total = dep_amt + effective_ad + hire_fee_total

        # CFO 참모 맞춤형 가이드 문구 생성
        advice: list[str] = []
        open_qty_future = sum(
            po.qty for po in state.purchase_orders if po.status == "OPEN" and po.arrival_week > next_week
        ) + int(po_qty)
        wos = impact.inventory_weeks_of_supply
        if impact.stock_after_arrival == 0 and open_qty_future == 0:
            fast_sup = config.scenario.suppliers[-1] if len(config.scenario.suppliers) > 1 else supplier
            advice.append(
                f"재고·입고예정 모두 0개입니다. {fast_sup.name}(MOQ {fast_sup.moq}개, {fast_sup.lead_time_weeks}주) 또는 메인 공장 발주를 검토하세요."
            )
        elif wos is not None and wos < 2.5 and open_qty_future == 0:
            advice.append(
                f"재고가 약 {wos:.1f}주 분량으로 품절 임박 구간입니다. 리드타임을 고려해 재발주 시점입니다."
            )
        elif wos is not None and wos >= 7.5 and config.balance.promotion.enabled and promo_discount_pct == 0:
            advice.append(
                f"재고가 약 {wos:.1f}주 분량으로 넉넉합니다. 현금이 빠듯하다면 1주 떨이 프로모션(-10~20%)으로 재고를 빠르게 현금화할 수 있습니다."
            )

        min_sim = min((b for _, b in impact.simulated_forecast), default=impact.projected_cash_after_voluntary)
        threshold = config.scenario.bankruptcy.threshold
        if min_sim < threshold:
            if config.scenario.financing.factoring_enabled and preview.max_factorable_amount > factoring_amount:
                advice.append(
                    f"향후 예상 잔고가 파산선({threshold:,}원) 아래로 내려갑니다. 미수금 빠른정산(최대 {preview.max_factorable_amount:,}원)이나 발주량 축소로 방어하세요."
                )
            else:
                advice.append(
                    f"향후 예상 잔고가 파산선({threshold:,}원) 미만입니다. 발주 수량이나 광고비를 즉시 줄여야 합니다."
                )
        elif impact.projected_cash_after_voluntary < 0:
            advice.append(
                f"마이너스 한도({-impact.projected_cash_after_voluntary:,}원) 구간에 진입해 주간 이자가 발생합니다. 빠른정산이나 지출 절감을 검토하세요."
            )

        if impact.uninspected_after_arrival >= 60 and impact.qa_expected_inspected < impact.uninspected_after_arrival // 3:
            advice.append(
                f"미검수 재고가 {impact.uninspected_after_arrival:,}개 쌓여 있습니다. QA 시간을 늘리면 불량 폭증·반품 손실을 크게 줄일 수 있습니다."
            )

        return DraftActionEvaluation(
            action=action,
            po_estimate=po_estimate,
            decision_cash_delta=decision_cash_delta,
            effective_ad_budget=effective_ad,
            voluntary_outflow_total=voluntary_total,
            projected_cash_end_next_week=impact.projected_cash_after_voluntary,
            simulated_forecast=impact.simulated_forecast,
            errors=errors,
            warnings=warnings,
            can_submit=(state.status == RunStatus.RUNNING and len(errors) == 0),
            impact=impact,
            cfo_advice=tuple(advice),
        )

    def submit_turn(
        self,
        run_id: str,
        action: WeeklyAction,
    ) -> tuple[WeekResult, list[dict[str, Any]]]:
        """GameService를 통해 1주를 실행·영속화하고 내러티브 응답을 반환한다."""
        result = self.game_service.submit_week(run_id=run_id, action=action)
        narratives = self.game_service.resolve_narratives(run_id=run_id, result=result)
        return result, narratives

    # ---------- 분석 탭 뷰모델 ----------

    def build_analytics_vm(self, run_id: str) -> AnalyticsVM:
        """재무제표·자산 구성 추이·주차별 운영 로그·B2B 계약·현금 원장 뷰모델을 생성한다."""
        state = self.game_service.get_state(run_id)
        config = self.game_service.load_config_for_run(run_id)
        reports = self.repo.load_reports(run_id)
        actions = self.repo.load_actions(run_id)
        event_log = self.repo.load_event_log(run_id)
        ledger = self.repo.load_ledger(run_id)

        ev_name_map = {e.id: e.name for e in config.events.events}
        action_by_week = {a.week: a for a in actions}
        report_by_week = {int(r["week"]): r for r in reports}
        events_by_week: dict[int, list[str]] = {}
        decisions_by_week: dict[int, list[str]] = {}
        for ev in event_log:
            ename = ev_name_map.get(ev.event_id, ev.event_id)
            if ev.status in ("FIRED", "PENDING_DECISION"):
                events_by_week.setdefault(ev.week, []).append(ename)
            elif ev.status == "RESOLVED" and ev.choice_id:
                decisions_by_week.setdefault(ev.week, []).append(f"{ename}→{ev.choice_id}")

        timeseries_rows: list[dict[str, Any]] = []
        weekly_log_rows: list[dict[str, Any]] = []

        prev_loss_cum = 0
        prev_op_cum = 0
        prev_rev_cum = 0
        for w in range(0, state.week + 1):
            snap = self.repo.load_snapshot(run_id, week=w)
            inv_val = compute_inventory_cost_value(snap)
            rec_val = snap.ledger.receivables_total()
            prep_val = compute_open_po_prepayments(snap)
            vat_liab = max(0, tax.compute_vat_payable(snap, config))
            oth_liab = compute_accrued_other_liabilities(snap)
            nw = compute_net_worth(snap, config)
            op_cum = snap.pnl.operating_profit()
            op_week = op_cum - prev_op_cum
            gap = compute_profitable_bankruptcy_gap(snap, config)

            timeseries_rows.append(
                {
                    "week": w,
                    "cash": snap.ledger.cash,
                    "operating_profit_cum": op_cum,
                    "operating_profit_week": op_week,
                    "gap": gap,
                    "inventory_value": inv_val,
                    "receivables": rec_val,
                    "prepayments": prep_val,
                    "liabilities": vat_liab + oth_liab,
                    "net_worth": nw,
                    "rating": snap.customer.rating,
                    "awareness": snap.marketing.awareness,
                    "cs_backlog": snap.customer.cs_backlog,
                }
            )

            loss_cum = snap.pnl.refunds_net + snap.pnl.write_offs
            if w >= 1:
                rep = report_by_week.get(w, {})
                sales = rep.get("sales") or {}
                act = action_by_week.get(w)
                rev_week = snap.pnl.revenue_net - prev_rev_cum
                loss_week = loss_cum - prev_loss_cum
                mer_cum = (
                    round(snap.pnl.revenue_net / snap.pnl.ad_spend, 2)
                    if snap.pnl.ad_spend > 0
                    else None
                )
                active_b2b = sum(1 for c in snap.b2b.contracts if c.status == "ACTIVE")

                act_parts: list[str] = []
                if act is not None:
                    if act.purchase_orders:
                        po_q = sum(p.qty for p in act.purchase_orders)
                        act_parts.append(f"발주 {po_q:,}개")
                    if act.ad_budget > 0:
                        act_parts.append(f"광고 {act.ad_budget // 10000:,}만")
                    act_parts.append(
                        f"시간(QA{act.time.qa}/CS{act.time.cs}/마{act.time.marketing}/B{act.time.b2b}/자{act.time.automation})"
                    )

                weekly_log_rows.append(
                    {
                        "주차": f"W{w:02d}",
                        "판매가": snap.price,
                        "B2C 판매": int(sales.get("b2c_sold", 0)),
                        "품절": int(sales.get("b2c_lost", 0)),
                        "B2B 출고": int(sales.get("b2b_shipped", 0)),
                        "주간 순매출": rev_week,
                        "주간 영업이익": op_week,
                        "기말 현금": snap.ledger.cash,
                        "반품·불량 손실": loss_week,
                        "광고 집행액": int(rep.get("ad_spend_actual", 0)),
                        "누적 MER": f"{mer_cum:.2f}x" if mer_cum is not None else "-",
                        "활성 B2B": active_b2b,
                        "평점": round(snap.customer.rating, 2),
                        "CS 백로그": snap.customer.cs_backlog,
                        "발동 이벤트": ", ".join(events_by_week.get(w, [])) or "-",
                        "이벤트 대응": ", ".join(decisions_by_week.get(w, [])) or "-",
                        "의사결정": " | ".join(act_parts) or "-",
                    }
                )

            prev_loss_cum = loss_cum
            prev_op_cum = op_cum
            prev_rev_cum = snap.pnl.revenue_net

        b2b_rows = [
            {
                "계약 ID": c.contract_id,
                "상태": c.status,
                "기간": f"W{c.start_week:02d}~W{c.end_week:02d}",
                "주당 납품량": c.qty_per_week,
                "납품 단가(VAT제외)": c.unit_price_net,
                "정산 시차": f"{c.payment_lag_weeks}주",
                "미달 경고": c.shortfall_strikes,
            }
            for c in state.b2b.contracts
        ]

        ledger_rows = [
            {
                "순번": e.seq,
                "주차": f"W{e.week:02d}",
                "단계": e.phase,
                "구분": e.type.value,
                "금액": e.amount,
                "거래 후 잔고": e.balance_after,
                "적요": e.memo,
            }
            for e in reversed(ledger)
        ]

        event_rows = [
            {
                "주차": f"W{e.week:02d}",
                "인스턴스": e.instance_id,
                "이벤트": ev_name_map.get(e.event_id, e.event_id),
                "상태": e.status,
                "선택지": e.choice_id or "-",
            }
            for e in reversed(event_log)
        ]

        pnl_summary = {
            "순매출(VAT 제외)": state.pnl.revenue_net,
            "매출원가(COGS)": -state.pnl.cogs,
            "플랫폼 수수료": -state.pnl.platform_fees,
            "3PL·B2B 물류비": -state.pnl.shipping,
            "반품 순매출 차감": -state.pnl.refunds_net,
            "불량·반품 폐기 손실": -state.pnl.write_offs,
            "광고비(VAT 제외)": -state.pnl.ad_spend,
            "고정비·구독료": -state.pnl.fixed_costs,
            "이벤트 비용(순)": state.pnl.event_gains - state.pnl.event_costs,
            "누적 영업이익": state.pnl.operating_profit(),
        }

        return AnalyticsVM(
            run_id=run_id,
            company_name=self.get_company_name(run_id),
            timeseries_rows=timeseries_rows,
            weekly_log_rows=list(reversed(weekly_log_rows)),
            b2b_contract_rows=b2b_rows,
            ledger_rows=ledger_rows,
            event_rows=event_rows,
            pnl_summary=pnl_summary,
        )

    # ---------- 게임 종료 사후 분석 & BalancedBot 동일 시드 맞대결 ----------

    def build_postmortem_vm(self, run_id: str) -> PostmortemVM:
        """PostmortemService 결과를 바탕으로 종료 성적표·파산 요약을 생성한다."""
        state = self.game_service.get_state(run_id)
        report = self.postmortem_service.analyze(run_id)
        reports = self.repo.load_reports(run_id)

        ratings = [state.customer.rating]
        for rep in reports:
            if "rating_end" in rep:
                ratings.append(float(rep["rating_end"]))
            if "rating_start" in rep:
                ratings.append(float(rep["rating_start"]))
        min_rating = min(ratings)

        sold_b2c = sum(int((r.get("sales") or {}).get("b2c_sold", 0)) for r in reports)
        sold_b2b = sum(int((r.get("sales") or {}).get("b2b_shipped", 0)) for r in reports)
        returns_loss = state.pnl.refunds_net + state.pnl.write_offs
        blended_mer = (
            state.pnl.revenue_net / state.pnl.ad_spend
            if state.pnl.ad_spend > 0
            else None
        )
        shortfall = -state.ledger.cash if (state.status == RunStatus.BANKRUPT and state.ledger.cash < 0) else 0
        rewind_target = max(0, state.week - 3)

        return PostmortemVM(
            run_id=run_id,
            company_name=self.get_company_name(run_id),
            seed=state.seed,
            scenario_id=state.scenario_id,
            report=report,
            min_rating=min_rating,
            final_rating=state.customer.rating,
            sold_b2c_total=sold_b2c,
            sold_b2b_total=sold_b2b,
            returns_and_defect_loss=returns_loss,
            blended_mer=blended_mer,
            cash_shortfall=shortfall,
            rewind_3w_target=rewind_target,
            can_rewind_3w=state.week >= 1,
        )

    def run_balanced_bot_benchmark(self, run_id: str) -> BenchmarkComparisonVM:
        """동일 시드·동일 설정으로 BalancedBot 1판을 실행해 사용자 성적과 맞대결 비교한다."""
        pm = self.build_postmortem_vm(run_id)
        config = self.game_service.load_config_for_run(run_id)
        batch_res = run_batch(
            config=config,
            num_seeds=1,
            seed_start=pm.seed,
            bots=[BalancedBot()],
        )
        bot_row = batch_res.rows[0]

        user_survived = pm.report.status == RunStatus.COMPLETED.value
        bot_survived = bot_row.status == RunStatus.COMPLETED.value

        if user_survived and not bot_survived:
            verdict = "CEO 승리 — BalancedBot이 파산한 동일 시장에서 52주 완주에 성공했습니다."
        elif not user_survived and bot_survived:
            verdict = "BalancedBot 우세 — 동일 시드에서 AI 봇은 52주를 완주했습니다. 파산 3주 전으로 되감아 재도전해 보세요."
        elif pm.report.net_worth_end > bot_row.net_worth_end:
            diff = pm.report.net_worth_end - bot_row.net_worth_end
            verdict = f"CEO 승리 — 최종 순자산에서 BalancedBot을 +{diff:,}원 앞섰습니다."
        elif pm.report.net_worth_end < bot_row.net_worth_end:
            diff = bot_row.net_worth_end - pm.report.net_worth_end
            verdict = f"BalancedBot 우세 — 최종 순자산에서 {diff:,}원 뒤처졌습니다."
        else:
            verdict = "무승부 — 최종 순자산이 정확히 동일합니다."

        return BenchmarkComparisonVM(
            seed=pm.seed,
            user_label=f"나 ({pm.company_name})",
            bot_label="BalancedBot (AI)",
            user_status=pm.report.status,
            bot_status=bot_row.status,
            user_final_week=pm.report.final_week,
            bot_final_week=bot_row.final_week,
            user_net_worth=pm.report.net_worth_end,
            bot_net_worth=bot_row.net_worth_end,
            user_cash_end=pm.report.cash_end,
            bot_cash_end=bot_row.cash_end,
            user_operating_profit=pm.report.operating_profit_cum,
            bot_operating_profit=bot_row.operating_profit_cum,
            user_min_rating=pm.min_rating,
            bot_min_rating=bot_row.min_rating,
            user_final_rating=pm.final_rating,
            bot_final_rating=bot_row.final_rating,
            user_profitable_bankruptcy=pm.report.is_profitable_bankruptcy,
            bot_profitable_bankruptcy=bot_row.profitable_bankruptcy,
            user_sold_total=pm.sold_b2c_total + pm.sold_b2b_total,
            bot_sold_total=bot_row.sold_b2c_total + bot_row.sold_b2b_total,
            verdict=verdict,
            bot_outcome=bot_row,
        )

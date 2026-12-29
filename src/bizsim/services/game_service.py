# 새 게임 시작, 주간 미리보기, 턴 진행 및 저장을 조율하는 유스케이스 서비스 모듈
from __future__ import annotations

import datetime as dt
import hashlib
import json
from pathlib import Path
from typing import Any

from bizsim.adapters.ai.template_narrator import TemplateNarrator
from bizsim.core.config.loader import load_config_from_dicts
from bizsim.core.config.models import Config
from bizsim.core.engine import new_game, run_week
from bizsim.core.errors import ActionValidationError
from bizsim.core.ports.narrative import NarrativePort, NewsContext, ReviewContext
from bizsim.core.ports.repository import RunRepository
from bizsim.core.preview import preview_week
from bizsim.core.state.action import WeeklyAction
from bizsim.core.state.company import CompanyState
from bizsim.core.state.report import WeekPreview, WeekResult
from bizsim.core.state.serde import canonical_json
from bizsim.core.validation import validate_action


def make_run_dir(runs_root: str | Path, run_id: str) -> Path:
    """날짜와 실행 ID 기준 실행 산출물 디렉토리(runs/YYYY-MM-DD/<run_id>/)를 생성한다."""
    today = dt.date.today().isoformat()
    target = Path(runs_root) / today / run_id
    target.mkdir(parents=True, exist_ok=True)
    return target


class GameService:
    """코어 엔진과 저장소·내레이터 포트를 조합해 게임 생명주기를 관리한다."""

    def __init__(
        self,
        repository: RunRepository,
        narrator: NarrativePort | None = None,
    ) -> None:
        self.repository = repository
        self.narrator = narrator if narrator is not None else TemplateNarrator()

    def start_new_run(
        self,
        config: Config,
        seed: int,
        run_id: str | None = None,
        snapshot_dir: Path | None = None,
    ) -> CompanyState:
        """새 런을 생성하고 초기 스냅샷과 설정 사본을 영속화한다."""
        now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
        resolved_id = run_id or f"run-{dt.datetime.now().strftime('%H%M%S')}-s{seed}"
        state = new_game(config=config, seed=seed, run_id=resolved_id)
        self.repository.create_run(
            state=state,
            config_bundle=config.raw_bundle,
            created_at=now_iso,
        )
        if snapshot_dir is not None:
            snapshot_dir.mkdir(parents=True, exist_ok=True)
            (snapshot_dir / "config_snapshot.json").write_text(
                json.dumps(config.raw_bundle, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        return state

    def load_config_for_run(self, run_id: str) -> Config:
        """런에 박제된 원본 설정 번들로부터 Config를 복원한다."""
        bundle = self.repository.get_config_bundle(run_id)
        return load_config_from_dicts(bundle["scenario"], bundle["balance"], bundle["events"])

    def get_state(self, run_id: str, week: int | None = None) -> CompanyState:
        return self.repository.load_snapshot(run_id, week=week)

    def get_preview(self, run_id: str) -> WeekPreview:
        state = self.repository.load_snapshot(run_id)
        config = self.load_config_for_run(run_id)
        return preview_week(state, config)

    def submit_week(
        self,
        run_id: str,
        action: WeeklyAction,
        strict_voluntary_check: bool = True,
    ) -> WeekResult:
        """의사결정을 검증하고 1주를 실행한 뒤 결과를 원자적으로 저장한다."""
        state = self.repository.load_snapshot(run_id)
        config = self.load_config_for_run(run_id)
        issues = validate_action(state, action, config)
        errors = [
            it
            for it in issues
            if it.severity == "error" and (strict_voluntary_check or it.code != "V05")
        ]
        if errors:
            raise ActionValidationError(errors)

        result = run_week(state, action, config)
        latest_metrics = result.new_state.history[-1] if result.new_state.history else None
        self.repository.save_week(
            run_id=run_id,
            action=action,
            state=result.new_state,
            report=result.report,
            metrics=latest_metrics,
            ledger_entries=result.ledger_entries,
            event_log=result.event_log,
        )
        return result

    def resolve_narratives(self, run_id: str, result: WeekResult) -> list[dict[str, Any]]:
        """리포트의 내러티브 요청을 캐시 우선으로 생성·반환한다."""
        outputs: list[dict[str, Any]] = []
        state = result.new_state
        for req in result.report.narrative_requests:
            req_hash = hashlib.sha256(
                canonical_json({"kind": req.kind, "week": req.week, "payload": req.payload}).encode("utf-8")
            ).hexdigest()
            cached = self.repository.get_cached_narrative(run_id, req.week, req_hash)
            if cached is not None:
                outputs.append(cached)
                continue

            if req.kind == "reviews":
                p = req.payload
                reviews = self.narrator.customer_reviews(
                    ReviewContext(
                        week=req.week,
                        product_name=str(p["product_name"]),
                        rating=float(p["rating"]),
                        sold_units=int(p["sold_units"]),
                        defects_shipped=float(p["defects_shipped"]),
                        cs_backlog=int(p["cs_backlog"]),
                        seed=state.seed,
                    )
                )
                resp = {
                    "kind": "reviews",
                    "items": [{"stars": r.stars, "title": r.title, "body": r.body} for r in reviews],
                }
                provider = getattr(self.narrator, "PROVIDER", "custom")
            elif req.kind == "market_news":
                p = req.payload
                news = self.narrator.market_news(
                    NewsContext(
                        week=req.week,
                        product_name=str(p["product_name"]),
                        events_fired=tuple(p["events_fired"]),
                        competitor_count=int(p["competitor_count"]),
                        price=int(p["price"]),
                        seed=state.seed,
                        extra={},
                    )
                )
                resp = {"kind": "market_news", "headline": news.headline, "body": news.body}
                provider = news.provider
            else:
                continue

            self.repository.save_cached_narrative(run_id, req.week, req_hash, provider, resp)
            outputs.append(resp)
        return outputs

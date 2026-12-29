# SQLite 기반 스냅샷·원장·이벤트·리플레이 저장소 어댑터 구현 모듈
from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from bizsim.core.ports.repository import RunMetadata, RunRepository
from bizsim.core.state.action import WeeklyAction
from bizsim.core.state.company import CompanyState
from bizsim.core.state.events import EventLogEntry
from bizsim.core.state.ledger import EntryType, LedgerEntry
from bizsim.core.state.report import WeekMetrics, WeekReport
from bizsim.core.state.serde import (
    action_from_dict,
    action_to_dict,
    canonical_json,
    metrics_to_dict,
    report_to_dict,
    state_from_dict,
    state_hash,
    state_to_dict,
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    parent_run_id TEXT,
    branch_week INTEGER,
    created_at TEXT NOT NULL,
    seed INTEGER NOT NULL,
    scenario_id TEXT NOT NULL,
    config_hash TEXT NOT NULL,
    config_json TEXT NOT NULL,
    engine_version TEXT NOT NULL,
    status TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS snapshots (
    run_id TEXT NOT NULL,
    week INTEGER NOT NULL,
    state_json TEXT NOT NULL,
    state_hash TEXT NOT NULL,
    PRIMARY KEY (run_id, week)
);

CREATE TABLE IF NOT EXISTS actions (
    run_id TEXT NOT NULL,
    week INTEGER NOT NULL,
    action_json TEXT NOT NULL,
    PRIMARY KEY (run_id, week)
);

CREATE TABLE IF NOT EXISTS ledger_entries (
    run_id TEXT NOT NULL,
    seq INTEGER NOT NULL,
    week INTEGER NOT NULL,
    phase TEXT NOT NULL,
    type TEXT NOT NULL,
    amount INTEGER NOT NULL,
    balance_after INTEGER NOT NULL,
    ref_id TEXT,
    memo TEXT NOT NULL,
    PRIMARY KEY (run_id, seq)
);

CREATE TABLE IF NOT EXISTS event_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    week INTEGER NOT NULL,
    instance_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    status TEXT NOT NULL,
    choice_id TEXT,
    effects_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS weekly_metrics (
    run_id TEXT NOT NULL,
    week INTEGER NOT NULL,
    metrics_json TEXT NOT NULL,
    report_json TEXT NOT NULL,
    PRIMARY KEY (run_id, week)
);

CREATE TABLE IF NOT EXISTS narratives (
    run_id TEXT NOT NULL,
    week INTEGER NOT NULL,
    request_hash TEXT NOT NULL,
    provider TEXT NOT NULL,
    response_json TEXT NOT NULL,
    PRIMARY KEY (run_id, week, request_hash)
);
"""


class SqliteRepository(RunRepository):
    """sqlite3 표준 라이브러리로 RunRepository 포트를 구현한다."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        if str(db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(_SCHEMA_SQL)

    def create_run(
        self,
        state: CompanyState,
        config_bundle: dict[str, Any],
        created_at: str,
        parent_run_id: str | None = None,
        branch_week: int | None = None,
    ) -> None:
        state_json = canonical_json(state_to_dict(state))
        shash = state_hash(state)
        config_json = canonical_json(config_bundle)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (
                    run_id, parent_run_id, branch_week, created_at, seed,
                    scenario_id, config_hash, config_json, engine_version, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    state.run_id,
                    parent_run_id,
                    branch_week,
                    created_at,
                    state.seed,
                    state.scenario_id,
                    state.config_hash,
                    config_json,
                    state.engine_version,
                    state.status.value,
                ),
            )
            conn.execute(
                """
                INSERT INTO snapshots (run_id, week, state_json, state_hash)
                VALUES (?, ?, ?, ?)
                """,
                (state.run_id, state.week, state_json, shash),
            )

    def copy_run_prefix(
        self,
        source_run_id: str,
        new_run_id: str,
        up_to_week: int,
        created_at: str,
    ) -> None:
        """원본 런의 0..up_to_week 이력을 새 분기 런으로 불변 복사한다."""
        with self._connect() as conn:
            src_run = conn.execute(
                "SELECT * FROM runs WHERE run_id = ?", (source_run_id,)
            ).fetchone()
            if src_run is None:
                raise KeyError(f"존재하지 않는 원본 런: {source_run_id}")

            snap_row = conn.execute(
                "SELECT state_json FROM snapshots WHERE run_id = ? AND week = ?",
                (source_run_id, up_to_week),
            ).fetchone()
            if snap_row is None:
                raise KeyError(f"스냅샷 없음: {source_run_id} week={up_to_week}")
            branch_state = state_from_dict(json.loads(snap_row["state_json"]))

            conn.execute(
                """
                INSERT INTO runs (
                    run_id, parent_run_id, branch_week, created_at, seed,
                    scenario_id, config_hash, config_json, engine_version, status
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_run_id,
                    source_run_id,
                    up_to_week,
                    created_at,
                    int(src_run["seed"]),
                    str(src_run["scenario_id"]),
                    str(src_run["config_hash"]),
                    str(src_run["config_json"]),
                    str(src_run["engine_version"]),
                    branch_state.status.value,
                ),
            )

            # 스냅샷 복사 (run_id 필드 갱신)
            snaps = conn.execute(
                "SELECT week, state_json FROM snapshots WHERE run_id = ? AND week <= ? ORDER BY week",
                (source_run_id, up_to_week),
            ).fetchall()
            for row in snaps:
                st = state_from_dict(json.loads(row["state_json"]))
                st.run_id = new_run_id
                conn.execute(
                    "INSERT INTO snapshots (run_id, week, state_json, state_hash) VALUES (?, ?, ?, ?)",
                    (new_run_id, int(row["week"]), canonical_json(state_to_dict(st)), state_hash(st)),
                )

            conn.execute(
                """
                INSERT INTO actions (run_id, week, action_json)
                SELECT ?, week, action_json FROM actions WHERE run_id = ? AND week <= ?
                """,
                (new_run_id, source_run_id, up_to_week),
            )
            conn.execute(
                """
                INSERT INTO ledger_entries (run_id, seq, week, phase, type, amount, balance_after, ref_id, memo)
                SELECT ?, seq, week, phase, type, amount, balance_after, ref_id, memo
                FROM ledger_entries WHERE run_id = ? AND week <= ?
                """,
                (new_run_id, source_run_id, up_to_week),
            )
            conn.execute(
                """
                INSERT INTO event_log (run_id, week, instance_id, event_id, status, choice_id, effects_json)
                SELECT ?, week, instance_id, event_id, status, choice_id, effects_json
                FROM event_log WHERE run_id = ? AND week <= ?
                """,
                (new_run_id, source_run_id, up_to_week),
            )
            conn.execute(
                """
                INSERT INTO weekly_metrics (run_id, week, metrics_json, report_json)
                SELECT ?, week, metrics_json, report_json
                FROM weekly_metrics WHERE run_id = ? AND week <= ?
                """,
                (new_run_id, source_run_id, up_to_week),
            )

    def save_week(
        self,
        run_id: str,
        action: WeeklyAction,
        state: CompanyState,
        report: WeekReport,
        metrics: WeekMetrics | None,
        ledger_entries: list[LedgerEntry],
        event_log: list[EventLogEntry],
    ) -> None:
        state_json = canonical_json(state_to_dict(state))
        shash = state_hash(state)
        action_json = canonical_json(action_to_dict(action))
        metrics_json = canonical_json(metrics_to_dict(metrics) if metrics is not None else {})
        report_json = canonical_json(report_to_dict(report))

        with self._connect() as conn:
            conn.execute(
                "INSERT INTO snapshots (run_id, week, state_json, state_hash) VALUES (?, ?, ?, ?)",
                (run_id, state.week, state_json, shash),
            )
            conn.execute(
                "INSERT INTO actions (run_id, week, action_json) VALUES (?, ?, ?)",
                (run_id, action.week, action_json),
            )
            for entry in ledger_entries:
                conn.execute(
                    """
                    INSERT INTO ledger_entries (
                        run_id, seq, week, phase, type, amount, balance_after, ref_id, memo
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        entry.seq,
                        entry.week,
                        entry.phase,
                        entry.type.value,
                        entry.amount,
                        entry.balance_after,
                        entry.ref_id,
                        entry.memo,
                    ),
                )
            for ev in event_log:
                conn.execute(
                    """
                    INSERT INTO event_log (
                        run_id, week, instance_id, event_id, status, choice_id, effects_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        run_id,
                        ev.week,
                        ev.instance_id,
                        ev.event_id,
                        ev.status,
                        ev.choice_id,
                        canonical_json(ev.effects),
                    ),
                )
            conn.execute(
                """
                INSERT INTO weekly_metrics (run_id, week, metrics_json, report_json)
                VALUES (?, ?, ?, ?)
                """,
                (run_id, state.week, metrics_json, report_json),
            )
            conn.execute(
                "UPDATE runs SET status = ? WHERE run_id = ?",
                (state.status.value, run_id),
            )

    def get_run_metadata(self, run_id: str) -> RunMetadata | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        return RunMetadata(
            run_id=str(row["run_id"]),
            parent_run_id=row["parent_run_id"],
            branch_week=row["branch_week"],
            created_at=str(row["created_at"]),
            seed=int(row["seed"]),
            scenario_id=str(row["scenario_id"]),
            config_hash=str(row["config_hash"]),
            engine_version=str(row["engine_version"]),
            status=str(row["status"]),
        )

    def get_config_bundle(self, run_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT config_json FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            raise KeyError(f"존재하지 않는 런: {run_id}")
        return json.loads(row["config_json"])

    def list_runs(self) -> list[RunMetadata]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM runs ORDER BY created_at DESC, run_id ASC").fetchall()
        return [
            RunMetadata(
                run_id=str(r["run_id"]),
                parent_run_id=r["parent_run_id"],
                branch_week=r["branch_week"],
                created_at=str(r["created_at"]),
                seed=int(r["seed"]),
                scenario_id=str(r["scenario_id"]),
                config_hash=str(r["config_hash"]),
                engine_version=str(r["engine_version"]),
                status=str(r["status"]),
            )
            for r in rows
        ]

    def load_snapshot(self, run_id: str, week: int | None = None) -> CompanyState:
        with self._connect() as conn:
            if week is None:
                row = conn.execute(
                    "SELECT state_json FROM snapshots WHERE run_id = ? ORDER BY week DESC LIMIT 1",
                    (run_id,),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT state_json FROM snapshots WHERE run_id = ? AND week = ?",
                    (run_id, week),
                ).fetchone()
        if row is None:
            raise KeyError(f"스냅샷 없음: run_id={run_id}, week={week}")
        return state_from_dict(json.loads(row["state_json"]))

    def load_snapshot_hash(self, run_id: str, week: int) -> str:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT state_hash FROM snapshots WHERE run_id = ? AND week = ?",
                (run_id, week),
            ).fetchone()
        if row is None:
            raise KeyError(f"스냅샷 해시 없음: run_id={run_id}, week={week}")
        return str(row["state_hash"])

    def load_actions(self, run_id: str, up_to_week: int | None = None) -> list[WeeklyAction]:
        with self._connect() as conn:
            if up_to_week is None:
                rows = conn.execute(
                    "SELECT action_json FROM actions WHERE run_id = ? ORDER BY week ASC",
                    (run_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT action_json FROM actions WHERE run_id = ? AND week <= ? ORDER BY week ASC",
                    (run_id, up_to_week),
                ).fetchall()
        return [action_from_dict(json.loads(r["action_json"])) for r in rows]

    def load_ledger(self, run_id: str) -> list[LedgerEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM ledger_entries WHERE run_id = ? ORDER BY seq ASC",
                (run_id,),
            ).fetchall()
        return [
            LedgerEntry(
                seq=int(r["seq"]),
                week=int(r["week"]),
                phase=str(r["phase"]),
                type=EntryType(r["type"]),
                amount=int(r["amount"]),
                balance_after=int(r["balance_after"]),
                ref_id=r["ref_id"],
                memo=str(r["memo"]),
            )
            for r in rows
        ]

    def load_event_log(self, run_id: str) -> list[EventLogEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM event_log WHERE run_id = ? ORDER BY id ASC",
                (run_id,),
            ).fetchall()
        return [
            EventLogEntry(
                week=int(r["week"]),
                instance_id=str(r["instance_id"]),
                event_id=str(r["event_id"]),
                status=str(r["status"]),
                choice_id=r["choice_id"],
                effects=json.loads(r["effects_json"]),
            )
            for r in rows
        ]

    def load_reports(self, run_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT report_json FROM weekly_metrics WHERE run_id = ? ORDER BY week ASC",
                (run_id,),
            ).fetchall()
        return [json.loads(r["report_json"]) for r in rows]

    def get_cached_narrative(self, run_id: str, week: int, request_hash: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT response_json FROM narratives WHERE run_id = ? AND week = ? AND request_hash = ?",
                (run_id, week, request_hash),
            ).fetchone()
        return None if row is None else json.loads(row["response_json"])

    def save_cached_narrative(
        self,
        run_id: str,
        week: int,
        request_hash: str,
        provider: str,
        response: dict[str, Any],
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO narratives (run_id, week, request_hash, provider, response_json)
                VALUES (?, ?, ?, ?, ?)
                """,
                (run_id, week, request_hash, provider, canonical_json(response)),
            )

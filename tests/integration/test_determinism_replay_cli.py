# 결정론적 해시 시퀀스, 스냅샷 리플레이/분기, CLI E2E 및 봇 200시드 밸런스 검증 통합 테스트 모듈
from __future__ import annotations

from pathlib import Path

from bizsim.adapters.persistence.sqlite_repo import SqliteRepository
from bizsim.core.config.models import Config
from bizsim.core.engine import new_game, run_week
from bizsim.core.state.company import RunStatus
from bizsim.core.state.serde import state_hash
from bizsim.interfaces.cli.main import main as cli_main
from bizsim.services.batch_runner import run_batch
from bizsim.services.bots import BalancedBot
from bizsim.services.game_service import GameService
from bizsim.services.postmortem_service import PostmortemService
from bizsim.services.replay_service import ReplayService


def test_determinism_hash_sequence(default_config: Config) -> None:
    """시드 3개 × 52주 × 2회 실행 시 모든 주차의 state_hash가 완전 일치한다."""
    bot = BalancedBot()
    for seed in (7, 42, 1234):
        seq1: list[str] = []
        s1 = new_game(default_config, seed=seed, run_id=f"det-{seed}")
        seq1.append(state_hash(s1))
        for _ in range(52):
            if s1.status != RunStatus.RUNNING:
                break
            act = bot.decide(s1, default_config)
            s1 = run_week(s1, act, default_config).new_state
            seq1.append(state_hash(s1))

        seq2: list[str] = []
        s2 = new_game(default_config, seed=seed, run_id=f"det-{seed}")
        seq2.append(state_hash(s2))
        for _ in range(52):
            if s2.status != RunStatus.RUNNING:
                break
            act = bot.decide(s2, default_config)
            s2 = run_week(s2, act, default_config).new_state
            seq2.append(state_hash(s2))

        assert seq1 == seq2
        assert len(seq1) > 10


def test_replay_from_snapshot(default_config: Config, tmp_path: Path) -> None:
    """20주차 스냅샷에서 분기 생성 후 동일 행동 재적용 시 21~52주차 해시 일치 및 원본 불변."""
    db_path = tmp_path / "sim.sqlite"
    repo = SqliteRepository(db_path)
    svc = GameService(repo)
    replay = ReplayService(repo)
    bot = BalancedBot()

    state = svc.start_new_run(default_config, seed=42, run_id="orig-run", snapshot_dir=tmp_path)
    recorded_actions = []
    for _ in range(52):
        if state.status != RunStatus.RUNNING:
            break
        act = bot.decide(state, default_config)
        recorded_actions.append(act)
        res = svc.submit_week("orig-run", act)
        state = res.new_state

    # 전체 이력 결정론 검증
    verified = replay.verify_determinism("orig-run")
    assert len(verified) == state.week + 1

    branch_week = min(20, state.week)
    branch_state = replay.rewind_and_branch("orig-run", target_week=branch_week, new_run_id="branch-run")
    assert branch_state.week == branch_week
    assert branch_state.run_id == "branch-run"

    # 분기 런에 원본 21~끝 주차 동일 행동 재적용
    for act in recorded_actions[branch_week:]:
        if branch_state.status != RunStatus.RUNNING:
            break
        res = svc.submit_week("branch-run", act)
        branch_state = res.new_state
        orig_snap = repo.load_snapshot("orig-run", week=branch_state.week)
        orig_snap.run_id = "branch-run"
        assert state_hash(branch_state) == state_hash(orig_snap)

    # 포스트모템 검증
    pm = PostmortemService(repo).analyze("orig-run")
    assert pm.final_week == state.week


def test_cli_e2e_commands(tmp_path: Path) -> None:
    """CLI의 new(--no-play), status, rewind, report, batch 명령이 오류 없이 동작한다."""
    runs_dir = tmp_path / "runs"
    assert cli_main(["--runs-dir", str(runs_dir), "new", "--seed", "42", "--run-id", "cli-test", "--no-play"]) == 0
    assert cli_main(["--runs-dir", str(runs_dir), "status", "--run-id", "cli-test"]) == 0
    assert cli_main(["--runs-dir", str(runs_dir), "rewind", "--run-id", "cli-test", "--week", "0", "--new-run-id", "cli-branch"]) == 0
    assert cli_main(["--runs-dir", str(runs_dir), "report", "--run-id", "cli-test"]) == 0
    out_csv = tmp_path / "batch.csv"
    assert cli_main(["--runs-dir", str(runs_dir), "batch", "--seeds", "5", "--output", str(out_csv)]) == 0
    assert out_csv.exists()


def test_batch_balance_200_seeds(default_config: Config, tmp_path: Path) -> None:
    """Phase 1 DoD: 봇 3종 × 시드 200개 일괄 실행 30초 이내 + 1차 밸런스 목표 충족."""
    out_csv = tmp_path / "batch_200.csv"
    res = run_batch(default_config, num_seeds=200, output_csv=out_csv)
    assert res.elapsed_seconds < 30.0
    assert out_csv.exists()

    by_name = {s.bot_name: s for s in res.summaries}
    init_cap = default_config.scenario.initial.cash

    passive = by_name["PassiveBot"]
    reckless = by_name["RecklessBot"]
    balanced = by_name["BalancedBot"]

    assert passive.median_net_worth < init_cap, f"PassiveBot 중앙 순자산이 초기자본 이상: {passive}"
    assert reckless.bankruptcy_rate >= 0.60, f"RecklessBot 파산율 미달: {reckless}"
    assert balanced.pct_above_initial_capital >= 0.50, f"BalancedBot 초기자본 초과율 미달: {balanced}"

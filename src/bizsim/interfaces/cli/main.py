# 가상 1인 소기업 경영 시뮬레이터 대화형 CLI 진입점 모듈
from __future__ import annotations

import argparse
import datetime as dt
import math
import sys
from pathlib import Path
from typing import Sequence

from bizsim.adapters.persistence.sqlite_repo import SqliteRepository
from bizsim.core.errors import ActionValidationError, BizSimError
from bizsim.core.scoring import compute_net_worth
from bizsim.core.state.action import (
    DecisionResponse,
    PurchaseOrderRequest,
    TimeAllocation,
    WeeklyAction,
)
from bizsim.core.state.company import RunStatus
from bizsim.core.state.report import WeekPreview, WeekReport
from bizsim.services.batch_runner import run_batch
from bizsim.services.config_io import load_config_from_dir
from bizsim.services.diagnosis_report import render_terminal_diagnosis, write_diagnosis_markdown
from bizsim.services.game_service import GameService, make_run_dir
from bizsim.services.postmortem_service import PostmortemService
from bizsim.services.replay_service import ReplayService


def _default_runs_root() -> Path:
    return Path(__file__).resolve().parents[4] / "runs"


def _find_db_for_run(runs_root: Path, run_id: str) -> Path | None:
    if not runs_root.exists():
        return None
    for candidate in sorted(runs_root.rglob("sim.sqlite"), reverse=True):
        if candidate.parent.name == run_id:
            return candidate
    # 분기 런이 원본 DB에 함께 저장된 경우 탐색
    for candidate in sorted(runs_root.rglob("sim.sqlite"), reverse=True):
        repo = SqliteRepository(candidate)
        if repo.get_run_metadata(run_id) is not None:
            return candidate
    return None


def _prompt_int(label: str, default: int) -> int:
    raw = input(f"  {label} [기본 {default}]: ").strip()
    if not raw:
        return default
    return int(raw.replace(",", ""))


def _print_preview(preview: WeekPreview) -> None:
    print(f"\n================ {preview.week}주차 의사결정 미리보기 ================")
    print(f"기초 현금      {preview.cash_start:>13,}원")
    print(f"확정 입금      {preview.scheduled_inflows:>13,}원")
    out_total = sum(amt for _, amt in preview.mandatory_outflows)
    print(f"확정 강제 출금 {-out_total:>13,}원")
    for etype, amt in preview.mandatory_outflows:
        print(f"   - {etype.value:<24} {-amt:>12,}원")
    print(f"출금 후 현금   {preview.cash_after_mandatory:>13,}원")
    print(f"입고 예정 PO   {', '.join(preview.arrivals) if preview.arrivals else '없음'}")
    print(f"입고 후 재고   {preview.sellable_stock_after_arrival:>10,}개")
    print(
        f"주간 시간      총 {preview.hours_total:.1f}h | 고정 운영 {preview.forced_ops_hours:.1f}h | "
        f"배분 가능 {preview.allocatable_hours:.1f}h (CS 강제 {preview.forced_cs_hours:.1f}h)"
    )
    fc_str = " / ".join(f"W{w}:{bal:,}" for w, bal in preview.cash_forecast)
    print(f"6주 현금 예측  {fc_str}")
    for w in preview.warnings:
        print(f"  [경고] {w}")
    if preview.pending_decisions:
        print("\n[미결 이벤트 선택지]")
        for dp in preview.pending_decisions:
            print(f"  * {dp.event_name} ({dp.instance_id}, 기한 W{dp.deadline_week})")
            for ch in dp.choices:
                status = "[잔고 부족 차단]" if ch.blocked_by_cash else "[선택 가능]"
                print(
                    f"      - {ch.choice_id:<14} {ch.label} "
                    f"(예상 현금 {ch.estimated_cash_delta:+,}원) {status}"
                )


def _print_report(report: WeekReport) -> None:
    print(f"\n---------------- {report.week}주차 결과 ({report.status}) ----------------")
    print(
        f"현금 {report.cash_start:,}원 -> {report.cash_end:,}원 | "
        f"미수금 {report.receivables_end:,}원 | 재고 {report.inventory_units_end:,}개"
    )
    print(
        f"주간 영업이익(VAT 제외) {report.operating_profit_week:+,}원 | "
        f"누적 영업이익 {report.operating_profit_cum:+,}원 | 순자산 {report.net_worth_end:,}원"
    )
    if report.sales is not None:
        s = report.sales
        print(
            f"판매 B2C {s.b2c_sold}/{s.b2c_demand}개(품절 {s.b2c_lost}) | "
            f"B2B {s.b2b_shipped}/{s.b2b_requested}개 | 광고비 {report.ad_spend_actual:,}원(낭비 {report.ad_wasted:,}원)"
        )
    print(
        f"평점 {report.rating_start:.2f} -> {report.rating_end:.2f} | "
        f"CS 백로그 {report.cs_backlog_start} -> {report.cs_backlog_end}"
    )
    if report.events_fired:
        print(f"발동 이벤트    {', '.join(report.events_fired)}")
    for w in report.warnings:
        print(f"  [알림] {w}")


def _interactive_loop(svc: GameService, run_id: str) -> int:
    while True:
        state = svc.get_state(run_id)
        if state.status != RunStatus.RUNNING:
            print(f"\n게임이 종료되었습니다 ({state.status.value}, {state.week}주차).")
            break

        preview = svc.get_preview(run_id)
        _print_preview(preview)
        config = svc.load_config_for_run(run_id)
        supplier = config.scenario.suppliers[0]

        if preview.will_bankrupt_before_decision:
            print("\n강제 출금으로 인해 이번 주에 파산이 확정됩니다. 엔터를 눌러 결산합니다.")
            input()
            action = WeeklyAction(week=preview.week)
            res = svc.submit_week(run_id, action)
            _print_report(res.report)
            break

        cmd = input("\n진행하려면 엔터, 중단하려면 q를 입력하세요: ").strip().lower()
        if cmd == "q":
            print(f"런 '{run_id}'이 {state.week}주차 상태로 저장되어 있습니다.")
            return 0

        try:
            decisions: list[DecisionResponse] = []
            for dp in preview.pending_decisions:
                cid = input(
                    f"  이벤트 {dp.instance_id} 선택지 ID [기본 {dp.default_choice}]: "
                ).strip() or dp.default_choice
                decisions.append(DecisionResponse(dp.instance_id, cid))

            max_h = int(math.floor(preview.allocatable_hours))
            min_cs = min(max_h, int(math.ceil(preview.forced_cs_hours)))
            print(f"\n[시간 배분] 최대 {max_h}시간 (CS 최소 권장 {min_cs}시간)")
            cs_h = _prompt_int("CS 대응 시간", min_cs)
            qa_h = _prompt_int("품질 검수(QA) 시간", 0)
            mkt_h = _prompt_int("마케팅 시간", 0)
            b2b_h = _prompt_int("B2B 영업 시간", 0)
            auto_h = _prompt_int("업무 자동화 시간", 0)

            price_raw = input(
                f"  판매가 변경(현재 {state.price:,}원, 유지하려면 엔터): "
            ).strip()
            new_price = int(price_raw.replace(",", "")) if price_raw else None
            ad_budget = _prompt_int("주간 광고비(원)", 0)
            po_qty = _prompt_int(f"공장 발주 수량({supplier.id}, MOQ {supplier.moq}, 미발주 0)", 0)
            pos = (PurchaseOrderRequest(supplier.id, po_qty),) if po_qty > 0 else ()

            action = WeeklyAction(
                week=preview.week,
                time=TimeAllocation(qa=qa_h, cs=cs_h, marketing=mkt_h, b2b=b2b_h, automation=auto_h),
                price=new_price,
                ad_budget=ad_budget,
                purchase_orders=pos,
                decisions=tuple(decisions),
            )
            res = svc.submit_week(run_id, action)
            _print_report(res.report)
            for item in svc.resolve_narratives(run_id, res):
                if item["kind"] == "market_news":
                    print(f"  [뉴스] {item['headline']} - {item['body']}")
                elif item["kind"] == "reviews":
                    for rv in item["items"]:
                        print(f"  [리뷰 ★{rv['stars']}] {rv['title']} - {rv['body']}")
        except (ValueError, ActionValidationError) as exc:
            print(f"\n[입력 오류] {exc}")
            print("값을 다시 입력해 주세요.")
        except BizSimError as exc:
            print(f"\n[시뮬레이션 오류] {exc}")
            return 1
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="bizsim",
        description="가상 1인 소기업 경영 시뮬레이터 (52주 턴제 CLI)",
    )
    parser.add_argument("--runs-dir", type=Path, default=_default_runs_root(), help="런 저장 루트 디렉토리")
    parser.add_argument("--db", type=Path, default=None, help="직접 지정할 SQLite DB 경로")
    sub = parser.add_subparsers(dest="command", required=True)

    p_new = sub.add_parser("new", help="새 시뮬레이션 런 생성 및 선택적 즉시 플레이")
    p_new.add_argument("--seed", type=int, default=42, help="난수 시드")
    p_new.add_argument("--run-id", type=str, default=None, help="실행 ID")
    p_new.add_argument("--config-dir", type=Path, default=None, help="설정 디렉토리 경로")
    p_new.add_argument("--no-play", action="store_true", help="생성만 하고 대화형 루프는 실행하지 않음")

    p_play = sub.add_parser("play", help="저장된 런 이어하기")
    p_play.add_argument("--run-id", required=True, help="실행 ID")

    p_status = sub.add_parser("status", help="현재 상태 요약 출력")
    p_status.add_argument("--run-id", required=True, help="실행 ID")

    p_rewind = sub.add_parser("rewind", help="특정 주차로 되감아 새 분기 런 생성")
    p_rewind.add_argument("--run-id", required=True, help="원본 실행 ID")
    p_rewind.add_argument("--week", type=int, required=True, help="되감을 주차(0..현재주차)")
    p_rewind.add_argument("--new-run-id", type=str, default=None, help="분기 실행 ID")

    p_report = sub.add_parser("report", help="포스트모템 분석 리포트 출력")
    p_report.add_argument("--run-id", required=True, help="실행 ID")

    p_batch = sub.add_parser("batch", help="봇 3종 다중 시드 밸런스 배치 실행")
    p_batch.add_argument("--seeds", type=int, default=200, help="시드 수")
    p_batch.add_argument("--config-dir", type=Path, default=None, help="설정 디렉토리 경로")
    p_batch.add_argument("--output", type=Path, default=None, help="결과 CSV 저장 경로")
    p_batch.add_argument("--diagnosis-md", type=Path, default=None, help="5대 정밀 진단 마크다운 리포트 저장 경로")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "batch":
        config = load_config_from_dir(args.config_dir)
        out_csv = args.output
        if out_csv is None:
            today = dt.date.today().isoformat()
            out_csv = args.runs_dir / today / f"batch-s{args.seeds}" / "batch_results.csv"
        res = run_batch(config=config, num_seeds=args.seeds, output_csv=out_csv)
        print(f"배치 완료 ({args.seeds}시드 x {len(res.summaries)}봇, {res.elapsed_seconds:.2f}초 소요)")
        for s in res.summaries:
            print(
                f"  - {s.bot_name:<12} 생존 {s.survival_rate*100:5.1f}% | 파산 {s.bankruptcy_rate*100:5.1f}% "
                f"(흑자도산 {s.profitable_bankruptcy_rate*100:4.1f}%) | "
                f"중앙 순자산 {s.median_net_worth:>12,.0f}원 | 초기자본 초과 {s.pct_above_initial_capital*100:5.1f}%"
            )
        print(f"CSV 저장 경로  {out_csv}")
        diag_text = render_terminal_diagnosis(res)
        if diag_text:
            print(diag_text)
        if args.diagnosis_md is not None:
            saved_md = write_diagnosis_markdown(res, args.diagnosis_md)
            print(f"진단 리포트 저장 경로  {saved_md}")
        return 0

    if args.command == "new":
        config = load_config_from_dir(args.config_dir)
        run_id = args.run_id or f"run-{dt.datetime.now().strftime('%H%M%S')}-s{args.seed}"
        if args.db is not None:
            db_path = args.db
            snap_dir = db_path.parent
        else:
            snap_dir = make_run_dir(args.runs_dir, run_id)
            db_path = snap_dir / "sim.sqlite"
        repo = SqliteRepository(db_path)
        svc = GameService(repo)
        state = svc.start_new_run(config=config, seed=args.seed, run_id=run_id, snapshot_dir=snap_dir)
        print(
            f"새 런 생성 완료 (run_id={state.run_id}, seed={state.seed}, "
            f"초기자본={state.ledger.cash:,}원, DB={db_path})"
        )
        if args.no_play:
            return 0
        return _interactive_loop(svc, state.run_id)

    db_path = args.db if args.db is not None else _find_db_for_run(args.runs_dir, args.run_id)
    if db_path is None or not db_path.exists():
        print(f"런 '{args.run_id}'의 데이터베이스를 찾을 수 없습니다.", file=sys.stderr)
        return 1

    repo = SqliteRepository(db_path)
    svc = GameService(repo)

    if args.command == "play":
        return _interactive_loop(svc, args.run_id)

    if args.command == "status":
        state = svc.get_state(args.run_id)
        config = svc.load_config_for_run(args.run_id)
        nw = compute_net_worth(state, config)
        print(f"런 ID      {state.run_id} ({state.status.value})")
        print(f"현재 주차  {state.week}/{config.scenario.horizon_weeks}주")
        print(f"현금 잔고  {state.ledger.cash:,}원 | 미수금 {state.ledger.receivables_total():,}원")
        print(f"재고       {state.total_sellable_inventory():,}개 | 순자산 {nw:,}원")
        print(f"평점       {state.customer.rating:.2f} | CS 백로그 {state.customer.cs_backlog}건")
        return 0

    if args.command == "rewind":
        replay = ReplayService(repo)
        st = replay.rewind_and_branch(args.run_id, args.week, new_run_id=args.new_run_id)
        print(f"분기 런 생성 완료 (원본={args.run_id} W{args.week} -> 신규={st.run_id})")
        return 0

    if args.command == "report":
        pm = PostmortemService(repo).analyze(args.run_id)
        print(f"=== 포스트모템 리포트 ({pm.run_id}) ===")
        print(f"상태            {pm.status} ({pm.final_week}주차 종료)")
        print(f"기말 현금       {pm.cash_end:,}원 (초기 {pm.initial_cash:,}원)")
        print(f"미수금 / 재고   {pm.receivables_end:,}원 / {pm.inventory_value_end:,}원")
        print(f"누적 영업이익   {pm.operating_profit_cum:+,}원 (VAT 제외)")
        print(f"최종 순자산     {pm.net_worth_end:,}원")
        print(f"흑자도산 갭     {pm.profitable_bankruptcy_gap:+,}원 (흑자도산 여부={pm.is_profitable_bankruptcy})")
        if pm.bankruptcy_summary:
            b = pm.bankruptcy_summary
            print(f"파산 상세       W{b['week']} {b['phase']} 원인={b['cause']} 잔고={b['cash_after']:,}원")
        print(f"품절 손실 / 광고낭비  {pm.total_lost_sales:,}개 / {pm.total_ad_wasted:,}원")
        print(f"발동 이벤트 수  {pm.events_fired_count}건")
        return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())

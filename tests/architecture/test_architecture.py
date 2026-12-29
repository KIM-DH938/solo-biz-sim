# 코어 import 허용목록, AST 매직넘버 린트, 시스템 비결합, 정수 금액, JSON Schema 및 한국어 주석 아키텍처 테스트 모듈
from __future__ import annotations

import ast
import json
from pathlib import Path

import jsonschema

from bizsim.core.config.models import Config
from bizsim.core.engine import new_game, run_week
from bizsim.core.state.action import PurchaseOrderRequest, TimeAllocation, WeeklyAction
from bizsim.core.state.serde import state_from_dict, state_to_dict

ROOT_DIR = Path(__file__).resolve().parents[2]
CORE_DIR = ROOT_DIR / "src" / "bizsim" / "core"
SRC_DIR = ROOT_DIR / "src" / "bizsim"

ALLOWED_STDLIB_IN_CORE = {
    "__future__",
    "abc",
    "collections",
    "copy",
    "dataclasses",
    "decimal",
    "enum",
    "functools",
    "hashlib",
    "itertools",
    "json",
    "math",
    "random",
    "typing",
}

ALLOWED_LITERALS = {0, 1, -1, 0.0, 1.0, -1.0}


def _iter_py_files(directory: Path) -> list[Path]:
    return sorted(directory.rglob("*.py"))


def test_core_import_allowlist() -> None:
    """core/는 지정된 표준 라이브러리 허용목록과 bizsim.core.* 외 일체 import 금지."""
    violations: list[str] = []
    for path in _iter_py_files(CORE_DIR):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    if top not in ALLOWED_STDLIB_IN_CORE and not alias.name.startswith("bizsim.core"):
                        violations.append(f"{path.relative_to(ROOT_DIR)}:{node.lineno} import {alias.name}")
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                top = mod.split(".")[0]
                if top not in ALLOWED_STDLIB_IN_CORE and not mod.startswith("bizsim.core"):
                    violations.append(f"{path.relative_to(ROOT_DIR)}:{node.lineno} from {mod} import ...")
    assert not violations, "core import 허용목록 위반:\n" + "\n".join(violations)


def test_no_magic_numbers_in_core() -> None:
    """core/systems 및 core/events 내 숫자 리터럴은 0, 1, -1만 허용(# allow-literal 주석 예외)."""
    violations: list[str] = []
    targets = [CORE_DIR / "systems", CORE_DIR / "events"]
    for folder in targets:
        for path in _iter_py_files(folder):
            lines = path.read_text(encoding="utf-8").splitlines()
            tree = ast.parse("\n".join(lines), filename=str(path))
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
                    if node.value in ALLOWED_LITERALS:
                        continue
                    line_text = lines[node.lineno - 1]
                    if "# allow-literal:" in line_text:
                        continue
                    violations.append(
                        f"{path.relative_to(ROOT_DIR)}:{node.lineno} 리터럴 {node.value!r} ({line_text.strip()})"
                    )
    assert not violations, "매직 넘버 발견:\n" + "\n".join(violations)


def test_no_cross_domain_imports_in_systems() -> None:
    """A14: core/systems/* 모듈은 기반 cashflow 외 다른 도메인 시스템을 직접 import하지 않는다."""
    violations: list[str] = []
    systems_dir = CORE_DIR / "systems"
    for path in _iter_py_files(systems_dir):
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom) and node.module == "bizsim.core.systems":
                for alias in node.names:
                    if alias.name != "cashflow":
                        violations.append(
                            f"{path.relative_to(ROOT_DIR)}:{node.lineno} 금지된 시스템 간 import: {alias.name}"
                        )
            elif isinstance(node, ast.ImportFrom) and (node.module or "").startswith("bizsim.core.systems."):
                if node.module != "bizsim.core.systems.cashflow":
                    violations.append(
                        f"{path.relative_to(ROOT_DIR)}:{node.lineno} 금지된 시스템 간 import: {node.module}"
                    )
    assert not violations, "시스템 간 상호 호출 위반:\n" + "\n".join(violations)


def test_no_eval_exec_or_global_random_in_core() -> None:
    """A2/A4: core/ 내 eval, exec, 전역 random 호출 금지."""
    violations: list[str] = []
    for path in _iter_py_files(CORE_DIR):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                if node.func.id in ("eval", "exec", "print", "input", "open"):
                    violations.append(f"{path.relative_to(ROOT_DIR)}:{node.lineno} 금지 호출 {node.func.id}()")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if isinstance(node.func.value, ast.Name) and node.func.value.id == "random":
                    if node.func.attr != "Random":
                        violations.append(
                            f"{path.relative_to(ROOT_DIR)}:{node.lineno} 전역 random.{node.func.attr}() 금지"
                        )
    assert not violations, "금지 호출 위반:\n" + "\n".join(violations)


def test_money_fields_are_int(default_config: Config) -> None:
    """serde 왕복 직렬화 후 모든 금액 필드가 정확히 int 타입임을 검증한다."""
    state = new_game(default_config, seed=42, run_id="t-int")
    state = run_week(
        state,
        WeeklyAction(
            week=1,
            time=TimeAllocation(qa=5, cs=5, marketing=10, b2b=5, automation=10),
            ad_budget=0,
            purchase_orders=(PurchaseOrderRequest("factory_a", 400),),
        ),
        default_config,
    ).new_state
    restored = state_from_dict(state_to_dict(state))

    int_fields = [
        restored.ledger.cash,
        restored.price,
        restored.pnl.revenue_net,
        restored.pnl.cogs,
        restored.pnl.platform_fees,
        restored.pnl.shipping,
        restored.pnl.ad_spend,
        restored.pnl.fixed_costs,
        restored.pnl.refunds_net,
        restored.pnl.write_offs,
        restored.pnl.event_costs,
        restored.vat.output_vat_accrued,
        restored.vat.input_vat_accrued,
        restored.automation.weekly_subscription_net,
    ]
    for po in restored.purchase_orders:
        int_fields.extend([po.unit_cost_net, po.total_net, po.total_vat, po.deposit_amount, po.balance_amount])
    for entry in restored.ledger.week_entries:
        int_fields.extend([entry.amount, entry.balance_after])
    for item in restored.ledger.schedule:
        int_fields.extend([item.amount, item.vat_amount])

    for val in int_fields:
        assert type(val) is int, f"금액 필드가 int가 아님: {val!r} ({type(val)})"


def test_config_files_match_json_schemas() -> None:
    """config/의 JSON 파일 3종이 config/schemas/*.schema.json과 100% 일치한다."""
    cfg_dir = ROOT_DIR / "config"
    schema_dir = cfg_dir / "schemas"
    for name in ("scenario", "balance", "events"):
        data = json.loads((cfg_dir / f"{name}.json").read_text(encoding="utf-8"))
        schema = json.loads((schema_dir / f"{name}.schema.json").read_text(encoding="utf-8"))
        jsonschema.validate(instance=data, schema=schema)


def test_all_python_files_have_korean_header_comment() -> None:
    """워크스페이스 규칙(CLAUDE.md): 모든 신규 파이썬 파일의 첫 줄은 한국어 역할 주석이어야 한다."""
    violations: list[str] = []
    for path in _iter_py_files(SRC_DIR) + _iter_py_files(ROOT_DIR / "tests"):
        first_line = path.read_text(encoding="utf-8").splitlines()[0].strip()
        has_korean = any("\uac00" <= ch <= "\ud7a3" for ch in first_line)
        if not first_line.startswith("#") or not has_korean:
            violations.append(f"{path.relative_to(ROOT_DIR)}: {first_line!r}")
    assert not violations, "첫 줄 한국어 주석 누락:\n" + "\n".join(violations)

# eval 없이 구조화 조건 트리(all/any/not/비교 연산)를 평가하는 모듈
from __future__ import annotations

from typing import Any

from bizsim.core.config.models import Config
from bizsim.core.errors import ConfigError
from bizsim.core.events.metrics import evaluate_metric
from bizsim.core.state.company import CompanyState


def evaluate_condition(cond: dict[str, Any], state: CompanyState, config: Config) -> bool:
    """구조화 조건식을 상태 스냅샷에 대해 평가한다."""
    if "all" in cond:
        return all(evaluate_condition(sub, state, config) for sub in cond["all"])
    if "any" in cond:
        return any(evaluate_condition(sub, state, config) for sub in cond["any"])
    if "not" in cond:
        return not evaluate_condition(cond["not"], state, config)

    lhs = evaluate_metric(state, cond["metric"], config)
    rhs = float(cond["value"])
    op = cond["op"]
    if op == ">":
        return lhs > rhs
    if op == ">=":
        return lhs >= rhs
    if op == "<":
        return lhs < rhs
    if op == "<=":
        return lhs <= rhs
    if op == "==":
        return lhs == rhs
    if op == "!=":
        return lhs != rhs
    raise ConfigError(f"지원하지 않는 조건 연산자: {op}")

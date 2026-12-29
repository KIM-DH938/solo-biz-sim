# eval 없이 선형 결합 수식(const + Σ coef*metric)을 평가하는 모듈
from __future__ import annotations

from typing import Any

from bizsim.core.config.models import Config
from bizsim.core.events.metrics import evaluate_metric
from bizsim.core.state.company import CompanyState


def evaluate_linear_expr(expr: dict[str, Any], state: CompanyState, config: Config) -> float:
    """LinearExpr 딕셔너리를 상태 스냅샷 기준으로 평가한다."""
    total = float(expr.get("const", 0.0))
    for term in expr.get("terms", []):
        metric_val = evaluate_metric(state, term["metric"], config)
        total += float(term["coef"]) * metric_val
    return total

# 이벤트 조건식과 선형 수식에서 참조하는 닫힌 지표 레지스트리 평가 모듈
from __future__ import annotations

from bizsim.core.config.models import Config
from bizsim.core.errors import ConfigError
from bizsim.core.money import add_vat
from bizsim.core.state.company import CompanyState
from bizsim.core.systems import modifiers


def evaluate_metric(state: CompanyState, metric: str, config: Config) -> float:
    """상태 스냅샷에서 등록된 지표 값을 결정론적으로 산출한다."""
    w = config.balance.rolling_window_weeks
    recent = state.history[-w:] if w > 0 else []

    if metric == "cash.balance":
        return float(state.ledger.cash)

    if metric == "cash.runway_weeks":
        vat_rate = config.scenario.vat.rate
        weekly_fixed = 0
        for fc in config.scenario.fixed_costs_weekly:
            gross, _ = add_vat(fc.amount_net, vat_rate) if fc.vat_applicable else (fc.amount_net, 0)
            weekly_fixed += gross
        if state.automation.weekly_subscription_net > 0:
            sub_gross, _ = (
                add_vat(state.automation.weekly_subscription_net, vat_rate)
                if config.balance.automation.subscription_vat_applicable
                else (state.automation.weekly_subscription_net, 0)
            )
            weekly_fixed += sub_gross
        if weekly_fixed <= 0:
            return float(config.scenario.horizon_weeks)
        return state.ledger.cash / weekly_fixed

    if metric == "sales.units_1w":
        if not state.history:
            return 0.0
        last = state.history[-1]
        return float(last.sold_b2c + last.sold_b2b)

    if metric == "sales.units_4w":
        return float(sum(m.sold_b2c + m.sold_b2b for m in recent))

    if metric == "sales.growth_4w":
        recent_sum = sum(m.sold_b2c + m.sold_b2b for m in recent)
        prev_slice = state.history[-(w + w) : -w] if len(state.history) > w else []
        prev_sum = sum(m.sold_b2c + m.sold_b2b for m in prev_slice)
        if prev_sum > 0:
            return recent_sum / prev_sum
        if recent_sum > 0:
            return float(recent_sum)
        return 0.0

    if metric == "sales.lost_4w":
        return float(sum(m.lost_sales for m in recent))

    if metric == "quality.uninspected_sold_4w":
        return float(sum(m.uninspected_sold for m in recent))

    if metric == "quality.uninspected_ratio_4w":
        sold_4w = sum(m.sold_b2c + m.sold_b2b for m in recent)
        if sold_4w <= 0:
            return 0.0
        uninsp_4w = sum(m.uninspected_sold for m in recent)
        return uninsp_4w / sold_4w

    if metric == "quality.defects_shipped_4w":
        return float(sum(m.defects_shipped for m in recent))

    if metric == "cs.backlog":
        return float(state.customer.cs_backlog)

    if metric == "cs.backlog_age_weeks":
        return float(state.customer.cs_backlog_age_weeks)

    if metric == "rating.value":
        return float(state.customer.rating)

    if metric == "rating.review_count":
        return float(state.customer.review_count)

    if metric == "procurement.open_po_qty":
        return float(sum(po.qty for po in state.purchase_orders if po.status == "OPEN"))

    if metric == "procurement.largest_open_po_qty":
        open_qtys = [po.qty for po in state.purchase_orders if po.status == "OPEN"]
        return float(max(open_qtys)) if open_qtys else 0.0

    if metric == "market.competitor_count":
        return modifiers.effective_value(
            state,
            "market.competitor_count",
            float(state.market.competitor_count_base),
            config,
        )

    if metric == "automation.level":
        return float(state.automation.level)

    if metric.startswith("flags."):
        flag_name = metric[len("flags.") :]
        fv = state.flags.get(flag_name)
        return float(fv.value) if fv is not None else 0.0

    if metric.startswith("event."):
        parts = metric.split(".")
        event_id = parts[1]
        field_name = parts[-1]
        stat = state.event_stats.get(event_id)
        if field_name == "count":
            return float(stat.count) if stat is not None else 0.0
        if field_name == "weeks_since":
            if stat is None or stat.last_fired_week is None:
                return float(config.scenario.horizon_weeks)
            return float(max(0, state.week - stat.last_fired_week))

    raise ConfigError(f"미등록 지표 평가 시도: {metric}")

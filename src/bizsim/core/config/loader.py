# 설정 딕셔너리를 검증하고 불변 Config 객체와 config_hash를 생성하는 모듈
from __future__ import annotations

import copy
import hashlib
import json
from typing import Any

from bizsim.core.config.models import (
    AdsBalance,
    AutomationBalance,
    AwarenessBalance,
    B2BBalance,
    BalanceConfig,
    BankruptcySpec,
    ChannelSpec,
    ChoiceSpec,
    CompetitionBalance,
    Config,
    CsBalance,
    DecisionSpec,
    DemandBalance,
    EventDefinition,
    EventsConfig,
    FinancingSpec,
    FixedCostSpec,
    HazardSpec,
    InitialInventorySpec,
    InitialSpec,
    LinearTerm,
    ModifierBounds,
    NegotiationBoundsSpec,
    OpsBalance,
    ProductSpec,
    PromotionBalance,
    QualityBalance,
    ReputationBalance,
    ReturnsBalance,
    ScenarioConfig,
    StaffRoleSpec,
    SupplierSpec,
    TimeSpec,
    VatSpec,
    VolumeDiscountSpec,
)
from bizsim.core.errors import ConfigError

KNOWN_METRICS: tuple[str, ...] = (
    "cash.balance",
    "cash.runway_weeks",
    "sales.units_1w",
    "sales.units_4w",
    "sales.growth_4w",
    "sales.lost_4w",
    "quality.uninspected_ratio_4w",
    "quality.uninspected_sold_4w",
    "quality.defects_shipped_4w",
    "cs.backlog",
    "cs.backlog_age_weeks",
    "rating.value",
    "rating.review_count",
    "procurement.open_po_qty",
    "procurement.largest_open_po_qty",
    "market.competitor_count",
    "automation.level",
)

KNOWN_MODIFIER_TARGETS: tuple[str, ...] = (
    "demand.mult",
    "demand.elasticity_mult",
    "quality.defect_mult",
    "market.competitor_count",
    "market.competitor_price_index",
    "time.weekly_hours_delta",
    "channel.settlement_lag_delta",
    "cs.ticket_mult",
)

KNOWN_EFFECT_TYPES: tuple[str, ...] = (
    "cash",
    "schedule_cash",
    "modifier",
    "remove_modifiers",
    "rating_delta",
    "cs_tickets",
    "time_lock",
    "inventory_writeoff",
    "consume_inventory",
    "refund_units",
    "set_price_ratio",
    "po_delay",
    "po_split",
    "hold_receivables",
    "set_flag",
    "spawn_event",
    "branch",
)

_KNOWN_OPS: tuple[str, ...] = (">", ">=", "<", "<=", "==", "!=")


def _req(mapping: dict[str, Any], key: str, path: str) -> Any:
    if not isinstance(mapping, dict) or key not in mapping:
        raise ConfigError(f"필수 키 누락: {path}.{key}")
    return mapping[key]


def _req_int(mapping: dict[str, Any], key: str, path: str, min_val: int | None = None) -> int:
    val = _req(mapping, key, path)
    if isinstance(val, bool) or not isinstance(val, int):
        raise ConfigError(f"정수 타입 필요: {path}.{key}")
    if min_val is not None and val < min_val:
        raise ConfigError(f"최소값({min_val}) 미만: {path}.{key}={val}")
    return val


def _req_num(
    mapping: dict[str, Any],
    key: str,
    path: str,
    min_val: float | None = None,
    max_val: float | None = None,
) -> float:
    val = _req(mapping, key, path)
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ConfigError(f"숫자 타입 필요: {path}.{key}")
    fval = float(val)
    if min_val is not None and fval < min_val:
        raise ConfigError(f"최소값({min_val}) 미만: {path}.{key}={fval}")
    if max_val is not None and fval > max_val:
        raise ConfigError(f"최대값({max_val}) 초과: {path}.{key}={fval}")
    return fval


def _req_bool(mapping: dict[str, Any], key: str, path: str) -> bool:
    val = _req(mapping, key, path)
    if not isinstance(val, bool):
        raise ConfigError(f"불리언 타입 필요: {path}.{key}")
    return val


def _req_str(mapping: dict[str, Any], key: str, path: str) -> str:
    val = _req(mapping, key, path)
    if not isinstance(val, str) or not val:
        raise ConfigError(f"비어있지 않은 문자열 필요: {path}.{key}")
    return val


def _is_valid_metric(metric: str, known_event_ids: tuple[str, ...]) -> bool:
    if metric in KNOWN_METRICS:
        return True
    if metric.startswith("flags.") and len(metric) > len("flags."):
        return True
    if metric.startswith("event."):
        parts = metric.split(".")
        if len(parts) == 3 and parts[1] in known_event_ids and parts[2] in ("count", "weeks_since"):
            return True
    return False


def _validate_condition(cond: dict[str, Any], path: str, event_ids: tuple[str, ...]) -> None:
    if not isinstance(cond, dict) or len(cond) == 0:
        raise ConfigError(f"잘못된 조건식: {path}")
    if "all" in cond:
        items = cond["all"]
        if not isinstance(items, list) or len(items) == 0:
            raise ConfigError(f"all 조건은 비어있지 않은 리스트여야 함: {path}")
        for idx, sub in enumerate(items):
            _validate_condition(sub, f"{path}.all[{idx}]", event_ids)
        return
    if "any" in cond:
        items = cond["any"]
        if not isinstance(items, list) or len(items) == 0:
            raise ConfigError(f"any 조건은 비어있지 않은 리스트여야 함: {path}")
        for idx, sub in enumerate(items):
            _validate_condition(sub, f"{path}.any[{idx}]", event_ids)
        return
    if "not" in cond:
        _validate_condition(cond["not"], f"{path}.not", event_ids)
        return
    metric = _req_str(cond, "metric", path)
    op = _req_str(cond, "op", path)
    _req_num(cond, "value", path)
    if op not in _KNOWN_OPS:
        raise ConfigError(f"지원하지 않는 연산자: {path}.op={op}")
    if not _is_valid_metric(metric, event_ids):
        raise ConfigError(f"미등록 지표 참조: {path}.metric={metric}")


def _validate_linear_expr(expr: dict[str, Any], path: str, event_ids: tuple[str, ...]) -> None:
    if not isinstance(expr, dict):
        raise ConfigError(f"LinearExpr 딕셔너리 필요: {path}")
    _req_num(expr, "const", path)
    terms = _req(expr, "terms", path)
    if not isinstance(terms, list):
        raise ConfigError(f"terms는 리스트여야 함: {path}")
    for idx, term in enumerate(terms):
        metric = _req_str(term, "metric", f"{path}.terms[{idx}]")
        _req_num(term, "coef", f"{path}.terms[{idx}]")
        if not _is_valid_metric(metric, event_ids):
            raise ConfigError(f"미등록 지표 참조: {path}.terms[{idx}].metric={metric}")


def _validate_effects(effects: list[dict[str, Any]], path: str, event_ids: tuple[str, ...]) -> None:
    if not isinstance(effects, list):
        raise ConfigError(f"effects는 리스트여야 함: {path}")
    for idx, eff in enumerate(effects):
        epath = f"{path}[{idx}]"
        etype = _req_str(eff, "type", epath)
        if etype not in KNOWN_EFFECT_TYPES:
            raise ConfigError(f"미등록 Effect 타입: {epath}.type={etype}")
        if etype in ("cash", "schedule_cash", "cs_tickets"):
            _validate_linear_expr(_req(eff, "amount", epath), f"{epath}.amount", event_ids)
        elif etype in ("refund_units", "consume_inventory"):
            _validate_linear_expr(_req(eff, "units", epath), f"{epath}.units", event_ids)
        elif etype == "modifier":
            target = _req_str(eff, "target", epath)
            if target not in KNOWN_MODIFIER_TARGETS:
                raise ConfigError(f"미등록 모디파이어 타겟: {epath}.target={target}")
            op = _req_str(eff, "op", epath)
            if op not in ("mul", "add"):
                raise ConfigError(f"잘못된 모디파이어 연산: {epath}.op={op}")
            _req_num(eff, "value", epath)
        elif etype == "hold_receivables":
            _req_int(eff, "delay_weeks", epath, min_val=1)
            _req_int(eff, "window_weeks", epath, min_val=1)
        elif etype == "spawn_event":
            target_id = _req_str(eff, "event_id", epath)
            if target_id not in event_ids:
                raise ConfigError(f"미등록 spawn_event 대상: {epath}.event_id={target_id}")
            _req_num(eff, "probability", epath, min_val=0.0, max_val=1.0)
            _req_int(eff, "delay_weeks", epath, min_val=1)
        elif etype == "branch":
            outcomes = _req(eff, "outcomes", epath)
            if not isinstance(outcomes, list) or len(outcomes) == 0:
                raise ConfigError(f"branch outcomes 비어있음: {epath}")
            prob_sum = 0.0
            for oidx, out in enumerate(outcomes):
                prob_sum += _req_num(out, "p", f"{epath}.outcomes[{oidx}]", min_val=0.0, max_val=1.0)
                _validate_effects(
                    _req(out, "effects", f"{epath}.outcomes[{oidx}]"),
                    f"{epath}.outcomes[{oidx}].effects",
                    event_ids,
                )
            if abs(prob_sum - 1.0) > 1e-6:
                raise ConfigError(f"branch 확률 합이 1.0이 아님({prob_sum}): {epath}")


def _parse_scenario(raw: dict[str, Any]) -> ScenarioConfig:
    p = "scenario"
    init_raw = _req(raw, "initial", p)
    inv_specs = tuple(
        InitialInventorySpec(
            unit_cost_net=_req_int(lot, "unit_cost_net", f"{p}.initial.inventory[{i}]", 0),
            latent_defect_rate=_req_num(lot, "latent_defect_rate", f"{p}.initial.inventory[{i}]", 0.0, 1.0),
            qty_uninspected=_req_int(lot, "qty_uninspected", f"{p}.initial.inventory[{i}]", 0),
            qty_inspected_ok=_req_int(lot, "qty_inspected_ok", f"{p}.initial.inventory[{i}]", 0),
        )
        for i, lot in enumerate(_req(init_raw, "inventory", f"{p}.initial"))
    )
    initial = InitialSpec(
        cash=_req_int(init_raw, "cash", f"{p}.initial", 0),
        inventory=inv_specs,
        rating=_req_num(init_raw, "rating", f"{p}.initial", 1.0, 5.0),
        review_count=_req_int(init_raw, "review_count", f"{p}.initial", 0),
        awareness=_req_num(init_raw, "awareness", f"{p}.initial", 0.0),
        competitor_count=_req_int(init_raw, "competitor_count", f"{p}.initial", 0),
        competitor_price_index=_req_num(init_raw, "competitor_price_index", f"{p}.initial", 0.01),
    )
    bank_raw = _req(raw, "bankruptcy", p)
    bankruptcy = BankruptcySpec(threshold=_req_int(bank_raw, "threshold", f"{p}.bankruptcy"))

    prod_raw = _req(raw, "product", p)
    product = ProductSpec(
        sku=_req_str(prod_raw, "sku", f"{p}.product"),
        name=_req_str(prod_raw, "name", f"{p}.product"),
        initial_price=_req_int(prod_raw, "initial_price", f"{p}.product", 1),
        price_includes_vat=_req_bool(prod_raw, "price_includes_vat", f"{p}.product"),
        min_price=_req_int(prod_raw, "min_price", f"{p}.product", 1),
        max_price=_req_int(prod_raw, "max_price", f"{p}.product", 1),
        price_step=_req_int(prod_raw, "price_step", f"{p}.product", 1),
        market_ref_price=_req_int(prod_raw, "market_ref_price", f"{p}.product", 1),
    )
    if not (product.min_price <= product.initial_price <= product.max_price):
        raise ConfigError("initial_price가 [min_price, max_price] 범위를 벗어남")
    if product.initial_price % product.price_step != 0:
        raise ConfigError("initial_price가 price_step의 배수가 아님")

    sup_raw_list = _req(raw, "suppliers", p)
    if not isinstance(sup_raw_list, list) or len(sup_raw_list) == 0:
        raise ConfigError("최소 1개 이상의 공급사가 필요함")
    suppliers: list[SupplierSpec] = []
    seen_sup_ids: list[str] = []
    for idx, sup in enumerate(sup_raw_list):
        sp = f"{p}.suppliers[{idx}]"
        sid = _req_str(sup, "id", sp)
        if sid in seen_sup_ids:
            raise ConfigError(f"중복된 supplier_id: {sid}")
        seen_sup_ids.append(sid)
        discounts = tuple(
            VolumeDiscountSpec(
                min_qty=_req_int(d, "min_qty", f"{sp}.volume_discounts[{di}]", 1),
                discount=_req_num(d, "discount", f"{sp}.volume_discounts[{di}]", 0.0, 0.9),
            )
            for di, d in enumerate(_req(sup, "volume_discounts", sp))
        )
        suppliers.append(
            SupplierSpec(
                id=sid,
                name=_req_str(sup, "name", sp),
                unit_cost_net=_req_int(sup, "unit_cost_net", sp, 0),
                moq=_req_int(sup, "moq", sp, 1),
                lead_time_weeks=_req_int(sup, "lead_time_weeks", sp, 1),
                deposit_ratio=_req_num(sup, "deposit_ratio", sp, 0.0, 1.0),
                base_defect_rate=_req_num(sup, "base_defect_rate", sp, 0.0, 1.0),
                lot_noise_sigma=_req_num(sup, "lot_noise_sigma", sp, 0.0),
                factory_credit_ratio=_req_num(sup, "factory_credit_ratio", sp, 0.0, 1.0),
                factory_credit_lag_weeks=_req_int(sup, "factory_credit_lag_weeks", sp, 1),
                max_delay_weeks=_req_int(sup, "max_delay_weeks", sp, 0),
                volume_discounts=discounts,
            )
        )

    ch_raw = _req(raw, "channel", p)
    channel = ChannelSpec(
        platform_fee_rate=_req_num(ch_raw, "platform_fee_rate", f"{p}.channel", 0.0, 1.0),
        fee_rate_excludes_vat=_req_bool(ch_raw, "fee_rate_excludes_vat", f"{p}.channel"),
        settlement_lag_weeks=_req_int(ch_raw, "settlement_lag_weeks", f"{p}.channel", 0),
        shipping_cost_per_unit_net=_req_int(ch_raw, "shipping_cost_per_unit_net", f"{p}.channel", 0),
        shipping_payment_lag_weeks=_req_int(ch_raw, "shipping_payment_lag_weeks", f"{p}.channel", 1),
        fee_refunded_on_return=_req_bool(ch_raw, "fee_refunded_on_return", f"{p}.channel"),
    )

    fc_raw = _req(raw, "fixed_costs_weekly", p)
    fixed_costs = tuple(
        FixedCostSpec(
            id=_req_str(item, "id", f"{p}.fixed_costs_weekly[{i}]"),
            label=_req_str(item, "label", f"{p}.fixed_costs_weekly[{i}]"),
            amount_net=_req_int(item, "amount_net", f"{p}.fixed_costs_weekly[{i}]", 0),
            vat_applicable=_req_bool(item, "vat_applicable", f"{p}.fixed_costs_weekly[{i}]"),
        )
        for i, item in enumerate(fc_raw)
    )

    vat_raw = _req(raw, "vat", p)
    vat_mode = _req_str(vat_raw, "mode", f"{p}.vat")
    if vat_mode not in ("output_minus_input", "simple_output"):
        raise ConfigError(f"지원하지 않는 VAT 모드: {vat_mode}")
    vat = VatSpec(
        rate=_req_num(vat_raw, "rate", f"{p}.vat", 0.0, 1.0),
        mode=vat_mode,
        payment_weeks=tuple(int(w) for w in _req(vat_raw, "payment_weeks", f"{p}.vat")),
        rounding_unit=_req_int(vat_raw, "rounding_unit", f"{p}.vat", 1),
        refund_if_negative=_req_bool(vat_raw, "refund_if_negative", f"{p}.vat"),
        refund_lag_weeks=_req_int(vat_raw, "refund_lag_weeks", f"{p}.vat", 1),
    )

    time_raw = _req(raw, "time", p)
    time_spec = TimeSpec(weekly_hours=_req_int(time_raw, "weekly_hours", f"{p}.time", 1))

    neg_raw = _req(raw, "negotiation_bounds", p)
    neg_bounds = NegotiationBoundsSpec(
        min_cost_multiplier=_req_num(neg_raw, "min_cost_multiplier", f"{p}.negotiation_bounds", 0.01),
        max_cost_multiplier=_req_num(neg_raw, "max_cost_multiplier", f"{p}.negotiation_bounds", 0.01),
        min_lead_time_weeks=_req_int(neg_raw, "min_lead_time_weeks", f"{p}.negotiation_bounds", 1),
        max_lead_time_weeks=_req_int(neg_raw, "max_lead_time_weeks", f"{p}.negotiation_bounds", 1),
    )

    fin_raw = raw.get("financing")
    if fin_raw is None:
        financing = FinancingSpec()
    else:
        financing = FinancingSpec(
            factoring_enabled=_req_bool(fin_raw, "factoring_enabled", f"{p}.financing"),
            factoring_fee_rate=_req_num(fin_raw, "factoring_fee_rate", f"{p}.financing", 0.0, 0.5),
            factoring_max_ratio=_req_num(fin_raw, "factoring_max_ratio", f"{p}.financing", 0.0, 1.0),
            overdraft_weekly_interest_rate=_req_num(
                fin_raw, "overdraft_weekly_interest_rate", f"{p}.financing", 0.0, 0.2
            ),
        )

    staff_raw = raw.get("staff_catalog")
    staff_roles: list[StaffRoleSpec] = []
    if staff_raw is not None:
        if not isinstance(staff_raw, list):
            raise ConfigError("scenario.staff_catalog는 리스트여야 함")
        seen_staff: list[str] = []
        for idx, item in enumerate(staff_raw):
            sp = f"{p}.staff_catalog[{idx}]"
            rid = _req_str(item, "id", sp)
            if rid in seen_staff:
                raise ConfigError(f"중복된 staff id: {rid}")
            seen_staff.append(rid)
            staff_roles.append(
                StaffRoleSpec(
                    id=rid,
                    name=_req_str(item, "name", sp),
                    role_title=_req_str(item, "role_title", sp),
                    weekly_salary_net=_req_int(item, "weekly_salary_net", sp, 0),
                    hire_fee_net=_req_int(item, "hire_fee_net", sp, 0),
                    bonus_qa_hours=_req_num(item, "bonus_qa_hours", sp, 0.0),
                    bonus_cs_hours=_req_num(item, "bonus_cs_hours", sp, 0.0),
                    bonus_marketing_hours=_req_num(item, "bonus_marketing_hours", sp, 0.0),
                    bonus_b2b_hours=_req_num(item, "bonus_b2b_hours", sp, 0.0),
                )
            )

    return ScenarioConfig(
        scenario_id=_req_str(raw, "scenario_id", p),
        horizon_weeks=_req_int(raw, "horizon_weeks", p, 1),
        initial=initial,
        bankruptcy=bankruptcy,
        product=product,
        suppliers=tuple(suppliers),
        channel=channel,
        fixed_costs_weekly=fixed_costs,
        vat=vat,
        time=time_spec,
        negotiation_bounds=neg_bounds,
        financing=financing,
        staff_catalog=tuple(staff_roles),
    )


def _parse_balance(raw: dict[str, Any], horizon_weeks: int) -> BalanceConfig:
    p = "balance"
    dem_raw = _req(raw, "demand", p)
    seas_raw = _req(dem_raw, "seasonality", f"{p}.demand")
    if seas_raw == "flat":
        seasonality = tuple(1.0 for _ in range(horizon_weeks))
    elif isinstance(seas_raw, list) and len(seas_raw) == horizon_weeks:
        seasonality = tuple(float(x) for x in seas_raw)
    else:
        raise ConfigError(f"seasonality는 'flat' 또는 길이 {horizon_weeks} 리스트여야 함")

    demand = DemandBalance(
        base_weekly=_req_num(dem_raw, "base_weekly", f"{p}.demand", 0.0),
        elasticity=_req_num(dem_raw, "elasticity", f"{p}.demand", 0.0),
        price_ratio_min=_req_num(dem_raw, "price_ratio_min", f"{p}.demand", 0.01),
        price_ratio_max=_req_num(dem_raw, "price_ratio_max", f"{p}.demand", 0.01),
        noise_sigma=_req_num(dem_raw, "noise_sigma", f"{p}.demand", 0.0),
        seasonality=seasonality,
    )

    rep_raw = _req(raw, "reputation", p)
    reputation = ReputationBalance(
        rating_min=_req_num(rep_raw, "rating_min", f"{p}.reputation", 0.0),
        rating_max=_req_num(rep_raw, "rating_max", f"{p}.reputation", 1.0),
        rating_pivot=_req_num(rep_raw, "rating_pivot", f"{p}.reputation"),
        k_rating=_req_num(rep_raw, "k_rating", f"{p}.reputation", 0.0),
        trust_min=_req_num(rep_raw, "trust_min", f"{p}.reputation", 0.0, 1.0),
        trust_reviews=_req_num(rep_raw, "trust_reviews", f"{p}.reputation", 1.0),
        review_rate=_req_num(rep_raw, "review_rate", f"{p}.reputation", 0.0, 1.0),
        base_review_score=_req_num(rep_raw, "base_review_score", f"{p}.reputation", 1.0, 5.0),
        k_defect=_req_num(rep_raw, "k_defect", f"{p}.reputation", 0.0),
        k_cs=_req_num(rep_raw, "k_cs", f"{p}.reputation", 0.0),
        k_cs_carry=_req_num(rep_raw, "k_cs_carry", f"{p}.reputation", 0.0),
        max_cs_carry_penalty=_req_num(rep_raw, "max_cs_carry_penalty", f"{p}.reputation", 0.0),
        rating_memory=_req_num(rep_raw, "rating_memory", f"{p}.reputation", 1.0),
        prior_weight=_req_num(rep_raw, "prior_weight", f"{p}.reputation", 1.0),
    )

    comp_raw = _req(raw, "competition", p)
    competition = CompetitionBalance(share_coef=_req_num(comp_raw, "share_coef", f"{p}.competition", 0.0))

    ads_raw = _req(raw, "ads", p)
    ads = AdsBalance(
        carryover=_req_num(ads_raw, "carryover", f"{p}.ads", 0.0, 1.0),
        max_units=_req_num(ads_raw, "max_units", f"{p}.ads", 0.0),
        saturation_spend=_req_num(ads_raw, "saturation_spend", f"{p}.ads", 1.0),
        auto_pause_on_stockout=_req_bool(ads_raw, "auto_pause_on_stockout", f"{p}.ads"),
        vat_applicable=_req_bool(ads_raw, "vat_applicable", f"{p}.ads"),
    )

    aw_raw = _req(raw, "awareness", p)
    awareness = AwarenessBalance(
        decay=_req_num(aw_raw, "decay", f"{p}.awareness", 0.0, 1.0),
        mkt_coef=_req_num(aw_raw, "mkt_coef", f"{p}.awareness", 0.0),
        mkt_alpha=_req_num(aw_raw, "mkt_alpha", f"{p}.awareness", 0.01),
        wom_coef=_req_num(aw_raw, "wom_coef", f"{p}.awareness", 0.0),
        max=_req_num(aw_raw, "max", f"{p}.awareness", 0.0),
        stockout_decay_base=_req_num(aw_raw, "stockout_decay_base", f"{p}.awareness", 0.0, 1.0),
        stockout_decay_ratio=_req_num(aw_raw, "stockout_decay_ratio", f"{p}.awareness", 0.0, 1.0),
    )

    q_raw = _req(raw, "quality", p)
    quality = QualityBalance(
        qa_hours_per_unit=_req_num(q_raw, "qa_hours_per_unit", f"{p}.quality", 0.0001),
        catch_efficiency=_req_num(q_raw, "catch_efficiency", f"{p}.quality", 0.0, 1.0),
        sell_inspected_first=_req_bool(q_raw, "sell_inspected_first", f"{p}.quality"),
        max_defect_rate=_req_num(q_raw, "max_defect_rate", f"{p}.quality", 0.01, 1.0),
    )

    ret_raw = _req(raw, "returns", p)
    returns = ReturnsBalance(
        base_rate=_req_num(ret_raw, "base_rate", f"{p}.returns", 0.0, 1.0),
        defect_return_rate=_req_num(ret_raw, "defect_return_rate", f"{p}.returns", 0.0, 1.0),
        round_trip_shipping_net=_req_int(ret_raw, "round_trip_shipping_net", f"{p}.returns", 0),
        resale_recovery_ratio=_req_num(ret_raw, "resale_recovery_ratio", f"{p}.returns", 0.0, 1.0),
    )

    cs_raw = _req(raw, "cs", p)
    force_red = _req_str(cs_raw, "force_reduction", f"{p}.cs")
    if force_red not in ("proportional", "priority"):
        raise ConfigError(f"잘못된 force_reduction: {force_red}")
    cs = CsBalance(
        rate_per_sale=_req_num(cs_raw, "rate_per_sale", f"{p}.cs", 0.0),
        per_defect=_req_num(cs_raw, "per_defect", f"{p}.cs", 0.0),
        hours_per_ticket=_req_num(cs_raw, "hours_per_ticket", f"{p}.cs", 0.0001),
        forced_ratio=_req_num(cs_raw, "forced_ratio", f"{p}.cs", 0.0, 1.0),
        forced_cap_hours=_req_num(cs_raw, "forced_cap_hours", f"{p}.cs", 0.0),
        force_reduction=force_red,
        force_reduction_order=tuple(str(x) for x in _req(cs_raw, "force_reduction_order", f"{p}.cs")),
        backlog_age_threshold=_req_int(cs_raw, "backlog_age_threshold", f"{p}.cs", 1),
    )

    ops_raw = _req(raw, "ops", p)
    ops = OpsBalance(
        fixed_hours=_req_num(ops_raw, "fixed_hours", f"{p}.ops", 0.0),
        hours_per_unit=_req_num(ops_raw, "hours_per_unit", f"{p}.ops", 0.0),
    )

    auto_raw = _req(raw, "automation", p)
    thresholds = tuple(float(x) for x in _req(auto_raw, "thresholds", f"{p}.automation"))
    savings = tuple(float(x) for x in _req(auto_raw, "savings", f"{p}.automation"))
    subs = tuple(int(x) for x in _req(auto_raw, "subscription_weekly", f"{p}.automation"))
    if not (len(thresholds) == len(savings) == len(subs)):
        raise ConfigError("automation의 thresholds, savings, subscription_weekly 길이가 일치해야 함")
    automation = AutomationBalance(
        thresholds=thresholds,
        savings=savings,
        saving_cap=_req_num(auto_raw, "saving_cap", f"{p}.automation", 0.0, 0.95),
        subscription_weekly=subs,
        subscription_vat_applicable=_req_bool(auto_raw, "subscription_vat_applicable", f"{p}.automation"),
    )

    b2b_raw = _req(raw, "b2b", p)
    prio = _req_str(b2b_raw, "fulfillment_priority", f"{p}.b2b")
    if prio not in ("b2b_first", "b2c_first"):
        raise ConfigError(f"잘못된 fulfillment_priority: {prio}")
    b2b = B2BBalance(
        decay=_req_num(b2b_raw, "decay", f"{p}.b2b", 0.0, 1.0),
        leads_per_hour=_req_num(b2b_raw, "leads_per_hour", f"{p}.b2b", 0.0),
        p_max=_req_num(b2b_raw, "p_max", f"{p}.b2b", 0.0, 1.0),
        k=_req_num(b2b_raw, "k", f"{p}.b2b", 0.01),
        min_pipeline_for_deal=_req_num(b2b_raw, "min_pipeline_for_deal", f"{p}.b2b", 0.0),
        max_active_contracts=_req_int(b2b_raw, "max_active_contracts", f"{p}.b2b", 0),
        qty_min=_req_int(b2b_raw, "qty_min", f"{p}.b2b", 1),
        qty_max=_req_int(b2b_raw, "qty_max", f"{p}.b2b", 1),
        duration_weeks=_req_int(b2b_raw, "duration_weeks", f"{p}.b2b", 1),
        discount=_req_num(b2b_raw, "discount", f"{p}.b2b", 0.0, 0.9),
        payment_lag_weeks=_req_int(b2b_raw, "payment_lag_weeks", f"{p}.b2b", 1),
        shipping_cost_per_unit_net=_req_int(b2b_raw, "shipping_cost_per_unit_net", f"{p}.b2b", 0),
        pipeline_after_deal=_req_num(b2b_raw, "pipeline_after_deal", f"{p}.b2b", 0.0, 1.0),
        shortfall_penalty_per_unit=_req_int(b2b_raw, "shortfall_penalty_per_unit", f"{p}.b2b", 0),
        max_strikes=_req_int(b2b_raw, "max_strikes", f"{p}.b2b", 1),
        fulfillment_priority=prio,
    )

    mod_raw = _req(raw, "modifiers", p)
    modifiers = ModifierBounds(
        min_competitor_price_index=_req_num(mod_raw, "min_competitor_price_index", f"{p}.modifiers", 0.01),
        min_competitor_count=_req_num(mod_raw, "min_competitor_count", f"{p}.modifiers", 0.0),
        min_demand_mult=_req_num(mod_raw, "min_demand_mult", f"{p}.modifiers", 0.01),
        min_elasticity_mult=_req_num(mod_raw, "min_elasticity_mult", f"{p}.modifiers", 0.01),
        min_defect_mult=_req_num(mod_raw, "min_defect_mult", f"{p}.modifiers", 0.01),
        min_cs_ticket_mult=_req_num(mod_raw, "min_cs_ticket_mult", f"{p}.modifiers", 0.01),
    )

    promo_raw = raw.get("promotion")
    if promo_raw is None:
        promotion = PromotionBalance()
    else:
        allowed_raw = _req(promo_raw, "allowed_discounts", f"{p}.promotion")
        if not isinstance(allowed_raw, list) or not allowed_raw:
            raise ConfigError("promotion.allowed_discounts는 1개 이상 정수 리스트여야 함")
        allowed_tuple = tuple(int(x) for x in allowed_raw)
        if 0 not in allowed_tuple:
            allowed_tuple = (0,) + allowed_tuple
        promotion = PromotionBalance(
            enabled=_req_bool(promo_raw, "enabled", f"{p}.promotion"),
            allowed_discounts=allowed_tuple,
            demand_boost_per_10pct=_req_num(promo_raw, "demand_boost_per_10pct", f"{p}.promotion", 0.0),
            heavy_discount_threshold_pct=_req_int(
                promo_raw, "heavy_discount_threshold_pct", f"{p}.promotion", 1
            ),
            heavy_discount_rating_delta=_req_num(
                promo_raw, "heavy_discount_rating_delta", f"{p}.promotion", -1.0, 0.0
            ),
        )

    return BalanceConfig(
        history_window=_req_int(raw, "history_window", p, 4),
        rolling_window_weeks=_req_int(raw, "rolling_window_weeks", p, 1),
        forecast_weeks=_req_int(raw, "forecast_weeks", p, 1),
        max_events_per_week=_req_int(raw, "max_events_per_week", p, 0),
        demand=demand,
        reputation=reputation,
        competition=competition,
        ads=ads,
        awareness=awareness,
        quality=quality,
        returns=returns,
        cs=cs,
        ops=ops,
        automation=automation,
        b2b=b2b,
        modifiers=modifiers,
        promotion=promotion,
    )


def _parse_events(raw: dict[str, Any]) -> EventsConfig:
    ev_list = _req(raw, "events", "events")
    if not isinstance(ev_list, list):
        raise ConfigError("events.events는 리스트여야 함")
    event_ids_list: list[str] = []
    for idx, item in enumerate(ev_list):
        eid = _req_str(item, "id", f"events[{idx}]")
        if eid in event_ids_list:
            raise ConfigError(f"중복된 event id: {eid}")
        event_ids_list.append(eid)
    event_ids = tuple(event_ids_list)

    parsed: list[EventDefinition] = []
    for idx, item in enumerate(ev_list):
        ep = f"events[{idx}]"
        eid = _req_str(item, "id", ep)
        _validate_condition(_req(item, "trigger", ep), f"{ep}.trigger", event_ids)

        haz_raw = _req(item, "hazard", ep)
        haz_terms: list[LinearTerm] = []
        for ti, term in enumerate(_req(haz_raw, "terms", f"{ep}.hazard")):
            metric = _req_str(term, "metric", f"{ep}.hazard.terms[{ti}]")
            if not _is_valid_metric(metric, event_ids):
                raise ConfigError(f"미등록 지표 참조: {ep}.hazard.terms[{ti}].metric={metric}")
            haz_terms.append(LinearTerm(metric=metric, coef=_req_num(term, "coef", f"{ep}.hazard.terms[{ti}]")))
        hazard = HazardSpec(
            base=_req_num(haz_raw, "base", f"{ep}.hazard", 0.0, 1.0),
            terms=tuple(haz_terms),
            cap=_req_num(haz_raw, "cap", f"{ep}.hazard", 0.0, 1.0),
        )

        on_fire_raw = _req(item, "on_fire", ep)
        _validate_effects(on_fire_raw, f"{ep}.on_fire", event_ids)

        dec_raw = item.get("decision")
        decision: DecisionSpec | None = None
        if dec_raw is not None:
            choices_raw = _req(dec_raw, "choices", f"{ep}.decision")
            choices: list[ChoiceSpec] = []
            choice_ids: list[str] = []
            for ci, ch in enumerate(choices_raw):
                cp = f"{ep}.decision.choices[{ci}]"
                cid = _req_str(ch, "id", cp)
                if cid in choice_ids:
                    raise ConfigError(f"중복된 choice id: {cp}")
                choice_ids.append(cid)
                effs = _req(ch, "effects", cp)
                _validate_effects(effs, f"{cp}.effects", event_ids)
                choices.append(
                    ChoiceSpec(
                        id=cid,
                        label=_req_str(ch, "label", cp),
                        effects=tuple(copy.deepcopy(effs)),
                    )
                )
            default_choice = _req_str(dec_raw, "default_choice", f"{ep}.decision")
            if default_choice not in choice_ids:
                raise ConfigError(f"default_choice가 choices에 없음: {ep}.decision.default_choice={default_choice}")
            decision = DecisionSpec(
                deadline_weeks=_req_int(dec_raw, "deadline_weeks", f"{ep}.decision", 1),
                default_choice=default_choice,
                choices=tuple(choices),
            )

        max_occ = item.get("max_occurrences")
        if max_occ is not None and (isinstance(max_occ, bool) or not isinstance(max_occ, int) or max_occ < 1):
            raise ConfigError(f"max_occurrences는 None 또는 1 이상 정수여야 함: {ep}")
        exc_group = item.get("exclusive_group")
        if exc_group is not None and not isinstance(exc_group, str):
            raise ConfigError(f"exclusive_group은 None 또는 문자열이어야 함: {ep}")

        parsed.append(
            EventDefinition(
                id=eid,
                name=_req_str(item, "name", ep),
                category=_req_str(item, "category", ep),
                priority=_req_int(item, "priority", ep),
                exclusive_group=exc_group,
                cooldown_weeks=_req_int(item, "cooldown_weeks", ep, 0),
                max_occurrences=max_occ,
                min_week=_req_int(item, "min_week", ep, 1),
                trigger=copy.deepcopy(item["trigger"]),
                hazard=hazard,
                on_fire=tuple(copy.deepcopy(on_fire_raw)),
                decision=decision,
            )
        )
    return EventsConfig(events=tuple(parsed))


def load_config_from_dicts(
    scenario_dict: dict[str, Any],
    balance_dict: dict[str, Any],
    events_dict: dict[str, Any],
) -> Config:
    """딕셔너리 3종을 검증해 불변 Config와 결정론적 config_hash를 반환한다."""
    scenario = _parse_scenario(scenario_dict)
    balance = _parse_balance(balance_dict, scenario.horizon_weeks)
    events = _parse_events(events_dict)
    bundle = {
        "scenario": copy.deepcopy(scenario_dict),
        "balance": copy.deepcopy(balance_dict),
        "events": copy.deepcopy(events_dict),
    }
    canonical = json.dumps(bundle, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    config_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return Config(
        scenario=scenario,
        balance=balance,
        events=events,
        config_hash=config_hash,
        raw_bundle=bundle,
    )

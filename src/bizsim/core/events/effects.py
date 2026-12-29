# 이벤트 Effect 타입 레지스트리 실행기와 선택지 예상 현금효과 산출 모듈
from __future__ import annotations

from typing import Any

from bizsim.core.config.models import Config
from bizsim.core.errors import ConfigError
from bizsim.core.events.expressions import evaluate_linear_expr
from bizsim.core.money import add_vat, krw, round_to_step, split_vat_inclusive, units
from bizsim.core.rng import RngFactory
from bizsim.core.state.company import CompanyState, FlagValue
from bizsim.core.state.events import ScheduledEvent
from bizsim.core.state.ledger import EntryType, FlowClass
from bizsim.core.systems import cashflow, inventory, modifiers, procurement


def _recent_avg_price_gross(state: CompanyState, config: Config) -> int:
    w = config.balance.rolling_window_weeks
    recent = state.history[-w:] if w > 0 else []
    sold_sum = sum(m.sold_b2c for m in recent)
    if sold_sum > 0:
        rev_sum = sum(m.revenue_gross for m in recent)
        return krw(rev_sum / sold_sum)
    return state.price


def _estimate_refund_net_cash_outflow(
    state: CompanyState,
    refund_qty: int,
    available_offsettable: int,
    config: Config,
) -> tuple[int, int]:
    """환불 시 (즉시 현금 유출액, 남은 상계가능 미수금)을 시뮬레이션한다."""
    if refund_qty <= 0:
        return 0, available_offsettable
    avg_price = _recent_avg_price_gross(state, config)
    refund_gross = refund_qty * avg_price
    ch = config.scenario.channel
    vat_rate = config.scenario.vat.rate
    if ch.fee_refunded_on_return:
        fee_base = krw(refund_gross * ch.platform_fee_rate)
        if ch.fee_rate_excludes_vat:
            fee_gross, _ = add_vat(fee_base, vat_rate)
        else:
            fee_gross = fee_base
        to_offset = max(0, refund_gross - fee_gross)
    else:
        to_offset = refund_gross
    offset = min(available_offsettable, to_offset)
    cash_out = to_offset - offset
    return cash_out, available_offsettable - offset


def estimate_effects_cash_delta(
    state: CompanyState,
    effects: tuple[dict[str, Any], ...] | list[dict[str, Any]],
    config: Config,
) -> int:
    """선택지 효과 목록을 실행했을 때 당주 즉시 발생하는 예상 현금 증감액을 계산한다(D2)."""
    avail_offset = sum(f.amount for f in state.ledger.schedule if f.offsettable and f.amount > 0)
    avail_stock = state.total_sellable_inventory()
    default_cost = config.scenario.suppliers[0].unit_cost_net
    vat_rate = config.scenario.vat.rate
    delta = 0

    for eff in effects:
        etype = eff["type"]
        if etype == "cash":
            delta += krw(evaluate_linear_expr(eff["amount"], state, config))
        elif etype == "refund_units":
            qty = units(evaluate_linear_expr(eff["units"], state, config))
            cash_out, avail_offset = _estimate_refund_net_cash_outflow(state, qty, avail_offset, config)
            delta -= cash_out
        elif etype == "consume_inventory":
            qty = units(evaluate_linear_expr(eff["units"], state, config))
            take = min(avail_stock, qty)
            avail_stock -= take
            shortfall = qty - take
            if shortfall > 0:
                buy_gross, _ = add_vat(shortfall * default_cost, vat_rate)
                delta -= buy_gross
        elif etype == "branch":
            # 보수적 사전 검증을 위해 분기 결과 중 가장 현금 유출이 큰 경로를 반영
            branch_deltas = [
                estimate_effects_cash_delta(state, out["effects"], config) for out in eff["outcomes"]
            ]
            if branch_deltas:
                delta += min(branch_deltas)
    return delta


def apply_effects(
    state: CompanyState,
    week: int,
    phase: str,
    instance_id: str,
    choice_id: str | None,
    effects: tuple[dict[str, Any], ...] | list[dict[str, Any]],
    rng: RngFactory,
    config: Config,
) -> tuple[list[dict[str, Any]], bool]:
    """Effect 목록을 순차 적용한다. 현금 출금 직후 파산 시 즉시 중단한다."""
    applied_records: list[dict[str, Any]] = []
    vat_rate = config.scenario.vat.rate
    rep_cfg = config.balance.reputation

    for idx, eff in enumerate(effects):
        etype = eff["type"]

        if etype == "cash":
            amount = krw(evaluate_linear_expr(eff["amount"], state, config))
            entry_type = EntryType(eff.get("entry_type", EntryType.EVENT_COST.value))
            memo = str(eff.get("memo", f"이벤트 현금 효과 ({instance_id})"))
            if amount != 0:
                cashflow.post(state, week, phase, entry_type, amount, instance_id, memo)
                if amount < 0:
                    if eff.get("vat_applicable", False):
                        net, vat = split_vat_inclusive(-amount, vat_rate)
                        state.pnl.event_costs += net
                        state.vat.input_vat_accrued += vat
                    else:
                        state.pnl.event_costs += -amount
                else:
                    state.pnl.event_gains += amount
            applied_records.append({"type": etype, "amount": amount})
            if cashflow.check_bankruptcy(state, week, phase, config):
                return applied_records, True

        elif etype == "schedule_cash":
            amount = krw(evaluate_linear_expr(eff["amount"], state, config))
            due_in = int(eff.get("due_in_weeks", 1))
            entry_type = EntryType(eff.get("entry_type", EntryType.EVENT_COST.value))
            flow_cls = FlowClass.INFLOW if amount > 0 else FlowClass.MANDATORY
            cashflow.schedule(
                state=state,
                created_week=week,
                due_week=week + max(1, due_in),
                amount=amount,
                entry_type=entry_type,
                flow_class=flow_cls,
                ref_id=instance_id,
            )
            applied_records.append({"type": etype, "amount": amount, "due_week": week + max(1, due_in)})

        elif etype == "modifier":
            dur_raw = eff.get("duration_weeks")
            duration = None if dur_raw is None else int(dur_raw)
            mod = modifiers.add_modifier(
                state=state,
                source=instance_id,
                target=str(eff["target"]),
                op=str(eff["op"]),
                value=float(eff["value"]),
                start_week=week,
                duration_weeks=duration,
            )
            applied_records.append({"type": etype, "modifier_id": mod.modifier_id, "target": mod.target})

        elif etype == "remove_modifiers":
            src_raw = str(eff.get("source", "self"))
            target_src = instance_id if src_raw == "self" else src_raw
            removed = modifiers.remove_modifiers_by_source(state, target_src)
            applied_records.append({"type": etype, "source": target_src, "removed": removed})

        elif etype == "rating_delta":
            delta = float(eff["value"])
            state.customer.rating = max(
                rep_cfg.rating_min,
                min(rep_cfg.rating_max, state.customer.rating + delta),
            )
            applied_records.append({"type": etype, "delta": delta, "rating": state.customer.rating})

        elif etype == "cs_tickets":
            added = units(evaluate_linear_expr(eff["amount"], state, config))
            state.customer.cs_backlog += added
            applied_records.append({"type": etype, "added": added})

        elif etype == "time_lock":
            hours = float(eff["hours"])
            weeks = max(1, int(eff.get("weeks", 1)))
            mod = modifiers.add_modifier(
                state=state,
                source=instance_id,
                target="time.weekly_hours_delta",
                op="add",
                value=-abs(hours),
                start_week=week,
                duration_weeks=weeks,
            )
            applied_records.append({"type": etype, "hours": hours, "weeks": weeks, "modifier_id": mod.modifier_id})

        elif etype == "inventory_writeoff":
            scope = str(eff.get("scope", "uninspected"))
            ratio = float(eff.get("ratio", 1.0))
            qty_drop, cost_drop = inventory.writeoff_inventory(state, scope, ratio)
            applied_records.append({"type": etype, "scrapped": qty_drop, "writeoff_cost": cost_drop})

        elif etype == "consume_inventory":
            qty = units(evaluate_linear_expr(eff["units"], state, config))
            dispatch = inventory.dispatch_fifo(state, qty, config)
            state.pnl.event_costs += dispatch.cogs
            shortfall = qty - dispatch.shipped_total
            shortfall_cash = 0
            if shortfall > 0:
                unit_cost = config.scenario.suppliers[0].unit_cost_net
                buy_net = shortfall * unit_cost
                buy_gross, buy_vat = add_vat(buy_net, vat_rate)
                cashflow.post(
                    state=state,
                    week=week,
                    phase=phase,
                    entry_type=EntryType.EVENT_COST,
                    amount=-buy_gross,
                    ref_id=instance_id,
                    memo=f"교환용 긴급 조달 ({shortfall}개)",
                )
                state.pnl.event_costs += buy_net
                state.vat.input_vat_accrued += buy_vat
                shortfall_cash = buy_gross
            applied_records.append(
                {
                    "type": etype,
                    "consumed": dispatch.shipped_total,
                    "shortfall": shortfall,
                    "shortfall_cash": shortfall_cash,
                }
            )
            if shortfall_cash > 0 and cashflow.check_bankruptcy(state, week, phase, config):
                return applied_records, True

        elif etype == "refund_units":
            qty = units(evaluate_linear_expr(eff["units"], state, config))
            if qty > 0:
                avg_price = _recent_avg_price_gross(state, config)
                refund_gross = qty * avg_price
                if config.scenario.product.price_includes_vat:
                    refund_net, refund_vat = split_vat_inclusive(refund_gross, vat_rate)
                else:
                    refund_net = refund_gross
                    refund_gross, refund_vat = add_vat(refund_net, vat_rate)

                ch = config.scenario.channel
                if ch.fee_refunded_on_return:
                    fee_base = krw(refund_gross * ch.platform_fee_rate)
                    if ch.fee_rate_excludes_vat:
                        fee_net = fee_base
                        fee_gross, fee_vat = add_vat(fee_net, vat_rate)
                    else:
                        fee_gross = fee_base
                        fee_net, fee_vat = split_vat_inclusive(fee_gross, vat_rate)
                    to_offset = max(0, refund_gross - fee_gross)
                    state.pnl.platform_fees -= fee_net
                    state.vat.input_vat_accrued -= fee_vat
                else:
                    to_offset = refund_gross

                state.pnl.refunds_net += refund_net
                state.vat.output_vat_accrued -= refund_vat

                offset_done, rem_cash = cashflow.offset_receivables(state, to_offset)
                if rem_cash > 0:
                    cashflow.post(
                        state=state,
                        week=week,
                        phase=phase,
                        entry_type=EntryType.REFUND_OUT,
                        amount=-rem_cash,
                        ref_id=instance_id,
                        memo=f"리콜/환불 현금 지급 ({qty}개)",
                    )
                applied_records.append(
                    {"type": etype, "units": qty, "offset": offset_done, "cash_out": rem_cash}
                )
                if rem_cash > 0 and cashflow.check_bankruptcy(state, week, phase, config):
                    return applied_records, True
            else:
                applied_records.append({"type": etype, "units": 0, "offset": 0, "cash_out": 0})

        elif etype == "set_price_ratio":
            prod = config.scenario.product
            ratio = float(eff["ratio"])
            state.price = round_to_step(state.price * ratio, prod.price_step, prod.min_price, prod.max_price)
            applied_records.append({"type": etype, "new_price": state.price})

        elif etype == "po_delay":
            scope = str(eff.get("scope", "largest_open"))
            delta_weeks = int(eff["weeks"])
            ok = procurement.delay_po(state, week, scope, delta_weeks, config)
            applied_records.append({"type": etype, "scope": scope, "weeks": delta_weeks, "applied": ok})

        elif etype == "po_split":
            scope = str(eff.get("scope", "largest_open"))
            ok = procurement.split_po(
                state=state,
                week=week,
                scope=scope,
                first_ratio=float(eff["first_ratio"]),
                first_delay=int(eff["first_delay"]),
                second_delay=int(eff["second_delay"]),
            )
            applied_records.append({"type": etype, "scope": scope, "applied": ok})

        elif etype == "hold_receivables":
            w_weeks = int(eff["window_weeks"])
            d_weeks = int(eff["delay_weeks"])
            held_cnt, held_amt = cashflow.delay_pending_receivables(state, week, w_weeks, d_weeks)
            applied_records.append(
                {"type": etype, "held_count": held_cnt, "held_amount": held_amt, "delay_weeks": d_weeks}
            )

        elif etype == "set_flag":
            flag_name = str(eff["flag"])
            val = int(eff["value"])
            dur_raw = eff.get("duration_weeks")
            if dur_raw is None or int(dur_raw) <= 0:
                expires = None
            else:
                expires = week + int(dur_raw) - 1
            state.flags[flag_name] = FlagValue(value=val, expires_week=expires)
            applied_records.append({"type": etype, "flag": flag_name, "value": val})

        elif etype == "spawn_event":
            target_event_id = str(eff["event_id"])
            prob = float(eff["probability"])
            delay = max(1, int(eff["delay_weeks"]))
            u = rng.stream(week, f"spawn:{instance_id}:{idx}").random()
            spawned = u < prob
            if spawned:
                sched_id = f"sev-{state.next_scheduled_event_seq:04d}"
                state.next_scheduled_event_seq += 1
                state.scheduled_events.append(
                    ScheduledEvent(
                        schedule_id=sched_id,
                        event_id=target_event_id,
                        fire_week=week + delay,
                        source_instance_id=instance_id,
                    )
                )
            applied_records.append(
                {"type": etype, "event_id": target_event_id, "spawned": spawned, "fire_week": week + delay}
            )

        elif etype == "branch":
            outcomes = eff["outcomes"]
            stream_name = f"branch:{instance_id}:{choice_id or 'fire'}:{idx}"
            u = rng.stream(week, stream_name).random()
            cum = 0.0
            chosen_effects: list[dict[str, Any]] = []
            for out in outcomes:
                cum += float(out["p"])
                if u <= cum:
                    chosen_effects = out["effects"]
                    break
            else:
                chosen_effects = outcomes[-1]["effects"]
            sub_records, bankrupt = apply_effects(
                state=state,
                week=week,
                phase=phase,
                instance_id=instance_id,
                choice_id=choice_id,
                effects=chosen_effects,
                rng=rng,
                config=config,
            )
            applied_records.append({"type": etype, "sub_effects": sub_records})
            if bankrupt:
                return applied_records, True

        else:
            raise ConfigError(f"미등록 Effect 실행 시도: {etype}")

    return applied_records, False

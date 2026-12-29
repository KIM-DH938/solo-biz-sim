# 미결 선택지 해소, 지연 이벤트 발동 및 주간 이벤트 트리거·충돌 해결을 담당하는 모듈
from __future__ import annotations

from bizsim.core.config.models import Config, EventDefinition
from bizsim.core.events.conditions import evaluate_condition
from bizsim.core.events.effects import apply_effects
from bizsim.core.events.metrics import evaluate_metric
from bizsim.core.rng import RngFactory
from bizsim.core.state.action import DecisionResponse
from bizsim.core.state.company import CompanyState, clone_state
from bizsim.core.state.events import EventLogEntry, EventStat, PendingDecision, ScheduledEvent


def resolve_pending_decisions(
    state: CompanyState,
    week: int,
    responses: tuple[DecisionResponse, ...],
    rng: RngFactory,
    config: Config,
    force_all_defaults: bool = False,
) -> tuple[list[EventLogEntry], list[str], bool]:
    """미결 이벤트 선택지를 응답 또는 기한 도래 기본값으로 해소한다."""
    resp_map = {r.instance_id: r.choice_id for r in responses}
    ordered = sorted(
        state.pending_decisions,
        key=lambda d: (d.fired_week, -d.priority, d.instance_id),
    )

    logs: list[EventLogEntry] = []
    warnings: list[str] = []
    remaining: list[PendingDecision] = []

    for idx, pd in enumerate(ordered):
        chosen: str | None = resp_map.get(pd.instance_id)
        if chosen is None:
            if force_all_defaults or pd.deadline_week <= week:
                chosen = pd.default_choice
                if not force_all_defaults:
                    warnings.append(
                        f"미결 이벤트({pd.instance_id}) 응답 누락으로 기본 선택({chosen})이 적용되었습니다."
                    )
            else:
                remaining.append(pd)
                continue

        ev_def = config.events.get_event(pd.event_id)
        if ev_def is None or ev_def.decision is None:
            continue
        choice_spec = None
        for ch in ev_def.decision.choices:
            if ch.id == chosen:
                choice_spec = ch
                break
        if choice_spec is None:
            continue

        records, bankrupt = apply_effects(
            state=state,
            week=week,
            phase="S6_DECISION",
            instance_id=pd.instance_id,
            choice_id=choice_spec.id,
            effects=choice_spec.effects,
            rng=rng,
            config=config,
        )
        logs.append(
            EventLogEntry(
                week=week,
                instance_id=pd.instance_id,
                event_id=pd.event_id,
                status="RESOLVED",
                choice_id=choice_spec.id,
                effects=records,
            )
        )
        if bankrupt:
            # 미처리된 잔여 미결 항목 보존 후 즉시 반환
            remaining.extend(ordered[idx + 1 :])
            state.pending_decisions = remaining
            return logs, warnings, True

    state.pending_decisions = remaining
    return logs, warnings, False


def _is_eligible(ev: EventDefinition, frozen: CompanyState, week: int) -> bool:
    if week < ev.min_week:
        return False
    stat = frozen.event_stats.get(ev.id)
    if stat is not None:
        if ev.max_occurrences is not None and stat.count >= ev.max_occurrences:
            return False
        if stat.last_fired_week is not None and (week - stat.last_fired_week) < ev.cooldown_weeks:
            return False
    for pd in frozen.pending_decisions:
        if pd.event_id == ev.id:
            return False
    return True


def _compute_hazard(ev: EventDefinition, frozen: CompanyState, config: Config) -> float:
    prob = ev.hazard.base
    for term in ev.hazard.terms:
        prob += term.coef * evaluate_metric(frozen, term.metric, config)
    return max(0.0, min(ev.hazard.cap, prob))


def _fire_single_event(
    state: CompanyState,
    ev: EventDefinition,
    week: int,
    rng: RngFactory,
    config: Config,
) -> tuple[EventLogEntry, bool]:
    instance_id = f"{ev.id}#{week}"
    records, bankrupt = apply_effects(
        state=state,
        week=week,
        phase="S12_EVENT",
        instance_id=instance_id,
        choice_id=None,
        effects=ev.on_fire,
        rng=rng,
        config=config,
    )
    stat = state.event_stats.get(ev.id)
    if stat is None:
        state.event_stats[ev.id] = EventStat(count=1, last_fired_week=week)
    else:
        stat.count += 1
        stat.last_fired_week = week

    status = "FIRED"
    if not bankrupt and ev.decision is not None:
        status = "PENDING_DECISION"
        state.pending_decisions.append(
            PendingDecision(
                instance_id=instance_id,
                event_id=ev.id,
                fired_week=week,
                deadline_week=week + ev.decision.deadline_weeks,
                priority=ev.priority,
                choices=[c.id for c in ev.decision.choices],
                default_choice=ev.decision.default_choice,
            )
        )

    entry = EventLogEntry(
        week=week,
        instance_id=instance_id,
        event_id=ev.id,
        status=status,
        choice_id=None,
        effects=records,
    )
    return entry, bankrupt


def evaluate_week_events(
    state: CompanyState,
    week: int,
    rng: RngFactory,
    config: Config,
) -> tuple[list[str], list[str], list[EventLogEntry], bool]:
    """S12: 지연 이벤트와 조건 기반 이벤트를 동일 스냅샷 기준으로 일괄 평가·발동한다."""
    frozen = clone_state(state)
    max_per_week = config.balance.max_events_per_week
    fired_groups: list[str] = []
    fired_ids: list[str] = []
    suppressed_ids: list[str] = []
    logs: list[EventLogEntry] = []
    fired_count = 0

    # 1. 지연 이벤트 큐 처리 (트리거·확률 생략, 캡 카운트만 반영)
    due_scheduled: list[ScheduledEvent] = []
    future_scheduled: list[ScheduledEvent] = []
    for se in state.scheduled_events:
        if se.fire_week == week:
            due_scheduled.append(se)
        else:
            future_scheduled.append(se)
    state.scheduled_events = future_scheduled
    due_scheduled.sort(key=lambda x: x.schedule_id)

    for se in due_scheduled:
        ev = config.events.get_event(se.event_id)
        if ev is None:
            continue
        entry, bankrupt = _fire_single_event(state, ev, week, rng, config)
        logs.append(entry)
        fired_ids.append(ev.id)
        fired_count += 1
        if ev.exclusive_group is not None and ev.exclusive_group not in fired_groups:
            fired_groups.append(ev.exclusive_group)
        if bankrupt:
            return fired_ids, suppressed_ids, logs, True

    # 2. 조건 충족 후보 이벤트 평가
    candidates: list[EventDefinition] = []
    for ev in config.events.events:
        if not _is_eligible(ev, frozen, week):
            continue
        if evaluate_condition(ev.trigger, frozen, config):
            candidates.append(ev)

    candidates.sort(key=lambda e: (-e.priority, e.id))

    for ev in candidates:
        u = rng.stream(week, f"event:{ev.id}").random()
        p = _compute_hazard(ev, frozen, config)
        if u >= p:
            continue

        group_blocked = ev.exclusive_group is not None and ev.exclusive_group in fired_groups
        cap_blocked = fired_count >= max_per_week
        if group_blocked or cap_blocked:
            suppressed_ids.append(ev.id)
            logs.append(
                EventLogEntry(
                    week=week,
                    instance_id=f"{ev.id}#{week}",
                    event_id=ev.id,
                    status="SUPPRESSED",
                    choice_id=None,
                    effects=[],
                )
            )
            continue

        entry, bankrupt = _fire_single_event(state, ev, week, rng, config)
        logs.append(entry)
        fired_ids.append(ev.id)
        fired_count += 1
        if ev.exclusive_group is not None:
            fired_groups.append(ev.exclusive_group)
        if bankrupt:
            return fired_ids, suppressed_ids, logs, True

    return fired_ids, suppressed_ids, logs, False

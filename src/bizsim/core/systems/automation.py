# 업무 자동화 누적 투자 시간, 레벨업 및 영구 운영시간 절감률 갱신을 담당하는 모듈
from __future__ import annotations

from dataclasses import dataclass

from bizsim.core.config.models import Config
from bizsim.core.state.company import CompanyState


@dataclass(frozen=True)
class AutomationUpdate:
    leveled_up: bool
    level: int
    saving_rate: float
    weekly_subscription_net: int


def update_automation(
    state: CompanyState,
    automation_hours: float,
    config: Config,
) -> AutomationUpdate:
    """자동화 누적 시간을 반영하고 임계치 돌파 시 영구 절감률과 구독료를 갱신한다."""
    a_cfg = config.balance.automation
    state.automation.hours_cum += max(0.0, float(automation_hours))

    prev_level = state.automation.level
    new_level = prev_level
    for idx, threshold in enumerate(a_cfg.thresholds):
        candidate_level = idx + 1
        if state.automation.hours_cum >= threshold and candidate_level > new_level:
            new_level = candidate_level

    if new_level > 0:
        saving = min(a_cfg.saving_cap, a_cfg.savings[new_level - 1])
        sub_net = a_cfg.subscription_weekly[new_level - 1]
    else:
        saving = 0.0
        sub_net = 0

    state.automation.level = new_level
    state.automation.saving_rate = saving
    state.automation.weekly_subscription_net = sub_net

    return AutomationUpdate(
        leveled_up=new_level > prev_level,
        level=new_level,
        saving_rate=saving,
        weekly_subscription_net=sub_net,
    )

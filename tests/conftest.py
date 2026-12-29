# pytest 공용 픽스처와 설정 빌더 헬퍼를 제공하는 모듈
from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

import pytest

from bizsim.core.config.loader import load_config_from_dicts
from bizsim.core.config.models import Config
from bizsim.services.config_io import load_config_from_dir

ROOT_DIR = Path(__file__).resolve().parents[1]
FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def default_config() -> Config:
    return load_config_from_dir(ROOT_DIR / "config")


@pytest.fixture
def tight_bundle() -> dict[str, Any]:
    return json.loads((FIXTURES_DIR / "scenario_tight.json").read_text(encoding="utf-8"))


@pytest.fixture
def tight_config(tight_bundle: dict[str, Any]) -> Config:
    return load_config_from_dicts(
        tight_bundle["scenario"], tight_bundle["balance"], tight_bundle["events"]
    )


def make_config(
    base_bundle: dict[str, Any],
    scenario_patch: dict[str, Any] | None = None,
    balance_patch: dict[str, Any] | None = None,
    events_list: list[dict[str, Any]] | None = None,
) -> Config:
    """테스트용 변형 Config를 깊은 복사로 안전하게 생성한다."""
    b = copy.deepcopy(base_bundle)
    if scenario_patch:
        _deep_update(b["scenario"], scenario_patch)
    if balance_patch:
        _deep_update(b["balance"], balance_patch)
    if events_list is not None:
        b["events"] = {"events": copy.deepcopy(events_list)}
    return load_config_from_dicts(b["scenario"], b["balance"], b["events"])


def _deep_update(dst: dict[str, Any], src: dict[str, Any]) -> None:
    for k, v in src.items():
        if isinstance(v, dict) and isinstance(dst.get(k), dict):
            _deep_update(dst[k], v)
        else:
            dst[k] = v

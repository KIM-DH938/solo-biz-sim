# 파일시스템에서 JSON 설정 3종을 읽어 코어 Config를 생성하는 로더 서비스 모듈
from __future__ import annotations

import json
from pathlib import Path

from bizsim.core.config.loader import load_config_from_dicts
from bizsim.core.config.models import Config


def default_config_dir() -> Path:
    """프로젝트 루트의 기본 config 디렉토리 경로를 반환한다."""
    return Path(__file__).resolve().parents[3] / "config"


def load_config_from_dir(config_dir: str | Path | None = None) -> Config:
    """지정 디렉토리의 scenario.json, balance.json, events.json을 로드·검증한다."""
    base = default_config_dir() if config_dir is None else Path(config_dir)
    scenario = json.loads((base / "scenario.json").read_text(encoding="utf-8"))
    balance = json.loads((base / "balance.json").read_text(encoding="utf-8"))
    events = json.loads((base / "events.json").read_text(encoding="utf-8"))
    return load_config_from_dicts(scenario, balance, events)

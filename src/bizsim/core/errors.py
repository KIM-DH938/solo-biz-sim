# 시뮬레이션 엔진 전반에서 사용하는 도메인 예외 클래스를 정의하는 모듈
from __future__ import annotations

from dataclasses import dataclass


class BizSimError(Exception):
    """시뮬레이터 최상위 예외."""


class ConfigError(BizSimError):
    """설정 파일 스키마 또는 의미 검증 오류."""


@dataclass(frozen=True)
class ValidationIssue:
    """의사결정 입력 검증 결과 항목."""

    code: str
    field: str
    message: str
    severity: str = "error"  # "error" | "warning"


class ActionValidationError(BizSimError):
    """유효하지 않은 WeeklyAction 입력 시 발생하는 예외."""

    def __init__(self, issues: list[ValidationIssue]) -> None:
        self.issues = list(issues)
        summary = "; ".join(f"[{item.code}] {item.field}: {item.message}" for item in issues)
        super().__init__(summary)


class GameOverError(BizSimError):
    """이미 종료(파산 또는 완주)된 상태에서 턴 진행을 시도할 때 발생하는 예외."""


class InvariantViolation(BizSimError):
    """회계·재고·스케줄 불변식이 깨졌을 때 즉시 중단하는 예외."""


class ReplayMismatchError(BizSimError):
    """리플레이 시 설정 해시 또는 상태 해시가 불일치할 때 발생하는 예외."""

# 원화 정수 반올림과 부가세 분리 및 절사 규칙을 담당하는 모듈
from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP

_ONE = Decimal("1")


def krw(value: float | Decimal | int) -> int:
    """금액을 원 단위 정수로 단일 반올림(ROUND_HALF_UP)한다."""
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    return int(dec.quantize(_ONE, rounding=ROUND_HALF_UP))


def units(value: float | Decimal | int) -> int:
    """수량을 정수로 반올림(ROUND_HALF_UP)하며 음수를 방지한다."""
    if isinstance(value, int) and not isinstance(value, bool):
        return max(0, value)
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    return max(0, int(dec.quantize(_ONE, rounding=ROUND_HALF_UP)))


def floor_to(amount: int, unit: int) -> int:
    """세법상 단위 미만 절사(0 방향으로 절사)를 수행한다."""
    if unit <= 1:
        return int(amount)
    if amount >= 0:
        return (amount // unit) * unit
    return -((-amount) // unit) * unit


def split_vat_inclusive(gross: int, vat_rate: float) -> tuple[int, int]:
    """VAT 포함 금액에서 (공급가액, 부가세)를 정수 합이 일치하도록 분리한다."""
    if vat_rate <= 0.0:
        return gross, 0
    divisor = _ONE + Decimal(str(vat_rate))
    net = krw(Decimal(gross) / divisor)
    vat = gross - net
    return net, vat


def add_vat(net: int, vat_rate: float) -> tuple[int, int]:
    """VAT 별도 공급가액에 부가세를 더해 (총액, 부가세)를 반환한다."""
    if vat_rate <= 0.0:
        return net, 0
    vat = krw(Decimal(net) * Decimal(str(vat_rate)))
    return net + vat, vat


def round_to_step(value: float, step: int, min_val: int, max_val: int) -> int:
    """가격을 step 단위로 반올림하고 허용 범위로 클램프한다."""
    stepped = krw(Decimal(str(value)) / Decimal(step)) * step
    return max(min_val, min(max_val, stepped))

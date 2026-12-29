# 시드와 주차 및 스트림 이름으로 결정론적 독립 난수기를 파생하는 모듈
from __future__ import annotations

import hashlib
import random


class RngFactory:
    """(seed, week, stream_name) 조합으로 독립된 random.Random 인스턴스를 생성한다."""

    def __init__(self, seed: int) -> None:
        self.seed = int(seed)

    def stream(self, week: int, name: str) -> random.Random:
        """SHA-256 해시로 스트림 전용 난수기를 생성한다."""
        payload = f"{self.seed}:{week}:{name}".encode("utf-8")
        digest = hashlib.sha256(payload).digest()
        derived = int.from_bytes(digest[:8], byteorder="big", signed=False)
        return random.Random(derived)

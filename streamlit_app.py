# Streamlit Community Cloud 배포용 루트 진입점 모듈
from __future__ import annotations

import sys
from pathlib import Path

_SRC_DIR = str(Path(__file__).resolve().parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from bizsim.interfaces.web.app import main

if __name__ == "__main__":
    main()

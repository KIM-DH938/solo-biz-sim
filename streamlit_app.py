# Streamlit Community Cloud 배포용 루트 진입점 모듈 (v1.3.0)
from __future__ import annotations

import os
import sys
from pathlib import Path

APP_RELEASE = "v1.3.0"

_SRC_DIR = str(Path(__file__).resolve().parent / "src")
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

# 클라우드 hot-pull 시 이전 버전의 캐시된 bizsim 모듈이 남지 않도록 릴리스 변경 시 1회 정리
if os.environ.get("_BIZSIM_LOADED_RELEASE") != APP_RELEASE:
    for _mod_name in [k for k in list(sys.modules) if k == "bizsim" or k.startswith("bizsim.")]:
        sys.modules.pop(_mod_name, None)
    os.environ["_BIZSIM_LOADED_RELEASE"] = APP_RELEASE

from bizsim.interfaces.web.app import main

if __name__ == "__main__":
    main()

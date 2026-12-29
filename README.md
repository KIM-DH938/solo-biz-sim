# 가상 1인 소기업 경영 시뮬레이터 (solo-biz-sim)

52주 턴제 1인 OEM 제조·유통업 경영 시뮬레이터.
현금흐름 시차(흑자 도산), 주 50시간 시간 제약(CS 백로그 강제 차감 및 이월), 인과관계 기반 이벤트, 결정론적 스냅샷 리플레이를 검증하기 위한 순수 파이썬 엔진과 Streamlit CEO 관제실(데스크톱·안드로이드 모바일 반응형)을 제공한다.

## 구조

- `config/`: 시나리오(`scenario.json`), 밸런스(`balance.json`), 이벤트(`events.json`) 및 JSON Schema (v1.1 검증 완료)
- `src/bizsim/core/`: UI·DB·LLM 의존성이 전혀 없는 순수 파이썬 시뮬레이션 엔진
- `src/bizsim/services/`: 게임 실행, 분기 리플레이, 포스트모템, 배치 밸런스 러너 및 정밀 진단 리포트
- `src/bizsim/adapters/`: SQLite 영속화 및 오프라인 기본 내레이터(Phase 3 Gemini 확장 대비)
- `src/bizsim/interfaces/web/`: Streamlit CEO War Room 대시보드(모바일 반응형 + JSON 백업/복원)
- `src/bizsim/interfaces/cli/`: 대화형 CLI
- `streamlit_app.py`: Streamlit Community Cloud 배포용 루트 진입점
- `tests/`: 단위·통합·웹 컨트롤러·아키텍처 검증 테스트 스위트

## 실행 방법

```powershell
# Streamlit CEO 관제실 실행 (데스크톱 & 모바일)
python -m streamlit run streamlit_app.py

# 전체 테스트 실행
$env:PYTHONPATH="src"; python -m pytest

# 새 게임 CLI 실행
$env:PYTHONPATH="src"; python -m bizsim.interfaces.cli.main new --seed 42

# 봇 3종 x 200시드 배치 검증
$env:PYTHONPATH="src"; python -m bizsim.interfaces.cli.main batch --seeds 200
```

상세 설계는 [DESIGN_PLAN.md](DESIGN_PLAN.md), 안드로이드 모바일·클라우드 배포 방법은 [docs/MOBILE_CLOUD_DEPLOY.md](docs/MOBILE_CLOUD_DEPLOY.md)를 참고한다.

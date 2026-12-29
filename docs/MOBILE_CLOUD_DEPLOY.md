# 안드로이드 모바일 및 Streamlit Community Cloud 무료 배포 가이드

PC가 꺼진 상태에서도 안드로이드 휴대폰(LTE/5G/Wi-Fi)으로 언제든 접속해 52주 경영 시뮬레이터를 플레이하기 위한 배포 안내입니다.

## 1. 모바일 최적화 적용 사항

- **반응형 CEO 관제실 레이아웃** — 데스크톱은 5열 KPI 카드, 안드로이드 세로 화면(`<=768px`)은 **현금 잔고 최상단 강조(2칸) + 2×2 KPI 그리드**로 한 화면에 핵심 수치를 압축 표시합니다.
- **터치 친화 컨트롤** — 48px 높이 버튼, 22px 슬라이더 핸들, 광고비 원터치 프리셋(`0원 / 20만 / 35만 / 50만`), 모바일 세로 이벤트 선택지 카드, `빠른 메뉴` 바를 제공합니다.
- **차트 스크롤 갇힘 방지** — Plotly 차트 터치 줌·드래그를 비활성화하고 탭 툴팁만 유지해 모바일 세로 스크롤이 부드럽습니다.
- **클라우드 세이브 백업·복원(JSON)** — 무료 클라우드 컨테이너 재시작에 대비해 15KB 내외의 결정론적 세이브 JSON 파일을 휴대폰에 다운로드·재업로드할 수 있습니다.

## 2. Streamlit Community Cloud 1분 무료 배포

1. GitHub 저장소(`solo-biz-sim`)에 본 프로젝트가 푸시된 상태에서 [Streamlit Community Cloud](https://share.streamlit.io/)에 GitHub 계정으로 로그인합니다.
2. **Create app → Deploy a public app from GitHub**를 선택하고 아래 값을 입력합니다.
   - **Repository**: `<GitHub아이디>/solo-biz-sim`
   - **Branch**: `main`
   - **Main file path**: `streamlit_app.py`
3. **Deploy!** 클릭 후 생성된 `https://<앱이름>.streamlit.app` 주소로 안드로이드 크롬에서 접속합니다.

## 3. 안드로이드 홈 화면에 앱처럼 추가하기

1. 안드로이드 **Chrome**에서 배포된 `https://...streamlit.app` 주소를 엽니다.
2. 우측 상단 메뉴(`⋮`) → **홈 화면에 추가(Add to Home screen)**를 탭합니다.
3. 홈 화면 아이콘으로 실행하면 브라우저 주소창 없이 전용 앱처럼 바로 플레이할 수 있습니다.

## 4. 보너스 — 같은 Wi-Fi에서 PC 로컬 바로 접속

클라우드 없이 집 Wi-Fi에서 바로 테스트하려면 프로젝트 폴더에서 아래 명령을 실행한 뒤 출력된 `Network URL`로 안드로이드 크롬에서 접속합니다.

```powershell
python -m streamlit run "c:\Users\김대\Desktop\antigravity\codex\solo-biz-sim\streamlit_app.py" --server.address 0.0.0.0 --server.port 8501
```

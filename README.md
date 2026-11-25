# SeaLens

AIS 항적 빅데이터 기반 AI 해상 이상행위 탐지 및 실시간 보안 관제 플랫폼
(「2026 스마트해운물류 × ICT 멘토링」)

## 진행 상태
- [x] Phase 0: 전체 계획 — `docs/PLAN.md`, `docs/ARCHITECTURE.md`
- [x] Phase 1: 뼈대 + Docker
- [x] Phase 2: AIS 데이터 파이프라인 (NOAA 완료, 해수부 검증 대기)
- [x] Phase 3: 정상 항로 학습 + 수신 커버리지 맵
- [x] Phase 4: 이상행위 탐지 규칙 5종
- [x] Phase 5: AI 모델 + 합성 이상 데이터 + 평가 (F1 0.882)
- [x] Phase 6: 위험도·SHAP·자동 요약
- [x] Phase 7: 실시간 재생(replay) + WebSocket
- [x] Phase 8: 웹 관제 대시보드 (목업 1)
- [x] Phase 9: 이상 선박 상세 분석 화면 (목업 2)
- [x] Phase 10: 모바일 PWA + 푸시 (목업 3)
- [ ] Phase 11: 테스트·README·시연 문서 정리

## 실행 방법
1. Docker Desktop 실행 → 왼쪽 아래 **Engine running** 확인
2. 프로젝트 폴더에서:
   ```
   docker compose up --build
   ```
3. 접속

| 서비스 | 주소 | 설명 |
|---|---|---|
| 관제 웹 | http://localhost:5173 | React + Vite |
| 모바일 PWA | http://localhost:5174 | React PWA |
| 백엔드 API | http://localhost:8000/health · /docs | FastAPI |
| DB | localhost:5432 (sealens/sealens) | PostgreSQL 16 + PostGIS 3.4, 로컬 개발 전용 계정 |

종료: `docker compose down` (DB 데이터까지 지우려면 `docker compose down -v`)

## 테스트
- 컨테이너 안(DB 연결 포함): `docker compose exec -e SEALENS_REQUIRE_DB=1 backend pytest -q`
- 로컬: `cd backend && .venv\Scripts\python -m pytest -q` (DB 테스트는 건너뜀)

## 데이터 준비 (Phase 2)
1. NOAA 원본을 `data/raw/noaa/`에 둔다: `AIS_2023_01_01.zip`, `AIS_2023_01_02.zip`
   (https://coast.noaa.gov/htdata/CMSP/AISDataHandler/2023/index.html)
2. 파이썬 환경(최초 1회):
   ```
   python -m venv .venv
   .venv\Scripts\python -m pip install -r ml/requirements.txt
   ```
3. 파이프라인 실행 → `data/processed/`(git 제외), `data/sample/noaa_sample.parquet`, 실측값 기록
   ```
   .venv\Scripts\python -m ml.data.ingest
   ```
4. 테스트: `.venv\Scripts\python -m pytest -q ml/tests`

설정(해역·정제 기준·항해 분리 기준)은 `ml/config.yaml`.

## 정상 항로·커버리지 맵 (Phase 3)
```
.venv\Scripts\python -m ml.routes      # 선종별 정상 항로 → ml/artifacts/routes_noaa.geojson
.venv\Scripts\python -m ml.coverage    # 수신 커버리지 맵 → ml/artifacts/coverage_noaa.geojson
.venv\Scripts\python -m ml.load_db     # PostGIS 적재 (docker compose 실행 중일 때)
```
결과 이미지: `docs/results/img/phase3_routes.png`, `phase3_coverage.png`

## 이상행위 탐지 규칙 (Phase 4)
```
.venv\Scripts\python -m ml.anchorage              # 항만·정박지 구역 자동 추출
.venv\Scripts\python -m backend.app.rules.batch   # 7일치 전체 탐지 → 실측 건수·사례 이미지·PostGIS
```
- 규칙: `backend/app/rules/` (dark·rendezvous·deviation·loitering·static)
- 임계값: `backend/app/config/thresholds.yaml`
- 테스트: `cd backend && ..\.venv\Scripts\python -m pytest -q` (Docker: `docker compose exec -e SEALENS_REQUIRE_DB=1 backend pytest -q`)

## AI 모델·평가 (Phase 5)
GPU(CUDA) 사용 시 PyTorch는 별도 설치: `.venv\Scripts\python -m pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cu124`
```
.venv\Scripts\python -m ml.evaluate --out docs/results/metrics.json   # 합성 이상 주입 → 학습 → 평가 (약 3분, GPU)
.venv\Scripts\python -m ml.evaluate --seed 7                           # 재현성 확인 (모델은 덮어쓰지 않음)
```
- 모델: `ml/models/` (LSTM 항적 예측, Transformer AE), 합성 이상: `ml/synth.py`, 윈도우 특징: `ml/features.py`
- 저장: `ml/artifacts/models/` (`*.pt`, `*.joblib`은 git 제외 — 위 명령으로 다시 생성)

## 위험도·SHAP·자동 요약 (Phase 6)
```
.venv\Scripts\python -m backend.app.scoring.batch   # 이벤트 → 위험도·SHAP·요약 → PostGIS alerts (약 80초, GPU)
```
API (http://localhost:8000/docs)

| 경로 | 설명 |
|---|---|
| `GET /alerts?limit&min_risk&type&status&alert_only` | 위험도순 경보 목록 |
| `GET /alerts/{id}` | 상세: 항적·예측 위치·학습 항로·시계열·SHAP·요약·타임라인·선박 정보 |
| `PATCH /alerts/{id}` `{"status": "tracking"}` | 상태 변경 (new·ack·false_positive·tracking·shared) |
| `GET /stats/summary` | KPI·유형별 건수·시간대별 이벤트·모델 F1 |

## 실시간 재생 (Phase 7)
과거 AIS를 시간순으로 재생해 '실시간'을 재현한다 (유료 실시간 피드 미사용).
```
curl -X POST localhost:8000/replay/start -H "Content-Type: application/json" -d "{\"speed\": 8}"
```
| 경로 | 설명 |
|---|---|
| `POST /replay/start` `{"speed": 8, "start_ts": "2023-01-07T00:00:00Z"}` | 재생 시작 (기존 실시간 경보 초기화) |
| `POST /replay/stop` · `POST /replay/speed` · `GET /replay/status` | 정지·배속 변경·상태 |
| `WS /ws` | snapshot(접속 직후) · positions(1초마다 변경 선박) · alert(새 경보) · status · ping/pong |
| `GET /alerts?source=live` | 재생 중 발생한 경보 |

측정: `.venv\Scripts\python -m backend.app.replay --speed 8 --hours 6` (엔진 벤치마크), `.venv\Scripts\python -m backend.app.live.ws_check` (WebSocket 지연, 서버 실행 중)

## 웹 관제 대시보드 (Phase 8)
`docker compose up --build` 후 http://localhost:5173 — 재생이 멈춰 있으면 화면이 자동으로 ×8 재생을 시작한다.

![관제 대시보드](docs/results/img/phase8_dashboard.png)

- 지도: MapLibre(오프라인 해안선 `frontend/public/land.geojson`, 다시 만들기 `cd frontend && npm run land`) + deck.gl
- 개발 중에는 `frontend/` 소스가 컨테이너에 연결되어 저장하면 바로 반영됨

## 이상 선박 상세 분석 (Phase 9)
대시보드에서 경보를 누르거나 왼쪽 메뉴 '분석' → http://localhost:5173/alerts/{id}

![상세 분석](docs/results/img/phase9_detail_dark.png)

- 항적 재생(▶, 실제 1초 = 8분), 실제 항적 vs LSTM·등속 예측 위치, 속력·이상 점수 시계열, SHAP, 자동 요약, 타임라인
- 조치 버튼(관계기관 공유·오탐 처리·집중 추적 지정)은 `PATCH /alerts/{id}`로 상태 저장

## 모바일 알림 PWA (Phase 10)
http://localhost:5174 (휴대폰 크기로 보려면 브라우저 개발자 도구의 기기 모드)

- 경보 목록·필터·상단 알림 배너, 경보 상세(작은 지도·AI 요약·기지 거리·조치 버튼), 지도·추적 선박·설정 탭
- 푸시: 설정 탭 → '알림 받기' → 브라우저 알림 허용 → '테스트 알림 보내기'. 재생 중 위험도 85 이상 새 경보는 자동 발송
- VAPID 키는 처음 실행 시 `secrets/`에 생성 (git 제외)

## 이력·통계·설정 (관제 웹 메뉴)
- 이력 http://localhost:5173/history — 전체 경보 검색·필터, 행을 누르면 상세
- 통계 http://localhost:5173/stats — 실측 성능·데이터 규모·일별 경보·위험도 분포
- 설정 http://localhost:5173/settings — 재생 제어(처음부터·배속·정지·시작 시각), 현재 탐지 기준
- 화면의 시각은 **재생 중인 과거 데이터의 시각**(2023-01, PST)이며, 헤더에 현재 시각(KST)을 함께 표시

## 폴더
```
backend/      FastAPI (app/main.py, app/config/thresholds.yaml)
frontend/     관제 웹
mobile-pwa/   모바일 알림 PWA
ml/           데이터 처리·모델 (Phase 2~)
db/init/      PostGIS 초기 스키마
data/raw/     원본 데이터 (git 제외)   data/sample/  소량 샘플
docs/         계획·구조·결정·문제 해결·실측 결과
```

## 문서
- 계획: `docs/PLAN.md` · 구조: `docs/ARCHITECTURE.md`
- 결정 기록: `docs/DECISIONS.md` · 문제 해결: `docs/TROUBLESHOOTING.md`
- 실측 결과: `docs/results/RESULTS.md`

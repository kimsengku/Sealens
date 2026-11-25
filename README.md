# SeaLens — AIS 항적 빅데이터 기반 AI 해상 이상행위 탐지 및 실시간 보안 관제 플랫폼

「2026 스마트해운물류 × ICT 멘토링」 프로젝트

과거 AIS 항적으로 **정상 항로·운항 패턴을 학습**하고, 시간순으로 재생한 AIS 스트림에서 **5가지 이상행위**를 찾아
**0~100 위험도와 판단 근거(SHAP·자동 요약)**를 관제사에게 보여주고, 고위험 경보는 **모바일로 푸시**합니다.

| 이상행위 | 판단 방법 |
|---|---|
| 1. AIS 신호 의도적 소실 | 수신 양호 해역에서 30분 이상 공백 + 소실 직전 감속 + 재수신 위치 vs 예측 위치 차이 |
| 2. 선박 간 해상 접선(환적 의심) | 항만·정박지 밖 500m 이내, 둘 다 3kn 이하, 30분 이상 |
| 3. 정상 항로 이탈 | HDBSCAN으로 학습한 같은 방향 차선 중심선에서 2NM·차선 폭 3배 이상, 20분 이상 |
| 4. 장시간 배회 | 2시간 동안 3NM 범위 안에서 4NM 이상 저속 선회 |
| 5. 정적정보 불일치 | 신고 선종·길이와 운항 패턴(조업 같은 선회, 속력)이 맞지 않음 |

![관제 대시보드](docs/results/img/phase8_dashboard.png)

## 핵심 결과 (모두 스크립트 실측값 — [RESULTS.md](docs/results/RESULTS.md) · [metrics.json](docs/results/metrics.json))

| 항목 | 결과 |
|---|---|
| 데이터 | NOAA AIS 7일(2023-01-01~07) 원본 55,774,952행 → LA/롱비치 해역 정제 2,216,035행 · 선박 980척 · 항해 1,425개 |
| 정상 항로 | HDBSCAN 항로 138개 (5일 학습→2일 검증 차선 포함률 40.2%, 화물·유조선 50.3%) |
| **이상 탐지 (합성 이상 시험)** | **결합 모델 F1 0.882** (Precision 0.874 · Recall 0.889, 목표 ≥ 0.85) · 시드 3개 0.865~0.890 · 규칙만 0.623 |
| 항적 예측 (LSTM) | 21분 ADE 0.426NM (등속 0.456) · 48분 FDE 2.658NM (등속 2.969) |
| 위험도 결합 효과 | 규칙만으로 184건이던 항로 이탈 경보 → AI 결합 후 2건 (전체 491건 중 경보 29건) |
| 실시간 처리 | 7,498 메시지/초 (×8 재생에 필요 28.8) · 탐지 1회 0.76초 · 경보 1건 66ms · WebSocket 왕복 2.1ms |

> 실제 이상 라벨이 없어 **합성 이상 주입**(소실·이탈·접선·배회)으로 학습·평가했습니다. 실제 사건에서의 성능은 다를 수 있습니다.

## 빠른 시작

### 준비물
| 도구 | 확인한 버전 |
|---|---|
| Docker Desktop (Engine running) | 29.0.1, Compose v2.40 |
| Python | 3.11 이상 (개발 3.13.5, 백엔드 컨테이너 3.12) |
| Node.js / npm | 20 이상 (개발 22.17 / 10.9) |
| (선택) NVIDIA GPU | 모델 학습 시간 단축 (CPU만으로도 동작) |

### 1) 데이터 받기 (최초 1회)
NOAA MarineCadastre AIS 하루치 zip 7개(각 약 300MB)를 `data/raw/noaa/`에 저장합니다.
```
https://coast.noaa.gov/htdata/CMSP/AISDataHandler/2023/AIS_2023_01_01.zip   (… AIS_2023_01_07.zip까지)
```

### 2) 파이썬 환경과 학습·평가 (최초 1회, GPU 약 10분 / CPU는 더 오래)
```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r ml/requirements.txt -r backend/requirements.txt
# GPU가 있으면: .venv\Scripts\python -m pip install torch==2.6.0 --index-url https://download.pytorch.org/whl/cu124
.venv\Scripts\python -m ml.data.ingest          # 정제·항해 분할·가명 처리 → data/processed (약 2분)
.venv\Scripts\python -m ml.routes               # 정상 항로 학습
.venv\Scripts\python -m ml.coverage             # 수신 커버리지 맵
.venv\Scripts\python -m ml.anchorage            # 항만·정박지 구역
.venv\Scripts\python -m ml.evaluate             # 합성 이상 → LSTM·TAE·IF·결합 모델 학습·평가 (약 3분, GPU)
```

### 3) 실행
```powershell
docker compose up --build -d
.venv\Scripts\python -m backend.app.rules.batch     # 7일치 탐지 → PostGIS
.venv\Scripts\python -m backend.app.scoring.batch   # 위험도·SHAP·요약 → PostGIS
```

| 화면 | 주소 |
|---|---|
| 웹 관제 (관제·분석·이력·통계·설정) | http://localhost:5173 — 열면 과거 AIS ×8 재생이 자동 시작 |
| 모바일 알림 PWA | http://localhost:5174 — 설정 탭 '알림 받기'로 Web Push |
| API 문서 | http://localhost:8000/docs |

### 4) 전체 점검
```powershell
.venv\Scripts\python scripts\verify.py     # 서비스·테스트·빌드·API·화면·WebSocket·실측값 32항목
```

## 화면
| 화면 | 내용 |
|---|---|
| 관제 (목업 1) | KPI 5개, 실시간 항적 지도(학습 항로·경보 말풍선), 위험도순 경보, 시간대별·유형별 차트 |
| 분석 (목업 2) | 항적 재생(실제 vs LSTM·등속 예측), 속력·재구성 오차 시계열, SHAP 기여도, 자동 요약, 타임라인, 조치 버튼 |
| 이력 | 전체 경보 검색(유형·등급·상태·출처·선박 ID) |
| 통계 | 방법별 F1/P/R, LSTM 오차, 처리량, 일별 경보, 위험도 분포 |
| 설정 | 재생 제어(처음부터·배속·정지·시작 시각), 현재 탐지 기준 |
| 모바일 (목업 3) | 알림 배너·경보 목록·필터, 경보 상세(지도·AI 요약·기지 거리), 현장 출동·VHF·집중 추적·오탐 신고 |

> 화면의 시각은 **재생 중인 과거 데이터의 시각**(2023-01, PST)입니다. 유료 실시간 피드 대신 과거 AIS를 시간순으로 재생해 실시간 관제를 재현합니다. 헤더에 현재 시각(KST)을 함께 표시합니다.

## 구조
```mermaid
flowchart LR
  NOAA[NOAA AIS 7일] --> ING[ml.data.ingest 정제·가명]
  ING --> ROUTE[HDBSCAN 항로] & COV[커버리지 맵] & ANCH[정박지 구역]
  ING --> EVAL[ml.evaluate 합성 이상 → LSTM·TAE·IF·GBM]
  ING --> REPLAY[replay ×8]
  REPLAY --> RULES[규칙 5종] --> RISK[위험도·SHAP·요약]
  ROUTE & COV & ANCH --> RULES
  EVAL -. 모델 .-> RISK
  RISK --> DB[(PostGIS)] & WS[WebSocket] & PUSH[Web Push]
  WS --> WEB[관제 웹]
  PUSH --> PWA[모바일 PWA]
  DB --> WEB & PWA
```
자세한 구조: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)

```
backend/app/   FastAPI · rules(규칙 5종) · scoring(위험도·SHAP·요약) · live(재생·WebSocket) · push · config/thresholds.yaml
ml/            data(ingest) · routes · coverage · anchorage · synth(합성 이상) · features · models(LSTM, TAE) · evaluate
frontend/      관제 웹 (React·TS·Vite·MapLibre·deck.gl·Recharts·Tailwind)
mobile-pwa/    모바일 알림 PWA (서비스 워커·Web Push)
db/init/       PostGIS 스키마        scripts/verify.py  전체 점검
data/raw/      원본(git 제외)        data/sample/       샘플        secrets/  VAPID 키(git 제외)
docs/          PLAN · ARCHITECTURE · DECISIONS · TROUBLESHOOTING · DEMO · REPORT_MATERIALS · results/
```

## 테스트
| 범위 | 명령 | 결과 |
|---|---|---|
| 백엔드(Docker, DB 포함) | `docker compose exec -e SEALENS_REQUIRE_DB=1 backend pytest -q` | 37 passed |
| ML | `.venv\Scripts\python -m pytest -q ml/tests` | 23 passed |
| 전체 점검 | `.venv\Scripts\python scripts\verify.py` | 32/32 |

## 한계와 다음 과제
- **해역:** 목업·개요서는 부산 해역이지만, 학교 네트워크에서 공공데이터포털 접속이 막혀 해수부 AIS를 확보하지 못해 NOAA(LA/롱비치)로 시연합니다. 해역 설정(`thresholds.yaml`의 dashboard·mobile, `ml/config.yaml`)과 해안선 범위(`npm run land`)만 바꾸면 같은 파이프라인을 적용할 수 있습니다 — [DECISIONS.md](docs/DECISIONS.md)
- **평가:** 합성 이상 기준이며 실제 사건 라벨이 없습니다. 정상 항로 검증 포함률이 40%라 학습되지 않은 정상 항로가 남아 있습니다.
- **예측:** 실제 소실 구간에서는 등속 예측이 LSTM보다 재수신 위치에 가까워(0.78 vs 1.48NM) 판정에 등속을 씁니다.
- **모바일:** 아군 함정 실시간 위치가 없어 '기지 기준 거리'로 대체했습니다. 휴대폰 실기기 푸시는 HTTPS 배포가 필요합니다.
- 기상(해양기상부이) 요인 분리는 범위 밖으로 남겼습니다.

## 문서
- 계획 [PLAN.md](docs/PLAN.md) · 구조 [ARCHITECTURE.md](docs/ARCHITECTURE.md) · 결정 [DECISIONS.md](docs/DECISIONS.md) · 문제 해결 [TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md)
- 실측 결과 [RESULTS.md](docs/results/RESULTS.md) · 시연 [DEMO.md](docs/DEMO.md) · 결과보고서 자료 [REPORT_MATERIALS.md](docs/REPORT_MATERIALS.md) · **결과보고서 쪽별 작성 가이드 [REPORT_GUIDE.md](docs/REPORT_GUIDE.md)** · **결과보고서 초안(예시 형식) [REPORT_DRAFT.md](docs/REPORT_DRAFT.md)**

## 진행 기록
Phase 0 계획 → 1 뼈대·Docker → 2 데이터 → 3 항로·커버리지 → 4 규칙 5종 → 5 AI·합성 이상·평가 → 6 위험도·SHAP·요약 → 7 재생·WebSocket → 8 대시보드 → 9 상세 분석 → 10 모바일 PWA·푸시 → 11 테스트·문서 (`git log --oneline`)

# SeaLens 아키텍처

## 전체 구성

```mermaid
flowchart LR
    subgraph DATA[데이터]
        NOAA[NOAA AIS CSV<br/>data/raw/noaa]
        MOF[해수부 AIS<br/>data/raw/mof]
    end

    subgraph ML[ml/ 오프라인 학습]
        ING[ingest·정제·trip 분할<br/>Parquet]
        ROUTE[HDBSCAN 정상 항로]
        COV[수신 커버리지 맵]
        SYN[합성 이상 주입]
        LSTM[LSTM/GRU Seq2Seq<br/>항적 예측]
        TAE[Transformer AE<br/>+ IsolationForest]
        EVAL[evaluate<br/>F1·ADE/FDE]
    end

    subgraph BE[backend/ FastAPI]
        REPLAY[replay 스트리머<br/>배속 재생]
        RULES[규칙 엔진 5종<br/>thresholds.yaml]
        SCORE[위험도 0~100<br/>SHAP·자동 요약]
        API[REST API]
        WS[WebSocket /ws]
        PUSH[Web Push]
    end

    DB[(PostgreSQL 16<br/>+ PostGIS)]

    subgraph FE[화면]
        WEB[frontend/<br/>관제 대시보드·상세 분석]
        PWA[mobile-pwa/<br/>경보 앱]
    end

    NOAA --> ING
    MOF --> ING
    ING --> ROUTE & COV & SYN
    SYN --> LSTM & TAE --> EVAL
    ROUTE & COV --> DB
    ING --> REPLAY
    REPLAY --> RULES --> SCORE
    LSTM -. 모델 파일 .-> SCORE
    TAE -. 모델 파일 .-> SCORE
    DB <--> RULES
    SCORE --> DB
    SCORE --> WS --> WEB
    SCORE --> PUSH --> PWA
    API --> WEB & PWA
```

## 실시간 처리 흐름

```mermaid
sequenceDiagram
    participant R as replay
    participant E as 규칙 엔진
    participant M as AI 모델
    participant S as 위험도 산출
    participant W as 웹 대시보드
    participant P as 모바일 PWA
    R->>E: AIS 메시지 (시간순, ×N 배속)
    E->>E: 선박별 상태 갱신 (마지막 위치·속력·공백)
    E->>M: 이벤트 후보 + 최근 항적 창
    M-->>S: 예측 위치 오차·재구성 오차·IF 점수
    E-->>S: 규칙 이벤트 점수
    S->>S: 0~100 위험도 + SHAP + 요약문
    S->>W: WebSocket 위치·경보
    S->>P: 위험도 ≥ 임계값이면 Web Push
```

## 디렉터리
```
frontend/      React+TS+Vite, MapLibre GL+deck.gl, Recharts, Tailwind
mobile-pwa/    React PWA, service worker, Web Push
backend/app/   FastAPI (api, ws, replay, rules, scoring, config/thresholds.yaml)
ml/            data(ingest), routes, coverage, synth, models, evaluate
data/raw/      원본 (git 제외)   data/sample/  소량 샘플
docs/results/  metrics.json, RESULTS.md, img/
```

## 주요 데이터 모델 (PostGIS)
| 테이블 | 내용 |
|---|---|
| vessels | 마스킹 ID, MMSI(해시), 선종, 길이·폭, 국적(MID) |
| positions | 선박, 시각, 위치(geography Point), SOG, COG, Heading |
| routes | 선종, 군집 ID, 중심선(LineString), 폭 |
| coverage_cells | 격자, 평균 수신 간격, 수신 양호 여부 |
| events | 유형, 선박(들), 시작·끝, 위치, 세부값(JSON) |
| alerts | 이벤트, 위험도, SHAP(JSON), 요약문, 상태(신규/확인/오탐/추적) |

## 최종 구현 (Phase 11 기준)

```mermaid
flowchart TB
  subgraph Offline[오프라인 학습·평가 (.venv, GPU 선택)]
    A[ml.data.ingest<br/>정제·항해 분할·가명] --> B[ml.routes<br/>HDBSCAN 항로 138]
    A --> C[ml.coverage<br/>수신 품질 격자]
    A --> D[ml.anchorage<br/>항만·정박지]
    A --> E[ml.evaluate<br/>합성 이상 → LSTM·TAE·IF·GBM]
  end
  subgraph Backend[backend 컨테이너 (Python 3.12, PyTorch CPU)]
    R[live.engine<br/>replay ×8 · 10분 주기 탐지] --> S[rules 5종] --> T[scoring<br/>위험도·SHAP·요약]
    T --> U[(PostGIS<br/>events·alerts·kpi·push_subscriptions)]
    T --> V[WebSocket /ws]
    T --> W[Web Push]
    X[REST API<br/>alerts·search·stats·map·mobile·replay·config]
  end
  B & C & D & E -. ml/artifacts .-> Backend
  V --> F[frontend :5173<br/>관제·분석·이력·통계·설정]
  X --> F
  W --> G[mobile-pwa :5174<br/>경보·상세·조치·설정]
  X --> G
```

| 구성 요소 | 위치 | 비고 |
|---|---|---|
| 규칙 5종 | `backend/app/rules/` | 임계값 `backend/app/config/thresholds.yaml` |
| 위험도·SHAP·요약 | `backend/app/scoring/` | 결합 모델 `ml/artifacts/models/hybrid_gbm.joblib` |
| 실시간 재생 | `backend/app/live/` | WebSocket `snapshot·positions·alert·status·pong` |
| API | `backend/app/api.py`, `dashboard.py`, `insights.py`, `mobile.py`, `push.py` | http://localhost:8000/docs |
| 학습 산출물 | `ml/artifacts/` | 항로·커버리지·정박지 GeoJSON, 모델(`*.pt`, `*.joblib`은 git 제외) |
| 점검 | `scripts/verify.py` | 32항목 |

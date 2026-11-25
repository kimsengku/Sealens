# SeaLens 개발 계획 (Phase 0)

> **진행 결과 (2026-11-25): Phase 0~11 완료.** 계획과 달라진 점은 `DECISIONS.md`, 실측은 `results/RESULTS.md`. 시연 해역은 데이터 확보 문제로 NOAA(LA/롱비치)

기준 자료: `docs/overview.pdf`(개요서), `docs/mockups/01_dashboard.png`·`02_detail.png`·`03_mobile.png`, `CLAUDE.md`
최종 산출물 정리 기준: `docs/result_report_template.pdf`

## 진행 규칙
- Phase 시작 전: 할 일·완료 기준을 3~5줄로 공유
- Phase 종료 시: ① 테스트/실행 확인 ② README 갱신 ③ `Phase N: 내용` 커밋 ④ 결과 요약 후 대기("진행" 시 다음 Phase)
- 수치는 실제 실행값만 `docs/results/metrics.json`·`RESULTS.md`에 기록 (추측 금지)
- 막힌 문제 → `docs/TROUBLESHOOTING.md` (문제)/(원인)/(해결)
- 개요서와 다른 결정 → `docs/DECISIONS.md`
- 화면 Phase(8~10) → Playwright 스크린샷 `docs/results/img/` + 목업과의 차이 보고

## 확정이 필요한 결정 (Phase 2 전에)
| # | 쟁점 | 기본안(제안) |
|---|---|---|
| Q1 | 목업은 부산·대한해협인데 기본 데이터(NOAA)는 미국 연안 | **확정(2026-11-24): 시연은 부산 해역 고정.** NOAA = 모델 사전 학습·평가용, 해수부 AIS = 부산 해역 정상 항로·커버리지·replay 시연용. DECISIONS.md 참고 |
| Q2 | 기상청 해양기상부이(개요서 2.2) | 미국 해역에 맞춰 NOAA NDBC 부이로 대체 가능. 범위가 크면 Phase 6 이후 선택 과제로 미룸 |
| Q3 | 지도 배경 타일 | API 키가 필요 없는 오프라인 해안선 GeoJSON(Natural Earth) + 다크 테마로 직접 그림 |

## Phase 목록

| Phase | 내용 | 주요 산출물 | 완료 기준 |
|---|---|---|---|
| 0 | 전체 계획 | PLAN.md, ARCHITECTURE.md, 기록 문서 틀 | 문서 커밋, 사용자 확인 |
| 1 | 뼈대 + Docker | `docker-compose.yml`(db·backend·frontend·mobile-pwa), FastAPI `/health`, Vite 빈 화면, PostGIS 초기 스키마 | `docker compose up --build` 후 4개 서비스 정상, `pytest -q` 통과 |
| 2 | AIS 데이터 파이프라인 | `ml/data/ingest.py`(CSV→해역 자르기→Parquet), 정제(중복·이상 좌표·속력 튐 제거), 항해 단위(trip) 분할, 선박명 마스킹(C-0217 형식), `data/sample/`, 해수부 데이터 연결 가능성 검증 | 건수·선박 수·결측률을 RESULTS.md에 기록, 해수부 검증 결과 DECISIONS.md 기록 |
| 3 | 정상 항로 학습 + 수신 커버리지 맵 | 선종별 HDBSCAN 항로 군집, 항로 중심선·폭, 격자별 수신 간격 통계(커버리지 맵) | 군집 수·노이즈 비율 기록, 항로/커버리지 지도 이미지 저장 |
| 4 | 이상행위 탐지 규칙 5종 | 신호 소실 / 접선 / 항로 이탈 / 배회 / 정적정보 불일치 탐지기, 임계값 `backend/app/config/thresholds.yaml` | 규칙별 단위 테스트 통과, 샘플 데이터 탐지 건수 기록 |
| 5 | AI 모델 + 합성 이상 + 평가 | 합성 이상 주입기(소실·이탈·접선·배회), LSTM/GRU Seq2Seq 항적 예측, Transformer AutoEncoder + IsolationForest, `ml/evaluate.py` | ADE/FDE, Precision/Recall/F1(목표 ≥ 0.85) 실측값을 metrics.json에 기록 |
| 6 | 위험도·SHAP·자동 요약 | 규칙 점수 + 모델 점수 결합 0~100 위험도, SHAP 기여도, 템플릿 기반 한국어 요약문 | 위험도 분포·SHAP 예시 기록, API로 조회 가능 |
| 7 | 실시간 재생 + WebSocket | `backend/app/replay.py`(배속 지원), 스트림 탐지, `/ws` 위치·경보 푸시 | 처리량(msg/s)·지연(ms) 실측 기록 |
| 8 | 웹 관제 대시보드 (목업 1) | KPI 카드, 실시간 항적 지도(정상 항로 레이어), 위험도순 경보 목록, 시간대별·유형별 차트 | 스크린샷 + 목업과의 차이 보고 |
| 9 | 상세 분석 화면 (목업 2) | 실제 항적 vs 예측 항적 재생, SOG·재구성 오차 시계열, 선박 정보, SHAP, 요약, 이벤트 타임라인, 조치 버튼 | 스크린샷 + 목업과의 차이 보고 |
| 10 | 모바일 PWA + 푸시 (목업 3) | 경보 목록·필터, 경보 상세, Web Push(VAPID 키 로컬 생성), 조치 버튼(상태 기록) | 고위험 경보 시 푸시 수신 확인, 스크린샷 |
| 11 | 테스트·README·시연 문서 | 통합 테스트, README, `docs/DEMO.md` 시연 시나리오, 결과보고서 목차별 자료 정리 | 처음 받는 사람이 README대로 실행 가능 |

## 데이터 계획
- NOAA MarineCadastre 2023-01-01, 01-02 (CSV, 하루 약 300MB zip) → `data/raw/noaa/`
- 해역을 잘라 Parquet로 저장(`data/processed/`, git 제외), 수 MB 샘플만 `data/sample/`
- 해수부 AIS 동적정보(공공데이터포털)는 사용자가 하루치 1~2개를 `data/raw/mof/`에 받으면 검증

## 사용자가 직접 해야 하는 일
| 시점 | 할 일 |
|---|---|
| Phase 1 | Docker Desktop 실행 (Engine running 확인) |
| Phase 2 전 | **(필수)** 공공데이터포털에서 해수부 AIS 동적정보 하루치 1~2개 다운로드 → `data/raw/mof/` (부산 시연에 필요) |
| Phase 10 | 브라우저 알림 허용 클릭 |

## 위험 요소
- PC가 CPU만 쓰면 딥러닝 학습이 느림 → 해역·기간을 줄이고 모델 크기를 작게 시작
- 합성 이상만으로 평가하므로 실제 성능과 차이가 있을 수 있음 → 결과보고서에 한계로 명시
- 해수부 MMSI 비식별로 선박 연결이 안 될 수 있음 → 그 경우 해수부 데이터는 통계·커버리지 참고용으로만 사용

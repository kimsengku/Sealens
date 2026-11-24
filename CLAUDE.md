# SeaLens — AIS 항적 빅데이터 기반 AI 해상 이상행위 탐지 및 실시간 보안 관제 플랫폼

「2026 스마트해운물류 × ICT 멘토링」 프로젝트. 기획 근거는 `docs/overview.pdf`,
화면 목표는 `docs/mockups/*.png`(관제 대시보드 / 이상 선박 상세 분석 / 모바일 알림 앱)이다.
작업 전 이 두 자료를 기준으로 판단하고, 개요서와 다르게 구현할 때는 이유를 `docs/DECISIONS.md`에 남긴다.
결과보고서 양식은 `docs/result_report_template.pdf` (최종 산출물은 이 목차에 맞춰 정리한다).

## 무엇을 만드는가
과거 AIS 항적으로 정상 항로·운항 패턴을 학습하고, 실시간(재생) AIS 스트림에서 아래 5가지 이상행위를
탐지해 0~100 위험도와 판단 근거를 관제사에게 보여준다.
1. AIS 신호 의도적 소실(Dark Activity) — 수신 커버리지 맵으로 자연 음영과 구분, 재수신 위치 vs 예측 위치 오차
2. 선박 간 해상 접선(환적 의심) — 항만·정박지 밖, 500m 이내, 저속, 일정 시간 이상
3. 정상 항로 이탈 — HDBSCAN 항로 군집(선종별) 대비 편차(NM)
4. 장시간 배회 — 좁은 반경 저속 선회
5. 정적정보 불일치 — 신고 선종과 운항 패턴 불일치

## 기술 스택 (변경 시 DECISIONS.md 기록)
- frontend/: React + TypeScript + Vite, MapLibre GL + deck.gl, Recharts, Tailwind. 다크 관제 테마(목업 색상 준수)
- mobile-pwa/: React PWA, Web Push(service worker) — 네이티브 앱 대신 PWA
- backend/: Python 3.11, FastAPI, WebSocket, SQLAlchemy, Pydantic
- ml/: pandas, scikit-learn(IsolationForest), hdbscan, PyTorch(LSTM/GRU Seq2Seq, Transformer AutoEncoder), shap
- db: PostgreSQL 16 + PostGIS (docker)
- 배포: docker-compose.yml 하나로 db·backend·frontend·mobile-pwa 동시 구동

## 데이터 원칙
- 학습·개발 기본 데이터: NOAA MarineCadastre AIS(미국 연안, 공개). 컬럼: MMSI, BaseDateTime, LAT, LON, SOG, COG, Heading, VesselName, IMO, CallSign, VesselType, Status, Length, Width, Draft, Cargo, TransceiverClass
- 국내 데이터: 해양수산부 선박 AIS 동적정보(공공데이터포털, 2018.9~2023.3, MMSI 비식별). 같은 선박을 이어 붙일 수 있는지 먼저 확인하고 결과를 DECISIONS.md에 기록
- 실시간 AIS 유료 피드는 쓰지 않는다. 과거 데이터를 시간순으로 재생하는 replay 스트리머로 "실시간"을 재현한다
- 실제 이상 라벨이 없으므로 정상 항적에 소실·이탈·접선·배회 패턴을 주입하는 합성 이상 데이터로 학습·평가한다 (목표 F1 ≥ 0.85)
- 화면·보고서에 쓰는 선박명은 가상 ID(C-0217 등)로 마스킹한다
- 원본 데이터 파일은 data/raw/ 에 두고 git에 올리지 않는다(.gitignore). 샘플은 data/sample/ 에 소량만

## 작업 규칙
- 한 단계(Phase)씩 진행하고, 단계마다: 테스트 통과 → README 갱신 → git commit(메시지 한국어 OK)
- 수치(정확도·F1·처리량 등)는 추측하지 말고 스크립트로 측정해 `docs/results/metrics.json`과 `docs/results/RESULTS.md`에 기록
- 개발 중 막힌 문제와 해결 과정은 `docs/TROUBLESHOOTING.md`에 "(문제) / (원인) / (해결)" 형식으로 누적 기록 — 결과보고서 "문제점 및 해결방안"에 그대로 쓴다
- 하드코딩 임계값(거리·시간·속력)은 `backend/app/config/thresholds.yaml`로 분리
- 모르는 데이터 형식은 추측하지 말고 실제 파일을 열어 확인한 뒤 진행

## 자주 쓰는 명령
- 전체 실행: `docker compose up --build`
- 백엔드 테스트: `cd backend && pytest -q`
- 모델 평가: `python -m ml.evaluate --out docs/results/metrics.json`
- 데이터 재생: `python -m backend.app.replay --speed 8`

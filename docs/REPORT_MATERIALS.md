# 결과보고서 작성 자료 (양식 `docs/result_report_template.pdf` 목차 순서)

> 수치는 모두 `docs/results/metrics.json`·`RESULTS.md`의 실측값입니다. 그대로 옮겨 쓰고, **[직접 입력]** 표시는 팀 정보에 맞게 채우세요.
> 그림 경로는 `docs/results/img/` 기준입니다.

---

## 표지
| 항목 | 내용 |
|---|---|
| 프로젝트명(국문) | SeaLens: AIS 항적 빅데이터 기반 AI 해상 이상행위 탐지 및 실시간 보안 관제 플랫폼 |
| 프로젝트명(영문) | SeaLens: AI-based Maritime Anomaly Detection and Real-time Security Monitoring Platform using AIS Trajectory Big Data |
| 작품명 | SeaLens (씨렌즈) — 설명 가능한 해상 감시 비서 |
| 번호·팀명·멘토·팀장·팀원 | [직접 입력] |

## 요약본
| 항목 | 내용 |
|---|---|
| 주제영역 | 기타(AI 기반 해상 보안 관제) — 가장 가까운 항목: 사람-항만-선박 간 통신 교통 관제 |
| 달성성과 | [직접 입력] (개요서 목표: 기술교육·특허출원 — 특허는 '위험도 산출 방법' 출원 준비 대상) |
| 프로젝트 소개 및 제안배경 | AIS 항적 빅데이터로 정상 항로·운항 패턴을 학습해, AIS 신호 의도적 소실·선박 간 접선(환적 의심)·정상 항로 이탈·장시간 배회·정적정보 불일치 5가지 이상행위를 탐지하고 0~100 위험도와 판단 근거를 관제사에게 제시. 신호를 끄는 선박 증가(2017~2019 어선 의도적 소실 의심 55,000건 이상), 대북제재 위반 의심 선박의 장기 AIS 차단, 해상 마약 밀수 대형화(2024 국내 압수량의 52.3%가 해경) 등 관제사가 수천 척을 일일이 볼 수 없는 문제를 AI로 해결 |
| 주요기능 | ① 선종별 정상 항로 자동 학습(HDBSCAN, 항로 138개) ② 이상행위 규칙 5종 ③ AI 이상 탐지(Transformer AE·Isolation Forest·LSTM 항적 예측)와 결합 모델 위험도 0~100 ④ SHAP 판단 근거·한국어 자동 요약 ⑤ 실시간 관제 대시보드·상세 분석 화면 ⑥ 모바일 PWA 푸시 알림·현장 조치 |
| 적용기술 | Python·FastAPI·WebSocket / PostgreSQL 16·PostGIS / pandas·scikit-learn(HDBSCAN·IsolationForest·GradientBoosting)·PyTorch(LSTM Seq2Seq·Transformer AutoEncoder)·SHAP / React·TypeScript·MapLibre·deck.gl / PWA·Web Push(VAPID) / Docker Compose |
| 기대효과 및 활용분야 | 위험도 상위 선박만 우선 확인하는 '선택과 집중'(7일 491건 → 경보 29건), 판단 근거 제시로 오탐 감소·신뢰 확보, 공개 데이터만으로 구축 가능한 탐지 파이프라인. 해양경찰청·VTS, 관세청·항만공사, 해운사·보험사 컴플라이언스 |

## 작품 구성도
- 그림: `docs/ARCHITECTURE.md`의 mermaid 구성도(README "구조"와 같음)를 이미지로 캡처해 넣기
  - (mermaid.live 에 붙여넣으면 PNG로 내려받을 수 있음)
- 흐름 요약: NOAA AIS → 정제·가명 처리 → 정상 항로·커버리지·정박지 학습 → 합성 이상으로 AI 모델 학습·평가 → 과거 AIS ×8 재생 → 규칙 5종 → 결합 모델 위험도·SHAP·요약 → PostGIS·WebSocket·Web Push → 관제 웹·모바일 PWA

---

## Ⅰ. 프로젝트 개요
### 가. 작품 소개
1) AIS 항적 기반 해상 이상행위 탐지·관제 플랫폼
 - 과거 AIS 항적으로 선종별 정상 항로(차선)와 수신 품질 지도를 학습
 - 실시간(재생) AIS에서 이상행위 5종 탐지 → 0~100 위험도·판단 근거·자동 요약
 - 관제 웹(대시보드·상세 분석·이력·통계·설정) + 현장용 모바일 알림 앱(PWA)
2) 설명 가능한 AI
 - 위험도에 기여한 요인을 SHAP으로 제시, "의도적 신호 차단 가능성이 높습니다" 등 한국어 요약 자동 생성
 - 그림: `phase8_dashboard.png`, `phase9_detail_dark.png`

### 나. 개발 배경 및 필요성
1) 신호를 끄는 선박과 해상 범죄 증가 (개요서 1.2 인용)
2) 관제사 1인이 수천 척 AIS를 대조하는 것은 불가능 → 자연 음영과 의도적 차단을 구분하려면 수신 품질·속력 변화·주변 선박 등 여러 변수를 함께 봐야 함
3) 실시간 유료 AIS 없이 공개 데이터만으로 검증 가능한 탐지 파이프라인 필요

### 다. 특징·장점 / 기술 현황·차별성
1) 국내·외 기술 현황 [직접 보완 권장: 상용 해상 감시 서비스 사례 조사]
 - 기존 규칙 기반 경보는 임계값을 넘으면 모두 경보 → 오탐 다수, 판단 근거 제공 부족
2) 차별성
 - **규칙 + AI 결합**: 규칙만 F1 0.623 → 결합 모델 F1 0.882 (같은 시험 데이터)
 - **오탐 감소 실측**: 규칙상 항로 이탈 184건 → AI 결합 위험도로 경보 2건
 - **수신 커버리지 맵**으로 '수신 양호 해역의 소실'만 의도적 소실 의심으로 가중
 - **판단 근거·요약** 제공, **가명 처리**(MMSI·선박명 비공개), **공개 데이터·오픈소스만으로 구축**

---

## Ⅱ. 프로젝트 수행결과
### 가. 개발환경
| 구분 | 항목 | 적용내역 |
|---|---|---|
| S/W | OS | Windows 11 Pro, Docker(Linux 컨테이너) |
| | 개발환경(IDE) | Visual Studio Code, Claude Code |
| | 개발도구 | Docker Desktop 29.0.1·Compose 2.40, Git 2.50, Node.js 22.17, Playwright(화면 검증) |
| | 개발언어 | Python 3.13(학습)·3.12(서버), TypeScript, SQL |
| H/W | 디바이스 | 개발 PC (NVIDIA RTX 4060 Laptop GPU 8GB, RAM 31GB) — 별도 하드웨어 제작 없음 |
| | 센서 | 선박 AIS 송수신 데이터(NOAA MarineCadastre 공개 데이터) |
| | 통신 | REST API, WebSocket(실시간 위치·경보), Web Push(VAPID) |

### 나. 환경장비(기자재) 활용
| 번호 | 품명 | 주요기능 |
|---|---|---|
| 1 | GPU 노트북 (RTX 4060) | LSTM·Transformer AE 학습 (평가 1회 약 3분) |
| 2 | NOAA AIS 공개 데이터 (7일, 약 2.1GB) | 학습·평가·재생 데이터 |
| 3 | 오픈소스 지도 데이터 (Natural Earth) | 오프라인 해안선 |

### 다. 주요 기능 목록 (S/W)
| 기능 | 설명 | 비고 |
|---|---|---|
| AIS 데이터 파이프라인 | 원본 5,577만 행 → 해역 정제 221만 행, 항해 분할, 가명 처리 | `ml/data/ingest.py` |
| 정상 항로·커버리지 학습 | HDBSCAN 항로 138개, 수신 품질 격자 1,335칸 | `ml/routes.py`, `ml/coverage.py` |
| 이상행위 규칙 5종 | 소실·접선·이탈·배회·정적정보 불일치 | `backend/app/rules/` |
| AI 이상 탐지·결합 위험도 | LSTM·Transformer AE·IF + Gradient Boosting, F1 0.882 | `ml/evaluate.py`, `backend/app/scoring/` |
| 판단 근거·자동 요약 | SHAP 상위 5개, 한국어 요약문 | `scoring/summary.py` |
| 실시간 재생·WebSocket | ×8 재생, 10분 주기 탐지, 왕복 2.1ms | `backend/app/live/` |
| 관제 웹 | 대시보드·상세 분석·이력·통계·설정 | `frontend/` |
| 모바일 PWA·푸시 | 경보 목록·상세·현장 조치, Web Push | `mobile-pwa/`, `backend/app/push.py` |

### 1) S/W 기능 상세 (작품 사진 = 스크린샷)
| 기능 | 설명 | 사진 |
|---|---|---|
| 관제 대시보드 | KPI·실시간 항적 지도·위험도순 경보·시간대별/유형별 차트 | `phase8_dashboard.png` |
| 상세 분석 | 항적 재생(실제 vs AI 예측), 시계열, SHAP, 요약, 타임라인, 조치 | `phase9_detail_dark.png` |
| 정상 항로 학습 | 선종별 방향 차선 138개 | `phase3_routes.png` |
| 수신 커버리지 맵 | 양호 571·불량 3·보류 761칸 | `phase3_coverage.png` |
| 규칙 탐지 사례 | 유형별 최고 점수 사례 | `phase4_examples.png` |
| 모바일 알림 | 알림 배너·경보 목록 / 상세·현장 조치 | `phase10_mobile_list.png`, `phase10_mobile_detail.png` |
| 이력·통계·설정 | 경보 검색, 실측 성능, 재생 제어 | `web_history.png`, `web_stats.png`, `web_settings.png` |

- S/W 목표 대비 결과
  - 목표 F1 ≥ 0.85 → **0.882 달성** (Precision 0.874, Recall 0.889, AP 0.946, 시드 3개 0.865~0.890)
  - 유형별 재현율: 신호 소실 96.3%, 접선 95.8%, 항로 이탈 84.4%, 배회 83.9%
  - LSTM 항적 예측: 21분 ADE 0.426NM(등속 0.456), 48분 FDE 2.658NM(등속 2.969)
  - 실시간: 7,498 msg/s 처리(×8에 필요 28.8), 탐지 0.76초/회, 경보 66ms/건, 이론 최대 ×468
  - 목업 대비: 부산 해역 대신 LA/롱비치(데이터 확보 문제), 아군 함정 거리는 기지 기준 — 화면별 차이는 `RESULTS.md` Phase 8~10 표

### 2) H/W 개발 기능 상세
- 해당 없음 (공개 AIS 데이터 기반 S/W 프로젝트)

### 라. 프로그램 작동 동영상
- [직접 입력] `docs/DEMO.md` 시나리오대로 화면 녹화(Windows `Win+Alt+R` 또는 OBS) → 유튜브(일부 공개) 업로드 후 링크 기입

### 마. 결과물 상세 이미지 (3장 권장)
1. `phase8_dashboard.png` (관제 대시보드)  2. `phase9_detail_dark.png` (상세 분석)  3. `phase10_mobile_detail.png` (모바일)

### 바. 달성 성과
- [직접 입력] 특허출원(개요서 목표: "공개 AIS 기반 탐지 파이프라인과 위험도 산출 방법") 등. 증빙 별첨

---

## Ⅲ. 프로젝트 수행방법
### 가. 업무분장
- [직접 입력] 멘토/팀장/팀원별 담당 (예: 데이터·AI 모델 / 백엔드·실시간 / 관제 웹 / 모바일·문서)

### 나. 수행일정 (계획 대비 진행 — 실제 일정에 맞게 수정)
| 구분 | 추진내용 | 산출물 |
|---|---|---|
| 계획 | 개요서·목업 기반 전체 계획 | `docs/PLAN.md`, `ARCHITECTURE.md` |
| 분석 | AIS 데이터 확보·정제, 해역 결정 | Phase 2 (`RESULTS.md`) |
| 설계 | 정상 항로·커버리지, 규칙 5종 설계 | Phase 3~4 |
| 개발 | AI 모델·위험도·실시간 재생 / 관제 웹 / 모바일 PWA | Phase 5~10 |
| 테스트 | 단위·통합 테스트, 전체 점검 32항목, 화면 크기별 확인 | `scripts/verify.py`, Phase 11 |
| 종료 | README·시연·보고서 자료 | `README.md`, `DEMO.md`, 이 문서 |

### 다. 수행(협업) 방안
- 단계(Phase)별 계획 → 테스트 통과 → README 갱신 → git 커밋(18개 이상), 결정은 `DECISIONS.md`, 문제는 `TROUBLESHOOTING.md`에 누적
- 수치는 추측하지 않고 스크립트로 측정해 `metrics.json`에 자동 기록 (측정 시각 포함)

### 라. 문제점 및 해결방안 (`TROUBLESHOOTING.md` 22건 중 요약)
**프로젝트 관리 측면**
- 데이터 확보: 학교 네트워크에서 공공데이터포털 접속 불가 → NOAA 공개 데이터로 파이프라인을 먼저 완성하고 해수부 데이터 검증은 분리(#2)
- 평가 신뢰성: 첫 F1 0.844는 검증 표본(주입 60건)이 작아 임계값이 흔들림 → 검증 날짜 주입을 3회로 늘리고(시험 데이터로는 조정하지 않음) 시드 3개로 재현성 확인, 변경 이력을 그대로 기록(#9, `RESULTS.md`)
- 사용자 피드백 반영: 노트북·좁은 화면에서 패널 잘림, 2023년 날짜 혼동 → 반응형 레이아웃, '데이터 시각/현재 시각' 분리 표시(#21·#22, DECISIONS)

**작품 개발 측면**
- 정상 항로 품질: 1척짜리 항적이 항로로 학습(다음 날 포함률 32.4%) → 3척 이상 조건·유조선/화물선 통합·데이터 7일 확대로 40.2%(#4·#5)
- 오탐 과다: 규칙 항로 이탈 306건 → 기준 강화로 184건 → AI 결합 위험도로 경보 2건(#6, Phase 6)
- AI 성능: 비지도 모델 단독 F1 0.39~0.45 → 합성 이상 지도학습 결합 모델 0.882(#9)
- LSTM: 등속보다 나쁨(0.574 vs 0.469) → 3분 격자·짧은 공백 보간·AIS 보고 침로·Huber 손실로 개선(0.426 vs 0.456), 실제 소실 구간에서는 등속이 더 정확해 판정은 등속 유지(#8·#11)
- 실시간 지연 측정: 컨테이너·PC 시계 차이로 1.8초·음수 측정 → ping 왕복 방식으로 2.1ms(#14)
- 지도 표시: 해안선 미표시·지도 축소·레이어 미표시 → 원인별 해결(#15·#16·#20)

---

## Ⅳ. 기대효과 및 활용분야
### 가. 활용분야
- 해양경찰청·해상교통관제센터(VTS): 불법 환적·밀입국·불법조업 의심 선박 조기 탐지, 출동 우선순위
- 관세청·항만공사: 입항 예정 선박의 소실·접선 이력으로 우범 선박 사전 선별
- 해운사·선박보험사·금융기관: 거래·용선 대상 선박의 이상 운항 이력 조회(제재 위반 컴플라이언스)

### 나. 기대효과
- 선택과 집중: 7일 이벤트 491건 중 경보 29건(5.9%)만 우선 확인 → 한정된 경비함정·인력 집중 배치
- 오탐 감소와 신뢰: 규칙만으로 과다하던 항로 이탈 경보를 AI가 걸러냄, SHAP·요약으로 판단 근거 제시
- 현장 대응: 고위험 경보 즉시 모바일 푸시, 기지 거리·도착 예상·현장 조치 기록

### 다. 기대가치
- 공개 AIS·오픈소스만으로 구축 → 상용 해상 감시 서비스 대비 낮은 도입 비용 [시장 비교는 직접 보완]
- 같은 파이프라인을 해역 설정만 바꿔 국내(부산·대한해협) 해역에 적용 가능
- 교육용 실습 과정(데이터 → 규칙 → AI → 관제 화면)으로 재사용

---

## Ⅴ. 참고자료
- NOAA Office for Coastal Management, MarineCadastre.gov AIS Data (2023) — https://hub.marinecadastre.gov/pages/vesseltraffic
- 해양수산부, 선박 AIS 동적정보 (공공데이터포털) — https://www.data.go.kr/data/15129186/fileData.do
- Natural Earth, 1:10m Land (world-atlas) — https://www.naturalearthdata.com
- Campello et al., HDBSCAN (2013) / scikit-learn 1.6 `HDBSCAN`, `IsolationForest`, `HistGradientBoostingClassifier`
- Lundberg & Lee, SHAP (2017) / Vaswani et al., Transformer (2017) / Hochreiter & Schmidhuber, LSTM (1997)
- 개요서 1.2의 통계·사례 출처 [직접 보완: 원문 기사·보고서 링크]

## 붙임 (산출물)
1. 소스코드 (git 저장소 전체, 커밋 이력 `git log --oneline`)
2. 실측 결과 `docs/results/RESULTS.md`, `metrics.json`, 이미지 `docs/results/img/`
3. 설계·결정·문제 해결 기록 `docs/PLAN.md`, `ARCHITECTURE.md`, `DECISIONS.md`, `TROUBLESHOOTING.md`
4. 실행·시연 문서 `README.md`, `docs/DEMO.md`, 전체 점검 `scripts/verify.py`
5. 시연 동영상 링크 [직접 입력]

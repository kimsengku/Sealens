# SeaLens

AIS 항적 빅데이터 기반 AI 해상 이상행위 탐지 및 실시간 보안 관제 플랫폼
(「2026 스마트해운물류 × ICT 멘토링」)

## 진행 상태
- [x] Phase 0: 전체 계획 — `docs/PLAN.md`, `docs/ARCHITECTURE.md`
- [x] Phase 1: 뼈대 + Docker
- [ ] Phase 2: AIS 데이터 파이프라인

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

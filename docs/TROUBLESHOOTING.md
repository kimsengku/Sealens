# 문제 해결 기록

결과보고서 "문제점 및 해결방안"에 그대로 사용한다. 형식:

### N. 제목
- (문제)
- (원인)
- (해결)

### 1. Docker 엔진이 켜지지 않음 (Phase 1)
- (문제) `docker info` 실행 시 `//./pipe/dockerDesktopLinuxEngine` 연결 실패. 프로그램에서 Docker Desktop을 실행해도 3분 넘게 엔진이 올라오지 않고 프로세스도 남지 않음
- (원인) WSL 배포판 `docker-desktop`이 Stopped 상태였고, 명령으로 실행한 Docker Desktop이 엔진을 띄우지 못하고 종료됨. 첫 실행 화면에서 사용자 입력이 필요했던 것으로 추정
- (해결) 사용자가 Docker Desktop 창을 직접 열어 Engine running 상태로 만든 뒤 `docker compose up --build` 정상 실행. 이후 작업 전에는 `docker info`로 엔진 상태부터 확인한다

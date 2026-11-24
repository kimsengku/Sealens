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

### 2. 공공데이터포털 접속 불가 (Phase 2)
- (문제) data.go.kr이 열리지 않아 해수부 AIS 데이터를 받을 수 없음
- (원인) 학교 와이파이에서 해당 사이트 접속이 차단된 것으로 보임 (NOAA 등 다른 사이트는 정상)
- (해결) NOAA 데이터로 파이프라인을 먼저 완성하고, 해수부 데이터 검증은 다른 네트워크에서 파일을 받은 뒤 진행하도록 분리

### 3. Windows 콘솔에서 한글 출력 깨짐 (Phase 2)
- (문제) `python -m ml.data.ingest` 진행 메시지의 한글이 깨져 보임
- (원인) Windows 콘솔 기본 인코딩이 cp949라 UTF-8 출력과 맞지 않음
- (해결) 스크립트 시작 시 `sys.stdout.reconfigure(encoding="utf-8")` 적용

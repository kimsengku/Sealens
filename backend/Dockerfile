# 빌드 컨텍스트: 저장소 루트 (docker-compose.yml 참고).
# 실시간 재생 중 위험도 계산을 위해 ml/ 의 모델 코드·학습 결과와 PyTorch(CPU)를 함께 넣는다.
FROM python:3.12-slim
WORKDIR /srv
RUN pip install --no-cache-dir torch==2.6.0 --index-url https://download.pytorch.org/whl/cpu
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY ml ml
COPY backend backend
ENV PYTHONPATH=/srv SEALENS_ROOT=/srv SEALENS_DATA=/srv/data/processed
WORKDIR /srv/backend
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

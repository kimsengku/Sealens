# 빌드 컨텍스트: 저장소 루트 (docker-compose.yml 참고). ml/ 의 항로·커버리지 모델 코드와 산출물을 함께 넣는다.
FROM python:3.11-slim
WORKDIR /srv
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt
COPY ml/__init__.py ml/geo.py ml/routes.py ml/coverage.py ml/anchorage.py ml/config.yaml ml/
COPY ml/artifacts ml/artifacts
COPY backend backend
ENV PYTHONPATH=/srv
WORKDIR /srv/backend
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]

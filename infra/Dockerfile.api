FROM python:3.12.12-slim-bookworm
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOME=/tmp OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 MLFLOW_DISABLE_TELEMETRY=true MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR=false MLFLOW_HTTP_REQUEST_TIMEOUT=4 MLFLOW_HTTP_REQUEST_MAX_RETRIES=0
COPY requirements-core.txt requirements-api.txt ./
RUN python -m pip install --no-cache-dir pip==26.3 \
    && python -m pip install --no-cache-dir -r requirements-api.txt && pip check
COPY src/ ./src/
COPY api/ ./api/
COPY infra/preflight_experimental.py infra/tracking_experimental.py infra/exchange.py ./infra/
COPY config/contrato_v1.json ./config/
COPY ingesta/snowflake_io.py ingesta/predicciones41.py ./ingesta/
COPY tests/fixtures/fase_4_1/serving.json tests/fixtures/fase_4_1/regla.skops ./modelos/
ENV PSET4_MODELOS_DIR=/app/modelos
USER 185:185
EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000", "--limit-concurrency", "24"]

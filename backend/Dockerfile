FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/backend PRED_EPI_REGISTRY_PATH=/app/registry/tools.yaml
WORKDIR /app
COPY backend /app/backend
COPY registry /app/registry
RUN pip install --no-cache-dir -r /app/backend/requirements.lock && pip install --no-cache-dir --no-deps /app/backend && groupadd --gid 10001 pred && useradd --uid 10001 --gid 10001 --no-create-home pred && mkdir -p /data/pred-epi && chown pred:pred /data/pred-epi
USER 10001:10001
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

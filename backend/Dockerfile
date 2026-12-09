FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/backend PRED_EPI_REGISTRY_PATH=/app/registry/tools.yaml
WORKDIR /app

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends dssp libgomp1 \
    && rm -rf /var/lib/apt/lists/*

RUN python -m pip install --no-cache-dir --only-binary=:all: \
      --index-url https://download.pytorch.org/whl/cpu \
      torch==2.10.0+cpu

COPY backend/requirements.lock /app/backend/requirements.lock
COPY workers/dependencies/requirements.txt /tmp/scientific-requirements.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: \
      -r /app/backend/requirements.lock -r /tmp/scientific-requirements.txt

COPY backend /app/backend
COPY registry/tools.yaml /app/registry/tools.yaml
RUN python -m pip install --no-cache-dir --no-deps /app/backend \
    && python -m pip check \
    && groupadd --gid 10001 pred \
    && useradd --uid 10001 --gid 10001 --no-create-home pred \
    && mkdir -p /data/pred-epi \
    && chown pred:pred /data/pred-epi

USER 10001:10001
RUN mkdssp --version \
    && python -c "import Bio, biotite, joblib, numpy, pandas, pygam, sklearn, torch, torch_geometric, xgboost; assert torch.version.cuda is None"
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]

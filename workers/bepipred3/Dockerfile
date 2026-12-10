# Bootstrap build only; model tensors remain in a read-only private mount.
ARG BASE_IMAGE
FROM ${BASE_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 OMP_NUM_THREADS=2
WORKDIR /app
COPY vendor/bepipred3/wheels /wheelhouse
RUN pip install --no-index --require-hashes --find-links=/wheelhouse -r /wheelhouse/requirements.lock && rm -rf /wheelhouse
COPY vendor/bepipred3/contract-wheels /contract-wheels
RUN pip install --no-index --require-hashes --find-links=/contract-wheels -r /contract-wheels/requirements.lock && rm -rf /contract-wheels
COPY vendor/bepipred3/98bedf2471e04766c981585180c20da7961c6804 /opt/predictor
COPY workers /app/workers
COPY backend/app/schemas.py backend/app/registry.py /app/backend/app/
COPY registry/tools.yaml /app/registry/tools.yaml
USER 10001:10001
ENTRYPOINT ["python", "-m", "workers.runner"]

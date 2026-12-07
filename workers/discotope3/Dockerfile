# Qualification-only image. No checkpoint bundled or readiness implied.
# Build from repository root with --secret id=enterprise_ca,src=vendor/trusted-roots.pem.
FROM python:3.11-slim
ARG SOURCE_REVISION=35d9f2e55f97eaba2a7acefbc394db58fb9670bc
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    OMP_NUM_THREADS=2 MKL_NUM_THREADS=2 TORCH_HOME=/models/torch \
    PYTHONPATH=/opt/discotope HOME=/tmp
COPY vendor/discotope3/${SOURCE_REVISION}/ /opt/discotope/
# CPU XGBoost distribution avoids the unnecessary 336 MB NCCL CUDA dependency.
# These pins satisfy the source's import APIs; actual runtime qualification is pending.
RUN --mount=type=secret,id=enterprise_ca,target=/run/enterprise-ca.pem,required=true \
    PIP_CERT=/run/enterprise-ca.pem python -m pip install --no-cache-dir \
      --index-url https://download.pytorch.org/whl/cpu torch==2.10.0+cpu && \
    PIP_CERT=/run/enterprise-ca.pem python -m pip install --no-cache-dir \
      torch_geometric==2.7.0 biopython==1.86 biotite==1.6.0 xgboost-cpu==3.1.2 \
      pygam==0.12.0 numpy==2.4.3 pandas==3.0.1 joblib==1.5.3 scikit-learn==1.7.2
WORKDIR /opt/discotope
USER 10001:10001
# Caller must supply inspected fixed flags, a normalized single-chain input,
# read-only acquired model mount and isolated writable attempt directory.
# Run with --network none; never permit the upstream loader to fetch at runtime.
ENTRYPOINT ["python", "/opt/discotope/discotope3/main.py"]

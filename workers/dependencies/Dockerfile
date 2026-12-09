FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34

ENV PYTHONDONTWRITEBYTECODE=1

RUN apt-get update \
    && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends dssp libgomp1 \
    && rm -rf /var/lib/apt/lists/*

RUN python -m pip install --no-cache-dir --only-binary=:all: \
      --index-url https://download.pytorch.org/whl/cpu \
      torch==2.10.0+cpu

COPY requirements.txt /tmp/scientific-requirements.txt
RUN python -m pip install --no-cache-dir --only-binary=:all: \
      biopython==1.86 \
      numpy==2.4.3 \
      -r /tmp/scientific-requirements.txt \
    && python -m pip check

USER 10001:10001
RUN mkdssp --version \
    && python -c "import Bio, biotite, joblib, numpy, pandas, pygam, sklearn, torch, torch_geometric, xgboost; assert torch.version.cuda is None"

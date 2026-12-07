# Qualification scaffold only: not built, not registry-ready.
# Official README names this image; registry manifest/config inspected 2026-12-07.
# Do not build until inherited model/dependency rights are cleared.
FROM flomock/epidope@sha256:e16bf5aa36c69387e7f7718166852952508eea02f4461674e52666fe71457fb8
ENV PYTHONDONTWRITEBYTECODE=1 HOME=/tmp OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1
COPY workers/epidope/adapter.py workers/epidope/invoke.py /opt/epidope-adapter/
# Fail closed if the historical image differs from the inspected source/assets.
RUN python -c "import sys; sys.path.insert(0, '/opt/epidope-adapter'); from invoke import verify_runtime; verify_runtime()"
USER 10001:10001
WORKDIR /attempt
ENTRYPOINT ["python", "/opt/epidope-adapter/invoke.py"]

# Architecture and trust boundaries

Browser -> loopback-only Node static/reverse proxy -> authenticated FastAPI -> PostgreSQL and Redis. Alembic runs as a one-shot dependency before the API. The orchestrator publishes the PostgreSQL outbox and periodically reconciles durable task/attempt leases. API routes enforce bearer identity and object ownership; no token is persisted in browser storage or included in download URLs.

All base services run as explicit non-root users with read-only roots, dropped Linux capabilities, no-new-privileges, PID/CPU/memory limits and bounded temporary filesystems. Only the proxy publishes a port (`127.0.0.1:8080`). PostgreSQL and Redis have no host port. Backend services use an `internal: true` network; the frontend alone also joins an edge network because Docker Desktop did not publish its host port when attached only to the internal network. The frontend can therefore access external networks; do not claim blanket no-egress. Its proxy target is fixed to the local API. There is no Docker socket mount. Runtime registry is read-only. These are platform controls, not evidence that an unintegrated predictor is isolated.

The UI reads `/api/v1/tools`; actual server preview IDs drive `/uploads` and `/jobs`. It never computes prediction scores or reconstructs consensus. Paginated rows are joined to the API's authoritative full evidence view by offset. Exact and shared coverage remain separate. Downloads use authenticated fetch and short-lived object URLs rather than token-bearing links or executable raw HTML.

## Current worker boundary limitation

The fixed standalone worker runner expects its own request contract and an empty isolated `/attempt` mount. The backend creates an attempt manifest with a different schema, and publishes `pred_epi.execute` to method queues. A durable Celery consumer/adapter bridge with filesystem enforcement is not yet qualified. The base Compose therefore does not start dummy worker services. `scripts/deploy.py` refuses startup if a method is enabled without that bridge. GPU/legacy overlays record disabled policies only.

Do not solve this by giving upstream predictor code the shared jobs volume or Docker socket. A future trusted launcher must restrict each process to its assigned input/output mount, supply only approved models read-only, enforce no-network inference, translate the two verified contracts explicitly, propagate cancellation, and commit only schema/coordinate-validated outputs. Directory naming alone is not isolation. GPU services must be profile-gated with one heavy task per device.

## Data and operations

Original uploads are immutable and hash-identified. Database state contains identities, configuration snapshots, outcomes and artifact references; job storage contains input/output bytes. The API and orchestrator are trusted and currently share the complete jobs volume. Predictor code must not inherit this scope.

Local credentials are generated once into ignored `.env`; Compose environment injection means Docker administrators can inspect them and are trusted. Do not publish expanded `docker compose config` output. Registry source/license/model and offline-smoke gates are independent of API health. No production demonstration predictions are supplied.

Required remaining deployment qualification includes actual native Linux startup, queue consumer isolation, successful offline predictor inference, total-output storage quotas, configurable retention, backup/restore rehearsal, external-egress tests, crash/restart recovery and full real-inference browser E2E. Read the current acceptance report rather than treating the presence of Compose files as completion of these gates.

# Retention and committed deletion

The orchestrator invokes `app.jobs.cleanup.run_cleanup` at startup and at most
once per minute thereafter. Dispatch/reconciliation and cleanup have separate
transactions; a cleanup failure is logged by exception type and does not stop
task dispatch. Apply all Alembic migrations before starting it.

Retention defaults to 30 days. Set `PRED_EPI_RETENTION_DAYS=0` in the orchestrator
environment to disable automatic expiration. A negative or invalid value fails
the cleanup cycle rather than deleting data. Explicit authorized deletion is
still available with automatic retention disabled.

Deletion first commits a database tombstone and removes database references.
Only a subsequent transaction removes files; failures remain retryable. Pending
upload bytes continue to count toward quota until removal succeeds. An upload
shared by other jobs is retained. Old unused uploads can expire separately.
There is no broad filesystem orphan scan.

Filesystem removal uses POSIX fd-anchored paths, rejects symlinks and unknown
object kinds, and refuses platforms lacking race-resistant removal support.
Windows is not a supported native cleanup runtime; use the Linux containers.

## Unconfirmed process termination

A terminal database state alone does not prove a predictor stopped. Any started
attempt without trusted process-stop evidence prevents job deletion and automatic
retention. The current production predictor sandbox is unqualified; do not work
around this protection by fabricating timestamps or treating an expired lease as
proof of termination. This can retain files longer than the configured period.

Run an explicit cycle inside the configured backend container with
`python -m app.jobs.cleanup`. Inspect retained cleanup records and process state
before administrative remediation. Tests cover rollback safety, retry, quotas,
shared uploads, retention opt-out and unsafe active attempts; see
`tests/integration/test_cleanup.py` for required disposable database settings.

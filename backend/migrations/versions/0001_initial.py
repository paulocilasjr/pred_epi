"""Initial durable upload/job/task/outbox tables."""
from alembic import op
import sqlalchemy as sa

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("owners", sa.Column("id", sa.String(200), primary_key=True))
    op.create_table("uploads", sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(200), sa.ForeignKey("owners.id"), nullable=False),
        sa.Column("filename", sa.String(1000), nullable=False), sa.Column("input_type", sa.String(16), nullable=False),
        sa.Column("sha256", sa.String(64), nullable=False), sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("targets", sa.JSON(), nullable=False), sa.Column("warnings", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_uploads_owner_id", "uploads", ["owner_id"])
    op.create_table("jobs", sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(200), sa.ForeignKey("owners.id"), nullable=False),
        sa.Column("upload_id", sa.String(36), sa.ForeignKey("uploads.id"), nullable=False),
        sa.Column("status", sa.String(32), nullable=False), sa.Column("structure_origin", sa.String(16), nullable=False),
        sa.Column("target_ids", sa.JSON(), nullable=False), sa.Column("registry_snapshot", sa.JSON(), nullable=False),
        sa.Column("registry_hash", sa.String(64), nullable=False), sa.Column("cancel_requested", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_jobs_owner_id", "jobs", ["owner_id"])
    op.create_index("ix_jobs_status", "jobs", ["status"])
    op.create_table("tasks", sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("job_id", sa.String(36), sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("method_id", sa.String(100), nullable=False), sa.Column("target_id", sa.String(200), nullable=False),
        sa.Column("status", sa.String(32), nullable=False), sa.Column("parameters", sa.JSON(), nullable=False),
        sa.Column("configuration_hash", sa.String(64), nullable=False), sa.Column("current_attempt_id", sa.String(36)),
        sa.Column("attempt_count", sa.Integer(), nullable=False), sa.Column("failure_reason", sa.Text()), sa.Column("result", sa.JSON()),
        sa.UniqueConstraint("job_id", "method_id", "target_id"))
    op.create_index("ix_tasks_job_id", "tasks", ["job_id"])
    op.create_index("ix_tasks_status", "tasks", ["status"])
    op.create_table("attempts", sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("task_id", sa.String(36), sa.ForeignKey("tasks.id", ondelete="CASCADE"), nullable=False),
        sa.Column("token", sa.String(64), nullable=False), sa.Column("status", sa.String(32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True)), sa.Column("heartbeat_at", sa.DateTime(timezone=True)),
        sa.Column("lease_until", sa.DateTime(timezone=True)), sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_index("ix_attempts_task_id", "attempts", ["task_id"])
    op.create_index("ix_attempts_status", "attempts", ["status"])
    op.create_index("ix_attempts_lease_until", "attempts", ["lease_until"])
    op.create_table("dispatch_outbox", sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("attempt_id", sa.String(36), sa.ForeignKey("attempts.id", ondelete="CASCADE"), nullable=False, unique=True),
        sa.Column("method_id", sa.String(100), nullable=False), sa.Column("delivered_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))


def downgrade():
    for table in ("dispatch_outbox", "attempts", "tasks", "jobs", "uploads", "owners"):
        op.drop_table(table)

"""Durable filesystem deletion outbox with pending quota accounting."""
from alembic import op
import sqlalchemy as sa

revision = "0002_gc"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("garbage_collection",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("owner_id", sa.String(200), sa.ForeignKey("owners.id"), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("object_id", sa.String(36), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(200)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("kind", "object_id"))
    op.create_index("ix_garbage_collection_owner_id", "garbage_collection", ["owner_id"])


def downgrade():
    op.drop_table("garbage_collection")

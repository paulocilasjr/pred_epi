"""Process-stop proof so cleanup can reclaim started attempts safely."""
from alembic import op
import sqlalchemy as sa

revision = "0003_stop_proof"
down_revision = "0002_gc"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("attempts", sa.Column("process_stopped_at", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_column("attempts", "process_stopped_at")

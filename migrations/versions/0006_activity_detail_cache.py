"""Cache curated activity detail separately from the synced summary.

Revision ID: 0006
Revises: 0005
"""

from alembic import op
import sqlalchemy as sa


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("activities", sa.Column("detail_json", sa.JSON(), nullable=True))
    op.add_column("activities", sa.Column("detail_loaded_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("activities", "detail_loaded_at")
    op.drop_column("activities", "detail_json")

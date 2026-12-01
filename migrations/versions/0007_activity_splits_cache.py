"""Cache curated activity splits separately from detail.

Revision ID: 0007
Revises: 0006
"""

from alembic import op
import sqlalchemy as sa


revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("activities", sa.Column("splits_json", sa.JSON(), nullable=True))
    op.add_column("activities", sa.Column("splits_loaded_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("activities", "splits_loaded_at")
    op.drop_column("activities", "splits_json")

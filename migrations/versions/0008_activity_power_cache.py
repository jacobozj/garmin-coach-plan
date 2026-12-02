"""Cache only curated power samples, never the original FIT response.

Revision ID: 0008
Revises: 0007
"""

from alembic import op
import sqlalchemy as sa


revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("activities", sa.Column("power_json", sa.JSON(), nullable=True))
    op.add_column("activities", sa.Column("power_loaded_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("activities", "power_loaded_at")
    op.drop_column("activities", "power_json")

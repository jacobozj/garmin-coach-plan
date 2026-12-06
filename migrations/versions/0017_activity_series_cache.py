"""Add curated FIT sensor series cache.

Revision ID: 0017
Revises: 0016
"""
from alembic import op
import sqlalchemy as sa


revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("activities", sa.Column("series_json", sa.JSON(), nullable=True))
    op.add_column("activities", sa.Column("series_loaded_at", sa.DateTime(timezone=True), nullable=True))


def downgrade():
    op.drop_column("activities", "series_loaded_at")
    op.drop_column("activities", "series_json")

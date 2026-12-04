"""Persist immutable report snapshots.

Revision ID: 0015
Revises: 0014
"""
from alembic import op
import sqlalchemy as sa

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "report_snapshots",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("account_id", sa.String(length=64), nullable=False),
        sa.Column("period_type", sa.String(length=16), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("timezone", sa.String(length=64), nullable=False),
        sa.Column("schema_version", sa.Integer(), nullable=False),
        sa.Column("calculation_version", sa.String(length=32), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_watermarks", sa.JSON(), nullable=False),
        sa.Column("content_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_report_snapshots_account_id", "report_snapshots", ["account_id"])


def downgrade():
    op.drop_index("ix_report_snapshots_account_id", table_name="report_snapshots")
    op.drop_table("report_snapshots")

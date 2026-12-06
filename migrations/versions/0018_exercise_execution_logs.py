"""Store manually completed strength and mobility sessions separately.

Revision ID: 0018
Revises: 0017
"""
from alembic import op
import sqlalchemy as sa


revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "exercise_execution_logs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("account_id", sa.String(length=64), nullable=False, index=True),
        sa.Column("local_date", sa.Date(), nullable=False, index=True),
        sa.Column("sport", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("exercises_json", sa.JSON(), nullable=False),
        sa.Column("planned_session_id", sa.String(length=36), sa.ForeignKey("planned_sessions.id", ondelete="SET NULL"), nullable=True, index=True),
        sa.Column("activity_external_id", sa.String(length=128), nullable=True, index=True),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("exercise_execution_logs")

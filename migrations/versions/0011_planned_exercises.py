"""Add local exercises to planned strength and mobility sessions.

Revision ID: 0011
Revises: 0010
"""
from alembic import op
import sqlalchemy as sa

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "planned_exercises",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("account_id", sa.String(64), nullable=False),
        sa.Column("session_id", sa.String(36), sa.ForeignKey("planned_sessions.id"), nullable=False),
        sa.Column("ordinal", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("body_region", sa.String(80)),
        sa.Column("instructions", sa.Text()),
        sa.Column("sets", sa.Integer()),
        sa.Column("repetitions", sa.Integer()),
        sa.Column("load_kg", sa.Float()),
        sa.Column("duration_seconds", sa.Integer()),
        sa.Column("rest_seconds", sa.Integer()),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_planned_exercises_account_id", "planned_exercises", ["account_id"])
    op.create_index("ix_planned_exercises_session_id", "planned_exercises", ["session_id"])


def downgrade():
    op.drop_index("ix_planned_exercises_session_id", table_name="planned_exercises")
    op.drop_index("ix_planned_exercises_account_id", table_name="planned_exercises")
    op.drop_table("planned_exercises")

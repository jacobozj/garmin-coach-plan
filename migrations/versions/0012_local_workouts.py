"""Add local structured workouts with revision history.

Revision ID: 0012
Revises: 0011
"""
from alembic import op
import sqlalchemy as sa

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "workouts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("account_id", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("sport", sa.String(32), nullable=False),
        sa.Column("definition_json", sa.JSON(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_workouts_account_id", "workouts", ["account_id"])
    op.create_table(
        "workout_revisions",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("workout_id", sa.String(36), nullable=False),
        sa.Column("account_id", sa.String(64), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("snapshot_json", sa.JSON(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("workout_id", "revision", name="uq_workout_revision"),
    )
    op.create_index("ix_workout_revisions_workout_id", "workout_revisions", ["workout_id"])
    op.create_index("ix_workout_revisions_account_id", "workout_revisions", ["account_id"])


def downgrade():
    op.drop_index("ix_workout_revisions_account_id", table_name="workout_revisions")
    op.drop_index("ix_workout_revisions_workout_id", table_name="workout_revisions")
    op.drop_table("workout_revisions")
    op.drop_index("ix_workouts_account_id", table_name="workouts")
    op.drop_table("workouts")

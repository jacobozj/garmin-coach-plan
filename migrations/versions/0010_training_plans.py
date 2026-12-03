"""Add local training plans, sessions and revision history.

Revision ID: 0010
Revises: 0009
"""

from alembic import op
import sqlalchemy as sa


revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "training_plans",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("account_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("goal", sa.String(length=500), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_training_plans_account_id", "training_plans", ["account_id"], unique=False)
    op.create_table(
        "planned_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("plan_id", sa.String(length=36), nullable=False),
        sa.Column("account_id", sa.String(length=64), nullable=False),
        sa.Column("title", sa.String(length=120), nullable=False),
        sa.Column("sport", sa.String(length=32), nullable=True),
        sa.Column("local_date", sa.Date(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=True),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("matched_activity_id", sa.String(length=128), nullable=True),
        sa.Column("source", sa.String(length=20), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["plan_id"], ["training_plans.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_planned_sessions_account_id", "planned_sessions", ["account_id"], unique=False)
    op.create_index("ix_planned_sessions_local_date", "planned_sessions", ["local_date"], unique=False)
    op.create_index("ix_planned_sessions_plan_id", "planned_sessions", ["plan_id"], unique=False)
    op.create_table(
        "planned_session_revisions",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("session_id", sa.String(length=36), nullable=False),
        sa.Column("plan_id", sa.String(length=36), nullable=False),
        sa.Column("account_id", sa.String(length=64), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("snapshot_json", sa.JSON(), nullable=False),
        sa.Column("changed_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("session_id", "revision", name="uq_planned_session_revision"),
    )
    op.create_index("ix_planned_session_revisions_account_id", "planned_session_revisions", ["account_id"], unique=False)
    op.create_index("ix_planned_session_revisions_plan_id", "planned_session_revisions", ["plan_id"], unique=False)
    op.create_index("ix_planned_session_revisions_session_id", "planned_session_revisions", ["session_id"], unique=False)


def downgrade():
    op.drop_index("ix_planned_session_revisions_session_id", table_name="planned_session_revisions")
    op.drop_index("ix_planned_session_revisions_plan_id", table_name="planned_session_revisions")
    op.drop_index("ix_planned_session_revisions_account_id", table_name="planned_session_revisions")
    op.drop_table("planned_session_revisions")
    op.drop_index("ix_planned_sessions_plan_id", table_name="planned_sessions")
    op.drop_index("ix_planned_sessions_local_date", table_name="planned_sessions")
    op.drop_index("ix_planned_sessions_account_id", table_name="planned_sessions")
    op.drop_table("planned_sessions")
    op.drop_index("ix_training_plans_account_id", table_name="training_plans")
    op.drop_table("training_plans")

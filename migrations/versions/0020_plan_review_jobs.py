"""Persist optional plan review schedules and approval proposals.

Revision ID: 0020
Revises: 0019
"""
from alembic import op
import sqlalchemy as sa


revision = "0020"
down_revision = "0019"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "plan_review_schedules",
        sa.Column("account_id", sa.String(length=64), primary_key=True),
        sa.Column("plan_id", sa.String(length=36), sa.ForeignKey("training_plans.id", ondelete="CASCADE"), nullable=False),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("paused", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("weekday", sa.Integer(), nullable=False),
        sa.Column("local_time", sa.Time(), nullable=False),
        sa.Column("timezone", sa.String(length=100), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_plan_review_schedules_plan_id", "plan_review_schedules", ["plan_id"])
    op.create_table(
        "plan_review_jobs",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("account_id", sa.String(length=64), nullable=False, index=True),
        sa.Column("plan_id", sa.String(length=36), sa.ForeignKey("training_plans.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("dedupe_key", sa.String(length=128), nullable=False),
        sa.Column("state", sa.String(length=24), nullable=False, index=True),
        sa.Column("baseline_revision", sa.Integer(), nullable=False),
        sa.Column("input_fingerprint", sa.String(length=64), nullable=True),
        sa.Column("proposal_json", sa.JSON(), nullable=True),
        sa.Column("last_error_code", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint("account_id", "dedupe_key", name="uq_plan_review_account_dedupe"),
    )


def downgrade():
    op.drop_table("plan_review_jobs")
    op.drop_index("ix_plan_review_schedules_plan_id", table_name="plan_review_schedules")
    op.drop_table("plan_review_schedules")

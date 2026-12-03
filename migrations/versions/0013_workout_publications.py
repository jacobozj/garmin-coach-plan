"""Add durable local workout publication operations.

Revision ID: 0013
Revises: 0012
"""
from alembic import op
import sqlalchemy as sa


revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "workout_publications",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("account_id", sa.String(64), nullable=False),
        sa.Column("workout_id", sa.String(36), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("dto_hash", sa.String(64), nullable=False),
        sa.Column("dto_json", sa.JSON(), nullable=False),
        sa.Column("calendar_date", sa.Date(), nullable=True),
        sa.Column("device_id", sa.String(120), nullable=True),
        sa.Column("state", sa.String(32), nullable=False),
        sa.Column("upload_status", sa.String(24), nullable=False),
        sa.Column("schedule_status", sa.String(24), nullable=False),
        sa.Column("device_status", sa.String(24), nullable=False),
        sa.Column("external_workout_id", sa.String(128), nullable=True),
        sa.Column("external_schedule_id", sa.String(128), nullable=True),
        sa.Column("device_request_id", sa.String(128), nullable=True),
        sa.Column("last_error_code", sa.String(64), nullable=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("account_id", "idempotency_key", name="uq_workout_publication_idempotency"),
    )
    op.create_index("ix_workout_publications_account_id", "workout_publications", ["account_id"])
    op.create_index("ix_workout_publications_workout_id", "workout_publications", ["workout_id"])
    op.create_index("ix_workout_publications_state", "workout_publications", ["state"])


def downgrade():
    op.drop_index("ix_workout_publications_state", table_name="workout_publications")
    op.drop_index("ix_workout_publications_workout_id", table_name="workout_publications")
    op.drop_index("ix_workout_publications_account_id", table_name="workout_publications")
    op.drop_table("workout_publications")

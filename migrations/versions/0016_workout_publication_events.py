"""Add redacted append-only workout publication events.

Revision ID: 0016
Revises: 0015
"""
from alembic import op
import sqlalchemy as sa


revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "workout_publication_events",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("account_id", sa.String(length=64), nullable=False),
        sa.Column("publication_id", sa.String(length=36),
                  sa.ForeignKey("workout_publications.id", ondelete="CASCADE"), nullable=False),
        sa.Column("component", sa.String(length=16), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("error_code", sa.String(length=64), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_workout_publication_events_account_id", "workout_publication_events", ["account_id"])
    op.create_index("ix_workout_publication_events_publication_id", "workout_publication_events", ["publication_id"])
    op.create_index("ix_workout_publication_events_occurred_at", "workout_publication_events", ["occurred_at"])


def downgrade():
    op.drop_index("ix_workout_publication_events_occurred_at", table_name="workout_publication_events")
    op.drop_index("ix_workout_publication_events_publication_id", table_name="workout_publication_events")
    op.drop_index("ix_workout_publication_events_account_id", table_name="workout_publication_events")
    op.drop_table("workout_publication_events")

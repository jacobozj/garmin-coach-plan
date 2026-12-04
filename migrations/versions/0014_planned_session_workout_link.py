"""Link planned sessions to local workouts.

Revision ID: 0014
Revises: 0013
"""
from alembic import op
import sqlalchemy as sa


revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("planned_sessions") as batch:
        batch.add_column(sa.Column("workout_id", sa.String(length=36), nullable=True))
        batch.create_foreign_key(
            "fk_planned_sessions_workout_id_workouts", "workouts", ["workout_id"], ["id"],
            ondelete="SET NULL",
        )
        batch.create_index("ix_planned_sessions_workout_id", ["workout_id"], unique=False)


def downgrade():
    with op.batch_alter_table("planned_sessions") as batch:
        batch.drop_index("ix_planned_sessions_workout_id")
        batch.drop_constraint("fk_planned_sessions_workout_id_workouts", type_="foreignkey")
        batch.drop_column("workout_id")

"""Move legacy synthetic activities out of the real account.

Revision ID: 0002
Revises: 0001
"""

from alembic import op
import sqlalchemy as sa


revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(sa.text(
        "UPDATE activities SET account_id = 'demo' "
        "WHERE account_id = 'primary' AND external_id LIKE 'demo-%'"
    ))


def downgrade():
    op.execute(sa.text(
        "UPDATE activities SET account_id = 'primary' "
        "WHERE account_id = 'demo' AND external_id LIKE 'demo-%'"
    ))

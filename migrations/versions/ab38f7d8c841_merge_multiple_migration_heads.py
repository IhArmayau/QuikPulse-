"""Merge multiple migration heads

Revision ID: ab38f7d8c841
Revises: 568a3ee633e7, 76e98ae77ae3
Create Date: 2026-02-06 07:24:12.046423

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'ab38f7d8c841'
down_revision = ('568a3ee633e7', '76e98ae77ae3')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass

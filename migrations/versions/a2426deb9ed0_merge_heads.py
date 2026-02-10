"""merge heads

Revision ID: a2426deb9ed0
Revises: 4536787ade21, add_product_columns
Create Date: 2026-02-10 11:33:01.898291

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a2426deb9ed0'
down_revision = ('4536787ade21', 'add_product_columns')
branch_labels = None
depends_on = None


def upgrade():
    pass


def downgrade():
    pass

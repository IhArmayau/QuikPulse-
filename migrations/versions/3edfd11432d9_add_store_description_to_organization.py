"""add store_description to organization

Revision ID: 3edfd11432d9
Revises: None
Create Date: 2024-xx-xx

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '3edfd11432d9'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    # We are commenting this out because the column already exists in the database.
    # This allows the migration to "succeed" and update the version table.
    # with op.batch_alter_table('organization', schema=None) as batch_op:
    #     batch_op.add_column(sa.Column('store_description', sa.Text(), nullable=True))
    pass


def downgrade():
    with op.batch_alter_table('organization', schema=None) as batch_op:
        batch_op.drop_column('store_description')

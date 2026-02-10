"""Add product columns"""

from alembic import op
import sqlalchemy as sa
import sqlite3
from sqlalchemy import inspect

# revision identifiers, used by Alembic.
revision = 'add_product_columns'
down_revision = '4536787ade21'
branch_labels = None
depends_on = None


def upgrade():
    # Get the current database connection
    conn = op.get_bind()
    inspector = inspect(conn)

    # Get existing columns in the 'product' table
    existing_columns = [col['name'] for col in inspector.get_columns('product')]

    # Add 'is_visible_on_store' if it does not exist
    if 'is_visible_on_store' not in existing_columns:
        op.add_column(
            'product',
            sa.Column(
                'is_visible_on_store',
                sa.Boolean(),
                nullable=True,
                server_default=sa.text('1')
            )
        )

    # Add 'branch_id' if it does not exist
    if 'branch_id' not in existing_columns:
        op.add_column(
            'product',
            sa.Column(
                'branch_id',
                sa.Integer(),
                nullable=True
            )
        )


def downgrade():
    # Drop columns if they exist
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_columns = [col['name'] for col in inspector.get_columns('product')]

    if 'is_visible_on_store' in existing_columns:
        op.drop_column('product', 'is_visible_on_store')
    if 'branch_id' in existing_columns:
        op.drop_column('product', 'branch_id')

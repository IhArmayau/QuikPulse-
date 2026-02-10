"""Add product columns"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = 'add_product_columns'
down_revision = '4536787ade21'
branch_labels = None
depends_on = None


def upgrade():
    conn = op.get_bind()
    inspector = inspect(conn)

    # Get existing columns in the 'product' table
    existing_columns = [col['name'] for col in inspector.get_columns('product')]

    # Determine server_default based on dialect
    if conn.dialect.name == 'postgresql':
        bool_default = sa.text('TRUE')  # Postgres
    else:
        bool_default = sa.text('1')     # SQLite

    # Add 'is_visible_on_store' if it does not exist
    if 'is_visible_on_store' not in existing_columns:
        op.add_column(
            'product',
            sa.Column(
                'is_visible_on_store',
                sa.Boolean(),
                nullable=True,
                server_default=bool_default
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
    conn = op.get_bind()
    inspector = inspect(conn)
    existing_columns = [col['name'] for col in inspector.get_columns('product')]

    if 'is_visible_on_store' in existing_columns:
        op.drop_column('product', 'is_visible_on_store')
    if 'branch_id' in existing_columns:
        op.drop_column('product', 'branch_id')

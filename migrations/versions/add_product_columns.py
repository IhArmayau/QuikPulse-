"""Add product columns"""

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'add_product_columns'
down_revision = None  # Replace None with the last migration’s revision ID
branch_labels = None
depends_on = None

def upgrade():
    # Add missing columns
    op.add_column('product', sa.Column('is_visible_on_store', sa.Boolean(), nullable=True, server_default='true'))
    op.add_column('product', sa.Column('branch_id', sa.Integer(), nullable=True))

def downgrade():
    # Remove columns if rolling back
    op.drop_column('product', 'is_visible_on_store')
    op.drop_column('product', 'branch_id')

"""Add product columns"""

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = 'add_product_columns'
down_revision = 'a2426deb9ed0'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'product',
        sa.Column(
            'is_visible_on_store',
            sa.Boolean(),
            nullable=True,
            server_default=sa.text('1')
        )
    )
    op.add_column(
        'product',
        sa.Column(
            'branch_id',
            sa.Integer(),
            nullable=True
        )
    )


def downgrade():
    op.drop_column('product', 'is_visible_on_store')
    op.drop_column('product', 'branch_id')

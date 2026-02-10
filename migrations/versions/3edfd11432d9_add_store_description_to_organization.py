from alembic import op
import sqlalchemy as sa

revision = '3edfd11432d9'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table('organization', schema=None) as batch_op:
        batch_op.add_column(sa.Column('store_description', sa.Text(), nullable=True))

def downgrade():
    with op.batch_alter_table('organization', schema=None) as batch_op:
        batch_op.drop_column('store_description')

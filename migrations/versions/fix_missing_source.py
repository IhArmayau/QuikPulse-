"""force add source column
Revision ID: fix_source_001
Revises: None
Create Date: 2026-02-06
"""
from alembic import op
import sqlalchemy as sa

# Alembic needs these specific variables
revision = 'fix_source_001'
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    # Adding the missing column
    op.add_column('invoice', sa.Column('source', sa.String(length=50), nullable=True))

def downgrade():
    op.drop_column('invoice', 'source')

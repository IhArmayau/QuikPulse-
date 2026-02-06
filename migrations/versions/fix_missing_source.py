"""force add source column
Revision ID: fix_source_001
Revises: 
Create Date: 2026-02-06
"""
from alembic import op
import sqlalchemy as sa

def upgrade():
    # This command adds the missing column to the 'invoice' table
    op.add_column('invoice', sa.Column('source', sa.String(length=50), nullable=True))

def downgrade():
    op.drop_column('invoice', 'source')

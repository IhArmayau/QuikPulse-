"""add_performance_indexes_to_invoices

Revision ID: 0307449fa579
Revises: 3d1a860d9da7
Create Date: 2026-03-09 06:43:42.109577

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0307449fa579'
down_revision = '3d1a860d9da7'
branch_labels = None
depends_on = None


def upgrade():
    # 1. Composite Index for the "Already Synced" check in API & Manual Add
    # This makes looking up an invoice by number within an organization instant.
    op.create_index('idx_invoice_number_org', 'invoice', ['invoice_number', 'org_id'])
    
    # 2. Composite Index for Debtors page and Status filtering
    # Optimized for: .filter_by(org_id=..., status="Unpaid")
    op.create_index('idx_invoice_status_org', 'invoice', ['status', 'org_id'])
    
    # 3. Composite Index for Branch filtering and Daily Summaries
    # Optimized for: .filter(Invoice.org_id == ..., Invoice.branch_id == ...)
    op.create_index('idx_invoice_branch_org', 'invoice', ['branch_id', 'org_id'])


def downgrade():
    op.drop_index('idx_invoice_number_org', table_name='invoice')
    op.drop_index('idx_invoice_status_org', table_name='invoice')
    op.drop_index('idx_invoice_branch_org', table_name='invoice')


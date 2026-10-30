"""seed the four knowledge bases (same rows as data/seed/kbs.sql)

Revision ID: 0002_seed_knowledge_bases
Revises: 0001_initial
"""

from alembic import op

revision = "0002_seed_knowledge_bases"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

KB_NAMES = ("General", "Products", "Operations", "IT-Restricted")


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO knowledge_bases (id, name, description, allowed_roles, allowed_departments, created_at) VALUES
        ('efc6d895-0699-5e27-9e7a-29cf18c77cb0', 'General', 'HR policies and customer-facing sales documents',
         ARRAY['admin', 'editor', 'employee'], ARRAY[]::text[], '2026-10-01 08:00:00+00'),
        ('93bc9287-997c-5950-ad3c-a0592573d6a6', 'Products',
         'Product manuals, specifications and the product catalogue',
         ARRAY['admin', 'editor', 'employee'], ARRAY[]::text[], '2026-10-01 08:00:00+00'),
        ('3a7a934b-ded0-5634-b682-cb26fed256bd', 'Operations', 'Warehouse, incident and supplier procedures',
         ARRAY['admin', 'editor', 'employee'], ARRAY[]::text[], '2026-10-01 08:00:00+00'),
        ('6afc0450-a36a-5552-93ca-7e499cf2f7ea', 'IT-Restricted',
         'IT security standards and guides (admin and IT department only)',
         ARRAY['admin'], ARRAY['IT'], '2026-10-01 08:00:00+00')
        ON CONFLICT (name) DO NOTHING
        """
    )


def downgrade() -> None:
    op.execute(f"DELETE FROM knowledge_bases WHERE name IN {KB_NAMES}")

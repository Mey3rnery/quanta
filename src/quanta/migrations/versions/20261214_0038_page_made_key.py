"""A page written without the hub is made only once, even if the device has to send it again

Revision ID: 4a7be0c2d918
Revises: 91d7c30be5f4
Create Date: 2026-12-14 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = '4a7be0c2d918'
down_revision: str | None = '91d7c30be5f4'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('entries', schema=None) as batch_op:
        batch_op.add_column(sa.Column('made_key', sa.String(length=40), nullable=True))
        batch_op.create_index(batch_op.f('ix_entries_made_key'), ['made_key'], unique=False)


def downgrade() -> None:
    with op.batch_alter_table('entries', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_entries_made_key'))
        batch_op.drop_column('made_key')

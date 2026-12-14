"""users: two-factor login (TOTP)

Revision ID: c3a8e5f17b42
Revises: b7e2c4d91f30
Create Date: 2026-12-08 19:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c3a8e5f17b42'
down_revision: str | None = 'b7e2c4d91f30'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('users') as b:
        b.add_column(sa.Column('totp_secret', sa.String(length=300), nullable=False, server_default=''))
        b.add_column(sa.Column('totp_enabled', sa.Boolean(), nullable=False, server_default=sa.false()))
        b.add_column(sa.Column('recovery_codes', sa.JSON(), nullable=False, server_default='[]'))


def downgrade() -> None:
    with op.batch_alter_table('users') as b:
        b.drop_column('recovery_codes')
        b.drop_column('totp_enabled')
        b.drop_column('totp_secret')

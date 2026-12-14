"""Notebook: share pages with groups

Revision ID: 5cdd3e58937e
Revises: b30b29c378ab
Create Date: 2026-12-13 23:00:26.735943
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import quanta.db


revision: str = '5cdd3e58937e'
down_revision: str | None = 'b30b29c378ab'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('entry_group_shares',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('entry_id', sa.Integer(), nullable=False),
    sa.Column('lab_id', sa.Integer(), nullable=True),
    sa.Column('project_id', sa.Integer(), nullable=True),
    sa.Column('role', sa.String(length=4), nullable=False),
    sa.ForeignKeyConstraint(['entry_id'], ['entries.id'], name='fk_entry_group_shares_entry', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['lab_id'], ['labs.id'], name='fk_entry_group_shares_lab', ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_entry_group_shares_project', ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('entry_id', 'lab_id', name='uq_entry_group_shares_lab'),
    sa.UniqueConstraint('entry_id', 'project_id', name='uq_entry_group_shares_project')
    )
    with op.batch_alter_table('entry_group_shares', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_entry_group_shares_entry_id'), ['entry_id'], unique=False)



def downgrade() -> None:
    with op.batch_alter_table('entry_group_shares', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_entry_group_shares_entry_id'))

    op.drop_table('entry_group_shares')

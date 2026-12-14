"""notebook: folders and groups, icon and cover, trash, favorites and recents

Revision ID: a3d5f7b9c1e2
Revises: f2c8a6e1b9d3
Create Date: 2026-12-12 12:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import quanta.db

revision: str = 'a3d5f7b9c1e2'
down_revision: str | None = 'f2c8a6e1b9d3'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'notebook_folders',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('parent_id', sa.Integer(), nullable=True),
        sa.Column('project_id', sa.Integer(), nullable=True),
        sa.Column('name', sa.String(200), nullable=False),
        sa.Column('icon', sa.String(16), nullable=False, server_default=''),
        sa.Column('created_by_id', sa.Integer(), nullable=True),
        sa.Column('created_at', quanta.db.UTCDateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['parent_id'], ['notebook_folders.id'], name='fk_notebook_folders_parent_id_notebook_folders'),
        sa.ForeignKeyConstraint(['project_id'], ['projects.id'], name='fk_notebook_folders_project_id_projects'),
        sa.ForeignKeyConstraint(['created_by_id'], ['users.id'], name='fk_notebook_folders_created_by_id_users', ondelete='SET NULL'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_notebook_folders_parent_id', 'notebook_folders', ['parent_id'])
    op.create_index('ix_notebook_folders_project_id', 'notebook_folders', ['project_id'])
    for table in ('projects', 'entries'):
        with op.batch_alter_table(table) as b:
            b.add_column(sa.Column('folder_id', sa.Integer(), nullable=True))
            b.add_column(sa.Column('icon', sa.String(16), nullable=False, server_default=''))
            b.add_column(sa.Column('cover', sa.String(400), nullable=False, server_default=''))
            if table == 'entries':
                b.add_column(sa.Column('trashed_at', quanta.db.UTCDateTime(timezone=True), nullable=True))
            b.create_foreign_key(f'fk_{table}_folder_id_notebook_folders', 'notebook_folders', ['folder_id'], ['id'])
            b.create_index(f'ix_{table}_folder_id', ['folder_id'])
    op.create_table(
        'entry_marks',
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('entry_id', sa.Integer(), nullable=False),
        sa.Column('favorite', sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column('seen_at', quanta.db.UTCDateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_entry_marks_user_id_users', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['entry_id'], ['entries.id'], name='fk_entry_marks_entry_id_entries', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('user_id', 'entry_id'),
    )


def downgrade() -> None:
    op.drop_table('entry_marks')
    for table in ('entries', 'projects'):
        with op.batch_alter_table(table) as b:
            b.drop_index(f'ix_{table}_folder_id')
            b.drop_constraint(f'fk_{table}_folder_id_notebook_folders', type_='foreignkey')
            if table == 'entries':
                b.drop_column('trashed_at')
            b.drop_column('cover')
            b.drop_column('icon')
            b.drop_column('folder_id')
    op.drop_table('notebook_folders')

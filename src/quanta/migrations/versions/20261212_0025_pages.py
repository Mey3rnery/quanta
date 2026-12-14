"""notebook: everything is a page (pages inside pages), private or shared; drafts

Groups, projects and folders become pages. What already existed was open to everyone on the server, and stays so
(everyone reads, the author edits); new pages are born private.

Revision ID: b4e6a8c0d2f3
Revises: a3d5f7b9c1e2
Create Date: 2026-12-12 17:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

import quanta.db
from quanta.notebook.integrity import GENESIS, revision_hash

revision: str = 'b4e6a8c0d2f3'
down_revision: str | None = 'a3d5f7b9c1e2'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

DT = quanta.db.UTCDateTime(timezone=True)


def _t(name: str, *cols: str) -> sa.TableClause:
    return sa.table(name, *(sa.column(c, DT) if c.endswith('_at') else sa.column(c) for c in cols))


def upgrade() -> None:
    op.create_table(
        'entry_shares',
        sa.Column('entry_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('role', sa.String(4), nullable=False, server_default='view'),
        sa.ForeignKeyConstraint(['entry_id'], ['entries.id'], name='fk_entry_shares_entry_id_entries', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_entry_shares_user_id_users', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('entry_id', 'user_id'),
    )
    op.create_table(
        'entry_drafts',
        sa.Column('entry_id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('base_revision', sa.Integer(), nullable=False),
        sa.Column('title', sa.String(300), nullable=False, server_default=''),
        sa.Column('body', sa.Text(), nullable=False, server_default=''),
        sa.Column('blocks', sa.Text(), nullable=False, server_default=''),
        sa.Column('updated_at', DT, nullable=False),
        sa.ForeignKeyConstraint(['entry_id'], ['entries.id'], name='fk_entry_drafts_entry_id_entries', ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_entry_drafts_user_id_users', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('entry_id', 'user_id'),
    )
    with op.batch_alter_table('entries') as b:
        b.add_column(sa.Column('parent_id', sa.Integer(), nullable=True))
        b.add_column(sa.Column('position', sa.Integer(), nullable=False, server_default='0'))
        b.add_column(sa.Column('scope', sa.String(8), nullable=False, server_default='private'))
        b.add_column(sa.Column('server_role', sa.String(4), nullable=False, server_default='view'))
        b.alter_column('project_id', existing_type=sa.Integer(), nullable=True)
        b.create_foreign_key('fk_entries_parent_id_entries', 'entries', ['parent_id'], ['id'])
        b.create_index('ix_entries_parent_id', ['parent_id'])
    with op.batch_alter_table('projects') as b:
        b.add_column(sa.Column('page_id', sa.Integer(), nullable=True))
        b.add_column(sa.Column('archived', sa.Boolean(), nullable=False, server_default=sa.false()))

    _convert(op.get_bind())

    with op.batch_alter_table('entries') as b:
        b.drop_index('ix_entries_folder_id')
        b.drop_constraint('fk_entries_folder_id_notebook_folders', type_='foreignkey')
        b.drop_column('folder_id')
        b.drop_column('project_id')
    with op.batch_alter_table('projects') as b:
        b.drop_index('ix_projects_folder_id')
        b.drop_constraint('fk_projects_folder_id_notebook_folders', type_='foreignkey')
        for c in ('folder_id', 'name', 'description', 'kind', 'icon', 'cover', 'created_by_id'):
            b.drop_column(c)
        b.alter_column('page_id', existing_type=sa.Integer(), nullable=False)
        b.create_unique_constraint('uq_projects_page_id', ['page_id'])
        b.create_foreign_key('fk_projects_page_id_entries', 'entries', ['page_id'], ['id'])
    op.drop_table('notebook_folders')


def _convert(conn) -> None:
    folders_t = _t('notebook_folders', 'id', 'parent_id', 'project_id', 'name', 'icon', 'created_by_id', 'created_at')
    projects_t = _t('projects', 'id', 'folder_id', 'name', 'description', 'icon', 'cover', 'created_by_id', 'created_at', 'page_id')
    entries_t = _t('entries', 'id', 'parent_id', 'position', 'scope', 'server_role', 'project_id', 'folder_id', 'icon', 'cover',
                   'created_by_id', 'created_at', 'updated_at')
    revisions_t = _t('revisions', 'entry_id', 'number', 'title', 'body', 'blocks', 'author', 'author_id', 'created_at',
                     'prev_hash', 'hash')
    users_t = _t('users', 'id', 'username', 'role')
    folders = conn.execute(sa.select(folders_t).order_by(folders_t.c.name)).all()
    projects = conn.execute(sa.select(projects_t).order_by(projects_t.c.name)).all()
    if not folders and not projects:
        return
    users = {u.id: u.username for u in conn.execute(sa.select(users_t))}
    admin = conn.execute(sa.select(users_t.c.id).order_by(users_t.c.role != 'admin', users_t.c.id)).scalar()
    next_id = (conn.execute(sa.select(sa.func.max(entries_t.c.id))).scalar() or 0) + 1

    def page(title, body, icon, cover, author, created) -> int:
        nonlocal next_id
        author = author or admin
        eid, next_id = next_id, next_id + 1
        conn.execute(entries_t.insert().values(id=eid, position=0, scope='server', server_role='view', icon=icon, cover=cover,
                                               created_by_id=author, created_at=created, updated_at=created))
        h = revision_hash(entry_id=eid, number=1, title=title, body=body, author=users[author], created_at=created, prev_hash=GENESIS)
        conn.execute(revisions_t.insert().values(entry_id=eid, number=1, title=title, body=body, blocks='', author=users[author],
                                                 author_id=author, created_at=created, prev_hash=GENESIS, hash=h))
        if conn.dialect.name == 'sqlite':
            conn.execute(sa.text('INSERT INTO entry_fts(rowid, title, body) VALUES (:i, :t, :b)'), {'i': eid, 't': title, 'b': body})
        return eid

    fpage = {f.id: page(f.name, '', f.icon, '', f.created_by_id, f.created_at) for f in folders}
    ppage = {p.id: page(p.name, p.description, p.icon, p.cover, p.created_by_id, p.created_at) for p in projects}

    order: dict = {}

    def put(eid, parent) -> None:
        order[parent] = n = order.get(parent, -1) + 1
        conn.execute(entries_t.update().where(entries_t.c.id == eid).values(
            parent_id=parent, position=n, scope='server' if parent is None else 'inherit'))

    for f in folders:
        put(fpage[f.id], fpage.get(f.parent_id) or ppage.get(f.project_id))
    for p in projects:
        put(ppage[p.id], fpage.get(p.folder_id))
        conn.execute(projects_t.update().where(projects_t.c.id == p.id).values(page_id=ppage[p.id]))
    old = conn.execute(sa.select(entries_t.c.id, entries_t.c.project_id, entries_t.c.folder_id)
                       .where(entries_t.c.project_id.is_not(None)).order_by(entries_t.c.created_at.desc())).all()
    for e in old:
        put(e.id, fpage.get(e.folder_id) or ppage[e.project_id])
    if conn.dialect.name == 'postgresql':  # ids were given by hand
        conn.execute(sa.text("SELECT setval(pg_get_serial_sequence('entries', 'id'), (SELECT max(id) FROM entries))"))


def downgrade() -> None:
    raise NotImplementedError('os projetos e pastas viraram páginas: para voltar, restaure um backup')

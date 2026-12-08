"""links: what each entry cites (entry_refs) and datasets tied to a booking

Revision ID: b7e2c4d91f30
Revises: 9d41f6c2e8a7
Create Date: 2026-12-08 18:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'b7e2c4d91f30'
down_revision: str | None = '9d41f6c2e8a7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        'entry_refs',
        sa.Column('entry_id', sa.Integer(), nullable=False),
        sa.Column('kind', sa.String(length=12), nullable=False),
        sa.Column('target_id', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['entry_id'], ['entries.id'], name='fk_entry_refs_entry_id_entries', ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('entry_id', 'kind', 'target_id'),
    )
    op.create_index('ix_entry_refs_target', 'entry_refs', ['kind', 'target_id'])
    with op.batch_alter_table('datasets') as b:
        b.add_column(sa.Column('booking_id', sa.Integer(), nullable=True))
        b.create_foreign_key('fk_datasets_booking_id_bookings', 'bookings', ['booking_id'], ['id'], ondelete='SET NULL')

    # existing entries: read the references from the text of their current revision
    from quanta.notebook.refs import extract_refs

    conn = op.get_bind()
    heads = conn.execute(sa.text(
        "SELECT r.entry_id, r.body FROM revisions r WHERE r.number = "
        "(SELECT MAX(r2.number) FROM revisions r2 WHERE r2.entry_id = r.entry_id)")).all()
    rows = [{"e": eid, "k": k, "t": t} for eid, body in heads for k, t in extract_refs(body or "")
            if (k, t) != ("entry", eid)]
    if rows:
        conn.execute(sa.text("INSERT INTO entry_refs (entry_id, kind, target_id) VALUES (:e, :k, :t)"), rows)


def downgrade() -> None:
    with op.batch_alter_table('datasets') as b:
        b.drop_constraint('fk_datasets_booking_id_bookings', type_='foreignkey')
        b.drop_column('booking_id')
    op.drop_index('ix_entry_refs_target', table_name='entry_refs')
    op.drop_table('entry_refs')

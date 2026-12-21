"""own-file imports: data_import, and import_id/row_ref on ime_trade, fx_rate, company_month

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-21 10:00:00.000000

The three fact tables only gain nullable columns (plain ALTER TABLE ADD COLUMN on SQLite, no
table rebuild, so it is quick on a full IME history). ``import_id`` has no FK constraint.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0004'
down_revision: Union[str, Sequence[str], None] = '0003'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

TABLES = ("ime_trade", "fx_rate", "company_month")


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table('data_import',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('source', sa.String(length=16), nullable=False),
    sa.Column('file_name', sa.String(length=255), nullable=False),
    sa.Column('sha256', sa.String(length=64), nullable=False),
    sa.Column('raw_document_id', sa.Integer(), nullable=False),
    sa.Column('layout', sa.String(length=32), nullable=False),
    sa.Column('imported_by', sa.String(length=64), nullable=False),
    sa.Column('imported_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('rows', sa.Integer(), nullable=False),
    sa.Column('inserted', sa.Integer(), nullable=False),
    sa.Column('updated', sa.Integer(), nullable=False),
    sa.Column('unchanged', sa.Integer(), nullable=False),
    sa.Column('skipped', sa.Integer(), nullable=False),
    sa.Column('note', sa.Text(), nullable=True),
    sa.CheckConstraint("source IN ('ime', 'fx', 'codal')", name=op.f('ck_data_import_source')),
    sa.ForeignKeyConstraint(['raw_document_id'], ['raw_document.id'], name=op.f('fk_data_import_raw_document_id_raw_document')),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_data_import')),
    sa.UniqueConstraint('source', 'sha256', name=op.f('uq_data_import_source_sha256'))
    )
    for table in TABLES:
        op.add_column(table, sa.Column('import_id', sa.Integer(), nullable=True))
        op.add_column(table, sa.Column('row_ref', sa.String(length=64), nullable=True))
        op.create_index(op.f(f'ix_{table}_import_id'), table, ['import_id'], unique=False)


def downgrade() -> None:
    """Downgrade schema."""
    for table in TABLES:
        op.drop_index(op.f(f'ix_{table}_import_id'), table_name=table)
        with op.batch_alter_table(table, schema=None) as batch_op:
            batch_op.drop_column('row_ref')
            batch_op.drop_column('import_id')
    op.drop_table('data_import')

"""IME settlement split: ime_trade.settlement and product.ime_settlement

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-21 18:00:00.000000

``ime_trade.settlement`` keeps IME's own «نوع تسویه» text (``Tasvieh``: «نقدی», «نقدی /
اعتباری», «اعتباری»; NULL when IME left it empty or the row predates the column).
``product.ime_settlement`` is the product's fixed headline group (``cash`` or ``credit``),
seeded from seeds/products.yaml. Both are nullable ADD COLUMNs (no table rebuild on SQLite).
Existing rows are filled from the raw store by ``python -m orechain.collectors.ime_settlement``.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0005'
down_revision: Union[str, Sequence[str], None] = '0004'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column('ime_trade', sa.Column('settlement', sa.String(length=32), nullable=True))
    op.add_column('product', sa.Column('ime_settlement', sa.String(length=8), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    with op.batch_alter_table('product', schema=None) as batch_op:
        batch_op.drop_column('ime_settlement')
    with op.batch_alter_table('ime_trade', schema=None) as batch_op:
        batch_op.drop_column('settlement')

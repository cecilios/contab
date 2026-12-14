"""2026-12-14 no repercutir parte

Revision ID: f5ca83656ae0
Revises: 54e7465f98d0
Create Date: 2026-12-14 12:32:44.785143

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa



# revision identifiers, used by Alembic.
revision: str = 'f5ca83656ae0'
down_revision: Union[str, Sequence[str], None] = '54e7465f98d0'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Amplía el esquema de contratos, fiscalidad e imputaciones."""

    with op.batch_alter_table("contrato") as batch_op:
        batch_op.alter_column(
            "fecha_vencimiento",
            existing_type=sa.Date(),
            nullable=True,
        )

    op.add_column(
        "datos_fiscales_inmueble",
        sa.Column(
            "anio_revision_catastral",
            sa.Integer(),
            nullable=True,
        ),
    )

    op.add_column(
        "imputacion_contrato",
        sa.Column(
            "asumido_por_propietario",
            sa.Boolean(),
            server_default="0",
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Restaura el esquema anterior."""

    with op.batch_alter_table("contrato") as batch_op:
        batch_op.alter_column(
            "fecha_vencimiento",
            existing_type=sa.Date(),
            nullable=False,
        )

    with op.batch_alter_table(
        "imputacion_contrato"
    ) as batch_op:
        batch_op.drop_column("asumido_por_propietario")

    with op.batch_alter_table(
        "datos_fiscales_inmueble"
    ) as batch_op:
        batch_op.drop_column("anio_revision_catastral")

"""Permite almacenar facturas con importes negativos.

Revision ID: 9d7a80e402c3
Revises: 0e92a52b3451
Create Date: 2027-01-02
"""

from typing import Sequence, Union

from alembic import op


revision: str = "9d7a80e402c3"
down_revision: Union[str, Sequence[str], None] = "0e92a52b3451"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Permite importes negativos en las facturas."""

    with op.batch_alter_table("factura") as batch_op:
        batch_op.drop_constraint(
            "ck_factura_base",
            type_="check",
        )
        batch_op.drop_constraint(
            "ck_factura_iva_importe",
            type_="check",
        )
        batch_op.drop_constraint(
            "ck_factura_retencion_importe",
            type_="check",
        )
        batch_op.drop_constraint(
            "ck_factura_total",
            type_="check",
        )


def downgrade() -> None:
    """Restablece las restricciones anteriores."""

    with op.batch_alter_table("factura") as batch_op:
        batch_op.create_check_constraint(
            "ck_factura_base",
            "base >= 0",
        )
        batch_op.create_check_constraint(
            "ck_factura_iva_importe",
            "iva_importe >= 0",
        )
        batch_op.create_check_constraint(
            "ck_factura_retencion_importe",
            "retencion_importe >= 0",
        )
        batch_op.create_check_constraint(
            "ck_factura_total",
            "total >= 0",
        )

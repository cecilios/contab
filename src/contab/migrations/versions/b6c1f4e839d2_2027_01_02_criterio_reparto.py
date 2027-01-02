"""Incorpora el criterio de reparto de gastos repercutibles.

Revision ID: b6c1f4e839d2
Revises: 9d7a80e402c3
Create Date: 2027-01-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b6c1f4e839d2"
down_revision: Union[str, Sequence[str], None] = "9d7a80e402c3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Incorpora y establece el criterio de reparto de los apuntes."""

    # Se añade inicialmente la columna sin restricciones.
    op.add_column(
        "apunte_contable",
        sa.Column(
            "criterio_reparto",
            sa.Text(),
            nullable=True,
        ),
    )

    # Se conserva el criterio de reparto implícito anterior.
    op.execute(
        """
        UPDATE apunte_contable
        SET criterio_reparto = CASE
            WHEN periodo_desde IS NOT NULL
                AND periodo_hasta IS NOT NULL
                THEN 'PERIODO'
            ELSE 'FECHA'
        END
        WHERE tratamiento = 'REPERCUTIR'
        """
    )

    # Los restantes apuntes conservan el valor NULL.
    # Se establecen las restricciones tras inicializar los datos.
    with op.batch_alter_table("apunte_contable") as batch_op:
        batch_op.create_check_constraint(
            "ck_apunte_contable_criterio_reparto",
            """
            (
                tratamiento = 'REPERCUTIR'
                AND criterio_reparto IS NOT NULL
                AND criterio_reparto IN ('PERIODO', 'FECHA')
            )
            OR
            (
                tratamiento != 'REPERCUTIR'
                AND criterio_reparto IS NULL
            )
            """,
        )

        batch_op.create_check_constraint(
            "ck_apunte_contable_criterio_reparto_periodo",
            """
            criterio_reparto IS NULL
            OR criterio_reparto != 'PERIODO'
            OR (
                periodo_desde IS NOT NULL
                AND periodo_hasta IS NOT NULL
            )
            """,
        )


def downgrade() -> None:
    """Retira el criterio de reparto y sus restricciones."""

    with op.batch_alter_table("apunte_contable") as batch_op:
        batch_op.drop_constraint(
            "ck_apunte_contable_criterio_reparto",
            type_="check",
        )

        batch_op.drop_constraint(
            "ck_apunte_contable_criterio_reparto_periodo",
            type_="check",
        )

        batch_op.drop_column("criterio_reparto")

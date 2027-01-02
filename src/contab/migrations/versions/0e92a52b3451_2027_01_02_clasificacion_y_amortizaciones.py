"""Añade la clasificación fiscal y los elementos amortizables.

Revision ID: 0e92a52b3451
Revises: f5ca83656ae0
Create Date: 2027-01-02
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "0e92a52b3451"
down_revision: Union[str, Sequence[str], None] = "f5ca83656ae0"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Incorpora la clasificación fiscal y el registro de amortizaciones."""

    op.add_column(
        "apunte_contable",
        sa.Column(
            "clasificacion_fiscal_irpf",
            sa.Text(),
            nullable=True,
        ),
    )

    op.create_table(
        "elemento_amortizable",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "inmueble_id",
            sa.Integer(),
            sa.ForeignKey("inmueble.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("tipo", sa.Text(), nullable=False),
        sa.Column("concepto", sa.Text(), nullable=False),
        sa.Column("fecha_adquisicion", sa.Date(), nullable=False),
        sa.Column(
            "fecha_inicio_amortizacion",
            sa.Date(),
            nullable=False,
        ),
        sa.Column("fecha_baja", sa.Date(), nullable=True),
        sa.Column("coste", sa.Integer(), nullable=False),
        sa.Column(
            "porcentaje_amortizacion",
            sa.Integer(),
            nullable=True,
        ),
        sa.Column(
            "amortizacion_acumulada_inicial",
            sa.Integer(),
            nullable=True,
        ),
        sa.Column(
            "ejercicio_hasta_amortizacion_inicial",
            sa.Integer(),
            nullable=True,
        ),
        sa.CheckConstraint(
            "tipo IN ('MEJORA', 'BIEN_MUEBLE')",
            name="ck_elemento_amortizable_tipo",
        ),
        sa.CheckConstraint(
            "coste > 0",
            name="ck_elemento_amortizable_coste",
        ),
        sa.CheckConstraint(
            "fecha_inicio_amortizacion >= fecha_adquisicion",
            name="ck_elemento_amortizable_fecha_inicio",
        ),
        sa.CheckConstraint(
            """
            fecha_baja IS NULL
            OR fecha_baja >= fecha_inicio_amortizacion
            """,
            name="ck_elemento_amortizable_fecha_baja",
        ),
        sa.CheckConstraint(
            """
            (
                tipo = 'MEJORA'
                AND porcentaje_amortizacion IS NULL
            )
            OR
            (
                tipo = 'BIEN_MUEBLE'
                AND porcentaje_amortizacion IS NOT NULL
                AND porcentaje_amortizacion BETWEEN 1 AND 10000
            )
            """,
            name="ck_elemento_amortizable_porcentaje",
        ),
        sa.CheckConstraint(
            """
            (
                amortizacion_acumulada_inicial IS NULL
                AND ejercicio_hasta_amortizacion_inicial IS NULL
            )
            OR
            (
                tipo = 'BIEN_MUEBLE'
                AND amortizacion_acumulada_inicial IS NOT NULL
                AND ejercicio_hasta_amortizacion_inicial IS NOT NULL
                AND amortizacion_acumulada_inicial
                    BETWEEN 0 AND coste
                AND ejercicio_hasta_amortizacion_inicial
                    BETWEEN 1 AND 9999
            )
            """,
            name="ck_elemento_amortizable_amortizacion_inicial",
        ),
    )

    op.create_table(
        "elemento_amortizable_apunte",
        sa.Column(
            "elemento_id",
            sa.Integer(),
            sa.ForeignKey(
                "elemento_amortizable.id",
                ondelete="RESTRICT",
            ),
            primary_key=True,
        ),
        sa.Column(
            "apunte_id",
            sa.Integer(),
            sa.ForeignKey(
                "apunte_contable.id",
                ondelete="RESTRICT",
            ),
            primary_key=True,
        ),
    )

    op.create_table(
        "amortizacion_elemento",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "elemento_id",
            sa.Integer(),
            sa.ForeignKey(
                "elemento_amortizable.id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column("ejercicio", sa.Integer(), nullable=False),
        sa.Column("importe", sa.Integer(), nullable=False),
        sa.UniqueConstraint(
            "elemento_id",
            "ejercicio",
            name="uq_amortizacion_elemento_ejercicio",
        ),
        sa.CheckConstraint(
            "ejercicio BETWEEN 1 AND 9999",
            name="ck_amortizacion_elemento_ejercicio",
        ),
        sa.CheckConstraint(
            "importe >= 0",
            name="ck_amortizacion_elemento_importe",
        ),
    )


def downgrade() -> None:
    """Retira las estructuras de clasificación fiscal y amortización."""

    op.drop_table("amortizacion_elemento")
    op.drop_table("elemento_amortizable_apunte")
    op.drop_table("elemento_amortizable")

    with op.batch_alter_table("apunte_contable") as batch_op:
        batch_op.drop_column("clasificacion_fiscal_irpf")

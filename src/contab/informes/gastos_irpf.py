"""Prepara los gastos contables del informe de IRPF."""

from datetime import date, timedelta
from typing import TYPE_CHECKING

from contab.informes.services import destinos_apunte
from contab.models import (
    ApunteContable,
    Contrato,
    DistribucionApunte,
    Inmueble,
)

if TYPE_CHECKING:
    from contab.informes.irpf import PeriodoIRPF


def _periodo_gasto(
    apunte: ApunteContable,
) -> tuple[date, date]:
    """Determina el intervalo efectivo de un gasto."""

    if apunte.periodo_desde is None:
        return apunte.fecha, apunte.fecha

    hasta = apunte.periodo_hasta

    if (
        hasta is None
        or apunte.dia_hasta_incluido is None
    ):
        raise ValueError(
            f"El gasto '{apunte.concepto}' "
            "no tiene un período completo."
        )

    if not apunte.dia_hasta_incluido:
        hasta -= timedelta(days=1)

    if hasta < apunte.periodo_desde:
        raise ValueError(
            f"El gasto '{apunte.concepto}' "
            "no tiene un período válido."
        )

    return apunte.periodo_desde, hasta


def preparar_gastos_ordinarios(
    *,
    inmueble: Inmueble,
    anio: int,
    hoy: date,
    periodos: list["PeriodoIRPF"],
) -> dict[
    Contrato,
    list[tuple[ApunteContable, DistribucionApunte | None]],
]:
    """Selecciona los gastos íntegramente atribuibles a contratos.

    Los gastos que necesitan un reparto temporal se prepararán
    separadamente.

    Los importes conservan su origen contable.
    """

    unidades = (
        [inmueble, *inmueble.locales]
        if inmueble.tipo == "T"
        else [inmueble]
    )

    apuntes = sorted(
        (
            apunte
            for unidad in unidades
            for apunte in unidad.apuntes_contables
            if apunte.fecha.year == anio
            and apunte.fecha <= hoy
            and apunte.naturaleza == "GASTO"
            and apunte.tratamiento in (
                "CONTABILIZAR",
                "FACTURAR",
            )
        ),
        key=lambda apunte: (
            apunte.fecha,
            apunte.id or 0,
        ),
    )

    periodos_arrendados = [
        periodo
        for periodo in periodos
        if not periodo.desalquilado
    ]

    gastos_por_contrato = {}

    for apunte in apuntes:
        desde, hasta = _periodo_gasto(apunte)

        # Los gastos que abarcan el año completo
        # se tratarán en la preparación de repartos.
        if (
            desde <= date(anio, 1, 1)
            and hasta >= date(anio, 12, 31)
        ):
            continue

        destinos = destinos_apunte(apunte)

        if destinos is None:
            raise ValueError(
                f"El gasto '{apunte.concepto}' "
                "no dispone de una distribución "
                "completa y coherente."
            )

        for unidad, distribucion in destinos:

            # Solo se incorporan aquí los gastos
            # comprendidos en un único período arrendado.
            periodo = next(
                (
                    periodo
                    for periodo in periodos_arrendados
                    if periodo.unidad is unidad
                    and periodo.desde <= desde
                    and hasta <= periodo.hasta
                ),
                None,
            )

            if periodo is None:
                continue

            gastos_por_contrato.setdefault(
                periodo.contrato,
                [],
            ).append(
                (apunte, distribucion)
            )

    return gastos_por_contrato

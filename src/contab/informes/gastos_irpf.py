"""Prepara los gastos contables del informe de IRPF."""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import TYPE_CHECKING

from contab.calculos import repartir_importe_por_pesos
from contab.config import CategoriaContable
from contab.informes.services import (
    _importe_firmado,
    destinos_apunte,
)
from contab.models import (
    ApunteContable,
    Contrato,
    DistribucionApunte,
    ImputacionContrato,
    Inmueble,
)
from contab.periodos import intervalos_contratos

if TYPE_CHECKING:
    from contab.informes.irpf import PeriodoIRPF


@dataclass(frozen=True)
class ImputacionIRPF:
    """Parte de un apunte asignada a un período."""

    periodo: "PeriodoIRPF"
    importe: int
    desde: date
    hasta: date
    participacion: int

    @property
    def dias(self) -> int:
        return (self.hasta - self.desde).days + 1


@dataclass(frozen=True)
class RepartoIRPF:
    """Distribución contable y temporal de un gasto."""

    fecha: date
    concepto: str
    categoria: str
    desde: date
    hasta: date
    importe_original: int
    imputaciones: list[ImputacionIRPF]
    importe_fuera_periodos: int = 0
    mostrar: bool = True

    @property
    def total_repartido(self) -> int:
        return (
            sum(
                imputacion.importe
                for imputacion in self.imputaciones
            )
            + self.importe_fuera_periodos
        )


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


def _dias_por_contrato(
    unidad: Inmueble,
    desde: date,
    hasta: date,
) -> dict[Contrato | None, int]:
    """Determina los días de los contratos y del propietario.

    Los contratos se ordenan cronológicamente.
    Los días desalquilados se agrupan bajo la clave None.
    """

    intervalos = sorted(
        intervalos_contratos(
            unidad,
            desde,
            hasta,
        ),
        key=lambda intervalo: (
            intervalo[1],
            intervalo[0].id or 0,
        ),
    )

    resultado = {}
    fin_anterior = None

    for contrato, inicio, fin in intervalos:
        if (
            fin_anterior is not None
            and inicio <= fin_anterior
        ):
            raise ValueError(
                f"Existen contratos solapados en "
                f"{unidad.referencia}."
            )

        resultado[contrato] = (
            fin - inicio
        ).days + 1

        fin_anterior = fin

    dias_totales = (hasta - desde).days + 1

    dias_desalquilados = (
        dias_totales - sum(resultado.values())
    )

    if dias_desalquilados:
        resultado[None] = dias_desalquilados

    return resultado


def _importes_por_contrato(
    *,
    base: int,
    dias: dict[Contrato | None, int],
    persistidas: list[ImputacionContrato],
) -> dict[Contrato | None, int]:
    """Conserva las imputaciones existentes y reparte el resto."""

    importes = {}

    for imputacion in persistidas:
        contrato = imputacion.contrato

        if (
            contrato not in dias
            or contrato in importes
            or imputacion.base < 0
        ):
            raise ValueError(
                "Existe una imputación contable "
                "incoherente con el período del gasto."
            )

        importes[contrato] = imputacion.base

    pendiente = base - sum(importes.values())

    if pendiente < 0:
        raise ValueError(
            "Las imputaciones existentes superan "
            "el importe del gasto."
        )

    destinos_pendientes = [
        contrato
        for contrato in dias
        if contrato not in importes
    ]

    if destinos_pendientes:
        partes = repartir_importe_por_pesos(
            pendiente,
            [
                dias[contrato]
                for contrato in destinos_pendientes
            ],
        )

        importes.update(
            zip(destinos_pendientes, partes)
        )

    elif pendiente:
        raise ValueError(
            "El importe de las imputaciones "
            "no coincide con el gasto."
        )

    return importes


def _intervalos_en_informe(
    *,
    inmueble: Inmueble,
    unidad: Inmueble,
    contrato: Contrato | None,
    desde: date,
    hasta: date,
    anio: int,
    periodos: list["PeriodoIRPF"],
) -> list[tuple["PeriodoIRPF", date, date]]:
    """Obtiene los intervalos del gasto asignables al informe."""

    intervalos = []

    for periodo in periodos:
        if (
            periodo.unidad is not unidad
            or periodo.contrato is not contrato
        ):
            continue

        inicio_periodo = periodo.desde

        # Si continúa el mismo contrato del ejercicio
        # anterior, también se admite su parte anterior
        # al 1 de enero.
        if (
            contrato is not None
            and periodo.desde == date(anio, 1, 1)
        ):
            inicio_periodo = max(
                contrato.fecha_inicio,
                inmueble.fecha_adquisicion,
            )

        inicio = max(
            desde,
            inicio_periodo,
        )

        fin = min(
            hasta,
            periodo.hasta,
        )

        if inicio <= fin:
            intervalos.append(
                (periodo, inicio, fin)
            )

    return intervalos


def _repartir_destino(
    *,
    inmueble: Inmueble,
    apunte: ApunteContable,
    unidad: Inmueble,
    distribucion: DistribucionApunte | None,
    desde: date,
    hasta: date,
    anio: int,
    periodos: list["PeriodoIRPF"],
) -> tuple[list[ImputacionIRPF], int]:
    """Distribuye un gasto de una unidad entre sus períodos."""

    origen = (
        distribucion
        if distribucion is not None
        else apunte
    )

    participacion = (
        distribucion.participacion
        if distribucion is not None
        else 10000
    )

    dias = _dias_por_contrato(
        unidad,
        desde,
        hasta,
    )

    importes = _importes_por_contrato(
        base=origen.base,
        dias=dias,
        persistidas=origen.imputaciones_contrato,
    )

    imputaciones = []
    importe_fuera = 0

    for contrato, dias_totales in dias.items():
        intervalos = _intervalos_en_informe(
            inmueble=inmueble,
            unidad=unidad,
            contrato=contrato,
            desde=desde,
            hasta=hasta,
            anio=anio,
            periodos=periodos,
        )

        pesos = [
            (fin - inicio).days + 1
            for _, inicio, fin in intervalos
        ]

        dias_fuera = (
            dias_totales - sum(pesos)
        )

        if dias_fuera:
            pesos.append(dias_fuera)

        partes = repartir_importe_por_pesos(
            importes[contrato],
            pesos,
        )

        for (
            periodo,
            inicio,
            fin,
        ), importe in zip(
            intervalos,
            partes,
        ):
            imputaciones.append(
                ImputacionIRPF(
                    periodo=periodo,
                    importe=_importe_firmado(
                        apunte,
                        importe,
                    ),
                    desde=inicio,
                    hasta=fin,
                    participacion=participacion,
                )
            )

        if dias_fuera:
            importe_fuera += _importe_firmado(
                apunte,
                partes[-1],
            )

    return imputaciones, importe_fuera


def _preparar_gasto(
    *,
    inmueble: Inmueble,
    apunte: ApunteContable,
    anio: int,
    periodos: list["PeriodoIRPF"],
    categorias: dict[str, CategoriaContable],
) -> RepartoIRPF | None:
    """Prepara todas las imputaciones de un apunte contable."""

    desde, hasta = _periodo_gasto(apunte)

    anual = (
        desde == date(anio, 1, 1)
        and hasta == date(anio, 12, 31)
    )

    destinos = destinos_apunte(apunte)

    if destinos is None:
        raise ValueError(
            f"El gasto '{apunte.concepto}' "
            "no dispone de una distribución "
            "completa y coherente."
        )

    imputaciones = []
    importe_fuera = 0

    for unidad, distribucion in destinos:
        partes, fuera = _repartir_destino(
            inmueble=inmueble,
            apunte=apunte,
            unidad=unidad,
            distribucion=distribucion,
            desde=desde,
            hasta=hasta,
            anio=anio,
            periodos=periodos,
        )

        imputaciones.extend(partes)
        importe_fuera += fuera

    imputaciones.sort(
        key=lambda imputacion: (
            imputacion.desde,
            imputacion.periodo.unidad.referencia,
        )
    )

    existe_arrendamiento = any(
        not imputacion.periodo.desalquilado
        for imputacion in imputaciones
    )

    # La sección de repartos justifica los gastos anuales,
    # las distribuciones espaciales y los repartos temporales.
    mostrar = (
        anual
        or apunte.inmueble.tipo == "T"
        or (
            existe_arrendamiento
            and len(imputaciones) > 1
        )
        or importe_fuera != 0
    )

    # Los gastos ordinarios correspondientes únicamente
    # a períodos desalquilados no figuran en el informe.
    if not existe_arrendamiento and not mostrar:
        return None

    categoria = categorias.get(apunte.categoria)

    if categoria is None:
        raise ValueError(
            f"La categoría contable {apunte.categoria} "
            f"del gasto '{apunte.concepto}' "
            "no está definida en el plan contable."
        )

    if categoria.naturaleza != "GASTO":
        raise ValueError(
            f"La categoría contable {apunte.categoria} "
            "no corresponde a un gasto."
        )

    return RepartoIRPF(
        fecha=apunte.fecha,
        concepto=apunte.concepto,
        categoria=categoria.nombre,
        desde=desde,
        hasta=hasta,
        importe_original=_importe_firmado(
            apunte,
            apunte.base,
        ),
        imputaciones=imputaciones,
        importe_fuera_periodos=importe_fuera,
        mostrar=mostrar,
    )


def preparar_gastos_irpf(
    *,
    inmueble: Inmueble,
    anio: int,
    hoy: date,
    periodos: list["PeriodoIRPF"],
    categorias: dict[str, CategoriaContable],
) -> list[RepartoIRPF]:
    """Selecciona y prepara los gastos contables del ejercicio."""

    if anio > hoy.year:
        return []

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

    gastos = []

    for apunte in apuntes:
        gasto = _preparar_gasto(
            inmueble=inmueble,
            apunte=apunte,
            anio=anio,
            periodos=periodos,
            categorias=categorias,
        )

        if gasto is not None:
            gastos.append(gasto)

    return gastos

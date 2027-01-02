"""Implementa la lógica de negocio de los reembolsos de gastos."""

from dataclasses import dataclass
from datetime import date

from contab.conciliacion.services import (
    crear_movimiento_desde_solicitud,
)
from contab.models import (
    ApunteContable,
    Contrato,
    ImputacionContrato,
    MovimientoPrevisto,
    SolicitudReembolso,
    SolicitudReembolsoLinea,
)
from contab.contabilidad.services import (
    GastoRepercutiblePendiente,
    calcular_reparto_contratos_detallado,
)



class ReembolsoError(Exception):
    """Indica que no puede prepararse un reembolso válido."""


@dataclass(frozen=True)
class RepartoEspacialReembolso:
    participacion: int
    importe_base: int
    importe_resultante: int


@dataclass(frozen=True)
class ProrrateoTemporalReembolso:
    dias_totales: int
    dias_contrato: int
    importe_base: int
    importe_resultante: int


@dataclass(frozen=True)
class LineaSolicitudReembolsoPreparada:
    apunte: ApunteContable
    imputacion: ImputacionContrato
    concepto: str
    importe_total: int
    importe_aplicable: int
    reparto_espacial: RepartoEspacialReembolso | None
    prorrateo_temporal: ProrrateoTemporalReembolso | None


@dataclass(frozen=True)
class SolicitudReembolsoPreparada:
    """Describe una solicitud de reembolso todavía no persistida."""

    contrato: Contrato
    lineas: tuple[
        LineaSolicitudReembolsoPreparada,
        ...,
    ]
    total: int


@dataclass(frozen=True)
class ConfirmacionSolicitudReembolso:
    """Agrupa los efectos de confirmar una solicitud de reembolso."""

    solicitud: SolicitudReembolso
    imputaciones: tuple[
        ImputacionContrato,
        ...,
    ]
    movimiento: MovimientoPrevisto | None


@dataclass(frozen=True)
class EliminacionSolicitudReembolso:
    """Agrupa los objetos que deben eliminarse al deshacer una solicitud."""

    solicitud: SolicitudReembolso
    lineas: tuple[
        SolicitudReembolsoLinea,
        ...,
    ]
    imputaciones: tuple[
        ImputacionContrato,
        ...,
    ]
    movimiento: MovimientoPrevisto | None



def _calculo_linea_reembolso(
    gasto: GastoRepercutiblePendiente,
) -> tuple[
    RepartoEspacialReembolso | None,
    ProrrateoTemporalReembolso | None,
]:
    """Obtiene la explicación del cálculo de una línea."""

    apunte = gasto.apunte
    imputacion = gasto.imputacion

    reparto_espacial = None

    if imputacion.distribucion_apunte is not None:
        distribucion = (
            imputacion.distribucion_apunte
        )

        importe_base_temporal = (
            distribucion.total
        )

        inmueble = distribucion.inmueble

        reparto_espacial = (
            RepartoEspacialReembolso(
                participacion=(
                    distribucion.participacion
                ),
                importe_base=apunte.total,
                importe_resultante=(
                    distribucion.total
                ),
            )
        )
    else:
        importe_base_temporal = apunte.total
        inmueble = apunte.inmueble

    reparto, _, dias_totales = (
        calcular_reparto_contratos_detallado(
            inmueble=inmueble,
            importe=importe_base_temporal,
            fecha=apunte.fecha,
            periodo_desde=apunte.periodo_desde,
            periodo_hasta=apunte.periodo_hasta,
            dia_hasta_incluido=apunte.dia_hasta_incluido,
            criterio_reparto=apunte.criterio_reparto,
        )
    )

    parte = next(
        parte
        for parte in reparto
        if parte.contrato is imputacion.contrato
    )

    prorrateo_temporal = None

    if (
        dias_totales is not None
        and parte.dias is not None
        and parte.dias < dias_totales
    ):
        prorrateo_temporal = (
            ProrrateoTemporalReembolso(
                dias_totales=dias_totales,
                dias_contrato=parte.dias,
                importe_base=(
                    importe_base_temporal
                ),
                importe_resultante=(
                    parte.importe
                ),
            )
        )

    return (
        reparto_espacial,
        prorrateo_temporal,
    )


def preparar_gastos_asumidos(
    *,
    contrato: Contrato,
    gastos: list[GastoRepercutiblePendiente],
) -> tuple[ImputacionContrato, ...]:
    """Prepara las imputaciones asumidas por el propietario."""

    if not gastos:
        raise ReembolsoError(
            "Debe seleccionarse al menos un gasto."
        )

    imputaciones: list[ImputacionContrato] = []
    origenes: set[int] = set()

    for gasto in gastos:
        imputacion = gasto.imputacion

        if imputacion.contrato is not contrato:
            raise ReembolsoError(
                "Todos los gastos deben corresponder "
                "al mismo contrato."
            )

        origen = (
            imputacion.apunte
            if imputacion.apunte is not None
            else imputacion.distribucion_apunte
        )

        if origen is None:
            raise ReembolsoError(
                "El gasto no tiene un origen válido."
            )

        identificador_origen = id(origen)

        if identificador_origen in origenes:
            raise ReembolsoError(
                "No puede incluirse dos veces el mismo gasto."
            )

        origenes.add(identificador_origen)
        imputaciones.append(imputacion)

    for imputacion in imputaciones:
        imputacion.asumido_por_propietario = True

    return tuple(imputaciones)


def preparar_restauracion_gasto_asumido(
    imputacion: ImputacionContrato,
) -> ImputacionContrato:
    """Valida la restauración de un gasto asumido."""

    if not imputacion.asumido_por_propietario:
        raise ReembolsoError(
            "El gasto no ha sido asumido por el propietario."
        )

    return imputacion


def preparar_solicitud_reembolso(
    *,
    contrato: Contrato,
    gastos: list[GastoRepercutiblePendiente],
) -> SolicitudReembolsoPreparada:
    """Prepara una solicitud a partir de gastos pendientes seleccionados."""

    if not gastos:
        raise ReembolsoError(
            "Debe seleccionarse al menos un gasto."
        )

    lineas: list[
        LineaSolicitudReembolsoPreparada
    ] = []

    origenes: set[int] = set()
    total = 0

    for gasto in gastos:
        imputacion = gasto.imputacion

        if imputacion.contrato is not contrato:
            raise ReembolsoError(
                "Todos los gastos deben corresponder "
                "al mismo contrato."
            )

        origen = (
            imputacion.apunte
            if imputacion.apunte is not None
            else imputacion.distribucion_apunte
        )

        if origen is None:
            raise ReembolsoError(
                "El gasto no tiene un origen válido."
            )

        identificador_origen = id(origen)

        if identificador_origen in origenes:
            raise ReembolsoError(
                "No puede incluirse dos veces el mismo gasto."
            )

        origenes.add(identificador_origen)

        reparto_espacial, prorrateo_temporal = (
            _calculo_linea_reembolso(
                gasto
            )
        )

        signo = (
            -1
            if gasto.apunte.importe_negativo
            else 1
        )

        importe_total = signo * gasto.apunte.total
        importe_aplicable = signo * imputacion.importe

        lineas.append(
            LineaSolicitudReembolsoPreparada(
                apunte=gasto.apunte,
                imputacion=imputacion,
                concepto=gasto.apunte.concepto,
                importe_total=importe_total,
                importe_aplicable=importe_aplicable,
                reparto_espacial=reparto_espacial,
                prorrateo_temporal=prorrateo_temporal,
            )
        )

        total += importe_aplicable

    return SolicitudReembolsoPreparada(
        contrato=contrato,
        lineas=tuple(lineas),
        total=total,
    )


def confirmar_solicitud_reembolso(
    *,
    preparada: SolicitudReembolsoPreparada,
    fecha_envio: date,
) -> ConfirmacionSolicitudReembolso:
    """Prepara los efectos de marcar una solicitud como enviada."""

    contrato = preparada.contrato

    solicitud = SolicitudReembolso(
        contrato=contrato,
        fecha_envio=fecha_envio,
    )

    imputaciones: list[
        ImputacionContrato
    ] = []

    for linea in preparada.lineas:
        imputacion = linea.imputacion

        if imputacion.contrato is not contrato:
            raise ReembolsoError(
                "Todos los gastos deben corresponder "
                "al contrato de la solicitud."
            )

        solicitud.lineas.append(
            SolicitudReembolsoLinea(
                apunte=imputacion.apunte,
                distribucion_apunte=(
                    imputacion.distribucion_apunte
                ),
                concepto=linea.concepto,
                importe=abs(linea.importe_aplicable),
            )
        )

        imputaciones.append(
            imputacion
        )

    movimiento = None

    if preparada.total != 0:
        contraparte = " / ".join(
            titular.inquilino.nombre
            for titular in sorted(
                contrato.titulares,
                key=lambda titular: titular.orden,
            )
        )

        naturaleza = (
            "INGRESO"
            if preparada.total > 0
            else "GASTO"
        )

        movimiento = crear_movimiento_desde_solicitud(
            solicitud=solicitud,
            naturaleza=naturaleza,
            concepto=(
                f"Reembolso. {preparada.lineas[0].concepto}"
                if len(preparada.lineas) == 1
                else (
                    "Reembolso. " + ", ".join(
                        linea.concepto
                        for linea in preparada.lineas
                    )
                    if len(preparada.lineas) == 2
                    else (
                        f"Reembolso. "
                        f"{len(preparada.lineas)} gastos"
                    )
                )
            ),
            importe_esperado=abs(preparada.total),
            contraparte=contraparte,
        )

        movimiento.solicitud_reembolso = solicitud

    return ConfirmacionSolicitudReembolso(
        solicitud=solicitud,
        imputaciones=tuple(imputaciones),
        movimiento=movimiento,
    )


def preparar_eliminacion_solicitud_reembolso(
    solicitud: SolicitudReembolso,
) -> EliminacionSolicitudReembolso:
    """Valida y prepara los efectos de deshacer una solicitud."""

    movimiento = solicitud.movimiento_previsto

    if movimiento is None:
        if not solicitud.lineas or solicitud.total != 0:
            raise ReembolsoError(
                "La solicitud no tiene movimiento previsto asociado."
            )

    elif movimiento.estado not in {
        "PENDIENTE",
        "CANCELADO",
    }:
        if movimiento.estado == "PARCIAL":
            raise ReembolsoError(
                "No puede eliminarse una solicitud con un "
                "movimiento parcialmente conciliado."
            )

        if movimiento.estado == "CONCILIADO":
            raise ReembolsoError(
                "No puede eliminarse una solicitud con un "
                "movimiento conciliado."
            )

        raise ReembolsoError(
            "El estado del movimiento previsto no permite "
            "eliminar la solicitud."
        )

    lineas = tuple(
        solicitud.lineas
    )

    imputaciones: list[
        ImputacionContrato
    ] = []

    for linea in lineas:
        if linea.apunte is not None:
            candidatos = (
                linea.apunte.imputaciones_contrato
            )
        else:
            candidatos = (
                linea.distribucion_apunte
                .imputaciones_contrato
            )

        imputacion = next(
            (
                candidata
                for candidata in candidatos
                if candidata.contrato is solicitud.contrato
            ),
            None,
        )

        if imputacion is None:
            raise ReembolsoError(
                "La solicitud no tiene la imputación "
                "de contrato esperada."
            )

        imputaciones.append(
            imputacion
        )

    return EliminacionSolicitudReembolso(
        solicitud=solicitud,
        lineas=lineas,
        imputaciones=tuple(imputaciones),
        movimiento=movimiento,
    )



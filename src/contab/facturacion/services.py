"""Implementa la lógica de negocio relacionada con la facturación."""

from datetime import date
from dataclasses import dataclass
from sqlalchemy import select
from sqlalchemy.orm import Session

from contab.calculos import redondear_division
from contab.config import CategoriaContable
from contab.conciliacion.services import (
    buscar_movimiento_alquiler,
)
from contab.contabilidad.services import (
    preparar_imputaciones_contrato,
    preparar_registro_contable,
)
from contab.models import (
    ApunteContable,
    Contrato,
    Factura,
    FacturaDestinatario,
    FacturaLinea,
    ImputacionContrato,
    MovimientoPrevisto,
    RentaContrato,
    RevisionRenta,
)
from contab.contratos.services import (
    carencia_vigente,
    renta_facturable,
)
from contab.formato import (
    nombre_mes,
    periodo_a_texto_largo,
)


class CalculoFacturaError(Exception):
    """Indica que no puede obtenerse un cálculo válido de factura."""

class FacturacionError(Exception):
    """Indica que no puede generarse una factura válida."""



@dataclass
class TitularDocumentoFactura:
    nombre: str
    nif: str

@dataclass
class LineaFacturaPreparada:
    concepto: str
    importe: int
    imputacion_facturable: ImputacionContrato | None = None
    referencia_facturable: str | None = None

@dataclass
class LineaFacturaEditada:
    concepto: str
    importe: int
    referencia_facturable: str | None = None

@dataclass
class FacturaEditada:
    lineas: list[LineaFacturaEditada]
    notas: list[str]
    iva_porcentaje: int
    retencion_porcentaje: int
    base: int
    iva_importe: int
    retencion_importe: int
    total: int

@dataclass(frozen=True)
class CalculoFactura:
    """Contiene los importes resultantes del cálculo de una factura."""

    base: int
    iva_importe: int
    retencion_importe: int
    total: int

@dataclass(frozen=True)
class RepercusionGasto:
    """Describe un gasto que debe repercutirse como línea de factura."""

    concepto: str
    importe: int

@dataclass(frozen=True)
class GastoFacturablePendiente:
    """Describe una parte pendiente de incorporar a una factura."""

    apunte: ApunteContable
    imputacion: ImputacionContrato

@dataclass(frozen=True)
class FacturaPreparada:
    """Datos calculados de una factura pendiente de emisión."""

    contrato: Contrato
    inmueble: object
    referencia_inmueble: str
    descripcion_inmueble: str
    destinatario_nombre: str
    destinatario_nif: str
    direccion_facturacion: str
    codigo_postal_facturacion: str | None
    poblacion_facturacion: str
    provincia_facturacion: str
    lineas: tuple[LineaFacturaPreparada, ...]
    notas: tuple[str, ...]
    base: int
    iva_importe: int
    retencion_importe: int
    total: int
    factura: Factura | None
    numero_factura: str
    revision: RevisionRenta | None
    revision_estado: str | None

@dataclass(frozen=True)
class LocalEnCarenciaPreparado:
    """Datos visibles de un contrato facturable todavía en carencia."""

    contrato: Contrato
    inmueble: object
    destinatario_nombre: str
    proximo_periodo_facturacion: date

@dataclass(frozen=True)
class EliminacionFactura:
    """Elementos asociados que deben eliminarse con una factura."""

    factura: Factura
    apunte: ApunteContable
    movimiento: MovimientoPrevisto

@dataclass(frozen=True)
class IngresoPreparado:
    """Datos calculados de un ingreso que no genera factura."""

    contrato: Contrato
    inmueble: object
    destinatario_nombre: str
    importe: int
    movimiento: MovimientoPrevisto | None

@dataclass(frozen=True)
class PreparacionPeriodo:
    """Datos preparados para la facturación de un período."""

    periodo: date
    fecha_emision: date
    locales: tuple[FacturaPreparada, ...]
    locales_en_carencia: tuple[LocalEnCarenciaPreparado, ...]
    otros: tuple[IngresoPreparado, ...]

@dataclass
class DestinatarioDocumentoFactura:
    titulares: list[TitularDocumentoFactura]
    direccion: str
    codigo_postal: str | None
    poblacion: str
    provincia: str

@dataclass
class DatosDocumentoFactura:
    titulo: str
    referencia_inmueble: str
    numero: str
    periodo: date
    fecha_emision: date
    destinatario: DestinatarioDocumentoFactura
    lineas: list[LineaFacturaPreparada]
    base: int
    iva_porcentaje: int
    iva_importe: int
    retencion_porcentaje: int
    retencion_importe: int
    total: int
    notas: list[str]

@dataclass(frozen=True)
class RevisionContratoPreparada:
    """Resume las revisiones relevantes de un contrato activo."""
    contrato: Contrato
    ultima_revision: RevisionRenta | None
    proxima_revision: RevisionRenta | None
    situacion_proxima: str | None
    ultima_revision_reabrible: bool

@dataclass(frozen=True)
class PreparacionRevisionesRenta:
    """Agrupa las revisiones de renta de los contratos activos."""
    locales: tuple[RevisionContratoPreparada, ...]
    otros: tuple[RevisionContratoPreparada, ...]

@dataclass(frozen=True)
class ReaperturaRevision:
    """Agrupa los objetos que deben deshacerse al reabrir una revisión."""

    revision: RevisionRenta
    renta: RentaContrato
    siguiente_revision: RevisionRenta



def _concepto_alquiler_mensual(
    concepto: str,
    periodo: date,
) -> str:
    """Particulariza el concepto del alquiler con su mes y año."""

    concepto = concepto.rstrip(".")

    return f"{concepto}. {periodo_a_texto_largo(periodo)}"


def _ultimo_dia_mes(periodo: date) -> date:
    """Devuelve el último día del mes de un período."""

    if periodo.month == 12:
        siguiente_mes = date(periodo.year + 1, 1, 1)
    else:
        siguiente_mes = date(
            periodo.year,
            periodo.month + 1,
            1,
        )

    return date.fromordinal(
        siguiente_mes.toordinal() - 1
    )


def _primer_dia_mes_siguiente(fecha: date) -> date:
    """Devuelve el primer día del mes posterior a una fecha."""

    if fecha.month == 12:
        return date(
            fecha.year + 1,
            1,
            1,
        )

    return date(
        fecha.year,
        fecha.month + 1,
        1,
    )


def _movimiento_ingreso_periodo(
    contrato: Contrato,
    periodo: date,
) -> MovimientoPrevisto | None:
    """Busca el movimiento de un alquiler ya contabilizado en el período."""

    return buscar_movimiento_alquiler(
        contrato,
        periodo,
        _ultimo_dia_mes(periodo),
    )


def _descripcion_indice_revision(
    metodo: str,
) -> str:
    """Devuelve la descripción del índice usado para revisar la renta."""

    if metodo == "IPC_NACIONAL":
        return "IPC General de Precios al Consumo"

    if metodo == "IPC_AUTONOMICO":
        return "IPC General de la Comunidad de Madrid"

    if metodo == "IRAV":
        return "Indice de Referencia de Arrendamientos de Vivienda"

    raise FacturacionError(
        f"Método de revisión no reconocido: {metodo}."
    )


def _diferencia_revision_aplicada(
    contrato: Contrato,
    revision: RevisionRenta,
) -> int:
    """Calcula la diferencia de renta correspondiente a una revisión."""

    rentas = sorted(
        contrato.rentas,
        key=lambda renta: renta.fecha_desde,
    )

    indice_revision = next(
        (
            indice
            for indice, renta in enumerate(rentas)
            if renta.fecha_desde == revision.fecha_prevista
        ),
        None,
    )

    if indice_revision is None or indice_revision == 0:
        return 0

    renta_nueva = rentas[indice_revision].importe
    renta_anterior = rentas[indice_revision - 1].importe

    return renta_nueva - renta_anterior


def _referencia_imputacion_facturable(
    imputacion: ImputacionContrato,
) -> str:
    """Devuelve una referencia estable al origen de una imputación."""

    if imputacion.apunte is not None:
        return f"apunte:{imputacion.apunte.id}"

    distribucion = imputacion.distribucion_apunte

    if distribucion is None:
        raise FacturacionError(
            "La imputación facturable no tiene un origen válido."
        )

    return f"distribucion:{distribucion.id}"




def reabrir_revision_renta(
    reapertura: ReaperturaRevision,
) -> None:
    """Devuelve una revisión aplicada al estado previo a su resolución."""

    reapertura.revision.estado = "PENDIENTE"
    reapertura.revision.porcentaje_aplicado = None
    reapertura.revision.fecha_resolucion = None


def situacion_revision(
    contrato: Contrato,
    periodo: date,
) -> tuple[RevisionRenta | None, str | None]:
    """Obtiene la revisión y su situación en el período."""

    if periodo.month == 12:
        siguiente_mes = date(
            periodo.year + 1,
            1,
            1,
        )
    else:
        siguiente_mes = date(
            periodo.year,
            periodo.month + 1,
            1,
        )

    if periodo.month == 1:
        mes_anterior = date(
            periodo.year - 1,
            12,
            1,
        )
    else:
        mes_anterior = date(
            periodo.year,
            periodo.month - 1,
            1,
        )

    # Una revisión aplicada el mes anterior debe reflejarse
    # en la factura de este mes.
    for revision in contrato.revisiones_renta:
        if (
            revision.estado == "APLICADA"
            and revision.fecha_prevista.year == mes_anterior.year
            and revision.fecha_prevista.month == mes_anterior.month
        ):
            return revision, "APLICADA"

    for revision in contrato.revisiones_renta:
        if revision.estado != "PENDIENTE":
            continue

        if revision.fecha_prevista < periodo:
            return revision, "PENDIENTE"

        if (
            revision.fecha_prevista.year == periodo.year
            and revision.fecha_prevista.month == periodo.month
        ):
            return revision, "ESPERANDO_INDICE"

        if (
            revision.fecha_prevista.year == siguiente_mes.year
            and revision.fecha_prevista.month == siguiente_mes.month
        ):
            return revision, "AVISO"

    return None, None


def siguiente_numero_factura(
    contrato: Contrato,
    anio: int,
) -> tuple[int, str]:
    """Calcula la siguiente secuencia y número de factura del inmueble."""
    inmueble = contrato.inmueble

    secuencias = [
        factura.numero_secuencia
        for contrato_inmueble in inmueble.contratos
        for factura in contrato_inmueble.facturas
        if factura.anio == anio
    ]

    secuencia = max(secuencias, default=0) + 1

    numero = (
        f"{secuencia:02d}/"
        f"{anio}"
        f"{inmueble.codigo_facturacion}"
    )

    return secuencia, numero


def calcular_importes_factura(
    importes: list[int],
    iva_porcentaje: int,
    retencion_porcentaje: int,
    *,
    permitir_negativos: bool = False,
) -> CalculoFactura:
    """Calcula base, IVA, retención y total de una factura.

    Los resultados negativos solo se permiten expresamente
    durante la preparación provisional de facturas.
    """

    if iva_porcentaje < 0:
        raise CalculoFacturaError(
            "El porcentaje de IVA no puede ser negativo."
        )

    if retencion_porcentaje < 0:
        raise CalculoFacturaError(
            "El porcentaje de retención no puede ser negativo."
        )

    base = sum(importes)

    if base < 0 and not permitir_negativos:
        raise CalculoFacturaError(
            "Las líneas de factura no pueden producir "
            "una base negativa."
        )

    iva_importe = redondear_division(
        base * iva_porcentaje,
        10000,
    )

    retencion_importe = redondear_division(
        base * retencion_porcentaje,
        10000,
    )

    total = base + iva_importe - retencion_importe

    if total < 0 and not permitir_negativos:
        raise CalculoFacturaError(
            "El cálculo produce un total de factura negativo."
        )

    return CalculoFactura(
        base=base,
        iva_importe=iva_importe,
        retencion_importe=retencion_importe,
        total=total,
    )


def componer_destinatario(
    contrato: Contrato,
) -> tuple[str, str]:
    """Compone nombre y NIF de los titulares de un contrato."""

    titulares = sorted(
        contrato.titulares,
        key=lambda titular: titular.orden,
    )

    if not titulares:
        raise FacturacionError(
            "El contrato debe tener al menos un titular."
        )

    nombre = " / ".join(
        titular.inquilino.nombre
        for titular in titulares
    )
    nif = " / ".join(
        titular.inquilino.nif
        for titular in titulares
    )

    return nombre, nif


def crear_factura(
    contrato: Contrato,
    periodo: date,
    fecha_emision: date,
    ruta_pdf: str = "",
    revision_renta: RevisionRenta | None = None,
    diferencia_revision: int = 0,
    aviso_revision: str | None = None,
    repercusiones: list[RepercusionGasto] | None = None,
    factura_editada: FacturaEditada | None = None,
) -> Factura:
    """Prepara una factura ordinaria mensual sin persistirla."""
    if periodo.day != 1:
        raise FacturacionError(
            "El periodo facturado debe corresponder al día 1 del mes."
        )

    if periodo < contrato.fecha_inicio_facturacion:
        raise FacturacionError(
            "No puede facturarse un periodo anterior al inicio de facturación."
        )

    secuencia, numero = siguiente_numero_factura(
        contrato,
        periodo.year,
    )

    importe_renta = renta_facturable(
        contrato,
        periodo,
    )

    linea_renta = FacturaLinea(
        orden=1,
        concepto=contrato.concepto_factura,
        importe=importe_renta,
    )
    lineas = [linea_renta]

    if diferencia_revision != 0:
        if revision_renta is None:
            raise FacturacionError(
                "Una diferencia de revisión debe estar vinculada a una revisión."
            )

        lineas.append(
            FacturaLinea(
                orden=2,
                concepto="Diferencia de revisión de renta",
                importe=diferencia_revision,
            )
        )

    if repercusiones:
        for repercusion in repercusiones:
            if repercusion.importe < 0:
                raise FacturacionError(
                    "El importe de un gasto repercutido no puede ser negativo."
                )

            if not repercusion.concepto.strip():
                raise FacturacionError(
                    "Todo gasto repercutido debe tener un concepto."
                )

            lineas.append(
                FacturaLinea(
                    orden=len(lineas) + 1,
                    concepto=repercusion.concepto,
                    importe=repercusion.importe,
                )
            )

    if factura_editada is not None:
        lineas = [
            FacturaLinea(
                orden=orden,
                concepto=linea.concepto,
                importe=linea.importe,
            )
            for orden, linea in enumerate(
                factura_editada.lineas,
                start=1,
            )
        ]

        iva_porcentaje = factura_editada.iva_porcentaje
        retencion_porcentaje = (
            factura_editada.retencion_porcentaje
        )
    else:
        iva_porcentaje = contrato.iva_porcentaje
        retencion_porcentaje = contrato.retencion_porcentaje

    calculo = calcular_importes_factura(
        importes=[
            linea.importe
            for linea in lineas
        ],
        iva_porcentaje=iva_porcentaje,
        retencion_porcentaje=retencion_porcentaje,
    )

    factura = Factura(
        contrato=contrato,
        numero_secuencia=secuencia,
        anio=periodo.year,
        numero_factura=numero,
        referencia_inmueble=contrato.inmueble.referencia,
        descripcion_inmueble=contrato.inmueble.descripcion,
        direccion_facturacion=contrato.direccion_facturacion,
        codigo_postal_facturacion=contrato.codigo_postal_facturacion,
        poblacion_facturacion=contrato.poblacion_facturacion,
        provincia_facturacion=contrato.provincia_facturacion,
        fecha_emision=fecha_emision,
        periodo=periodo,
        base=calculo.base,
        iva_porcentaje=iva_porcentaje,
        iva_importe=calculo.iva_importe,
        retencion_porcentaje=retencion_porcentaje,
        retencion_importe=calculo.retencion_importe,
        total=calculo.total,
        ruta_pdf=ruta_pdf,
        revision_renta=revision_renta,
        aviso_revision=aviso_revision,
        estado="EMITIDA",
        notas=(
            "\n".join(factura_editada.notas)
            if factura_editada is not None
            and factura_editada.notas
            else None
        ),
    )

    factura.destinatarios.extend(
        [
            FacturaDestinatario(
                orden=titular.orden,
                nombre=titular.inquilino.nombre,
                nif=titular.inquilino.nif,
            )
            for titular in sorted(
                contrato.titulares,
                key=lambda titular: titular.orden,
            )
        ]
    )

    factura.lineas.extend(lineas)

    return factura


def preparar_registro_contable_factura(
    *,
    factura: Factura,
    categorias: dict[str, CategoriaContable],
) -> tuple[ApunteContable, MovimientoPrevisto]:
    """Prepara el apunte y movimiento previsto de una factura."""

    contrato = factura.contrato

    tercero_nombre, tercero_nif = componer_destinatario(
        contrato
    )

    periodo_desde = factura.periodo
    periodo_hasta = _ultimo_dia_mes(periodo_desde)

    registro = preparar_registro_contable(
        inmueble=contrato.inmueble,
        categorias=categorias,
        contrato=contrato,
        fecha_prevista_desde=periodo_desde,
        fecha_prevista_hasta=periodo_hasta,
        fecha=factura.fecha_emision,
        naturaleza="INGRESO",
        categoria="ING_INGRESOS",
        subcategoria="ALQUILERES",
        concepto=_concepto_alquiler_mensual(
            contrato.concepto_factura,
            periodo_desde,
        ),
        base=factura.base,
        iva_importe=factura.iva_importe,
        retencion_importe=factura.retencion_importe,
        tercero_nombre=tercero_nombre,
        tercero_nif=tercero_nif,
        referencia_documento=factura.numero_factura,
        periodo_desde=periodo_desde,
        periodo_hasta=periodo_hasta,
        dia_hasta_incluido=True,
    )

    return registro.apunte, registro.movimiento_previsto


def contabilizar_ingreso_sin_factura(
    *,
    contrato: Contrato,
    periodo: date,
    fecha: date,
    categorias: dict[str, CategoriaContable],
) -> tuple[ApunteContable, MovimientoPrevisto]:
    """Prepara el apunte y cobro previsto de un alquiler sin factura."""

    if periodo.day != 1:
        raise FacturacionError(
            "El periodo debe corresponder al día 1 del mes."
        )

    if _movimiento_ingreso_periodo(contrato, periodo) is not None:
        raise FacturacionError(
            "El ingreso de este contrato y período ya está contabilizado."
        )

    importe = renta_facturable(
        contrato,
        max(periodo, contrato.fecha_inicio),
    )

    tercero_nombre, tercero_nif = componer_destinatario(
        contrato
    )

    periodo_hasta = _ultimo_dia_mes(periodo)

    registro = preparar_registro_contable(
        inmueble=contrato.inmueble,
        categorias=categorias,
        contrato=contrato,
        fecha_prevista_desde=periodo,
        fecha_prevista_hasta=periodo_hasta,
        fecha=fecha,
        naturaleza="INGRESO",
        categoria="ING_INGRESOS",
        subcategoria="ALQUILERES",
        concepto=_concepto_alquiler_mensual(
            contrato.concepto_factura,
            periodo,
        ),
        base=importe,
        iva_importe=0,
        retencion_importe=0,
        tercero_nombre=tercero_nombre,
        tercero_nif=tercero_nif,
        referencia_documento="",
        periodo_desde=periodo,
        periodo_hasta=periodo_hasta,
        dia_hasta_incluido=True,
    )

    return registro.apunte, registro.movimiento_previsto


def preparar_periodo_facturacion(
    session: Session,
    *,
    contratos: list[Contrato],
    periodo: date,
    fecha_emision: date,
) -> PreparacionPeriodo:
    """Prepara los ingresos de alquiler correspondientes a un período."""

    if periodo.day != 1:
        raise FacturacionError(
            "El periodo debe corresponder al día 1 del mes."
        )

    ultimo_dia = _ultimo_dia_mes(periodo)

    locales = []
    locales_en_carencia = []
    otros = []

    for contrato in contratos:
        if contrato.fecha_inicio > ultimo_dia:
            continue

        if (
            contrato.fecha_fin is not None
            and contrato.fecha_fin < periodo
        ):
            continue

        fecha_renta = max(
            periodo,
            contrato.fecha_inicio,
        )

        if contrato.genera_factura:
            if periodo < contrato.fecha_inicio_facturacion:
                destinatario_nombre, _ = componer_destinatario(
                    contrato
                )

                locales_en_carencia.append(
                    LocalEnCarenciaPreparado(
                        contrato=contrato,
                        inmueble=contrato.inmueble,
                        destinatario_nombre=destinatario_nombre,
                        proximo_periodo_facturacion=(
                            contrato.fecha_inicio_facturacion
                        ),
                    )
                )
                continue

            carencia = carencia_vigente(
                contrato,
                periodo,
            )

            if carencia is not None:
                destinatario_nombre, _ = componer_destinatario(
                    contrato
                )

                locales_en_carencia.append(
                    LocalEnCarenciaPreparado(
                        contrato=contrato,
                        inmueble=contrato.inmueble,
                        destinatario_nombre=destinatario_nombre,
                        proximo_periodo_facturacion=(
                            _primer_dia_mes_siguiente(
                                carencia.fecha_hasta
                            )
                        ),
                    )
                )
                continue

            revision, revision_estado = situacion_revision(
                contrato,
                periodo,
            )

            factura = next(
                (
                    factura
                    for factura in contrato.facturas
                    if factura.periodo == periodo
                ),
                None,
            )

            if factura is None:
                _, numero_factura = siguiente_numero_factura(contrato, periodo.year)

                importe_renta = renta_facturable(
                    contrato,
                    fecha_renta,
                )

                lineas = [
                    LineaFacturaPreparada(
                        concepto=_concepto_alquiler_mensual(
                            contrato.concepto_factura,
                            periodo,
                        ),
                        importe=importe_renta,
                    )
                ]

                gastos_facturables = (
                    buscar_gastos_facturables_pendientes(
                        session,
                        contrato=contrato,
                    )
                )

                for gasto in gastos_facturables:
                    importe = (
                        -gasto.imputacion.importe
                        if gasto.apunte.importe_negativo
                        else gasto.imputacion.importe
                    )

                    lineas.append(
                        LineaFacturaPreparada(
                            concepto=gasto.apunte.concepto,
                            importe=importe,
                            imputacion_facturable=gasto.imputacion,
                            referencia_facturable=(
                                _referencia_imputacion_facturable(
                                    gasto.imputacion
                                )
                            ),
                        )
                    )

                if (revision is not None
                    and revision_estado == "APLICADA"
                ):
                    diferencia_revision = _diferencia_revision_aplicada(
                        contrato,
                        revision,
                    )

                    if diferencia_revision != 0:
                        lineas.append(
                            LineaFacturaPreparada(
                                concepto=(
                                    f"Atrasos de "
                                    f"{nombre_mes(revision.fecha_prevista).capitalize()} "
                                    f"{revision.fecha_prevista.year} por actualización de renta"
                                ),
                                importe=diferencia_revision,
                            )
                        )

                calculo = calcular_importes_factura(
                    importes=[
                        linea.importe
                        for linea in lineas
                    ],
                    iva_porcentaje=contrato.iva_porcentaje,
                    retencion_porcentaje=contrato.retencion_porcentaje,
                    permitir_negativos=True,
                )

                lineas = tuple(lineas)

                base = calculo.base
                iva_importe = calculo.iva_importe
                retencion_importe = calculo.retencion_importe
                total = calculo.total

                referencia_inmueble = contrato.inmueble.referencia
                descripcion_inmueble = contrato.inmueble.descripcion

                destinatario_nombre, destinatario_nif = (
                    componer_destinatario(contrato)
                )

                direccion_facturacion = (
                    contrato.direccion_facturacion
                )
                codigo_postal_facturacion = (
                    contrato.codigo_postal_facturacion
                )
                poblacion_facturacion = (
                    contrato.poblacion_facturacion
                )
                provincia_facturacion = (
                    contrato.provincia_facturacion
                )

            else:
                numero_factura = factura.numero_factura
                lineas = tuple(
                    LineaFacturaPreparada(
                        concepto=linea.concepto,
                        importe=linea.importe,
                    )
                    for linea in factura.lineas
                )
                base = factura.base
                iva_importe = factura.iva_importe
                retencion_importe = factura.retencion_importe
                total = factura.total

                referencia_inmueble = factura.referencia_inmueble
                descripcion_inmueble = factura.descripcion_inmueble

                destinatarios = sorted(
                    factura.destinatarios,
                    key=lambda destinatario: destinatario.orden,
                )

                destinatario_nombre = " / ".join(
                    destinatario.nombre
                    for destinatario in destinatarios
                )

                destinatario_nif = " / ".join(
                    destinatario.nif
                    for destinatario in destinatarios
                )

                direccion_facturacion = (
                    factura.direccion_facturacion
                )
                codigo_postal_facturacion = (
                    factura.codigo_postal_facturacion
                )
                poblacion_facturacion = (
                    factura.poblacion_facturacion
                )
                provincia_facturacion = (
                    factura.provincia_facturacion
                )


            notas = notas_automaticas_factura(
                retencion_porcentaje=contrato.retencion_porcentaje,
                revision=revision,
                revision_estado=revision_estado,
            )

            locales.append(
                FacturaPreparada(
                    contrato=contrato,
                    inmueble=contrato.inmueble,
                    referencia_inmueble=referencia_inmueble,
                    descripcion_inmueble=descripcion_inmueble,
                    factura=factura,
                    destinatario_nombre=destinatario_nombre,
                    destinatario_nif=destinatario_nif,
                    direccion_facturacion=direccion_facturacion,
                    codigo_postal_facturacion=codigo_postal_facturacion,
                    poblacion_facturacion=poblacion_facturacion,
                    provincia_facturacion=provincia_facturacion,
                    lineas=lineas,
                    notas=tuple(notas),
                    base=base,
                    iva_importe=iva_importe,
                    retencion_importe=retencion_importe,
                    total=total,
                    numero_factura=numero_factura,
                    revision=revision,
                    revision_estado=revision_estado,
                )
            )
        else:
            destinatario_nombre, _ = componer_destinatario(
                contrato
            )

            movimiento = _movimiento_ingreso_periodo(
                contrato,
                periodo,
            )

            otros.append(
                IngresoPreparado(
                    contrato=contrato,
                    inmueble=contrato.inmueble,
                    destinatario_nombre=destinatario_nombre,
                    importe=renta_facturable(
                        contrato,
                        fecha_renta,
                    ),
                    movimiento=movimiento,
                )
            )

    return PreparacionPeriodo(
        periodo=periodo,
        fecha_emision=fecha_emision,
        locales=tuple(
            sorted(
                locales,
                key=lambda local: local.inmueble.referencia,
            )
        ),
        locales_en_carencia=tuple(
            sorted(
                locales_en_carencia,
                key=lambda local: local.inmueble.referencia,
            )
        ),
        otros=tuple(
            sorted(
                otros,
                key=lambda otro: otro.inmueble.referencia,
            )
        ),
    )



def emitir_factura(
    *,
    contrato: Contrato,
    periodo: date,
    fecha_emision: date,
    categorias: dict[str, CategoriaContable],
    factura_editada: FacturaEditada | None = None,
    lineas_preparadas: tuple[LineaFacturaPreparada, ...] = (),
) -> tuple[Factura, ApunteContable, MovimientoPrevisto]:
    """Prepara la emisión completa de una factura sin persistirla."""

    if any(
        factura.periodo == periodo
        for factura in contrato.facturas
    ):
        raise FacturacionError(
            "Ya existe una factura para este contrato y período."
        )

    # Identificar las imputaciones facturables disponibles.
    originales_facturables = {
        linea.referencia_facturable: linea
        for linea in lineas_preparadas
        if linea.referencia_facturable is not None
    }

    if factura_editada is not None:
        referencias_utilizadas = set()

        for linea in factura_editada.lineas:
            referencia = linea.referencia_facturable

            if referencia is None:
                continue

            if referencia in referencias_utilizadas:
                raise FacturacionError(
                    "Un gasto no puede aparecer dos veces "
                    "en la misma factura."
                )

            referencias_utilizadas.add(referencia)

            original = originales_facturables.get(referencia)

            if original is None:
                raise FacturacionError(
                    "La línea automática de factura no es válida."
                )

            if linea.importe != original.importe:
                raise FacturacionError(
                    "No puede modificarse el importe de un gasto "
                    "añadido automáticamente a la factura."
                )

            if original.imputacion_facturable is None:
                raise FacturacionError(
                    "La línea facturable no tiene una imputación."
                )

    revision, revision_estado = situacion_revision(
        contrato,
        periodo,
    )

    factura = crear_factura(
        contrato=contrato,
        periodo=periodo,
        fecha_emision=fecha_emision,
        revision_renta=revision,
        aviso_revision=revision_estado,
        factura_editada=factura_editada,
    )

    # Vincular cada línea facturable a una nueva imputación
    # que se guardará junto con la factura.
    if factura_editada is not None:
        for linea_editada, linea_factura in zip(
            factura_editada.lineas,
            factura.lineas,
        ):
            referencia = linea_editada.referencia_facturable

            if referencia is None:
                continue

            original = originales_facturables[referencia]
            imputacion_original = original.imputacion_facturable

            imputacion = ImputacionContrato(
                apunte_id=imputacion_original.apunte_id,
                distribucion_apunte_id=(
                    imputacion_original.distribucion_apunte_id
                ),
                contrato_id=contrato.id,
                base=imputacion_original.base,
                iva_importe=imputacion_original.iva_importe,
                retencion_importe=(
                    imputacion_original.retencion_importe
                ),
                importe=imputacion_original.importe,
            )

            linea_factura.imputacion_facturable = imputacion

    apunte, movimiento = preparar_registro_contable_factura(
        factura=factura,
        categorias=categorias,
    )

    factura.apunte_contable = apunte

    return factura, apunte, movimiento


def preparar_datos_documento_factura(
    factura: FacturaPreparada,
    factura_editada: FacturaEditada,
    periodo: date,
    fecha_emision: date,
) -> DatosDocumentoFactura:
    """Prepara los datos necesarios para renderizar una factura."""

    notas = list(factura_editada.notas)

    if factura.factura is not None:
        titulares = [
            TitularDocumentoFactura(
                nombre=destinatario.nombre,
                nif=destinatario.nif,
            )
            for destinatario in sorted(
                factura.factura.destinatarios,
                key=lambda destinatario: destinatario.orden,
            )
        ]
    else:
        titulares = [
            TitularDocumentoFactura(
                nombre=titular.inquilino.nombre,
                nif=titular.inquilino.nif,
            )
            for titular in sorted(
                factura.contrato.titulares,
                key=lambda titular: titular.orden,
            )
        ]

    return DatosDocumentoFactura(
        titulo=factura.descripcion_inmueble,
        referencia_inmueble=factura.referencia_inmueble,
        numero=factura.numero_factura,
        periodo=periodo,
        fecha_emision=fecha_emision,
        destinatario=DestinatarioDocumentoFactura(
            titulares=titulares,
            direccion=factura.direccion_facturacion,
            codigo_postal=factura.codigo_postal_facturacion,
            poblacion=factura.poblacion_facturacion,
            provincia=factura.provincia_facturacion,
        ),
        lineas=[
            LineaFacturaPreparada(
                concepto=linea.concepto,
                importe=linea.importe,
                referencia_facturable=linea.referencia_facturable,
            )
            for linea in factura_editada.lineas
        ],
        base=factura_editada.base,
        iva_porcentaje=(
            factura_editada.iva_porcentaje
        ),
        iva_importe=factura_editada.iva_importe,
        retencion_porcentaje=(
            factura_editada.retencion_porcentaje
        ),
        retencion_importe=(
            factura_editada.retencion_importe
        ),
        total=factura_editada.total,
        notas=notas,
    )


def notas_revision_factura(
    revision: RevisionRenta | None,
    revision_estado: str | None,
) -> list[str]:
    """Genera las notas automáticas asociadas a una revisión de renta."""

    if revision is None:
        return []

    indice = _descripcion_indice_revision(
        revision.metodo
    )
    mes = nombre_mes(revision.fecha_prevista)

    if revision_estado == "AVISO":
        return [
            (
                "Según lo estipulado en el contrato, el próximo "
                f"mes de {mes} corresponde actualizar el alquiler "
                "conforme a la variación experimentada por el "
                f"{indice} en los últimos doce meses."
            )
        ]

    if revision_estado == "ESPERANDO_INDICE":
        return [
            (
                "Según lo estipulado en el contrato, corresponde "
                "este mes actualizar el alquiler conforme a la "
                "variación experimentada por el "
                f"{indice} en los últimos doce meses. Como dicho "
                "dato no está aún disponible, se mantiene en este "
                "mes el alquiler del año anterior. Se pasará la "
                "diferencia una vez que se conozca el dato del "
                f"{indice}."
            )
        ]

    if revision_estado == "APLICADA":
        porcentaje = revision.porcentaje_aplicado

        if porcentaje is None:
            return []

        porcentaje_texto = (
            f"{porcentaje / 100:.2f}"
            .rstrip("0")
            .rstrip(".")
            .replace(".", ",")
        )

        return [
            (
                f"El {indice} de {mes} ha sido del "
                f"{porcentaje_texto}%, por lo que se incrementa "
                "el alquiler en esta cuantía."
            ),
            (
                f"Atrasos de {mes.capitalize()} "
                f"{revision.fecha_prevista.year} por la "
                "actualización de renta, conforme se indicó en "
                "el recibo de dicho mes."
            ),
        ]

    return []


def notas_automaticas_factura(
    *,
    retencion_porcentaje: int,
    revision: RevisionRenta | None,
    revision_estado: str | None,
) -> list[str]:
    """Genera las notas automáticas de una factura."""

    notas: list[str] = []

    if retencion_porcentaje == 2400:
        notas.append(
            "Se aplica el 24% de retención por ser el emisor "
            "no residente en la UE ni el EEE"
        )

    notas.extend(
        notas_revision_factura(
            revision,
            revision_estado,
        )
    )

    return notas


def preparar_eliminacion_factura(
    factura: Factura,
) -> EliminacionFactura:
    """Valida y prepara los elementos asociados a una factura que se elimina."""

    if factura.estado != "EMITIDA":
        raise FacturacionError(
            "Sólo puede eliminarse una factura emitida."
        )

    inmueble = factura.contrato.inmueble

    facturas_mismo_inmueble_anio = [
        otra_factura
        for contrato in inmueble.contratos
        for otra_factura in contrato.facturas
        if otra_factura.anio == factura.anio
    ]

    ultima_secuencia = max(
        (
            otra_factura.numero_secuencia
            for otra_factura in facturas_mismo_inmueble_anio
        ),
        default=0,
    )

    if factura.numero_secuencia != ultima_secuencia:
        raise FacturacionError(
            "Sólo puede eliminarse la última factura "
            "del inmueble en el ejercicio."
        )

    apunte = factura.apunte_contable

    if apunte is None:
        raise FacturacionError(
            "La factura emitida no tiene apunte contable asociado."
        )

    movimientos = list(
        apunte.movimientos_previstos
    )

    if not movimientos:
        raise FacturacionError(
            "La factura no tiene movimiento previsto asociado."
        )

    if len(movimientos) > 1:
        raise FacturacionError(
            "La factura tiene más de un movimiento previsto asociado."
        )

    movimiento = movimientos[0]

    if movimiento.estado not in {"PENDIENTE", "CANCELADO"}:
        if movimiento.estado == "PARCIAL":
            raise FacturacionError(
                "No puede eliminarse una factura con un "
                "movimiento parcialmente conciliado."
            )

        if movimiento.estado == "CONCILIADO":
            raise FacturacionError(
                "No puede eliminarse una factura con un "
                "movimiento conciliado."
            )

        raise FacturacionError(
            "El estado del movimiento previsto no permite "
            "eliminar la factura."
        )

    return EliminacionFactura(
        factura=factura,
        apunte=apunte,
        movimiento=movimiento,
    )


def preparar_revisiones_renta(
    contratos: list[Contrato],
    fecha: date,
) -> PreparacionRevisionesRenta:
    """Prepara el estado de revisiones de los contratos activos."""

    preparadas = []

    for contrato in contratos:
        if contrato.fecha_inicio > fecha:
            continue

        if (
            contrato.fecha_fin is not None
            and contrato.fecha_fin < fecha
        ):
            continue

        revisiones_resueltas = [
            revision
            for revision in contrato.revisiones_renta
            if revision.estado in {
                "APLICADA",
                "NO_APLICADA",
            }
        ]

        revisiones_pendientes = [
            revision
            for revision in contrato.revisiones_renta
            if revision.estado == "PENDIENTE"
        ]

        ultima_revision = (
            max(
                revisiones_resueltas,
                key=lambda revision: revision.fecha_prevista,
            )
            if revisiones_resueltas
            else None
        )

        proxima_revision = (
            min(
                revisiones_pendientes,
                key=lambda revision: revision.fecha_prevista,
            )
            if revisiones_pendientes
            else None
        )

        situacion_proxima = None

        if proxima_revision is not None:
            if fecha.month == 12:
                siguiente_mes = date(
                    fecha.year + 1,
                    1,
                    1,
                )
            else:
                siguiente_mes = date(
                    fecha.year,
                    fecha.month + 1,
                    1,
                )

        if proxima_revision is not None:
            if fecha.month == 12:
                siguiente_mes = date(
                    fecha.year + 1,
                    1,
                    1,
                )
            else:
                siguiente_mes = date(
                    fecha.year,
                    fecha.month + 1,
                    1,
                )

            if (
                proxima_revision.fecha_prevista.year == fecha.year
                and proxima_revision.fecha_prevista.month == fecha.month
            ):
                situacion_proxima = "ESPERANDO_INDICE"
            elif (
                proxima_revision.fecha_prevista.year
                == siguiente_mes.year
                and proxima_revision.fecha_prevista.month
                == siguiente_mes.month
            ):
                situacion_proxima = "AVISO"
            elif proxima_revision.fecha_prevista < fecha:
                situacion_proxima = "RESOLVER"
            else:
                situacion_proxima = "PENDIENTE"

        ultima_revision_reabrible = False

        if (
            ultima_revision is not None
            and ultima_revision.estado == "APLICADA"
        ):
            try:
                preparar_reapertura_revision(
                    ultima_revision
                )
            except FacturacionError:
                pass
            else:
                ultima_revision_reabrible = True

        preparadas.append(
            RevisionContratoPreparada(
                contrato=contrato,
                ultima_revision=ultima_revision,
                proxima_revision=proxima_revision,
                situacion_proxima=situacion_proxima,
                ultima_revision_reabrible=ultima_revision_reabrible,
            )
        )

    preparadas.sort(
        key=lambda item: item.contrato.inmueble.referencia
    )

    locales = tuple(
        item
        for item in preparadas
        if item.contrato.inmueble.tipo == "L"
    )

    otros = tuple(
        item
        for item in preparadas
        if item.contrato.inmueble.tipo != "L"
    )

    return PreparacionRevisionesRenta(
        locales=locales,
        otros=otros,
    )


def preparar_reapertura_revision(
    revision: RevisionRenta,
) -> ReaperturaRevision:
    """Valida y prepara la reapertura de una revisión de renta aplicada."""

    if revision.estado != "APLICADA":
        raise FacturacionError(
            "Sólo puede reabrirse una revisión aplicada."
        )

    contrato = revision.contrato

    renta_revision = next(
        (
            renta
            for renta in contrato.rentas
            if renta.fecha_desde == revision.fecha_prevista
        ),
        None,
    )

    if renta_revision is None:
        raise FacturacionError(
            "La revisión aplicada no tiene asociada la renta "
            "que debería haber generado."
        )

    siguiente_fecha = revision.fecha_prevista.replace(
        year=revision.fecha_prevista.year + 1,
    )

    siguiente_revision = next(
        (
            otra
            for otra in contrato.revisiones_renta
            if otra.fecha_prevista == siguiente_fecha
        ),
        None,
    )

    if siguiente_revision is None:
        raise FacturacionError(
            "La revisión aplicada no tiene la revisión siguiente."
        )

    if siguiente_revision.estado != "PENDIENTE":
        raise FacturacionError(
            "No puede reabrirse una revisión porque existe "
            "una revisión posterior ya resuelta."
        )

    if revision.fecha_prevista.month == 12:
        periodo_aplicacion = date(
            revision.fecha_prevista.year + 1,
            1,
            1,
        )
    else:
        periodo_aplicacion = date(
            revision.fecha_prevista.year,
            revision.fecha_prevista.month + 1,
            1,
        )

    if any(
        factura.periodo >= periodo_aplicacion
        for factura in contrato.facturas
    ):
        raise FacturacionError(
            "No puede reabrirse la revisión mientras exista "
            "una factura afectada por ella o una factura posterior."
        )

    for movimiento in contrato.movimientos_previstos:
        apunte = movimiento.apunte

        if apunte is None:
            continue

        if (
            apunte.naturaleza == "INGRESO"
            and apunte.categoria == "ING_INGRESOS"
            and apunte.subcategoria == "ALQUILERES"
            and apunte.periodo_desde is not None
            and apunte.periodo_desde >= periodo_aplicacion
        ):
            raise FacturacionError(
                "No puede reabrirse la revisión mientras exista "
                "un apunte contable de alquiler afectado por ella "
                "o posterior."
            )

    return ReaperturaRevision(
        revision=revision,
        renta=renta_revision,
        siguiente_revision=siguiente_revision,
    )


def buscar_gastos_facturables_pendientes(
    session: Session,
    *,
    contrato: Contrato,
) -> list[GastoFacturablePendiente]:
    """Obtiene gastos FACTURAR todavía pendientes para un contrato."""

    imputaciones_existentes = session.scalars(
        select(ImputacionContrato)
        .where(
            ImputacionContrato.contrato_id
            == contrato.id
        )
    ).all()

    apuntes_gestionados = {
        imputacion.apunte_id
        for imputacion in imputaciones_existentes
        if imputacion.apunte_id is not None
    }

    distribuciones_gestionadas = {
        imputacion.distribucion_apunte_id
        for imputacion in imputaciones_existentes
        if imputacion.distribucion_apunte_id
        is not None
    }

    apuntes = session.scalars(
        select(ApunteContable)
        .where(
            ApunteContable.naturaleza == "GASTO",
            ApunteContable.tratamiento == "FACTURAR",
        )
        .order_by(
            ApunteContable.fecha,
            ApunteContable.id,
        )
    ).all()

    pendientes: list[
        GastoFacturablePendiente
    ] = []

    for apunte in apuntes:
        imputaciones, _ = (
            preparar_imputaciones_contrato(
                apunte=apunte,
            )
        )

        for imputacion in imputaciones:
            if imputacion.contrato is not contrato:
                continue

            if imputacion.apunte is not None:
                if (
                    imputacion.apunte.id
                    in apuntes_gestionados
                ):
                    continue
            else:
                distribucion = (
                    imputacion.distribucion_apunte
                )

                if (
                    distribucion.id
                    in distribuciones_gestionadas
                ):
                    continue

            pendientes.append(
                GastoFacturablePendiente(
                    apunte=apunte,
                    imputacion=imputacion,
                )
            )

    return pendientes


def validar_edicion_factura(
    *,
    factura: FacturaPreparada,
    factura_editada: FacturaEditada,
) -> None:
    """Valida los importes de las líneas automáticas que siguen presentes."""

    originales_facturables = {
        linea.referencia_facturable: linea
        for linea in factura.lineas
        if linea.referencia_facturable is not None
    }

    for linea_editada in factura_editada.lineas:
        referencia = linea_editada.referencia_facturable

        if referencia is None:
            continue

        linea_original = originales_facturables.get(
            referencia
        )

        if linea_original is None:
            raise FacturacionError(
                "La línea automática de factura no es válida."
            )

        if linea_editada.importe != linea_original.importe:
            raise FacturacionError(
                "No puede modificarse el importe de un gasto "
                "añadido automáticamente a la factura."
            )



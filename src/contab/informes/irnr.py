"""Servicios para preparar el informe anual del IRNR."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from contab.calculos import redondear_division
from contab.models import ApunteContable, Contrato, Inmueble


@dataclass(frozen=True)
class RendimientosIRNR:
    """Datos de los rendimientos del alquiler de un inmueble.

    Los importes se expresan en céntimos y los porcentajes en
    centésimas de punto porcentual.
    """

    inmueble: Inmueble
    tipo_renta: str | None
    pagador_nif: str | None
    pagador_nombre: str | None
    dias_arrendado: int
    porcentaje_titular: int
    rendimientos_integros: int
    gastos_deducibles: int
    base_imponible: int
    tipo_gravamen: int
    cuota_integra: int


@dataclass(frozen=True)
class RentaImputadaIRNR:
    """Datos de una imputación anual; None indica un cálculo incompleto."""

    inmueble: Inmueble
    tipo_renta: str
    dias_desalquilado: int | Decimal | None
    dias_anio: int
    valor_catastral: int | None
    porcentaje_titular: int
    tipo_imputacion: int
    renta_imputada: int | None
    tipo_gravamen: int
    cuota_integra: int | None
    aviso: str | None


@dataclass(frozen=True)
class OtraRentaIRNR:
    """Información fiscal orientativa de un apunte de otras rentas."""

    inmueble: Inmueble
    apunte: ApunteContable
    porcentaje_titular: int
    rendimientos_integros: int
    tipo_gravamen: int
    cuota_integra: int



def _periodo_titularidad(
    inmueble: Inmueble,
    desde: date,
    hasta: date,
) -> tuple[date, date] | None:
    """Limita el período a los días en que se posee el inmueble."""

    desde = max(desde, inmueble.fecha_adquisicion)
    if inmueble.fecha_transmision is not None:
        hasta = min(
            hasta,
            inmueble.fecha_transmision - timedelta(days=1),
        )

    if desde > hasta:
        return None

    return desde, hasta


def _contratos_y_dias_arrendados(
    inmueble: Inmueble,
    desde: date,
    hasta: date,
) -> tuple[list[Contrato], int]:
    """Obtiene los contratos y los días arrendados dentro del período."""

    contratos = []
    dias = set()

    for contrato in inmueble.contratos:
        inicio = max(desde, contrato.fecha_inicio)
        fin = min(hasta, contrato.fecha_fin or hasta)

        if inicio <= fin:
            contratos.append(contrato)
            dias.update(range(inicio.toordinal(), fin.toordinal() + 1))

    return contratos, len(dias)


def preparar_rendimientos_irnr(
    session: Session,
    *,
    anio: int,
    tipo_gravamen: int,
) -> list[RendimientosIRNR]:
    """Prepara los alquileres ordinarios de pisos y garajes.

    Los locales y las otras rentas inmobiliarias se tratan por separado.
    No se deducen gastos ni se modifica la contabilidad.
    """

    desde = date(anio, 1, 1)
    hasta = min(date(anio, 12, 31), date.today())
    resultados = []

    inmuebles = session.scalars(
        select(Inmueble)
        .where(
            Inmueble.tipo.in_(("P", "G")),
            Inmueble.inmueble_padre_id.is_(None),
        )
        .order_by(Inmueble.referencia)
    ).all()

    for inmueble in inmuebles:
        periodo = _periodo_titularidad(inmueble, desde, hasta)
        if periodo is None:
            continue

        apuntes = session.scalars(
            select(ApunteContable).where(
                ApunteContable.inmueble_id == inmueble.id,
                ApunteContable.fecha >= desde,
                ApunteContable.fecha <= hasta,
                ApunteContable.naturaleza == "INGRESO",
                ApunteContable.categoria == "ING_INGRESOS",
                ApunteContable.subcategoria == "ALQUILERES",
            )
        ).all()

        if not apuntes:
            continue

        contratos, dias_arrendado = _contratos_y_dias_arrendados(
            inmueble, *periodo
        )
        pagadores = {
            titular.inquilino_id: titular.inquilino
            for contrato in contratos
            for titular in contrato.titulares
        }

        if len(pagadores) == 1:
            pagador = next(iter(pagadores.values()))
            tipo_renta = "01"
            pagador_nif = pagador.nif
            pagador_nombre = pagador.nombre
        else:
            tipo_renta = "35" if pagadores else None
            pagador_nif = None
            pagador_nombre = None

        ingresos = sum(
            -apunte.base if apunte.importe_negativo else apunte.base
            for apunte in apuntes
        )
        rendimientos = redondear_division(
            ingresos * inmueble.porcentaje_titular, 10000
        )
        cuota = redondear_division(
            max(0, rendimientos) * tipo_gravamen, 10000
        )

        resultados.append(
            RendimientosIRNR(
                inmueble=inmueble,
                tipo_renta=tipo_renta,
                pagador_nif=pagador_nif,
                pagador_nombre=pagador_nombre,
                dias_arrendado=dias_arrendado,
                porcentaje_titular=inmueble.porcentaje_titular,
                rendimientos_integros=rendimientos,
                gastos_deducibles=0,
                base_imponible=rendimientos,
                tipo_gravamen=tipo_gravamen,
                cuota_integra=cuota,
            )
        )

    return resultados


def preparar_rentas_imputadas_irnr(
    session: Session,
    *,
    anio: int,
    tipo_gravamen: int,
    tipo_imputacion: int,
) -> list[RentaImputadaIRNR]:
    """Calcula las rentas imputadas de los inmuebles fiscales completos."""

    desde = date(anio, 1, 1)
    fin_anio = date(anio, 12, 31)
    hasta = min(fin_anio, date.today())
    dias_anio = (fin_anio - desde).days + 1
    resultados = []

    inmuebles = session.scalars(
        select(Inmueble)
        .where(Inmueble.inmueble_padre_id.is_(None))
        .order_by(Inmueble.referencia)
    ).all()

    for inmueble in inmuebles:
        periodo = _periodo_titularidad(inmueble, desde, hasta)
        if periodo is None or inmueble.porcentaje_titular == 0:
            continue

        dias_titularidad = (periodo[1] - periodo[0]).days + 1
        avisos = []
        # Guardamos los días en diezmilésimas para no perder precisión
        # al ponderar las participaciones de los locales hijos.
        dias_ponderados = None
        dias_desalquilado = None

        if inmueble.tipo == "T":
            if sum(local.participacion for local in inmueble.locales) != 10000:
                avisos.append("Las participaciones de los locales no suman el 100 %.")
            else:
                dias_ponderados = 0
                for local in inmueble.locales:
                    _, dias_arrendado = _contratos_y_dias_arrendados(local, *periodo)
                    dias_ponderados += (
                        (dias_titularidad - dias_arrendado) * local.participacion
                    )
                dias_desalquilado = Decimal(dias_ponderados) / 10000
                if dias_ponderados:
                    avisos.append("Inmueble subdividido: revisar los días equivalentes en el modelo 210.")
        else:
            _, dias_arrendado = _contratos_y_dias_arrendados(inmueble, *periodo)
            dias_desalquilado = dias_titularidad - dias_arrendado
            dias_ponderados = dias_desalquilado * 10000

        if dias_ponderados == 0:
            continue

        datos = next(
            (dato for dato in inmueble.datos_fiscales if dato.ejercicio == anio),
            None,
        )
        valor_catastral = datos.valor_catastral if datos is not None else None
        renta_imputada = None
        cuota_integra = None

        if valor_catastral is None or valor_catastral == 0:
            avisos.append("Falta un valor catastral positivo para el ejercicio. Revisar el caso.")
        elif dias_ponderados is not None:
            renta_imputada = redondear_division(
                valor_catastral * dias_ponderados * tipo_imputacion
                * inmueble.porcentaje_titular,
                dias_anio * 10000**3,
            )
            cuota_integra = redondear_division(
                renta_imputada * tipo_gravamen, 10000
            )

        resultados.append(
            RentaImputadaIRNR(
                inmueble=inmueble,
                tipo_renta="02",
                dias_desalquilado=dias_desalquilado,
                dias_anio=dias_anio,
                valor_catastral=valor_catastral,
                porcentaje_titular=inmueble.porcentaje_titular,
                tipo_imputacion=tipo_imputacion,
                renta_imputada=renta_imputada,
                tipo_gravamen=tipo_gravamen,
                cuota_integra=cuota_integra,
                aviso=" ".join(avisos) if avisos else None,
            )
        )

    return resultados


def preparar_otras_rentas_irnr(
    session: Session,
    *,
    anio: int,
    tipo_gravamen: int,
) -> list[OtraRentaIRNR]:
    """Muestra las otras rentas por apunte, sin compensarlas con gastos."""

    desde = date(anio, 1, 1)
    hasta = min(date(anio, 12, 31), date.today())
    apuntes = session.scalars(
        select(ApunteContable)
        .join(ApunteContable.inmueble)
        .where(
            ApunteContable.fecha >= desde,
            ApunteContable.fecha <= hasta,
            ApunteContable.naturaleza == "INGRESO",
            ApunteContable.categoria == "ING_INGRESOS",
            ApunteContable.subcategoria == "RENTAS_COMUNIDAD",
        )
        .order_by(
            Inmueble.referencia,
            ApunteContable.fecha,
            ApunteContable.id,
        )
    ).all()

    resultados = []
    for apunte in apuntes:
        inmueble = apunte.inmueble

        # Los locales hijos heredan la titularidad del inmueble padre.
        titular = inmueble.inmueble_padre or inmueble
        porcentaje = titular.porcentaje_titular

        signo = -1 if apunte.importe_negativo else 1

        rendimientos = redondear_division(
            apunte.base * porcentaje, 10000
        )
        cuota = redondear_division(
            rendimientos * tipo_gravamen, 10000
        )

        resultados.append(
            OtraRentaIRNR(
                inmueble=inmueble,
                apunte=apunte,
                porcentaje_titular=porcentaje,
                rendimientos_integros=signo * rendimientos,
                tipo_gravamen=tipo_gravamen,
                cuota_integra=signo * cuota,
            )
        )

    return resultados


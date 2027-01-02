"""Implementa la lógica de negocio de los apuntes contables."""

from datetime import date, timedelta
from calendar import monthrange
from dataclasses import dataclass
from sqlalchemy import inspect, or_, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import set_committed_value

from contab.calculos import (
    redondear_division,
    repartir_importe_por_pesos,
)
from contab.conciliacion.services import (
    ContratoNoIdentificableError,
    buscar_movimiento_alquiler,
    crear_movimiento_desde_apunte,
    naturaleza_prevista_apunte,
    resolver_contrato_alquiler,
)
from contab.config import (
    ApunteAutomatico,
    CategoriaContable,
    validar_clasificacion_contable,
)
from contab.models import (
    ApunteContable,
    Contrato,
    DistribucionApunte,
    Factura,
    ImputacionContrato,
    Inmueble,
    MovimientoPrevisto,
)



class ContabilidadError(Exception):
    """Indica que no puede crearse un apunte contable válido."""


@dataclass(frozen=True)
class GastoRepercutiblePendiente:
    """Describe una parte pendiente de repercutir a un contrato."""

    apunte: ApunteContable
    imputacion: ImputacionContrato


@dataclass(frozen=True)
class ConflictoRepartoReembolso:
    """Describe un reparto que supera el importe de su origen."""

    apunte: ApunteContable
    inmueble: Inmueble
    importe_original: int
    importe_gestionado: int
    importe_pendiente: int


@dataclass(frozen=True)
class RepartoGastoRepercutible:
    """Describe el reparto de un apunte o de una distribución."""

    apunte: ApunteContable
    origen: ApunteContable | DistribucionApunte

    calculadas: list[ImputacionContrato]
    guardadas: list[ImputacionContrato]
    nuevas: list[ImputacionContrato]

    importe_gestionado: int
    importe_pendiente: int
    importe_bloqueado: int
    exceso: int
    importe_sin_asignar: int


@dataclass(frozen=True)
class ConsultaGastosRepercutibles:
    """Agrupa los gastos pendientes y los repartos conflictivos."""

    pendientes_por_contrato: dict[
        int, list[GastoRepercutiblePendiente]
    ]
    conflictos: list[ConflictoRepartoReembolso]


@dataclass(frozen=True)
class RepartoContratoCalculado:
    """Describe la parte de un importe atribuida a un contrato."""

    contrato: Contrato
    importe: int
    dias: int | None


@dataclass(frozen=True)
class ApunteAutomaticoPreparado:
    """Agrupa un apunte mensual y su movimiento previsto."""

    apunte: ApunteContable
    movimiento_previsto: MovimientoPrevisto


@dataclass(frozen=True)
class RegistroContablePreparado:
    """Resultado de preparar un registro contable."""

    apunte: ApunteContable
    movimiento_previsto: MovimientoPrevisto | None
    imputaciones_contrato: tuple[ImputacionContrato, ...] = ()
    importe_propietario: int = 0


CAMPOS_PROTEGIDOS_FACTURA = (
    "inmueble",
    "fecha",
    "naturaleza",
    "categoria",
    "subcategoria",
    "periodo_desde",
    "periodo_hasta",
    "dia_hasta_incluido",
    "base",
    "iva_importe",
    "retencion_importe",
    "importe_negativo",
    "tratamiento",
    "tercero_nombre",
    "tercero_nif",
    "referencia_documento",
)

CAMPOS_PROTEGIDOS_ALQUILER = (
    "inmueble",
    "naturaleza",
    "categoria",
    "subcategoria",
    "periodo_desde",
    "periodo_hasta",
    "dia_hasta_incluido",
    "importe_negativo",
    "tratamiento",
)

CAMPOS_PROTEGIDOS_CONCILIACION = (
    "inmueble",
    "naturaleza",
    "total",
    "importe_negativo",
)

CAMPOS_PROTEGIDOS_IMPUTACIONES = (
    "inmueble",
    "naturaleza",
    "fecha",
    "base",
    "iva_importe",
    "retencion_importe",
    "importe_negativo",
    "periodo_desde",
    "periodo_hasta",
    "dia_hasta_incluido",
    "tratamiento",
)

AVISO_PROTECCION_FACTURA = (
    "Los datos procedentes de la factura vinculada "
    "no pueden modificarse desde Contabilidad."
)

AVISO_PROTECCION_ALQUILER = (
    "La identidad del alquiler está protegida. "
    "La fecha debe permanecer dentro de la vigencia del contrato."
)

AVISO_PROTECCION_CONCILIACION = (
    "No pueden modificarse el inmueble, la naturaleza, "
    "el importe total ni su signo."
)

AVISO_PROTECCION_IMPUTACIONES = (
    "No pueden modificarse los datos que afectan "
    "al reparto ya realizado."
)



def _tiene_factura_vinculada(
    session: Session,
    apunte: ApunteContable,
) -> bool:
    """Indica si existe una factura vinculada al apunte."""

    if apunte.id is None:
        return False

    return session.scalar(
        select(Factura.id).where(
            Factura.apunte_contable_id == apunte.id
        )
    ) is not None


def _es_alquiler_vinculado(
    apunte: ApunteContable,
) -> bool:
    """Indica si el apunte es un alquiler vinculado a un contrato."""

    return (
        apunte.naturaleza == "INGRESO"
        and apunte.categoria == "ING_INGRESOS"
        and apunte.subcategoria == "ALQUILERES"
        and any(
            movimiento.contrato is not None
            for movimiento in apunte.movimientos_previstos
        )
    )


def _tiene_movimientos_conciliados(
    apunte: ApunteContable,
) -> bool:
    """Indica si existe una conciliación total o parcial."""

    return any(
        movimiento.estado in {"CONCILIADO", "PARCIAL"}
        for movimiento in apunte.movimientos_previstos
    )


def restricciones_edicion_apunte(
    session: Session,
    apunte: ApunteContable,
) -> tuple[set[str], list[str]]:
    """Obtiene los campos protegidos y los motivos de protección."""

    campos = set()
    avisos = []

    if _tiene_factura_vinculada(session, apunte):
        campos.update(CAMPOS_PROTEGIDOS_FACTURA)
        avisos.append(AVISO_PROTECCION_FACTURA)

    if _es_alquiler_vinculado(apunte):
        campos.update(CAMPOS_PROTEGIDOS_ALQUILER)
        avisos.append(AVISO_PROTECCION_ALQUILER)

    if _tiene_movimientos_conciliados(apunte):
        campos.update(CAMPOS_PROTEGIDOS_CONCILIACION)
        avisos.append(AVISO_PROTECCION_CONCILIACION)

    if _tiene_imputaciones_persistidas(apunte):
        campos.update(CAMPOS_PROTEGIDOS_IMPUTACIONES)
        avisos.append(AVISO_PROTECCION_IMPUTACIONES)

    return campos, avisos


def _cambian_campos_protegidos(
    *,
    apunte: ApunteContable,
    inmueble: Inmueble,
    datos: dict,
    campos,
) -> bool:
    """Comprueba si se modifica alguno de los atributos protegidos."""

    return any(
        (
            inmueble is not apunte.inmueble
            if campo == "inmueble"
            else datos[campo] != getattr(apunte, campo)
        )
        for campo in campos
    )


def _validar_inmueble_apunte(
    inmueble: Inmueble,
    apunte_original: ApunteContable | None = None,
) -> None:
    """Impide nuevas asignaciones de inmuebles inactivos."""

    if (
        inmueble.activo is False
        and (
            apunte_original is None
            or inmueble is not apunte_original.inmueble
        )
    ):
        raise ContabilidadError(
            "No puede asignarse un inmueble inactivo "
            "a un apunte contable."
        )


def _datos_apunte_contable(
    *,
    categorias: dict[str, CategoriaContable],
    fecha: date,
    naturaleza: str,
    categoria: str,
    concepto: str,
    base: int,
    subcategoria: str = "",
    iva_importe: int = 0,
    retencion_importe: int = 0,
    importe_negativo: bool = False,
    tercero_nombre: str = "",
    tercero_nif: str = "",
    referencia_documento: str = "",
    ruta_documento: str = "",
    notas: str = "",
    periodo_desde: date | None = None,
    periodo_hasta: date | None = None,
    dia_hasta_incluido: bool | None = None,
    tratamiento: str = "CONTABILIZAR",
    criterio_reparto: str | None = None,
    nombre_documento: str = "",
    apunte_original: ApunteContable | None = None,
) -> dict[str, object]:
    """Valida y normaliza los datos de un apunte."""

    naturaleza = naturaleza.strip().upper()
    categoria = categoria.strip().upper()
    subcategoria = subcategoria.strip().upper()
    concepto = concepto.strip()
    tratamiento = tratamiento.strip().upper()
    nombre_documento = nombre_documento.strip()

    conserva_clasificacion = (
        apunte_original is not None
        and naturaleza == apunte_original.naturaleza
        and categoria == apunte_original.categoria
        and subcategoria == (apunte_original.subcategoria or "")
    )

    try:
        validar_clasificacion_contable(
            categorias,
            naturaleza,
            categoria,
            subcategoria,
            permitir_inactivas=conserva_clasificacion,
        )
    except ValueError as exc:
        raise ContabilidadError(str(exc)) from exc

    if not concepto:
        raise ContabilidadError(
            "El concepto del apunte es obligatorio."
        )

    if base < 0:
        raise ContabilidadError(
            "La base del apunte no puede ser negativa."
        )

    if iva_importe < 0:
        raise ContabilidadError(
            "El IVA del apunte no puede ser negativo."
        )

    if retencion_importe < 0:
        raise ContabilidadError(
            "La retención del apunte no puede ser negativa."
        )

    total = base + iva_importe - retencion_importe

    if total < 0:
        raise ContabilidadError(
            "El total del apunte no puede ser negativo."
        )

    if (periodo_desde is None) != (periodo_hasta is None):
        raise ContabilidadError(
            "El período debe indicar las dos fechas o ninguna."
        )

    if (
        periodo_desde is not None
        and periodo_hasta < periodo_desde
    ):
        raise ContabilidadError(
            "El final del período no puede ser anterior al inicio."
        )

    if periodo_desde is None:
        if dia_hasta_incluido is not None:
            raise ContabilidadError(
                "No puede indicarse la inclusión del día final "
                "sin indicar un período."
            )
    else:
        if type(dia_hasta_incluido) is not bool:
            raise ContabilidadError(
                "Debe indicarse si el período incluye "
                "el día final."
            )

        if (
            not dia_hasta_incluido
            and periodo_desde == periodo_hasta
        ):
            raise ContabilidadError(
                "El período no contiene días efectivos."
            )

    if tratamiento not in {
        "CONTABILIZAR",
        "REPERCUTIR",
        "FACTURAR",
    }:
        raise ContabilidadError(
            "El tratamiento del apunte no es válido."
        )

    if (
        naturaleza == "INGRESO"
        and tratamiento != "CONTABILIZAR"
    ):
        raise ContabilidadError(
            "Los ingresos solo admiten el tratamiento "
            "Contabilizar."
        )

    if criterio_reparto is not None:
        criterio_reparto = criterio_reparto.strip().upper()

    if tratamiento == "REPERCUTIR":
        if criterio_reparto is None:
            if (
                apunte_original is not None
                and apunte_original.tratamiento == "REPERCUTIR"
            ):
                criterio_reparto = apunte_original.criterio_reparto
            else:
                criterio_reparto = (
                    "PERIODO"
                    if periodo_desde is not None
                    else "FECHA"
                )

        if criterio_reparto not in {"PERIODO", "FECHA"}:
            raise ContabilidadError(
                "El criterio de reparto no es válido."
            )

        if (
            criterio_reparto == "PERIODO"
            and periodo_desde is None
        ):
            raise ContabilidadError(
                "Debe indicarse un período para prorratear "
                "el gasto entre contratos."
            )

    elif criterio_reparto is not None:
        raise ContabilidadError(
            "El criterio de reparto solo puede indicarse "
            "al trasladar el gasto."
        )

    return {
        "fecha": fecha,
        "naturaleza": naturaleza,
        "categoria": categoria,
        "subcategoria": subcategoria or None,
        "concepto": concepto,
        "base": base,
        "iva_importe": iva_importe,
        "retencion_importe": retencion_importe,
        "total": total,
        "importe_negativo": importe_negativo,
        "tercero_nombre": tercero_nombre.strip(),
        "tercero_nif": tercero_nif.strip().upper(),
        "referencia_documento": referencia_documento.strip(),
        "ruta_documento": ruta_documento.strip(),
        "notas": notas.strip() or None,
        "periodo_desde": periodo_desde,
        "periodo_hasta": periodo_hasta,
        "dia_hasta_incluido": dia_hasta_incluido,
        "tratamiento": tratamiento,
        "criterio_reparto": criterio_reparto,
        "nombre_documento": nombre_documento,
    }


def _texto_comparable(texto: str) -> str:
    """Normaliza un texto para comparaciones internas."""

    return " ".join(
        texto.strip().split()
    ).casefold()


def _imputacion_contrato_transitoria(
    *,
    contrato: Contrato,
    importe: int,
    base: int,
    iva_importe: int,
    retencion_importe: int,
    apunte: ApunteContable | None = None,
    distribucion_apunte: DistribucionApunte | None = None,
) -> ImputacionContrato:
    """Crea una imputación calculada sin modificar colecciones ORM."""

    imputacion = ImputacionContrato(
        apunte_id=(
            apunte.id
            if apunte is not None
            else None
        ),
        distribucion_apunte_id=(
            distribucion_apunte.id
            if distribucion_apunte is not None
            else None
        ),
        contrato_id=contrato.id,
        importe=importe,
        base=base,
        iva_importe=iva_importe,
        retencion_importe=retencion_importe,
    )

    set_committed_value(
        imputacion,
        "apunte",
        apunte,
    )

    set_committed_value(
        imputacion,
        "distribucion_apunte",
        distribucion_apunte,
    )

    set_committed_value(
        imputacion,
        "contrato",
        contrato,
    )

    return imputacion


def _repartir_componentes_contratos(
    *,
    inmueble: Inmueble,
    base: int,
    iva_importe: int,
    retencion_importe: int,
    fecha: date,
    periodo_desde: date | None,
    periodo_hasta: date | None,
    dia_hasta_incluido: bool | None,
    criterio_reparto: str | None = None,
) -> tuple[
    list[tuple[Contrato, int, int, int, int]],
    int,
]:
    """Reparte por contrato los componentes contables de un gasto."""

    reparto_base, propietario_base = (
        calcular_reparto_contratos(
            inmueble=inmueble,
            importe=base,
            fecha=fecha,
            periodo_desde=periodo_desde,
            periodo_hasta=periodo_hasta,
            dia_hasta_incluido=dia_hasta_incluido,
            criterio_reparto=criterio_reparto,
        )
    )

    reparto_iva, propietario_iva = (
        calcular_reparto_contratos(
            inmueble=inmueble,
            importe=iva_importe,
            fecha=fecha,
            periodo_desde=periodo_desde,
            periodo_hasta=periodo_hasta,
            dia_hasta_incluido=dia_hasta_incluido,
            criterio_reparto=criterio_reparto,
        )
    )

    reparto_retencion, propietario_retencion = (
        calcular_reparto_contratos(
            inmueble=inmueble,
            importe=retencion_importe,
            fecha=fecha,
            periodo_desde=periodo_desde,
            periodo_hasta=periodo_hasta,
            dia_hasta_incluido=dia_hasta_incluido,
            criterio_reparto=criterio_reparto,
        )
    )

    bases = dict(reparto_base)
    ivas = dict(reparto_iva)
    retenciones = dict(reparto_retencion)

    contratos = {
        *bases,
        *ivas,
        *retenciones,
    }

    reparto: list[
        tuple[Contrato, int, int, int, int]
    ] = []

    for contrato in sorted(
        contratos,
        key=lambda contrato: (
            contrato.fecha_inicio,
            contrato.id or 0,
        ),
    ):
        parte_base = bases.get(
            contrato,
            0,
        )

        parte_iva = ivas.get(
            contrato,
            0,
        )

        parte_retencion = retenciones.get(
            contrato,
            0,
        )

        importe = (
            parte_base
            + parte_iva
            - parte_retencion
        )

        if importe <= 0:
            continue

        reparto.append(
            (
                contrato,
                parte_base,
                parte_iva,
                parte_retencion,
                importe,
            )
        )

    propietario = (
        propietario_base
        + propietario_iva
        - propietario_retencion
    )

    return reparto, propietario


def _imputaciones_persistidas(
    apunte: ApunteContable,
) -> list[ImputacionContrato]:
    """Obtiene las imputaciones guardadas del apunte y sus distribuciones."""

    imputaciones = list(apunte.imputaciones_contrato)

    for distribucion in apunte.distribuciones:
        imputaciones.extend(
            distribucion.imputaciones_contrato
        )

    return [
        imputacion
        for imputacion in imputaciones
        if inspect(imputacion).persistent
    ]


def _tiene_imputaciones_persistidas(
    apunte: ApunteContable,
) -> bool:
    """Indica si el apunte tiene alguna imputación de contrato persistida."""

    return bool(_imputaciones_persistidas(apunte))




def buscar_documentos_duplicados(
    session: Session,
    *,
    tercero_nombre: str,
    tercero_nif: str,
    referencia_documento: str,
    excluir_id: int | None = None,
) -> list[ApunteContable]:
    """Busca apuntes que parecen proceder del mismo documento."""

    referencia = _texto_comparable(
        referencia_documento
    )
    nombre = _texto_comparable(
        tercero_nombre
    )
    nif = _texto_comparable(
        tercero_nif
    )

    if not referencia:
        return []

    if not nif and not nombre:
        return []

    apuntes = session.scalars(
        select(ApunteContable)
        .order_by(ApunteContable.id)
    ).all()

    duplicados = []

    for apunte in apuntes:
        if (
            excluir_id is not None
            and apunte.id == excluir_id
        ):
            continue

        if (
            _texto_comparable(
                apunte.referencia_documento
            )
            != referencia
        ):
            continue

        apunte_nif = _texto_comparable(
            apunte.tercero_nif
        )
        apunte_nombre = _texto_comparable(
            apunte.tercero_nombre
        )

        if nif and apunte_nif:
            mismo_emisor = nif == apunte_nif
        else:
            mismo_emisor = (
                bool(nombre)
                and bool(apunte_nombre)
                and nombre == apunte_nombre
            )

        if mismo_emisor:
            duplicados.append(apunte)

    return duplicados


def _repartir_importe(
    importe: int,
    locales: list[Inmueble],
) -> list[int]:
    """Reparte un importe según participación conservando los céntimos."""

    repartos: list[int] = []
    acumulado = 0

    for local in locales[:-1]:
        reparto = redondear_division(
            importe * local.participacion,
            10000,
        )

        repartos.append(reparto)
        acumulado += reparto

    repartos.append(
        importe - acumulado
    )

    return repartos


def _preparar_distribuciones(
    apunte: ApunteContable,
) -> None:
    """Distribuye un apunte de un inmueble subdividido entre sus locales."""

    inmueble = apunte.inmueble

    if inmueble.tipo != "T":
        return

    locales = sorted(
        inmueble.locales,
        key=lambda local: local.referencia,
    )

    if not locales:
        raise ContabilidadError(
            "Un inmueble subdividido debe tener locales "
            "para distribuir sus apuntes."
        )

    if sum(
        local.participacion
        for local in locales
    ) != 10000:
        raise ContabilidadError(
            "Las participaciones de los locales deben "
            "sumar el 100 %."
        )

    bases = _repartir_importe(
        apunte.base,
        locales,
    )
    ivas = _repartir_importe(
        apunte.iva_importe,
        locales,
    )
    retenciones = _repartir_importe(
        apunte.retencion_importe,
        locales,
    )

    for local, base, iva, retencion in zip(
        locales,
        bases,
        ivas,
        retenciones,
        strict=True,
    ):
        apunte.distribuciones.append(
            DistribucionApunte(
                inmueble=local,
                participacion=local.participacion,
                base=base,
                iva_importe=iva,
                retencion_importe=retencion,
                total=base + iva - retencion,
            )
        )


def _eliminar_distribuciones(
    session: Session,
    apunte: ApunteContable,
) -> None:
    """Elimina las distribuciones de un apunte."""

    for distribucion in list(
        apunte.distribuciones
    ):
        apunte.distribuciones.remove(
            distribucion
        )

        if inspect(distribucion).persistent:
            session.delete(distribucion)


def calcular_reparto_contratos_detallado(
    *,
    inmueble: Inmueble,
    importe: int,
    fecha: date,
    periodo_desde: date | None,
    periodo_hasta: date | None,
    dia_hasta_incluido: bool | None,
    criterio_reparto: str | None = None,
) -> tuple[
    list[RepartoContratoCalculado],
    int,
    int | None,
]:
    """Reparte un importe y conserva los días usados en el cálculo."""

    if (
        criterio_reparto == "FECHA"
        or (
            criterio_reparto is None
            and periodo_desde is None
        )
    ):
        contratos = [
            contrato
            for contrato in inmueble.contratos
            if contrato.fecha_inicio <= fecha
            and (
                contrato.fecha_fin is None
                or contrato.fecha_fin >= fecha
            )
        ]

        if len(contratos) > 1:
            raise ContabilidadError(
                "Hay más de un contrato aplicable en la fecha del apunte."
            )

        if not contratos:
            return [], importe, None

        return [
            RepartoContratoCalculado(
                contrato=contratos[0],
                importe=importe,
                dias=None,
            )
        ], 0, None

    if (
        periodo_desde is None
        or periodo_hasta is None
        or dia_hasta_incluido is None
    ):
        raise ContabilidadError(
            "El período y su indicador de inclusión "
            "del día final deben estar completos."
        )

    desde = periodo_desde
    hasta = periodo_hasta

    if not dia_hasta_incluido:
        hasta -= timedelta(days=1)

    if desde > hasta:
        raise ContabilidadError(
            "El período no contiene días efectivos."
        )

    dias_totales = (
        hasta - desde
    ).days + 1

    contratos_con_dias: list[
        tuple[Contrato, int]
    ] = []

    intervalos: list[
        tuple[date, date]
    ] = []

    contratos = sorted(
        inmueble.contratos,
        key=lambda contrato: (
            contrato.fecha_inicio,
            contrato.id or 0,
        ),
    )

    for contrato in contratos:
        inicio = max(
            desde,
            contrato.fecha_inicio,
        )

        fin_contrato = (
            contrato.fecha_fin
            if contrato.fecha_fin is not None
            else hasta
        )

        fin = min(
            hasta,
            fin_contrato,
        )

        if inicio > fin:
            continue

        if intervalos and inicio <= intervalos[-1][1]:
            raise ContabilidadError(
                "Hay contratos solapados durante el período del apunte."
            )

        dias = (
            fin - inicio
        ).days + 1

        contratos_con_dias.append(
            (contrato, dias)
        )
        intervalos.append(
            (inicio, fin)
        )

    dias_contrato = sum(
        dias
        for _, dias in contratos_con_dias
    )

    dias_propietario = (
        dias_totales - dias_contrato
    )

    destinos: list[
        tuple[Contrato | None, int]
    ] = [
        (contrato, dias)
        for contrato, dias in contratos_con_dias
    ]

    if dias_propietario:
        destinos.append(
            (None, dias_propietario)
        )

    if not destinos:
        return [], importe, dias_totales

    reparto: list[
        RepartoContratoCalculado
    ] = []

    propietario = 0

    partes = repartir_importe_por_pesos(
        importe,
        [dias for _, dias in destinos],
    )

    for (contrato, dias), parte in zip(
        destinos,
        partes,
    ):
        if contrato is None:
            propietario = parte
        elif parte:
            reparto.append(
                RepartoContratoCalculado(
                    contrato=contrato,
                    importe=parte,
                    dias=dias,
                )
            )

    return reparto, propietario, dias_totales


def calcular_reparto_contratos(
    *,
    inmueble: Inmueble,
    importe: int,
    fecha: date,
    periodo_desde: date | None,
    periodo_hasta: date | None,
    dia_hasta_incluido: bool | None,
    criterio_reparto: str | None = None,
) -> tuple[list[tuple[Contrato, int]], int]:
    """Reparte un importe entre contratos y propietario."""

    reparto, propietario, _ = (
        calcular_reparto_contratos_detallado(
            inmueble=inmueble,
            importe=importe,
            fecha=fecha,
            periodo_desde=periodo_desde,
            periodo_hasta=periodo_hasta,
            dia_hasta_incluido=dia_hasta_incluido,
            criterio_reparto=criterio_reparto,
        )
    )

    return [
        (
            parte.contrato,
            parte.importe,
        )
        for parte in reparto
    ], propietario


def preparar_imputaciones_contrato(
    *,
    apunte: ApunteContable,
    criterio_reparto: str | None = None,
) -> tuple[list[ImputacionContrato], int]:
    """Prepara la atribución de un gasto a contratos y propietario."""

    if criterio_reparto is None:
        criterio_reparto = apunte.criterio_reparto

    imputaciones: list[
        ImputacionContrato
    ] = []

    propietario = 0

    if apunte.inmueble.tipo != "T":
        reparto, propietario = (
            _repartir_componentes_contratos(
                inmueble=apunte.inmueble,
                base=apunte.base,
                iva_importe=apunte.iva_importe,
                retencion_importe=(
                    apunte.retencion_importe
                ),
                fecha=apunte.fecha,
                periodo_desde=apunte.periodo_desde,
                periodo_hasta=apunte.periodo_hasta,
                dia_hasta_incluido=(
                    apunte.dia_hasta_incluido
                ),
                criterio_reparto=criterio_reparto,
            )
        )

        for (
            contrato,
            base,
            iva_importe,
            retencion_importe,
            importe,
        ) in reparto:
            imputaciones.append(
                _imputacion_contrato_transitoria(
                    apunte=apunte,
                    contrato=contrato,
                    base=base,
                    iva_importe=iva_importe,
                    retencion_importe=(
                        retencion_importe
                    ),
                    importe=importe,
                )
            )

        return imputaciones, propietario

    for distribucion in apunte.distribuciones:
        reparto, parte_propietario = (
            _repartir_componentes_contratos(
                inmueble=distribucion.inmueble,
                base=distribucion.base,
                iva_importe=(
                    distribucion.iva_importe
                ),
                retencion_importe=(
                    distribucion.retencion_importe
                ),
                fecha=apunte.fecha,
                periodo_desde=apunte.periodo_desde,
                periodo_hasta=apunte.periodo_hasta,
                dia_hasta_incluido=(
                    apunte.dia_hasta_incluido
                ),
                criterio_reparto=criterio_reparto,
            )
        )

        propietario += parte_propietario

        for (
            contrato,
            base,
            iva_importe,
            retencion_importe,
            importe,
        ) in reparto:
            imputaciones.append(
                _imputacion_contrato_transitoria(
                    distribucion_apunte=(
                        distribucion
                    ),
                    contrato=contrato,
                    base=base,
                    iva_importe=iva_importe,
                    retencion_importe=(
                        retencion_importe
                    ),
                    importe=importe,
                )
            )

    return imputaciones, propietario


def consultar_repartos_repercutibles(
    session: Session,
    *,
    apunte_id: int | None = None,
) -> list[RepartoGastoRepercutible]:
    """Obtiene el reparto actual y las imputaciones guardadas."""

    consulta_imputaciones = select(ImputacionContrato)

    consulta_apuntes = (
        select(ApunteContable)
        .where(
            ApunteContable.naturaleza == "GASTO",
            ApunteContable.tratamiento == "REPERCUTIR",
        )
        .order_by(
            ApunteContable.fecha,
            ApunteContable.id,
        )
    )

    if apunte_id is not None:
        consulta_apuntes = consulta_apuntes.where(
            ApunteContable.id == apunte_id
        )

        consulta_imputaciones = consulta_imputaciones.where(
            or_(
                ImputacionContrato.apunte_id == apunte_id,
                ImputacionContrato.distribucion_apunte_id.in_(
                    select(DistribucionApunte.id).where(
                        DistribucionApunte.apunte_id == apunte_id
                    )
                ),
            )
        )

    imputaciones_existentes = session.scalars(
        consulta_imputaciones
    ).all()

    guardadas_por_origen: dict[
        tuple[int | None, int | None],
        list[ImputacionContrato],
    ] = {}

    for imputacion in imputaciones_existentes:
        clave = (
            imputacion.apunte_id,
            imputacion.distribucion_apunte_id,
        )

        guardadas_por_origen.setdefault(
            clave, []
        ).append(imputacion)

    apuntes = session.scalars(
        consulta_apuntes
    ).all()

    repartos: list[RepartoGastoRepercutible] = []

    for apunte in apuntes:
        imputaciones, _ = preparar_imputaciones_contrato(
            apunte=apunte,
        )

        origenes = (
            apunte.distribuciones
            if apunte.inmueble.tipo == "T"
            else [apunte]
        )

        for origen in origenes:
            clave = (
                (apunte.id, None)
                if origen is apunte
                else (None, origen.id)
            )

            guardadas = guardadas_por_origen.get(
                clave, []
            )

            calculadas = [
                imputacion
                for imputacion in imputaciones
                if (
                    imputacion.apunte_id,
                    imputacion.distribucion_apunte_id,
                ) == clave
            ]

            contratos_gestionados = {
                imputacion.contrato_id
                for imputacion in guardadas
            }

            nuevas = [
                imputacion
                for imputacion in calculadas
                if imputacion.contrato_id
                not in contratos_gestionados
            ]

            importe_gestionado = sum(
                imputacion.importe
                for imputacion in guardadas
            )

            importe_nuevo = sum(
                imputacion.importe
                for imputacion in nuevas
            )

            exceso = max(
                0,
                importe_gestionado
                + importe_nuevo
                - origen.total,
            )

            importe_sin_asignar = max(
                0,
                origen.total - sum(
                    imputacion.importe
                    for imputacion in calculadas
                ),
            )

            repartos.append(
                RepartoGastoRepercutible(
                    apunte=apunte,
                    origen=origen,
                    calculadas=calculadas,
                    guardadas=guardadas,
                    nuevas=nuevas,
                    importe_gestionado=importe_gestionado,
                    importe_pendiente=(
                        0 if exceso else importe_nuevo
                    ),
                    importe_bloqueado=(
                        importe_nuevo if exceso else 0
                    ),
                    exceso=exceso,
                    importe_sin_asignar=importe_sin_asignar,
                )
            )

    return repartos


def consultar_gastos_repercutibles(
    session: Session,
) -> ConsultaGastosRepercutibles:
    """Obtiene los pendientes y detecta repartos excesivos."""

    pendientes_por_contrato: dict[
        int, list[GastoRepercutiblePendiente]
    ] = {}

    conflictos: list[ConflictoRepartoReembolso] = []

    for reparto in consultar_repartos_repercutibles(session):
        if reparto.exceso:
            conflictos.append(
                ConflictoRepartoReembolso(
                    apunte=reparto.apunte,
                    inmueble=reparto.origen.inmueble,
                    importe_original=reparto.origen.total,
                    importe_gestionado=(
                        reparto.importe_gestionado
                    ),
                    importe_pendiente=(
                        reparto.importe_bloqueado
                    ),
                )
            )

            continue

        for imputacion in reparto.nuevas:
            pendientes_por_contrato.setdefault(
                imputacion.contrato_id, []
            ).append(
                GastoRepercutiblePendiente(
                    apunte=reparto.apunte,
                    imputacion=imputacion,
                )
            )

    return ConsultaGastosRepercutibles(
        pendientes_por_contrato=pendientes_por_contrato,
        conflictos=conflictos,
    )


def buscar_gastos_repercutibles_pendientes(
    session: Session,
    *,
    contrato: Contrato,
) -> list[GastoRepercutiblePendiente]:
    """Obtiene gastos todavía pendientes de repercutir a un contrato."""

    consulta = consultar_gastos_repercutibles(session)

    return consulta.pendientes_por_contrato.get(
        contrato.id, []
    )


def proponer_nombre_documento(
    *,
    inmueble: Inmueble,
    concepto: str,
    periodo_desde: date | None = None,
    periodo_hasta: date | None = None,
) -> str:
    """Propone el nombre del documento soporte."""

    concepto = " ".join(concepto.strip().split())

    if not concepto:
        raise ContabilidadError(
            "El concepto del apunte es obligatorio."
        )

    if (periodo_desde is None) != (periodo_hasta is None):
        raise ContabilidadError(
            "El período debe indicar las dos fechas o ninguna."
        )

    if (
        periodo_desde is not None
        and periodo_hasta < periodo_desde
    ):
        raise ContabilidadError(
            "El final del período no puede ser anterior al inicio."
        )

    referencia = inmueble.referencia.strip()

    referencia = (
        referencia
        .replace("/", "-")
        .replace("\\", "-")
    )
    concepto = (
        concepto
        .replace("/", "-")
        .replace("\\", "-")
    )

    periodo = ""

    if periodo_desde is not None:
        ultimo_dia = monthrange(
            periodo_desde.year,
            periodo_desde.month,
        )[1]

        es_mes_completo = (
            periodo_desde.day == 1
            and periodo_hasta
            == date(
                periodo_desde.year,
                periodo_desde.month,
                ultimo_dia,
            )
        )

        if es_mes_completo:
            periodo = periodo_desde.strftime(
                " %Y-%m"
            )
        else:
            periodo = (
                f" {periodo_desde:%Y-%m-%d}"
                f" a {periodo_hasta:%Y-%m-%d}"
            )

    return f"{referencia}-{concepto}{periodo}.pdf"


def crear_apunte_contable(
    *,
    inmueble: Inmueble,
    categorias: dict[str, CategoriaContable],
    fecha: date,
    naturaleza: str,
    categoria: str,
    concepto: str,
    base: int,
    subcategoria: str = "",
    iva_importe: int = 0,
    retencion_importe: int = 0,
    importe_negativo: bool = False,
    tercero_nombre: str = "",
    tercero_nif: str = "",
    referencia_documento: str = "",
    ruta_documento: str = "",
    notas: str = "",
    periodo_desde: date | None = None,
    periodo_hasta: date | None = None,
    dia_hasta_incluido: bool | None = None,
    tratamiento: str = "CONTABILIZAR",
    criterio_reparto: str | None = None,
    nombre_documento: str = "",
) -> ApunteContable:
    """Prepara un apunte contable validado sin persistirlo."""

    _validar_inmueble_apunte(inmueble)

    datos = _datos_apunte_contable(
        categorias=categorias,
        fecha=fecha,
        naturaleza=naturaleza,
        categoria=categoria,
        subcategoria=subcategoria,
        concepto=concepto,
        base=base,
        iva_importe=iva_importe,
        retencion_importe=retencion_importe,
        importe_negativo=importe_negativo,
        tercero_nombre=tercero_nombre,
        tercero_nif=tercero_nif,
        referencia_documento=referencia_documento,
        ruta_documento=ruta_documento,
        notas=notas,
        periodo_desde=periodo_desde,
        periodo_hasta=periodo_hasta,
        dia_hasta_incluido=dia_hasta_incluido,
        tratamiento=tratamiento,
        criterio_reparto=criterio_reparto,
        nombre_documento=nombre_documento,
    )

    apunte = ApunteContable(
        inmueble=inmueble,
        **datos,
    )

    _preparar_distribuciones(apunte)

    return apunte


def preparar_registro_contable(
    *,
    inmueble: Inmueble,
    categorias: dict[str, CategoriaContable],
    crear_movimiento: bool = True,
    contrato: Contrato | None = None,
    fecha_prevista_desde: date | None = None,
    fecha_prevista_hasta: date | None = None,
    calcular_imputaciones: bool = False,
    **datos_apunte,
) -> RegistroContablePreparado:
    """Prepara un apunte y su movimiento previsto, sin persistirlos."""

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=categorias,
        **datos_apunte,
    )

    movimiento = None

    if crear_movimiento:
        movimiento = crear_movimiento_desde_apunte(
            apunte=apunte,
            contrato=contrato,
            fecha_prevista_desde=fecha_prevista_desde,
            fecha_prevista_hasta=fecha_prevista_hasta,
        )

    imputaciones = ()
    importe_propietario = 0

    if calcular_imputaciones:
        if apunte.naturaleza != "GASTO":
            raise ContabilidadError(
                "Solo pueden calcularse imputaciones "
                "contractuales de gastos."
            )

        imputaciones_calculadas, importe_propietario = (
            preparar_imputaciones_contrato(
                apunte=apunte,
            )
        )

        imputaciones = tuple(imputaciones_calculadas)

    return RegistroContablePreparado(
        apunte=apunte,
        movimiento_previsto=movimiento,
        imputaciones_contrato=imputaciones,
        importe_propietario=importe_propietario,
    )


def preparar_apuntes_automaticos(
    session: Session,
    *,
    configurados: list[ApunteAutomatico],
    categorias: dict[str, CategoriaContable],
    periodo: date,
) -> list[ApunteAutomaticoPreparado]:
    """Prepara los apuntes mensuales y sus movimientos previstos."""

    if periodo.day != 1:
        raise ContabilidadError(
            "El período debe comenzar el primer día del mes."
        )

    if not configurados:
        raise ContabilidadError(
            "No hay apuntes automáticos configurados."
        )

    # Primer y último día del período contable.
    periodo_desde = periodo

    ultimo_dia = monthrange(
        periodo.year,
        periodo.month,
    )[1]

    periodo_hasta = date(
        periodo.year,
        periodo.month,
        ultimo_dia,
    )

    # El previsto comienza el día 20 del mes anterior.
    mes_anterior = periodo - timedelta(days=1)

    fecha_prevista_desde = date(
        mes_anterior.year,
        mes_anterior.month,
        20,
    )

    fecha_prevista_hasta = periodo_hasta

    periodo_texto = periodo.strftime("%m/%Y")

    preparados = []
    identificadores = set()

    for configurado in configurados:
        referencia = configurado.inmueble_referencia.strip()
        categoria = configurado.categoria.strip().upper()
        subcategoria = configurado.subcategoria.strip().upper()

        inmueble = session.scalar(
            select(Inmueble).where(
                Inmueble.referencia == referencia
            )
        )

        if inmueble is None:
            raise ContabilidadError(
                f"No existe el inmueble {referencia}."
            )

        if not subcategoria:
            raise ContabilidadError(
                f"La categoría {categoria} exige una subcategoría."
            )

        try:
            validar_clasificacion_contable(
                categorias,
                "GASTO",
                categoria,
                subcategoria,
            )
        except ValueError as exc:
            raise ContabilidadError(str(exc)) from exc

        concepto = (
            f"{configurado.concepto.strip()} "
            f"{periodo_texto}"
        )

        # Identidad del apunte, sin incluir el importe.
        identificador = (
            inmueble.id,
            categoria,
            subcategoria,
            concepto,
            periodo_desde,
            periodo_hasta,
        )

        # Detectar duplicados dentro del propio archivo.
        if identificador in identificadores:
            raise ContabilidadError(
                f"Ya existe otro apunte automático "
                f"para {referencia}, {concepto}."
            )

        identificadores.add(identificador)

        # Detectar apuntes ya registrados en la base de datos,
        # incluidos los históricos sin subcategoría.
        existente = session.scalar(
            select(ApunteContable.id).where(
                ApunteContable.inmueble_id == inmueble.id,
                ApunteContable.naturaleza == "GASTO",
                ApunteContable.categoria == categoria,
                or_(
                    ApunteContable.subcategoria == subcategoria,
                    ApunteContable.subcategoria.is_(None),
                ),
                ApunteContable.concepto == concepto,
                ApunteContable.periodo_desde == periodo_desde,
                ApunteContable.periodo_hasta == periodo_hasta,
            )
        )

        if existente is not None:
            raise ContabilidadError(
                f"Ya existe un apunte para "
                f"{referencia}, {concepto}."
            )

        registro = preparar_registro_contable(
            inmueble=inmueble,
            categorias=categorias,
            fecha=periodo,
            naturaleza="GASTO",
            categoria=categoria,
            subcategoria=subcategoria,
            concepto=concepto,
            base=configurado.base,
            periodo_desde=periodo_desde,
            periodo_hasta=periodo_hasta,
            dia_hasta_incluido=True,
            tratamiento="CONTABILIZAR",
            fecha_prevista_desde=fecha_prevista_desde,
            fecha_prevista_hasta=fecha_prevista_hasta,
        )

        preparados.append(
            ApunteAutomaticoPreparado(
                apunte=registro.apunte,
                movimiento_previsto=registro.movimiento_previsto,
            )
        )

    return preparados


def validar_eliminacion_apunte_contable(
    session: Session,
    apunte: ApunteContable,
) -> None:
    """Comprueba si el apunte puede eliminarse."""

    factura_id = session.scalar(
        select(Factura.id).where(
            Factura.apunte_contable_id == apunte.id
        )
    )

    if factura_id is not None:
        raise ContabilidadError(
            "El apunte tiene una factura vinculada. "
            "Debe eliminarse la factura desde Facturación."
        )

    if _tiene_imputaciones_persistidas(apunte):
        raise ContabilidadError(
            "No puede eliminarse un apunte con "
            "imputaciones de contrato persistidas."
        )

    if any(
        movimiento.estado in {"CONCILIADO", "PARCIAL"}
        for movimiento in apunte.movimientos_previstos
    ):
        raise ContabilidadError(
            "No puede eliminarse un apunte que tiene "
            "movimientos conciliados."
        )


def eliminar_apunte_contable(
    session: Session,
    apunte: ApunteContable,
) -> None:
    """Elimina un apunte y sus movimientos todavía pendientes."""

    validar_eliminacion_apunte_contable(session, apunte)

    for movimiento in list(
        apunte.movimientos_previstos
    ):
        session.delete(movimiento)

    _eliminar_distribuciones(
        session,
        apunte,
    )

    session.delete(apunte)


def validar_modificacion_con_movimientos(
    *,
    apunte: ApunteContable,
    inmueble: Inmueble,
    naturaleza: str,
    total: int,
    importe_negativo: bool,
) -> None:
    """Valida cambios incompatibles con movimientos ya conciliados."""

    if not _tiene_movimientos_conciliados(apunte):
        return

    datos = {
        "naturaleza": naturaleza,
        "total": total,
        "importe_negativo": importe_negativo,
    }

    if _cambian_campos_protegidos(
        apunte=apunte,
        inmueble=inmueble,
        datos=datos,
        campos=CAMPOS_PROTEGIDOS_CONCILIACION,
    ):
        raise ContabilidadError(
            "No puede cambiarse el inmueble, la naturaleza "
            "o el importe (incluido su signo) de un apunte "
            "con un movimiento conciliado total o parcialmente."
        )


def validar_modificacion_con_factura(
    *,
    session: Session,
    apunte: ApunteContable,
    inmueble: Inmueble,
    datos: dict,
) -> None:
    """Protege los datos contables de una factura vinculada."""

    if not _tiene_factura_vinculada(session, apunte):
        return

    if _cambian_campos_protegidos(
        apunte=apunte,
        inmueble=inmueble,
        datos=datos,
        campos=CAMPOS_PROTEGIDOS_FACTURA,
    ):
        raise ContabilidadError(
            "No pueden modificarse los datos protegidos "
            "de un apunte con una factura vinculada. "
            "Si necesita corregir la factura, debe hacerlo "
            "desde Facturación."
        )


def validar_modificacion_alquiler_vinculado(
    *,
    apunte: ApunteContable,
    inmueble: Inmueble,
    datos: dict,
) -> None:
    """Protege la identidad de un alquiler vinculado a un contrato."""

    if not _es_alquiler_vinculado(apunte):
        return

    if _cambian_campos_protegidos(
        apunte=apunte,
        inmueble=inmueble,
        datos=datos,
        campos=CAMPOS_PROTEGIDOS_ALQUILER,
    ):
        raise ContabilidadError(
            "No puede modificarse la identidad de un "
            "alquiler vinculado a un contrato. "
            "Si necesita corregir estos datos, debe "
            "eliminar el apunte y contabilizarlo de nuevo, "
            "siempre que su eliminación esté permitida."
        )

    if datos["fecha"] != apunte.fecha:
        for movimiento in apunte.movimientos_previstos:
            if movimiento.contrato is None:
                continue

            try:
                resolver_contrato_alquiler(
                    apunte,
                    contrato=movimiento.contrato,
                    fecha=datos["fecha"],
                )
            except ContratoNoIdentificableError as exc:
                raise ContabilidadError(str(exc)) from exc


def puede_reclasificarse_como_alquiler(
    apunte: ApunteContable,
) -> bool:
    """Indica si la conciliación permite reclasificar como alquiler."""

    return (
        apunte.naturaleza == "INGRESO"
        and apunte.categoria == "ING_INGRESOS"
        and apunte.subcategoria == "ALQUILERES"
    ) or not _tiene_movimientos_conciliados(apunte)


def validar_reclasificacion_como_alquiler(
    *,
    apunte: ApunteContable,
    inmueble: Inmueble,
    datos: dict,
) -> Contrato | None:
    """Valida una reclasificación e identifica su contrato."""

    era_alquiler = (
        apunte.naturaleza == "INGRESO"
        and apunte.categoria == "ING_INGRESOS"
        and apunte.subcategoria == "ALQUILERES"
    )

    sera_alquiler = (
        datos["naturaleza"] == "INGRESO"
        and datos["categoria"] == "ING_INGRESOS"
        and datos["subcategoria"] == "ALQUILERES"
    )

    if era_alquiler or not sera_alquiler:
        return None

    if not apunte.movimientos_previstos:
        return None

    if not puede_reclasificarse_como_alquiler(apunte):
        raise ContabilidadError(
            "No puede reclasificarse como alquiler un "
            "apunte con movimientos conciliados total "
            "o parcialmente."
        )

    try:
        contrato = resolver_contrato_alquiler(
            apunte,
            fecha=datos["fecha"],
            inmueble=inmueble,
        )
    except ContratoNoIdentificableError as exc:
        raise ContabilidadError(str(exc)) from exc

    if (
        datos["periodo_desde"] is not None
        and datos["periodo_hasta"] is not None
    ):
        movimiento_existente = buscar_movimiento_alquiler(
            contrato,
            datos["periodo_desde"],
            datos["periodo_hasta"],
        )

        if movimiento_existente is not None:
            raise ContabilidadError(
                "El ingreso de este contrato y período "
                "ya está contabilizado."
            )

    return contrato


def validar_modificacion_apunte_contable(
    *,
    session: Session,
    apunte: ApunteContable,
    inmueble: Inmueble,
    datos: dict,
) -> Contrato | None:
    """Comprueba las restricciones de modificación de un apunte."""

    validar_modificacion_con_factura(
        session=session,
        apunte=apunte,
        inmueble=inmueble,
        datos=datos,
    )

    validar_modificacion_alquiler_vinculado(
        apunte=apunte,
        inmueble=inmueble,
        datos=datos,
    )

    validar_modificacion_con_movimientos(
        apunte=apunte,
        inmueble=inmueble,
        naturaleza=datos["naturaleza"],
        total=datos["total"],
        importe_negativo=datos["importe_negativo"],
    )

    validar_modificacion_con_imputaciones(
        apunte=apunte,
        inmueble=inmueble,
        naturaleza=datos["naturaleza"],
        fecha=datos["fecha"],
        base=datos["base"],
        iva_importe=datos["iva_importe"],
        retencion_importe=datos["retencion_importe"],
        importe_negativo=datos["importe_negativo"],
        periodo_desde=datos["periodo_desde"],
        periodo_hasta=datos["periodo_hasta"],
        dia_hasta_incluido=datos["dia_hasta_incluido"],
        tratamiento=datos["tratamiento"],
        criterio_reparto=datos["criterio_reparto"],
    )

    return validar_reclasificacion_como_alquiler(
        apunte=apunte,
        inmueble=inmueble,
        datos=datos,
    )


def preparar_modificacion_apunte_contable(
    session: Session,
    *,
    apunte: ApunteContable,
    inmueble: Inmueble,
    **valores,
) -> tuple[dict, Contrato | None]:
    """Valida una modificación sin alterar el apunte persistido."""

    _validar_inmueble_apunte(
        inmueble,
        apunte_original=apunte,
    )

    datos = _datos_apunte_contable(
        apunte_original=apunte,
        **valores,
    )

    contrato_reclasificacion = (
        validar_modificacion_apunte_contable(
            session=session,
            apunte=apunte,
            inmueble=inmueble,
            datos=datos,
        )
    )

    return datos, contrato_reclasificacion


def modificar_apunte_contable(
    session: Session,
    apunte: ApunteContable,
    inmueble: Inmueble,
    categorias: dict[str, CategoriaContable],
    fecha: date,
    naturaleza: str,
    categoria: str,
    concepto: str,
    base: int,
    subcategoria: str = "",
    iva_importe: int = 0,
    retencion_importe: int = 0,
    importe_negativo: bool = False,
    tercero_nombre: str = "",
    tercero_nif: str = "",
    referencia_documento: str = "",
    ruta_documento: str = "",
    notas: str = "",
    periodo_desde: date | None = None,
    periodo_hasta: date | None = None,
    dia_hasta_incluido: bool | None = None,
    tratamiento: str = "CONTABILIZAR",
    criterio_reparto: str | None = None,
    nombre_documento: str = "",
) -> ApunteContable:
    """Modifica un apunte después de validar todos sus datos."""

    datos, contrato_reclasificacion = (
        preparar_modificacion_apunte_contable(
            session,
            apunte=apunte,
            inmueble=inmueble,
            categorias=categorias,
            fecha=fecha,
            naturaleza=naturaleza,
            categoria=categoria,
            subcategoria=subcategoria,
            concepto=concepto,
            base=base,
            iva_importe=iva_importe,
            retencion_importe=retencion_importe,
            importe_negativo=importe_negativo,
            tercero_nombre=tercero_nombre,
            tercero_nif=tercero_nif,
            referencia_documento=referencia_documento,
            ruta_documento=ruta_documento,
            notas=notas,
            periodo_desde=periodo_desde,
            periodo_hasta=periodo_hasta,
            dia_hasta_incluido=dia_hasta_incluido,
            tratamiento=tratamiento,
            criterio_reparto=criterio_reparto,
            nombre_documento=nombre_documento,
        )
    )

    recalcular_distribuciones = (
        inmueble is not apunte.inmueble
        or datos["base"] != apunte.base
        or datos["iva_importe"] != apunte.iva_importe
        or datos["retencion_importe"]
        != apunte.retencion_importe
    )

    if recalcular_distribuciones:
        _eliminar_distribuciones(
            session,
            apunte,
        )

    if inspect(apunte).persistent:
        session.flush()

    apunte.inmueble = inmueble

    for campo, valor in datos.items():
        setattr(apunte, campo, valor)

    if recalcular_distribuciones:
        _preparar_distribuciones(apunte)

    for movimiento in apunte.movimientos_previstos:
        movimiento.inmueble = apunte.inmueble
        movimiento.naturaleza = naturaleza_prevista_apunte(apunte)
        movimiento.concepto = apunte.concepto
        movimiento.importe_esperado = apunte.total
        movimiento.contraparte = apunte.tercero_nombre

        if contrato_reclasificacion is not None:
            movimiento.contrato = contrato_reclasificacion

    return apunte


def validar_modificacion_con_imputaciones(
    *,
    apunte: ApunteContable,
    inmueble: Inmueble,
    naturaleza: str,
    fecha: date,
    base: int,
    iva_importe: int,
    retencion_importe: int,
    importe_negativo: bool,
    periodo_desde: date | None,
    periodo_hasta: date | None,
    dia_hasta_incluido: bool | None,
    tratamiento: str,
    criterio_reparto: str | None,
) -> None:
    """Impide invalidar imputaciones de contrato ya persistidas."""

    imputaciones_guardadas = _imputaciones_persistidas(apunte)

    if not imputaciones_guardadas:
        return

    datos = {
        "naturaleza": naturaleza,
        "fecha": fecha,
        "base": base,
        "iva_importe": iva_importe,
        "retencion_importe": retencion_importe,
        "importe_negativo": importe_negativo,
        "periodo_desde": periodo_desde,
        "periodo_hasta": periodo_hasta,
        "dia_hasta_incluido": dia_hasta_incluido,
        "tratamiento": tratamiento,
    }

    if _cambian_campos_protegidos(
        apunte=apunte,
        inmueble=inmueble,
        datos=datos,
        campos=CAMPOS_PROTEGIDOS_IMPUTACIONES,
    ):
        raise ContabilidadError(
            "No pueden modificarse los datos que afectan al reparto "
            "de un apunte con imputaciones de contrato persistidas."
        )

    if (
        criterio_reparto is not None
        and criterio_reparto != apunte.criterio_reparto
    ):
        _validar_cambio_criterio_reparto(
            apunte=apunte,
            criterio_reparto=criterio_reparto,
            imputaciones_guardadas=imputaciones_guardadas,
        )


def _clave_imputacion(
    imputacion: ImputacionContrato,
) -> tuple:
    """Identifica el origen, contrato e importes de una imputación."""

    return (
        imputacion.apunte_id,
        imputacion.distribucion_apunte_id,
        imputacion.contrato_id,
        imputacion.base,
        imputacion.iva_importe,
        imputacion.retencion_importe,
        imputacion.importe,
    )


def _validar_cambio_criterio_reparto(
    *,
    apunte: ApunteContable,
    criterio_reparto: str,
    imputaciones_guardadas: list[ImputacionContrato],
) -> None:
    """Comprueba que el nuevo reparto conserva las imputaciones históricas."""

    calculadas, _ = preparar_imputaciones_contrato(
        apunte=apunte,
        criterio_reparto=criterio_reparto,
    )

    claves_calculadas = {
        _clave_imputacion(imputacion)
        for imputacion in calculadas
    }

    if any(
        _clave_imputacion(imputacion) not in claves_calculadas
        for imputacion in imputaciones_guardadas
    ):
        raise ContabilidadError(
            "No puede modificarse el criterio de reparto "
            "porque existen imputaciones de contrato "
            "incompatibles con el nuevo reparto. "
            "Revise las relaciones del apunte."
        )



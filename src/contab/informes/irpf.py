"""Prepara los datos del informe anual de IRPF."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from contab.calculos import redondear_division
from contab.conciliacion.services import (
    ContratoNoIdentificableError,
    resolver_contrato_alquiler,
)
from contab.config import CategoriaContable
from contab.fiscalidad import (
    calcular_renta_imputada,
    importe_correspondiente_titular,
    porcentaje_imputacion_irpf,
)
from contab.informes.gastos_irpf import preparar_gastos_ordinarios
from contab.informes.services import (
    _importe_firmado,
    destinos_apunte,
    importes_ingreso,
)
from contab.models import (
    ApunteContable,
    Contrato,
    DatosFiscalesInmueble,
    DistribucionApunte,
    Inmueble,
)
from contab.periodos import (
    intervalos_contratos,
    periodo_titularidad,
)



class PeriodosIRPFError(ValueError):
    """Indica una incoherencia en los períodos del informe IRPF."""


@dataclass(frozen=True)
class PeriodoIRPF:
    """Período arrendado o desalquilado de una unidad."""

    unidad: Inmueble
    desde: date
    hasta: date
    contrato: Contrato | None
    numero_contrato: int | None = None

    @property
    def dias(self) -> int:
        return (self.hasta - self.desde).days + 1

    @property
    def desalquilado(self) -> bool:
        return self.contrato is None

    @property
    def inicio_contrato(self) -> date | None:
        if self.contrato is None:
            return None

        return self.contrato.fecha_inicio

    @property
    def fin_contrato(self) -> date | None:
        if self.contrato is None:
            return None

        return self.contrato.fecha_fin

    @property
    def nifs(self) -> tuple[str, ...]:
        if self.contrato is None:
            return ()

        return tuple(
            titular.inquilino.nif
            for titular in sorted(
                self.contrato.titulares,
                key=lambda titular: titular.orden,
            )
        )

    @property
    def etiqueta(self) -> str:
        if self.desalquilado:
            descripcion = "Desalquilado"
        elif self.numero_contrato is None:
            descripcion = "Contrato"
        else:
            descripcion = f"Contrato {self.numero_contrato}"

        return f"{self.unidad.referencia} — {descripcion}"


@dataclass(frozen=True)
class ImputacionIRPF:
    """Parte de un apunte asignada a un período."""

    periodo: PeriodoIRPF
    importe: int


@dataclass(frozen=True)
class RepartoIRPF:
    """Distribución de un apunte entre varios períodos."""

    fecha: date
    concepto: str
    categoria: str
    desde: date
    hasta: date
    importe_original: int
    imputaciones: list[ImputacionIRPF]


@dataclass(frozen=True)
class LineaIRPF:
    """Apunte incluido en el detalle de un contrato."""

    fecha: date
    concepto: str
    categoria: str
    importe: int
    es_ingreso: bool
    iva_importe: int = 0
    retencion_importe: int = 0


@dataclass(frozen=True)
class IngresoComplementarioIRPF:
    """Ingreso que se presenta fuera del detalle de los contratos."""

    unidad: Inmueble
    linea: LineaIRPF
    tercero_nombre: str = ""
    tercero_nif: str = ""
    motivo: str | None = None


@dataclass(frozen=True)
class DetallePeriodoIRPF:
    """Detalle de un período del ejercicio."""

    periodo: PeriodoIRPF
    lineas: list[LineaIRPF]

    @property
    def ingresos(self) -> int:
        return sum(
            linea.importe
            for linea in self.lineas
            if linea.es_ingreso
        )

    @property
    def gastos(self) -> int:
        return sum(
            linea.importe
            for linea in self.lineas
            if not linea.es_ingreso
        )

    @property
    def iva_repercutido(self) -> int:
        return sum(
            linea.iva_importe
            for linea in self.lineas
            if linea.es_ingreso
        )

    @property
    def retenciones(self) -> int:
        return sum(
            linea.retencion_importe
            for linea in self.lineas
            if linea.es_ingreso
        )


@dataclass(frozen=True)
class FilaResumenIRPF:
    """Importes de un concepto fiscal para cada contrato."""

    concepto: str
    importes: list[int]

    @property
    def total(self) -> int:
        return sum(self.importes)


@dataclass(frozen=True)
class ResumenIRPF:
    """Datos necesarios para cumplimentar la declaración."""

    contratos: list[PeriodoIRPF]
    filas: list[FilaResumenIRPF]
    desalquilados: list[PeriodoIRPF]
    dias_equivalentes_desalquilado: Decimal
    porcentaje_imputacion: int | None
    renta_imputada: int | None
    aviso_renta_imputada: str | None
    rendimiento_neto_reducido: int
    retenciones: int
    mostrar_iva: bool
    mostrar_retenciones: bool


@dataclass(frozen=True)
class InformeIRPF:
    """Contenido completo del informe anual.

    Los importes se expresan en céntimos de euro
    y los porcentajes en centésimas de porcentaje.
    """

    inmueble: Inmueble
    anio: int
    datos_fiscales: DatosFiscalesInmueble | None
    amortizacion_anterior_registrada: int | None
    resumen: ResumenIRPF
    repartos: list[RepartoIRPF]
    detalle: list[DetallePeriodoIRPF]
    ingresos_sin_asignar: list[IngresoComplementarioIRPF]
    rentas_comunidad: list[IngresoComplementarioIRPF]

    @property
    def rentas_comunidad_titular(self) -> int:
        return importe_correspondiente_titular(
            sum(
                ingreso.linea.importe
                for ingreso in self.rentas_comunidad
            ),
            self.inmueble.porcentaje_titular,
        )

    @property
    def retenciones_comunidad_titular(self) -> int:
        return importe_correspondiente_titular(
            sum(
                ingreso.linea.retencion_importe
                for ingreso in self.rentas_comunidad
            ),
            self.inmueble.porcentaje_titular,
        )


def _periodos_unidad(
    unidad: Inmueble,
    desde: date,
    hasta: date,
) -> list[PeriodoIRPF]:
    """Construye los períodos arrendados y desalquilados de una unidad."""

    intervalos = sorted(
        intervalos_contratos(
            unidad,
            desde,
            hasta,
        ),
        key=lambda intervalo: (
            intervalo[1],
            intervalo[2],
        ),
    )

    periodos = []

    siguiente_dia = desde

    for numero, (contrato, inicio, fin) in enumerate(
        intervalos,
        start=1,
    ):
        if siguiente_dia is None or inicio < siguiente_dia:
            raise PeriodosIRPFError(
                f"Hay contratos solapados en "
                f"{unidad.referencia} durante el ejercicio."
            )

        # Incorporar el intervalo desalquilado
        # anterior al contrato, si existe.
        if siguiente_dia < inicio:
            periodos.append(
                PeriodoIRPF(
                    unidad=unidad,
                    desde=siguiente_dia,
                    hasta=inicio - timedelta(days=1),
                    contrato=None,
                )
            )

        # Incorporar el período arrendado.
        periodos.append(
            PeriodoIRPF(
                unidad=unidad,
                desde=inicio,
                hasta=fin,
                contrato=contrato,
                numero_contrato=numero,
            )
        )

        siguiente_dia = (
            fin + timedelta(days=1)
            if fin < hasta
            else None
        )

    # Incorporar los días desalquilados posteriores
    # al último contrato, o todo el intervalo si
    # no ha existido ningún contrato.
    if siguiente_dia is not None:
        periodos.append(
            PeriodoIRPF(
                unidad=unidad,
                desde=siguiente_dia,
                hasta=hasta,
                contrato=None,
            )
        )

    return periodos


def _determinar_periodos(
    inmueble: Inmueble,
    anio: int,
) -> list[PeriodoIRPF]:
    """Determina los períodos arrendados y desalquilados."""

    titularidad = periodo_titularidad(
        inmueble,
        date(anio, 1, 1),
        min(
            date(anio, 12, 31),
            date.today(),
        ),
    )

    if titularidad is None:
        return []

    desde, hasta = titularidad

    unidades = (
        inmueble.locales
        if inmueble.tipo == "T"
        else [inmueble]
    )

    periodos = []

    for unidad in unidades:
        periodos.extend(
            _periodos_unidad(
                unidad,
                desde,
                hasta,
            )
        )

    return sorted(
        periodos,
        key=lambda periodo: (
            periodo.desde,
            periodo.unidad.referencia,
        ),
    )


def _identificar_contrato_ingreso(
    apunte: ApunteContable,
    unidad: Inmueble,
    contratos_facturas: dict[ApunteContable, set[Contrato]],
    contratos_ejercicio: set[Contrato],
) -> tuple[Contrato | None, str | None]:
    """Identifica el contrato al que corresponde un alquiler."""

    vinculados = set(
        contratos_facturas.get(apunte, ())
    )

    vinculados.update(
        movimiento.contrato
        for movimiento in apunte.movimientos_previstos
        if movimiento.contrato is not None
    )

    if len(vinculados) > 1:
        return (
            None,
            "El apunte está vinculado a varios contratos.",
        )

    if vinculados:
        contrato = next(iter(vinculados))

    elif (
        apunte.periodo_desde is not None
        and apunte.periodo_hasta is not None
    ):
        hasta = apunte.periodo_hasta

        if not apunte.dia_hasta_incluido:
            hasta -= timedelta(days=1)

        candidatos = [
            contrato
            for contrato, _, _ in intervalos_contratos(
                unidad,
                apunte.periodo_desde,
                hasta,
            )
        ]

        if len(candidatos) != 1:
            return (
                None,
                "El período del apunte no identifica "
                "un único contrato.",
            )

        contrato = candidatos[0]

    else:
        try:
            contrato = resolver_contrato_alquiler(
                apunte,
                inmueble=unidad,
            )

        except ContratoNoIdentificableError as exc:
            return None, str(exc)

    if (
        contrato.inmueble is not unidad
        or contrato not in contratos_ejercicio
    ):
        return (
            None,
            "El contrato no corresponde a esta unidad "
            "o no figura en el ejercicio.",
        )

    return contrato, None


def _linea_ingreso(
    apunte: ApunteContable,
    distribucion: DistribucionApunte | None = None,
) -> LineaIRPF:
    """Prepara una línea de ingresos a partir de la contabilidad."""

    base, iva, retencion = importes_ingreso(
        apunte,
        distribucion,
    )

    categoria = (
        "Rentas de la comunidad"
        if apunte.subcategoria == "RENTAS_COMUNIDAD"
        else "Alquileres"
    )

    return LineaIRPF(
        fecha=apunte.fecha,
        concepto=apunte.concepto,
        categoria=categoria,
        importe=base,
        es_ingreso=True,
        iva_importe=iva,
        retencion_importe=retencion,
    )


def _preparar_ingresos(
    inmueble: Inmueble,
    anio: int,
    periodos: list[PeriodoIRPF],
) -> tuple[
    dict[Contrato, list[LineaIRPF]],
    list[IngresoComplementarioIRPF],
    list[IngresoComplementarioIRPF],
]:
    """Selecciona y clasifica los ingresos contables del ejercicio."""

    ingresos_por_contrato = {}
    ingresos_sin_asignar = []
    rentas_comunidad = []

    unidades = (
        [inmueble, *inmueble.locales]
        if inmueble.tipo == "T"
        else [inmueble]
    )

    contratos_ejercicio = {
        periodo.contrato
        for periodo in periodos
        if periodo.contrato is not None
    }

    # Identificar los contratos vinculados mediante facturas.
    contratos_facturas = {}

    for unidad in unidades:
        for contrato in unidad.contratos:
            for factura in contrato.facturas:
                if (
                    factura.estado == "EMITIDA"
                    and factura.apunte_contable is not None
                ):
                    contratos_facturas.setdefault(
                        factura.apunte_contable,
                        set(),
                    ).add(contrato)

    # Seleccionar los ingresos registrados en el ejercicio.
    hoy = date.today()

    apuntes = sorted(
        (
            apunte
            for unidad in unidades
            for apunte in unidad.apuntes_contables
            if apunte.fecha.year == anio
            and apunte.fecha <= hoy
            and apunte.naturaleza == "INGRESO"
            and apunte.categoria == "ING_INGRESOS"
            and apunte.subcategoria in (
                "ALQUILERES",
                "RENTAS_COMUNIDAD",
            )
            and apunte.tratamiento == "CONTABILIZAR"
        ),
        key=lambda apunte: (
            apunte.fecha,
            apunte.id or 0,
        ),
    )

    def ingreso_complementario(
        apunte,
        unidad,
        linea,
        motivo=None,
    ):
        return IngresoComplementarioIRPF(
            unidad=unidad,
            linea=linea,
            tercero_nombre=apunte.tercero_nombre or "",
            tercero_nif=apunte.tercero_nif or "",
            motivo=motivo,
        )

    for apunte in apuntes:

        # Las rentas atribuidas por comunidades se presentan
        # separadamente de los alquileres.
        if apunte.subcategoria == "RENTAS_COMUNIDAD":
            rentas_comunidad.append(
                ingreso_complementario(
                    apunte,
                    apunte.inmueble,
                    _linea_ingreso(apunte),
                )
            )
            continue

        # Utilizar las distribuciones contables existentes.
        destinos = destinos_apunte(apunte)

        if destinos is None:
            ingresos_sin_asignar.append(
                ingreso_complementario(
                    apunte,
                    apunte.inmueble,
                    _linea_ingreso(apunte),
                    "El apunte no dispone de una "
                    "distribución completa y coherente.",
                )
            )
            continue

        # Asociar cada ingreso a su contrato.
        for unidad, distribucion in destinos:
            linea = _linea_ingreso(
                apunte,
                distribucion,
            )

            contrato, motivo = _identificar_contrato_ingreso(
                apunte,
                unidad,
                contratos_facturas,
                contratos_ejercicio,
            )

            if contrato is None:
                ingresos_sin_asignar.append(
                    ingreso_complementario(
                        apunte,
                        unidad,
                        linea,
                        motivo,
                    )
                )
            else:
                ingresos_por_contrato.setdefault(
                    contrato,
                    [],
                ).append(linea)

    return (
        ingresos_por_contrato,
        ingresos_sin_asignar,
        rentas_comunidad,
    )


def _linea_gasto(
    apunte: ApunteContable,
    distribucion: DistribucionApunte | None,
    categorias: dict[str, CategoriaContable],
) -> LineaIRPF:
    """Prepara una línea de gasto a partir de la contabilidad."""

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

    origen = (
        distribucion
        if distribucion is not None
        else apunte
    )

    return LineaIRPF(
        fecha=apunte.fecha,
        concepto=apunte.concepto,
        categoria=categoria.nombre,
        importe=_importe_firmado(
            apunte,
            origen.base,
        ),
        es_ingreso=False,
    )


def _preparar_repartos(
    periodos: list[PeriodoIRPF],
    anio: int,
) -> list[RepartoIRPF]:
    """Prepara los repartos de los gastos entre períodos."""

    if not periodos:
        return []

    # Gastos anuales simulados para visualizar el reparto.
    repartos = []

    for concepto, categoria, importe_diario in (
        ("Seguro anual", "Primas de seguros", 100),
        ("IBI", "Tributos", 200),
    ):
        imputaciones = [
            ImputacionIRPF(
                periodo=periodo,
                importe=redondear_division(
                    importe_diario
                    * periodo.dias
                    * periodo.unidad.participacion,
                    10000,
                ),
            )
            for periodo in periodos
        ]

        repartos.append(
            RepartoIRPF(
                fecha=date(anio, 1, 1),
                concepto=concepto,
                categoria=categoria,
                desde=date(anio, 1, 1),
                hasta=date(anio, 12, 31),
                importe_original=sum(
                    i.importe for i in imputaciones
                ),
                imputaciones=imputaciones,
            )
        )

    return repartos


def _preparar_detalle(
    periodos: list[PeriodoIRPF],
    repartos: list[RepartoIRPF],
    ingresos_por_contrato: dict[Contrato, list[LineaIRPF]],
    gastos_por_contrato: dict[Contrato, list[LineaIRPF]],
) -> list[DetallePeriodoIRPF]:
    """Prepara los ingresos y gastos de cada contrato."""

    detalle = []

    for periodo in periodos:
        lineas = []

        if not periodo.desalquilado:

            # Incorporar los ingresos reales del contrato.
            lineas.extend(
                ingresos_por_contrato.get(
                    periodo.contrato,
                    (),
                )
            )

            # Incorporar los gastos ordinarios reales.
            lineas.extend(
                gastos_por_contrato.get(
                    periodo.contrato,
                    (),
                )
            )

            # Incorporar la parte correspondiente de
            # los apuntes que han sido repartidos.
            for reparto in repartos:
                for imputacion in reparto.imputaciones:
                    if imputacion.periodo == periodo:
                        lineas.append(
                            LineaIRPF(
                                fecha=reparto.fecha,
                                concepto=reparto.concepto,
                                categoria=reparto.categoria,
                                importe=imputacion.importe,
                                es_ingreso=False,
                            )
                        )

        detalle.append(
            DetallePeriodoIRPF(
                periodo=periodo,
                lineas=sorted(
                    lineas,
                    key=lambda linea: linea.fecha,
                ),
            )
        )

    return detalle


def _preparar_resumen(
    inmueble: Inmueble,
    anio: int,
    datos_fiscales: DatosFiscalesInmueble | None,
    detalle: list[DetallePeriodoIRPF],
) -> ResumenIRPF:
    """Agrupa los importes necesarios para el resumen fiscal."""

    arrendados = [
        d for d in detalle
        if not d.periodo.desalquilado
    ]

    desalquilados = [
        d.periodo for d in detalle
        if d.periodo.desalquilado
    ]

    def importe_titular(importe: int) -> int:
        return importe_correspondiente_titular(
            importe,
            inmueble.porcentaje_titular,
        )

    ingresos = [
        importe_titular(d.ingresos)
        for d in arrendados
    ]

    gastos = [0] * len(arrendados)

    iva = [
        importe_titular(d.iva_repercutido)
        for d in arrendados
    ]

    retenciones = [
        importe_titular(d.retenciones)
        for d in arrendados
    ]

    filas = [
        FilaResumenIRPF("Ingresos íntegros", ingresos)
    ]

    categorias_gasto = sorted({
        linea.categoria
        for d in arrendados
        for linea in d.lineas
        if not linea.es_ingreso
    })

    for categoria in categorias_gasto:
        importes = [
            importe_titular(
                sum(
                    linea.importe
                    for linea in d.lineas
                    if (
                        not linea.es_ingreso
                        and linea.categoria == categoria
                    )
                )
            )
            for d in arrendados
        ]

        filas.append(
            FilaResumenIRPF(categoria, importes)
        )

        gastos = [
            acumulado + importe
            for acumulado, importe in zip(
                gastos,
                importes,
            )
        ]

    filas.append(
        FilaResumenIRPF(
            "Total gastos contabilizados",
            gastos,
        )
    )

    # Amortización simulada.
    amortizaciones = [
        importe_titular(d.periodo.dias * 300)
        for d in arrendados
    ]

    filas.append(
        FilaResumenIRPF(
            "Amortización",
            amortizaciones,
        )
    )

    rendimientos_netos = [
        ingreso - gasto - amortizacion
        for ingreso, gasto, amortizacion in zip(
            ingresos,
            gastos,
            amortizaciones,
        )
    ]

    filas.append(
        FilaResumenIRPF(
            "Rendimiento neto antes de reducciones",
            rendimientos_netos,
        )
    )

    # Reducción simulada por arrendamiento de vivienda.
    reducciones = [
        redondear_division(
            max(0, rendimiento),
            2,
        )
        if d.periodo.unidad.tipo == "P"
        else 0
        for d, rendimiento in zip(
            arrendados,
            rendimientos_netos,
        )
    ]

    if any(reducciones):
        filas.append(
            FilaResumenIRPF(
                "Reducción por arrendamiento de vivienda",
                reducciones,
            )
        )

    rendimientos_reducidos = [
        rendimiento - reduccion
        for rendimiento, reduccion in zip(
            rendimientos_netos,
            reducciones,
        )
    ]

    filas.append(
        FilaResumenIRPF(
            "Rendimiento neto reducido",
            rendimientos_reducidos,
        )
    )

    # Determinar si existe información de IVA
    # o retenciones en los ingresos.
    mostrar_iva = any(
        linea.iva_importe
        for d in arrendados
        for linea in d.lineas
        if linea.es_ingreso
    )

    mostrar_retenciones = any(
        linea.retencion_importe
        for d in arrendados
        for linea in d.lineas
        if linea.es_ingreso
    )

    if mostrar_retenciones:
        filas.append(
            FilaResumenIRPF(
                "Retenciones",
                retenciones,
            )
        )

    if mostrar_iva:
        filas.append(
            FilaResumenIRPF(
                "IVA repercutido",
                iva,
            )
        )

    dias_ponderados = sum(
        p.dias * p.unidad.participacion
        for p in desalquilados
    )

    porcentaje, renta_imputada, aviso = (
        _preparar_renta_imputada(
            inmueble,
            anio,
            datos_fiscales,
            dias_ponderados,
        )
    )

    return ResumenIRPF(
        contratos=[d.periodo for d in arrendados],
        filas=filas,
        desalquilados=desalquilados,
        dias_equivalentes_desalquilado=(
            Decimal(dias_ponderados) / 10000
        ),
        porcentaje_imputacion=porcentaje,
        renta_imputada=renta_imputada,
        aviso_renta_imputada=aviso,
        rendimiento_neto_reducido=sum(
            rendimientos_reducidos
        ),
        retenciones=sum(retenciones),
        mostrar_iva=mostrar_iva,
        mostrar_retenciones=mostrar_retenciones,
    )


def _preparar_renta_imputada(
    inmueble: Inmueble,
    anio: int,
    datos_fiscales: DatosFiscalesInmueble | None,
    dias_ponderados: int,
) -> tuple[int | None, int | None, str | None]:
    """Prepara el porcentaje, importe y aviso de la renta imputada."""

    # Una titularidad del 0 % no genera renta imputada.
    if inmueble.porcentaje_titular == 0:
        return None, 0, None

    # Comprobar la integridad de las participaciones
    # de los locales de un inmueble subdividido.
    if inmueble.tipo == "T":
        participacion_total = sum(
            local.participacion
            for local in inmueble.locales
        )

        if participacion_total != 10000:
            titularidad = periodo_titularidad(
                inmueble,
                date(anio, 1, 1),
                min(
                    date(anio, 12, 31),
                    date.today(),
                ),
            )

            if titularidad is not None:
                return (
                    None,
                    None,
                    "Las participaciones de los locales "
                    "no suman el 100 %.",
                )

    # Si no existen días desalquilados, no es
    # necesario disponer de los datos catastrales.
    if dias_ponderados == 0:
        return None, 0, None

    if datos_fiscales is None:
        return (
            None,
            None,
            "Faltan los datos fiscales del ejercicio.",
        )

    if datos_fiscales.valor_catastral <= 0:
        return (
            None,
            None,
            "Falta un valor catastral positivo "
            "para el ejercicio.",
        )

    try:
        porcentaje = porcentaje_imputacion_irpf(
            anio,
            datos_fiscales.anio_revision_catastral,
        )

    except ValueError as exc:
        return None, None, str(exc)

    dias_anio = (
        date(anio, 12, 31) - date(anio, 1, 1)
    ).days + 1

    renta = calcular_renta_imputada(
        valor_catastral=datos_fiscales.valor_catastral,
        dias_ponderados=dias_ponderados,
        dias_anio=dias_anio,
        porcentaje_imputacion=porcentaje,
        porcentaje_titular=inmueble.porcentaje_titular,
    )

    return porcentaje, renta, None


def preparar_informe_irpf(
    inmueble: Inmueble,
    anio: int,
    categorias: dict[str, CategoriaContable] | None = None,
) -> InformeIRPF:
    """Prepara el contenido completo del informe anual."""

    datos_fiscales = next(
        (
            dato
            for dato in inmueble.datos_fiscales
            if dato.ejercicio == anio
        ),
        None,
    )

    amortizaciones_anteriores = [
        dato.amortizacion_aplicada
        for dato in inmueble.datos_fiscales
        if dato.ejercicio < anio
    ]

    amortizacion_anterior_registrada = (
        sum(amortizaciones_anteriores)
        if amortizaciones_anteriores
        else None
    )

    periodos = _determinar_periodos(inmueble, anio)

    (
        ingresos_por_contrato,
        ingresos_sin_asignar,
        rentas_comunidad,
    ) = _preparar_ingresos(
        inmueble,
        anio,
        periodos,
    )

    gastos_contables = preparar_gastos_ordinarios(
        inmueble=inmueble,
        anio=anio,
        hoy=date.today(),
        periodos=periodos,
    )

    gastos_por_contrato = {
        contrato: [
            _linea_gasto(
                apunte,
                distribucion,
                categorias or {},
            )
            for apunte, distribucion in gastos
        ]
        for contrato, gastos in gastos_contables.items()
    }

    repartos = _preparar_repartos(periodos, anio)

    detalle = _preparar_detalle(
        periodos,
        repartos,
        ingresos_por_contrato,
        gastos_por_contrato,
    )

    resumen = _preparar_resumen(
        inmueble,
        anio,
        datos_fiscales,
        detalle,
    )

    return InformeIRPF(
        inmueble=inmueble,
        anio=anio,
        datos_fiscales=datos_fiscales,
        amortizacion_anterior_registrada=(
            amortizacion_anterior_registrada
        ),
        resumen=resumen,
        repartos=repartos,
        detalle=detalle,
        ingresos_sin_asignar=ingresos_sin_asignar,
        rentas_comunidad=rentas_comunidad,
    )

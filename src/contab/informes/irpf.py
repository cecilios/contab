"""Prepara los datos del informe anual de IRPF."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from contab.calculos import redondear_division
from contab.fiscalidad import (
    calcular_renta_imputada,
    porcentaje_imputacion_irpf,
)
from contab.models import (
    Contrato,
    DatosFiscalesInmueble,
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
) -> list[DetallePeriodoIRPF]:
    """Prepara los ingresos y gastos de cada contrato."""

    detalle = []

    for periodo in periodos:
        lineas = []

        if not periodo.desalquilado:

            # Importes de alquiler, IVA y retenciones
            # simulados para diseñar el informe.
            importe_alquiler = periodo.dias * 3000

            iva = (
                redondear_division(
                    importe_alquiler * 21,
                    100,
                )
                if periodo.unidad.tipo in ("L", "G")
                else 0
            )

            retencion = (
                redondear_division(
                    importe_alquiler * 19,
                    100,
                )
                if periodo.unidad.tipo == "L"
                else 0
            )

            # Apuntes ordinarios simulados.
            lineas.extend([
                LineaIRPF(
                    fecha=periodo.desde,
                    concepto="Ingresos por alquiler",
                    categoria="Alquileres",
                    importe=importe_alquiler,
                    es_ingreso=True,
                    iva_importe=iva,
                    retencion_importe=retencion,
                ),
                LineaIRPF(
                    fecha=periodo.desde,
                    concepto="Reparación menor",
                    categoria="Reparación y conservación",
                    importe=7500,
                    es_ingreso=False,
                ),
            ])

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

    ingresos = [d.ingresos for d in arrendados]
    gastos = [d.gastos for d in arrendados]
    iva = [d.iva_repercutido for d in arrendados]
    retenciones = [d.retenciones for d in arrendados]

    filas = [
        FilaResumenIRPF("Ingresos íntegros", ingresos)
    ]

    for categoria in (
        "Reparación y conservación",
        "Tributos",
        "Primas de seguros",
    ):
        importes = [
            sum(
                linea.importe
                for linea in d.lineas
                if (
                    not linea.es_ingreso
                    and linea.categoria == categoria
                )
            )
            for d in arrendados
        ]

        filas.append(
            FilaResumenIRPF(categoria, importes)
        )

    filas.append(
        FilaResumenIRPF(
            "Total gastos contabilizados",
            gastos,
        )
    )

    # Amortización simulada.
    amortizaciones = [
        d.periodo.dias * 300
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
    repartos = _preparar_repartos(periodos, anio)
    detalle = _preparar_detalle(periodos, repartos)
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
    )

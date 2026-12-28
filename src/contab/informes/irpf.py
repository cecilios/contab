"""Prepara los datos del informe anual de IRPF."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from contab.calculos import redondear_division
from contab.conciliacion.services import (
    ContratoNoIdentificableError,
    resolver_contrato_alquiler,
)
from contab.config import CategoriaFiscalIRPF
from contab.fiscalidad import (
    calcular_renta_imputada,
    importe_correspondiente_titular,
    porcentaje_imputacion_irpf,
)
from contab.informes.amortizacion_irpf import (
    AmortizacionIRPF,
    preparar_amortizacion_irpf,
)
from contab.informes.gastos_irpf import (
    GastoComplementarioIRPF,
    ImputacionIRPF,
    RepartoIRPF,
    preparar_gastos_irpf,
)
from contab.informes.services import (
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
class LineaIRPF:
    """Apunte incluido en el detalle de un contrato."""

    fecha: date
    concepto: str
    categoria: str
    importe: int
    es_ingreso: bool
    iva_importe: int = 0
    retencion_importe: int = 0
    codigo_fiscal: str | None = None
    apunte_id: int | None = None
    tercero_nif: str = ""
    tercero_nombre: str = ""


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
class ProveedorIRPF:
    """Importe acumulado de un proveedor."""

    nif: str
    nombre: str
    importe: int


@dataclass(frozen=True)
class GastoProveedorIRPF:
    """Gasto individual incluido en el resto de proveedores."""

    apunte_id: int | None
    fecha: date
    concepto: str
    nif: str
    nombre: str
    importe: int


@dataclass(frozen=True)
class DesgloseProveedoresIRPF:
    """Desglose de proveedores de una categoría y contrato."""

    periodo: PeriodoIRPF
    codigo_fiscal: str
    categoria: str
    proveedores: list[ProveedorIRPF]
    resto_identificados: list[GastoProveedorIRPF]
    sin_nif: list[GastoProveedorIRPF]

    @property
    def total_resto_identificados(self) -> int:
        return sum(
            gasto.importe
            for gasto in self.resto_identificados
        )

    @property
    def total_sin_nif(self) -> int:
        return sum(
            gasto.importe
            for gasto in self.sin_nif
        )

    @property
    def total_resto(self) -> int:
        return (
            self.total_resto_identificados
            + self.total_sin_nif
        )

    @property
    def total(self) -> int:
        return (
            sum(
                proveedor.importe
                for proveedor in self.proveedores
            )
            + self.total_resto
        )


@dataclass(frozen=True)
class FilaResumenIRPF:
    """Importes de un concepto fiscal para cada contrato."""

    concepto: str
    importes: list[int | None]
    codigo_fiscal: str | None = None

    @property
    def total(self) -> int | None:
        if any(importe is None for importe in self.importes):
            return None

        return sum(
            importe
            for importe in self.importes
            if importe is not None
        )


@dataclass(frozen=True)
class LimiteGastosIRPF:
    """Límite anual de deducción de gastos.

    Todos los importes corresponden a la titularidad
    del usuario y se expresan en céntimos de euro.
    """

    ingresos: int
    limite: int
    gastos: int
    deducibles: int
    pendientes: int


@dataclass(frozen=True)
class ResumenIRPF:
    """Datos necesarios para cumplimentar la declaración."""

    contratos: list[PeriodoIRPF]
    filas: list[FilaResumenIRPF]
    limite_gastos: LimiteGastosIRPF | None
    porcentajes_reduccion: list[int]
    desalquilados: list[PeriodoIRPF]
    dias_equivalentes_desalquilado: Decimal
    porcentaje_imputacion: int | None
    renta_imputada: int | None
    aviso_renta_imputada: str | None
    rendimiento_neto_reducido: int | None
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
    amortizacion: AmortizacionIRPF
    resumen: ResumenIRPF
    repartos: list[RepartoIRPF]
    detalle: list[DetallePeriodoIRPF]
    ingresos_sin_asignar: list[IngresoComplementarioIRPF]
    rentas_comunidad: list[IngresoComplementarioIRPF]
    gastos_amortizables: list[GastoComplementarioIRPF]
    gastos_pendientes_revision: list[GastoComplementarioIRPF]
    desglose_proveedores: list[DesgloseProveedoresIRPF]

    @property
    def importe_adquisicion_titular(self) -> int | None:
        importe = self.inmueble.importe_adquisicion

        if importe is None:
            return None

        return importe_correspondiente_titular(
            importe,
            self.inmueble.porcentaje_titular,
        )

    @property
    def gastos_adquisicion_titular(self) -> int | None:
        gastos = self.inmueble.gastos_adquisicion

        if gastos is None:
            return None

        return importe_correspondiente_titular(
            gastos,
            self.inmueble.porcentaje_titular,
        )

    @property
    def apartado_amortizacion_renta_web(self) -> str | None:
        """Identifica el apartado de amortización de Renta WEB."""

        amortizacion = self.amortizacion

        if amortizacion.base_amortizable is None:
            return None

        if (
            self.inmueble.tipo_derecho == "USUFRUCTO"
            or self.inmueble.tipo == "T"
            or amortizacion.porcentaje != 300
            or (
                amortizacion.total is not None
                and amortizacion.amortizacion_por_dias is not None
                and amortizacion.total
                    < amortizacion.amortizacion_por_dias
            )
        ):
            return "Amortización en casos especiales"

        return "Amortización del inmueble"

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

    titularidad = _titularidad_ejercicio(
        inmueble,
        anio,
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


def _titularidad_ejercicio(
    inmueble: Inmueble,
    anio: int,
) -> tuple[date, date] | None:
    """Determina el período de titularidad del ejercicio completo."""

    if anio > date.today().year:
        return None

    return periodo_titularidad(
        inmueble,
        date(anio, 1, 1),
        date(anio, 12, 31),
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

    if anio > date.today().year:
        return {}, [], []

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
    apuntes = sorted(
        (
            apunte
            for unidad in unidades
            for apunte in unidad.apuntes_contables
            if apunte.fecha.year == anio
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


def _preparar_detalle(
    periodos: list[PeriodoIRPF],
    gastos: list[RepartoIRPF],
    ingresos_por_contrato: dict[Contrato, list[LineaIRPF]],
) -> list[DetallePeriodoIRPF]:
    """Prepara los ingresos y gastos de cada contrato."""

    detalle = []

    for periodo in periodos:
        lineas = []

        if not periodo.desalquilado:

            # Incorporar los ingresos del contrato.
            lineas.extend(
                ingresos_por_contrato.get(
                    periodo.contrato,
                    (),
                )
            )

            # Incorporar los gastos correspondientes
            # al contrato, sean ordinarios o repartidos.
            for gasto in gastos:
                for imputacion in gasto.imputaciones:
                    if imputacion.periodo == periodo:
                        lineas.append(
                            LineaIRPF(
                                fecha=gasto.fecha,
                                concepto=gasto.concepto,
                                categoria=gasto.categoria,
                                importe=imputacion.importe,
                                es_ingreso=False,
                                codigo_fiscal=gasto.codigo_fiscal,
                                apunte_id=gasto.apunte_id,
                                tercero_nif=gasto.tercero_nif,
                                tercero_nombre=gasto.tercero_nombre,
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


def _desglosar_proveedores_categoria(
    periodo: PeriodoIRPF,
    categoria_fiscal: CategoriaFiscalIRPF,
    lineas: list[LineaIRPF],
    porcentaje_titular: int,
    limite: int,
) -> DesgloseProveedoresIRPF:
    """Agrupa los gastos de una categoría fiscal por proveedor."""

    lineas_por_nif: dict[str, list[LineaIRPF]] = {}

    for linea in lineas:
        nif = linea.tercero_nif.strip().upper()

        lineas_por_nif.setdefault(
            nif,
            [],
        ).append(linea)

    lineas_sin_nif = lineas_por_nif.pop("", [])

    # Ordenar los proveedores por importe acumulado
    # y, en caso de igualdad, por NIF.
    grupos = sorted(
        lineas_por_nif.items(),
        key=lambda grupo: (
            -sum(
                linea.importe
                for linea in grupo[1]
            ),
            grupo[0],
        ),
    )

    proveedores = []
    resto_identificados = []

    acumulado_contable = 0
    acumulado_fiscal = 0

    def gastos_titular(
        nif: str,
        lineas_grupo: list[LineaIRPF],
    ) -> list[GastoProveedorIRPF]:
        """Aplica la titularidad conservando los céntimos."""

        nonlocal acumulado_contable, acumulado_fiscal

        gastos = []

        for linea in lineas_grupo:
            acumulado_contable += linea.importe

            nuevo_acumulado = (
                importe_correspondiente_titular(
                    acumulado_contable,
                    porcentaje_titular,
                )
            )

            importe = (
                nuevo_acumulado - acumulado_fiscal
            )

            acumulado_fiscal = nuevo_acumulado

            gastos.append(
                GastoProveedorIRPF(
                    apunte_id=linea.apunte_id,
                    fecha=linea.fecha,
                    concepto=linea.concepto,
                    nif=nif,
                    nombre=linea.tercero_nombre,
                    importe=importe,
                )
            )

        return gastos

    # Identificar los proveedores que caben en Renta WEB
    # y conservar los apuntes de los restantes.
    for indice, (nif, lineas_grupo) in enumerate(grupos):
        gastos = gastos_titular(
            nif,
            lineas_grupo,
        )

        if indice < limite:
            nombre = next(
                (
                    gasto.nombre
                    for gasto in gastos
                    if gasto.nombre.strip()
                ),
                "",
            )

            proveedores.append(
                ProveedorIRPF(
                    nif=nif,
                    nombre=nombre,
                    importe=sum(
                        gasto.importe
                        for gasto in gastos
                    ),
                )
            )

        else:
            resto_identificados.extend(gastos)

    # Los apuntes sin NIF se conservan individualizados.
    sin_nif = gastos_titular(
        "",
        lineas_sin_nif,
    )

    resto_identificados.sort(
        key=lambda gasto: (
            gasto.fecha,
            gasto.apunte_id or 0,
        )
    )

    return DesgloseProveedoresIRPF(
        periodo=periodo,
        codigo_fiscal=categoria_fiscal.codigo,
        categoria=categoria_fiscal.nombre,
        proveedores=proveedores,
        resto_identificados=resto_identificados,
        sin_nif=sin_nif,
    )


def _preparar_desglose_proveedores(
    inmueble: Inmueble,
    detalle: list[DetallePeriodoIRPF],
    clasificacion_fiscal: dict[str, CategoriaFiscalIRPF],
) -> list[DesgloseProveedoresIRPF]:
    """Prepara los desgloses de proveedores del Anexo D."""

    limites = {
        "REPARACIONES": 5,
        "FORMALIZACION": 2,
        "DEFENSA_JURIDICA": 2,
        "SERVICIOS_PERSONALES": 2,
    }

    desgloses = []

    for detalle_periodo in detalle:
        if detalle_periodo.periodo.desalquilado:
            continue

        for categoria_fiscal in clasificacion_fiscal.values():
            limite = limites.get(categoria_fiscal.codigo)

            if limite is None:
                continue

            lineas = [
                linea
                for linea in detalle_periodo.lineas
                if (
                    not linea.es_ingreso
                    and linea.codigo_fiscal
                        == categoria_fiscal.codigo
                )
            ]

            if not lineas:
                continue

            desgloses.append(
                _desglosar_proveedores_categoria(
                    periodo=detalle_periodo.periodo,
                    categoria_fiscal=categoria_fiscal,
                    lineas=lineas,
                    porcentaje_titular=inmueble.porcentaje_titular,
                    limite=limite,
                )
            )

    return desgloses


def porcentaje_reduccion_arrendamiento_irpf(
    *,
    tipo_inmueble: str,
    anio: int,
    fecha_inicio: date,
) -> int:
    """Propone el porcentaje ordinario de reducción.

    Los porcentajes se expresan en centésimas
    de punto porcentual.

    No se determinan automáticamente los supuestos
    fiscales especiales.
    """

    if tipo_inmueble != "P":
        return 0

    if anio <= 2023:
        return 6000

    if fecha_inicio < date(2023, 5, 26):
        return 6000

    # Porcentaje ordinario propuesto.
    # Para los contratos sujetos al régimen iniciado
    # en diciembre de 2026 requiere revisión del usuario.
    return 5000


def calcular_reduccion_arrendamiento_irpf(
    *,
    rendimiento_neto: int | None,
    porcentaje: int,
) -> int | None:
    """Calcula la reducción sobre el rendimiento positivo."""

    if porcentaje == 0:
        return 0

    if rendimiento_neto is None:
        return None

    if rendimiento_neto <= 0:
        return 0

    return redondear_division(
        rendimiento_neto * porcentaje,
        10000,
    )


def _calcular_limite_gastos(
    ingresos: int,
    gastos: int,
) -> LimiteGastosIRPF:
    """Determina el importe deducible y el pendiente."""

    limite = max(0, ingresos)
    deducibles = min(gastos, limite)

    return LimiteGastosIRPF(
        ingresos=ingresos,
        limite=limite,
        gastos=gastos,
        deducibles=deducibles,
        pendientes=gastos - deducibles,
    )


def _preparar_porcentajes_reduccion(
    contratos: list[PeriodoIRPF],
    anio: int,
    personalizados: dict[int, int],
) -> list[int]:
    """Determina los porcentajes efectivos de reducción."""

    contratos_vivienda = {
        periodo.contrato.id
        for periodo in contratos
        if periodo.unidad.tipo == "P"
    }

    if set(personalizados) - contratos_vivienda:
        raise ValueError(
            "Solo pueden modificarse los porcentajes "
            "de los contratos de vivienda del informe."
        )

    if any(
        not 0 <= valor <= 10000
        for valor in personalizados.values()
    ):
        raise ValueError(
            "El porcentaje de reducción debe estar "
            "comprendido entre 0 y 100."
        )

    return [
        personalizados.get(
            periodo.contrato.id,
            porcentaje_reduccion_arrendamiento_irpf(
                tipo_inmueble=periodo.unidad.tipo,
                anio=anio,
                fecha_inicio=periodo.contrato.fecha_inicio,
            ),
        )
        for periodo in contratos
    ]


def _preparar_resumen(
    inmueble: Inmueble,
    anio: int,
    datos_fiscales: DatosFiscalesInmueble | None,
    detalle: list[DetallePeriodoIRPF],
    amortizacion: AmortizacionIRPF,
    clasificacion_fiscal: dict[str, CategoriaFiscalIRPF],
    porcentajes_personalizados: dict[int, int],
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
    limite_gastos = None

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

    categorias_gasto = {
        linea.codigo_fiscal
        for d in arrendados
        for linea in d.lineas
        if not linea.es_ingreso
    }

    for categoria_fiscal in clasificacion_fiscal.values():
        if categoria_fiscal.codigo not in categorias_gasto:
            continue

        importes = [
            importe_titular(
                sum(
                    linea.importe
                    for linea in d.lineas
                    if (
                        not linea.es_ingreso
                        and linea.codigo_fiscal
                            == categoria_fiscal.codigo
                    )
                )
            )
            for d in arrendados
        ]

        filas.append(
            FilaResumenIRPF(
                categoria_fiscal.nombre,
                importes,
                codigo_fiscal=categoria_fiscal.codigo,
            )
        )

        gastos = [
            acumulado + importe
            for acumulado, importe in zip(
                gastos,
                importes,
            )
        ]

        if categoria_fiscal.codigo == "REPARACIONES":
            limite_gastos = _calcular_limite_gastos(
                ingresos=sum(ingresos),
                gastos=sum(importes),
            )

    filas.append(
        FilaResumenIRPF(
            "Total gastos contabilizados",
            gastos,
        )
    )

    # Amortización correspondiente a la titularidad.
    amortizaciones = (
        amortizacion.importes_titular
        if amortizacion.importes_titular is not None
        else [None] * len(arrendados)
    )

    filas.append(
        FilaResumenIRPF(
            "Amortización",
            amortizaciones,
        )
    )

    # Los gastos contabilizados permanecen inalterados.
    # El límite solo afecta al cálculo del rendimiento.
    gastos_deducibles: list[int | None] = list(gastos)

    if limite_gastos is not None and limite_gastos.pendientes:

        if len(arrendados) == 1:
            gastos_deducibles[0] = (
                gastos[0] - limite_gastos.pendientes
            )

        else:
            # No se presupone cómo distribuye Renta WEB
            # el límite entre los distintos contratos.
            gastos_deducibles = [None] * len(arrendados)

    rendimientos_netos = [
        ingreso - gasto - cuota
        if gasto is not None and cuota is not None
        else None
        for ingreso, gasto, cuota in zip(
            ingresos,
            gastos_deducibles,
            amortizaciones,
        )
    ]

    filas.append(
        FilaResumenIRPF(
            "Rendimiento neto antes de reducciones",
            rendimientos_netos,
        )
    )

    # Reducción por arrendamiento de vivienda.
    porcentajes_reduccion = (
        _preparar_porcentajes_reduccion(
            contratos=[d.periodo for d in arrendados],
            anio=anio,
            personalizados=porcentajes_personalizados,
        )
    )

    reducciones = [
        calcular_reduccion_arrendamiento_irpf(
            rendimiento_neto=rendimiento,
            porcentaje=porcentaje,
        )
        for rendimiento, porcentaje in zip(
            rendimientos_netos,
            porcentajes_reduccion,
        )
    ]

    if any(
        d.periodo.unidad.tipo == "P"
        for d in arrendados
    ):
        filas.append(
            FilaResumenIRPF(
                "Reducción por arrendamiento de vivienda",
                reducciones,
            )
        )

    rendimientos_reducidos = [
        rendimiento - reduccion
        if rendimiento is not None and reduccion is not None
        else None
        for rendimiento, reduccion in zip(
            rendimientos_netos,
            reducciones,
        )
    ]

    fila_rendimiento_reducido = FilaResumenIRPF(
        "Rendimiento neto reducido",
        rendimientos_reducidos,
    )

    filas.append(fila_rendimiento_reducido)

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
        limite_gastos=limite_gastos,
        porcentajes_reduccion=porcentajes_reduccion,
        desalquilados=desalquilados,
        dias_equivalentes_desalquilado=(
            Decimal(dias_ponderados) / 10000
        ),
        porcentaje_imputacion=porcentaje,
        renta_imputada=renta_imputada,
        aviso_renta_imputada=aviso,
        rendimiento_neto_reducido=(
            fila_rendimiento_reducido.total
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
            titularidad = _titularidad_ejercicio(
                inmueble,
                anio,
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
    clasificacion_fiscal: (
        dict[str, CategoriaFiscalIRPF] | None
    ) = None,
    *,
    porcentajes_reduccion: dict[int, int] | None = None,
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

    (
        gastos,
        gastos_amortizables,
        gastos_pendientes_revision,
    ) = preparar_gastos_irpf(
        inmueble=inmueble,
        anio=anio,
        hoy=date.today(),
        periodos=periodos,
        clasificacion_fiscal=clasificacion_fiscal or {},
    )

    repartos = [
        gasto
        for gasto in gastos
        if gasto.mostrar
    ]

    detalle = _preparar_detalle(
        periodos,
        gastos,
        ingresos_por_contrato,
    )

    amortizacion = preparar_amortizacion_irpf(
        inmueble=inmueble,
        anio=anio,
        datos_fiscales=datos_fiscales,
        amortizacion_anterior_registrada=(
            amortizacion_anterior_registrada
        ),
        detalle=detalle,
    )

    resumen = _preparar_resumen(
        inmueble,
        anio,
        datos_fiscales,
        detalle,
        amortizacion,
        clasificacion_fiscal or {},
        porcentajes_reduccion or {},
    )

    desglose_proveedores = _preparar_desglose_proveedores(
        inmueble=inmueble,
        detalle=detalle,
        clasificacion_fiscal=clasificacion_fiscal or {},
    )

    return InformeIRPF(
        inmueble=inmueble,
        anio=anio,
        datos_fiscales=datos_fiscales,
        amortizacion_anterior_registrada=(
            amortizacion_anterior_registrada
        ),
        amortizacion=amortizacion,
        resumen=resumen,
        repartos=repartos,
        detalle=detalle,
        ingresos_sin_asignar=ingresos_sin_asignar,
        rentas_comunidad=rentas_comunidad,
        gastos_amortizables=gastos_amortizables,
        gastos_pendientes_revision=gastos_pendientes_revision,
        desglose_proveedores=desglose_proveedores,
    )



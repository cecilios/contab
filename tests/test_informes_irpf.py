"""Pruebas del servicio de preparación del informe de IRPF."""

import pytest

from datetime import date
from decimal import Decimal

from contab.config import (
    CategoriaFiscalIRPF,
    ConfigError,
)
from contab.informes.irpf import (
    DetallePeriodoIRPF,
    LineaIRPF,
    PeriodoIRPF,
    calcular_reduccion_arrendamiento_irpf,
    porcentaje_reduccion_arrendamiento_irpf,
    preparar_informe_irpf,
)
from contab.models import (
    ApunteContable,
    Contrato,
    ContratoInquilino,
    DatosFiscalesInmueble,
    DistribucionApunte,
    Factura,
    ImputacionContrato,
    Inmueble,
    Inquilino,
    MovimientoPrevisto,
)




def _crear_inmueble(tipo: str) -> Inmueble:
    """Construye un inmueble para las pruebas del servicio."""

    inmueble = Inmueble(
        referencia="INMUEBLE-IRPF",
        tipo=tipo,
        participacion=10000,
        porcentaje_titular=10000,
        fecha_adquisicion=date(2020, 1, 1),
    )

    if tipo == "T":
        inmueble.locales = [
            Inmueble(
                referencia="LOCAL-1",
                tipo="L",
                participacion=4000,
            ),
            Inmueble(
                referencia="LOCAL-2",
                tipo="L",
                participacion=6000,
            ),
        ]

    return inmueble


def _crear_contrato(
    unidad: Inmueble,
    inicio: date,
    fin: date | None = None,
    *,
    vencimiento: date | None = None,
    inicio_facturacion: date | None = None,
    nifs: tuple[str, ...] = ("NIF-PRUEBA",),
) -> Contrato:
    """Construye un contrato para las pruebas del informe."""

    contrato = Contrato(
        fecha_inicio=inicio,
        fecha_fin=fin,
        fecha_vencimiento=vencimiento,
        fecha_inicio_facturacion=(
            inicio_facturacion or inicio
        ),
        titulares=[
            ContratoInquilino(
                orden=orden,
                inquilino=Inquilino(
                    nombre=f"Inquilino {orden}",
                    nif=nif,
                ),
            )
            for orden, nif in enumerate(
                nifs,
                start=1,
            )
        ],
    )

    unidad.contratos.append(contrato)

    return contrato


def _crear_ingreso(
    inmueble: Inmueble,
    fecha: date,
    base: int,
    *,
    iva: int = 0,
    retencion: int = 0,
    concepto: str = "Alquiler de prueba",
    subcategoria: str = "ALQUILERES",
    negativo: bool = False,
    **datos,
) -> ApunteContable:
    """Construye un apunte de ingreso para las pruebas."""

    apunte = ApunteContable(
        fecha=fecha,
        naturaleza="INGRESO",
        categoria="ING_INGRESOS",
        subcategoria=subcategoria,
        concepto=concepto,
        base=base,
        iva_importe=iva,
        retencion_importe=retencion,
        total=base + iva - retencion,
        importe_negativo=negativo,
        tratamiento="CONTABILIZAR",
        **datos,
    )

    inmueble.apuntes_contables.append(apunte)

    return apunte


def _vincular_ingreso(
    apunte: ApunteContable,
    contrato: Contrato,
    estado: str = "PENDIENTE",
) -> None:
    """Vincula un ingreso con un contrato mediante un previsto."""

    apunte.movimientos_previstos.append(
        MovimientoPrevisto(
            contrato=contrato,
            estado=estado,
        )
    )


def _distribuir_apunte(
    apunte: ApunteContable,
    local: Inmueble,
    participacion: int,
    base: int,
    *,
    iva: int = 0,
    retencion: int = 0,
) -> None:
    """Incorpora una distribución contable ya realizada."""

    apunte.distribuciones.append(
        DistribucionApunte(
            inmueble=local,
            participacion=participacion,
            base=base,
            iva_importe=iva,
            retencion_importe=retencion,
            total=base + iva - retencion,
        )
    )


def _crear_gasto(
    inmueble: Inmueble,
    fecha: date,
    base: int,
    *,
    categoria: str = "GAS_COMUNIDAD",
    concepto: str = "Gasto de prueba",
    tratamiento: str = "CONTABILIZAR",
    negativo: bool = False,
    **datos,
) -> ApunteContable:
    """Construye un apunte de gasto para las pruebas."""

    apunte = ApunteContable(
        fecha=fecha,
        naturaleza="GASTO",
        categoria=categoria,
        concepto=concepto,
        base=base,
        iva_importe=0,
        retencion_importe=0,
        total=base,
        importe_negativo=negativo,
        tratamiento=tratamiento,
        criterio_reparto=(
            (
                "PERIODO"
                if datos.get("periodo_desde") is not None
                else "FECHA"
            )
            if tratamiento == "REPERCUTIR"
            else None
        ),
        **datos,
    )

    inmueble.apuntes_contables.append(apunte)

    return apunte


def _crear_gasto_anual(
    inmueble: Inmueble,
    fecha: date,
    base: int,
    **datos,
) -> ApunteContable:
    """Construye un gasto con período anual completo."""

    return _crear_gasto(
        inmueble,
        fecha,
        base,
        periodo_desde=date(fecha.year, 1, 1),
        periodo_hasta=date(fecha.year, 12, 31),
        dia_hasta_incluido=True,
        **datos,
    )


@pytest.fixture
def clasificacion_gastos_irpf():
    """Construye la clasificación fiscal para probar los gastos."""

    return {
        "COMUNIDAD": CategoriaFiscalIRPF(
            codigo="COMUNIDAD",
            nombre="Comunidad",
            tratamiento="DEDUCIR",
            clasificaciones_contables=(
                "GAS_COMUNIDAD",
            ),
        ),
        "SEGUROS": CategoriaFiscalIRPF(
            codigo="SEGUROS",
            nombre="Primas de seguros",
            tratamiento="DEDUCIR",
            clasificaciones_contables=(
                "GAS_SEGUROS",
            ),
        ),
        "SUMINISTROS": CategoriaFiscalIRPF(
            codigo="SUMINISTROS",
            nombre="Servicios y suministros",
            tratamiento="DEDUCIR",
            clasificaciones_contables=(
                "GAS_SERVICIOS_SUMINISTROS",
            ),
        ),
        "TRIBUTOS": CategoriaFiscalIRPF(
            codigo="TRIBUTOS",
            nombre="Tributos y tasas",
            tratamiento="DEDUCIR",
            clasificaciones_contables=(
                "GAS_TRIBUTOS",
            ),
        ),
    }


def _gastos_detalle(
    detalle: DetallePeriodoIRPF,
) -> list[LineaIRPF]:
    """Obtiene todas las líneas de gasto del detalle."""

    return [
        linea
        for linea in detalle.lineas
        if not linea.es_ingreso
    ]


def _crear_datos_fiscales(
    inmueble: Inmueble,
    anio: int,
    *,
    valor_catastral: int = 12000000,
    revision: int | None = 2018,
) -> DatosFiscalesInmueble:
    """Incorpora los datos fiscales de un ejercicio."""

    valor_suelo = valor_catastral // 3

    datos = DatosFiscalesInmueble(
        ejercicio=anio,
        valor_catastral=valor_catastral,
        valor_suelo=valor_suelo,
        valor_construccion=(
            valor_catastral - valor_suelo
        ),
        anio_revision_catastral=revision,
        amortizacion_aplicada=0,
    )

    inmueble.datos_fiscales.append(datos)

    return datos


@pytest.fixture
def fecha_irpf_2027(monkeypatch):
    """Permite consultar ejercicios completos hasta 2027."""

    class FechaPrueba(date):

        @classmethod
        def today(cls):
            return cls(2027, 12, 31)

    monkeypatch.setattr(
        "contab.informes.irpf.date",
        FechaPrueba,
    )


def _crear_inmueble_amortizable(
    tipo: str = "P",
    *,
    derecho: str = "PLENA_PROPIEDAD",
    adquisicion: int = 18000000,
    gastos: int = 300000,
    titularidad: int = 10000,
) -> Inmueble:
    """Construye un inmueble con datos de adquisición."""

    inmueble = _crear_inmueble(tipo)

    inmueble.tipo_derecho = derecho
    inmueble.tipo_adquisicion = "ONEROSA"
    inmueble.importe_adquisicion = adquisicion
    inmueble.gastos_adquisicion = gastos
    inmueble.porcentaje_titular = titularidad

    inmueble.porcentaje_derecho = (
        10000
        if derecho == "PLENA_PROPIEDAD"
        else 3000
    )

    return inmueble


@pytest.fixture
def clasificacion_proveedores_irpf():
    """Construye las categorías fiscales para el Anexo D."""

    categorias = (
        (
            "REPARACIONES",
            "Reparación y conservación",
            "DEDUCIR",
        ),
        (
            "FORMALIZACION",
            "Formalización del contrato",
            "DEDUCIR",
        ),
        (
            "DEFENSA_JURIDICA",
            "Gastos de defensa jurídica",
            "DEDUCIR",
        ),
        (
            "SERVICIOS_PERSONALES",
            "Servicios personales de terceros",
            "DEDUCIR",
        ),
        (
            "SUMINISTROS",
            "Servicios y suministros",
            "DEDUCIR",
        ),
        (
            "MEJORAS",
            "Inversiones y mejoras",
            "AMORTIZAR",
        ),
        (
            "REVISION",
            "Gastos pendientes de revisión",
            "REVISAR",
        ),
        (
            "NO_COMPUTAR",
            "Gastos no computables",
            "IGNORAR",
        ),
    )

    return {
        codigo: CategoriaFiscalIRPF(
            codigo=codigo,
            nombre=nombre,
            tratamiento=tratamiento,
            clasificaciones_contables=(
                f"GAS_{codigo}",
            ),
        )
        for codigo, nombre, tratamiento in categorias
    }





def test_irpf_detalle_acumula_iva_y_retenciones() -> None:
    """Los impuestos de los ingresos se acumulan por separado."""

    unidad = _crear_inmueble("L")

    contrato = _crear_contrato(
        unidad,
        date(2025, 1, 1),
    )

    periodo = PeriodoIRPF(
        unidad=unidad,
        desde=date(2025, 1, 1),
        hasta=date(2025, 12, 31),
        contrato=contrato,
    )

    detalle = DetallePeriodoIRPF(
        periodo=periodo,
        lineas=[
            LineaIRPF(
                fecha=date(2025, 1, 1),
                concepto="Alquiler enero",
                categoria="Alquileres",
                importe=100000,
                es_ingreso=True,
                iva_importe=21000,
                retencion_importe=19000,
            ),
            LineaIRPF(
                fecha=date(2025, 2, 1),
                concepto="Alquiler febrero",
                categoria="Alquileres",
                importe=150000,
                es_ingreso=True,
                iva_importe=31500,
                retencion_importe=28500,
            ),
            LineaIRPF(
                fecha=date(2025, 2, 10),
                concepto="Asesoría jurídica",
                categoria="Servicios profesionales",
                importe=20000,
                es_ingreso=False,
                iva_importe=4200,
            ),
            LineaIRPF(
                fecha=date(2025, 2, 20),
                concepto="Seguro",
                categoria="Primas de seguros",
                importe=30000,
                es_ingreso=False,
            ),
        ],
    )

    # La base de los ingresos y gastos no se altera
    # por los importes de IVA o retenciones.
    assert detalle.ingresos == 250000
    assert detalle.gastos == 50000

    # Solo se acumula el IVA repercutido y las
    # retenciones correspondientes a los ingresos.
    assert detalle.iva_repercutido == 52500
    assert detalle.retenciones == 47500


@pytest.mark.parametrize(
    ("tipo", "con_iva", "con_retenciones", "con_reduccion"),
    [
        ("P", False, False, True),
        ("G", True, False, False),
        ("L", True, True, False),
        ("T", True, True, False),
    ],
)
def test_irpf_coherencia_resumen_y_detalle(
    tipo: str,
    con_iva: bool,
    con_retenciones: bool,
    con_reduccion: bool,
) -> None:
    """El resumen fiscal se obtiene del detalle de los contratos."""

    inmueble = _crear_inmueble_amortizable(tipo)

    _crear_datos_fiscales(
        inmueble,
        2025,
    )

    # El usuario dispone de contratos reales
    # durante el ejercicio consultado.
    unidades = (
        inmueble.locales
        if tipo == "T"
        else [inmueble]
    )

    for unidad in unidades:
        contrato = _crear_contrato(
            unidad,
            date(2025, 2, 1),
            date(2025, 12, 31),
        )

        ingreso = _crear_ingreso(
            unidad,
            date(2025, 2, 1),
            1200000,
            iva=252000 if con_iva else 0,
            retencion=228000 if con_retenciones else 0,
        )

        _vincular_ingreso(
            ingreso,
            contrato,
        )

    # Se prepara el informe del inmueble solicitado.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    resumen = informe.resumen

    detalles = [
        detalle
        for detalle in informe.detalle
        if not detalle.periodo.desalquilado
    ]

    assert detalles

    # Cada columna del resumen corresponde a un
    # contrato incluido en el detalle.
    assert resumen.contratos == [
        detalle.periodo
        for detalle in detalles
    ]

    filas = {
        fila.concepto: fila
        for fila in resumen.filas
    }

    ingresos = [
        detalle.ingresos
        for detalle in detalles
    ]

    gastos = [
        detalle.gastos
        for detalle in detalles
    ]

    iva = [
        detalle.iva_repercutido
        for detalle in detalles
    ]

    retenciones = [
        detalle.retenciones
        for detalle in detalles
    ]

    assert (
        filas["Ingresos íntegros"].importes
        == ingresos
    )

    assert (
        filas["Total gastos contabilizados"].importes
        == gastos
    )

    # El IVA y las retenciones coinciden con los
    # correspondientes totales del detalle.
    if con_iva:
        assert sum(iva) > 0
        assert filas["IVA repercutido"].importes == iva
    else:
        assert iva == [0] * len(detalles)
        assert "IVA repercutido" not in filas

    if con_retenciones:
        assert sum(retenciones) > 0
        assert filas["Retenciones"].importes == retenciones
    else:
        assert retenciones == [0] * len(detalles)
        assert "Retenciones" not in filas

    # El rendimiento neto se calcula sin incorporar
    # el IVA repercutido ni las retenciones.
    amortizaciones = filas["Amortización"].importes

    # El resumen utiliza la amortización real
    # correspondiente a cada contrato.
    assert (
        amortizaciones
        == informe.amortizacion.importes_titular
    )

    assert (
        filas["Amortización"].total
        == informe.amortizacion.total_titular
    )

    rendimientos_netos = [
        ingreso - gasto - amortizacion
        for ingreso, gasto, amortizacion in zip(
            ingresos,
            gastos,
            amortizaciones,
        )
    ]

    assert (
        filas["Rendimiento neto antes de reducciones"].importes
        == rendimientos_netos
    )

    # Solo los arrendamientos de vivienda de estos
    # ejemplos tienen una reducción.
    if con_reduccion:
        reducciones = filas[
            "Reducción por arrendamiento de vivienda"
        ].importes

        assert all(
            0 < reduccion < rendimiento
            for reduccion, rendimiento in zip(
                reducciones,
                rendimientos_netos,
            )
        )
    else:
        assert (
            "Reducción por arrendamiento de vivienda"
            not in filas
        )
        reducciones = [0] * len(detalles)

    rendimientos_reducidos = [
        rendimiento - reduccion
        for rendimiento, reduccion in zip(
            rendimientos_netos,
            reducciones,
        )
    ]

    assert (
        filas["Rendimiento neto reducido"].importes
        == rendimientos_reducidos
    )

    # Los totales de control tienen que coincidir
    # con los importes de todos los contratos.
    assert resumen.retenciones == sum(retenciones)

    assert (
        resumen.rendimiento_neto_reducido
        == sum(rendimientos_reducidos)
    )

    # El informe del inmueble subdividido comprende
    # los contratos de todas sus unidades.
    if tipo == "T":
        assert {
            detalle.periodo.unidad.referencia
            for detalle in detalles
        } == {"LOCAL-1", "LOCAL-2"}


@pytest.mark.parametrize(
    ("anio", "amortizacion_anterior", "valor_catastral"),
    [
        (2023, None, None),
        (2024, None, 12000000),
        (2025, 0, 13000000),
        (2026, 220000, 14000000),
        (2027, 450000, None),
    ],
)
def test_irpf_amortizacion_anterior_registrada(
    anio: int,
    amortizacion_anterior: int | None,
    valor_catastral: int | None,
) -> None:
    """Acumula únicamente la amortización de ejercicios anteriores."""

    inmueble = _crear_inmueble("P")

    inmueble.datos_fiscales = [
        DatosFiscalesInmueble(
            ejercicio=2024,
            valor_catastral=12000000,
            valor_suelo=4000000,
            valor_construccion=8000000,
            anio_revision_catastral=2018,
            amortizacion_aplicada=0,
        ),
        DatosFiscalesInmueble(
            ejercicio=2025,
            valor_catastral=13000000,
            valor_suelo=4000000,
            valor_construccion=9000000,
            anio_revision_catastral=2018,
            amortizacion_aplicada=220000,
        ),
        DatosFiscalesInmueble(
            ejercicio=2026,
            valor_catastral=14000000,
            valor_suelo=4000000,
            valor_construccion=10000000,
            anio_revision_catastral=2018,
            amortizacion_aplicada=230000,
        ),
    ]

    # Se prepara el informe del ejercicio solicitado.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=anio,
    )

    # La amortización anterior excluye el ejercicio
    # consultado y los ejercicios posteriores.
    assert (
        informe.amortizacion_anterior_registrada
        == amortizacion_anterior
    )

    # Los datos catastrales pertenecen exclusivamente
    # al ejercicio consultado.
    if valor_catastral is None:
        assert informe.datos_fiscales is None
    else:
        assert informe.datos_fiscales is not None
        assert informe.datos_fiscales.ejercicio == anio

        assert (
            informe.datos_fiscales.valor_catastral
            == valor_catastral
        )


def test_irpf_periodos_contratos_y_huecos():
    """Ordena los contratos y determina los intervalos vacantes."""

    inmueble = _crear_inmueble("P")

    # Existe un contrato anterior al ejercicio
    # que no debe aparecer en el informe.
    _crear_contrato(
        inmueble,
        date(2023, 1, 1),
        date(2024, 6, 30),
    )

    # Se incorporan los contratos en un orden
    # distinto de su orden cronológico.
    tercero = _crear_contrato(
        inmueble,
        date(2025, 8, 1),
        vencimiento=date(2025, 9, 30),
        inicio_facturacion=date(2025, 9, 1),
    )

    primero = _crear_contrato(
        inmueble,
        date(2024, 9, 1),
        date(2025, 2, 28),
        nifs=("NIF-A", "NIF-B"),
    )

    segundo = _crear_contrato(
        inmueble,
        date(2025, 4, 1),
        date(2025, 6, 30),
    )

    primero.titulares.reverse()

    # El usuario solicita el informe de 2025.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    periodos = [
        detalle.periodo
        for detalle in informe.detalle
    ]

    assert [
        (p.desde, p.hasta, p.contrato, p.dias)
        for p in periodos
    ] == [
        (
            date(2025, 1, 1),
            date(2025, 2, 28),
            primero,
            59,
        ),
        (
            date(2025, 3, 1),
            date(2025, 3, 31),
            None,
            31,
        ),
        (
            date(2025, 4, 1),
            date(2025, 6, 30),
            segundo,
            91,
        ),
        (
            date(2025, 7, 1),
            date(2025, 7, 31),
            None,
            31,
        ),
        (
            date(2025, 8, 1),
            date(2025, 12, 31),
            tercero,
            153,
        ),
    ]

    assert sum(p.dias for p in periodos) == 365

    # Se conservan las fechas originales del contrato
    # y el orden establecido para sus titulares.
    assert periodos[0].inicio_contrato == date(2024, 9, 1)
    assert periodos[0].fin_contrato == date(2025, 2, 28)
    assert periodos[0].nifs == ("NIF-A", "NIF-B")

    # Ni el vencimiento ni el comienzo de la
    # facturación limitan la vigencia del contrato.
    assert periodos[4].inicio_contrato == date(2025, 8, 1)
    assert periodos[4].fin_contrato is None

    assert [p.etiqueta for p in periodos] == [
        "INMUEBLE-IRPF — Contrato 1",
        "INMUEBLE-IRPF — Desalquilado",
        "INMUEBLE-IRPF — Contrato 2",
        "INMUEBLE-IRPF — Desalquilado",
        "INMUEBLE-IRPF — Contrato 3",
    ]

    # El resumen reúne todos los intervalos
    # desalquilados y sus días.
    assert informe.resumen.desalquilados == [
        periodos[1],
        periodos[3],
    ]

    assert (
        informe.resumen.dias_equivalentes_desalquilado
        == 62
    )

    # No se incluyen apuntes económicos
    # en el detalle de los períodos desalquilados.
    assert all(
        not detalle.lineas
        for detalle in informe.detalle
        if detalle.periodo.desalquilado
    )


@pytest.mark.parametrize(
    ("anio", "arrendado", "dias"),
    [
        (2025, False, 365),
        (2024, False, 366),
        (2024, True, 366),
    ],
)
def test_irpf_ejercicio_completo(
    anio,
    arrendado,
    dias,
):
    """Contabiliza todos los días del ejercicio."""

    inmueble = _crear_inmueble("P")

    contrato = None

    if arrendado:
        contrato = _crear_contrato(
            inmueble,
            date(2023, 1, 1),
        )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=anio,
    )

    assert len(informe.detalle) == 1

    periodo = informe.detalle[0].periodo

    assert periodo.desde == date(anio, 1, 1)
    assert periodo.hasta == date(anio, 12, 31)
    assert periodo.dias == dias
    assert periodo.contrato is contrato
    assert periodo.desalquilado == (not arrendado)

    assert (
        informe.resumen.dias_equivalentes_desalquilado
        == (0 if arrendado else dias)
    )


def test_irpf_contratos_consecutivos():
    """No genera huecos entre contratos consecutivos."""

    inmueble = _crear_inmueble("P")

    primero = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
        date(2025, 6, 30),
    )

    segundo = _crear_contrato(
        inmueble,
        date(2025, 7, 1),
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    periodos = [
        detalle.periodo
        for detalle in informe.detalle
    ]

    assert [
        (p.contrato, p.dias)
        for p in periodos
    ] == [
        (primero, 181),
        (segundo, 184),
    ]

    assert informe.resumen.desalquilados == []


def test_irpf_periodos_limitados_por_titularidad():
    """Excluye los días anteriores y posteriores a la titularidad."""

    inmueble = _crear_inmueble("P")

    inmueble.fecha_adquisicion = date(2025, 3, 1)
    inmueble.fecha_transmision = date(2025, 10, 1)

    contrato = _crear_contrato(
        inmueble,
        date(2025, 5, 1),
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    assert [
        (p.desde, p.hasta, p.contrato, p.dias)
        for p in (
            detalle.periodo
            for detalle in informe.detalle
        )
    ] == [
        (
            date(2025, 3, 1),
            date(2025, 4, 30),
            None,
            61,
        ),
        (
            date(2025, 5, 1),
            date(2025, 9, 30),
            contrato,
            153,
        ),
    ]

    assert (
        informe.resumen.dias_equivalentes_desalquilado
        == 61
    )


@pytest.mark.parametrize(
    "anio",
    [2024, 2026],
)
def test_irpf_ejercicio_sin_titularidad(anio):
    """No genera períodos cuando no existe titularidad."""

    inmueble = _crear_inmueble("P")

    inmueble.fecha_adquisicion = date(2025, 1, 1)
    inmueble.fecha_transmision = date(2025, 12, 31)

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=anio,
    )

    assert informe.detalle == []
    assert informe.repartos == []
    assert informe.resumen.contratos == []
    assert informe.resumen.desalquilados == []
    assert informe.resumen.dias_equivalentes_desalquilado == 0


def test_irpf_ejercicio_en_curso(monkeypatch):
    """Considera todos los días del ejercicio en curso."""

    class FechaPrueba(date):

        @classmethod
        def today(cls):
            return cls(2025, 6, 30)

    monkeypatch.setattr(
        "contab.informes.irpf.date",
        FechaPrueba,
    )

    inmueble = _crear_inmueble("P")

    # El usuario dispone de un contrato vigente
    # durante todo el ejercicio.
    contrato = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # Consulta el informe anual en junio.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    assert len(informe.detalle) == 1

    periodo = informe.detalle[0].periodo

    assert periodo.contrato is contrato
    assert periodo.desde == date(2025, 1, 1)
    assert periodo.hasta == date(2025, 12, 31)
    assert periodo.dias == 365


def test_irpf_ejercicio_futuro():
    """No incluye períodos que todavía no han transcurrido."""

    inmueble = _crear_inmueble("P")

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=date.today().year + 1,
    )

    assert informe.detalle == []
    assert informe.repartos == []
    assert informe.resumen.contratos == []
    assert informe.resumen.desalquilados == []
    assert informe.resumen.dias_equivalentes_desalquilado == 0


def test_irpf_periodos_inmueble_subdividido():
    """Conserva los períodos simultáneos y sus participaciones."""

    inmueble = _crear_inmueble("T")

    local1, local2 = inmueble.locales

    # El primer local está alquilado todo el año.
    contrato1 = _crear_contrato(
        local1,
        date(2024, 1, 1),
    )

    # El segundo local comienza a estar alquilado
    # el 1 de febrero.
    contrato2 = _crear_contrato(
        local2,
        date(2025, 2, 1),
    )

    # El usuario consulta el inmueble completo.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    periodos = [
        detalle.periodo
        for detalle in informe.detalle
    ]

    assert [
        (
            p.unidad.referencia,
            p.desde,
            p.hasta,
            p.contrato,
            p.dias,
        )
        for p in periodos
    ] == [
        (
            "LOCAL-1",
            date(2025, 1, 1),
            date(2025, 12, 31),
            contrato1,
            365,
        ),
        (
            "LOCAL-2",
            date(2025, 1, 1),
            date(2025, 1, 31),
            None,
            31,
        ),
        (
            "LOCAL-2",
            date(2025, 2, 1),
            date(2025, 12, 31),
            contrato2,
            334,
        ),
    ]

    assert periodos[0].unidad.participacion == 4000
    assert periodos[2].unidad.participacion == 6000

    # Cada unidad conserva su propia numeración.
    assert periodos[0].etiqueta == "LOCAL-1 — Contrato 1"
    assert periodos[2].etiqueta == "LOCAL-2 — Contrato 1"

    # Los 31 días vacantes del segundo local
    # representan el 60 % de esos días.
    assert (
        informe.resumen.dias_equivalentes_desalquilado
        == Decimal("18.6")
    )

    assert informe.resumen.desalquilados == [
        periodos[1],
    ]


def test_irpf_rechaza_contratos_solapados():
    """No contabiliza dos veces los mismos días de una unidad."""

    inmueble = _crear_inmueble("P")

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
        date(2025, 6, 30),
    )

    _crear_contrato(
        inmueble,
        date(2025, 6, 30),
    )

    with pytest.raises(
        ValueError,
        match="solapados",
    ):
        preparar_informe_irpf(
            inmueble=inmueble,
            anio=2025,
        )


@pytest.mark.parametrize(
    ("anio", "revision", "porcentaje"),
    [
        (2015, 2005, 110),
        (2015, 2004, 200),
        (2022, 2012, 110),
        (2022, 2011, 200),
        (2023, 2012, 110),
        (2024, 2012, 110),
        (2025, 2012, 110),
        (2025, 2011, 200),
        (2025, 2025, 110),
        (2026, 2012, 110),
        (2026, 2011, 200),
    ],
)
def test_irpf_porcentaje_imputacion_segun_ejercicio(
    fecha_irpf_2027,
    anio,
    revision,
    porcentaje,
):
    """Aplica el porcentaje correspondiente a cada ejercicio."""

    inmueble = _crear_inmueble("P")
    inmueble.fecha_adquisicion = date(2010, 1, 1)

    _crear_datos_fiscales(
        inmueble,
        anio,
        revision=revision,
    )

    # El usuario consulta un inmueble que ha
    # permanecido desalquilado todo el ejercicio.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=anio,
    )

    resumen = informe.resumen

    assert resumen.porcentaje_imputacion == porcentaje

    assert resumen.renta_imputada == (
        132000 if porcentaje == 110 else 240000
    )

    assert resumen.aviso_renta_imputada is None


@pytest.mark.parametrize(
    (
        "anio",
        "tipo_derecho",
        "porcentaje_titular",
        "porcentaje_derecho",
        "renta_esperada",
    ),
    [
        (
            2025,
            "PLENA_PROPIEDAD",
            10000,
            10000,
            11211,
        ),
        (
            2024,
            "PLENA_PROPIEDAD",
            5000,
            10000,
            5590,
        ),
        (
            2025,
            "USUFRUCTO",
            5000,
            3000,
            5605,
        ),
    ],
)
def test_irpf_renta_imputada_dias_y_titularidad(
    anio,
    tipo_derecho,
    porcentaje_titular,
    porcentaje_derecho,
    renta_esperada,
):
    """Prorratea por los días vacantes y la titularidad."""

    inmueble = _crear_inmueble("P")

    inmueble.tipo_derecho = tipo_derecho
    inmueble.porcentaje_titular = porcentaje_titular
    inmueble.porcentaje_derecho = porcentaje_derecho

    _crear_datos_fiscales(
        inmueble,
        anio,
    )

    # El inmueble permanece desalquilado durante
    # enero y se alquila el resto del ejercicio.
    _crear_contrato(
        inmueble,
        date(anio, 2, 1),
    )

    # El usuario consulta el informe anual.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=anio,
    )

    resumen = informe.resumen

    assert resumen.dias_equivalentes_desalquilado == 31
    assert resumen.porcentaje_imputacion == 110
    assert resumen.renta_imputada == renta_esperada
    assert resumen.aviso_renta_imputada is None


def test_irpf_renta_imputada_titularidad_parcial():
    """Solo imputa los días vacantes de titularidad."""

    inmueble = _crear_inmueble("P")

    # El usuario adquiere el inmueble en marzo
    # y lo transmite en octubre.
    inmueble.fecha_adquisicion = date(2025, 3, 1)
    inmueble.fecha_transmision = date(2025, 10, 1)

    _crear_datos_fiscales(
        inmueble,
        2025,
    )

    # El inmueble se alquila desde mayo.
    _crear_contrato(
        inmueble,
        date(2025, 5, 1),
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    resumen = informe.resumen

    assert resumen.dias_equivalentes_desalquilado == 61
    assert resumen.porcentaje_imputacion == 110
    assert resumen.renta_imputada == 22060
    assert resumen.aviso_renta_imputada is None


def test_irpf_renta_imputada_inmueble_subdividido():
    """Aplica la superficie vacante y la titularidad una sola vez."""

    inmueble = _crear_inmueble("T")
    inmueble.porcentaje_titular = 5000

    _crear_datos_fiscales(
        inmueble,
        2025,
    )

    local1, local2 = inmueble.locales

    # El primer local está alquilado todo el año.
    _crear_contrato(
        local1,
        date(2025, 1, 1),
    )

    # El segundo local permanece desalquilado
    # durante los primeros 31 días.
    _crear_contrato(
        local2,
        date(2025, 2, 1),
    )

    # El usuario consulta el inmueble completo.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    resumen = informe.resumen

    assert (
        resumen.dias_equivalentes_desalquilado
        == Decimal("18.6")
    )

    assert resumen.porcentaje_imputacion == 110
    assert resumen.renta_imputada == 3363
    assert resumen.aviso_renta_imputada is None


@pytest.mark.parametrize(
    ("valor_catastral", "revision"),
    [
        (None, 2018),
        (0, 2018),
        (12000000, None),
        (12000000, 2026),
    ],
)
def test_irpf_renta_imputada_pendiente(
    valor_catastral,
    revision,
):
    """No calcula una renta imputada con datos insuficientes."""

    inmueble = _crear_inmueble("P")

    # Existen datos fiscales de otro ejercicio
    # que no deben sustituir a los de 2025.
    _crear_datos_fiscales(
        inmueble,
        2024,
    )

    if valor_catastral is not None:
        _crear_datos_fiscales(
            inmueble,
            2025,
            valor_catastral=valor_catastral,
            revision=revision,
        )

    # El usuario consulta el ejercicio 2025.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    resumen = informe.resumen

    # Los períodos se conocen, aunque no sea
    # posible calcular su renta imputada.
    assert resumen.dias_equivalentes_desalquilado == 365

    assert resumen.renta_imputada is None
    assert resumen.aviso_renta_imputada


def test_irpf_renta_imputada_participaciones_incorrectas():
    """Impide calcular la renta con superficies incoherentes."""

    inmueble = _crear_inmueble("T")

    # Las participaciones de los locales suman
    # únicamente el 90 % de la superficie.
    inmueble.locales[1].participacion = 5000

    _crear_datos_fiscales(
        inmueble,
        2025,
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    resumen = informe.resumen

    assert resumen.renta_imputada is None
    assert resumen.aviso_renta_imputada


@pytest.mark.parametrize(
    "anio",
    [2014, 2027],
)
def test_irpf_renta_imputada_ejercicio_no_implementado(
    fecha_irpf_2027,
    anio,
):
    """No aplica la normativa fiscal de otros ejercicios."""

    inmueble = _crear_inmueble("P")
    inmueble.fecha_adquisicion = date(2010, 1, 1)

    _crear_datos_fiscales(
        inmueble,
        anio,
        revision=2012,
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=anio,
    )

    resumen = informe.resumen

    assert resumen.porcentaje_imputacion is None
    assert resumen.renta_imputada is None
    assert resumen.aviso_renta_imputada


@pytest.mark.parametrize(
    "situacion",
    [
        "arrendado",
        "sin_titularidad",
        "titularidad_cero",
    ],
)
def test_irpf_renta_imputada_cero(situacion):
    """Distingue la ausencia de renta de un cálculo pendiente."""

    inmueble = _crear_inmueble("P")

    if situacion == "arrendado":
        _crear_contrato(
            inmueble,
            date(2025, 1, 1),
        )

    elif situacion == "sin_titularidad":
        inmueble.fecha_adquisicion = date(2026, 1, 1)

    else:
        inmueble.porcentaje_titular = 0

    # El usuario consulta el informe sin haber
    # registrado todavía los datos catastrales.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    resumen = informe.resumen

    assert resumen.renta_imputada == 0
    assert resumen.aviso_renta_imputada is None


def test_irpf_ingresos_reales_y_signo():
    """Utiliza los importes contabilizados con su signo."""

    inmueble = _crear_inmueble("L")

    contrato = _crear_contrato(
        inmueble,
        date(2024, 1, 1),
    )

    # El usuario contabiliza dos alquileres,
    # uno cobrado y otro pendiente de cobro.
    ingreso1 = _crear_ingreso(
        inmueble,
        date(2025, 1, 1),
        100000,
        iva=21000,
        retencion=19000,
        concepto="Alquiler enero",
    )

    _vincular_ingreso(
        ingreso1,
        contrato,
        estado="CONCILIADO",
    )

    ingreso2 = _crear_ingreso(
        inmueble,
        date(2025, 2, 1),
        150000,
        iva=31500,
        retencion=28500,
        concepto="Alquiler febrero",
    )

    _vincular_ingreso(
        ingreso2,
        contrato,
    )

    # Se contabiliza una rectificación negativa.
    rectificacion = _crear_ingreso(
        inmueble,
        date(2025, 3, 1),
        25000,
        iva=5250,
        retencion=4750,
        concepto="Rectificación alquiler",
        negativo=True,
    )

    _vincular_ingreso(
        rectificacion,
        contrato,
    )

    # Se registran ingresos que no corresponden
    # al ejercicio o a los alquileres.
    _crear_ingreso(
        inmueble,
        date(2024, 12, 1),
        90000,
    )

    _crear_ingreso(
        inmueble,
        date(2026, 1, 1),
        90000,
    )

    _crear_ingreso(
        inmueble,
        date(2025, 4, 1),
        50000,
        subcategoria="OTRO_INGRESO",
    )

    # El usuario consulta el informe de 2025.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    detalle = informe.detalle[0]

    assert [
        (
            linea.concepto,
            linea.importe,
            linea.iva_importe,
            linea.retencion_importe,
        )
        for linea in detalle.lineas
        if linea.es_ingreso
    ] == [
        ("Alquiler enero", 100000, 21000, 19000),
        ("Alquiler febrero", 150000, 31500, 28500),
        ("Rectificación alquiler", -25000, -5250, -4750),
    ]

    assert detalle.ingresos == 225000
    assert detalle.iva_repercutido == 47250
    assert detalle.retenciones == 42750

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    assert filas["Ingresos íntegros"].total == 225000
    assert filas["IVA repercutido"].total == 47250
    assert filas["Retenciones"].total == 42750
    assert informe.resumen.retenciones == 42750

    assert informe.ingresos_sin_asignar == []


@pytest.mark.parametrize(
    "origen_vinculacion",
    [
        "factura",
        "movimiento_previsto",
        "periodo",
        "fecha",
    ],
)
def test_irpf_identifica_contrato_del_ingreso(
    origen_vinculacion,
):
    """Identifica el contrato utilizando la información disponible."""

    inmueble = _crear_inmueble("L")

    # Durante el ejercicio se suceden dos contratos.
    primero = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
        date(2025, 6, 30),
    )

    segundo = _crear_contrato(
        inmueble,
        date(2025, 7, 1),
    )

    datos = {}

    if origen_vinculacion == "periodo":
        datos = {
            "periodo_desde": date(2025, 6, 1),
            "periodo_hasta": date(2025, 7, 1),
            "dia_hasta_incluido": False,
        }

    # El usuario dispone de un ingreso contabilizado
    # en julio, con distinta información de vinculación.
    apunte = _crear_ingreso(
        inmueble,
        date(2025, 7, 15),
        100000,
        **datos,
    )

    if origen_vinculacion == "factura":
        primero.facturas.append(
            Factura(
                apunte_contable=apunte,
                estado="EMITIDA",
            )
        )

    elif origen_vinculacion == "movimiento_previsto":
        _vincular_ingreso(
            apunte,
            primero,
        )

    # El usuario consulta el informe anual.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    contrato_esperado = (
        segundo
        if origen_vinculacion == "fecha"
        else primero
    )

    assert [
        (
            detalle.periodo.contrato,
            detalle.ingresos,
        )
        for detalle in informe.detalle
    ] == [
        (
            primero,
            100000 if contrato_esperado is primero else 0,
        ),
        (
            segundo,
            100000 if contrato_esperado is segundo else 0,
        ),
    ]

    assert informe.ingresos_sin_asignar == []


def test_irpf_ingreso_facturado_no_duplicado():
    """No duplica un ingreso con dos vías de vinculación."""

    inmueble = _crear_inmueble("L")

    contrato = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # La facturación genera una factura, un apunte
    # contable y su correspondiente cobro previsto.
    apunte = _crear_ingreso(
        inmueble,
        date(2025, 1, 1),
        120000,
        iva=25200,
        retencion=22800,
    )

    contrato.facturas.append(
        Factura(
            apunte_contable=apunte,
            estado="EMITIDA",
        )
    )

    _vincular_ingreso(
        apunte,
        contrato,
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    detalle = informe.detalle[0]

    assert len([
        linea
        for linea in detalle.lineas
        if linea.es_ingreso
    ]) == 1

    assert detalle.ingresos == 120000
    assert detalle.iva_repercutido == 25200
    assert detalle.retenciones == 22800
    assert informe.ingresos_sin_asignar == []


@pytest.mark.parametrize(
    "situacion",
    [
        "sin_contrato_vigente",
        "periodo_ambiguo",
        "vinculaciones_distintas",
    ],
)
def test_irpf_ingreso_sin_asignacion(situacion):
    """Conserva los ingresos cuya asignación no es inequívoca."""

    inmueble = _crear_inmueble("P")

    primero = _crear_contrato(
        inmueble,
        date(2025, 2, 1),
        date(2025, 6, 30),
    )

    segundo = _crear_contrato(
        inmueble,
        date(2025, 7, 1),
    )

    # Se registra un ingreso cuya asignación
    # contractual presenta una dificultad.
    if situacion == "sin_contrato_vigente":
        apunte = _crear_ingreso(
            inmueble,
            date(2025, 1, 15),
            75000,
        )

    elif situacion == "periodo_ambiguo":
        apunte = _crear_ingreso(
            inmueble,
            date(2025, 6, 1),
            75000,
            periodo_desde=date(2025, 6, 1),
            periodo_hasta=date(2025, 7, 31),
            dia_hasta_incluido=True,
        )

    else:
        apunte = _crear_ingreso(
            inmueble,
            date(2025, 6, 1),
            75000,
        )

        primero.facturas.append(
            Factura(
                apunte_contable=apunte,
                estado="EMITIDA",
            )
        )

        _vincular_ingreso(
            apunte,
            segundo,
        )

    # El usuario consulta el informe.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    assert sum(
        detalle.ingresos
        for detalle in informe.detalle
    ) == 0

    # El ingreso no desaparece del informe:
    # queda pendiente de asignación.
    assert len(informe.ingresos_sin_asignar) == 1

    pendiente = informe.ingresos_sin_asignar[0]

    assert pendiente.unidad is inmueble
    assert pendiente.linea.importe == 75000
    assert pendiente.motivo

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    assert filas["Ingresos íntegros"].total == 0


def test_irpf_contrato_sin_ingresos_contabilizados():
    """No genera ingresos que no existen en la contabilidad."""

    inmueble = _crear_inmueble("L")

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    detalle = informe.detalle[0]

    assert detalle.ingresos == 0
    assert detalle.iva_repercutido == 0
    assert detalle.retenciones == 0

    assert not any(
        linea.es_ingreso
        for linea in detalle.lineas
    )

    assert not informe.resumen.mostrar_iva
    assert not informe.resumen.mostrar_retenciones

    assert informe.ingresos_sin_asignar == []


def test_irpf_importes_correspondientes_titularidad():
    """Aplica la titularidad únicamente en el resumen fiscal."""

    inmueble = _crear_inmueble_amortizable(
        "L",
        derecho="USUFRUCTO",
        adquisicion=6000000,
        gastos=300000,
        titularidad=5000,
    )

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El usuario contabiliza dos alquileres
    # por los importes completos del inmueble.
    for mes in (1, 2):
        _crear_ingreso(
            inmueble,
            date(2025, mes, 1),
            100001,
            iva=21001,
            retencion=19001,
        )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    detalle = informe.detalle[0]

    # El detalle conserva los importes contables.
    assert detalle.ingresos == 200002
    assert detalle.iva_repercutido == 42002
    assert detalle.retenciones == 38002

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    # El resumen aplica el 50 % al total,
    # sin utilizar la valoración del usufructo.
    assert filas["Ingresos íntegros"].total == 100001
    assert filas["IVA repercutido"].total == 21001
    assert filas["Retenciones"].total == 19001

    assert (
        informe.resumen.retenciones
        == 19001
    )

    # Los gastos del resumen corresponden
    # a la titularidad del usuario.
    gastos = filas[
        "Total gastos contabilizados"
    ].total

    assert gastos == (detalle.gastos + 1) // 2

    amortizacion = filas["Amortización"].total

    # La amortización completa es de 1.890 euros.
    # El resumen solo incorpora el 50 %.
    assert informe.amortizacion.total == 189000
    assert informe.amortizacion.total_titular == 94500

    assert amortizacion == 94500

    assert (
        filas["Rendimiento neto antes de reducciones"].total
        == 100001 - gastos - amortizacion
    )


def test_irpf_ingresos_inmueble_subdividido():
    """Utiliza las distribuciones sin volver a repartirlas."""

    inmueble = _crear_inmueble("T")
    inmueble.porcentaje_titular = 5000

    local1, local2 = inmueble.locales

    for local in inmueble.locales:
        _crear_contrato(
            local,
            date(2025, 1, 1),
        )

    # Cada local tiene sus propios alquileres.
    _crear_ingreso(
        local1,
        date(2025, 1, 1),
        80000,
    )

    _crear_ingreso(
        local2,
        date(2025, 1, 1),
        120000,
    )

    # Existe además un ingreso común ya distribuido
    # contablemente entre ambos locales.
    ingreso_comun = _crear_ingreso(
        inmueble,
        date(2025, 2, 1),
        100000,
        iva=21000,
        retencion=19000,
    )

    _distribuir_apunte(
        ingreso_comun,
        local1,
        3000,
        30000,
        iva=6300,
        retencion=5700,
    )

    _distribuir_apunte(
        ingreso_comun,
        local2,
        7000,
        70000,
        iva=14700,
        retencion=13300,
    )

    # El usuario consulta el inmueble completo.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    assert [
        (
            detalle.periodo.unidad.referencia,
            detalle.ingresos,
            detalle.iva_repercutido,
            detalle.retenciones,
        )
        for detalle in informe.detalle
    ] == [
        ("LOCAL-1", 110000, 6300, 5700),
        ("LOCAL-2", 190000, 14700, 13300),
    ]

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    assert filas["Ingresos íntegros"].importes == [
        55000,
        95000,
    ]

    assert filas["IVA repercutido"].importes == [
        3150,
        7350,
    ]

    assert filas["Retenciones"].importes == [
        2850,
        6650,
    ]

    assert filas["Ingresos íntegros"].total == 150000
    assert informe.resumen.retenciones == 9500
    assert informe.ingresos_sin_asignar == []


def test_irpf_rentas_comunidad_separadas():
    """No mezcla las rentas atribuidas con los alquileres."""

    inmueble = _crear_inmueble("P")
    inmueble.porcentaje_titular = 5000

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El usuario contabiliza un alquiler ordinario.
    _crear_ingreso(
        inmueble,
        date(2025, 1, 1),
        120000,
    )

    # Registra también rentas atribuidas
    # por su comunidad de propietarios.
    _crear_ingreso(
        inmueble,
        date(2025, 12, 1),
        40000,
        retencion=7600,
        concepto="Rentas de la comunidad",
        subcategoria="RENTAS_COMUNIDAD",
        tercero_nombre="Comunidad de propietarios",
        tercero_nif="NIF-COMUNIDAD",
    )

    # Existen rentas atribuidas de otro ejercicio.
    _crear_ingreso(
        inmueble,
        date(2024, 12, 1),
        90000,
        subcategoria="RENTAS_COMUNIDAD",
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    # Las rentas atribuidas no forman parte
    # de los ingresos ni retenciones del contrato.
    assert filas["Ingresos íntegros"].total == 60000
    assert informe.resumen.retenciones == 0
    assert informe.detalle[0].ingresos == 120000

    assert informe.ingresos_sin_asignar == []

    # Las rentas atribuidas se conservan
    # en su sección independiente.
    assert len(informe.rentas_comunidad) == 1

    renta = informe.rentas_comunidad[0]

    assert renta.linea.importe == 40000
    assert renta.linea.retencion_importe == 7600
    assert renta.tercero_nombre == "Comunidad de propietarios"
    assert renta.tercero_nif == "NIF-COMUNIDAD"

    assert informe.rentas_comunidad_titular == 20000
    assert informe.retenciones_comunidad_titular == 3800


def test_irpf_ingresos_ejercicio_en_curso(monkeypatch):
    """Incluye todos los ingresos contabilizados del ejercicio."""

    class FechaPrueba(date):

        @classmethod
        def today(cls):
            return cls(2025, 7, 15)

    monkeypatch.setattr(
        "contab.informes.irpf.date",
        FechaPrueba,
    )

    inmueble = _crear_inmueble("P")

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El usuario dispone de ingresos contabilizados
    # antes y después de la fecha de consulta.
    _crear_ingreso(
        inmueble,
        date(2025, 7, 1),
        100000,
    )

    _crear_ingreso(
        inmueble,
        date(2025, 8, 1),
        100000,
    )

    # Existe también un ingreso de otro ejercicio.
    _crear_ingreso(
        inmueble,
        date(2026, 1, 1),
        100000,
    )

    # El usuario consulta el informe de 2025.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    assert informe.detalle[0].ingresos == 200000
    assert informe.ingresos_sin_asignar == []

    assert [
        linea.fecha
        for linea in informe.detalle[0].lineas
        if linea.es_ingreso
    ] == [
        date(2025, 7, 1),
        date(2025, 8, 1),
    ]


def test_irpf_gastos_ordinarios_reales_y_signo(
    clasificacion_gastos_irpf,
):
    """Utiliza los gastos contabilizados con su signo."""

    inmueble = _crear_inmueble("P")

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El usuario contabiliza gastos de distintas categorías.
    _crear_gasto(
        inmueble,
        date(2025, 1, 5),
        10000,
        concepto="Comunidad enero",
    )

    _crear_gasto(
        inmueble,
        date(2025, 2, 5),
        15000,
        concepto="Comunidad febrero",
    )

    _crear_gasto(
        inmueble,
        date(2025, 3, 10),
        8000,
        categoria="GAS_SERVICIOS_SUMINISTROS",
        concepto="Factura de agua",
    )

    # Se contabiliza una devolución de un recibo.
    _crear_gasto(
        inmueble,
        date(2025, 4, 5),
        2500,
        concepto="Devolución comunidad",
        negativo=True,
    )

    # Existen gastos correspondientes a otros ejercicios.
    _crear_gasto(
        inmueble,
        date(2024, 12, 5),
        9000,
        concepto="Comunidad ejercicio anterior",
    )

    _crear_gasto(
        inmueble,
        date(2026, 1, 5),
        9000,
        concepto="Comunidad ejercicio posterior",
    )

    # El usuario consulta el informe de 2025.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    detalle = informe.detalle[0]

    assert [
        (
            linea.concepto,
            linea.categoria,
            linea.importe,
        )
        for linea in _gastos_detalle(detalle)
    ] == [
        ("Comunidad enero", "Comunidad", 10000),
        ("Comunidad febrero", "Comunidad", 15000),
        (
            "Factura de agua",
            "Servicios y suministros",
            8000,
        ),
        ("Devolución comunidad", "Comunidad", -2500),
    ]

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    # El resumen incorpora las categorías reales.
    assert filas["Comunidad"].total == 22500
    assert filas["Servicios y suministros"].total == 8000

    assert (
        filas["Total gastos contabilizados"].total
        == detalle.gastos
    )

    assert "Reparación y conservación" not in filas


@pytest.mark.parametrize(
    ("hasta", "dia_hasta_incluido"),
    [
        (date(2025, 6, 30), True),
        (date(2025, 7, 1), False),
    ],
)
def test_irpf_gasto_asignado_por_periodo(
    clasificacion_gastos_irpf,
    hasta,
    dia_hasta_incluido,
):
    """El período prevalece sobre la fecha del apunte."""

    inmueble = _crear_inmueble("P")

    # Durante el ejercicio se suceden dos contratos.
    primero = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
        date(2025, 6, 30),
    )

    segundo = _crear_contrato(
        inmueble,
        date(2025, 7, 1),
    )

    # El usuario contabiliza en julio una cuota
    # de comunidad correspondiente al mes de junio.
    _crear_gasto(
        inmueble,
        date(2025, 7, 15),
        12000,
        concepto="Comunidad junio",
        periodo_desde=date(2025, 6, 1),
        periodo_hasta=hasta,
        dia_hasta_incluido=dia_hasta_incluido,
    )

    # Registra otro gasto de julio sin período asociado.
    _crear_gasto(
        inmueble,
        date(2025, 7, 20),
        8000,
        concepto="Gasto julio",
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    assert [
        (
            detalle.periodo.contrato,
            [
                (linea.concepto, linea.importe)
                for linea in _gastos_detalle(detalle)
            ],
        )
        for detalle in informe.detalle
    ] == [
        (
            primero,
            [("Comunidad junio", 12000)],
        ),
        (
            segundo,
            [("Gasto julio", 8000)],
        ),
    ]

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    assert filas["Comunidad"].importes == [
        12000,
        8000,
    ]


def test_irpf_gasto_facturado_no_duplicado(
    clasificacion_gastos_irpf,
):
    """Conserva el gasto facturado y su ingreso contable."""

    inmueble = _crear_inmueble("L")

    contrato = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El usuario registra un suministro que se
    # incorporará a la factura del alquiler.
    _crear_gasto(
        inmueble,
        date(2025, 1, 10),
        10000,
        categoria="GAS_SERVICIOS_SUMINISTROS",
        concepto="Suministro facturado",
        tratamiento="FACTURAR",
    )

    # La facturación genera un ingreso que incluye
    # 1.000 euros de alquiler y 100 de suministro.
    ingreso = _crear_ingreso(
        inmueble,
        date(2025, 2, 1),
        110000,
        iva=23100,
        retencion=20900,
    )

    contrato.facturas.append(
        Factura(
            apunte_contable=ingreso,
            estado="EMITIDA",
        )
    )

    _vincular_ingreso(
        ingreso,
        contrato,
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    detalle = informe.detalle[0]

    # El ingreso ya contiene el suministro facturado.
    assert detalle.ingresos == 110000
    assert detalle.iva_repercutido == 23100
    assert detalle.retenciones == 20900

    # El gasto original se conserva una sola vez.
    assert [
        (linea.concepto, linea.importe)
        for linea in _gastos_detalle(detalle)
    ] == [
        ("Suministro facturado", 10000),
    ]

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    assert filas["Ingresos íntegros"].total == 110000
    assert filas["Servicios y suministros"].total == 10000


def test_irpf_gastos_ordinarios_inmueble_subdividido(
    clasificacion_gastos_irpf,
):
    """Utiliza las distribuciones contables existentes."""

    inmueble = _crear_inmueble("T")

    local1, local2 = inmueble.locales

    for local in inmueble.locales:
        _crear_contrato(
            local,
            date(2025, 1, 1),
        )

    # El usuario contabiliza un gasto propio del local 1.
    _crear_gasto(
        local1,
        date(2025, 1, 5),
        20000,
        concepto="Comunidad propia local 1",
    )

    # Existe además un gasto común registrado
    # en el inmueble padre.
    gasto_comun = _crear_gasto(
        inmueble,
        date(2025, 2, 5),
        100000,
        concepto="Comunidad general",
    )

    # Las distribuciones históricas son diferentes
    # de las participaciones actuales del inmueble.
    _distribuir_apunte(
        gasto_comun,
        local1,
        3000,
        30000,
    )

    _distribuir_apunte(
        gasto_comun,
        local2,
        7000,
        70000,
    )

    # Se consulta el informe del inmueble completo.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    assert [
        (
            detalle.periodo.unidad.referencia,
            sum(
                linea.importe
                for linea in _gastos_detalle(detalle)
            ),
        )
        for detalle in informe.detalle
    ] == [
        ("LOCAL-1", 50000),
        ("LOCAL-2", 70000),
    ]

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    assert filas["Comunidad"].importes == [
        50000,
        70000,
    ]

    assert filas["Comunidad"].total == 120000


def test_irpf_gastos_ordinarios_titularidad(
    clasificacion_gastos_irpf,
):
    """Aplica la titularidad al total de cada categoría."""

    inmueble = _crear_inmueble("P")
    inmueble.porcentaje_titular = 5000

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # Se contabilizan dos cuotas por el importe completo
    # del inmueble, con un céntimo adicional cada una.
    for mes in (1, 2):
        _crear_gasto(
            inmueble,
            date(2025, mes, 5),
            10001,
        )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    detalle = informe.detalle[0]

    # El detalle conserva los importes completos.
    assert [
        linea.importe
        for linea in _gastos_detalle(detalle)
    ] == [10001, 10001]

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    # Se aplica el 50 % después de sumar ambos gastos.
    assert filas["Comunidad"].total == 10001

    # El total general también refleja la titularidad.
    assert (
        filas["Total gastos contabilizados"].total
        == (detalle.gastos + 1) // 2
    )


def test_irpf_contrato_sin_gastos_ordinarios():
    """No genera gastos ordinarios ficticios."""

    inmueble = _crear_inmueble("P")

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El usuario consulta un inmueble sin gastos registrados.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    assert _gastos_detalle(
        informe.detalle[0]
    ) == []


def test_irpf_gasto_ordinario_periodo_desalquilado(
    clasificacion_gastos_irpf,
):
    """Excluye del detalle los gastos de períodos desalquilados."""

    inmueble = _crear_inmueble("P")

    _crear_contrato(
        inmueble,
        date(2025, 2, 1),
    )

    # El usuario registra una cuota de comunidad
    # correspondiente al período desalquilado.
    _crear_gasto(
        inmueble,
        date(2025, 1, 5),
        15000,
        concepto="Comunidad enero",
        periodo_desde=date(2025, 1, 1),
        periodo_hasta=date(2025, 1, 31),
        dia_hasta_incluido=True,
    )

    # Registra otra cuota correspondiente
    # al período arrendado.
    _crear_gasto(
        inmueble,
        date(2025, 2, 5),
        18000,
        concepto="Comunidad febrero",
        periodo_desde=date(2025, 2, 1),
        periodo_hasta=date(2025, 2, 28),
        dia_hasta_incluido=True,
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    desalquilado, arrendado = informe.detalle

    assert desalquilado.periodo.desalquilado
    assert desalquilado.lineas == []

    assert [
        (linea.concepto, linea.importe)
        for linea in _gastos_detalle(arrendado)
    ] == [
        ("Comunidad febrero", 18000),
    ]

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    assert filas["Comunidad"].total == 18000


def test_irpf_gastos_ordinarios_ejercicio_en_curso(
    monkeypatch,
    clasificacion_gastos_irpf,
):
    """Incluye todos los gastos contabilizados del ejercicio."""

    class FechaPrueba(date):

        @classmethod
        def today(cls):
            return cls(2025, 7, 15)

    monkeypatch.setattr(
        "contab.informes.irpf.date",
        FechaPrueba,
    )

    inmueble = _crear_inmueble("P")

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El usuario dispone de gastos contabilizados
    # antes y después de la fecha de consulta.
    _crear_gasto(
        inmueble,
        date(2025, 7, 5),
        10000,
        concepto="Comunidad julio",
    )

    _crear_gasto(
        inmueble,
        date(2025, 8, 5),
        15000,
        concepto="Comunidad agosto",
    )

    # Existe también un gasto de otro ejercicio.
    _crear_gasto(
        inmueble,
        date(2026, 1, 5),
        18000,
        concepto="Comunidad enero siguiente",
    )

    # El usuario consulta el informe de 2025.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    assert [
        (linea.concepto, linea.importe)
        for linea in _gastos_detalle(
            informe.detalle[0]
        )
    ] == [
        ("Comunidad julio", 10000),
        ("Comunidad agosto", 15000),
    ]

    assert informe.detalle[0].gastos == 25000


def test_irpf_reparto_anual_un_contrato(
    clasificacion_gastos_irpf,
):
    """Asigna íntegramente el gasto anual sin mostrar un reparto."""

    inmueble = _crear_inmueble("P")

    contrato = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El usuario contabiliza la prima anual en abril.
    _crear_gasto_anual(
        inmueble,
        date(2025, 4, 18),
        42000,
        categoria="GAS_SEGUROS",
        concepto="Seguro anual",
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    # No existe ningún reparto que justificar.
    assert informe.repartos == []

    detalle = informe.detalle[0]

    assert detalle.periodo.contrato is contrato
    assert detalle.periodo.dias == 365

    # El importe completo aparece una sola vez en el detalle.
    assert [
        (linea.concepto, linea.importe)
        for linea in _gastos_detalle(detalle)
    ] == [
        ("Seguro anual", 42000),
    ]

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    assert filas["Primas de seguros"].total == 42000
    assert filas["Total gastos contabilizados"].total == 42000


def test_irpf_gasto_anual_inmueble_desalquilado(
    clasificacion_gastos_irpf,
):
    """Excluye los gastos anuales sin reparto de inmuebles vacíos."""

    inmueble = _crear_inmueble("P")

    # El inmueble permanece desalquilado todo el año.
    # El usuario contabiliza el seguro anual.
    _crear_gasto_anual(
        inmueble,
        date(2025, 4, 18),
        42000,
        categoria="GAS_SEGUROS",
        concepto="Seguro anual",
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    # No hay repartos ni gastos que deducir.
    assert informe.repartos == []

    assert len(informe.detalle) == 1

    detalle = informe.detalle[0]

    assert detalle.periodo.desalquilado
    assert detalle.periodo.dias == 365
    assert detalle.lineas == []
    assert detalle.gastos == 0


def test_irpf_reparto_anual_varios_periodos(
    clasificacion_gastos_irpf,
):
    """Distribuye el gasto anual entre todos los períodos."""

    inmueble = _crear_inmueble("P")
    inmueble.porcentaje_titular = 5000

    # Hay dos contratos, precedidos por sendos
    # períodos de un mes sin alquilar.
    primero = _crear_contrato(
        inmueble,
        date(2025, 2, 1),
        date(2025, 6, 30),
    )

    segundo = _crear_contrato(
        inmueble,
        date(2025, 8, 1),
    )

    # El usuario contabiliza 365 euros de IBI.
    _crear_gasto_anual(
        inmueble,
        date(2025, 5, 15),
        36500,
        categoria="GAS_TRIBUTOS",
        concepto="Recibo anual del IBI",
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    assert len(informe.repartos) == 1

    reparto = informe.repartos[0]

    assert reparto.importe_original == 36500

    assert [
        (
            imputacion.periodo.contrato,
            imputacion.dias,
            imputacion.importe,
        )
        for imputacion in reparto.imputaciones
    ] == [
        (None, 31, 3100),
        (primero, 150, 15000),
        (None, 31, 3100),
        (segundo, 153, 15300),
    ]

    # Se conserva la totalidad del gasto en el reparto.
    assert sum(
        i.importe for i in reparto.imputaciones
    ) == 36500

    # Los períodos desalquilados no tienen líneas de gasto.
    assert [
        detalle.gastos
        for detalle in informe.detalle
    ] == [
        0,
        15000,
        0,
        15300,
    ]

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    # El resumen aplica la titularidad del usuario.
    assert filas["Tributos y tasas"].importes == [
        7500,
        7650,
    ]

    assert filas["Total gastos contabilizados"].total == 15150


@pytest.mark.parametrize(
    "negativo",
    [False, True],
)
def test_irpf_reparto_gasto_ordinario(
    clasificacion_gastos_irpf,
    negativo,
):
    """Reparte un gasto ordinario por sus días efectivos."""

    inmueble = _crear_inmueble("P")

    primero = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
        date(2025, 6, 24),
    )

    segundo = _crear_contrato(
        inmueble,
        date(2025, 6, 27),
    )

    # Se contabiliza una factura correspondiente
    # a diez días, con dos días desalquilados.
    _crear_gasto(
        inmueble,
        date(2025, 7, 5),
        10001,
        categoria="GAS_SERVICIOS_SUMINISTROS",
        concepto="Suministro de junio",
        negativo=negativo,
        periodo_desde=date(2025, 6, 21),
        periodo_hasta=date(2025, 6, 30),
        dia_hasta_incluido=True,
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    signo = -1 if negativo else 1

    assert len(informe.repartos) == 1

    reparto = informe.repartos[0]

    assert reparto.importe_original == signo * 10001

    # Se muestran los días del suministro,
    # no la duración completa de cada contrato.
    assert [
        (
            imputacion.periodo.contrato,
            imputacion.desde,
            imputacion.hasta,
            imputacion.dias,
            imputacion.importe,
        )
        for imputacion in reparto.imputaciones
    ] == [
        (
            primero,
            date(2025, 6, 21),
            date(2025, 6, 24),
            4,
            signo * 4000,
        ),
        (
            None,
            date(2025, 6, 25),
            date(2025, 6, 26),
            2,
            signo * 2001,
        ),
        (
            segundo,
            date(2025, 6, 27),
            date(2025, 6, 30),
            4,
            signo * 4000,
        ),
    ]

    assert sum(
        i.importe for i in reparto.imputaciones
    ) == reparto.importe_original

    assert [
        detalle.gastos
        for detalle in informe.detalle
    ] == [
        signo * 4000,
        0,
        signo * 4000,
    ]


def test_irpf_reparto_anual_inmueble_subdividido(
    clasificacion_gastos_irpf,
):
    """Respeta las distribuciones históricas del inmueble."""

    inmueble = _crear_inmueble("T")

    local1, local2 = inmueble.locales

    _crear_contrato(
        local1,
        date(2025, 1, 1),
    )

    _crear_contrato(
        local2,
        date(2025, 2, 1),
    )

    # El usuario contabiliza un IBI común
    # de 3.650 euros en el inmueble padre.
    gasto = _crear_gasto_anual(
        inmueble,
        date(2025, 5, 15),
        365000,
        categoria="GAS_TRIBUTOS",
        concepto="IBI inmueble subdividido",
    )

    # Se conservan las distribuciones históricas
    # del 30 % y 70 %, distintas de las actuales.
    _distribuir_apunte(
        gasto,
        local1,
        3000,
        109500,
    )

    _distribuir_apunte(
        gasto,
        local2,
        7000,
        255500,
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    assert len(informe.repartos) == 1

    reparto = informe.repartos[0]

    assert reparto.importe_original == 365000

    assert [
        (
            imputacion.periodo.unidad.referencia,
            imputacion.periodo.desalquilado,
            imputacion.participacion,
            imputacion.dias,
            imputacion.importe,
        )
        for imputacion in reparto.imputaciones
    ] == [
        ("LOCAL-1", False, 3000, 365, 109500),
        ("LOCAL-2", True, 7000, 31, 21700),
        ("LOCAL-2", False, 7000, 334, 233800),
    ]

    assert sum(
        i.importe for i in reparto.imputaciones
    ) == 365000

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    assert filas["Tributos y tasas"].importes == [
        109500,
        233800,
    ]

    assert filas["Total gastos contabilizados"].total == 343300


def test_irpf_reparto_imputaciones_persistidas(
    clasificacion_gastos_irpf,
):
    """Utiliza las imputaciones ya guardadas en Contab."""

    inmueble = _crear_inmueble("L")

    primero = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
        date(2025, 6, 25),
    )

    segundo = _crear_contrato(
        inmueble,
        date(2025, 6, 26),
    )

    # El usuario registra un gasto con tratamiento Facturar.
    gasto = _crear_gasto(
        inmueble,
        date(2025, 7, 5),
        10000,
        categoria="GAS_SERVICIOS_SUMINISTROS",
        concepto="Suministro facturado",
        tratamiento="FACTURAR",
        periodo_desde=date(2025, 6, 21),
        periodo_hasta=date(2025, 6, 30),
        dia_hasta_incluido=True,
    )

    # Existen imputaciones históricas que deben conservarse.
    for contrato, base in (
        (primero, 4500),
        (segundo, 5500),
    ):
        gasto.imputaciones_contrato.append(
            ImputacionContrato(
                contrato=contrato,
                base=base,
                iva_importe=0,
                retencion_importe=0,
                importe=base,
                asumido_por_propietario=False,
            )
        )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    assert len(informe.repartos) == 1

    assert [
        (
            imputacion.periodo.contrato,
            imputacion.importe,
        )
        for imputacion in informe.repartos[0].imputaciones
    ] == [
        (primero, 4500),
        (segundo, 5500),
    ]

    assert [
        detalle.gastos
        for detalle in informe.detalle
    ] == [4500, 5500]


def test_irpf_reparto_conserva_centimos(
    clasificacion_gastos_irpf,
):
    """No genera diferencias ni importes de signo incorrecto."""

    inmueble = _crear_inmueble("P")

    # Existen cuatro contratos consecutivos.
    for dia in range(1, 5):
        _crear_contrato(
            inmueble,
            date(2025, 1, dia),
            date(2025, 1, dia),
        )

    # Se registra un ajuste de solamente dos céntimos.
    _crear_gasto(
        inmueble,
        date(2025, 1, 5),
        2,
        concepto="Ajuste de céntimos",
        periodo_desde=date(2025, 1, 1),
        periodo_hasta=date(2025, 1, 4),
        dia_hasta_incluido=True,
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    assert len(informe.repartos) == 1

    reparto = informe.repartos[0]

    assert reparto.importe_original == 2

    assert sum(
        imputacion.importe
        for imputacion in reparto.imputaciones
    ) == 2

    assert all(
        imputacion.importe >= 0
        for imputacion in reparto.imputaciones
    )

    assert sum(
        detalle.gastos
        for detalle in informe.detalle
    ) == 2


def test_irpf_reparto_anual_ejercicio_en_curso(
    monkeypatch,
    clasificacion_gastos_irpf,
):
    """Incluye el gasto anual completo sin repartos innecesarios."""

    class FechaPrueba(date):

        @classmethod
        def today(cls):
            return cls(2025, 6, 30)

    monkeypatch.setattr(
        "contab.informes.irpf.date",
        FechaPrueba,
    )

    inmueble = _crear_inmueble("P")

    contrato = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El usuario contabiliza el seguro anual en abril.
    _crear_gasto_anual(
        inmueble,
        date(2025, 4, 18),
        36500,
        categoria="GAS_SEGUROS",
        concepto="Seguro anual",
    )

    # Consulta el informe antes de finalizar el año.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    assert informe.repartos == []

    detalle = informe.detalle[0]

    # El período sigue siendo el ejercicio completo.
    assert detalle.periodo.contrato is contrato
    assert detalle.periodo.desde == date(2025, 1, 1)
    assert detalle.periodo.hasta == date(2025, 12, 31)
    assert detalle.periodo.dias == 365

    assert detalle.gastos == 36500

    assert informe.resumen.desalquilados == []

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    assert filas["Total gastos contabilizados"].total == 36500


@pytest.mark.parametrize(
    "cambio_contrato",
    [False, True],
)
def test_irpf_gasto_entre_ejercicios(
    fecha_irpf_2027,
    clasificacion_gastos_irpf,
    cambio_contrato,
):
    """Mantiene el ejercicio contable de la factura."""

    inmueble = _crear_inmueble("P")

    # El inmueble permanece alquilado entre ambos ejercicios.
    primero = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
        (
            date(2025, 12, 31)
            if cambio_contrato
            else None
        ),
    )

    if cambio_contrato:
        segundo = _crear_contrato(
            inmueble,
            date(2026, 1, 1),
        )
    else:
        segundo = primero

    # En abril de 2026 se contabiliza un suministro
    # correspondiente a diciembre, enero y febrero.
    _crear_gasto(
        inmueble,
        date(2026, 4, 20),
        12400,
        categoria="GAS_SERVICIOS_SUMINISTROS",
        concepto="Factura entre ejercicios",
        periodo_desde=date(2025, 12, 15),
        periodo_hasta=date(2026, 2, 14),
        dia_hasta_incluido=True,
    )

    # La factura no pertenece al ejercicio de 2025.
    informe_anterior = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    assert sum(
        detalle.gastos
        for detalle in informe_anterior.detalle
    ) == 0

    assert informe_anterior.repartos == []

    # El usuario consulta el ejercicio de la factura.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2026,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    assert informe.detalle[0].periodo.contrato is segundo

    if cambio_contrato:
        # Se conserva por separado la parte
        # correspondiente al contrato anterior.
        assert informe.detalle[0].gastos == 9000

        assert len(informe.repartos) == 1

        reparto = informe.repartos[0]

        assert reparto.importe_original == 12400
        assert reparto.importe_fuera_periodos == 3400

    else:
        # Todo el gasto corresponde al mismo contrato.
        assert informe.detalle[0].gastos == 12400


def test_irpf_sin_gastos_incorporables(
    clasificacion_gastos_irpf,
):
    """No genera gastos ni repartos ficticios."""

    inmueble = _crear_inmueble("P")

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El único gasto está marcado como Repercutir.
    _crear_gasto(
        inmueble,
        date(2025, 2, 15),
        10000,
        categoria="GAS_SERVICIOS_SUMINISTROS",
        concepto="Suministro repercutido",
        tratamiento="REPERCUTIR",
        periodo_desde=date(2025, 2, 1),
        periodo_hasta=date(2025, 2, 28),
        dia_hasta_incluido=True,
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    assert informe.repartos == []
    assert informe.detalle[0].gastos == 0

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    assert filas["Total gastos contabilizados"].total == 0


def test_irpf_renta_imputada_ejercicio_en_curso(
    monkeypatch,
):
    """Considera los períodos desalquilados hasta fin de año."""

    class FechaPrueba(date):

        @classmethod
        def today(cls):
            return cls(2025, 6, 30)

    monkeypatch.setattr(
        "contab.informes.irpf.date",
        FechaPrueba,
    )

    inmueble = _crear_inmueble("P")

    _crear_datos_fiscales(
        inmueble,
        2025,
        valor_catastral=12000000,
        revision=2018,
    )

    # El contrato finaliza el 30 de junio y todavía
    # no se ha registrado otro contrato posterior.
    contrato = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
        date(2025, 6, 30),
    )

    # El usuario consulta el informe anual.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    assert len(informe.detalle) == 2

    arrendado, desalquilado = [
        detalle.periodo
        for detalle in informe.detalle
    ]

    assert arrendado.contrato is contrato
    assert arrendado.dias == 181

    assert desalquilado.desalquilado
    assert desalquilado.desde == date(2025, 7, 1)
    assert desalquilado.hasta == date(2025, 12, 31)
    assert desalquilado.dias == 184

    resumen = informe.resumen

    assert resumen.dias_equivalentes_desalquilado == 184
    assert resumen.porcentaje_imputacion == 110
    assert resumen.renta_imputada == 66542


def test_irpf_gasto_periodo_ejercicio_siguiente(
    monkeypatch,
    clasificacion_gastos_irpf,
):
    """Excluye la parte del gasto posterior al ejercicio."""

    class FechaPrueba(date):

        @classmethod
        def today(cls):
            return cls(2025, 12, 20)

    monkeypatch.setattr(
        "contab.informes.irpf.date",
        FechaPrueba,
    )

    inmueble = _crear_inmueble("L")

    contrato = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El usuario contabiliza un gasto correspondiente
    # a diciembre y enero del siguiente ejercicio.
    _crear_gasto(
        inmueble,
        date(2025, 12, 20),
        3100,
        concepto="Suministro diciembre-enero",
        categoria="GAS_SERVICIOS_SUMINISTROS",
        periodo_desde=date(2025, 12, 16),
        periodo_hasta=date(2026, 1, 15),
        dia_hasta_incluido=True,
    )

    # Consulta el informe de 2025.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    assert len(informe.repartos) == 1

    reparto = informe.repartos[0]

    assert reparto.importe_original == 3100
    assert reparto.importe_fuera_periodos == 1500
    assert reparto.total_repartido == 3100

    assert len(reparto.imputaciones) == 1

    imputacion = reparto.imputaciones[0]

    assert imputacion.periodo.contrato is contrato
    assert imputacion.desde == date(2025, 12, 16)
    assert imputacion.hasta == date(2025, 12, 31)
    assert imputacion.dias == 16
    assert imputacion.importe == 1600

    assert informe.detalle[0].gastos == 1600

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    assert filas["Total gastos contabilizados"].total == 1600


@pytest.mark.parametrize(
    (
        "tipo_adquisicion",
        "adquisicion",
        "base_esperada",
        "limite_esperado",
        "amortizacion_esperada",
    ),
    [
        (
            "ONEROSA",
            18000000,
            12200000,
            12200000,
            366000,
        ),
        (
            "LUCRATIVA",
            9000000,
            8000000,
            6200000,
            240000,
        ),
    ],
)
def test_irpf_amortizacion_plena_propiedad(
    tipo_adquisicion,
    adquisicion,
    base_esperada,
    limite_esperado,
    amortizacion_esperada,
):
    """Selecciona la mayor base amortizable."""

    inmueble = _crear_inmueble_amortizable(
        adquisicion=adquisicion,
        titularidad=5000,
    )

    inmueble.tipo_adquisicion = tipo_adquisicion

    # El usuario registra los datos catastrales
    # y un contrato vigente durante todo el año.
    _crear_datos_fiscales(
        inmueble,
        2025,
        valor_catastral=12000000,
    )

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # Consulta el informe anual.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    amortizacion = informe.amortizacion

    assert amortizacion.base_amortizable == base_esperada
    assert amortizacion.limite_acumulado == limite_esperado
    assert amortizacion.porcentaje == 300

    assert amortizacion.importes == [
        amortizacion_esperada,
    ]

    assert amortizacion.importes_titular == [
        amortizacion_esperada // 2,
    ]

    assert amortizacion.total == amortizacion_esperada
    assert (
        amortizacion.total_titular
        == amortizacion_esperada // 2
    )


@pytest.mark.parametrize(
    ("anterior", "esperada"),
    [
        (7900000, 100000),
        (8000000, 0),
    ],
)
def test_irpf_amortizacion_limite_acumulado(
    anterior,
    esperada,
):
    """Comprueba el límite sobre el inmueble completo."""

    inmueble = _crear_inmueble_amortizable(
        adquisicion=12000000,
        gastos=0,
        titularidad=5000,
    )

    inmueble.fecha_adquisicion = date(1980, 1, 1)

    # El usuario dispone de amortizaciones registradas
    # correspondientes al inmueble completo.
    fiscal_2023 = _crear_datos_fiscales(
        inmueble,
        2023,
    )

    fiscal_2023.amortizacion_aplicada = anterior // 2

    fiscal_2024 = _crear_datos_fiscales(
        inmueble,
        2024,
    )

    fiscal_2024.amortizacion_aplicada = (
        anterior - fiscal_2023.amortizacion_aplicada
    )

    # Registra los datos fiscales del ejercicio consultado.
    fiscal_2025 = _crear_datos_fiscales(
        inmueble,
        2025,
        valor_catastral=15000000,
    )

    fiscal_2025.amortizacion_aplicada = 190000

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # Consulta el informe sin modificar los datos registrados.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    amortizacion = informe.amortizacion

    # Debe utilizarse el valor catastral para el
    # límite anual y el de adquisición para el acumulado.
    assert amortizacion.base_amortizable == 10000000
    assert amortizacion.limite_acumulado == 8000000

    assert (
        informe.amortizacion_anterior_registrada
        == anterior
    )

    assert amortizacion.total == esperada
    assert amortizacion.total_titular == esperada // 2

    assert amortizacion.importes == [esperada]

    assert amortizacion.importes_titular == [
        esperada // 2,
    ]

    # Consultar el informe no modifica la amortización
    # registrada por el usuario para ese ejercicio.
    assert fiscal_2025.amortizacion_aplicada == 190000


def test_irpf_amortizacion_por_contratos_anio_bisiesto():
    """Prorratea la amortización por días arrendados."""

    inmueble = _crear_inmueble_amortizable(
        titularidad=5000,
    )

    _crear_datos_fiscales(
        inmueble,
        2024,
    )

    # El inmueble permanece alquilado durante enero
    # y febrero y, posteriormente, durante abril.
    primero = _crear_contrato(
        inmueble,
        date(2024, 1, 1),
        date(2024, 2, 29),
    )

    segundo = _crear_contrato(
        inmueble,
        date(2024, 4, 1),
        date(2024, 4, 30),
    )

    # El usuario consulta un ejercicio bisiesto.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2024,
    )

    amortizacion = informe.amortizacion

    arrendados = [
        detalle.periodo
        for detalle in informe.detalle
        if not detalle.periodo.desalquilado
    ]

    assert [
        (periodo.contrato, periodo.dias)
        for periodo in arrendados
    ] == [
        (primero, 60),
        (segundo, 30),
    ]

    # La amortización anual completa es de 3.660 euros.
    # En un año de 366 días equivale a 10 euros diarios.
    assert amortizacion.importes == [
        60000,
        30000,
    ]

    assert amortizacion.importes_titular == [
        30000,
        15000,
    ]

    assert amortizacion.total == 90000
    assert amortizacion.total_titular == 45000


def test_irpf_amortizacion_inmueble_subdividido():
    """Distribuye la amortización por superficie y días."""

    inmueble = _crear_inmueble_amortizable(
        "T",
        titularidad=5000,
    )

    _crear_datos_fiscales(
        inmueble,
        2024,
    )

    local1, local2 = inmueble.locales

    # El primer local está alquilado todo el año.
    _crear_contrato(
        local1,
        date(2024, 1, 1),
    )

    # El segundo local permanece desalquilado
    # durante los primeros 31 días.
    _crear_contrato(
        local2,
        date(2024, 2, 1),
    )

    # El usuario consulta el inmueble completo.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2024,
    )

    amortizacion = informe.amortizacion

    assert amortizacion.base_amortizable == 12200000

    # Local 1: 3.660 euros x 40 %.
    # Local 2: 3.660 euros x 60 % x 335/366.
    assert amortizacion.importes == [
        146400,
        201000,
    ]

    assert amortizacion.importes_titular == [
        73200,
        100500,
    ]

    assert amortizacion.total == 347400
    assert amortizacion.total_titular == 173700


@pytest.mark.parametrize(
    ("ingresos", "esperada"),
    [
        (300000, 189000),
        (100000, 100000),
    ],
)
def test_irpf_amortizacion_usufructo_vitalicio(
    ingresos,
    esperada,
):
    """Amortiza el derecho con el límite de sus ingresos."""

    inmueble = _crear_inmueble_amortizable(
        "L",
        derecho="USUFRUCTO",
        adquisicion=6000000,
        gastos=300000,
        titularidad=5000,
    )

    # El usuario dispone de un usufructo vitalicio
    # arrendado durante todo el ejercicio.
    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # Contabiliza los ingresos del alquiler.
    _crear_ingreso(
        inmueble,
        date(2025, 2, 1),
        ingresos,
        iva=ingresos * 21 // 100,
        retencion=ingresos * 19 // 100,
    )

    # Consulta el informe sin datos catastrales registrados.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    amortizacion = informe.amortizacion

    # El porcentaje de valoración del usufructo
    # no vuelve a aplicarse sobre su valor de adquisición.
    assert amortizacion.base_amortizable == 6300000
    assert amortizacion.limite_acumulado == 6300000
    assert amortizacion.porcentaje == 300

    assert amortizacion.total == esperada
    assert amortizacion.total_titular == esperada // 2

    assert amortizacion.importes == [esperada]

    assert amortizacion.importes_titular == [
        esperada // 2,
    ]


def test_irpf_amortizacion_usufructo_limite_acumulado():
    """No amortiza más que el coste del derecho."""

    inmueble = _crear_inmueble_amortizable(
        "L",
        derecho="USUFRUCTO",
        adquisicion=6000000,
        gastos=300000,
        titularidad=5000,
    )

    inmueble.fecha_adquisicion = date(1980, 1, 1)

    # El derecho está prácticamente amortizado.
    fiscal = _crear_datos_fiscales(
        inmueble,
        2024,
    )

    fiscal.amortizacion_aplicada = 6250000

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # Los ingresos superan la amortización anual.
    _crear_ingreso(
        inmueble,
        date(2025, 2, 1),
        1000000,
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    amortizacion = informe.amortizacion

    assert amortizacion.limite_acumulado == 6300000

    assert (
        informe.amortizacion_anterior_registrada
        == 6250000
    )

    assert amortizacion.total == 50000
    assert amortizacion.total_titular == 25000


@pytest.mark.parametrize(
    "dato_incompleto",
    [
        "sin_datos_fiscales",
        "sin_valor_catastral",
        "sin_adquisicion",
    ],
)
def test_irpf_amortizacion_datos_insuficientes(
    dato_incompleto,
):
    """No genera amortizaciones ficticias sin datos suficientes."""

    inmueble = _crear_inmueble_amortizable()

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El usuario todavía no ha completado
    # todos los datos necesarios del inmueble.
    if dato_incompleto == "sin_valor_catastral":
        _crear_datos_fiscales(
            inmueble,
            2025,
            valor_catastral=0,
        )

    elif dato_incompleto == "sin_adquisicion":
        inmueble.importe_adquisicion = 0
        inmueble.gastos_adquisicion = 0

        _crear_datos_fiscales(
            inmueble,
            2025,
        )

    # Consulta el informe con información incompleta.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    amortizacion = informe.amortizacion

    assert amortizacion.total is None
    assert amortizacion.total_titular is None
    assert amortizacion.motivo

    # Los importes dependientes de la amortización
    # tampoco pueden calcularse.
    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    for concepto in (
        "Amortización",
        "Rendimiento neto antes de reducciones",
        "Reducción por arrendamiento de vivienda",
        "Rendimiento neto reducido",
    ):
        assert filas[concepto].importes == [None]
        assert filas[concepto].total is None

    # Los ingresos y gastos conocidos siguen
    # disponibles en el resumen.
    assert filas["Ingresos íntegros"].total == 0
    assert filas["Total gastos contabilizados"].total == 0

    # El total general tampoco presenta como cero
    # un rendimiento que no se ha podido calcular.
    assert (
        informe.resumen.rendimiento_neto_reducido
        is None
    )


def test_irpf_amortizacion_inmueble_desalquilado():
    """No calcula amortización para períodos desalquilados."""

    inmueble = _crear_inmueble("P")

    # El usuario consulta un inmueble que no ha estado
    # arrendado durante ningún día del ejercicio.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    amortizacion = informe.amortizacion

    assert amortizacion.importes == []
    assert amortizacion.importes_titular == []

    assert amortizacion.total == 0
    assert amortizacion.total_titular == 0
    assert amortizacion.motivo is None

    # Al no existir arrendamientos, el rendimiento
    # del capital inmobiliario es cero.
    assert (
        informe.resumen.rendimiento_neto_reducido
        == 0
    )


def test_irpf_amortizacion_redondeo_titularidad():
    """Conserva la coherencia de los céntimos del resumen."""

    inmueble = _crear_inmueble_amortizable(
        adquisicion=18000,
        gastos=250,
        titularidad=5000,
    )

    _crear_datos_fiscales(
        inmueble,
        2025,
        valor_catastral=12000,
    )

    # El inmueble tiene tres contratos consecutivos
    # de un solo día de duración.
    for dia in (1, 2, 3):
        _crear_contrato(
            inmueble,
            date(2025, 1, dia),
            date(2025, 1, dia),
        )

    # El usuario consulta el informe anual.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    amortizacion = informe.amortizacion

    # La amortización completa asciende a tres céntimos.
    assert amortizacion.importes == [1, 1, 1]
    assert amortizacion.total == 3

    # El 50 % del total, redondeado, son dos céntimos.
    assert amortizacion.importes_titular == [1, 0, 1]
    assert amortizacion.total_titular == 2

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    # El resumen conserva los importes calculados,
    # sin volver a aplicar la titularidad.
    assert filas["Amortización"].importes == [1, 0, 1]
    assert filas["Amortización"].total == 2


@pytest.mark.parametrize(
    ("tipo", "anio", "inicio", "esperado"),
    [
        ("P", 2022, date(2022, 1, 1), 6000),
        ("P", 2023, date(2023, 5, 25), 6000),
        ("P", 2023, date(2023, 5, 26), 6000),
        ("P", 2024, date(2023, 5, 25), 6000),
        ("P", 2024, date(2023, 5, 26), 5000),
        ("P", 2025, date(2025, 1, 1), 5000),
        ("P", 2026, date(2022, 1, 1), 6000),
        ("P", 2026, date(2026, 12, 1), 5000),
        ("P", 2027, date(2027, 1, 1), 5000),
        ("G", 2025, date(2022, 1, 1), 0),
        ("L", 2025, date(2022, 1, 1), 0),
        ("T", 2025, date(2022, 1, 1), 0),
    ],
)
def test_irpf_porcentaje_reduccion_arrendamiento(
    tipo,
    anio,
    inicio,
    esperado,
):
    """Propone el porcentaje ordinario de reducción."""

    assert (
        porcentaje_reduccion_arrendamiento_irpf(
            tipo_inmueble=tipo,
            anio=anio,
            fecha_inicio=inicio,
        )
        == esperado
    )


@pytest.mark.parametrize(
    ("rendimiento", "porcentaje", "esperado"),
    [
        (100000, 6000, 60000),
        (100000, 5000, 50000),
        (100000, 7000, 70000),
        (-100000, 6000, 0),
        (0, 5000, 0),
        (None, 5000, None),
        (None, 0, 0),
        (1, 5000, 1),
    ],
)
def test_irpf_calcular_reduccion_arrendamiento(
    rendimiento,
    porcentaje,
    esperado,
):
    """Calcula la reducción y redondea al céntimo."""

    assert (
        calcular_reduccion_arrendamiento_irpf(
            rendimiento_neto=rendimiento,
            porcentaje=porcentaje,
        )
        == esperado
    )


def test_irpf_reduccion_contratos_sucesivos(
    clasificacion_gastos_irpf,
):
    """Aplica a cada contrato su porcentaje de reducción."""

    inmueble = _crear_inmueble_amortizable(
        adquisicion=5475000,
        gastos=0,
        titularidad=5000,
    )

    _crear_datos_fiscales(
        inmueble,
        2025,
        valor_catastral=5475000,
    )

    # El inmueble tiene un contrato anterior al cambio
    # normativo de mayo de 2023.
    _crear_contrato(
        inmueble,
        date(2023, 5, 25),
        date(2025, 6, 30),
    )

    # El usuario formaliza un nuevo contrato
    # cuando finaliza el anterior.
    _crear_contrato(
        inmueble,
        date(2025, 7, 1),
        date(2025, 12, 31),
    )

    # Contabiliza los ingresos de ambos contratos.
    _crear_ingreso(
        inmueble,
        date(2025, 2, 1),
        600000,
    )

    _crear_ingreso(
        inmueble,
        date(2025, 8, 1),
        800000,
    )

    # Contabiliza los gastos correspondientes
    # a cada contrato.
    _crear_gasto(
        inmueble,
        date(2025, 3, 1),
        100000,
    )

    _crear_gasto(
        inmueble,
        date(2025, 9, 1),
        200000,
    )

    # El usuario consulta el informe anual.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_gastos_irpf,
    )

    resumen = informe.resumen

    filas = {
        fila.concepto: fila
        for fila in resumen.filas
    }

    # Cada contrato conserva su porcentaje fiscal.
    assert resumen.porcentajes_reduccion == [
        6000,
        5000,
    ]

    # Los importes del resumen corresponden
    # a la titularidad del usuario.
    assert filas["Ingresos íntegros"].importes == [
        300000,
        400000,
    ]

    assert filas["Total gastos contabilizados"].importes == [
        50000,
        100000,
    ]

    assert filas["Amortización"].importes == [
        27150,
        27600,
    ]

    assert filas[
        "Rendimiento neto antes de reducciones"
    ].importes == [
        222850,
        272400,
    ]

    # Se aplica el 60 % al primer contrato
    # y el 50 % al segundo.
    fila_reduccion = filas[
        "Reducción por arrendamiento de vivienda"
    ]

    assert fila_reduccion.importes == [
        133710,
        136200,
    ]

    assert fila_reduccion.total == 269910

    # Los rendimientos reducidos y el total
    # general de control deben coincidir.
    fila_reducido = filas[
        "Rendimiento neto reducido"
    ]

    assert fila_reducido.importes == [
        89140,
        136200,
    ]

    assert fila_reducido.total == 225340

    assert (
        resumen.rendimiento_neto_reducido
        == 225340
    )


@pytest.mark.parametrize(
    (
        "rendimiento",
        "reduccion",
        "rendimiento_reducido",
    ),
    [
        (10001, 5001, 5000),
        (0, 0, 0),
        (-10000, 0, -10000),
    ],
)
def test_irpf_reduccion_segun_rendimiento(
    rendimiento,
    reduccion,
    rendimiento_reducido,
):
    """Solo aplica la reducción a rendimientos positivos."""

    inmueble = _crear_inmueble_amortizable(
        adquisicion=5475000,
        gastos=0,
    )

    _crear_datos_fiscales(
        inmueble,
        2025,
        valor_catastral=5475000,
    )

    # El inmueble está alquilado todo el ejercicio.
    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El usuario contabiliza unos ingresos que,
    # descontando la amortización, producen el
    # rendimiento neto de cada caso de prueba.
    _crear_ingreso(
        inmueble,
        date(2025, 2, 1),
        109500 + rendimiento,
    )

    # El usuario consulta el informe anual.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    resumen = informe.resumen

    filas = {
        fila.concepto: fila
        for fila in resumen.filas
    }

    # El porcentaje aplicable no depende de que
    # el rendimiento sea positivo o negativo.
    assert resumen.porcentajes_reduccion == [5000]

    assert filas[
        "Rendimiento neto antes de reducciones"
    ].importes == [rendimiento]

    # La reducción se muestra también cuando es cero.
    assert filas[
        "Reducción por arrendamiento de vivienda"
    ].importes == [reduccion]

    assert filas[
        "Rendimiento neto reducido"
    ].importes == [rendimiento_reducido]

    assert (
        resumen.rendimiento_neto_reducido
        == rendimiento_reducido
    )


def test_irpf_agrupacion_y_orden_categorias_fiscales():
    """Agrupa los gastos según su clasificación fiscal."""

    inmueble = _crear_inmueble("P")
    inmueble.porcentaje_titular = 5000

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    clasificacion = {
        "TRIBUTOS": CategoriaFiscalIRPF(
            codigo="TRIBUTOS",
            nombre="Tributos fiscales",
            tratamiento="DEDUCIR",
            clasificaciones_contables=(
                "GAS_TRIBUTOS",
            ),
        ),
        "COMUNES": CategoriaFiscalIRPF(
            codigo="COMUNES",
            nombre="Gastos comunes",
            tratamiento="DEDUCIR",
            clasificaciones_contables=(
                "GAS_COMUNIDAD",
                "GAS_SEGUROS",
                "GAS_SERVICIOS_SUMINISTROS",
            ),
        ),
        "REPARACIONES": CategoriaFiscalIRPF(
            codigo="REPARACIONES",
            nombre="Reparación y conservación",
            tratamiento="DEDUCIR",
            clasificaciones_contables=(
                "GAS_SERVICIOS_SUMINISTROS.REPARACIONES",
            ),
        ),
    }

    # El usuario contabiliza gastos de distintas categorías.
    _crear_gasto(
        inmueble,
        date(2025, 1, 5),
        9000,
        categoria="GAS_TRIBUTOS",
        concepto="Tributo",
    )

    _crear_gasto(
        inmueble,
        date(2025, 2, 5),
        12000,
        categoria="GAS_COMUNIDAD",
        concepto="Cuota comunidad",
    )

    _crear_gasto_anual(
        inmueble,
        date(2025, 4, 5),
        18000,
        categoria="GAS_SEGUROS",
        concepto="Seguro anual",
    )

    _crear_gasto(
        inmueble,
        date(2025, 5, 5),
        4000,
        categoria="GAS_SERVICIOS_SUMINISTROS",
        subcategoria="REPARACIONES",
        concepto="Reparación",
    )

    _crear_gasto(
        inmueble,
        date(2025, 6, 5),
        5000,
        categoria="GAS_SERVICIOS_SUMINISTROS",
        concepto="Suministro",
    )

    # El usuario solicita el informe de IRPF.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion,
    )

    # El detalle utiliza las categorías fiscales y
    # conserva los importes completos contabilizados.
    assert [
        (linea.concepto, linea.categoria, linea.importe)
        for linea in _gastos_detalle(informe.detalle[0])
    ] == [
        ("Tributo", "Tributos fiscales", 9000),
        ("Cuota comunidad", "Gastos comunes", 12000),
        ("Seguro anual", "Gastos comunes", 18000),
        ("Reparación", "Reparación y conservación", 4000),
        ("Suministro", "Gastos comunes", 5000),
    ]

    assert informe.detalle[0].gastos == 48000

    # El resumen conserva el orden de la configuración
    # fiscal y aplica el porcentaje de titularidad.
    assert [
        (fila.concepto, fila.total)
        for fila in informe.resumen.filas[1:5]
    ] == [
        ("Tributos fiscales", 4500),
        ("Gastos comunes", 17500),
        ("Reparación y conservación", 2000),
        ("Total gastos contabilizados", 24000),
    ]

    # Todos los gastos corresponden íntegramente
    # al mismo contrato y no requieren repartos.
    assert informe.repartos == []


def test_irpf_tratamientos_fiscales_de_gastos():
    """Aplica el tratamiento fiscal de cada gasto."""

    inmueble = _crear_inmueble("P")
    inmueble.porcentaje_titular = 5000

    _crear_contrato(
        inmueble,
        date(2025, 2, 1),
    )

    clasificacion = {
        "COMUNIDAD": CategoriaFiscalIRPF(
            codigo="COMUNIDAD",
            nombre="Gastos de comunidad",
            tratamiento="DEDUCIR",
            clasificaciones_contables=(
                "GAS_COMUNIDAD",
            ),
        ),
        "MEJORAS": CategoriaFiscalIRPF(
            codigo="MEJORAS",
            nombre="Inversiones y mejoras",
            tratamiento="AMORTIZAR",
            clasificaciones_contables=(
                "GAS_INVERSIONES",
            ),
        ),
        "REVISION": CategoriaFiscalIRPF(
            codigo="REVISION",
            nombre="Gastos pendientes de revisión",
            tratamiento="REVISAR",
            clasificaciones_contables=(
                "GAS_SERVICIOS",
            ),
        ),
        "NO_COMPUTAR": CategoriaFiscalIRPF(
            codigo="NO_COMPUTAR",
            nombre="Gastos no computables",
            tratamiento="IGNORAR",
            clasificaciones_contables=(
                "GAS_OTROS",
            ),
        ),
    }

    # El usuario contabiliza un gasto deducible.
    _crear_gasto(
        inmueble,
        date(2025, 3, 5),
        12000,
        concepto="Cuota comunidad",
    )

    # Contabiliza una inversión y una devolución parcial.
    _crear_gasto(
        inmueble,
        date(2025, 4, 5),
        150000,
        categoria="GAS_INVERSIONES",
        concepto="Mejora del inmueble",
    )

    _crear_gasto(
        inmueble,
        date(2025, 4, 15),
        10000,
        categoria="GAS_INVERSIONES",
        concepto="Devolución parcial",
        negativo=True,
    )

    # Existe un gasto pendiente de revisión registrado
    # mientras el inmueble estaba desalquilado.
    _crear_gasto(
        inmueble,
        date(2025, 1, 15),
        48000,
        categoria="GAS_SERVICIOS",
        concepto="Informe técnico",
    )

    # Existe un gasto expresamente excluido.
    _crear_gasto_anual(
        inmueble,
        date(2025, 5, 5),
        30000,
        categoria="GAS_OTROS",
        concepto="Gasto no computable",
    )

    # Los gastos repercutidos se excluyen incluso antes
    # de resolver su clasificación fiscal.
    _crear_gasto(
        inmueble,
        date(2025, 6, 5),
        8000,
        categoria="GAS_SUMINISTROS",
        concepto="Recibo repercutido",
        tratamiento="REPERCUTIR",
    )

    # El usuario solicita el informe.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion,
    )

    gastos_detalle = [
        linea
        for detalle in informe.detalle
        for linea in _gastos_detalle(detalle)
    ]

    # Solo se incorpora directamente el gasto deducible.
    assert [
        (linea.concepto, linea.importe)
        for linea in gastos_detalle
    ] == [
        ("Cuota comunidad", 12000),
    ]

    filas = {
        fila.concepto: fila
        for fila in informe.resumen.filas
    }

    assert filas["Total gastos contabilizados"].total == 6000

    assert "Inversiones y mejoras" not in filas
    assert "Gastos pendientes de revisión" not in filas
    assert "Gastos no computables" not in filas

    # Los gastos amortizables conservan sus importes
    # originales, sin aplicar la titularidad.
    assert [
        (gasto.concepto, gasto.categoria, gasto.importe)
        for gasto in informe.gastos_amortizables
    ] == [
        ("Mejora del inmueble", "Inversiones y mejoras", 150000),
        ("Devolución parcial", "Inversiones y mejoras", -10000),
    ]

    # El gasto pendiente de revisión no se pierde por
    # corresponder a un período desalquilado.
    assert [
        (gasto.concepto, gasto.categoria, gasto.importe)
        for gasto in informe.gastos_pendientes_revision
    ] == [
        (
            "Informe técnico",
            "Gastos pendientes de revisión",
            48000,
        ),
    ]

    assert informe.repartos == []


def test_irpf_gastos_amortizables_inmueble_subdividido():
    """Conserva una sola vez cada gasto amortizable."""

    inmueble = _crear_inmueble("T")
    local1, local2 = inmueble.locales

    _crear_contrato(
        local1,
        date(2025, 1, 1),
    )

    _crear_contrato(
        local2,
        date(2025, 1, 1),
    )

    clasificacion = {
        "MEJORAS": CategoriaFiscalIRPF(
            codigo="MEJORAS",
            nombre="Inversiones y mejoras",
            tratamiento="AMORTIZAR",
            clasificaciones_contables=(
                "GAS_INVERSIONES",
            ),
        ),
    }

    # El usuario realiza una inversión en el inmueble
    # completo y otra en uno de los locales.
    _crear_gasto(
        inmueble,
        date(2025, 3, 5),
        300000,
        categoria="GAS_INVERSIONES",
        concepto="Mejora común",
    )

    _crear_gasto(
        local1,
        date(2025, 4, 5),
        125000,
        categoria="GAS_INVERSIONES",
        concepto="Mejora del local",
    )

    # El usuario consulta el informe del inmueble padre.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion,
    )

    assert [
        (gasto.unidad, gasto.concepto, gasto.importe)
        for gasto in informe.gastos_amortizables
    ] == [
        (inmueble, "Mejora común", 300000),
        (local1, "Mejora del local", 125000),
    ]

    # No se han generado deducciones directas ni
    # repartos fiscales de las inversiones.
    assert informe.repartos == []

    assert all(
        detalle.gastos == 0
        for detalle in informe.detalle
    )


def test_irpf_gasto_sin_clasificacion_fiscal():
    """No omite silenciosamente un gasto sin clasificación."""

    inmueble = _crear_inmueble("P")

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    _crear_gasto(
        inmueble,
        date(2025, 3, 5),
        15000,
        categoria="GAS_DESCONOCIDO",
        concepto="Gasto histórico",
    )

    # Existe un apunte histórico cuya clasificación
    # contable ya no figura en la configuración.
    with pytest.raises(
        ConfigError,
        match="GAS_DESCONOCIDO",
    ):
        preparar_informe_irpf(
            inmueble=inmueble,
            anio=2025,
            clasificacion_fiscal={},
        )


@pytest.mark.parametrize(
    ("codigo_fiscal", "limite"),
    [
        ("REPARACIONES", 5),
        ("FORMALIZACION", 2),
        ("DEFENSA_JURIDICA", 2),
        ("SERVICIOS_PERSONALES", 2),
    ],
)
def test_irpf_agrupacion_proveedores(
    clasificacion_proveedores_irpf,
    codigo_fiscal,
    limite,
):
    """Agrupa proveedores y conserva el detalle del resto."""

    inmueble = _crear_inmueble("P")
    inmueble.porcentaje_titular = 5000

    contrato = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    categoria = f"GAS_{codigo_fiscal}"

    # El usuario contabiliza gastos de más proveedores
    # de los que pueden identificarse individualmente.
    for numero in range(1, limite + 2):
        _crear_gasto(
            inmueble,
            date(2025, 3, numero),
            (limite + 2 - numero) * 10000,
            categoria=categoria,
            concepto=f"Factura {numero}",
            tercero_nif=f"NIF-{numero:02}",
            tercero_nombre=f"Proveedor {numero}",
            id=numero,
        )

    # Contabiliza otra factura del primer proveedor
    # y posteriormente una devolución parcial.
    _crear_gasto(
        inmueble,
        date(2025, 3, 15),
        3000,
        categoria=categoria,
        concepto="Segunda factura",
        tercero_nif=" nif-01 ",
        tercero_nombre="Proveedor 1",
        id=101,
    )

    _crear_gasto(
        inmueble,
        date(2025, 3, 16),
        1000,
        categoria=categoria,
        concepto="Devolución parcial",
        tercero_nif="NIF-01",
        tercero_nombre="Proveedor 1",
        negativo=True,
        id=102,
    )

    # El proveedor de menor importe tiene también
    # una devolución que debe conservarse en el detalle.
    ultimo_nif = f"NIF-{limite + 1:02}"

    _crear_gasto(
        inmueble,
        date(2025, 3, 17),
        2000,
        categoria=categoria,
        concepto="Devolución proveedor restante",
        tercero_nif=ultimo_nif,
        tercero_nombre=f"Proveedor {limite + 1}",
        negativo=True,
        id=103,
    )

    # Existen dos apuntes cuyo NIF no se ha registrado.
    for numero, importe in (
        (1, 4000),
        (2, 5000),
    ):
        _crear_gasto(
            inmueble,
            date(2025, 3, 17 + numero),
            importe,
            categoria=categoria,
            concepto=f"Gasto sin NIF {numero}",
            tercero_nif="",
            tercero_nombre="Proveedor sin identificar",
            id=103 + numero,
        )

    # El usuario obtiene el informe de IRPF.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_proveedores_irpf,
    )

    assert len(informe.desglose_proveedores) == 1

    desglose = informe.desglose_proveedores[0]

    assert desglose.periodo.contrato is contrato
    assert desglose.codigo_fiscal == codigo_fiscal

    assert (
        desglose.categoria
        == clasificacion_proveedores_irpf[codigo_fiscal].nombre
    )

    # Los proveedores se ordenan por importe acumulado,
    # respetando el límite de la categoría fiscal.
    assert [
        (proveedor.nif, proveedor.nombre, proveedor.importe)
        for proveedor in desglose.proveedores
    ] == [
        (
            f"NIF-{numero:02}",
            f"Proveedor {numero}",
            (limite + 2 - numero) * 5000
            + (1000 if numero == 1 else 0),
        )
        for numero in range(1, limite + 1)
    ]

    # Se conservan individualizados los apuntes
    # del proveedor que excede el límite.
    assert [
        (gasto.apunte_id, gasto.nif, gasto.concepto, gasto.importe)
        for gasto in desglose.resto_identificados
    ] == [
        (
            limite + 1,
            ultimo_nif,
            f"Factura {limite + 1}",
            5000,
        ),
        (
            103,
            ultimo_nif,
            "Devolución proveedor restante",
            -1000,
        ),
    ]

    # Los gastos sin NIF no se agrupan entre sí,
    # aunque tengan el mismo nombre de proveedor.
    assert [
        (gasto.apunte_id, gasto.concepto, gasto.importe)
        for gasto in desglose.sin_nif
    ] == [
        (104, "Gasto sin NIF 1", 2000),
        (105, "Gasto sin NIF 2", 2500),
    ]

    assert desglose.total_resto_identificados == 4000
    assert desglose.total_sin_nif == 4500
    assert desglose.total_resto == 8500

    # El importe coincide con el resumen fiscal
    # correspondiente al contrato.
    fila = next(
        fila
        for fila in informe.resumen.filas
        if fila.concepto == desglose.categoria
    )

    assert desglose.total == fila.importes[0]


def test_irpf_proveedores_por_contrato(
    clasificacion_proveedores_irpf,
):
    """Selecciona los proveedores de cada contrato."""

    inmueble = _crear_inmueble("P")

    contrato1 = _crear_contrato(
        inmueble,
        date(2025, 1, 1),
        date(2025, 6, 30),
    )

    contrato2 = _crear_contrato(
        inmueble,
        date(2025, 8, 1),
        date(2025, 12, 31),
    )

    categoria = "GAS_SERVICIOS_PERSONALES"

    # Existe un servicio anual que debe repartirse
    # entre ambos contratos y el período desalquilado.
    _crear_gasto_anual(
        inmueble,
        date(2025, 3, 5),
        36500,
        categoria=categoria,
        concepto="Servicio anual",
        tercero_nif="NIF-COMUN",
        tercero_nombre="Proveedor común",
        id=99,
    )

    # El usuario contabiliza otros servicios durante
    # el primer contrato.
    for nif, importe in (
        ("NIF-A", 20000),
        ("NIF-B", 19000),
    ):
        _crear_gasto(
            inmueble,
            date(2025, 4, 5),
            importe,
            categoria=categoria,
            tercero_nif=nif,
        )

    # Durante el segundo contrato se contabilizan
    # gastos de otros proveedores.
    for nif, importe in (
        ("NIF-C", 10000),
        ("NIF-D", 5000),
    ):
        _crear_gasto(
            inmueble,
            date(2025, 9, 5),
            importe,
            categoria=categoria,
            tercero_nif=nif,
        )

    # El usuario consulta el informe anual.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_proveedores_irpf,
    )

    assert len(informe.desglose_proveedores) == 2

    desglose1, desglose2 = informe.desglose_proveedores

    assert desglose1.periodo.contrato is contrato1
    assert desglose2.periodo.contrato is contrato2

    # En el primer contrato se identifican A y B.
    assert [
        (proveedor.nif, proveedor.importe)
        for proveedor in desglose1.proveedores
    ] == [
        ("NIF-A", 20000),
        ("NIF-B", 19000),
    ]

    # El servicio común queda incluido en el resto
    # únicamente por la parte de este contrato.
    assert [
        (gasto.apunte_id, gasto.nif, gasto.importe)
        for gasto in desglose1.resto_identificados
    ] == [
        (99, "NIF-COMUN", 18100),
    ]

    assert desglose1.total_resto == 18100
    assert desglose1.total == 57100

    # En el segundo contrato, el proveedor común
    # sí figura entre los de mayor importe.
    assert [
        (proveedor.nif, proveedor.importe)
        for proveedor in desglose2.proveedores
    ] == [
        ("NIF-COMUN", 15300),
        ("NIF-C", 10000),
    ]

    assert [
        (gasto.nif, gasto.importe)
        for gasto in desglose2.resto_identificados
    ] == [
        ("NIF-D", 5000),
    ]

    assert desglose2.total_resto == 5000
    assert desglose2.total == 30300

    # Los 31 días de julio, durante los cuales no
    # estuvo alquilado, no se incorporan al desglose.
    fila = next(
        fila
        for fila in informe.resumen.filas
        if fila.concepto == "Servicios personales de terceros"
    )

    assert fila.importes == [57100, 30300]


def test_irpf_proveedores_inmueble_subdividido(
    clasificacion_proveedores_irpf,
):
    """Respeta la distribución espacial del gasto."""

    inmueble = _crear_inmueble("T")
    inmueble.porcentaje_titular = 5000

    local1, local2 = inmueble.locales

    contrato1 = _crear_contrato(
        local1,
        date(2025, 1, 1),
    )

    contrato2 = _crear_contrato(
        local2,
        date(2025, 1, 1),
    )

    # El usuario contabiliza una reparación común
    # a ambos locales.
    apunte = _crear_gasto(
        inmueble,
        date(2025, 3, 10),
        10000,
        categoria="GAS_REPARACIONES",
        concepto="Reparación común",
        tercero_nif="NIF-COMUN",
        tercero_nombre="Empresa de mantenimiento",
    )

    # El reparto espacial ya está contabilizado.
    _distribuir_apunte(
        apunte,
        local1,
        4000,
        4000,
    )

    _distribuir_apunte(
        apunte,
        local2,
        6000,
        6000,
    )

    # El usuario solicita el informe del inmueble padre.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_proveedores_irpf,
    )

    assert len(informe.desglose_proveedores) == 2

    desgloses = {
        desglose.periodo.unidad.referencia: desglose
        for desglose in informe.desglose_proveedores
    }

    desglose1 = desgloses["LOCAL-1"]
    desglose2 = desgloses["LOCAL-2"]

    assert desglose1.periodo.contrato is contrato1
    assert desglose2.periodo.contrato is contrato2

    # Se respeta tanto la distribución contabilizada
    # como el 50 % de titularidad.
    assert [
        (proveedor.nif, proveedor.importe)
        for proveedor in desglose1.proveedores
    ] == [
        ("NIF-COMUN", 2000),
    ]

    assert [
        (proveedor.nif, proveedor.importe)
        for proveedor in desglose2.proveedores
    ] == [
        ("NIF-COMUN", 3000),
    ]

    assert desglose1.total == 2000
    assert desglose2.total == 3000

    assert desglose1.total_resto == 0
    assert desglose2.total_resto == 0


def test_irpf_proveedores_redondeo_titularidad(
    clasificacion_proveedores_irpf,
):
    """El desglose conserva el total fiscal redondeado."""

    inmueble = _crear_inmueble("P")
    inmueble.porcentaje_titular = 5000

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # Se registran pequeños gastos que provocan
    # diferencias si se redondean independientemente.
    for nif in (
        "NIF-C",
        "NIF-A",
        "NIF-B",
        "",
        "",
    ):
        _crear_gasto(
            inmueble,
            date(2025, 3, 5),
            1,
            categoria="GAS_SERVICIOS_PERSONALES",
            tercero_nif=nif,
        )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_proveedores_irpf,
    )

    desglose = informe.desglose_proveedores[0]

    # En caso de igualdad de importe, se ordenan
    # los proveedores por NIF.
    assert [
        proveedor.nif
        for proveedor in desglose.proveedores
    ] == [
        "NIF-A",
        "NIF-B",
    ]

    assert len(desglose.resto_identificados) == 1
    assert len(desglose.sin_nif) == 2

    assert desglose.resto_identificados[0].nif == "NIF-C"

    # Se conservan todos los céntimos del resumen,
    # aunque algunos importes individuales se redondeen.
    fila = next(
        fila
        for fila in informe.resumen.filas
        if fila.concepto == "Servicios personales de terceros"
    )

    assert fila.total == 3
    assert desglose.total == 3

    assert (
        sum(
            proveedor.importe
            for proveedor in desglose.proveedores
        )
        + desglose.total_resto
        == 3
    )

    assert (
        sum(
            gasto.importe
            for gasto in desglose.resto_identificados
        )
        + sum(
            gasto.importe
            for gasto in desglose.sin_nif
        )
        == desglose.total_resto
    )


def test_irpf_proveedores_solo_gastos_anexo_d(
    clasificacion_proveedores_irpf,
):
    """No genera desgloses que no corresponden al Anexo D."""

    inmueble = _crear_inmueble("P")

    _crear_contrato(
        inmueble,
        date(2025, 2, 1),
    )

    # El usuario registra gastos de categorías
    # que no requieren desglose de proveedores.
    for categoria in (
        "GAS_SUMINISTROS",
        "GAS_MEJORAS",
        "GAS_REVISION",
        "GAS_NO_COMPUTAR",
    ):
        _crear_gasto(
            inmueble,
            date(2025, 3, 5),
            10000,
            categoria=categoria,
            tercero_nif="NIF-A",
        )

    # Existe una reparación realizada mientras
    # el inmueble estaba desalquilado.
    _crear_gasto(
        inmueble,
        date(2025, 1, 15),
        20000,
        categoria="GAS_REPARACIONES",
        tercero_nif="NIF-B",
    )

    # Existe también un gasto repercutido.
    _crear_gasto(
        inmueble,
        date(2025, 4, 5),
        3000,
        categoria="GAS_REPARACIONES",
        tercero_nif="NIF-C",
        tratamiento="REPERCUTIR",
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_proveedores_irpf,
    )

    assert informe.desglose_proveedores == []


@pytest.mark.parametrize(
    (
        "ingresos",
        "reparaciones",
        "deducibles",
        "pendientes",
    ),
    [
        (800000, 500000, 500000, 0),
        (800000, 800000, 800000, 0),
        (800000, 950000, 800000, 150000),
        (0, 950000, 0, 950000),
    ],
)
def test_irpf_limite_gastos_un_contrato(
    clasificacion_proveedores_irpf,
    ingresos,
    reparaciones,
    deducibles,
    pendientes,
):
    """Limita la deducción sin alterar los gastos contabilizados."""

    inmueble = _crear_inmueble_amortizable(
        adquisicion=3000000,
        gastos=0,
        titularidad=5000,
    )

    _crear_datos_fiscales(
        inmueble,
        2025,
        valor_catastral=3000000,
    )

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    # El usuario contabiliza los ingresos completos
    # del inmueble, antes de aplicar la titularidad.
    if ingresos:
        _crear_ingreso(
            inmueble,
            date(2025, 2, 1),
            ingresos * 2,
        )

    # Contabiliza una reparación y otro gasto
    # no sujeto al límite de deducción.
    _crear_gasto(
        inmueble,
        date(2025, 3, 5),
        reparaciones * 2,
        categoria="GAS_REPARACIONES",
        tercero_nif="NIF-PROVEEDOR",
    )

    _crear_gasto(
        inmueble,
        date(2025, 4, 5),
        100000,
        categoria="GAS_SUMINISTROS",
    )

    # El usuario consulta el informe anual.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_proveedores_irpf,
    )

    resumen = informe.resumen
    limite = resumen.limite_gastos

    assert limite is not None
    assert limite.limite == ingresos
    assert limite.gastos == reparaciones
    assert limite.deducibles == deducibles
    assert limite.pendientes == pendientes

    filas = {
        fila.concepto: fila
        for fila in resumen.filas
    }

    # El resumen conserva todos los gastos que
    # deben introducirse en Renta WEB.
    assert filas[
        "Reparación y conservación"
    ].importes == [reparaciones]

    assert filas[
        "Total gastos contabilizados"
    ].importes == [reparaciones + 50000]

    assert filas[
        "Amortización"
    ].importes == [30000]

    # El rendimiento neto utiliza únicamente
    # las reparaciones fiscalmente deducibles.
    rendimiento_neto = (
        ingresos
        - deducibles
        - 50000
        - 30000
    )

    assert filas[
        "Rendimiento neto antes de reducciones"
    ].importes == [rendimiento_neto]

    # Se aplica la reducción ordinaria del 50 %
    # exclusivamente al rendimiento positivo.
    reduccion = max(0, rendimiento_neto) // 2

    assert filas[
        "Reducción por arrendamiento de vivienda"
    ].importes == [reduccion]

    assert resumen.rendimiento_neto_reducido == (
        rendimiento_neto - reduccion
    )

    # El detalle conserva los importes completos
    # de la contabilidad.
    assert informe.detalle[0].gastos == (
        reparaciones * 2 + 100000
    )

    # El desglose de proveedores conserva el gasto
    # anterior a la aplicación del límite.
    assert len(informe.desglose_proveedores) == 1

    assert (
        informe.desglose_proveedores[0].total
        == reparaciones
    )


@pytest.mark.parametrize(
    ("reparaciones2", "pendientes"),
    [
        (250000, 0),
        (350000, 0),
        (500000, 150000),
    ],
)
def test_irpf_limite_gastos_varios_contratos(
    clasificacion_proveedores_irpf,
    reparaciones2,
    pendientes,
):
    """Aplica el límite anual al conjunto del inmueble."""

    inmueble = _crear_inmueble_amortizable(
        adquisicion=3000000,
        gastos=0,
    )

    _crear_datos_fiscales(
        inmueble,
        2025,
        valor_catastral=3000000,
    )

    # Durante el año existen dos contratos sucesivos.
    _crear_contrato(
        inmueble,
        date(2023, 1, 1),
        date(2025, 6, 30),
    )

    _crear_contrato(
        inmueble,
        date(2025, 7, 1),
        date(2025, 12, 31),
    )

    # El usuario contabiliza los ingresos
    # correspondientes a cada contrato.
    _crear_ingreso(
        inmueble,
        date(2025, 2, 1),
        300000,
    )

    _crear_ingreso(
        inmueble,
        date(2025, 8, 1),
        500000,
    )

    # Los gastos del primer contrato superan
    # sus propios ingresos.
    _crear_gasto(
        inmueble,
        date(2025, 3, 5),
        450000,
        categoria="GAS_REPARACIONES",
    )

    _crear_gasto(
        inmueble,
        date(2025, 9, 5),
        reparaciones2,
        categoria="GAS_REPARACIONES",
    )

    # El usuario consulta el informe anual.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_proveedores_irpf,
    )

    resumen = informe.resumen
    limite = resumen.limite_gastos

    assert limite is not None
    assert limite.limite == 800000
    assert limite.gastos == 450000 + reparaciones2

    assert limite.deducibles == (
        450000 + reparaciones2 - pendientes
    )

    assert limite.pendientes == pendientes

    filas = {
        fila.concepto: fila
        for fila in resumen.filas
    }

    # Los gastos contabilizados no cambian.
    assert filas[
        "Reparación y conservación"
    ].importes == [450000, reparaciones2]

    assert filas[
        "Total gastos contabilizados"
    ].importes == [450000, reparaciones2]

    if pendientes == 0:
        # Aunque un contrato tenga más gastos
        # que ingresos, no se limita su deducción
        # si no se supera el límite del inmueble.
        amortizaciones = informe.amortizacion.importes_titular

        assert filas[
            "Rendimiento neto antes de reducciones"
        ].importes == [
            300000 - 450000 - amortizaciones[0],
            500000 - reparaciones2 - amortizaciones[1],
        ]

        assert resumen.rendimiento_neto_reducido is not None

    else:
        # No se presupone cómo distribuye Renta WEB
        # los gastos deducibles entre los contratos.
        assert filas[
            "Rendimiento neto antes de reducciones"
        ].importes == [None, None]

        assert resumen.rendimiento_neto_reducido is None


def test_irpf_sin_gastos_sujetos_al_limite(
    clasificacion_proveedores_irpf,
):
    """Omite el límite cuando no existen gastos afectados."""

    inmueble = _crear_inmueble("P")

    _crear_contrato(
        inmueble,
        date(2025, 1, 1),
    )

    _crear_ingreso(
        inmueble,
        date(2025, 2, 1),
        100000,
    )

    # El usuario contabiliza gastos que no están
    # sujetos al límite de deducción.
    _crear_gasto(
        inmueble,
        date(2025, 3, 5),
        150000,
        categoria="GAS_SUMINISTROS",
    )

    _crear_gasto(
        inmueble,
        date(2025, 4, 5),
        200000,
        categoria="GAS_REPARACIONES",
        tratamiento="REPERCUTIR",
    )

    _crear_gasto(
        inmueble,
        date(2025, 5, 5),
        300000,
        categoria="GAS_MEJORAS",
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        clasificacion_fiscal=clasificacion_proveedores_irpf,
    )

    assert informe.resumen.limite_gastos is None


@pytest.mark.parametrize(
    (
        "porcentajes",
        "esperados",
        "reducciones",
    ),
    [
        (
            {11: 7000},
            [7000, 5000],
            [190995, 186200],
        ),
        (
            {11: 0, 22: 0},
            [0, 0],
            [0, 0],
        ),
        (
            {22: 7025},
            [6000, 7025],
            [163710, 261611],
        ),
    ],
)
def test_irpf_reduccion_personalizada(
    porcentajes,
    esperados,
    reducciones,
):
    """Permite modificar la reducción de cada contrato."""

    inmueble = _crear_inmueble_amortizable(
        adquisicion=5475000,
        gastos=0,
        titularidad=5000,
    )

    _crear_datos_fiscales(
        inmueble,
        2025,
        valor_catastral=5475000,
    )

    # El inmueble tiene dos contratos sucesivos
    # con diferentes porcentajes ordinarios.
    contrato1 = _crear_contrato(
        inmueble,
        date(2023, 5, 25),
        date(2025, 6, 30),
    )

    contrato1.id = 11

    contrato2 = _crear_contrato(
        inmueble,
        date(2025, 7, 1),
        date(2025, 12, 31),
    )

    contrato2.id = 22

    # Se contabilizan los ingresos de los contratos.
    _crear_ingreso(
        inmueble,
        date(2025, 2, 1),
        600000,
    )

    _crear_ingreso(
        inmueble,
        date(2025, 8, 1),
        800000,
    )

    # El usuario consulta el informe con porcentajes
    # de reducción personalizados.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
        porcentajes_reduccion=porcentajes,
    )

    resumen = informe.resumen

    assert resumen.porcentajes_reduccion == esperados

    filas = {
        fila.concepto: fila
        for fila in resumen.filas
    }

    # Modificar los porcentajes no altera
    # el rendimiento neto antes de reducciones.
    rendimientos_netos = [272850, 372400]

    assert filas[
        "Rendimiento neto antes de reducciones"
    ].importes == rendimientos_netos

    # Se mantienen las filas de reducción incluso
    # cuando el usuario selecciona el 0 %.
    assert filas[
        "Reducción por arrendamiento de vivienda"
    ].importes == reducciones

    rendimientos_reducidos = [
        rendimiento - reduccion
        for rendimiento, reduccion in zip(
            rendimientos_netos,
            reducciones,
        )
    ]

    assert filas[
        "Rendimiento neto reducido"
    ].importes == rendimientos_reducidos

    assert (
        resumen.rendimiento_neto_reducido
        == sum(rendimientos_reducidos)
    )

    # Una nueva consulta sin porcentajes personalizados
    # recupera los porcentajes ordinarios.
    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=2025,
    )

    assert informe.resumen.porcentajes_reduccion == [
        6000,
        5000,
    ]



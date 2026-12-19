"""Pruebas del servicio de preparación del informe de IRPF."""

import pytest

from datetime import date
from decimal import Decimal

from contab.informes.irpf import (
    DetallePeriodoIRPF,
    LineaIRPF,
    PeriodoIRPF,
    preparar_informe_irpf,
)
from contab.models import (
    Contrato,
    ContratoInquilino,
    DatosFiscalesInmueble,
    Inmueble,
    Inquilino,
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

    inmueble = _crear_inmueble(tipo)

    # El usuario dispone de contratos reales
    # durante el ejercicio consultado.
    unidades = (
        inmueble.locales
        if tipo == "T"
        else [inmueble]
    )

    for unidad in unidades:
        _crear_contrato(
            unidad,
            date(2025, 2, 1),
            date(2025, 12, 31),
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


def test_irpf_ejercicio_en_curso():
    """Limita los períodos a la fecha actual."""

    hoy = date.today()
    inicio = date(hoy.year, 1, 1)

    inmueble = _crear_inmueble("P")

    contrato = _crear_contrato(
        inmueble,
        inicio,
    )

    informe = preparar_informe_irpf(
        inmueble=inmueble,
        anio=hoy.year,
    )

    assert len(informe.detalle) == 1

    periodo = informe.detalle[0].periodo

    assert periodo.contrato is contrato
    assert periodo.desde == inicio
    assert periodo.hasta == hoy
    assert periodo.dias == (hoy - inicio).days + 1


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



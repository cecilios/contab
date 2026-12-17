"""Pruebas del servicio de preparación del informe de IRPF."""

from datetime import date

import pytest

from contab.informes.irpf import (
    DetallePeriodoIRPF,
    LineaIRPF,
    PeriodoIRPF,
    preparar_informe_irpf,
)
from contab.models import Inmueble


def _crear_inmueble(tipo: str) -> Inmueble:
    """Construye un inmueble para las pruebas del servicio."""

    inmueble = Inmueble(
        referencia="INMUEBLE-IRPF",
        tipo=tipo,
        participacion=10000,
        porcentaje_titular=10000,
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


def test_irpf_detalle_acumula_iva_y_retenciones() -> None:
    """Los impuestos de los ingresos se acumulan por separado."""

    periodo = PeriodoIRPF(
        unidad=_crear_inmueble("L"),
        desde=date(2025, 1, 1),
        hasta=date(2025, 12, 31),
        contrato="Contrato 1",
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

    # Se prepara el informe del inmueble solicitado.
    informe = preparar_informe_irpf(
        inmueble=_crear_inmueble(tipo),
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

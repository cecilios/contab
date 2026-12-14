"""Pruebas de la lógica de negocio de los reembolsos."""

import pytest

from datetime import date
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from contab.models import (
    Contrato,
    ImputacionContrato,
    Inmueble,
    MovimientoPrevisto,
    SolicitudReembolso,
    SolicitudReembolsoLinea,
)
from contab.config import CategoriaContable
from contab.contabilidad.services import (
    buscar_gastos_repercutibles_pendientes,
    crear_apunte_contable,
)
from contab.reembolsos.services import (
    ReembolsoError,
    confirmar_solicitud_reembolso,
    preparar_eliminacion_solicitud_reembolso,
    preparar_gastos_asumidos,
    preparar_restauracion_gasto_asumido,
    preparar_solicitud_reembolso,
)



def _categorias_gastos():
    return {
        "GAS_COMUNIDAD": CategoriaContable(
            codigo="GAS_COMUNIDAD",
            naturaleza="GASTO",
            nombre="Comunidad",
            activa=True,
            subcategorias=(),
        ),
    }


def _contrato(
    inmueble: Inmueble,
    *,
    fecha_inicio: date = date(2026, 1, 1),
    fecha_fin: date | None = None,
) -> Contrato:
    return Contrato(
        inmueble=inmueble,
        fecha_inicio=fecha_inicio,
        fecha_vencimiento=(
            fecha_fin
            if fecha_fin is not None
            else date(2035, 12, 31)
        ),
        fecha_fin=fecha_fin,
        genera_factura=True,
        fecha_inicio_facturacion=fecha_inicio,
        fianza=0,
        direccion_facturacion="Dirección",
        poblacion_facturacion="Pontevedra",
        provincia_facturacion="Pontevedra",
        concepto_factura="Alquiler",
    )


def _crear_inmueble_prueba(**datos) -> Inmueble:
    """Construye inmuebles válidos para las pruebas."""

    es_hijo = (
        datos.get("inmueble_padre") is not None
        or datos.get("inmueble_padre_id") is not None
    )

    if es_hijo:
        propiedad = {
            "porcentaje_titular": None,
            "tipo_derecho": None,
            "porcentaje_derecho": None,
            "fecha_adquisicion": None,
            "tipo_adquisicion": None,
            "importe_adquisicion": None,
            "gastos_adquisicion": None,
            "fecha_transmision": None,
        }
    else:
        propiedad = {
            "porcentaje_titular": 10000,
            "tipo_derecho": "PLENA_PROPIEDAD",
            "porcentaje_derecho": 10000,
            "fecha_adquisicion": date(2020, 1, 1),
            "tipo_adquisicion": "ONEROSA",
            "importe_adquisicion": 0,
            "gastos_adquisicion": 0,
            "fecha_transmision": None,
        }

    return Inmueble(**{**propiedad, **datos})



def test_preparar_solicitud_reembolso_un_gasto(
    session,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-1",
        tipo="L",
        codigo_facturacion="L1",
        descripcion="Local",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad octubre",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble,
        contrato,
        apunte,
    ])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    solicitud = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=gastos,
    )

    assert solicitud.contrato is contrato
    assert solicitud.total == 10000
    assert len(solicitud.lineas) == 1

    linea = solicitud.lineas[0]

    assert linea.apunte is apunte
    assert linea.concepto == "Comunidad octubre"
    assert linea.importe_total == 10000
    assert linea.importe_aplicable == 10000
    assert linea.imputacion.contrato is contrato


@pytest.mark.parametrize(
    ("devolucion", "total_esperado"),
    [
        (3000, 7000),
        (10000, 0),
        (12000, -2000),
    ],
)
def test_preparar_solicitud_reembolso_compensa_apuntes_negativos(
    session,
    devolucion: int,
    total_esperado: int,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-1",
        tipo="L",
        codigo_facturacion="L1",
        descripcion="Local",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)
    categorias = _categorias_gastos()

    # El usuario registra un gasto repercutible de 100 €.
    gasto = crear_apunte_contable(
        inmueble=inmueble,
        categorias=categorias,
        fecha=date(2026, 10, 1),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad octubre",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    # Posteriormente registra una devolución del mismo gasto.
    abono = crear_apunte_contable(
        inmueble=inmueble,
        categorias=categorias,
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Devolución comunidad",
        base=devolucion,
        importe_negativo=True,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble,
        contrato,
        gasto,
        abono,
    ])
    session.commit()

    # El usuario consulta las repercusiones pendientes del contrato.
    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    assert len(pendientes) == 2

    # Selecciona el gasto y su devolución para una misma solicitud.
    preparada = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=pendientes,
    )

    assert preparada.contrato is contrato
    assert len(preparada.lineas) == 2
    assert preparada.total == total_esperado

    lineas = {
        linea.concepto: linea
        for linea in preparada.lineas
    }

    linea_gasto = lineas["Comunidad octubre"]
    linea_abono = lineas["Devolución comunidad"]

    # La solicitud conserva los importes con su signo económico.
    assert linea_gasto.importe_total == 10000
    assert linea_gasto.importe_aplicable == 10000

    assert linea_abono.importe_total == -devolucion
    assert linea_abono.importe_aplicable == -devolucion

    # Las imputaciones siguen almacenando magnitudes positivas.
    assert linea_gasto.imputacion.importe == 10000
    assert linea_abono.imputacion.importe == devolucion

    assert gasto.importe_negativo is False
    assert abono.importe_negativo is True


def test_preparar_solicitud_reembolso_subdividido_usa_importe_distribuido(
    session,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="EDIFICIO",
        tipo="T",
        codigo_facturacion="E",
        descripcion="Edificio",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    local_a = _crear_inmueble_prueba(
        referencia="LOCAL-A",
        tipo="L",
        codigo_facturacion="A",
        descripcion="Local A",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
        participacion=6000,
        inmueble_padre=inmueble,
    )

    _crear_inmueble_prueba(
        referencia="LOCAL-B",
        tipo="L",
        codigo_facturacion="B",
        descripcion="Local B",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
        participacion=4000,
        inmueble_padre=inmueble,
    )

    contrato = _contrato(local_a)

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad edificio",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble,
        contrato,
        apunte,
    ])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    solicitud = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=gastos,
    )

    assert solicitud.total == 6000
    assert len(solicitud.lineas) == 1

    linea = solicitud.lineas[0]

    assert linea.apunte is apunte
    assert linea.concepto == "Comunidad edificio"
    assert linea.importe_total == 10000
    assert linea.importe_aplicable == 6000

    assert linea.imputacion.apunte is None
    assert (
        linea.imputacion
        .distribucion_apunte
        .inmueble
        is local_a
    )


def test_preparar_solicitud_reembolso_suma_gastos_seleccionados(
    session,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-1",
        tipo="L",
        codigo_facturacion="L1",
        descripcion="Local",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)

    for concepto, importe in (
        ("Agua", 3500),
        ("Comunidad", 10000),
    ):
        session.add(
            crear_apunte_contable(
                inmueble=inmueble,
                categorias=_categorias_gastos(),
                fecha=date(2026, 10, 15),
                naturaleza="GASTO",
                categoria="GAS_COMUNIDAD",
                concepto=concepto,
                base=importe,
                tratamiento="REPERCUTIR",
            )
        )

    session.add_all([
        inmueble,
        contrato,
    ])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    solicitud = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=gastos,
    )

    assert solicitud.total == 13500
    assert [
        linea.importe_aplicable
        for linea in solicitud.lineas
    ] == [
        3500,
        10000,
    ]


def test_preparar_solicitud_reembolso_rechaza_seleccion_vacia(
    contrato,
) -> None:
    with pytest.raises(
        ReembolsoError,
        match="al menos un gasto",
    ):
        preparar_solicitud_reembolso(
            contrato=contrato,
            gastos=[],
        )


def test_preparar_solicitud_reembolso_rechaza_otro_contrato(
    session,
) -> None:
    inmueble_1 = _crear_inmueble_prueba(
        referencia="LOCAL-1",
        tipo="L",
        codigo_facturacion="L1",
        descripcion="Local 1",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    inmueble_2 = _crear_inmueble_prueba(
        referencia="LOCAL-2",
        tipo="L",
        codigo_facturacion="L2",
        descripcion="Local 2",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato_1 = _contrato(inmueble_1)
    contrato_2 = _contrato(inmueble_2)

    apunte = crear_apunte_contable(
        inmueble=inmueble_1,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble_1,
        inmueble_2,
        contrato_1,
        contrato_2,
        apunte,
    ])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato_1,
    )

    with pytest.raises(
        ReembolsoError,
        match="mismo contrato",
    ):
        preparar_solicitud_reembolso(
            contrato=contrato_2,
            gastos=gastos,
        )


def test_preparar_solicitud_reembolso_rechaza_gasto_duplicado(
    session,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-1",
        tipo="L",
        codigo_facturacion="L1",
        descripcion="Local",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble,
        contrato,
        apunte,
    ])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    with pytest.raises(
        ReembolsoError,
        match="dos veces",
    ):
        preparar_solicitud_reembolso(
            contrato=contrato,
            gastos=[
                gastos[0],
                gastos[0],
            ],
        )


def test_solicitud_reembolso_persiste_linea_de_apunte(
    session,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-1",
        tipo="L",
        codigo_facturacion="L1",
        descripcion="Local",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad octubre",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    solicitud = SolicitudReembolso(
        contrato=contrato,
        fecha_envio=date(2026, 10, 20),
    )

    solicitud.lineas.append(
        SolicitudReembolsoLinea(
            apunte=apunte,
            concepto="Comunidad octubre",
            importe=10000,
        )
    )

    session.add_all([
        inmueble,
        contrato,
        apunte,
        solicitud,
    ])
    session.commit()

    assert solicitud.id is not None
    assert solicitud.contrato is contrato
    assert solicitud.fecha_envio == date(2026, 10, 20)

    assert len(solicitud.lineas) == 1

    linea = solicitud.lineas[0]

    assert linea.apunte is apunte
    assert linea.distribucion_apunte is None
    assert linea.concepto == "Comunidad octubre"
    assert linea.importe == 10000
    assert solicitud.total == 10000


def test_solicitud_reembolso_persiste_linea_de_distribucion(
    session,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="EDIFICIO",
        tipo="T",
        codigo_facturacion="E",
        descripcion="Edificio",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    local_a = _crear_inmueble_prueba(
        referencia="LOCAL-A",
        tipo="L",
        codigo_facturacion="A",
        descripcion="Local A",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
        participacion=6000,
        inmueble_padre=inmueble,
    )

    _crear_inmueble_prueba(
        referencia="LOCAL-B",
        tipo="L",
        codigo_facturacion="B",
        descripcion="Local B",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
        participacion=4000,
        inmueble_padre=inmueble,
    )

    contrato = _contrato(local_a)

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad edificio",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    distribucion = next(
        distribucion
        for distribucion in apunte.distribuciones
        if distribucion.inmueble is local_a
    )

    solicitud = SolicitudReembolso(
        contrato=contrato,
        fecha_envio=date(2026, 10, 20),
    )

    solicitud.lineas.append(
        SolicitudReembolsoLinea(
            distribucion_apunte=distribucion,
            concepto="Comunidad edificio",
            importe=6000,
        )
    )

    session.add_all([
        inmueble,
        contrato,
        apunte,
        solicitud,
    ])
    session.commit()

    linea = solicitud.lineas[0]

    assert linea.apunte is None
    assert linea.distribucion_apunte is distribucion
    assert linea.importe == 6000
    assert solicitud.total == 6000


@pytest.mark.parametrize(
    "usar_ambos",
    [
        False,
        True,
    ],
)
def test_linea_solicitud_reembolso_exige_un_origen(
    session,
    usar_ambos: bool,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="EDIFICIO",
        tipo="T",
        codigo_facturacion="E",
        descripcion="Edificio",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    local_a = _crear_inmueble_prueba(
        referencia="LOCAL-A",
        tipo="L",
        codigo_facturacion="A",
        descripcion="Local A",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
        participacion=10000,
        inmueble_padre=inmueble,
    )

    contrato = _contrato(local_a)

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    solicitud = SolicitudReembolso(
        contrato=contrato,
        fecha_envio=date(2026, 10, 20),
    )

    distribucion = apunte.distribuciones[0]

    linea = SolicitudReembolsoLinea(
        solicitud=solicitud,
        apunte=apunte if usar_ambos else None,
        distribucion_apunte=(
            distribucion
            if usar_ambos
            else None
        ),
        concepto="Comunidad",
        importe=10000,
    )

    session.add_all([
        inmueble,
        contrato,
        apunte,
        solicitud,
        linea,
    ])

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()


@pytest.mark.parametrize(
    "importe",
    [
        0,
        -1,
    ],
)
def test_linea_solicitud_reembolso_exige_importe_positivo(
    session,
    contrato,
    importe: int,
) -> None:
    apunte = crear_apunte_contable(
        inmueble=contrato.inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    solicitud = SolicitudReembolso(
        contrato=contrato,
        fecha_envio=date(2026, 10, 20),
    )

    solicitud.lineas.append(
        SolicitudReembolsoLinea(
            apunte=apunte,
            concepto="Comunidad",
            importe=importe,
        )
    )

    session.add(solicitud)

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()


def test_solicitud_reembolso_no_duplica_apunte(
    session,
    contrato,
) -> None:
    apunte = crear_apunte_contable(
        inmueble=contrato.inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    solicitud = SolicitudReembolso(
        contrato=contrato,
        fecha_envio=date(2026, 10, 20),
    )

    solicitud.lineas.extend([
        SolicitudReembolsoLinea(
            apunte=apunte,
            concepto="Comunidad",
            importe=5000,
        ),
        SolicitudReembolsoLinea(
            apunte=apunte,
            concepto="Comunidad",
            importe=5000,
        ),
    ])

    session.add(solicitud)

    with pytest.raises(IntegrityError):
        session.flush()

    session.rollback()


def test_preparar_solicitud_explica_prorrateo_por_frontera_contrato(
    session,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-A",
        tipo="L",
        codigo_facturacion="A",
        descripcion="Local A",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(
        inmueble,
        fecha_inicio=date(2026, 7, 1),
    )

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 8, 13),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Agua. 01/06/2026 al 01/08/2026",
        base=2839,
        periodo_desde=date(2026, 6, 1),
        periodo_hasta=date(2026, 8, 1),
        dia_hasta_incluido=False,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble,
        contrato,
        apunte,
    ])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    solicitud = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=gastos,
    )

    linea = solicitud.lineas[0]

    assert linea.importe_total == 2839
    assert linea.importe_aplicable == 1443
    assert linea.reparto_espacial is None

    assert linea.prorrateo_temporal is not None
    assert (
        linea.prorrateo_temporal.dias_totales
        == 61
    )
    assert (
        linea.prorrateo_temporal.dias_contrato
        == 31
    )
    assert (
        linea.prorrateo_temporal.importe_base
        == 2839
    )
    assert (
        linea.prorrateo_temporal.importe_resultante
        == 1443
    )


def test_preparar_solicitud_no_explica_periodo_completamente_cubierto(
    session,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-A",
        tipo="L",
        codigo_facturacion="A",
        descripcion="Local A",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(
        inmueble,
        fecha_inicio=date(2026, 1, 1),
    )

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 8, 13),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Agua. 01/06/2026 al 01/08/2026",
        base=2839,
        periodo_desde=date(2026, 6, 1),
        periodo_hasta=date(2026, 8, 1),
        dia_hasta_incluido=False,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble,
        contrato,
        apunte,
    ])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    solicitud = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=gastos,
    )

    assert len(solicitud.lineas) == 1

    linea = solicitud.lineas[0]

    assert linea.importe_total == 2839
    assert linea.importe_aplicable == 2839
    assert linea.reparto_espacial is None
    assert linea.prorrateo_temporal is None


def test_confirmar_solicitud_reembolso_prepara_todos_los_efectos(
    session,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-1",
        tipo="L",
        codigo_facturacion="L1",
        descripcion="Local",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad octubre",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble,
        contrato,
        apunte,
    ])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    preparada = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=gastos,
    )

    confirmacion = confirmar_solicitud_reembolso(
        preparada=preparada,
        fecha_envio=date(2026, 10, 20),
    )

    solicitud = confirmacion.solicitud

    assert solicitud.contrato is contrato
    assert solicitud.fecha_envio == date(2026, 10, 20)
    assert solicitud.total == 10000

    assert len(solicitud.lineas) == 1

    linea = solicitud.lineas[0]

    assert linea.apunte is apunte
    assert linea.distribucion_apunte is None
    assert linea.concepto == "Comunidad octubre"
    assert linea.importe == 10000

    assert len(confirmacion.imputaciones) == 1

    imputacion = confirmacion.imputaciones[0]

    assert imputacion.apunte is apunte
    assert imputacion.contrato is contrato
    assert imputacion.importe == 10000

    movimiento = confirmacion.movimiento

    assert movimiento.solicitud_reembolso is solicitud
    assert movimiento.apunte is None
    assert movimiento.contrato is contrato
    assert movimiento.inmueble is inmueble
    assert movimiento.naturaleza == "INGRESO"
    assert movimiento.concepto == "Reembolso. Comunidad octubre"
    assert movimiento.importe_esperado == 10000
    assert movimiento.estado == "PENDIENTE"
    assert movimiento.fecha_prevista_desde is None
    assert movimiento.fecha_prevista_hasta is None

    assert apunte.naturaleza == "GASTO"
    assert apunte.concepto == "Comunidad octubre"
    assert apunte.tratamiento == "REPERCUTIR"

    # comprobar la persistencia
    session.add_all([
        confirmacion.solicitud,
        confirmacion.movimiento,
        *confirmacion.imputaciones,
    ])
    session.commit()

    assert confirmacion.solicitud.id is not None
    assert confirmacion.movimiento.id is not None
    assert confirmacion.imputaciones[0].id is not None

    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    assert pendientes == []


@pytest.mark.parametrize(
    ("devolucion", "saldo", "naturaleza_prevista"),
    [
        (3000, 7000, "INGRESO"),
        (10000, 0, None),
        (12000, -2000, "GASTO"),
    ],
)
def test_confirmar_solicitud_reembolso_con_apuntes_negativos(
    session,
    devolucion: int,
    saldo: int,
    naturaleza_prevista: str | None,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-1",
        tipo="L",
        codigo_facturacion="L1",
        descripcion="Local",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)
    categorias = _categorias_gastos()

    # El usuario registra un gasto repercutible de 100 €.
    gasto = crear_apunte_contable(
        inmueble=inmueble,
        categorias=categorias,
        fecha=date(2026, 10, 1),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad octubre",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    # También registra una devolución repercutible.
    abono = crear_apunte_contable(
        inmueble=inmueble,
        categorias=categorias,
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Devolución comunidad",
        base=devolucion,
        importe_negativo=True,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble,
        contrato,
        gasto,
        abono,
    ])
    session.commit()

    # El usuario prepara una solicitud con ambos apuntes.
    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    preparada = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=pendientes,
    )

    assert preparada.total == saldo

    # El usuario confirma el envío de la solicitud.
    confirmacion = confirmar_solicitud_reembolso(
        preparada=preparada,
        fecha_envio=date(2026, 10, 20),
    )

    solicitud = confirmacion.solicitud

    assert solicitud.contrato is contrato
    assert solicitud.fecha_envio == date(2026, 10, 20)
    assert len(solicitud.lineas) == 2
    assert solicitud.total == saldo

    lineas = {
        linea.concepto: linea
        for linea in solicitud.lineas
    }

    # Las líneas persistibles mantienen magnitudes positivas.
    assert lineas["Comunidad octubre"].importe == 10000
    assert lineas["Devolución comunidad"].importe == devolucion

    assert lineas["Comunidad octubre"].apunte is gasto
    assert lineas["Devolución comunidad"].apunte is abono

    # Ambas imputaciones quedan asociadas a la solicitud.
    assert len(confirmacion.imputaciones) == 2

    if saldo == 0:
        # No existe ningún cobro ni pago que conciliar.
        assert confirmacion.movimiento is None
    else:
        # Se prevé un cobro o pago según el signo del saldo.
        movimiento = confirmacion.movimiento

        assert movimiento is not None
        assert movimiento.naturaleza == naturaleza_prevista
        assert movimiento.importe_esperado == abs(saldo)
        assert movimiento.solicitud_reembolso is solicitud
        assert movimiento.estado == "PENDIENTE"

    # Guardamos la solicitud y las imputaciones.
    session.add(confirmacion.solicitud)
    session.add_all(confirmacion.imputaciones)

    # Si existe movimiento previsto, también lo guardamos.
    if confirmacion.movimiento is not None:
        session.add(confirmacion.movimiento)

        # Comprobamos que pertenece a la sesión.
        assert confirmacion.movimiento in session

    session.commit()

    if confirmacion.movimiento is not None:
        assert confirmacion.movimiento.id is not None

        guardado = session.get(
            MovimientoPrevisto,
            confirmacion.movimiento.id,
        )

        assert guardado is not None
        assert guardado.naturaleza == naturaleza_prevista
        assert guardado.importe_esperado == abs(saldo)

    assert solicitud.id is not None

    assert all(
        linea.id is not None
        for linea in solicitud.lineas
    )

    assert all(
        imputacion.id is not None
        for imputacion in confirmacion.imputaciones
    )

    # El contrato ya no tiene esos apuntes pendientes.
    pendientes_restantes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    assert pendientes_restantes == []


@pytest.mark.parametrize(
    ("conceptos", "concepto_esperado"),
    [
        (
            ["Agua", "Comunidad"],
            "Reembolso. Agua, Comunidad",
        ),
        (
            ["Agua", "Comunidad", "Basuras"],
            "Reembolso. 3 gastos",
        ),
    ],
)
def test_confirmar_reembolso_genera_concepto_descriptivo(
    session,
    conceptos,
    concepto_esperado,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-REEMBOLSO-CONCEPTO",
        tipo="L",
        codigo_facturacion="LRC",
        descripcion="Local de prueba",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)

    apuntes = [
        crear_apunte_contable(
            inmueble=inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 10, 15),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto=concepto,
            base=1000,
            tratamiento="REPERCUTIR",
        )
        for concepto in conceptos
    ]

    session.add_all([
        inmueble,
        contrato,
        *apuntes,
    ])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    # Fijamos expresamente el orden de la solicitud.
    gastos_por_concepto = {
        gasto.apunte.concepto: gasto
        for gasto in gastos
    }

    gastos_ordenados = [
        gastos_por_concepto[concepto]
        for concepto in conceptos
    ]

    preparada = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=gastos_ordenados,
    )

    confirmacion = confirmar_solicitud_reembolso(
        preparada=preparada,
        fecha_envio=date(2026, 10, 20),
    )

    movimiento = confirmacion.movimiento

    assert movimiento.concepto == concepto_esperado
    assert movimiento.naturaleza == "INGRESO"
    assert movimiento.importe_esperado == 1000 * len(conceptos)
    assert movimiento.contrato is contrato

    # El detalle permanece íntegro en la solicitud.
    assert [
        linea.concepto
        for linea in confirmacion.solicitud.lineas
    ] == conceptos

    assert len(confirmacion.imputaciones) == len(conceptos)


def test_preparar_eliminacion_solicitud_reembolso(
    session,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-1",
        tipo="L",
        codigo_facturacion="L1",
        descripcion="Local",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad octubre",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble,
        contrato,
        apunte,
    ])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    preparada = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=gastos,
    )

    confirmacion = confirmar_solicitud_reembolso(
        preparada=preparada,
        fecha_envio=date(2026, 10, 20),
    )

    session.add_all([
        confirmacion.solicitud,
        confirmacion.movimiento,
        *confirmacion.imputaciones,
    ])
    session.commit()

    eliminacion = (
        preparar_eliminacion_solicitud_reembolso(
            confirmacion.solicitud
        )
    )

    assert eliminacion.solicitud is confirmacion.solicitud
    assert eliminacion.movimiento is confirmacion.movimiento

    assert tuple(
        eliminacion.solicitud.lineas
    ) == eliminacion.lineas

    assert (
        eliminacion.imputaciones
        == confirmacion.imputaciones
    )


def test_preparar_eliminacion_solicitud_reembolso_permite_cancelado(
    session,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-1",
        tipo="L",
        codigo_facturacion="L1",
        descripcion="Local",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad octubre",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble,
        contrato,
        apunte,
    ])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    preparada = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=gastos,
    )

    confirmacion = confirmar_solicitud_reembolso(
        preparada=preparada,
        fecha_envio=date(2026, 10, 20),
    )

    confirmacion.movimiento.estado = "CANCELADO"

    session.add_all([
        confirmacion.solicitud,
        confirmacion.movimiento,
        *confirmacion.imputaciones,
    ])
    session.commit()

    eliminacion = (
        preparar_eliminacion_solicitud_reembolso(
            confirmacion.solicitud
        )
    )

    assert eliminacion.movimiento.estado == "CANCELADO"


@pytest.mark.parametrize(
    ("estado", "mensaje"),
    [
        (
            "PARCIAL",
            "movimiento parcialmente conciliado",
        ),
        (
            "CONCILIADO",
            "movimiento conciliado",
        ),
    ],
)
def test_preparar_eliminacion_solicitud_reembolso_rechaza_conciliacion(
    session,
    estado: str,
    mensaje: str,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-1",
        tipo="L",
        codigo_facturacion="L1",
        descripcion="Local",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad octubre",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble,
        contrato,
        apunte,
    ])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    preparada = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=gastos,
    )

    confirmacion = confirmar_solicitud_reembolso(
        preparada=preparada,
        fecha_envio=date(2026, 10, 20),
    )

    confirmacion.movimiento.estado = estado

    session.add_all([
        confirmacion.solicitud,
        confirmacion.movimiento,
        *confirmacion.imputaciones,
    ])
    session.commit()

    with pytest.raises(
        ReembolsoError,
        match=mensaje,
    ):
        preparar_eliminacion_solicitud_reembolso(
            confirmacion.solicitud
        )


def test_preparar_eliminacion_solicitud_reembolso_exige_movimiento(
    session,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-1",
        tipo="L",
        codigo_facturacion="L1",
        descripcion="Local",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)

    solicitud = SolicitudReembolso(
        contrato=contrato,
        fecha_envio=date(2026, 10, 20),
    )

    session.add_all([
        inmueble,
        contrato,
        solicitud,
    ])
    session.commit()

    with pytest.raises(
        ReembolsoError,
        match="movimiento previsto",
    ):
        preparar_eliminacion_solicitud_reembolso(
            solicitud
        )


def test_eliminar_solicitud_hace_que_el_gasto_vuelva_a_estar_pendiente(
    session,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-1",
        tipo="L",
        codigo_facturacion="L1",
        descripcion="Local",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad octubre",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble,
        contrato,
        apunte,
    ])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    preparada = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=gastos,
    )

    confirmacion = confirmar_solicitud_reembolso(
        preparada=preparada,
        fecha_envio=date(2026, 10, 20),
    )

    session.add_all([
        confirmacion.solicitud,
        confirmacion.movimiento,
        *confirmacion.imputaciones,
    ])
    session.commit()

    assert (
        buscar_gastos_repercutibles_pendientes(
            session,
            contrato=contrato,
        )
        == []
    )

    eliminacion = (
        preparar_eliminacion_solicitud_reembolso(
            confirmacion.solicitud
        )
    )

    session.delete(eliminacion.movimiento)

    for linea in eliminacion.lineas:
        session.delete(linea)

    for imputacion in eliminacion.imputaciones:
        session.delete(imputacion)

    session.delete(eliminacion.solicitud)

    session.commit()

    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    assert len(pendientes) == 1
    assert pendientes[0].apunte is apunte
    assert pendientes[0].imputacion.importe == 10000


@pytest.mark.parametrize(
    ("desde", "hasta", "concepto_esperado"),
    [
        (
            date(2026, 8, 23),
            date(2026, 9, 27),
            "Reembolso. Agua 23/08/2026 a 27/09/2026",
        ),
        (
            date(2026, 9, 1),
            date(2026, 9, 30),
            "Reembolso. Agua 01/09/2026 a 30/09/2026",
        ),
    ],
)
def test_confirmar_reembolso_un_gasto_incluye_periodo(
    session,
    desde,
    hasta,
    concepto_esperado,
) -> None:
    inmueble = _crear_inmueble_prueba(
        referencia="LOCAL-REEMBOLSO-PERIODO",
        tipo="L",
        codigo_facturacion="LRP",
        descripcion="Local de prueba",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    contrato = _contrato(inmueble)

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto=f"Agua {desde:%d/%m/%Y} a {hasta:%d/%m/%Y}",
        base=2045,
        tratamiento="REPERCUTIR",
        periodo_desde=desde,
        periodo_hasta=hasta,
        dia_hasta_incluido=True,
    )

    session.add_all([inmueble, contrato, apunte])
    session.commit()

    gastos = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    preparada = preparar_solicitud_reembolso(
        contrato=contrato,
        gastos=gastos,
    )

    confirmacion = confirmar_solicitud_reembolso(
        preparada=preparada,
        fecha_envio=date(2026, 10, 20),
    )

    movimiento = confirmacion.movimiento

    concepto_esperado = (
        f"Reembolso. Agua {desde:%d/%m/%Y} "
        f"a {hasta:%d/%m/%Y}"
    )

    assert movimiento.concepto == concepto_esperado
    assert movimiento.naturaleza == "INGRESO"
    assert movimiento.importe_esperado == 2045
    assert movimiento.contrato is contrato

    # El gasto original no se transforma en ingreso.
    assert apunte.naturaleza == "GASTO"
    assert apunte.concepto == f"Agua {desde:%d/%m/%Y} a {hasta:%d/%m/%Y}"
    assert apunte.periodo_desde == desde
    assert apunte.periodo_hasta == hasta

    # La solicitud sigue conservando el detalle original.
    assert len(confirmacion.solicitud.lineas) == 1
    assert confirmacion.solicitud.lineas[0].concepto == f"Agua {desde:%d/%m/%Y} a {hasta:%d/%m/%Y}"


@pytest.mark.parametrize("importe_negativo", [False, True])
def test_asumir_gasto_de_un_contrato(
    session,
    inmueble,
    importe_negativo,
) -> None:
    """Asume únicamente la parte correspondiente al contrato seleccionado."""

    contrato_antiguo = _contrato(
        inmueble,
        fecha_inicio=date(2026, 1, 1),
        fecha_fin=date(2026, 6, 30),
    )

    contrato_actual = _contrato(
        inmueble,
        fecha_inicio=date(2026, 7, 1),
    )

    # El usuario registra un gasto correspondiente a dos contratos.
    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 8, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Gasto compartido",
        base=6100,
        iva_importe=1281,
        importe_negativo=importe_negativo,
        periodo_desde=date(2026, 6, 1),
        periodo_hasta=date(2026, 8, 1),
        dia_hasta_incluido=False,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        contrato_antiguo,
        contrato_actual,
        apunte,
    ])
    session.commit()

    # Consulta los gastos pendientes del antiguo inquilino.
    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato_antiguo,
    )

    assert len(pendientes) == 1
    assert pendientes[0].imputacion.base == 3000
    assert pendientes[0].imputacion.iva_importe == 630
    assert pendientes[0].imputacion.importe == 3630

    # Decide asumir únicamente la parte del antiguo inquilino.
    imputaciones = preparar_gastos_asumidos(
        contrato=contrato_antiguo,
        gastos=pendientes,
    )

    session.add_all(imputaciones)
    session.commit()

    # Comprueba la imputación persistida.
    imputacion = session.scalars(
        select(ImputacionContrato)
    ).one()

    assert imputacion.asumido_por_propietario is True
    assert imputacion.contrato is contrato_antiguo
    assert imputacion.apunte is apunte
    assert imputacion.base == 3000
    assert imputacion.iva_importe == 630
    assert imputacion.retencion_importe == 0
    assert imputacion.importe == 3630

    # El antiguo inquilino ya no tiene este gasto pendiente.
    assert buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato_antiguo,
    ) == []

    # La parte del inquilino actual sigue pendiente.
    pendientes_actual = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato_actual,
    )

    assert len(pendientes_actual) == 1
    assert pendientes_actual[0].imputacion.base == 3100
    assert pendientes_actual[0].imputacion.iva_importe == 651
    assert pendientes_actual[0].imputacion.importe == 3751

    # No se han generado solicitudes ni movimientos previstos.
    assert session.scalars(
        select(SolicitudReembolso)
    ).all() == []

    assert session.scalars(
        select(MovimientoPrevisto)
    ).all() == []

    # El apunte original permanece intacto.
    assert apunte.tratamiento == "REPERCUTIR"
    assert apunte.base == 6100
    assert apunte.total == 7381
    assert apunte.importe_negativo is importe_negativo


def test_asumir_gastos_rechaza_seleccion_vacia(
    contrato,
) -> None:
    """No permite asumir gastos sin seleccionar ninguno."""

    with pytest.raises(
        ReembolsoError,
        match="al menos un gasto",
    ):
        preparar_gastos_asumidos(
            contrato=contrato,
            gastos=[],
        )


def test_asumir_varios_gastos(
    session,
    contrato,
) -> None:
    """Permite asumir varios gastos de un mismo contrato."""

    # El usuario registra dos gastos repercutibles.
    apuntes = [
        crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 10, dia),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto=f"Gasto {dia}",
            base=importe,
            tratamiento="REPERCUTIR",
        )
        for dia, importe in [(1, 10000), (15, 5000)]
    ]

    session.add_all(apuntes)
    session.commit()

    # Selecciona ambos gastos y decide asumirlos.
    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    assert len(pendientes) == 2

    imputaciones = preparar_gastos_asumidos(
        contrato=contrato,
        gastos=pendientes,
    )

    session.add_all(imputaciones)
    session.commit()

    # Comprueba que ambos gastos han sido asumidos.
    persistidas = session.scalars(
        select(ImputacionContrato)
    ).all()

    assert len(persistidas) == 2
    assert all(
        imputacion.asumido_por_propietario
        for imputacion in persistidas
    )
    assert sum(
        imputacion.importe
        for imputacion in persistidas
    ) == 15000

    assert buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    ) == []


def test_asumir_gastos_rechaza_otro_contrato(
    session,
    inmueble,
) -> None:
    """No permite asumir gastos de un contrato diferente."""

    contrato_antiguo = _contrato(
        inmueble,
        fecha_inicio=date(2026, 1, 1),
        fecha_fin=date(2026, 6, 30),
    )

    contrato_actual = _contrato(
        inmueble,
        fecha_inicio=date(2026, 7, 1),
    )

    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 1),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        contrato_antiguo,
        contrato_actual,
        apunte,
    ])
    session.commit()

    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato_actual,
    )

    assert len(pendientes) == 1

    with pytest.raises(
        ReembolsoError,
        match="mismo contrato",
    ):
        preparar_gastos_asumidos(
            contrato=contrato_antiguo,
            gastos=pendientes,
        )

    assert pendientes[0].imputacion.asumido_por_propietario is not True


def test_asumir_gastos_rechaza_gasto_duplicado(
    session,
    contrato,
) -> None:
    """No permite asumir dos veces un mismo gasto."""

    apunte = crear_apunte_contable(
        inmueble=contrato.inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 1),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    session.add(apunte)
    session.commit()

    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    assert len(pendientes) == 1

    with pytest.raises(
        ReembolsoError,
        match="dos veces",
    ):
        preparar_gastos_asumidos(
            contrato=contrato,
            gastos=[pendientes[0], pendientes[0]],
        )

    assert pendientes[0].imputacion.asumido_por_propietario is not True


def test_asumir_gasto_subdividido(
    session,
) -> None:
    """Asume únicamente la distribución del contrato seleccionado."""

    inmueble = _crear_inmueble_prueba(
        referencia="EDIFICIO",
        tipo="T",
        codigo_facturacion="E",
        descripcion="Edificio",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    local_a = _crear_inmueble_prueba(
        referencia="LOCAL-A",
        tipo="L",
        codigo_facturacion="A",
        descripcion="Local A",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
        participacion=6000,
        inmueble_padre=inmueble,
    )

    local_b = _crear_inmueble_prueba(
        referencia="LOCAL-B",
        tipo="L",
        codigo_facturacion="B",
        descripcion="Local B",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
        participacion=4000,
        inmueble_padre=inmueble,
    )

    contrato_a = _contrato(local_a)
    contrato_b = _contrato(local_b)

    # El usuario registra un gasto común del edificio.
    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad edificio",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        inmueble,
        contrato_a,
        contrato_b,
        apunte,
    ])
    session.commit()

    # Decide asumir únicamente el gasto del local A.
    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato_a,
    )

    assert len(pendientes) == 1

    imputaciones = preparar_gastos_asumidos(
        contrato=contrato_a,
        gastos=pendientes,
    )

    session.add_all(imputaciones)
    session.commit()

    # Comprueba que se ha persistido la distribución correcta.
    imputacion = session.scalars(
        select(ImputacionContrato)
    ).one()

    assert imputacion.asumido_por_propietario is True
    assert imputacion.contrato is contrato_a
    assert imputacion.apunte is None
    assert imputacion.distribucion_apunte.inmueble is local_a
    assert imputacion.base == 6000
    assert imputacion.importe == 6000

    # El local A ya no tiene este gasto pendiente.
    assert buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato_a,
    ) == []

    # El gasto correspondiente al local B sigue pendiente.
    pendientes_b = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato_b,
    )

    assert len(pendientes_b) == 1
    assert pendientes_b[0].imputacion.base == 4000

    # El apunte original no se modifica.
    assert apunte.base == 10000
    assert apunte.tratamiento == "REPERCUTIR"


def test_restaurar_gasto_asumido(
    session,
    contrato,
) -> None:
    """Un gasto asumido puede volver a estar pendiente."""

    # El usuario registra un gasto repercutible.
    apunte = crear_apunte_contable(
        inmueble=contrato.inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 1),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    session.add(apunte)
    session.commit()

    # Decide asumir el gasto.
    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    imputaciones = preparar_gastos_asumidos(
        contrato=contrato,
        gastos=pendientes,
    )

    session.add_all(imputaciones)
    session.commit()

    assert buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    ) == []

    imputacion = session.scalars(
        select(ImputacionContrato)
    ).one()

    # Posteriormente decide restaurar el gasto como pendiente.
    restaurada = preparar_restauracion_gasto_asumido(
        imputacion
    )

    session.delete(restaurada)
    session.commit()

    # Comprueba que la imputación ha desaparecido.
    assert session.scalars(
        select(ImputacionContrato)
    ).all() == []

    # El gasto vuelve a estar pendiente por el importe original.
    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato,
    )

    assert len(pendientes) == 1
    assert pendientes[0].apunte is apunte
    assert pendientes[0].imputacion.base == 10000
    assert pendientes[0].imputacion.importe == 10000

    assert apunte.tratamiento == "REPERCUTIR"


def test_restaurar_gasto_rechaza_imputacion_no_asumida(
    session,
    contrato,
) -> None:
    """Protege las imputaciones ordinarias."""

    apunte = crear_apunte_contable(
        inmueble=contrato.inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 10, 1),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    imputacion = ImputacionContrato(
        apunte=apunte,
        contrato=contrato,
        base=10000,
        iva_importe=0,
        retencion_importe=0,
        importe=10000,
        asumido_por_propietario=False,
    )

    session.add_all([apunte, imputacion])
    session.commit()

    with pytest.raises(
        ReembolsoError,
        match="no ha sido asumido",
    ):
        preparar_restauracion_gasto_asumido(
            imputacion
        )

    assert session.scalars(
        select(ImputacionContrato)
    ).one() is imputacion

    assert imputacion.asumido_por_propietario is False


def test_restaurar_gasto_conserva_imputaciones_de_otros_contratos(
    session,
    inmueble,
) -> None:
    """Restaura únicamente la imputación asumida seleccionada."""

    contrato_antiguo = _contrato(
        inmueble,
        fecha_inicio=date(2026, 1, 1),
        fecha_fin=date(2026, 6, 30),
    )

    contrato_actual = _contrato(
        inmueble,
        fecha_inicio=date(2026, 7, 1),
    )

    # El usuario registra un gasto correspondiente a dos contratos.
    apunte = crear_apunte_contable(
        inmueble=inmueble,
        categorias=_categorias_gastos(),
        fecha=date(2026, 8, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Gasto compartido",
        base=6100,
        periodo_desde=date(2026, 6, 1),
        periodo_hasta=date(2026, 8, 1),
        dia_hasta_incluido=False,
        tratamiento="REPERCUTIR",
    )

    session.add_all([
        contrato_antiguo,
        contrato_actual,
        apunte,
    ])
    session.commit()

    # Asume la parte correspondiente al antiguo inquilino.
    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato_antiguo,
    )

    asumidas = preparar_gastos_asumidos(
        contrato=contrato_antiguo,
        gastos=pendientes,
    )

    session.add_all(asumidas)
    session.commit()

    # Repercute la parte correspondiente al inquilino actual.
    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato_actual,
    )

    preparada = preparar_solicitud_reembolso(
        contrato=contrato_actual,
        gastos=pendientes,
    )

    confirmacion = confirmar_solicitud_reembolso(
        preparada=preparada,
        fecha_envio=date(2026, 8, 16),
    )

    session.add(confirmacion.solicitud)
    session.add_all(confirmacion.imputaciones)
    session.add(confirmacion.movimiento)
    session.commit()

    assert len(
        session.scalars(select(ImputacionContrato)).all()
    ) == 2

    # Decide restaurar la parte anteriormente asumida.
    restaurada = preparar_restauracion_gasto_asumido(
        asumidas[0]
    )

    session.delete(restaurada)
    session.commit()

    # La imputación del inquilino actual permanece intacta.
    imputacion = session.scalars(
        select(ImputacionContrato)
    ).one()

    assert imputacion.contrato is contrato_actual
    assert imputacion.asumido_por_propietario is False
    assert imputacion.base == 3100

    assert session.scalars(
        select(SolicitudReembolso)
    ).one() is confirmacion.solicitud

    assert session.scalars(
        select(MovimientoPrevisto)
    ).one() is confirmacion.movimiento

    # Solamente vuelve a estar pendiente la parte restaurada.
    pendientes = buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato_antiguo,
    )

    assert len(pendientes) == 1
    assert pendientes[0].imputacion.base == 3000

    assert buscar_gastos_repercutibles_pendientes(
        session,
        contrato=contrato_actual,
    ) == []



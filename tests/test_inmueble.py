"""Pruebas del modelo ORM Inmueble."""

import pytest
from datetime import date
from sqlalchemy.exc import IntegrityError

from contab.models import DatosFiscalesInmueble, Inmueble



DATOS_PROPIEDAD = {
    "porcentaje_titular": 10000,
    "tipo_derecho": "PLENA_PROPIEDAD",
    "porcentaje_derecho": 10000,
    "fecha_adquisicion": date(2020, 1, 1),
    "tipo_adquisicion": "ONEROSA",
    "importe_adquisicion": 0,
    "gastos_adquisicion": 0,
}


def test_referencia_no_puede_repetirse(session) -> None:
    """Comprueba que dos inmuebles no pueden compartir la misma referencia."""
    session.add(
        Inmueble(
            referencia="LOCAL-1",
            tipo="L",
            codigo_facturacion="A1",
            descripcion="Local 1",
            direccion="Dirección 1",
            poblacion="Pontevedra",
            provincia="Pontevedra",
            **DATOS_PROPIEDAD,
        )
    )
    session.commit()

    session.add(
        Inmueble(
            referencia="LOCAL-1",
            tipo="L",
            codigo_facturacion="A2",
            descripcion="Local 2",
            direccion="Dirección 2",
            poblacion="Pontevedra",
            provincia="Pontevedra",
            **DATOS_PROPIEDAD,
        )
    )

    with pytest.raises(IntegrityError):
        session.commit()


def test_participacion_no_puede_superar_100_por_ciento(session) -> None:
    """Comprueba que la participación no puede ser superior al 100 %."""
    session.add(
        Inmueble(
            referencia="LOCAL-1",
            tipo="L",
            codigo_facturacion="A1",
            descripcion="Local",
            direccion="Dirección",
            poblacion="Pontevedra",
            provincia="Pontevedra",
            participacion=10001,
            **DATOS_PROPIEDAD,
        )
    )

    with pytest.raises(IntegrityError):
        session.commit()


@pytest.mark.parametrize("tipo", ["P", "L", "G"])
def test_inmueble_acepta_tipos_validos(session, tipo) -> None:
    inmueble = Inmueble(
        referencia=f"REF-{tipo}",
        tipo=tipo,
        codigo_facturacion=f"COD-{tipo}",
        descripcion="Inmueble",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
        **DATOS_PROPIEDAD,
    )

    session.add(inmueble)
    session.commit()

    assert inmueble.tipo == tipo


def test_inmueble_rechaza_tipo_invalido(session) -> None:
    inmueble = Inmueble(
        tipo="X",
        referencia="REF-X",
        codigo_facturacion="COD-X",
        descripcion="Inmueble",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
        **DATOS_PROPIEDAD,
    )

    session.add(inmueble)

    with pytest.raises(IntegrityError):
        session.commit()


def test_crear_inmueble(session) -> None:
    """Comprueba que crear_inmueble guarda el tipo"""
    inmueble = Inmueble(
        referencia="A6",
        tipo="L",
        codigo_facturacion="A6",
        descripcion="Local comercial",
        direccion="Rúa Michelena, 18",
        poblacion="Pontevedra",
        provincia="Pontevedra",
        **DATOS_PROPIEDAD,
    )

    session.add(inmueble)
    session.commit()

    assert inmueble.id is not None
    assert inmueble.participacion == 10000
    assert inmueble.activo is True
    assert inmueble.tipo == "L"
    assert inmueble.ruta_documentos == ""


def test_datos_fiscales_admiten_anio_revision_catastral(
    session,
    inmueble,
) -> None:
    """El año de revisión catastral es opcional."""

    datos = DatosFiscalesInmueble(
        inmueble=inmueble,
        ejercicio=2026,
    )

    session.add(datos)
    session.commit()
    session.refresh(datos)

    assert datos.anio_revision_catastral is None

    datos.anio_revision_catastral = 2021

    session.commit()
    session.refresh(datos)

    assert datos.anio_revision_catastral == 2021


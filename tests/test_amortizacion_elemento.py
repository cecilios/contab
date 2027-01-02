"""Pruebas de los modelos de elementos amortizables."""

from datetime import date

import pytest

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from contab import models


def _crear_elemento(inmueble, **cambios):
    """Prepara un bien mueble amortizable válido."""

    datos = {
        "inmueble_id": inmueble.id,
        "tipo": "BIEN_MUEBLE",
        "concepto": "Frigorífico",
        "fecha_adquisicion": date(2026, 1, 10),
        "fecha_inicio_amortizacion": date(2026, 1, 15),
        "coste": 100000,
        "porcentaje_amortizacion": 1000,
    }

    datos.update(cambios)

    return models.ElementoAmortizable(**datos)


def _crear_apunte(inmueble, concepto, base):
    """Prepara un apunte que documenta una inversión."""

    return models.ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 1, 10),
        naturaleza="GASTO",
        categoria="GAS_OTROS",
        concepto=concepto,
        base=base,
        total=base,
        tratamiento="CONTABILIZAR",
    )


def test_bien_mueble_admite_distintos_porcentajes(
    session,
    inmueble,
):
    elemento = _crear_elemento(
        inmueble,
        concepto="Equipo informático",
        porcentaje_amortizacion=2600,
    )

    session.add(elemento)
    session.commit()
    session.refresh(elemento)

    assert elemento.id is not None
    assert elemento.inmueble_id == inmueble.id
    assert elemento.tipo == "BIEN_MUEBLE"
    assert elemento.coste == 100000
    assert elemento.porcentaje_amortizacion == 2600
    assert elemento.fecha_baja is None
    assert elemento.amortizacion_acumulada_inicial is None
    assert elemento.ejercicio_hasta_amortizacion_inicial is None


def test_mejora_no_necesita_porcentaje_amortizacion(
    session,
    inmueble,
):
    elemento = _crear_elemento(
        inmueble,
        tipo="MEJORA",
        concepto="Reforma del local",
        coste=500000,
        porcentaje_amortizacion=None,
    )

    session.add(elemento)
    session.commit()
    session.refresh(elemento)

    assert elemento.tipo == "MEJORA"
    assert elemento.coste == 500000
    assert elemento.porcentaje_amortizacion is None


def test_bien_historico_parcialmente_amortizado(
    session,
    inmueble,
):
    # Se incorpora un bien adquirido antes de utilizar Contab,
    # sin necesidad de crear sus apuntes contables históricos.
    elemento = _crear_elemento(
        inmueble,
        fecha_adquisicion=date(2021, 3, 10),
        fecha_inicio_amortizacion=date(2021, 3, 15),
        amortizacion_acumulada_inicial=35000,
        ejercicio_hasta_amortizacion_inicial=2025,
    )

    session.add(elemento)
    session.commit()
    session.refresh(elemento)

    assert elemento.coste == 100000
    assert elemento.amortizacion_acumulada_inicial == 35000
    assert elemento.ejercicio_hasta_amortizacion_inicial == 2025

    vinculaciones = session.scalars(
        select(models.ElementoAmortizableApunte)
        .where(
            models.ElementoAmortizableApunte.elemento_id
            == elemento.id
        )
    ).all()

    assert vinculaciones == []


@pytest.mark.parametrize(
    "cambios",
    [
        {"tipo": "DESCONOCIDO"},
        {"coste": 0},
        {"coste": -100},
        {
            "fecha_inicio_amortizacion": date(2026, 1, 1),
        },
        {
            "fecha_baja": date(2026, 1, 12),
        },
        {"porcentaje_amortizacion": None},
        {"porcentaje_amortizacion": 0},
        {"porcentaje_amortizacion": 10001},
        {"tipo": "MEJORA"},
        {
            "amortizacion_acumulada_inicial": 20000,
        },
        {
            "ejercicio_hasta_amortizacion_inicial": 2026,
        },
        {
            "amortizacion_acumulada_inicial": -100,
            "ejercicio_hasta_amortizacion_inicial": 2026,
        },
        {
            "amortizacion_acumulada_inicial": 100001,
            "ejercicio_hasta_amortizacion_inicial": 2026,
        },
        {
            "amortizacion_acumulada_inicial": 20000,
            "ejercicio_hasta_amortizacion_inicial": 0,
        },
        {
            "tipo": "MEJORA",
            "porcentaje_amortizacion": None,
            "amortizacion_acumulada_inicial": 20000,
            "ejercicio_hasta_amortizacion_inicial": 2026,
        },
    ],
)
def test_elemento_rechaza_datos_invalidos(
    session,
    inmueble,
    cambios,
):
    elemento = _crear_elemento(inmueble, **cambios)

    session.add(elemento)

    with pytest.raises(IntegrityError):
        session.commit()


def test_vinculacion_elementos_y_apuntes(
    session,
    inmueble,
):
    # El usuario registra dos elementos y dos apuntes.
    elemento_1 = _crear_elemento(
        inmueble,
        tipo="MEJORA",
        concepto="Reforma del local",
        porcentaje_amortizacion=None,
    )

    elemento_2 = _crear_elemento(
        inmueble,
        concepto="Mobiliario del local",
    )

    apunte_1 = _crear_apunte(
        inmueble,
        "Obras de reforma",
        80000,
    )

    apunte_2 = _crear_apunte(
        inmueble,
        "Materiales y mobiliario",
        120000,
    )

    session.add_all([
        elemento_1,
        elemento_2,
        apunte_1,
        apunte_2,
    ])
    session.flush()

    # Dos apuntes documentan la mejora y uno de ellos
    # documenta también la adquisición del mobiliario.
    parejas = [
        (elemento_1.id, apunte_1.id),
        (elemento_1.id, apunte_2.id),
        (elemento_2.id, apunte_2.id),
    ]

    session.add_all([
        models.ElementoAmortizableApunte(
            elemento_id=elemento_id,
            apunte_id=apunte_id,
        )
        for elemento_id, apunte_id in parejas
    ])

    session.commit()

    vinculaciones = session.scalars(
        select(models.ElementoAmortizableApunte)
    ).all()

    assert {
        (vinculacion.elemento_id, vinculacion.apunte_id)
        for vinculacion in vinculaciones
    } == set(parejas)


def test_vinculacion_rechaza_duplicados(
    session,
    inmueble,
):
    elemento = _crear_elemento(inmueble)

    apunte = _crear_apunte(
        inmueble,
        "Adquisición de frigorífico",
        100000,
    )

    session.add_all([elemento, apunte])
    session.flush()

    session.add_all([
        models.ElementoAmortizableApunte(
            elemento_id=elemento.id,
            apunte_id=apunte.id,
        ),
        models.ElementoAmortizableApunte(
            elemento_id=elemento.id,
            apunte_id=apunte.id,
        ),
    ])

    with pytest.raises(IntegrityError):
        session.commit()


def test_amortizacion_en_distintos_ejercicios(
    session,
    inmueble,
):
    elemento = _crear_elemento(inmueble)

    session.add(elemento)
    session.flush()

    # Se registran las amortizaciones aplicadas en tres
    # ejercicios, incluyendo uno sin amortización.
    session.add_all([
        models.AmortizacionElemento(
            elemento_id=elemento.id,
            ejercicio=2026,
            importe=10000,
        ),
        models.AmortizacionElemento(
            elemento_id=elemento.id,
            ejercicio=2027,
            importe=5000,
        ),
        models.AmortizacionElemento(
            elemento_id=elemento.id,
            ejercicio=2028,
            importe=0,
        ),
    ])

    session.commit()

    amortizaciones = session.scalars(
        select(models.AmortizacionElemento)
        .where(
            models.AmortizacionElemento.elemento_id
            == elemento.id
        )
        .order_by(models.AmortizacionElemento.ejercicio)
    ).all()

    assert [
        (amortizacion.ejercicio, amortizacion.importe)
        for amortizacion in amortizaciones
    ] == [
        (2026, 10000),
        (2027, 5000),
        (2028, 0),
    ]


def test_amortizacion_rechaza_ejercicio_duplicado(
    session,
    inmueble,
):
    elemento = _crear_elemento(inmueble)

    session.add(elemento)
    session.flush()

    session.add_all([
        models.AmortizacionElemento(
            elemento_id=elemento.id,
            ejercicio=2026,
            importe=10000,
        ),
        models.AmortizacionElemento(
            elemento_id=elemento.id,
            ejercicio=2026,
            importe=5000,
        ),
    ])

    with pytest.raises(IntegrityError):
        session.commit()


@pytest.mark.parametrize(
    "ejercicio,importe",
    [
        (2026, -100),
        (0, 10000),
        (10000, 10000),
    ],
)
def test_amortizacion_rechaza_datos_invalidos(
    session,
    inmueble,
    ejercicio,
    importe,
):
    elemento = _crear_elemento(inmueble)

    session.add(elemento)
    session.flush()

    session.add(
        models.AmortizacionElemento(
            elemento_id=elemento.id,
            ejercicio=ejercicio,
            importe=importe,
        )
    )

    with pytest.raises(IntegrityError):
        session.commit()

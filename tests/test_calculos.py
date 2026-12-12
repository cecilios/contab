
"""Pruebas de las funciones comunes de cálculo."""

from decimal import Decimal

import pytest

from contab.calculos import (
    convertir_importe,
    tipo_cambio_inverso,
)


@pytest.mark.parametrize(
    ("importe", "tipo_cambio", "esperado"),
    [
        (10000, Decimal("0.964"), 9640),
        (123456, Decimal("0.964"), 119012),
        (65000, Decimal("0.964"), 62660),
        (25000, Decimal("0.964"), 24100),
        (10000, Decimal("1.025"), 10250),
        (123456, Decimal("1"), 123456),
        (10000, Decimal("0.964123"), 9641),
        (10000, Decimal("0.0001"), 1),
    ],
)
def test_convertir_importe(
    importe: int,
    tipo_cambio: Decimal,
    esperado: int,
) -> None:
    resultado = convertir_importe(
        importe,
        tipo_cambio,
    )

    assert isinstance(resultado, int)
    assert resultado == esperado


@pytest.mark.parametrize(
    ("importe", "tipo_cambio", "esperado"),
    [
        (-10000, Decimal("0.964"), -9640),
        (-123456, Decimal("0.964"), -119012),
        (-25000, Decimal("0.964"), -24100),
        (-2000, Decimal("0.964"), -1928),
        (-123456, Decimal("1"), -123456),
    ],
)
def test_convertir_importe_negativo(
    importe: int,
    tipo_cambio: Decimal,
    esperado: int,
) -> None:
    assert convertir_importe(
        importe,
        tipo_cambio,
    ) == esperado


@pytest.mark.parametrize(
    "tipo_cambio",
    [
        Decimal("0.964"),
        Decimal("1"),
        Decimal("1.025"),
    ],
)
def test_convertir_importe_cero(
    tipo_cambio: Decimal,
) -> None:
    assert convertir_importe(
        0,
        tipo_cambio,
    ) == 0


@pytest.mark.parametrize(
    ("importe", "tipo_cambio", "esperado"),
    [
        (1000, Decimal("1.0004"), 1000),
        (1000, Decimal("1.0005"), 1001),
        (1000, Decimal("1.0006"), 1001),
        (-1000, Decimal("1.0004"), -1000),
        (-1000, Decimal("1.0005"), -1001),
        (-1000, Decimal("1.0006"), -1001),
        (1, Decimal("0.4999"), 0),
        (1, Decimal("0.5"), 1),
        (-1, Decimal("0.4999"), 0),
        (-1, Decimal("0.5"), -1),
    ],
)
def test_convertir_importe_redondea_mitad_hacia_arriba(
    importe: int,
    tipo_cambio: Decimal,
    esperado: int,
) -> None:
    assert convertir_importe(
        importe,
        tipo_cambio,
    ) == esperado


def test_convertir_importe_total_independiente() -> None:
    tipo_cambio = Decimal("0.964")

    importes = [
        1010,
        1010,
        1010,
    ]

    # Se convierten individualmente las líneas.
    importes_convertidos = [
        convertir_importe(importe, tipo_cambio)
        for importe in importes
    ]

    assert importes_convertidos == [
        974,
        974,
        974,
    ]

    # Se convierte el total original en euros.
    total_eur = sum(importes)

    total_chf = convertir_importe(
        total_eur,
        tipo_cambio,
    )

    assert total_eur == 3030
    assert total_chf == 2921

    # La suma de las líneas redondeadas puede diferir
    # de la conversión directa del total.
    assert sum(importes_convertidos) == 2922
    assert sum(importes_convertidos) - total_chf == 1


@pytest.mark.parametrize(
    ("tipo_cambio", "esperado"),
    [
        (Decimal("0.964"), Decimal("1.0373")),
        (Decimal("1"), Decimal("1.0000")),
        (Decimal("2"), Decimal("0.5000")),
        (Decimal("0.5"), Decimal("2.0000")),
        (Decimal("0.8"), Decimal("1.2500")),
        (Decimal("3"), Decimal("0.3333")),
        (Decimal("6"), Decimal("0.1667")),
        (Decimal("32"), Decimal("0.0313")),
    ],
)
def test_tipo_cambio_inverso(
    tipo_cambio: Decimal,
    esperado: Decimal,
) -> None:
    resultado = tipo_cambio_inverso(
        tipo_cambio,
    )

    assert isinstance(resultado, Decimal)
    assert resultado == esperado

    # El resultado conserva exactamente cuatro decimales.
    assert resultado.as_tuple().exponent == -4

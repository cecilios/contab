import pytest

from datetime import date
from decimal import Decimal

from contab.formato import (
    fecha_a_texto_largo,
    importe_a_texto,
    importe_a_texto_entrada,
    periodo_a_texto,
    periodo_a_texto_largo,
    porcentaje_a_texto_entrada,
    texto_a_importe,
    texto_a_periodo,
    texto_a_porcentaje,
    texto_a_tipo_cambio,
)


def test_importe_a_texto_entrada() -> None:
    assert importe_a_texto_entrada(125677) == "1256,77"
    assert importe_a_texto_entrada(100000) == "1000,00"
    assert importe_a_texto_entrada(35) == "0,35"
    assert importe_a_texto_entrada(-1225) == "-12,25"


def test_importe_a_texto() -> None:
    # Importes positivos.
    assert importe_a_texto(102500) == "1.025,00"
    assert importe_a_texto(35) == "0,35"

    # Importes negativos sin céntimos.
    assert importe_a_texto(-102500) == "-1.025,00"

    # Importes negativos con céntimos.
    assert importe_a_texto(-3025) == "-30,25"
    assert importe_a_texto(-50) == "-0,50"
    assert importe_a_texto(-123456) == "-1.234,56"


def test_texto_a_importe() -> None:
    assert texto_a_importe("1025,00") == 102500
    assert texto_a_importe("35,50") == 3550
    assert texto_a_importe("-12,25") == -1225


def test_texto_a_porcentaje() -> None:
    assert texto_a_porcentaje("2,5") == 250
    assert texto_a_porcentaje("2,50") == 250
    assert texto_a_porcentaje("-1,25") == -125


def test_texto_a_importe_rechaza_texto_invalido() -> None:
    with pytest.raises(ValueError):
        texto_a_importe("treinta")


def test_texto_a_porcentaje_rechaza_texto_invalido() -> None:
    with pytest.raises(ValueError):
        texto_a_porcentaje("dos y medio")

def test_periodo_a_texto() -> None:
    assert periodo_a_texto(date(2026, 11, 1)) == "11/2026"


def test_texto_a_periodo() -> None:
    assert texto_a_periodo("11/2026") == date(2026, 11, 1)


def test_texto_a_periodo_rechaza_formato_invalido() -> None:
    with pytest.raises(ValueError):
        texto_a_periodo("11-2026")


def test_porcentaje_a_texto_entrada() -> None:
    assert porcentaje_a_texto_entrada(2100) == "21"
    assert porcentaje_a_texto_entrada(1050) == "10,50"
    assert porcentaje_a_texto_entrada(25) == "0,25"
    assert porcentaje_a_texto_entrada(-125) == "-1,25"


def test_fecha_a_texto_largo() -> None:
    """Formatea una fecha larga en español."""

    assert fecha_a_texto_largo(
        date(2026, 9, 1)
    ) == "1 de septiembre de 2026"


def test_periodo_a_texto_largo() -> None:
    """Formatea un período mensual en español."""

    assert periodo_a_texto_largo(
        date(2026, 10, 1)
    ) == "Octubre de 2026"


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("0,964", Decimal("0.964")),
        ("1,025", Decimal("1.025")),
        ("0,964123", Decimal("0.964123")),
        ("0,964123456789", Decimal("0.964123456789")),
        ("1", Decimal("1")),
        ("2", Decimal("2")),
        ("0,0001", Decimal("0.0001")),
        ("1,0000", Decimal("1.0000")),
        (" 0,964 ", Decimal("0.964")),
    ],
)
def test_texto_a_tipo_cambio(
    texto: str,
    esperado: Decimal,
) -> None:
    resultado = texto_a_tipo_cambio(texto)

    assert isinstance(resultado, Decimal)
    assert resultado == esperado


@pytest.mark.parametrize(
    "texto",
    [
        "",
        " ",
        "abc",
        "0",
        "0,0",
        "0,0000",
        "-1",
        "-0,964",
        "+0,964",
        "0.964",
        "1.025,50",
        "0,96,4",
        ",964",
        "1,",
        "0 964",
        "1e-3",
        "1E3",
        "NaN",
        "Infinity",
        "-Infinity",
    ],
)
def test_texto_a_tipo_cambio_rechaza_valor_invalido(
    texto: str,
) -> None:
    with pytest.raises(ValueError):
        texto_a_tipo_cambio(texto)


"""Proporciona funciones comunes para cálculos monetarios y porcentuales."""

from decimal import Decimal, ROUND_HALF_UP, localcontext


def redondear_division(numerador: int, denominador: int) -> int:
    """Redondea una división al entero más próximo, con mitad hacia arriba."""
    return (numerador + denominador // 2) // denominador


def convertir_importe(
    importe: int,
    tipo_cambio: Decimal,
) -> int:
    """Convierte un importe en céntimos a otra moneda.

    El tipo de cambio debe ser finito y estrictamente positivo.
    El resultado se redondea al céntimo más próximo,
    alejándose de cero en los casos de empate.
    """

    with localcontext() as contexto:
        contexto.prec = max(
            contexto.prec,
            len(Decimal(importe).as_tuple().digits)
            + len(tipo_cambio.as_tuple().digits),
        )

        convertido = Decimal(importe) * tipo_cambio

        return int(
            convertido.to_integral_value(
                rounding=ROUND_HALF_UP,
            )
        )


def tipo_cambio_inverso(
    tipo_cambio: Decimal,
) -> Decimal:
    """Calcula el tipo de cambio inverso con cuatro decimales.

    El tipo de cambio debe ser finito y estrictamente positivo.
    """

    numerador, denominador = tipo_cambio.as_integer_ratio()

    # Calcular el inverso en diezmilésimas y redondearlo
    # mediante una división exacta de enteros.
    inverso = redondear_division(
        denominador * 10000,
        numerador,
    )

    with localcontext() as contexto:
        contexto.prec = max(
            contexto.prec,
            len(Decimal(inverso).as_tuple().digits),
        )

        return Decimal(inverso).scaleb(-4)

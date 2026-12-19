"""Funciones comunes para cálculos fiscales."""

from contab.calculos import redondear_division


def porcentaje_imputacion_irpf(
    anio: int,
    revision: int | None,
) -> int:
    """Determina el porcentaje de imputación inmobiliaria del IRPF.

    Devuelve el porcentaje en centésimas de punto porcentual.
    """

    if not 2015 <= anio <= 2026:
        raise ValueError(
            f"No está implementado el cálculo de la "
            f"renta imputada para el ejercicio {anio}."
        )

    if revision is None:
        raise ValueError(
            "Falta el año de revisión catastral."
        )

    if not 1 <= revision <= anio:
        raise ValueError(
            "El año de revisión catastral no es válido "
            "para el ejercicio consultado."
        )

    # Régimen especial para los ejercicios 2023-2026.
    if 2023 <= anio <= 2026:
        limite = 2012
    else:
        limite = anio - 10

    return 110 if revision >= limite else 200


def calcular_renta_imputada(
    *,
    valor_catastral: int,
    dias_ponderados: int,
    dias_anio: int,
    porcentaje_imputacion: int,
    porcentaje_titular: int,
) -> int:
    """Calcula la renta inmobiliaria imputada en céntimos.

    Los días ponderados se expresan en diezmilésimas
    de día y los porcentajes en centésimas de punto
    porcentual.

    El redondeo monetario se realiza al final.
    """

    return redondear_division(
        valor_catastral
        * dias_ponderados
        * porcentaje_imputacion
        * porcentaje_titular,
        dias_anio * 10000**3,
    )


def importe_correspondiente_titular(
    importe: int,
    porcentaje_titular: int,
) -> int:
    """Calcula el importe atribuible al titular de un derecho.

    Redondea al céntimo más próximo, alejándose de cero
    en los casos de empate.
    """

    resultado = redondear_division(
        abs(importe) * porcentaje_titular,
        10000,
    )

    return -resultado if importe < 0 else resultado


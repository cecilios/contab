"""Funciones comunes para determinar períodos de titularidad y alquiler."""

from datetime import date, timedelta

from contab.models import Contrato, Inmueble


def periodo_titularidad(
    inmueble: Inmueble,
    desde: date,
    hasta: date,
) -> tuple[date, date] | None:
    """Limita un período a los días de titularidad del inmueble.

    Recibe el inmueble independiente o el inmueble padre
    en el caso de inmuebles subdivididos.

    Se incluye el día de adquisición y se excluye
    el día de transmisión.
    """

    desde = max(
        desde,
        inmueble.fecha_adquisicion,
    )

    if inmueble.fecha_transmision is not None:
        if inmueble.fecha_transmision <= desde:
            return None

        hasta = min(
            hasta,
            inmueble.fecha_transmision - timedelta(days=1),
        )

    if desde > hasta:
        return None

    return desde, hasta


def intervalos_contratos(
    inmueble: Inmueble,
    desde: date,
    hasta: date,
) -> list[tuple[Contrato, date, date]]:
    """Obtiene los intervalos de vigencia de los contratos.

    Ambos extremos del intervalo son inclusivos.
    Se conserva el orden original de los contratos.
    """

    intervalos = []

    for contrato in inmueble.contratos:
        inicio = max(
            desde,
            contrato.fecha_inicio,
        )

        fin = min(
            hasta,
            contrato.fecha_fin or hasta,
        )

        if inicio <= fin:
            intervalos.append(
                (contrato, inicio, fin)
            )

    return intervalos

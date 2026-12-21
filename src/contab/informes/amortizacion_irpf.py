"""Prepara la amortización del informe anual de IRPF."""

from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING

from contab.calculos import (
    redondear_division,
    repartir_importe_por_pesos,
)
from contab.fiscalidad import (
    importe_correspondiente_titular,
)
from contab.models import DatosFiscalesInmueble, Inmueble

if TYPE_CHECKING:
    from contab.informes.irpf import DetallePeriodoIRPF


@dataclass(frozen=True)
class AmortizacionIRPF:
    """Resultado del cálculo de la amortización del ejercicio.

    Los importes se expresan en céntimos y los porcentajes
    en centésimas de punto porcentual.

    Los importes completos corresponden al 100 % del
    inmueble o derecho de usufructo.
    """

    porcentaje: int
    importes: list[int] | None = None
    importes_titular: list[int] | None = None
    base_amortizable: int | None = None
    limite_acumulado: int | None = None
    porcentaje_construccion: int | None = None
    amortizacion_anual: int | None = None
    amortizacion_por_dias: int | None = None
    limite_pendiente: int | None = None
    limite_ingresos: int | None = None
    motivo: str | None = None

    @property
    def total(self) -> int | None:
        """Devuelve la amortización completa del ejercicio."""

        if self.importes is None:
            return None

        return sum(self.importes)

    @property
    def total_titular(self) -> int | None:
        """Devuelve la amortización correspondiente al titular."""

        if self.importes_titular is None:
            return None

        return sum(self.importes_titular)


def _porcentaje_amortizacion() -> int:
    """Determina el porcentaje de amortización aplicable."""

    return 300


def _determinar_base(
    inmueble: Inmueble,
    datos_fiscales: DatosFiscalesInmueble | None,
) -> tuple[int, int, int | None]:
    """Determina la base y el límite acumulado de amortización.

    Devuelve:
    - base amortizable anual;
    - límite de amortización acumulada;
    - porcentaje correspondiente a la construcción,
      cuando resulte aplicable.

    Todos los valores corresponden al inmueble o
    derecho completo, sin aplicar la titularidad.
    """

    importe = inmueble.importe_adquisicion
    gastos = inmueble.gastos_adquisicion

    if importe is None or importe <= 0:
        raise ValueError(
            "Falta el importe de adquisición."
        )

    if gastos is None or gastos < 0:
        raise ValueError(
            "Faltan los gastos de adquisición "
            "o su importe no es válido."
        )

    coste_adquisicion = importe + gastos

    # En el usufructo se amortiza el propio derecho,
    # sin utilizar los valores catastrales.
    if inmueble.tipo_derecho == "USUFRUCTO":
        return (
            coste_adquisicion,
            coste_adquisicion,
            None,
        )

    if inmueble.tipo_derecho != "PLENA_PROPIEDAD":
        raise ValueError(
            "Falta un tipo de derecho válido."
        )

    # En plena propiedad se necesita conocer
    # la proporción entre suelo y construcción.
    if datos_fiscales is None:
        raise ValueError(
            "Faltan los datos fiscales del ejercicio."
        )

    valor_catastral = datos_fiscales.valor_catastral
    valor_suelo = datos_fiscales.valor_suelo
    valor_construccion = datos_fiscales.valor_construccion

    if valor_catastral is None or valor_catastral <= 0:
        raise ValueError(
            "Falta un valor catastral positivo."
        )

    if (
        valor_suelo is None
        or valor_construccion is None
        or valor_suelo < 0
        or valor_construccion <= 0
        or (
            valor_suelo + valor_construccion
            != valor_catastral
        )
    ):
        raise ValueError(
            "Los valores catastrales del suelo "
            "y de la construcción no son coherentes."
        )

    porcentaje_construccion = redondear_division(
        valor_construccion * 10000,
        valor_catastral,
    )

    # Utilizar la proporción catastral original,
    # sin redondear previamente el porcentaje.
    coste_construccion = redondear_division(
        coste_adquisicion * valor_construccion,
        valor_catastral,
    )

    base_amortizable = max(
        coste_construccion,
        valor_construccion,
    )

    return (
        base_amortizable,
        coste_construccion,
        porcentaje_construccion,
    )


def _repartir_titularidad(
    importes: list[int],
    porcentaje_titular: int,
) -> list[int]:
    """Determina los importes correspondientes al titular.

    Aplica la titularidad sobre los importes acumulados
    para conservar la coherencia de los redondeos.
    """

    resultado = []
    acumulado = 0
    titular_anterior = 0

    for importe in importes:
        acumulado += importe

        titular_acumulado = (
            importe_correspondiente_titular(
                acumulado,
                porcentaje_titular,
            )
        )

        resultado.append(
            titular_acumulado - titular_anterior
        )

        titular_anterior = titular_acumulado

    return resultado


def preparar_amortizacion_irpf(
    *,
    inmueble: Inmueble,
    anio: int,
    datos_fiscales: DatosFiscalesInmueble | None,
    amortizacion_anterior_registrada: int | None,
    detalle: list["DetallePeriodoIRPF"],
) -> AmortizacionIRPF:
    """Calcula la amortización y la distribuye entre contratos."""

    porcentaje = _porcentaje_amortizacion()

    arrendados = [
        d for d in detalle
        if not d.periodo.desalquilado
    ]

    # Sin períodos arrendados no existe amortización
    # deducible por arrendamiento en el ejercicio.
    if not arrendados:
        return AmortizacionIRPF(
            porcentaje=porcentaje,
            importes=[],
            importes_titular=[],
        )

    if inmueble.tipo == "T":
        participaciones = sum(
            local.participacion
            for local in inmueble.locales
        )

        if participaciones != 10000:
            return AmortizacionIRPF(
                porcentaje=porcentaje,
                motivo=(
                    "Las participaciones de los locales "
                    "no suman el 100 %."
                ),
            )

    # Determinar la base y el límite acumulado.
    try:
        (
            base,
            limite_acumulado,
            porcentaje_construccion,
        ) = _determinar_base(
            inmueble,
            datos_fiscales,
        )

    except ValueError as exc:
        return AmortizacionIRPF(
            porcentaje=porcentaje,
            motivo=str(exc),
        )

    dias_anio = (
        date(anio, 12, 31) - date(anio, 1, 1)
    ).days + 1

    # La participación representa el reparto espacial
    # y los días representan el reparto temporal.
    pesos = [
        d.periodo.dias
        * (
            d.periodo.unidad.participacion
            if inmueble.tipo == "T"
            else 10000
        )
        for d in arrendados
    ]

    amortizacion_anual = redondear_division(
        base * porcentaje,
        10000,
    )

    # Prorratear por los días arrendados ponderados
    # sin utilizar el importe anual ya redondeado.
    amortizacion_por_dias = redondear_division(
        base * porcentaje * sum(pesos),
        dias_anio * 10000**2,
    )

    # Aplicar el límite acumulado utilizando los importes
    # registrados del inmueble o derecho completo.
    limite_pendiente = max(
        0,
        limite_acumulado
        - (amortizacion_anterior_registrada or 0),
    )

    amortizacion = min(
        amortizacion_por_dias,
        limite_pendiente,
    )

    # En el usufructo existe además el límite de
    # los ingresos íntegros derivados del derecho.
    limite_ingresos = None

    if inmueble.tipo_derecho == "USUFRUCTO":
        limite_ingresos = max(
            0,
            sum(
                d.ingresos
                for d in arrendados
            ),
        )

        amortizacion = min(
            amortizacion,
            limite_ingresos,
        )

    # Distribuir la amortización completa
    # entre todos los contratos.
    importes = repartir_importe_por_pesos(
        amortizacion,
        pesos,
    )

    # Aplicar la titularidad después de comprobar
    # todos los límites sobre el inmueble completo.
    importes_titular = _repartir_titularidad(
        importes,
        inmueble.porcentaje_titular,
    )

    return AmortizacionIRPF(
        porcentaje=porcentaje,
        importes=importes,
        importes_titular=importes_titular,
        base_amortizable=base,
        limite_acumulado=limite_acumulado,
        porcentaje_construccion=porcentaje_construccion,
        amortizacion_anual=amortizacion_anual,
        amortizacion_por_dias=amortizacion_por_dias,
        limite_pendiente=limite_pendiente,
        limite_ingresos=limite_ingresos,
    )

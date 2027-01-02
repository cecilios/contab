"""Pruebas del modelo ORM ApunteContable."""

import pytest

from datetime import date
from sqlalchemy.exc import IntegrityError

from contab.models import ApunteContable



def _crear_apunte(inmueble, **cambios):
    """Prepara un apunte válido para las pruebas."""

    datos = {
        "inmueble": inmueble,
        "fecha": date(2026, 3, 15),
        "naturaleza": "GASTO",
        "categoria": "GAS_SUMINISTROS",
        "concepto": "Consumo de electricidad",
        "base": 10000,
        "iva_importe": 2100,
        "retencion_importe": 0,
        "total": 12100,
        "tratamiento": "CONTABILIZAR",
    }

    datos.update(cambios)

    return ApunteContable(**datos)




def test_clasificacion_fiscal_irpf_es_opcional(
    session,
    inmueble,
):
    apunte = _crear_apunte(inmueble)

    session.add(apunte)
    session.commit()
    session.refresh(apunte)

    assert apunte.clasificacion_fiscal_irpf is None


def test_apunte_conserva_clasificacion_fiscal_irpf(
    session,
    inmueble,
):
    apunte = _crear_apunte(
        inmueble,
        clasificacion_fiscal_irpf="BIENES_MUEBLES",
    )

    session.add(apunte)
    session.commit()
    session.refresh(apunte)

    assert (
        apunte.clasificacion_fiscal_irpf
        == "BIENES_MUEBLES"
    )
    assert apunte.categoria == "GAS_SUMINISTROS"


@pytest.mark.parametrize(
    "tratamiento,criterio,con_periodo",
    [
        ("REPERCUTIR", "PERIODO", True),
        ("REPERCUTIR", "FECHA", False),
        ("REPERCUTIR", "FECHA", True),
        ("CONTABILIZAR", None, False),
        ("CONTABILIZAR", None, True),
        ("FACTURAR", None, False),
        ("FACTURAR", None, True),
    ],
)
def test_apunte_admite_criterio_reparto_valido(
    session,
    inmueble,
    tratamiento,
    criterio,
    con_periodo,
):
    apunte = _crear_apunte(
        inmueble,
        tratamiento=tratamiento,
        criterio_reparto=criterio,
        periodo_desde=(
            date(2026, 3, 1)
            if con_periodo else None
        ),
        periodo_hasta=(
            date(2026, 3, 31)
            if con_periodo else None
        ),
        dia_hasta_incluido=(
            True if con_periodo else None
        ),
    )

    session.add(apunte)
    session.commit()
    session.refresh(apunte)

    assert apunte.criterio_reparto == criterio


@pytest.mark.parametrize(
    "tratamiento,criterio,con_periodo",
    [
        ("REPERCUTIR", None, False),
        ("REPERCUTIR", None, True),
        ("REPERCUTIR", "PERIODO", False),
        ("REPERCUTIR", "DESCONOCIDO", True),
        ("CONTABILIZAR", "FECHA", False),
        ("CONTABILIZAR", "PERIODO", True),
        ("FACTURAR", "FECHA", False),
        ("FACTURAR", "PERIODO", True),
    ],
)
def test_apunte_rechaza_criterio_reparto_invalido(
    session,
    inmueble,
    tratamiento,
    criterio,
    con_periodo,
):
    apunte = _crear_apunte(
        inmueble,
        tratamiento=tratamiento,
        criterio_reparto=criterio,
        periodo_desde=(
            date(2026, 3, 1)
            if con_periodo else None
        ),
        periodo_hasta=(
            date(2026, 3, 31)
            if con_periodo else None
        ),
        dia_hasta_incluido=(
            True if con_periodo else None
        ),
    )

    session.add(apunte)

    with pytest.raises(IntegrityError):
        session.commit()

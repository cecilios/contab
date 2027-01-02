
"""Pruebas del informe de detalle de ingresos y gastos."""

import pytest

from datetime import date
from dataclasses import dataclass
from conftest import crear_inmueble_prueba

from contab.config import (
    CategoriaContable,
    SubcategoriaContable,
)
from contab.informes.detalle_ingresos_gastos import (
    preparar_apuntes_detalle_ingresos_gastos,
    preparar_detalle_ingresos_gastos,
)
from contab.models import (
    ApunteContable,
    Contrato,
    DistribucionApunte,
    ImputacionContrato,
)



def _crear_plan_contable_detalle() -> dict[str, CategoriaContable]:
    """Construye un plan contable para las pruebas de agrupación."""

    return {
        "GAS_TRIBUTOS": CategoriaContable(
            codigo="GAS_TRIBUTOS",
            codigo_contable="07",
            naturaleza="GASTO",
            nombre="Tributos y tasas",
            activa=True,
            subcategorias=(
                SubcategoriaContable(
                    codigo="TRU",
                    codigo_contable="02",
                    nombre="Tasa de residuos",
                ),
                SubcategoriaContable(
                    codigo="IBI",
                    codigo_contable="01",
                    nombre="Impuesto sobre Bienes Inmuebles",
                ),
                SubcategoriaContable(
                    codigo="OTROS",
                    codigo_contable="99",
                    nombre="Otros tributos",
                ),
            ),
        ),
        "ING_OTRAS_RENTAS": CategoriaContable(
            codigo="ING_OTRAS_RENTAS",
            codigo_contable="01",
            naturaleza="INGRESO",
            nombre="Otras rentas del inmueble",
            activa=True,
            subcategorias=(
                SubcategoriaContable(
                    codigo="ANTENA_TELEFONIA",
                    codigo_contable="01",
                    nombre="Alquiler de espacio para antena",
                ),
            ),
        ),
        "GAS_SEGUROS": CategoriaContable(
            codigo="GAS_SEGUROS",
            codigo_contable="06",
            naturaleza="GASTO",
            nombre="Seguros",
            activa=True,
            subcategorias=(),
        ),
        "GAS_COMUNIDAD": CategoriaContable(
            codigo="GAS_COMUNIDAD",
            codigo_contable="02",
            naturaleza="GASTO",
            nombre="Comunidad",
            activa=True,
            subcategorias=(),
        ),
        "ING_ALQUILERES": CategoriaContable(
            codigo="ING_ALQUILERES",
            codigo_contable="00",
            naturaleza="INGRESO",
            nombre="Alquileres",
            activa=True,
            subcategorias=(),
        ),
        "GAS_ANTIGUA": CategoriaContable(
            codigo="GAS_ANTIGUA",
            codigo_contable="98",
            naturaleza="GASTO",
            nombre="Categoría antigua",
            activa=False,
            subcategorias=(
                SubcategoriaContable(
                    codigo="ANTIGUA",
                    codigo_contable="01",
                    nombre="Subcategoría antigua",
                    activa=False,
                ),
            ),
        ),
    }


def _crear_apunte_detalle(
    inmueble,
    *,
    fecha: date,
    naturaleza: str,
    categoria: str,
    concepto: str,
    importe: int,
    subcategoria: str | None = None,
) -> ApunteContable:
    """Construye un apunte ordinario para probar la agrupación."""

    return ApunteContable(
        inmueble=inmueble,
        fecha=fecha,
        naturaleza=naturaleza,
        categoria=categoria,
        subcategoria=subcategoria,
        concepto=concepto,
        base=abs(importe),
        iva_importe=0,
        retencion_importe=0,
        total=abs(importe),
        tratamiento="CONTABILIZAR",
        importe_negativo=importe < 0,
    )



def test_detalle_selecciona_inmueble_y_ejercicio(
    session,
    inmueble,
) -> None:

    # El usuario dispone de otro inmueble.
    otro_inmueble = crear_inmueble_prueba(
        referencia="PISO-2",
        tipo="P",
        codigo_facturacion="P2",
        descripcion="Otro piso",
        direccion="Otra dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    # Registra un ingreso del ejercicio seleccionado.
    ingreso = ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 1, 1),
        naturaleza="INGRESO",
        categoria="ING_ALQUILERES",
        concepto="Alquiler enero",
        base=65000,
        iva_importe=0,
        retencion_importe=0,
        total=65000,
        tratamiento="CONTABILIZAR",
    )

    # Registra un gasto del último día del ejercicio.
    gasto = ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 12, 31),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad diciembre",
        base=12000,
        iva_importe=0,
        retencion_importe=0,
        total=12000,
        tratamiento="CONTABILIZAR",
    )

    # Existen apuntes de ejercicios anteriores y posteriores.
    antiguo = ApunteContable(
        inmueble=inmueble,
        fecha=date(2025, 12, 31),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad ejercicio anterior",
        base=10000,
        iva_importe=0,
        retencion_importe=0,
        total=10000,
        tratamiento="CONTABILIZAR",
    )

    futuro = ApunteContable(
        inmueble=inmueble,
        fecha=date(2027, 1, 1),
        naturaleza="INGRESO",
        categoria="ING_ALQUILERES",
        concepto="Alquiler ejercicio siguiente",
        base=65000,
        iva_importe=0,
        retencion_importe=0,
        total=65000,
        tratamiento="CONTABILIZAR",
    )

    # Existe un ingreso de otro inmueble durante 2026.
    ajeno = ApunteContable(
        inmueble=otro_inmueble,
        fecha=date(2026, 2, 1),
        naturaleza="INGRESO",
        categoria="ING_ALQUILERES",
        concepto="Alquiler otro inmueble",
        base=50000,
        iva_importe=0,
        retencion_importe=0,
        total=50000,
        tratamiento="CONTABILIZAR",
    )

    apuntes = [
        ingreso,
        gasto,
        antiguo,
        futuro,
        ajeno,
    ]

    session.add_all([
        otro_inmueble,
        *apuntes,
    ])
    session.commit()

    # El usuario consulta el informe de 2026 de su inmueble.
    filas = preparar_apuntes_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=apuntes,
        anio=2026,
    )

    assert [
        fila["apunte_id"]
        for fila in filas
    ] == [
        ingreso.id,
        gasto.id,
    ]

    assert [
        fila["importe"]
        for fila in filas
    ] == [
        65000,
        12000,
    ]


def test_detalle_conserva_datos_y_ordena_apuntes(
    session,
    inmueble,
) -> None:

    # El usuario registra un ingreso con IVA y retención.
    ingreso = ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 1, 5),
        naturaleza="INGRESO",
        categoria="ING_ALQUILERES",
        concepto="Alquiler enero",
        base=100000,
        iva_importe=21000,
        retencion_importe=19000,
        total=102000,
        tratamiento="CONTABILIZAR",
    )

    # Registra un gasto con categoría y subcategoría.
    ibi = ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 4, 10),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="IBI",
        concepto="IBI del ejercicio",
        base=25000,
        iva_importe=0,
        retencion_importe=0,
        total=25000,
        tratamiento="CONTABILIZAR",
    )

    # Registra otro gasto en la misma fecha.
    reparacion = ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 4, 10),
        naturaleza="GASTO",
        categoria="GAS_SERVICIOS_SUMINISTROS",
        subcategoria="REPARACIONES_MANTENIMIENTO",
        concepto="Reparación de caldera",
        base=10000,
        iva_importe=2100,
        retencion_importe=0,
        total=12100,
        tratamiento="CONTABILIZAR",
    )

    session.add_all([
        ingreso,
        ibi,
        reparacion,
    ])
    session.commit()

    # Se prepara el informe a partir de apuntes desordenados.
    filas = preparar_apuntes_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=[
            reparacion,
            ibi,
            ingreso,
        ],
        anio=2026,
    )

    assert filas == [
        {
            "apunte_id": ingreso.id,
            "fecha": date(2026, 1, 5),
            "concepto": "Alquiler enero",
            "naturaleza": "INGRESO",
            "categoria": "ING_ALQUILERES",
            "subcategoria": None,
            "importe": 100000,
        },
        {
            "apunte_id": ibi.id,
            "fecha": date(2026, 4, 10),
            "concepto": "IBI del ejercicio",
            "naturaleza": "GASTO",
            "categoria": "GAS_TRIBUTOS",
            "subcategoria": "IBI",
            "importe": 25000,
        },
        {
            "apunte_id": reparacion.id,
            "fecha": date(2026, 4, 10),
            "concepto": "Reparación de caldera",
            "naturaleza": "GASTO",
            "categoria": "GAS_SERVICIOS_SUMINISTROS",
            "subcategoria": "REPARACIONES_MANTENIMIENTO",
            "importe": 10000,
        },
    ]


def test_detalle_tratamientos_y_negativos(
    session,
    inmueble,
    contrato,
) -> None:

    # El usuario registra un gasto íntegramente suyo.
    gasto = ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 2, 1),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad febrero",
        base=10000,
        iva_importe=0,
        retencion_importe=0,
        total=10000,
        tratamiento="CONTABILIZAR",
    )

    # Registra un gasto que facturará al inquilino.
    facturable = ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 2, 2),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Gasto facturable",
        base=15000,
        iva_importe=0,
        retencion_importe=0,
        total=15000,
        tratamiento="FACTURAR",
    )

    # Registra un gasto parcialmente repercutido.
    repercutido = ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 2, 3),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Gasto parcialmente repercutido",
        base=20000,
        iva_importe=0,
        retencion_importe=0,
        total=20000,
        tratamiento="REPERCUTIR",
        criterio_reparto="FECHA",
    )

    imputacion = ImputacionContrato(
        apunte=repercutido,
        contrato=contrato,
        base=12000,
        iva_importe=0,
        retencion_importe=0,
        importe=12000,
    )

    # Recibe una devolución de un gasto anterior.
    abono_gasto = ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 2, 4),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Devolución comunidad",
        base=3000,
        iva_importe=0,
        retencion_importe=0,
        total=3000,
        tratamiento="CONTABILIZAR",
        importe_negativo=True,
    )

    # Recibe un abono parcialmente repercutido.
    abono_repercutido = ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 2, 5),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Abono parcialmente repercutido",
        base=5000,
        iva_importe=0,
        retencion_importe=0,
        total=5000,
        tratamiento="REPERCUTIR",
        criterio_reparto="FECHA",
        importe_negativo=True,
    )

    imputacion_abono = ImputacionContrato(
        apunte=abono_repercutido,
        contrato=contrato,
        base=3000,
        iva_importe=0,
        retencion_importe=0,
        importe=3000,
    )

    # Registra una rectificación negativa de un ingreso.
    abono_ingreso = ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 2, 6),
        naturaleza="INGRESO",
        categoria="ING_ALQUILERES",
        concepto="Rectificación de alquiler",
        base=10000,
        iva_importe=2100,
        retencion_importe=1900,
        total=10200,
        tratamiento="CONTABILIZAR",
        importe_negativo=True,
    )

    apuntes = [
        gasto,
        facturable,
        repercutido,
        abono_gasto,
        abono_repercutido,
        abono_ingreso,
    ]

    session.add_all([
        *apuntes,
        imputacion,
        imputacion_abono,
    ])
    session.commit()

    # El usuario consulta el detalle de ingresos y gastos.
    filas = preparar_apuntes_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=apuntes,
        anio=2026,
    )

    assert [
        (fila["concepto"], fila["importe"])
        for fila in filas
    ] == [
        ("Comunidad febrero", 10000),
        ("Gasto facturable", 15000),
        ("Gasto parcialmente repercutido", 8000),
        ("Devolución comunidad", -3000),
        ("Abono parcialmente repercutido", -2000),
        ("Rectificación de alquiler", -10000),
    ]

    # Los abonos conservan su naturaleza y clasificación.
    assert filas[3]["naturaleza"] == "GASTO"
    assert filas[3]["categoria"] == "GAS_COMUNIDAD"

    assert filas[4]["naturaleza"] == "GASTO"
    assert filas[4]["categoria"] == "GAS_COMUNIDAD"

    assert filas[5]["naturaleza"] == "INGRESO"
    assert filas[5]["categoria"] == "ING_ALQUILERES"


def test_detalle_omite_repercutidos_completos(
    session,
    inmueble,
    contrato,
) -> None:

    # El usuario registra un gasto que corresponde
    # íntegramente al inquilino.
    gasto = ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 3, 10),
        naturaleza="GASTO",
        categoria="GAS_SERVICIOS_SUMINISTROS",
        subcategoria="AGUA",
        concepto="Agua totalmente repercutida",
        base=9000,
        iva_importe=0,
        retencion_importe=0,
        total=9000,
        tratamiento="REPERCUTIR",
        criterio_reparto="FECHA",
    )

    imputacion = ImputacionContrato(
        apunte=gasto,
        contrato=contrato,
        base=9000,
        iva_importe=0,
        retencion_importe=0,
        importe=9000,
    )

    session.add_all([
        gasto,
        imputacion,
    ])
    session.commit()

    # El usuario consulta el informe.
    filas = preparar_apuntes_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=[gasto],
        anio=2026,
    )

    # El gasto no corresponde al propietario.
    assert filas == []


def test_detalle_combina_imputaciones_asumidas_y_repercutidas(
    session,
    inmueble,
    contrato,
) -> None:
    """Incluye únicamente la parte del gasto correspondiente al propietario."""

    contrato.fecha_fin = date(2026, 6, 30)

    contrato_actual = Contrato(
        inmueble=inmueble,
        fecha_inicio=date(2026, 7, 1),
        fecha_vencimiento=date(2030, 12, 31),
        genera_factura=False,
        fecha_inicio_facturacion=date(2026, 7, 1),
        fianza=0,
        direccion_facturacion="",
        poblacion_facturacion="",
        provincia_facturacion="",
        concepto_factura="",
    )

    # El usuario registra un gasto correspondiente a dos contratos.
    gasto = ApunteContable(
        inmueble=inmueble,
        fecha=date(2026, 8, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad",
        base=12000,
        iva_importe=2520,
        retencion_importe=0,
        total=14520,
        tratamiento="REPERCUTIR",
        criterio_reparto="FECHA",
    )

    # Asume la parte correspondiente al antiguo inquilino.
    asumida = ImputacionContrato(
        apunte=gasto,
        contrato=contrato,
        base=3000,
        iva_importe=630,
        retencion_importe=0,
        importe=3630,
        asumido_por_propietario=True,
    )

    # Repercute la parte correspondiente al inquilino actual.
    repercutida = ImputacionContrato(
        apunte=gasto,
        contrato=contrato_actual,
        base=7000,
        iva_importe=1470,
        retencion_importe=0,
        importe=8470,
        asumido_por_propietario=False,
    )

    session.add_all([
        contrato_actual,
        gasto,
        asumida,
        repercutida,
    ])
    session.commit()

    # El usuario consulta el informe de detalle.
    informe = preparar_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=[gasto],
        categorias=_crear_plan_contable_detalle(),
        anio=2026,
    )

    # El informe incluye el gasto asumido y el no imputado.
    assert informe.gastos.total == 5000
    assert informe.ingresos.total == 0
    assert informe.resultado == -5000

    assert len(informe.gastos.grupos) == 1

    grupo = informe.gastos.grupos[0]

    assert grupo.total == 5000
    assert len(grupo.lineas) == 1
    assert grupo.lineas[0].importe == 5000
    assert grupo.lineas[0].apunte_id == gasto.id


def test_detalle_usa_distribuciones_persistidas(
    session,
) -> None:

    # El usuario dispone de un inmueble subdividido
    # y un local hijo.
    padre = crear_inmueble_prueba(
        referencia="EDIFICIO",
        tipo="T",
        codigo_facturacion="ED",
        descripcion="Edificio",
        direccion="Dirección edificio",
        poblacion="Pontevedra",
        provincia="Pontevedra",
    )

    hijo = crear_inmueble_prueba(
        referencia="LOCAL-A",
        tipo="L",
        codigo_facturacion="LA",
        descripcion="Local A",
        direccion="Dirección local",
        poblacion="Pontevedra",
        provincia="Pontevedra",
        inmueble_padre=padre,
        participacion=4000,
    )

    contrato = Contrato(
        inmueble=hijo,
        fecha_inicio=date(2026, 1, 1),
        fecha_vencimiento=date(2026, 12, 31),
        genera_factura=False,
        fecha_inicio_facturacion=date(2026, 1, 1),
        fianza=0,
        direccion_facturacion="",
        poblacion_facturacion="",
        provincia_facturacion="",
        concepto_factura="",
    )

    # Registra un ingreso común del edificio.
    ingreso = ApunteContable(
        inmueble=padre,
        fecha=date(2026, 2, 1),
        naturaleza="INGRESO",
        categoria="ING_OTRAS_RENTAS",
        subcategoria="ANTENA_TELEFONIA",
        concepto="Antena de telefonía",
        base=100000,
        iva_importe=21000,
        retencion_importe=19000,
        total=102000,
        tratamiento="CONTABILIZAR",
    )

    distribucion_ingreso = DistribucionApunte(
        apunte=ingreso,
        inmueble=hijo,
        participacion=4000,
        base=40000,
        iva_importe=8400,
        retencion_importe=7600,
        total=40800,
    )

    # Registra un gasto común parcialmente repercutido
    # al inquilino del local.
    gasto = ApunteContable(
        inmueble=padre,
        fecha=date(2026, 3, 1),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="IBI",
        concepto="IBI del edificio",
        base=20000,
        iva_importe=0,
        retencion_importe=0,
        total=20000,
        tratamiento="REPERCUTIR",
        criterio_reparto="FECHA",
    )

    distribucion_gasto = DistribucionApunte(
        apunte=gasto,
        inmueble=hijo,
        participacion=4000,
        base=8000,
        iva_importe=0,
        retencion_importe=0,
        total=8000,
    )

    imputacion = ImputacionContrato(
        distribucion_apunte=distribucion_gasto,
        contrato=contrato,
        base=5000,
        iva_importe=0,
        retencion_importe=0,
        importe=5000,
    )

    # Registra un gasto propio del local.
    gasto_propio = ApunteContable(
        inmueble=hijo,
        fecha=date(2026, 4, 1),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad del local",
        base=6000,
        iva_importe=0,
        retencion_importe=0,
        total=6000,
        tratamiento="CONTABILIZAR",
    )

    session.add_all([
        padre,
        hijo,
        contrato,
        ingreso,
        distribucion_ingreso,
        gasto,
        distribucion_gasto,
        imputacion,
        gasto_propio,
    ])
    session.commit()

    apuntes = [
        gasto_propio,
        gasto,
        ingreso,
    ]

    # El usuario consulta el informe del inmueble padre.
    filas_padre = preparar_apuntes_detalle_ingresos_gastos(
        inmueble=padre,
        apuntes=apuntes,
        anio=2026,
    )

    assert [
        (fila["concepto"], fila["importe"])
        for fila in filas_padre
    ] == [
        ("Antena de telefonía", 100000),
        ("IBI del edificio", 20000),
    ]

    # El usuario consulta el informe del local hijo.
    filas_hijo = preparar_apuntes_detalle_ingresos_gastos(
        inmueble=hijo,
        apuntes=apuntes,
        anio=2026,
    )

    assert [
        (fila["concepto"], fila["importe"])
        for fila in filas_hijo
    ] == [
        ("Antena de telefonía", 40000),
        ("IBI del edificio", 3000),
        ("Comunidad del local", 6000),
    ]

    # Se conservan la identidad y clasificación
    # de los apuntes originales distribuidos.
    assert filas_hijo[0]["apunte_id"] == ingreso.id
    assert filas_hijo[0]["categoria"] == "ING_OTRAS_RENTAS"
    assert filas_hijo[0]["subcategoria"] == "ANTENA_TELEFONIA"

    assert filas_hijo[1]["apunte_id"] == gasto.id
    assert filas_hijo[1]["categoria"] == "GAS_TRIBUTOS"
    assert filas_hijo[1]["subcategoria"] == "IBI"

    # El usuario modifica posteriormente la participación
    # del local, sin recalcular los repartos históricos.
    hijo.participacion = 5000
    session.commit()

    # Una nueva consulta conserva los importes persistidos.
    nuevas_filas = preparar_apuntes_detalle_ingresos_gastos(
        inmueble=hijo,
        apuntes=apuntes,
        anio=2026,
    )

    assert nuevas_filas == filas_hijo


def test_detalle_sin_apuntes(
    inmueble,
) -> None:

    filas = preparar_apuntes_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=[],
        anio=2026,
    )

    assert filas == []


def test_preparar_detalle_ingresos_gastos_agrupa_y_totaliza(
    session,
    inmueble,
) -> None:

    categorias = _crear_plan_contable_detalle()

    # El usuario registra los ingresos por alquiler.
    alquiler_enero = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 1, 1),
        naturaleza="INGRESO",
        categoria="ING_ALQUILERES",
        concepto="Alquiler enero",
        importe=65000,
    )

    alquiler_febrero = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 2, 1),
        naturaleza="INGRESO",
        categoria="ING_ALQUILERES",
        concepto="Alquiler febrero",
        importe=65000,
    )

    # Registra un ingreso procedente de la comunidad.
    antena = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 6, 1),
        naturaleza="INGRESO",
        categoria="ING_OTRAS_RENTAS",
        subcategoria="ANTENA_TELEFONIA",
        concepto="Antena de telefonía",
        importe=30000,
    )

    # Registra gastos de distintas categorías.
    comunidad = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 1, 10),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad enero",
        importe=12000,
    )

    ibi = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 5, 15),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="IBI",
        concepto="Recibo IBI",
        importe=25000,
    )

    residuos = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 6, 20),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="TRU",
        concepto="Tasa de residuos",
        importe=12000,
    )

    # Recibe una devolución de la tasa de residuos.
    devolucion = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 7, 10),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="TRU",
        concepto="Devolución tasa de residuos",
        importe=-2000,
    )

    apuntes = [
        devolucion,
        residuos,
        ibi,
        antena,
        alquiler_febrero,
        comunidad,
        alquiler_enero,
    ]

    session.add_all(apuntes)
    session.commit()

    # El usuario solicita el detalle anual.
    informe = preparar_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=apuntes,
        categorias=categorias,
        anio=2026,
    )

    # Se conservan los datos identificativos del informe.
    assert informe.inmueble.id == inmueble.id
    assert informe.anio == 2026

    assert informe.ingresos.nombre == "INGRESOS"
    assert informe.gastos.nombre == "GASTOS"

    # Los grupos se ordenan por código contable.
    assert [
        grupo.codigo
        for grupo in informe.ingresos.grupos
    ] == ["00", "01"]

    assert [
        grupo.codigo
        for grupo in informe.gastos.grupos
    ] == ["02", "07"]

    # Los alquileres se presentan directamente en su grupo.
    alquileres, otras_rentas = informe.ingresos.grupos

    assert alquileres.nombre == "Alquileres"
    assert alquileres.subgrupos == []

    assert [
        linea.concepto
        for linea in alquileres.lineas
    ] == [
        "Alquiler enero",
        "Alquiler febrero",
    ]

    assert [
        linea.fecha
        for linea in alquileres.lineas
    ] == [
        date(2026, 1, 1),
        date(2026, 2, 1),
    ]

    assert [
        linea.apunte_id
        for linea in alquileres.lineas
    ] == [
        alquiler_enero.id,
        alquiler_febrero.id,
    ]

    assert [
        linea.importe
        for linea in alquileres.lineas
    ] == [65000, 65000]

    assert alquileres.total == 130000

    # Las otras rentas se presentan en su subgrupo.
    assert otras_rentas.nombre == "Otras rentas del inmueble"
    assert otras_rentas.lineas == []
    assert len(otras_rentas.subgrupos) == 1

    subgrupo_antena = otras_rentas.subgrupos[0]

    assert subgrupo_antena.codigo == "01.01"
    assert subgrupo_antena.nombre == (
        "Alquiler de espacio para antena"
    )
    assert len(subgrupo_antena.lineas) == 1
    assert subgrupo_antena.lineas[0].apunte_id == antena.id
    assert subgrupo_antena.lineas[0].importe == 30000
    assert subgrupo_antena.total == 30000
    assert otras_rentas.total == 30000

    # Se agrupan y totalizan los gastos de comunidad.
    grupo_comunidad, grupo_tributos = informe.gastos.grupos

    assert grupo_comunidad.nombre == "Comunidad"
    assert grupo_comunidad.subgrupos == []
    assert len(grupo_comunidad.lineas) == 1
    assert grupo_comunidad.lineas[0].importe == 12000
    assert grupo_comunidad.total == 12000

    # Los tributos se ordenan por código de subgrupo.
    assert grupo_tributos.nombre == "Tributos y tasas"
    assert grupo_tributos.lineas == []

    assert [
        subgrupo.codigo
        for subgrupo in grupo_tributos.subgrupos
    ] == [
        "07.01",
        "07.02",
    ]

    subgrupo_ibi, subgrupo_residuos = grupo_tributos.subgrupos

    assert subgrupo_ibi.nombre == (
        "Impuesto sobre Bienes Inmuebles"
    )
    assert len(subgrupo_ibi.lineas) == 1
    assert subgrupo_ibi.lineas[0].importe == 25000
    assert subgrupo_ibi.total == 25000

    # La devolución reduce el subtotal de la misma clasificación.
    assert subgrupo_residuos.nombre == "Tasa de residuos"

    assert [
        linea.concepto
        for linea in subgrupo_residuos.lineas
    ] == [
        "Tasa de residuos",
        "Devolución tasa de residuos",
    ]

    assert [
        linea.importe
        for linea in subgrupo_residuos.lineas
    ] == [12000, -2000]

    assert subgrupo_residuos.total == 10000
    assert grupo_tributos.total == 35000

    # Se calculan los totales generales y el resultado económico.
    assert informe.ingresos.total == 160000
    assert informe.gastos.total == 47000
    assert informe.resultado == 113000


def test_preparar_detalle_ingresos_gastos_admite_clasificacion_mixta(
    session,
    inmueble,
) -> None:

    categorias = _crear_plan_contable_detalle()

    # El usuario tiene un apunte antiguo sin subcategoría.
    antiguo = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 1, 10),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        concepto="Tributo sin subcategoría",
        importe=5000,
    )

    # Posteriormente utiliza subcategorías más específicas.
    ibi = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 5, 10),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="IBI",
        concepto="Recibo IBI",
        importe=25000,
    )

    residuos = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 6, 10),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="TRU",
        concepto="Tasa de residuos",
        importe=12000,
    )

    apuntes = [antiguo, ibi, residuos]

    session.add_all(apuntes)
    session.commit()

    # El usuario consulta un ejercicio con ambas clasificaciones.
    informe = preparar_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=apuntes,
        categorias=categorias,
        anio=2026,
    )

    assert len(informe.gastos.grupos) == 1

    grupo = informe.gastos.grupos[0]

    assert grupo.codigo == "07"

    # El apunte antiguo permanece directamente en el grupo.
    assert len(grupo.lineas) == 1
    assert grupo.lineas[0].apunte_id == antiguo.id
    assert grupo.lineas[0].concepto == "Tributo sin subcategoría"
    assert grupo.lineas[0].importe == 5000

    # Los nuevos apuntes conservan sus subgrupos.
    assert [
        subgrupo.codigo
        for subgrupo in grupo.subgrupos
    ] == ["07.01", "07.02"]

    assert [
        subgrupo.total
        for subgrupo in grupo.subgrupos
    ] == [25000, 12000]

    # El total incluye tanto las líneas directas como los subgrupos.
    assert grupo.total == 42000
    assert informe.gastos.total == 42000
    assert informe.ingresos.total == 0
    assert informe.resultado == -42000


def test_preparar_detalle_ingresos_gastos_incluye_inactivas(
    session,
    inmueble,
) -> None:

    categorias = _crear_plan_contable_detalle()

    # El usuario conserva una subcategoría antigua
    # dentro de una categoría que continúa activa.
    categorias["GAS_TRIBUTOS"] = CategoriaContable(
        codigo="GAS_TRIBUTOS",
        codigo_contable="07",
        naturaleza="GASTO",
        nombre="Tributos y tasas",
        activa=True,
        subcategorias=(
            SubcategoriaContable(
                codigo="IBI",
                codigo_contable="01",
                nombre="Impuesto sobre Bienes Inmuebles",
            ),
            SubcategoriaContable(
                codigo="ANTIGUA",
                codigo_contable="99",
                nombre="Tasa antigua",
                activa=False,
            ),
        ),
    )

    # Existen apuntes anteriores a la inactivación.
    tributo_antiguo = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 2, 10),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="ANTIGUA",
        concepto="Recibo tasa antigua",
        importe=8000,
    )

    gasto_antiguo = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 3, 10),
        naturaleza="GASTO",
        categoria="GAS_ANTIGUA",
        subcategoria="ANTIGUA",
        concepto="Gasto de categoría antigua",
        importe=15000,
    )

    apuntes = [tributo_antiguo, gasto_antiguo]

    session.add_all(apuntes)
    session.commit()

    # El usuario consulta los apuntes históricos.
    informe = preparar_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=apuntes,
        categorias=categorias,
        anio=2026,
    )

    assert [
        grupo.codigo
        for grupo in informe.gastos.grupos
    ] == ["07", "98"]

    tributos, antiguo = informe.gastos.grupos

    # La subcategoría inactiva sigue apareciendo.
    assert len(tributos.subgrupos) == 1

    assert tributos.subgrupos[0].codigo == "07.99"
    assert tributos.subgrupos[0].nombre == "Tasa antigua"
    assert tributos.subgrupos[0].total == 8000
    assert tributos.total == 8000

    # La categoría inactiva conserva su clasificación.
    assert antiguo.nombre == "Categoría antigua"
    assert len(antiguo.subgrupos) == 1

    assert antiguo.subgrupos[0].codigo == "98.01"
    assert antiguo.subgrupos[0].nombre == "Subcategoría antigua"
    assert antiguo.subgrupos[0].total == 15000
    assert antiguo.total == 15000

    assert informe.gastos.total == 23000
    assert informe.resultado == -23000


def test_preparar_detalle_ingresos_gastos_conserva_saldo_cero(
    session,
    inmueble,
) -> None:

    categorias = _crear_plan_contable_detalle()

    # El usuario registra un gasto.
    gasto = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 3, 10),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="TRU",
        concepto="Tasa de residuos",
        importe=10000,
    )

    # Posteriormente recibe la devolución íntegra.
    devolucion = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 4, 10),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="TRU",
        concepto="Devolución tasa de residuos",
        importe=-10000,
    )

    apuntes = [gasto, devolucion]

    session.add_all(apuntes)
    session.commit()

    # El usuario consulta el informe anual.
    informe = preparar_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=apuntes,
        categorias=categorias,
        anio=2026,
    )

    # La categoría aparece aunque su total sea cero.
    assert len(informe.gastos.grupos) == 1

    grupo = informe.gastos.grupos[0]

    assert grupo.codigo == "07"
    assert grupo.total == 0

    # La subcategoría conserva ambos apuntes.
    assert len(grupo.subgrupos) == 1

    subgrupo = grupo.subgrupos[0]

    assert subgrupo.codigo == "07.02"

    assert [
        linea.importe
        for linea in subgrupo.lineas
    ] == [10000, -10000]

    assert subgrupo.total == 0

    assert informe.gastos.total == 0
    assert informe.ingresos.total == 0
    assert informe.resultado == 0


def test_preparar_detalle_ingresos_gastos_conserva_orden_cronologico(
    session,
    inmueble,
) -> None:
    categorias = _crear_plan_contable_detalle()

    # El usuario registra un primer gasto.
    primero = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 5, 10),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="IBI",
        concepto="Primer recibo IBI",
        importe=10000,
    )

    session.add(primero)
    session.flush()

    # Registra un segundo gasto en la misma fecha.
    segundo = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 5, 10),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="IBI",
        concepto="Segundo recibo IBI",
        importe=15000,
    )

    session.add(segundo)
    session.flush()

    # Registra después un gasto con fecha contable anterior.
    anterior = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 4, 10),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="IBI",
        concepto="Recibo IBI abril",
        importe=8000,
    )

    # Registra también un gasto de otra subcategoría.
    residuos = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 4, 20),
        naturaleza="GASTO",
        categoria="GAS_TRIBUTOS",
        subcategoria="TRU",
        concepto="Tasa de residuos",
        importe=12000,
    )

    session.add_all([anterior, residuos])
    session.commit()

    # El usuario consulta el informe.
    informe = preparar_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=[
            segundo,
            residuos,
            primero,
            anterior,
        ],
        categorias=categorias,
        anio=2026,
    )

    tributos = informe.gastos.grupos[0]
    subgrupo_ibi = tributos.subgrupos[0]

    assert subgrupo_ibi.codigo == "07.01"

    assert [
        linea.apunte_id
        for linea in subgrupo_ibi.lineas
    ] == [
        anterior.id,
        primero.id,
        segundo.id,
    ]

    assert [
        linea.concepto
        for linea in subgrupo_ibi.lineas
    ] == [
        "Recibo IBI abril",
        "Primer recibo IBI",
        "Segundo recibo IBI",
    ]

    assert subgrupo_ibi.total == 33000
    assert tributos.total == 45000


@pytest.mark.parametrize(
    ("naturaleza", "categoria", "subcategoria", "identificador"),
    [
        (
            "GASTO",
            "GAS_DESCONOCIDA",
            None,
            "GAS_DESCONOCIDA",
        ),
        (
            "GASTO",
            "GAS_TRIBUTOS",
            "DESCONOCIDA",
            "GAS_TRIBUTOS.DESCONOCIDA",
        ),
        (
            "GASTO",
            "GAS_COMUNIDAD",
            "ORDINARIAS",
            "GAS_COMUNIDAD.ORDINARIAS",
        ),
        (
            "INGRESO",
            "GAS_TRIBUTOS",
            "IBI",
            "GAS_TRIBUTOS",
        ),
    ],
)
def test_preparar_detalle_ingresos_gastos_rechaza_clasificacion_invalida(
    session,
    inmueble,
    naturaleza: str,
    categoria: str,
    subcategoria: str | None,
    identificador: str,
) -> None:

    categorias = _crear_plan_contable_detalle()

    # Existe un apunte con una clasificación incompatible
    # con el plan contable actual.
    apunte = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 3, 10),
        naturaleza=naturaleza,
        categoria=categoria,
        subcategoria=subcategoria,
        concepto="Apunte con clasificación incorrecta",
        importe=10000,
    )

    session.add(apunte)
    session.commit()

    # El usuario solicita el informe.
    with pytest.raises(ValueError) as error:
        preparar_detalle_ingresos_gastos(
            inmueble=inmueble,
            apuntes=[apunte],
            categorias=categorias,
            anio=2026,
        )

    # El mensaje identifica la clasificación y el apunte.
    mensaje = str(error.value)

    assert identificador in mensaje
    assert f"apunte {apunte.id}" in mensaje.lower()


def test_preparar_detalle_ingresos_gastos_no_valida_apuntes_excluidos(
    session,
    inmueble,
) -> None:

    categorias = _crear_plan_contable_detalle()

    # Existe un apunte antiguo con una categoría
    # que ya no figura en el plan contable.
    antiguo = _crear_apunte_detalle(
        inmueble,
        fecha=date(2025, 12, 31),
        naturaleza="GASTO",
        categoria="GAS_DESCONOCIDA",
        concepto="Gasto del ejercicio anterior",
        importe=10000,
    )

    # El ejercicio actual contiene un apunte válido.
    actual = _crear_apunte_detalle(
        inmueble,
        fecha=date(2026, 1, 10),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad enero",
        importe=12000,
    )

    apuntes = [antiguo, actual]

    session.add_all(apuntes)
    session.commit()

    # El usuario consulta únicamente el ejercicio actual.
    informe = preparar_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=apuntes,
        categorias=categorias,
        anio=2026,
    )

    assert len(informe.gastos.grupos) == 1

    grupo = informe.gastos.grupos[0]

    assert grupo.codigo == "02"
    assert len(grupo.lineas) == 1
    assert grupo.lineas[0].apunte_id == actual.id
    assert grupo.total == 12000
    assert informe.gastos.total == 12000
    assert informe.resultado == -12000


def test_preparar_detalle_ingresos_gastos_sin_apuntes(
    inmueble,
) -> None:

    categorias = _crear_plan_contable_detalle()

    # El usuario consulta un ejercicio sin actividad contable.
    informe = preparar_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=[],
        categorias=categorias,
        anio=2026,
    )

    assert informe.inmueble.id == inmueble.id
    assert informe.anio == 2026

    assert informe.ingresos.nombre == "INGRESOS"
    assert informe.ingresos.grupos == []
    assert informe.ingresos.total == 0

    assert informe.gastos.nombre == "GASTOS"
    assert informe.gastos.grupos == []
    assert informe.gastos.total == 0

    assert informe.resultado == 0


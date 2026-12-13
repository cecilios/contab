"""Pruebas del informe anual de rendimientos del alquiler para el IRNR."""

from datetime import date

import pytest

from contab.informes.irnr import preparar_rendimientos_irnr
from contab.models import (
    ApunteContable,
    Contrato,
    ContratoInquilino,
    Inmueble,
    Inquilino,
)


ANIO = 2025


def _crear_inmueble(session, referencia="PISO-1", **datos):
    valores = {
        "referencia": referencia,
        "tipo": "P",
        "codigo_facturacion": referencia,
        "descripcion": "Inmueble de prueba",
        "direccion": "Calle Mayor, 12",
        "codigo_postal": "28013",
        "poblacion": "Madrid",
        "provincia": "Madrid",
        "ref_catastral": "1234567VK4713A0001AB",
        "porcentaje_titular": 10000,
        "tipo_derecho": "PLENA_PROPIEDAD",
        "porcentaje_derecho": 10000,
        "fecha_adquisicion": date(2020, 1, 1),
        "tipo_adquisicion": "ONEROSA",
        "importe_adquisicion": 0,
        "gastos_adquisicion": 0,
    }
    valores.update(datos)
    inmueble = Inmueble(**valores)
    session.add(inmueble)
    session.flush()
    return inmueble


def _crear_inquilino(session, nif="12345678Z", nombre="García García, Juan"):
    inquilino = Inquilino(nif=nif, nombre=nombre)
    session.add(inquilino)
    session.flush()
    return inquilino


def _crear_contrato(
    session,
    inmueble,
    titulares,
    *,
    inicio=date(2025, 1, 1),
    fin=None,
    **datos,
):
    valores = {
        "inmueble": inmueble,
        "fecha_inicio": inicio,
        "fecha_vencimiento": date(2030, 12, 31),
        "fecha_fin": fin,
        "genera_factura": False,
        "fecha_inicio_facturacion": inicio,
        "fianza": 100000,
        "direccion_facturacion": inmueble.direccion,
        "poblacion_facturacion": inmueble.poblacion,
        "provincia_facturacion": inmueble.provincia,
        "concepto_factura": "Alquiler",
    }
    valores.update(datos)
    contrato = Contrato(**valores)
    for orden, inquilino in enumerate(titulares, start=1):
        contrato.titulares.append(
            ContratoInquilino(inquilino=inquilino, orden=orden)
        )
    session.add(contrato)
    session.flush()
    return contrato


def _crear_apunte(session, inmueble, importe, fecha, **datos):
    valores = {
        "inmueble": inmueble,
        "fecha": fecha,
        "naturaleza": "INGRESO",
        "categoria": "ING_INGRESOS",
        "concepto": "Alquiler",
        "base": abs(importe),
        "iva_importe": 0,
        "retencion_importe": 0,
        "importe_negativo": importe < 0,
        "tratamiento": "CONTABILIZAR",
    }
    valores.update(datos)

    if valores["categoria"] == "ING_INGRESOS":
        valores.setdefault("subcategoria", "ALQUILERES")

    valores["total"] = (
        valores["base"] + valores["iva_importe"] - valores["retencion_importe"]
    )
    apunte = ApunteContable(**valores)
    session.add(apunte)
    session.flush()
    return apunte


def _consultar(session, *, anio=ANIO, gravamen=2400):
    session.commit()
    return preparar_rendimientos_irnr(
        session, anio=anio, tipo_gravamen=gravamen
    )


def test_rendimientos_pagador_unico(session):
    # El usuario registra un piso alquilado a una sola persona.
    piso = _crear_inmueble(session)
    inquilino = _crear_inquilino(session)
    _crear_contrato(session, piso, [inquilino])

    # Contabiliza dos alquileres sin necesidad de conciliarlos.
    _crear_apunte(session, piso, 100000, date(2025, 1, 1))
    _crear_apunte(session, piso, 100000, date(2025, 2, 1))

    # Consulta los datos de la declaración anual.
    resultados = _consultar(session)
    assert len(resultados) == 1
    resultado = resultados[0]
    assert resultado.inmueble.id == piso.id
    assert resultado.tipo_renta == "01"
    assert resultado.pagador_nif == inquilino.nif
    assert resultado.pagador_nombre == inquilino.nombre
    assert resultado.dias_arrendado == 365
    assert resultado.porcentaje_titular == 10000
    assert resultado.rendimientos_integros == 200000
    assert resultado.gastos_deducibles == 0
    assert resultado.base_imponible == 200000
    assert resultado.tipo_gravamen == 2400
    assert resultado.cuota_integra == 48000


def test_rendimientos_tres_titulares_solidarios(session):
    piso = _crear_inmueble(session)
    titulares = [
        _crear_inquilino(session),
        _crear_inquilino(session, "23456789D", "Pérez Pérez, Ana"),
        _crear_inquilino(session, "34567890V", "López López, Luis"),
    ]
    _crear_contrato(session, piso, titulares)
    _crear_apunte(session, piso, 150000, date(2025, 1, 1))

    resultados = _consultar(session)
    assert len(resultados) == 1
    resultado = resultados[0]
    assert resultado.tipo_renta == "35"
    assert resultado.pagador_nif is None
    assert resultado.pagador_nombre is None
    assert resultado.rendimientos_integros == 150000
    assert resultado.dias_arrendado == 365
    assert resultado.cuota_integra == 36000


@pytest.mark.parametrize("mismo_inquilino", [False, True])
def test_rendimientos_contratos_sucesivos(session, mismo_inquilino):
    piso = _crear_inmueble(session)
    primero = _crear_inquilino(session)
    segundo = primero if mismo_inquilino else _crear_inquilino(
        session, "23456789D", "Pérez Pérez, Ana"
    )

    # Un contrato termina en abril y el siguiente comienza en junio.
    _crear_contrato(session, piso, [primero], fin=date(2025, 4, 30))
    _crear_contrato(session, piso, [segundo], inicio=date(2025, 6, 1))
    _crear_apunte(session, piso, 100000, date(2025, 4, 1))
    _crear_apunte(session, piso, 120000, date(2025, 6, 1))

    # Se agrupan los ingresos sin contar los 31 días de mayo.
    resultados = _consultar(session)
    assert len(resultados) == 1
    resultado = resultados[0]
    assert resultado.dias_arrendado == 334
    assert resultado.rendimientos_integros == 220000
    if mismo_inquilino:
        assert resultado.tipo_renta == "01"
        assert resultado.pagador_nif == primero.nif
        assert resultado.pagador_nombre == primero.nombre
    else:
        assert resultado.tipo_renta == "35"
        assert resultado.pagador_nif is None
        assert resultado.pagador_nombre is None


def test_rendimientos_filtra_ejercicio_y_aplica_signo(session):
    piso = _crear_inmueble(session)
    inquilino = _crear_inquilino(session)
    _crear_contrato(session, piso, [inquilino], inicio=date(2024, 1, 1))

    # El usuario contabiliza ingresos de tres ejercicios y una corrección.
    _crear_apunte(session, piso, 80000, date(2024, 12, 1))
    _crear_apunte(session, piso, 100000, date(2025, 1, 1))
    _crear_apunte(session, piso, 120000, date(2025, 2, 1))
    _crear_apunte(session, piso, -10000, date(2025, 2, 15))
    _crear_apunte(session, piso, 90000, date(2026, 1, 1))

    # También registra un gasto y un ingreso ajeno al alquiler ordinario.
    _crear_apunte(
        session, piso, 30000, date(2025, 2, 1),
        naturaleza="GASTO", categoria="GAS_COMUNIDAD",
    )
    _crear_apunte(
        session, piso, 5000, date(2025, 2, 1),
        categoria="ING_OTRAS_RENTAS", subcategoria="OTROS",
        concepto="Otro ingreso del inmueble",
    )

    # Registra una renta de la comunidad perteneciente
    # a la misma categoría que los alquileres.
    _crear_apunte(
        session, piso, 15000, date(2025, 3, 1),
        categoria="ING_INGRESOS",
        subcategoria="RENTAS_COMUNIDAD",
        concepto="Renta de la comunidad",
    )

    resultado, = _consultar(session)
    assert resultado.rendimientos_integros == 210000
    assert resultado.gastos_deducibles == 0
    assert resultado.base_imponible == 210000
    assert resultado.cuota_integra == 50400


@pytest.mark.parametrize(
    "titularidad, derecho, porcentaje_derecho, esperado",
    [
        (10000, "PLENA_PROPIEDAD", 10000, 1200001),
        (5000, "PLENA_PROPIEDAD", 10000, 600001),
        (10000, "USUFRUCTO", 3000, 1200001),
        (5000, "USUFRUCTO", 3000, 600001),
    ],
)
def test_rendimientos_aplica_titularidad_no_valor_del_derecho(
    session, titularidad, derecho, porcentaje_derecho, esperado
):
    piso = _crear_inmueble(
        session,
        porcentaje_titular=titularidad,
        tipo_derecho=derecho,
        porcentaje_derecho=porcentaje_derecho,
    )
    _crear_contrato(session, piso, [_crear_inquilino(session)])

    # El apunte siempre recoge el importe total del inmueble.
    apunte = _crear_apunte(session, piso, 1200001, date(2025, 1, 1))
    resultado, = _consultar(session)

    assert resultado.porcentaje_titular == titularidad
    assert resultado.rendimientos_integros == esperado
    assert resultado.base_imponible == esperado
    assert resultado.cuota_integra == (288000 if titularidad == 10000 else 144000)
    session.refresh(apunte)
    assert apunte.base == 1200001
    assert apunte.total == 1200001


@pytest.mark.parametrize("gravamen, cuota", [(1900, 1900), (2400, 2400)])
def test_rendimientos_tipo_gravamen(session, gravamen, cuota):
    piso = _crear_inmueble(session)
    _crear_contrato(session, piso, [_crear_inquilino(session)])
    _crear_apunte(session, piso, 10000, date(2025, 1, 1))

    resultado, = _consultar(session, gravamen=gravamen)
    assert resultado.tipo_gravamen == gravamen
    assert resultado.cuota_integra == cuota


def test_rendimientos_redondea_cuota_a_centimos(session):
    piso = _crear_inmueble(session)
    _crear_contrato(session, piso, [_crear_inquilino(session)])
    _crear_apunte(session, piso, 10003, date(2025, 1, 1))
    resultado, = _consultar(session)
    assert resultado.cuota_integra == 2401


def test_rendimientos_local_con_retencion_completa(session):
    local = _crear_inmueble(session, "LOCAL-1", tipo="L")
    _crear_contrato(
        session, local, [_crear_inquilino(session)],
        genera_factura=True, iva_porcentaje=2100, retencion_porcentaje=2400,
    )
    _crear_apunte(
        session, local, 100000, date(2025, 1, 1),
        iva_importe=21000, retencion_importe=24000,
    )
    assert _consultar(session) == []


def test_rendimientos_orden_y_seleccion_de_inmuebles(session):
    # El usuario tiene inmuebles activos, uno transmitido y otro vacío.
    piso = _crear_inmueble(
        session, "PISO-2", activo=False,
        fecha_transmision=date(2025, 10, 1),
    )
    garaje = _crear_inmueble(session, "GARAJE-1", tipo="G")
    _crear_inmueble(session, "PISO-VACIO")
    vendido = _crear_inmueble(
        session, "PISO-VENDIDO", activo=False,
        fecha_transmision=date(2024, 12, 31),
    )
    inquilino = _crear_inquilino(session)
    _crear_contrato(session, piso, [inquilino], fin=date(2025, 9, 30))
    _crear_contrato(session, garaje, [inquilino])
    _crear_contrato(
        session, vendido, [inquilino],
        inicio=date(2024, 1, 1), fin=date(2024, 12, 31),
    )
    _crear_apunte(session, piso, 100000, date(2025, 1, 1))
    _crear_apunte(session, garaje, 10000, date(2025, 1, 1))
    _crear_apunte(session, vendido, 90000, date(2024, 12, 1))

    resultados = _consultar(session)
    assert [r.inmueble.referencia for r in resultados] == ["GARAJE-1", "PISO-2"]
    assert resultados[1].dias_arrendado == 273


def test_rendimientos_anio_bisiesto_y_vencimiento(session):
    piso = _crear_inmueble(session)
    # El contrato no se ha finalizado aunque haya llegado su vencimiento.
    _crear_contrato(
        session, piso, [_crear_inquilino(session)],
        inicio=date(2023, 1, 1), fecha_vencimiento=date(2024, 1, 31),
    )
    _crear_apunte(session, piso, 100000, date(2024, 1, 1))
    resultado, = _consultar(session, anio=2024)
    assert resultado.dias_arrendado == 366


# Rentas inmobiliarias imputadas.

def _crear_datos_fiscales(session, inmueble, valor=15000000, *, anio=ANIO):
    from contab.models import DatosFiscalesInmueble

    datos = DatosFiscalesInmueble(
        inmueble=inmueble,
        ejercicio=anio,
        valor_catastral=valor,
        valor_suelo=valor // 2,
        valor_construccion=valor - valor // 2,
        amortizacion_aplicada=0,
    )
    session.add(datos)
    session.flush()
    return datos


def _crear_local_hijo(session, padre, referencia, participacion):
    return _crear_inmueble(
        session, referencia, tipo="L", inmueble_padre=padre,
        participacion=participacion, porcentaje_titular=None,
        tipo_derecho=None, porcentaje_derecho=None,
        fecha_adquisicion=None, tipo_adquisicion=None,
        importe_adquisicion=None, gastos_adquisicion=None,
        ref_catastral=None,
    )


def _consultar_imputadas(session, *, anio=ANIO, gravamen=2400, imputacion=110):
    from contab.informes.irnr import preparar_rentas_imputadas_irnr

    session.commit()
    return preparar_rentas_imputadas_irnr(
        session, anio=anio, tipo_gravamen=gravamen,
        tipo_imputacion=imputacion,
    )


@pytest.mark.parametrize("tipo", ["P", "G", "L"])
def test_imputadas_inmueble_vacio_todo_el_anio(session, tipo):
    inmueble = _crear_inmueble(session, tipo=tipo)
    _crear_datos_fiscales(session, inmueble)

    resultado, = _consultar_imputadas(session)
    assert resultado.inmueble.id == inmueble.id
    assert resultado.tipo_renta == "02"
    assert resultado.dias_desalquilado == 365
    assert resultado.dias_anio == 365
    assert resultado.valor_catastral == 15000000
    assert resultado.porcentaje_titular == 10000
    assert resultado.tipo_imputacion == 110
    assert resultado.renta_imputada == 165000
    assert resultado.tipo_gravamen == 2400
    assert resultado.cuota_integra == 39600
    assert resultado.aviso is None


def test_imputadas_inmueble_arrendado_todo_el_anio(session):
    inmueble = _crear_inmueble(session)
    _crear_contrato(session, inmueble, [_crear_inquilino(session)])
    # No hay datos fiscales ni apuntes: el contrato basta para excluirlo.
    assert _consultar_imputadas(session) == []


@pytest.mark.parametrize("imputacion, gravamen, renta, cuota", [
    (110, 2400, 13562, 3255),
    (200, 1900, 24658, 4685),
])
def test_imputadas_hueco_entre_contratos(session, imputacion, gravamen, renta, cuota):
    local = _crear_inmueble(session, tipo="L")
    _crear_datos_fiscales(session, local)
    titular = _crear_inquilino(session)
    # El local queda vacío durante abril y vuelve a alquilarse en mayo.
    _crear_contrato(session, local, [titular], fin=date(2025, 3, 31))
    _crear_contrato(session, local, [titular], inicio=date(2025, 5, 1))

    resultado, = _consultar_imputadas(session, gravamen=gravamen, imputacion=imputacion)
    assert resultado.dias_desalquilado == 30
    assert resultado.renta_imputada == renta
    assert resultado.cuota_integra == cuota


def test_imputadas_titularidad_y_usufructo(session):
    inmueble = _crear_inmueble(session, porcentaje_titular=5000,
                               tipo_derecho="USUFRUCTO", porcentaje_derecho=3000)
    _crear_datos_fiscales(session, inmueble)
    resultado, = _consultar_imputadas(session)
    assert resultado.porcentaje_titular == 5000
    assert resultado.renta_imputada == 82500
    assert resultado.cuota_integra == 19800


def test_imputadas_adquisicion_transmision_y_anio_bisiesto(session):
    inmueble = _crear_inmueble(session, activo=False,
                               fecha_adquisicion=date(2024, 2, 1),
                               fecha_transmision=date(2024, 3, 1))
    _crear_datos_fiscales(session, inmueble, anio=2024)
    resultado, = _consultar_imputadas(session, anio=2024)
    assert resultado.dias_desalquilado == 29
    assert resultado.dias_anio == 366
    assert resultado.renta_imputada == 13074
    assert resultado.cuota_integra == 3138
    assert _consultar_imputadas(session, anio=2025) == []


def test_imputadas_utiliza_datos_del_ejercicio(session):
    inmueble = _crear_inmueble(session)
    _crear_datos_fiscales(session, inmueble, 10000000, anio=2024)
    _crear_datos_fiscales(session, inmueble, 20000000, anio=2025)
    resultado, = _consultar_imputadas(session)
    assert resultado.valor_catastral == 20000000
    assert resultado.renta_imputada == 220000


def test_imputadas_sin_valor_catastral_no_inventa_cuota(session):
    inmueble = _crear_inmueble(session)
    _crear_datos_fiscales(session, inmueble, anio=2024)
    resultado, = _consultar_imputadas(session)
    assert resultado.dias_desalquilado == 365
    assert resultado.valor_catastral is None
    assert resultado.renta_imputada is None
    assert resultado.cuota_integra is None
    assert resultado.aviso


def test_imputadas_subdividido_dias_equivalentes_fraccionarios(session):
    from decimal import Decimal

    padre = _crear_inmueble(session, "LOCAL-T", tipo="T")
    a = _crear_local_hijo(session, padre, "LOCAL-A", 5000)
    b = _crear_local_hijo(session, padre, "LOCAL-B", 3000)
    c = _crear_local_hijo(session, padre, "LOCAL-C", 2000)
    _crear_datos_fiscales(session, padre, 20000000)
    titular = _crear_inquilino(session)
    # A está vacío 31 días; B, 60 días; C, ninguno.
    _crear_contrato(session, a, [titular], inicio=date(2025, 2, 1))
    _crear_contrato(session, b, [titular], inicio=date(2025, 3, 2))
    _crear_contrato(session, c, [titular])

    resultado, = _consultar_imputadas(session)
    assert resultado.inmueble.id == padre.id
    assert resultado.dias_desalquilado == Decimal("33.5")
    assert resultado.valor_catastral == 20000000
    assert resultado.renta_imputada == 20192
    assert resultado.cuota_integra == 4846
    assert resultado.aviso


def test_imputadas_subdividido_participaciones_incompletas(session):
    padre = _crear_inmueble(session, "LOCAL-T", tipo="T")
    _crear_local_hijo(session, padre, "LOCAL-A", 5000)
    _crear_datos_fiscales(session, padre)
    resultado, = _consultar_imputadas(session)
    assert resultado.inmueble.id == padre.id
    assert resultado.renta_imputada is None
    assert resultado.cuota_integra is None
    assert resultado.aviso


def _consultar_otras_rentas(session, *, anio=ANIO, gravamen=2400):
    from contab.informes.irnr import preparar_otras_rentas_irnr

    session.commit()
    return preparar_otras_rentas_irnr(
        session, anio=anio, tipo_gravamen=gravamen
    )


def test_otras_rentas_certificado_comunidad(session):
    piso = _crear_inmueble(session)
    # El usuario contabiliza el ingreso certificado y el gasto de comunidad.
    apunte = _crear_apunte(
        session, piso, 20000, date(2025, 12, 31),
        categoria="ING_INGRESOS", subcategoria="RENTAS_COMUNIDAD",
        concepto="Alquiler de azotea", tercero_nif="H12345678",
        tercero_nombre="Comunidad de propietarios",
        referencia_documento="Certificado 2025",
    )
    _crear_apunte(
        session, piso, 20000, date(2025, 12, 31),
        naturaleza="GASTO", categoria="GAS_COMUNIDAD",
    )
    # Consulta las otras rentas sin compensarlas con el gasto comunitario.
    resultado, = _consultar_otras_rentas(session)
    assert resultado.inmueble.id == piso.id
    assert resultado.apunte.id == apunte.id
    assert resultado.apunte.concepto == "Alquiler de azotea"
    assert resultado.apunte.tercero_nif == "H12345678"
    assert resultado.apunte.tercero_nombre == "Comunidad de propietarios"
    assert resultado.apunte.referencia_documento == "Certificado 2025"
    assert resultado.porcentaje_titular == 10000
    assert resultado.rendimientos_integros == 20000
    assert resultado.tipo_gravamen == 2400
    assert resultado.cuota_integra == 4800


@pytest.mark.parametrize("titular,derecho,gravamen,ingreso,cuota", [
    (5000, 10000, 2400, 10000, 2400),
    (10000, 3000, 1900, 20000, 3800),
    (5000, 3000, 2400, 10000, 2400),
])
def test_otras_rentas_titularidad(session, titular, derecho, gravamen, ingreso, cuota):
    piso = _crear_inmueble(
        session, porcentaje_titular=titular, porcentaje_derecho=derecho,
        tipo_derecho="PLENA_PROPIEDAD" if derecho == 10000 else "USUFRUCTO",
    )
    _crear_apunte(session, piso, 20000, date(2025, 12, 31),
                  categoria="ING_INGRESOS", subcategoria="RENTAS_COMUNIDAD")
    resultado, = _consultar_otras_rentas(session, gravamen=gravamen)
    assert resultado.porcentaje_titular == titular
    assert resultado.rendimientos_integros == ingreso
    assert resultado.cuota_integra == cuota


def test_otras_rentas_filtra_ejercicio_y_categoria(session):
    piso = _crear_inmueble(session)
    _crear_apunte(session, piso, 100000, date(2025, 1, 1))
    _crear_apunte(session, piso, 30000, date(2024, 12, 31),
                  categoria="ING_INGRESOS", subcategoria="RENTAS_COMUNIDAD")
    _crear_apunte(session, piso, 40000, date(2026, 1, 1),
                  categoria="ING_INGRESOS", subcategoria="RENTAS_COMUNIDAD")
    assert _consultar_otras_rentas(session) == []


def test_otras_rentas_conserva_correcciones_y_orden(session):
    b = _crear_inmueble(session, "PISO-B")
    a = _crear_inmueble(session, "PISO-A", activo=False)
    # Registra un certificado de cada comunidad y una corrección posterior.
    _crear_apunte(session, b, 30000, date(2025, 12, 31),
                  categoria="ING_INGRESOS", subcategoria="RENTAS_COMUNIDAD")
    original = _crear_apunte(session, a, 20000, date(2025, 2, 1),
                             categoria="ING_INGRESOS", subcategoria="RENTAS_COMUNIDAD")
    correccion = _crear_apunte(session, a, -5000, date(2025, 3, 1),
                               categoria="ING_INGRESOS", subcategoria="RENTAS_COMUNIDAD")
    resultados = _consultar_otras_rentas(session)
    assert [r.inmueble.referencia for r in resultados] == ["PISO-A", "PISO-A", "PISO-B"]
    assert [r.rendimientos_integros for r in resultados] == [20000, -5000, 30000]
    assert [r.cuota_integra for r in resultados] == [4800, -1200, 7200]
    assert original.base == 20000
    assert correccion.base == 5000
    assert correccion.importe_negativo is True

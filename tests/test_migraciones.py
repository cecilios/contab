"""Pruebas de migraciones Alembic sobre una base SQLite con datos."""

import sqlite3
from contextlib import closing, contextmanager

import pytest
from alembic import command

from contab.db_cli import _alembic_config


REVISION_ANTERIOR = "f5ca83656ae0"
REVISION_AMORTIZACIONES = "0e92a52b3451"
REVISION_FACTURAS = "9d7a80e402c3"
REVISION_REPARTO = "b6c1f4e839d2"

TABLAS_NUEVAS = {
    "elemento_amortizable",
    "elemento_amortizable_apunte",
    "amortizacion_elemento",
}


@contextmanager
def _conexion(ruta):
    """Abre exclusivamente la base temporal, con claves ajenas activas."""
    with closing(sqlite3.connect(ruta)) as conexion:
        conexion.execute("PRAGMA foreign_keys = ON")
        with conexion:
            yield conexion


def _insertar(conexion, tabla, **datos):
    """Inserta datos sin depender de los modelos ORM actuales."""
    columnas = ", ".join(datos)
    valores = ", ".join("?" for _ in datos)
    conexion.execute(
        f"INSERT INTO {tabla} ({columnas}) VALUES ({valores})",
        tuple(datos.values()),
    )


def _tablas(conexion):
    return {
        fila[0] for fila in conexion.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' "
            "AND name NOT LIKE 'sqlite_%' AND name != 'alembic_version'"
        )
    }


def _columnas(conexion, tabla):
    return tuple(
        fila[1] for fila in conexion.execute(f"PRAGMA table_info({tabla})")
    )


def _filas(conexion, tabla, columnas):
    proyeccion = ", ".join(f'"{columna}"' for columna in columnas)
    return conexion.execute(
        f"SELECT {proyeccion} FROM {tabla} ORDER BY rowid"
    ).fetchall()


def _claves_ajenas(conexion, tabla):
    # El orden de las declaraciones puede cambiar al reconstruir una tabla.
    return sorted(
        tuple(fila[1:])
        for fila in conexion.execute(f"PRAGMA foreign_key_list({tabla})")
    )


def _indices_unicos(conexion, tabla):
    # Compara las columnas, no los nombres automáticos de SQLite.
    return sorted(
        tuple(columna[2] for columna in conexion.execute(
            f'PRAGMA index_info("{indice[1]}")'
        ))
        for indice in conexion.execute(f"PRAGMA index_list({tabla})")
        if indice[2]
    )


def _capturar_datos(conexion, *, excluir_criterio=False):
    """Captura todos los registros y relaciones del esquema existente."""
    resultado = {}
    for tabla in _tablas(conexion):
        columnas = _columnas(conexion, tabla)
        if excluir_criterio and tabla == "apunte_contable":
            columnas = tuple(c for c in columnas if c != "criterio_reparto")
        resultado[tabla] = (
            columnas,
            _filas(conexion, tabla, columnas),
            _claves_ajenas(conexion, tabla),
            _indices_unicos(conexion, tabla),
        )
    return resultado


def _comprobar_conservacion(conexion, anteriores):
    for tabla, (columnas, filas, claves, indices) in anteriores.items():
        assert _filas(conexion, tabla, columnas) == filas, tabla
        assert _claves_ajenas(conexion, tabla) == claves, tabla
        assert _indices_unicos(conexion, tabla) == indices, tabla


def _comprobar_integridad(conexion):
    assert conexion.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
    assert conexion.execute("PRAGMA foreign_key_check").fetchall() == []


def _poblar_base_anterior(conexion):
    """Simula datos reales antes de las nuevas migraciones."""

    # El usuario tiene un edificio con un local y un contrato.
    datos_inmueble = dict(
        direccion="Calle de prueba", poblacion="Pontevedra",
        provincia="Pontevedra", ruta_documentos="", participacion=10000,
        activo=1,
    )
    _insertar(
        conexion, "inmueble", id=1, tipo="T", referencia="EDIFICIO",
        codigo_facturacion="E1", descripcion="Edificio",
        porcentaje_titular=10000, tipo_derecho="PLENA_PROPIEDAD",
        porcentaje_derecho=10000, fecha_adquisicion="2020-01-01",
        tipo_adquisicion="ONEROSA", importe_adquisicion=20000000,
        gastos_adquisicion=1000000, **datos_inmueble,
    )
    _insertar(
        conexion, "inmueble", id=2, inmueble_padre_id=1, tipo="L",
        referencia="LOCAL-1", codigo_facturacion="L1", descripcion="Local",
        **datos_inmueble,
    )
    _insertar(
        conexion, "contrato", id=1, inmueble_id=2,
        fecha_inicio="2025-01-01", fecha_vencimiento=None,
        genera_factura=1, fecha_inicio_facturacion="2025-01-01",
        fianza=100000, iva_porcentaje=0, retencion_porcentaje=0,
        direccion_facturacion="Calle de prueba",
        poblacion_facturacion="Pontevedra", provincia_facturacion="Pontevedra",
        concepto_factura="Alquiler", destino="Local comercial",
    )
    _insertar(
        conexion, "datos_fiscales_inmueble", id=1, inmueble_id=1,
        ejercicio=2025, valor_catastral=15000000, valor_suelo=5000000,
        valor_construccion=10000000, amortizacion_aplicada=300000,
        anio_revision_catastral=2015,
    )

    # Hay apuntes de los tres tratamientos, tanto con período como sin él.
    casos = [
        (1, 1, "GASTO", "REPERCUTIR", True),
        (2, 2, "GASTO", "REPERCUTIR", False),
        (3, 2, "INGRESO", "CONTABILIZAR", True),
        (4, 2, "GASTO", "CONTABILIZAR", False),
        (5, 2, "GASTO", "FACTURAR", True),
        (6, 2, "GASTO", "FACTURAR", False),
    ]
    for identificador, inmueble, naturaleza, tratamiento, con_periodo in casos:
        _insertar(
            conexion, "apunte_contable", id=identificador,
            inmueble_id=inmueble, fecha="2026-03-15", naturaleza=naturaleza,
            categoria="ING_INGRESOS" if naturaleza == "INGRESO" else "GAS_OTROS",
            concepto=f"Apunte {identificador}", tratamiento=tratamiento,
            periodo_desde="2026-03-01" if con_periodo else None,
            periodo_hasta="2026-03-31" if con_periodo else None,
            dia_hasta_incluido=1 if con_periodo else None,
            nombre_documento="", base=10000, iva_importe=0,
            retencion_importe=0, total=10000,
            tercero_nombre="Tercero de prueba", tercero_nif="",
            referencia_documento=f"DOC-{identificador}", ruta_documento="",
            importe_negativo=0,
        )

    # Se conserva la distribución de un gasto y sus imputaciones a contratos.
    _insertar(
        conexion, "distribucion_apunte", id=1, apunte_id=1, inmueble_id=2,
        participacion=10000, base=10000, iva_importe=0,
        retencion_importe=0, total=10000,
    )
    for identificador, origen in [(1, {"distribucion_apunte_id": 1}),
                                  (2, {"apunte_id": 2})]:
        _insertar(
            conexion, "imputacion_contrato", id=identificador,
            contrato_id=1, importe=10000, base=10000, iva_importe=0,
            retencion_importe=0, asumido_por_propietario=0, **origen,
        )

    # El inquilino ha recibido una solicitud de reembolso de ambos gastos.
    _insertar(
        conexion, "solicitud_reembolso", id=1, contrato_id=1,
        fecha_envio="2026-04-01",
    )
    for identificador, origen in [(1, {"distribucion_apunte_id": 1}),
                                  (2, {"apunte_id": 2})]:
        _insertar(
            conexion, "solicitud_reembolso_linea", id=identificador,
            solicitud_id=1, importe=10000, concepto="Gasto repercutido",
            **origen,
        )

    # El alquiler y el reembolso tienen movimientos ya conciliados.
    for identificador, importe, origen in [
        (1, 10000, {"apunte_id": 3}),
        (2, 20000, {"solicitud_reembolso_id": 1}),
    ]:
        _insertar(
            conexion, "movimiento_previsto", id=identificador,
            inmueble_id=2, contrato_id=1, naturaleza="INGRESO",
            concepto="Cobro", importe_esperado=importe, contraparte="Inquilino",
            estado="CONCILIADO", metodo_conciliacion="INDIVIDUAL", **origen,
        )
        _insertar(
            conexion, "movimiento_bancario", id=identificador,
            fecha="2026-04-03", naturaleza="INGRESO", importe=importe,
            tipo_original="TRANSFERENCIA", descripcion_original="Cobro",
            referencia_bancaria=f"BANCO-{identificador}",
            huella_importacion=f"HUELLA-{identificador}", estado="CONCILIADO",
        )
        _insertar(
            conexion, "conciliacion", id=identificador,
            movimiento_bancario_id=identificador,
            movimiento_previsto_id=identificador, importe_asociado=importe,
            cierra_bancario=1, cierra_previsto=1,
        )

    # Se conserva una factura emitida, su destinatario y sus líneas.
    _insertar(
        conexion, "factura", id=1, contrato_id=1, numero_secuencia=1,
        anio=2026, numero_factura="03/2026L1", referencia_inmueble="LOCAL-1",
        descripcion_inmueble="Local", direccion_facturacion="Calle de prueba",
        poblacion_facturacion="Pontevedra", provincia_facturacion="Pontevedra",
        apunte_contable_id=3, fecha_emision="2026-03-15", periodo="2026-03-01",
        base=10000, iva_porcentaje=0, iva_importe=0,
        retencion_porcentaje=0, retencion_importe=0, total=10000,
        estado="EMITIDA", ruta_pdf="facturas/03-2026L1.pdf",
    )
    _insertar(
        conexion, "factura_destinatario", id=1, factura_id=1,
        orden=1, nombre="Inquilino de prueba", nif="12345678Z",
    )
    _insertar(
        conexion, "factura_linea", id=1, factura_id=1,
        orden=1, concepto="Alquiler", importe=8000,
    )
    _insertar(
        conexion, "factura_linea", id=2, factura_id=1,
        orden=2, concepto="Gasto facturado", importe=2000,
    )
    _insertar(
        conexion, "imputacion_contrato", id=3, apunte_id=5,
        factura_linea_id=2, contrato_id=1, importe=2000, base=2000,
        iva_importe=0, retencion_importe=0, asumido_por_propietario=0,
    )


@pytest.fixture
def base_migracion(tmp_path, monkeypatch):
    ruta = tmp_path / "migracion.sqlite"

    # La configuración real de Contab no se consulta ni se modifica.
    monkeypatch.setattr(
        "contab.config.cargar_bases_datos",
        lambda: {"PRUEBA": f"sqlite:///{ruta}"},
    )
    configuracion = _alembic_config("PRUEBA")
    command.upgrade(configuracion, REVISION_ANTERIOR)

    with _conexion(ruta) as conexion:
        _poblar_base_anterior(conexion)
        _comprobar_integridad(conexion)

    return configuracion, ruta


def _registrar_amortizacion(conexion):
    _insertar(
        conexion, "elemento_amortizable", id=1, inmueble_id=2,
        tipo="BIEN_MUEBLE", concepto="Frigorífico",
        fecha_adquisicion="2026-03-15", fecha_inicio_amortizacion="2026-03-15",
        coste=10000, porcentaje_amortizacion=1000,
    )
    _insertar(
        conexion, "elemento_amortizable_apunte", elemento_id=1, apunte_id=4,
    )
    _insertar(
        conexion, "amortizacion_elemento", id=1, elemento_id=1,
        ejercicio=2026, importe=500,
    )
    conexion.execute(
        "UPDATE apunte_contable SET clasificacion_fiscal_irpf = 'BIENES_MUEBLES' "
        "WHERE id = 4"
    )


def _registrar_factura_negativa(conexion):
    conexion.execute(
        "UPDATE factura SET base=-20000, iva_porcentaje=2100, "
        "iva_importe=-4200, retencion_porcentaje=1900, "
        "retencion_importe=-3800, total=-20400 WHERE id=1"
    )


def test_base_anterior_poblada(base_migracion):
    """Verifica que los datos de partida son válidos sin las nuevas revisiones."""
    _, ruta = base_migracion
    with _conexion(ruta) as conexion:
        assert conexion.execute("SELECT version_num FROM alembic_version").fetchone() == (
            REVISION_ANTERIOR,
        )
        assert conexion.execute("SELECT COUNT(*) FROM apunte_contable").fetchone() == (6,)
        assert conexion.execute("SELECT COUNT(*) FROM conciliacion").fetchone() == (2,)
        assert "criterio_reparto" not in _columnas(conexion, "apunte_contable")
        assert not (_tablas(conexion) & TABLAS_NUEVAS)
        _comprobar_integridad(conexion)


def test_upgrade_conjunto_conserva_datos(base_migracion):
    configuracion, ruta = base_migracion

    # Se captura la información anterior y se ejecutan las tres revisiones.
    with _conexion(ruta) as conexion:
        anteriores = _capturar_datos(conexion)

    command.upgrade(configuracion, REVISION_REPARTO)

    # Se comprueban todos los registros anteriores, sus relaciones y los nuevos campos.
    with _conexion(ruta) as conexion:
        _comprobar_conservacion(conexion, anteriores)
        assert TABLAS_NUEVAS <= _tablas(conexion)
        assert "clasificacion_fiscal_irpf" in _columnas(conexion, "apunte_contable")
        for tabla in TABLAS_NUEVAS:
            assert conexion.execute(f"SELECT COUNT(*) FROM {tabla}").fetchone() == (0,)
        assert conexion.execute(
            "SELECT id, criterio_reparto, clasificacion_fiscal_irpf "
            "FROM apunte_contable ORDER BY id"
        ).fetchall() == [
            (1, "PERIODO", None), (2, "FECHA", None),
            (3, None, None), (4, None, None),
            (5, None, None), (6, None, None),
        ]
        _comprobar_integridad(conexion)


def test_upgrade_reparto_aplica_restricciones(base_migracion):
    configuracion, ruta = base_migracion
    command.upgrade(configuracion, REVISION_REPARTO)

    with _conexion(ruta) as conexion:
        # Se comprueba que las restricciones existen en la base migrada, no solo en el ORM.
        for apunte, criterio in [(1, None), (1, "OTRO"), (2, "PERIODO"),
                                 (3, "FECHA"), (4, "PERIODO"), (5, "FECHA")]:
            with pytest.raises(sqlite3.IntegrityError, match="ck_apunte_contable_criterio_reparto"):
                conexion.execute(
                    "UPDATE apunte_contable SET criterio_reparto=? WHERE id=?",
                    (criterio, apunte),
                )

        # FECHA debe ser válido aunque el apunte tenga período.
        conexion.execute("UPDATE apunte_contable SET criterio_reparto='FECHA' WHERE id=1")

        _comprobar_integridad(conexion)


def test_upgrade_facturas_aplica_restricciones(base_migracion):
    configuracion, ruta = base_migracion
    command.upgrade(configuracion, REVISION_FACTURAS)

    with _conexion(ruta) as conexion:
        # El esquema admite importes negativos de factura, pero no tipos fiscales negativos.
        _registrar_factura_negativa(conexion)
        assert conexion.execute("SELECT base, iva_importe, retencion_importe, total FROM factura").fetchone() == (
            -20000, -4200, -3800, -20400,
        )
        for campo in ["iva_porcentaje", "retencion_porcentaje"]:
            with pytest.raises(sqlite3.IntegrityError):
                conexion.execute(f"UPDATE factura SET {campo}=-1 WHERE id=1")

        _comprobar_integridad(conexion)


def test_upgrade_amortizaciones_aplica_restricciones(base_migracion):
    configuracion, ruta = base_migracion
    command.upgrade(configuracion, REVISION_AMORTIZACIONES)

    with _conexion(ruta) as conexion:
        # Se registran datos amortizables y se comprueban unicidad e integridad referencial.
        _registrar_amortizacion(conexion)
        with pytest.raises(sqlite3.IntegrityError):
            _insertar(conexion, "elemento_amortizable_apunte", elemento_id=1, apunte_id=4)
        with pytest.raises(sqlite3.IntegrityError):
            _insertar(conexion, "elemento_amortizable_apunte", elemento_id=1, apunte_id=999)
        with pytest.raises(sqlite3.IntegrityError):
            _insertar(conexion, "amortizacion_elemento", elemento_id=1, ejercicio=2026, importe=500)
        with pytest.raises(sqlite3.IntegrityError):
            conexion.execute("UPDATE elemento_amortizable SET coste=-1 WHERE id=1")
        _comprobar_integridad(conexion)


def test_downgrade_criterio_conserva_resto_de_datos(base_migracion):
    configuracion, ruta = base_migracion
    command.upgrade(configuracion, REVISION_REPARTO)

    # Tras actualizar, se registran nuevos datos de amortización y clasificación fiscal.
    with _conexion(ruta) as conexion:
        _registrar_amortizacion(conexion)
        _registrar_factura_negativa(conexion)
        anteriores = _capturar_datos(conexion, excluir_criterio=True)

    # Se revierte solo la revisión del criterio de reparto.
    command.downgrade(configuracion, REVISION_FACTURAS)

    with _conexion(ruta) as conexion:
        assert "criterio_reparto" not in _columnas(conexion, "apunte_contable")
        assert "clasificacion_fiscal_irpf" in _columnas(conexion, "apunte_contable")
        _comprobar_conservacion(conexion, anteriores)
        assert TABLAS_NUEVAS <= _tablas(conexion)
        _comprobar_integridad(conexion)

    # Una segunda actualización recupera los criterios implícitos y conserva el resto.
    command.upgrade(configuracion, REVISION_REPARTO)
    with _conexion(ruta) as conexion:
        _comprobar_conservacion(conexion, anteriores)
        assert conexion.execute(
            "SELECT criterio_reparto FROM apunte_contable ORDER BY id"
        ).fetchall() == [("PERIODO",), ("FECHA",), (None,), (None,), (None,), (None,)]
        _comprobar_integridad(conexion)


def test_downgrade_completo_conserva_datos_anteriores(base_migracion):
    configuracion, ruta = base_migracion

    # Se actualiza y revierte sin haber utilizado las nuevas funcionalidades.
    with _conexion(ruta) as conexion:
        anteriores = _capturar_datos(conexion)
    command.upgrade(configuracion, REVISION_REPARTO)
    command.downgrade(configuracion, REVISION_ANTERIOR)

    with _conexion(ruta) as conexion:
        assert _capturar_datos(conexion) == anteriores
        assert conexion.execute("SELECT version_num FROM alembic_version").fetchone() == (
            REVISION_ANTERIOR,
        )
        for campo in ["base", "iva_importe", "retencion_importe", "total"]:
            with pytest.raises(sqlite3.IntegrityError):
                conexion.execute(f"UPDATE factura SET {campo}=-1 WHERE id=1")
        _comprobar_integridad(conexion)

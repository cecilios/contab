"""Pruebas de las rutas web del módulo de informes."""

import pytest
import re

from datetime import date
from html import unescape
from io import BytesIO
from openpyxl import load_workbook
from urllib.parse import parse_qs, urlsplit

from contab.app import create_app
from contab.config import (
    CategoriaContable,
    SubcategoriaContable,
)
from contab.database import Base
from contab.models import (
    ApunteContable,
    DatosFiscalesInmueble,
    DistribucionApunte,
    Contrato,
    ContratoInquilino,
    Inmueble,
    Inquilino,
)



def _crear_app_test():
    """Crea una aplicación aislada para las pruebas."""
    app = create_app(
        databases={
            "test": "sqlite:///:memory:",
        },
        secret_key="test-secret-key",
    )

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    Base.metadata.create_all(
        session_factory.kw["bind"]
    )

    return app


def _crear_inmueble_prueba(**datos) -> Inmueble:
    """Construye un inmueble válido para las pruebas."""

    propiedad = {
        "porcentaje_titular": 10000,
        "tipo_derecho": "PLENA_PROPIEDAD",
        "porcentaje_derecho": 10000,
        "fecha_adquisicion": date(2020, 1, 1),
        "tipo_adquisicion": "ONEROSA",
        "importe_adquisicion": 0,
        "gastos_adquisicion": 0,
        "fecha_transmision": None,
    }

    return Inmueble(**{**propiedad, **datos})


def _crear_categorias_detalle() -> dict[str, CategoriaContable]:
    """Construye el plan contable para las pruebas del detalle."""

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
            ),
        ),
        "ING_ALQUILERES": CategoriaContable(
            codigo="ING_ALQUILERES",
            codigo_contable="00",
            naturaleza="INGRESO",
            nombre="Alquileres",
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
    }


def _extraer_filas_detalle(html: str) -> list[list[str]]:
    """Extrae el contenido textual de las filas de una tabla HTML."""

    filas = []

    for fila in re.findall(
        r"<tr\b[^>]*>(.*?)</tr>",
        html,
        flags=re.DOTALL,
    ):
        celdas = re.findall(
            r"<t[dh]\b[^>]*>(.*?)</t[dh]>",
            fila,
            flags=re.DOTALL,
        )

        filas.append([
            " ".join(
                re.sub(r"<[^>]+>", "", celda).split()
            )
            for celda in celdas
        ])

    return filas


def _fila_exportacion_detalle(
    hoja,
    concepto: str,
) -> int:
    """Localiza una fila por su concepto o etiqueta."""

    filas = [
        fila[0].row
        for fila in hoja.iter_rows(
            min_col=1,
            max_col=2,
        )
        if any(
            celda.value == concepto
            for celda in fila
        )
    ]

    assert len(filas) == 1

    return filas[0]


def _extraer_enlace_exportacion_detalle(
    html: str,
) -> str | None:
    """Obtiene el enlace de exportación del informe consultado."""

    for enlace in re.findall(
        r'<a\b[^>]*\bhref="([^"]+)"[^>]*>',
        html,
    ):
        enlace = unescape(enlace)
        partes = urlsplit(enlace)

        if partes.path != "/informes/detalle-ingresos-gastos":
            continue

        parametros = parse_qs(partes.query)

        if parametros.get("exportar") == ["xlsx"]:
            return enlace

    return None


def _extraer_enlace_exportacion_irpf(
    html: str,
) -> str | None:
    """Obtiene el enlace de exportación del informe IRPF."""

    for enlace in re.findall(
        r'<a\b[^>]*\bhref="([^"]+)"[^>]*>',
        html,
    ):
        enlace = unescape(enlace)
        partes = urlsplit(enlace)

        if partes.path != "/informes/irpf":
            continue

        parametros = parse_qs(partes.query)

        if parametros.get("exportar") == ["xlsx"]:
            return enlace

    return None


def _celda_dato_irpf_xlsx(
    hoja,
    etiqueta: str,
):
    """Localiza la celda que contiene el valor de un dato."""

    coincidencias = [
        celda
        for fila in hoja.iter_rows()
        for celda in fila
        if celda.value == etiqueta
    ]

    assert len(coincidencias) == 1

    celda = coincidencias[0]

    columna = celda.column

    # Si la etiqueta ocupa varias columnas combinadas,
    # el valor se encuentra después de ellas.
    for rango in hoja.merged_cells.ranges:
        if celda.coordinate in rango:
            columna = rango.max_col
            break

    return hoja.cell(
        celda.row,
        columna + 1,
    )


def _fila_resumen_irpf_xlsx(
    hoja,
    concepto: str,
) -> int:
    """Localiza una fila dentro del resumen fiscal."""

    inicio = next(
        fila[0].row
        for fila in hoja.iter_rows(
            min_col=1,
            max_col=1,
        )
        if fila[0].value == "Resumen IRPF"
    )

    for fila in hoja.iter_rows(
        min_row=inicio + 1,
        min_col=1,
        max_col=1,
    ):
        if fila[0].value == concepto:
            return fila[0].row

    pytest.fail(
        f"No se encuentra el concepto {concepto!r} "
        "en el resumen IRPF."
    )




@pytest.fixture
def consulta_detalle_chf(monkeypatch):
    """Prepara una contabilidad para las pruebas de conversión."""

    app = _crear_app_test()

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    monkeypatch.setattr(
        "contab.informes.routes.cargar_categorias_contables",
        _crear_categorias_detalle,
    )

    with session_factory() as session:
        # El usuario dispone de un inmueble alquilado.
        inmueble = _crear_inmueble_prueba(
            referencia="LOCAL-CHF",
            tipo="L",
            codigo_facturacion="LC",
            descripcion="Local comercial",
            direccion="Calle Mayor",
            poblacion="Pontevedra",
            provincia="Pontevedra",
        )

        session.add(inmueble)

        datos = [
            (
                date(2026, 1, 5),
                "INGRESO",
                "ING_ALQUILERES",
                None,
                "Alquiler enero",
                123456,
            ),
            (
                date(2026, 2, 10),
                "GASTO",
                "GAS_COMUNIDAD",
                None,
                "Comunidad febrero",
                12000,
            ),
            (
                date(2026, 3, 10),
                "GASTO",
                "GAS_TRIBUTOS",
                "IBI",
                "Primer recibo IBI",
                1010,
            ),
            (
                date(2026, 4, 10),
                "GASTO",
                "GAS_TRIBUTOS",
                "IBI",
                "Segundo recibo IBI",
                1010,
            ),
            (
                date(2026, 5, 10),
                "GASTO",
                "GAS_TRIBUTOS",
                "IBI",
                "Tercer recibo IBI",
                1010,
            ),
            (
                date(2026, 6, 10),
                "GASTO",
                "GAS_TRIBUTOS",
                "TRU",
                "Devolución tasa de residuos",
                -2000,
            ),
        ]

        # El usuario registra los ingresos, gastos y devoluciones.
        for (
            fecha,
            naturaleza,
            categoria,
            subcategoria,
            concepto,
            importe,
        ) in datos:
            apunte = ApunteContable(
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

            session.add(apunte)

        session.commit()

        inmueble_id = inmueble.id

    client = app.test_client()
    client.post("/", data={"database": "test"})

    parametros = {
        "anio": 2026,
        "inmueble_id": inmueble_id,
    }

    return client, parametros


@pytest.fixture
def consulta_detalle_todos(monkeypatch):
    """Prepara varios inmuebles para la exportación conjunta."""

    app = _crear_app_test()

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    monkeypatch.setattr(
        "contab.informes.routes.cargar_categorias_contables",
        _crear_categorias_detalle,
    )

    with session_factory() as session:
        # El usuario dispone de tres inmuebles,
        # uno de ellos inactivo.
        local = _crear_inmueble_prueba(
            referencia="B-LOCAL",
            tipo="L",
            codigo_facturacion="BL",
            descripcion="Local comercial",
            direccion="Calle Mayor",
            poblacion="Pontevedra",
            provincia="Pontevedra",
        )

        garaje = _crear_inmueble_prueba(
            referencia="C-GARAJE",
            tipo="P",
            codigo_facturacion="CG",
            descripcion="Plaza de garaje",
            direccion="Calle Mayor",
            poblacion="Pontevedra",
            provincia="Pontevedra",
        )

        piso = _crear_inmueble_prueba(
            referencia="A-PISO",
            tipo="P",
            codigo_facturacion="AP",
            descripcion="Vivienda histórica",
            direccion="Calle Mayor",
            poblacion="Pontevedra",
            provincia="Pontevedra",
            activo=False,
        )

        session.add_all([
            local,
            garaje,
            piso,
        ])

        session.flush()

        datos = [
            (
                local,
                date(2026, 1, 5),
                "INGRESO",
                "ING_ALQUILERES",
                "Alquiler del local",
                100000,
            ),
            (
                local,
                date(2026, 2, 10),
                "GASTO",
                "GAS_COMUNIDAD",
                "Comunidad del local",
                12000,
            ),
            (
                piso,
                date(2026, 3, 10),
                "GASTO",
                "GAS_COMUNIDAD",
                "Comunidad del piso",
                15000,
            ),
            (
                local,
                date(2025, 1, 5),
                "INGRESO",
                "ING_ALQUILERES",
                "Alquiler del ejercicio anterior",
                90000,
            ),
        ]

        # El usuario registra los apuntes de los inmuebles.
        for (
            inmueble,
            fecha,
            naturaleza,
            categoria,
            concepto,
            importe,
        ) in datos:
            apunte = ApunteContable(
                inmueble=inmueble,
                fecha=fecha,
                naturaleza=naturaleza,
                categoria=categoria,
                concepto=concepto,
                base=importe,
                iva_importe=0,
                retencion_importe=0,
                total=importe,
                tratamiento="CONTABILIZAR",
            )

            session.add(apunte)

        session.commit()

        identificadores = {
            inmueble.referencia: inmueble.id
            for inmueble in (local, garaje, piso)
        }

    client = app.test_client()
    client.post("/", data={"database": "test"})

    return client, identificadores


def _crear_contrato_prueba_irpf(
    inmueble: Inmueble,
    inicio: date,
    fin: date | None,
    nif: str,
) -> Contrato:
    """Construye un contrato válido para el informe IRPF."""

    return Contrato(
        inmueble=inmueble,
        fecha_inicio=inicio,
        fecha_fin=fin,
        fecha_vencimiento=date(2030, 12, 31),
        genera_factura=(inmueble.tipo == "L"),
        fecha_inicio_facturacion=inicio,
        fianza=0,
        direccion_facturacion="",
        poblacion_facturacion="",
        provincia_facturacion="",
        concepto_factura="",
        titulares=[
            ContratoInquilino(
                orden=1,
                inquilino=Inquilino(
                    nombre="Inquilino de prueba",
                    nif=nif,
                ),
            ),
        ],
    )


@pytest.fixture
def consulta_irpf(monkeypatch, tmp_path):
    """Prepara inmuebles independientes y subdivididos."""

    ruta_config = tmp_path / "contab.ini"

    ruta_config.write_text(
        """
[categorias_contables]
ING_INGRESOS = INGRESO | 00 | Ingresos
GAS_COMUNIDAD = GASTO | 02 | Comunidad
GAS_TRIBUTOS = GASTO | 07 | Tributos y tasas
GAS_SERVICIOS = GASTO | 05 | Servicios
GAS_INVERSIONES = GASTO | 08 | Inversiones
GAS_SERVICIOS_PERSONALES = GASTO | 09 | Servicios personales
GAS_REPARACIONES = GASTO | 10 | Reparaciones

[subcategorias_contables]
ING_INGRESOS.ALQUILERES = 01 | Alquileres
ING_INGRESOS.RENTAS_COMUNIDAD = 02 | Rentas de la comunidad
GAS_TRIBUTOS.IBI = 01 | Impuesto sobre Bienes Inmuebles
GAS_TRIBUTOS.TRU = 02 | Tasa de residuos

[clasificacion_fiscal_irpf]
COMUNIDAD = Comunidad | DEDUCIR | GAS_COMUNIDAD
TRIBUTOS = Tributos y tasas | DEDUCIR | GAS_TRIBUTOS
MEJORAS = Inversiones y mejoras | AMORTIZAR | GAS_INVERSIONES
REVISION = Gastos pendientes de revisión | REVISAR | GAS_SERVICIOS
SERVICIOS_PERSONALES = Servicios personales de terceros | DEDUCIR | GAS_SERVICIOS_PERSONALES
REPARACIONES = Reparación y conservación | DEDUCIR | GAS_REPARACIONES
""".strip(),
        encoding="utf-8",
    )

    monkeypatch.setenv(
        "CONTAB_CONFIG",
        str(ruta_config),
    )

    app = _crear_app_test()

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        # El usuario dispone de un piso independiente.
        piso = _crear_inmueble_prueba(
            referencia="IRPF-PISO",
            tipo="P",
            codigo_facturacion="IP",
            descripcion="Piso alquilado",
            direccion="Calle del Piso, 10",
            poblacion="Madrid",
            provincia="Madrid",
            ref_catastral="1234567VK4713A0001AB",
        )

        # Conserva también un inmueble inactivo.
        garaje = _crear_inmueble_prueba(
            referencia="IRPF-GARAJE",
            tipo="G",
            codigo_facturacion="IG",
            descripcion="Garaje antiguo",
            direccion="Calle del Garaje, 20",
            poblacion="Madrid",
            provincia="Madrid",
            activo=False,
        )

        # El usuario dispone de un inmueble subdividido.
        padre = _crear_inmueble_prueba(
            referencia="IRPF-PADRE",
            tipo="T",
            codigo_facturacion="IT",
            descripcion="Inmueble subdividido",
            direccion="Calle del Local, 30",
            poblacion="Madrid",
            provincia="Madrid",
        )

        session.add_all([piso, garaje, padre])
        session.flush()

        # El inmueble subdividido contiene dos locales.
        hijos = []

        for numero, participacion in (
            (1, 4000),
            (2, 6000),
        ):
            hijo = _crear_inmueble_prueba(
                referencia=f"IRPF-HIJO-{numero}",
                tipo="L",
                codigo_facturacion=f"IH{numero}",
                descripcion=f"Local {numero}",
                direccion="Calle del Local, 30",
                poblacion="Madrid",
                provincia="Madrid",
                inmueble_padre_id=padre.id,
                participacion=participacion,
                porcentaje_titular=None,
                tipo_derecho=None,
                porcentaje_derecho=None,
                fecha_adquisicion=None,
                tipo_adquisicion=None,
                importe_adquisicion=None,
                gastos_adquisicion=None,
                fecha_transmision=None,
            )

            hijos.append(hijo)

        session.add_all(hijos)

        # Los inmuebles disponen de contratos
        # durante el ejercicio consultado.
        for numero, unidad in enumerate(
            [piso, garaje, *hijos],
            start=1,
        ):
            inicio = (
                date(2025, 1, 1)
                if unidad is hijos[0]
                else date(2025, 2, 1)
            )

            contrato = _crear_contrato_prueba_irpf(
                unidad,
                inicio,
                date(2025, 12, 31),
                f"NIF-IRPF-{numero}",
            )

            session.add(contrato)

            # El usuario ha contabilizado los ingresos
            # correspondientes a este contrato.
            base = 1200000

            iva = (
                252000
                if unidad.tipo in ("L", "G")
                else 0
            )

            retencion = (
                228000
                if unidad.tipo == "L"
                else 0
            )

            apunte = ApunteContable(
                inmueble=unidad,
                fecha=date(2025, 2, 1),
                naturaleza="INGRESO",
                categoria="ING_INGRESOS",
                subcategoria="ALQUILERES",
                concepto="Alquiler de prueba",
                base=base,
                iva_importe=iva,
                retencion_importe=retencion,
                total=base + iva - retencion,
                tratamiento="CONTABILIZAR",
            )

            session.add(apunte)

        session.commit()

        identificadores = {
            inmueble.referencia: inmueble.id
            for inmueble in [piso, garaje, padre, *hijos]
        }

    client = app.test_client()
    client.post("/", data={"database": "test"})

    return client, identificadores




def test_indice_de_informes() -> None:
    """Comprueba que aparecen los informes vigentes."""

    app = _crear_app_test()
    client = app.test_client()

    client.post(
        "/",
        data={"database": "test"},
    )

    response = client.get("/informes/")

    assert response.status_code == 200
    assert "Informes" in response.text

    assert "Ingresos y gastos del año" in response.text
    assert 'href="/informes/ingresos-gastos-anuales"' in response.text

    assert "Detalle de ingresos y gastos" in response.text
    assert 'href="/informes/detalle-ingresos-gastos"' in response.text

    assert "IVA. Resumen anual" in response.text
    assert 'href="/informes/iva-resumen-anual"' in response.text


def test_pantalla_resumen_anual_iva():
    """Consulta el resumen en HTML"""

    app = _crear_app_test()
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = _crear_inmueble_prueba(
            referencia="PISO-IVA",
            tipo="P",
            codigo_facturacion="PI",
            descripcion="Piso de prueba",
            direccion="Dirección",
            poblacion="Pontevedra",
            provincia="Pontevedra",
        )

        contrato = Contrato(
            inmueble=inmueble,
            fecha_inicio=date(2026, 1, 1),
            fecha_vencimiento=date(2030, 12, 31),
            genera_factura=False,
            fecha_inicio_facturacion=date(2026, 1, 1),
            fianza=0,
            direccion_facturacion="",
            poblacion_facturacion="",
            provincia_facturacion="",
            concepto_factura="",
        )

        apunte = ApunteContable(
            inmueble=inmueble,
            fecha=date(2026, 1, 5),
            naturaleza="INGRESO",
            categoria="ING_ALQUILER",
            concepto="Alquiler enero",
            base=80000,
            iva_importe=0,
            retencion_importe=0,
            total=80000,
            tratamiento="CONTABILIZAR",
            nombre_documento="Ingreso enero.pdf",
        )

        session.add_all([inmueble, contrato, apunte])
        session.commit()

    client = app.test_client()
    client.post("/", data={"database": "test"})

    # El usuario consulta el resumen con IRPF estimado del 25 %.
    response = client.get(
        "/informes/iva-resumen-anual",
        query_string={
            "anio": "2026",
            "porcentaje_irpf_estimado": "25,00",
        },
    )

    assert response.status_code == 200
    assert response.mimetype == "text/html"

    assert "IVA. Resumen anual" in response.text
    assert "PISO-IVA" in response.text
    assert "1T - Pisos y otros" in response.text
    assert "Hacienda (25,00%)" in response.text

    # 800 euros de ingreso, 200 de impuesto estimado
    # y 600 de rendimiento neto.
    assert "800,00" in response.text
    assert "200,00" in response.text
    assert "600,00" in response.text

    for trimestre in range(1, 5):
        assert f"Totales {trimestre}T" in response.text

    assert "Totales del año 2026" in response.text
    assert "window.print()" in response.text
    assert 'name="anio"' in response.text
    assert 'name="porcentaje_irpf_estimado"' in response.text

    assert "Retención/Hacienda." in response.text
    assert "Retención/Hacienda - IVA" not in response.text


def test_pantalla_resumen_anual_iva_rechaza_parametros_invalidos():
    """La consulta HTML no acepta años ni porcentajes inválidos."""

    app = _crear_app_test()
    client = app.test_client()
    client.post("/", data={"database": "test"})

    response = client.get(
        "/informes/iva-resumen-anual",
        query_string={
            "anio": "2026",
            "porcentaje_irpf_estimado": "abc",
        },
    )

    assert response.status_code == 400


def test_resumen_iva_aplica_criterio_hacienda():
    """La casilla cambia la base de la estimación."""

    app = _crear_app_test()
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        piso = _crear_inmueble_prueba(
            referencia="PISO-PRUEBA",
            tipo="P",
            codigo_facturacion="PP",
            descripcion="Piso de prueba",
            direccion="Dirección",
            poblacion="Pontevedra",
            provincia="Pontevedra",
        )

        ingreso = ApunteContable(
            inmueble=piso,
            fecha=date(2026, 1, 5),
            naturaleza="INGRESO",
            categoria="ING_ALQUILER",
            concepto="Alquiler",
            base=80000,
            iva_importe=0,
            retencion_importe=0,
            total=80000,
            tratamiento="CONTABILIZAR",
        )

        gasto = ApunteContable(
            inmueble=piso,
            fecha=date(2026, 2, 5),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Comunidad",
            base=20000,
            iva_importe=0,
            retencion_importe=0,
            total=20000,
            tratamiento="CONTABILIZAR",
        )

        session.add_all([piso, ingreso, gasto])
        session.commit()

    client = app.test_client()
    client.post("/", data={"database": "test"})

    ruta = "/informes/iva-resumen-anual"

    # Con gastos descontados:
    # (800 - 200) * 25 % = 150 de Hacienda.
    con_descuento = client.get(
        ruta,
        query_string={
            "anio": "2026",
            "porcentaje_irpf_estimado": "25,00",
            "descontar_gastos": "1",
        },
    )

    assert con_descuento.status_code == 200
    assert "PISO-PRUEBA" in con_descuento.text
    assert "150,00" in con_descuento.text
    assert "450,00" in con_descuento.text

    # Sin descontar gastos:
    # 800 * 25 % = 200 de Hacienda.
    sin_descuento = client.get(
        ruta,
        query_string={
            "anio": "2026",
            "porcentaje_irpf_estimado": "25,00",
        },
    )

    assert sin_descuento.status_code == 200
    assert "PISO-PRUEBA" in sin_descuento.text
    assert "200,00" in sin_descuento.text
    assert "400,00" in sin_descuento.text

    # La primera visita utiliza el criterio predeterminado.
    inicial = client.get(ruta)

    assert inicial.status_code == 200
    assert 'name="descontar_gastos"' in inicial.text
    assert "checked" in inicial.text


def test_exportar_resumen_anual_iva_xlsx():
    """La pantalla permite descargar el resumen en XLSX."""

    from openpyxl import load_workbook

    app = _crear_app_test()
    client = app.test_client()

    client.post(
        "/",
        data={"database": "test"},
    )

    response = client.get(
        "/informes/iva-resumen-anual",
        query_string={
            "anio": "2026",
            "porcentaje_irpf_estimado": "25,00",
            "descontar_gastos": "1",
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    assert (
        "iva-resumen-anual-2026.xlsx"
        in response.headers["Content-Disposition"]
    )

    libro = load_workbook(BytesIO(response.data))
    hoja = libro["Resumen anual IVA"]

    assert hoja["A1"].value == "Resumen del año 2026"

    assert any(
        hoja.cell(fila, 1).value == "Totales del año 2026"
        for fila in range(1, hoja.max_row + 1)
    )



@pytest.mark.parametrize("anio", [2025, 2026])
def test_pantalla_ingresos_gastos_anuales(
    monkeypatch, anio,
) -> None:
    """Muestra apuntes, totales y ejercicio de un inmueble."""

    app = _crear_app_test()
    session_factory = app.extensions["contab_databases"]["test"]

    categorias = {
        "GAS_COMUNIDAD": CategoriaContable(
            codigo="GAS_COMUNIDAD",
            naturaleza="GASTO",
            nombre="De comunidad",
            activa=True,
            subcategorias=(),
        ),
    }

    monkeypatch.setattr(
        "contab.informes.routes.cargar_categorias_contables",
        lambda: categorias,
    )

    with session_factory() as session:

        # El usuario registra un inmueble.
        inmueble = _crear_inmueble_prueba(
            referencia="LOCAL-1",
            tipo="L",
            codigo_facturacion="L1",
            descripcion="Local comercial",
            direccion="Calle Mayor",
            poblacion="Pontevedra",
            provincia="Pontevedra",
        )

        # Contabiliza un gasto de comunidad del ejercicio.
        gasto = ApunteContable(
            inmueble=inmueble,
            fecha=date(anio, 4, 10),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Comunidad abril",
            base=4350,
            iva_importe=0,
            retencion_importe=0,
            total=4350,
            tratamiento="CONTABILIZAR",
            nombre_documento="Comunidad.pdf",
        )

        session.add_all([inmueble, gasto])
        session.commit()
        inmueble_id = inmueble.id

    client = app.test_client()
    client.post("/", data={"database": "test"})

    # El usuario consulta el informe de un ejercicio concreto.
    response = client.get(
        "/informes/ingresos-gastos-anuales",
        query_string={
            "inmueble_id": inmueble_id,
            "anio": anio,
        },
    )

    assert response.status_code == 200
    html = response.text

    # El título identifica el ejercicio y no se oculta
    # al imprimir.
    assert re.search(
        rf"<h1>\s*Ingresos y gastos del año {anio}\s*</h1>",
        html,
    )

    assert "Comunidad abril" in html
    assert "De comunidad" in html
    assert "43,50" in html

    # Los cuatro trimestres y sus respectivos totales
    # identifican el ejercicio.
    for trimestre in range(1, 5):
        assert f"<h3>{trimestre}T {anio}</h3>" in html
        assert html.count(
            f"Totales {trimestre}T {anio}"
        ) == 2

    # Encabezado y dos filas de totales anuales.
    assert html.count(f"Totales del año {anio}") == 3

    assert "Imprimir" in html


def test_ingresos_gastos_todos_sin_pantalla() -> None:
    """La opción Todos no construye el informe conjunto."""

    app = _crear_app_test()
    client = app.test_client()
    client.post("/", data={"database": "test"})

    response = client.get(
        "/informes/ingresos-gastos-anuales",
        query_string={
            "inmueble_id": "todos",
            "anio": 2026,
        },
    )

    assert response.status_code == 200
    assert "no se muestra en pantalla" in response.text
    assert "una hoja por cada inmueble" in response.text
    assert "Totales del año" not in response.text


def test_exportar_ingresos_gastos_todos_incluye_inmuebles_t(
    monkeypatch,
) -> None:
    """Exporta todos los inmuebles en hojas independientes."""

    from openpyxl import load_workbook

    app = _crear_app_test()
    session_factory = app.extensions["contab_databases"]["test"]

    monkeypatch.setattr(
        "contab.informes.routes.cargar_categorias_contables",
        lambda: {},
    )

    with session_factory() as session:
        edificio = _crear_inmueble_prueba(
            referencia="EDIFICIO",
            tipo="T",
            codigo_facturacion="ED",
            descripcion="Edificio",
            direccion="Dirección edificio",
            poblacion="Pontevedra",
            provincia="Pontevedra",
        )

        local = _crear_inmueble_prueba(
            referencia="LOCAL-1",
            tipo="L",
            codigo_facturacion="L1",
            descripcion="Local",
            direccion="Dirección local",
            poblacion="Pontevedra",
            provincia="Pontevedra",
            activo=False,
        )

        session.add_all([edificio, local])
        session.commit()

    client = app.test_client()
    client.post("/", data={"database": "test"})

    response = client.get(
        "/informes/ingresos-gastos-anuales",
        query_string={
            "inmueble_id": "todos",
            "anio": 2026,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200
    assert "spreadsheetml.sheet" in response.content_type

    libro = load_workbook(BytesIO(response.data))

    assert libro.sheetnames == [
        "EDIFICIO",
        "LOCAL-1",
    ]

    assert "Ingresos y gastos del año" in (
        libro["EDIFICIO"]["A1"].value
    )
    assert "Ingresos y gastos del año" in (
        libro["LOCAL-1"]["A1"].value
    )


def test_indice_informes_enlaza_resumen_contratos():
    """El resumen económico está disponible en Informes."""

    app = _crear_app_test()
    client = app.test_client()

    # El usuario selecciona la base de datos.
    client.post("/", data={"database": "test"})

    # Abre el índice de informes.
    response = client.get("/informes/")

    assert response.status_code == 200
    assert "Resumen económico de contratos" in response.text
    assert 'href="/contratos/resumen"' in response.text


def test_indice_informes_enlaza_irpf():
    """El informe anual de IRPF está disponible en Informes."""

    app = _crear_app_test()
    client = app.test_client()

    client.post("/", data={"database": "test"})

    response = client.get("/informes/")

    assert response.status_code == 200
    assert "IRPF. Informe anual" in response.text
    assert 'href="/informes/irpf"' in response.text


def test_irnr_cabecera_y_valores_iniciales():
    app = _crear_app_test()
    client = app.test_client()
    client.post('/', data={'database': 'test'})

    response = client.get('/informes/irnr')

    assert response.status_code == 200
    assert 'IRNR. Modelo 210' in response.text
    assert 'name="anio"' in response.text
    assert 'name="tipo_gravamen"' in response.text
    assert 'name="tipo_imputacion"' in response.text
    assert f'value="{date.today().year}" selected' in response.text
    assert 'value="2400" selected' in response.text
    assert 'value="110" selected' in response.text
    assert 'window.print()' in response.text
    assert 'name="trimestre"' not in response.text
    assert 'name="descontar_gastos"' not in response.text
    assert 'Ejercicio en curso' in response.text
    assert 'No hay declaraciones' in response.text
    assert 'Otras rentas inmobiliarias' not in response.text


def test_irnr_rechaza_parametros_invalidos():
    app = _crear_app_test()
    client = app.test_client()
    client.post('/', data={'database': 'test'})

    for parametros in (
        {'anio': 'abc'},
        {'anio': '2023'},
        {'anio': str(date.today().year + 1)},
        {'tipo_gravamen': 'abc'},
        {'tipo_gravamen': '2500'},
        {'tipo_imputacion': 'abc'},
        {'tipo_imputacion': '150'},
    ):
        response = client.get('/informes/irnr', query_string=parametros)
        assert response.status_code == 400, parametros


def test_irnr_presenta_bloques_autonomos_y_otras_rentas():
    from contab.models import ContratoInquilino, DatosFiscalesInmueble, Inquilino

    app = _crear_app_test()
    session_factory = app.extensions['contab_databases']['test']

    with session_factory() as session:
        # El usuario registra un piso alquilado once meses a un titular.
        piso = _crear_inmueble_prueba(
            referencia='PISO-IRNR', tipo='P', codigo_facturacion='PI',
            descripcion='Piso', direccion='Calle Mayor, 12',
            poblacion='Madrid', provincia='Madrid', codigo_postal='28013',
            ref_catastral='1234567VK4713A0001AB',
        )
        contrato = Contrato(
            inmueble=piso, fecha_inicio=date(2025, 1, 1),
            fecha_fin=date(2025, 11, 30),
            fecha_vencimiento=date(2030, 12, 31),
            genera_factura=False, fecha_inicio_facturacion=date(2025, 1, 1),
            fianza=0, direccion_facturacion='', poblacion_facturacion='',
            provincia_facturacion='', concepto_factura='',
        )
        contrato.titulares.append(ContratoInquilino(
            inquilino=Inquilino(nif='12345678Z', nombre='García García, Juan'),
            orden=1,
        ))
        fiscal = DatosFiscalesInmueble(
            inmueble=piso, ejercicio=2025, valor_catastral=36500000,
            valor_suelo=10000000, valor_construccion=26500000,
            amortizacion_aplicada=0,
        )
        # Contabiliza el alquiler y un certificado de la comunidad.
        alquiler = ApunteContable(
            inmueble=piso, fecha=date(2025, 1, 5), naturaleza='INGRESO',
            categoria='ING_INGRESOS', subcategoria='ALQUILERES',
            concepto='Alquiler enero',
            base=100000, iva_importe=0, retencion_importe=0, total=100000,
            tratamiento='CONTABILIZAR',
        )
        otra = ApunteContable(
            inmueble=piso, fecha=date(2025, 12, 15), naturaleza='INGRESO',
            categoria='ING_INGRESOS', subcategoria='RENTAS_COMUNIDAD',
            concepto='Antena comunitaria', tercero_nombre='Comunidad Mayor',
            tercero_nif='H12345678', referencia_documento='CERT-2025',
            base=20000, iva_importe=0, retencion_importe=0, total=20000,
            tratamiento='CONTABILIZAR',
        )
        session.add_all([piso, contrato, fiscal, alquiler, otra])
        session.commit()

    client = app.test_client()
    client.post('/', data={'database': 'test'})

    # Consulta el ejercicio cerrado con los dos porcentajes alternativos.
    response = client.get('/informes/irnr', query_string={
        'anio': '2025', 'tipo_gravamen': '1900', 'tipo_imputacion': '200',
    })
    assert response.status_code == 200
    html = response.text
    assert 'value="2025" selected' in html
    assert 'value="1900" selected' in html
    assert 'value="200" selected' in html
    assert 'Ejercicio en curso' not in html

    # Cada declaración contiene por sí sola la identificación del inmueble.
    bloques = html.split('<article class="irnr-declaracion">')
    assert len(bloques) == 3
    alquiler_html, imputada_html = (b.split('</article>', 1)[0] for b in bloques[1:])
    for bloque in (alquiler_html, imputada_html):
        assert 'PISO-IRNR' in bloque
        assert '1234567VK4713A0001AB' in bloque
        assert 'Calle Mayor, 12' in bloque
        assert '28013' in bloque
        assert '2025' in bloque
    assert '12345678Z' in alquiler_html
    assert 'García García, Juan' in alquiler_html
    assert '1.000,00' in alquiler_html
    assert '190,00' in alquiler_html
    assert '334' in alquiler_html
    assert '31/12/2025' in imputada_html
    assert '365.000,00' in imputada_html
    assert '620,00' in imputada_html
    assert '117,80' in imputada_html
    assert '12345678Z' not in imputada_html

    # Las otras rentas aparecen después de las declaraciones, como información.
    otras_html = html.split('Otras rentas inmobiliarias', 1)[1]
    assert 'Antena comunitaria' in otras_html
    assert 'Comunidad Mayor' in otras_html
    assert 'H12345678' in otras_html
    assert 'CERT-2025' in otras_html
    assert '200,00' in otras_html
    assert '38,00' in otras_html
    assert 'certificados' in otras_html
    assert 'Antena comunitaria' not in alquiler_html
    assert html.index('Otras rentas inmobiliarias') > html.rindex('</article>')


def test_irnr_muestra_aviso_si_falta_valor_catastral():
    app = _crear_app_test()
    session_factory = app.extensions['contab_databases']['test']
    with session_factory() as session:
        session.add(_crear_inmueble_prueba(
            referencia='LOCAL-SIN-CATASTRO', tipo='L', codigo_facturacion='LS',
            descripcion='Local vacío', direccion='Calle Mayor',
            poblacion='Madrid', provincia='Madrid',
        ))
        session.commit()

    client = app.test_client()
    client.post('/', data={'database': 'test'})
    response = client.get('/informes/irnr', query_string={'anio': '2025'})

    assert response.status_code == 200
    assert 'LOCAL-SIN-CATASTRO' in response.text
    assert 'Falta un valor catastral positivo' in response.text
    assert 'No calculada' in response.text


def test_detalle_ingresos_gastos_pantalla_inicial() -> None:
    """Muestra el formulario sin generar todavía el informe."""

    app = _crear_app_test()
    client = app.test_client()

    client.post(
        "/",
        data={"database": "test"},
    )

    # El usuario accede al informe desde el índice.
    response = client.get(
        "/informes/detalle-ingresos-gastos"
    )

    assert response.status_code == 200
    assert response.mimetype == "text/html"

    assert "Detalle de ingresos y gastos" in response.text

    # El ejercicio predeterminado es el actual.
    assert 'name="anio"' in response.text
    assert f'value="{date.today().year}"' in response.text

    # Todavía no hay ningún inmueble seleccionado.
    assert 'name="inmueble_id"' in response.text
    assert "Seleccione..." in response.text
    assert "Consultar" in response.text

    # No se ha generado ningún informe que pueda imprimirse.
    assert "window.print()" not in response.text
    assert "RESULTADO ECONÓMICO" not in response.text

    assert "Volver a informes" in response.text
    assert 'href="/informes/"' in response.text


def test_detalle_ingresos_gastos_muestra_informe(
    monkeypatch,
) -> None:
    """Presenta los grupos, subgrupos, apuntes y totales."""

    app = _crear_app_test()
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    monkeypatch.setattr(
        "contab.informes.routes.cargar_categorias_contables",
        _crear_categorias_detalle,
    )

    with session_factory() as session:
        # El usuario dispone de un inmueble alquilado.
        inmueble = _crear_inmueble_prueba(
            referencia="LOCAL-1",
            tipo="L",
            codigo_facturacion="L1",
            descripcion="Local comercial",
            direccion="Calle Mayor",
            poblacion="Pontevedra",
            provincia="Pontevedra",
        )

        # Registra un alquiler con IVA y retención.
        ingreso = ApunteContable(
            inmueble=inmueble,
            fecha=date(2026, 1, 5),
            naturaleza="INGRESO",
            categoria="ING_ALQUILERES",
            concepto="Alquiler enero",
            base=123456,
            iva_importe=25926,
            retencion_importe=23457,
            total=125925,
            tratamiento="CONTABILIZAR",
        )

        # Registra un gasto directamente asociado a su categoría.
        comunidad = ApunteContable(
            inmueble=inmueble,
            fecha=date(2026, 2, 10),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Comunidad febrero",
            base=12000,
            iva_importe=0,
            retencion_importe=0,
            total=12000,
            tratamiento="CONTABILIZAR",
        )

        # Registra dos gastos con subcategorías.
        ibi = ApunteContable(
            inmueble=inmueble,
            fecha=date(2026, 5, 15),
            naturaleza="GASTO",
            categoria="GAS_TRIBUTOS",
            subcategoria="IBI",
            concepto="Recibo IBI",
            base=25000,
            iva_importe=0,
            retencion_importe=0,
            total=25000,
            tratamiento="CONTABILIZAR",
        )

        residuos = ApunteContable(
            inmueble=inmueble,
            fecha=date(2026, 6, 20),
            naturaleza="GASTO",
            categoria="GAS_TRIBUTOS",
            subcategoria="TRU",
            concepto="Recibo tasa de residuos",
            base=10000,
            iva_importe=0,
            retencion_importe=0,
            total=10000,
            tratamiento="CONTABILIZAR",
        )

        # Recibe una devolución parcial de la tasa.
        devolucion = ApunteContable(
            inmueble=inmueble,
            fecha=date(2026, 7, 10),
            naturaleza="GASTO",
            categoria="GAS_TRIBUTOS",
            subcategoria="TRU",
            concepto="Devolución tasa de residuos",
            base=2500,
            iva_importe=0,
            retencion_importe=0,
            total=2500,
            tratamiento="CONTABILIZAR",
            importe_negativo=True,
        )

        session.add_all([
            inmueble,
            ingreso,
            comunidad,
            ibi,
            residuos,
            devolucion,
        ])
        session.commit()

        inmueble_id = inmueble.id

    client = app.test_client()
    client.post("/", data={"database": "test"})

    # El usuario selecciona el inmueble y el ejercicio.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            "inmueble_id": inmueble_id,
            "anio": 2026,
        },
    )

    assert response.status_code == 200
    assert response.mimetype == "text/html"

    html = response.text

    # Cabecera identificativa del informe.
    assert "Detalle de ingresos y gastos del año 2026" in html
    assert "LOCAL-1" in html
    assert "Local comercial" in html

    # Columnas del informe.
    assert "Fecha" in html
    assert "Concepto" in html
    assert "EUR" in html

    # Bloques, grupos y subgrupos.
    assert "INGRESOS" in html
    assert "GASTOS" in html

    assert "00 — Alquileres" in html
    assert "02 — Comunidad" in html
    assert "07 — Tributos y tasas" in html

    assert "07.01 — Impuesto sobre Bienes Inmuebles" in html
    assert "07.02 — Tasa de residuos" in html

    # Los grupos y subgrupos aparecen ordenados.
    assert (
        html.index("00 — Alquileres")
        < html.index("02 — Comunidad")
        < html.index("07 — Tributos y tasas")
    )

    assert (
        html.index("07.01 — Impuesto sobre Bienes Inmuebles")
        < html.index("07.02 — Tasa de residuos")
    )

    # Se muestran los conceptos originales.
    assert "Alquiler enero" in html
    assert "Comunidad febrero" in html
    assert "Recibo IBI" in html
    assert "Recibo tasa de residuos" in html
    assert "Devolución tasa de residuos" in html

    # Las fechas utilizan el formato de Contab.
    assert "05/01/2026" in html
    assert "10/02/2026" in html
    assert "15/05/2026" in html
    assert "20/06/2026" in html
    assert "10/07/2026" in html

    # Se muestran las bases contables con formato español.
    assert "1.234,56" in html
    assert "120,00" in html
    assert "250,00" in html
    assert "100,00" in html
    assert "-25,00" in html

    # No se utilizan el total del documento, IVA ni retención.
    assert "1.259,25" not in html
    assert "259,26" not in html
    assert "234,57" not in html

    # Subtotales de las subcategorías.
    assert "Subtotal 07.01" in html
    assert "Subtotal 07.02" in html
    assert "75,00" in html

    # Totales de las categorías.
    assert "Total 00" in html
    assert "Total 02" in html
    assert "Total 07" in html
    assert "325,00" in html

    # Totales generales y resultado económico.
    assert "TOTAL INGRESOS" in html
    assert "TOTAL GASTOS" in html
    assert "445,00" in html

    assert "RESULTADO ECONÓMICO" in html
    assert "789,56" in html

    # El usuario puede imprimir el informe generado.
    assert "Imprimir" in html
    assert "window.print()" in html


def test_detalle_ingresos_gastos_permite_inmuebles_inactivos(
    monkeypatch,
) -> None:
    """Permite consultar la contabilidad histórica."""

    app = _crear_app_test()
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    monkeypatch.setattr(
        "contab.informes.routes.cargar_categorias_contables",
        _crear_categorias_detalle,
    )

    with session_factory() as session:
        # El usuario dispone de un inmueble activo.
        activo = _crear_inmueble_prueba(
            referencia="Z-LOCAL",
            tipo="L",
            codigo_facturacion="ZL",
            descripcion="Local activo",
            direccion="Dirección local",
            poblacion="Pontevedra",
            provincia="Pontevedra",
            activo=True,
        )

        # Conserva también un inmueble inactivo.
        inactivo = _crear_inmueble_prueba(
            referencia="A-PISO",
            tipo="P",
            codigo_facturacion="AP",
            descripcion="Piso histórico",
            direccion="Dirección piso",
            poblacion="Pontevedra",
            provincia="Pontevedra",
            activo=False,
        )

        # El inmueble inactivo conserva apuntes históricos.
        gasto = ApunteContable(
            inmueble=inactivo,
            fecha=date(2025, 3, 10),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Comunidad histórica",
            base=12345,
            iva_importe=0,
            retencion_importe=0,
            total=12345,
            tratamiento="CONTABILIZAR",
        )

        session.add_all([
            activo,
            inactivo,
            gasto,
        ])
        session.commit()

        inactivo_id = inactivo.id

    client = app.test_client()
    client.post("/", data={"database": "test"})

    # El usuario accede al formulario de selección.
    inicial = client.get(
        "/informes/detalle-ingresos-gastos"
    )

    assert inicial.status_code == 200

    html = inicial.text

    assert "A-PISO" in html
    assert "Z-LOCAL" in html
    assert "(inactivo)" in html

    assert html.index("A-PISO") < html.index("Z-LOCAL")

    # El usuario selecciona el inmueble inactivo y su ejercicio.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            "inmueble_id": inactivo_id,
            "anio": 2025,
        },
    )

    assert response.status_code == 200

    assert "Detalle de ingresos y gastos del año 2025" in response.text
    assert "Piso histórico" in response.text
    assert "Comunidad histórica" in response.text
    assert "123,45" in response.text
    assert "-123,45" in response.text

    assert "window.print()" in response.text


def test_detalle_ingresos_gastos_muestra_informe_vacio(
    monkeypatch,
) -> None:
    """Muestra un informe válido cuando no hay apuntes."""

    app = _crear_app_test()
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    monkeypatch.setattr(
        "contab.informes.routes.cargar_categorias_contables",
        _crear_categorias_detalle,
    )

    with session_factory() as session:
        # El usuario dispone de un inmueble sin actividad.
        inmueble = _crear_inmueble_prueba(
            referencia="PISO-VACIO",
            tipo="P",
            codigo_facturacion="PV",
            descripcion="Piso sin actividad",
            direccion="Dirección piso",
            poblacion="Pontevedra",
            provincia="Pontevedra",
        )

        session.add(inmueble)
        session.commit()

        inmueble_id = inmueble.id

    client = app.test_client()
    client.post("/", data={"database": "test"})

    # El usuario consulta el ejercicio sin apuntes.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            "inmueble_id": inmueble_id,
            "anio": 2026,
        },
    )

    assert response.status_code == 200

    html = response.text

    assert "Detalle de ingresos y gastos del año 2026" in html
    assert "PISO-VACIO" in html

    assert "INGRESOS" in html
    assert "GASTOS" in html

    assert "Sin ingresos en este ejercicio." in html
    assert "Sin gastos en este ejercicio." in html

    assert "TOTAL INGRESOS" in html
    assert "TOTAL GASTOS" in html
    assert "RESULTADO ECONÓMICO" in html

    # No aparecen categorías sin apuntes.
    assert "00 — Alquileres" not in html
    assert "02 — Comunidad" not in html
    assert "07 — Tributos y tasas" not in html

    assert html.count("0,00") >= 3

    # También se permite imprimir un informe vacío.
    assert "window.print()" in html


@pytest.mark.parametrize(
    "anio",
    [
        "",
        "abc",
        "2026,5",
        "2026.5",
        "0",
        "-1",
        "10000",
    ],
)
def test_detalle_ingresos_gastos_rechaza_ejercicio_invalido(
    anio,
) -> None:
    """Rechaza ejercicios que no sean años válidos."""

    app = _crear_app_test()
    client = app.test_client()

    client.post("/", data={"database": "test"})

    # El usuario introduce un ejercicio incorrecto.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={"anio": anio},
    )

    assert response.status_code == 400
    assert "ejercicio válido" in response.text


@pytest.mark.parametrize(
    "inmueble_id",
    ["abc", "1,5", "1.5", "0", "-1"],
)
def test_detalle_ingresos_gastos_rechaza_inmueble_invalido(
    inmueble_id,
) -> None:
    """Rechaza identificadores de inmueble inválidos."""

    app = _crear_app_test()
    client = app.test_client()

    client.post("/", data={"database": "test"})

    # El usuario introduce una selección incorrecta.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            "inmueble_id": inmueble_id,
            "anio": 2026,
        },
    )

    assert response.status_code == 400
    assert "inmueble válido" in response.text


def test_detalle_ingresos_gastos_rechaza_inmueble_inexistente() -> None:
    """Devuelve un error si el inmueble no existe."""

    app = _crear_app_test()
    client = app.test_client()

    client.post("/", data={"database": "test"})

    # El usuario solicita un inmueble que no existe.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            "inmueble_id": 999999,
            "anio": 2026,
        },
    )

    assert response.status_code == 404
    assert "El inmueble seleccionado no existe." in response.text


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
            "INGRESO",
            "GAS_TRIBUTOS",
            "IBI",
            "GAS_TRIBUTOS",
        ),
    ],
)
def test_detalle_ingresos_gastos_informa_clasificacion_invalida(
    monkeypatch,
    naturaleza,
    categoria,
    subcategoria,
    identificador,
) -> None:
    """Presenta un error descriptivo de clasificación."""

    app = _crear_app_test()
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    monkeypatch.setattr(
        "contab.informes.routes.cargar_categorias_contables",
        _crear_categorias_detalle,
    )

    with session_factory() as session:
        inmueble = _crear_inmueble_prueba(
            referencia="LOCAL-1",
            tipo="L",
            codigo_facturacion="L1",
            descripcion="Local comercial",
            direccion="Calle Mayor",
            poblacion="Pontevedra",
            provincia="Pontevedra",
        )

        # Existe un apunte incompatible con el plan contable.
        apunte = ApunteContable(
            inmueble=inmueble,
            fecha=date(2026, 3, 10),
            naturaleza=naturaleza,
            categoria=categoria,
            subcategoria=subcategoria,
            concepto="Apunte con clasificación incorrecta",
            base=10000,
            iva_importe=0,
            retencion_importe=0,
            total=10000,
            tratamiento="CONTABILIZAR",
        )

        session.add_all([inmueble, apunte])
        session.commit()

        inmueble_id = inmueble.id
        apunte_id = apunte.id

    client = app.test_client()
    client.post("/", data={"database": "test"})

    # El usuario solicita el informe del inmueble.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            "inmueble_id": inmueble_id,
            "anio": 2026,
        },
    )

    assert response.status_code == 400

    # El error permite localizar y corregir el apunte.
    assert identificador in response.text
    assert f"apunte {apunte_id}" in response.text.lower()

    # No se genera un informe económicamente incompleto.
    assert "RESULTADO ECONÓMICO" not in response.text


def test_detalle_chf_controles_iniciales(
    consulta_detalle_chf,
) -> None:
    """La conversión monetaria está desactivada inicialmente."""

    client, _ = consulta_detalle_chf

    # El usuario accede por primera vez al informe.
    response = client.get(
        "/informes/detalle-ingresos-gastos"
    )

    assert response.status_code == 200

    html = response.text

    assert "Mostrar importes en CHF" in html
    assert "Tipo de cambio 1 EUR =" in html

    casilla = re.search(
        r'<input\b[^>]*\bname="mostrar_chf"[^>]*>',
        html,
    )

    assert casilla is not None
    assert 'type="checkbox"' in casilla.group()
    assert 'value="1"' in casilla.group()
    assert "checked" not in casilla.group()

    campo = re.search(
        r'<input\b[^>]*\bname="tipo_cambio"[^>]*>',
        html,
    )

    assert campo is not None
    assert 'type="text"' in campo.group()
    assert 'inputmode="decimal"' in campo.group()
    assert 'value=""' in campo.group()
    assert "disabled" in campo.group()


def test_detalle_chf_desactivado_conserva_informe_eur(
    consulta_detalle_chf,
) -> None:
    """Mantiene la presentación original cuando no se solicita CHF."""

    client, parametros = consulta_detalle_chf

    # El usuario consulta el informe sin activar la conversión.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string=parametros,
    )

    assert response.status_code == 200

    filas = _extraer_filas_detalle(response.text)

    assert ["Fecha", "Concepto", "EUR"] in filas

    assert [
        "05/01/2026",
        "Alquiler enero",
        "1.234,56",
    ] in filas

    assert [
        "Subtotal 07.01 — Impuesto sobre Bienes Inmuebles",
        "30,30",
    ] in filas

    assert [
        "TOTAL INGRESOS",
        "1.234,56",
    ] in filas

    assert [
        "TOTAL GASTOS",
        "130,30",
    ] in filas

    assert [
        "RESULTADO ECONÓMICO",
        "1.104,26",
    ] in filas

    assert 'class="detalle-ingresos-gastos__tipos-cambio"' not in response.text


@pytest.mark.parametrize(
    "tipo_cambio",
    [
        "0,964",
        "abc",
        "0.964",
        "0",
        "",
    ],
)
def test_detalle_chf_ignora_cambio_si_esta_desactivado(
    consulta_detalle_chf,
    tipo_cambio: str,
) -> None:
    """No valida el tipo de cambio si no se solicita CHF."""

    client, parametros = consulta_detalle_chf

    # El usuario consulta el informe sin activar CHF,
    # aunque haya quedado un valor en el campo del cambio.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "tipo_cambio": tipo_cambio,
        },
    )

    assert response.status_code == 200

    filas = _extraer_filas_detalle(response.text)

    assert ["Fecha", "Concepto", "EUR"] in filas

    assert [
        "RESULTADO ECONÓMICO",
        "1.104,26",
    ] in filas

    assert 'class="detalle-ingresos-gastos__tipos-cambio"' not in response.text


def test_detalle_chf_muestra_importes_convertidos(
    consulta_detalle_chf,
) -> None:
    """Presenta los importes originales y convertidos."""

    client, parametros = consulta_detalle_chf

    # El usuario activa CHF e introduce el tipo de cambio.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "mostrar_chf": "1",
            "tipo_cambio": "0,964",
        },
    )

    assert response.status_code == 200
    assert response.mimetype == "text/html"

    html = response.text
    filas = _extraer_filas_detalle(html)

    # La tabla contiene las dos monedas.
    assert ["Fecha", "Concepto", "EUR", "CHF"] in filas

    # Se muestran los tipos de cambio directo e inverso.
    texto = " ".join(html.split())

    assert "1 EUR = 0,964 CHF" in texto
    assert "1 CHF = 1,0373 EUR" in texto

    # Se conserva la selección del usuario.
    casilla = re.search(
        r'<input\b[^>]*\bname="mostrar_chf"[^>]*>',
        html,
    )

    assert casilla is not None
    assert "checked" in casilla.group()

    campo = re.search(
        r'<input\b[^>]*\bname="tipo_cambio"[^>]*>',
        html,
    )

    assert campo is not None
    assert 'value="0,964"' in campo.group()
    assert "disabled" not in campo.group()

    # Se convierten las líneas individuales de ingresos.
    assert [
        "05/01/2026",
        "Alquiler enero",
        "1.234,56",
        "1.190,12",
    ] in filas

    # Se convierten las líneas directas de gastos.
    assert [
        "10/02/2026",
        "Comunidad febrero",
        "120,00",
        "115,68",
    ] in filas

    # Se convierten las líneas pertenecientes a subgrupos.
    assert [
        "10/03/2026",
        "Primer recibo IBI",
        "10,10",
        "9,74",
    ] in filas

    assert [
        "10/04/2026",
        "Segundo recibo IBI",
        "10,10",
        "9,74",
    ] in filas

    assert [
        "10/05/2026",
        "Tercer recibo IBI",
        "10,10",
        "9,74",
    ] in filas

    # Se conserva el signo de las devoluciones.
    assert [
        "10/06/2026",
        "Devolución tasa de residuos",
        "-20,00",
        "-19,28",
    ] in filas

    # Se convierten los subtotales de subgrupo.
    assert [
        "Subtotal 07.01 — Impuesto sobre Bienes Inmuebles",
        "30,30",
        "29,21",
    ] in filas

    assert [
        "Subtotal 07.02 — Tasa de residuos",
        "-20,00",
        "-19,28",
    ] in filas

    # Se convierten los totales de grupo.
    assert [
        "Total 00 — Alquileres",
        "1.234,56",
        "1.190,12",
    ] in filas

    assert [
        "Total 02 — Comunidad",
        "120,00",
        "115,68",
    ] in filas

    assert [
        "Total 07 — Tributos y tasas",
        "10,30",
        "9,93",
    ] in filas

    # Se convierten los totales de bloque.
    assert [
        "TOTAL INGRESOS",
        "1.234,56",
        "1.190,12",
    ] in filas

    assert [
        "TOTAL GASTOS",
        "130,30",
        "125,61",
    ] in filas

    # Se convierte el resultado económico original.
    assert [
        "RESULTADO ECONÓMICO",
        "1.104,26",
        "1.064,51",
    ] in filas

    # El usuario puede imprimir el informe en ambas monedas.
    assert "window.print()" in html


def test_detalle_chf_convierte_totales_independientemente(
    consulta_detalle_chf,
) -> None:
    """No suma importes CHF previamente redondeados."""

    client, parametros = consulta_detalle_chf

    # El usuario consulta el informe en ambas monedas.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "mostrar_chf": "1",
            "tipo_cambio": "0,964",
        },
    )

    assert response.status_code == 200

    filas = _extraer_filas_detalle(response.text)

    # Las tres líneas se redondean individualmente a 9,74 CHF.
    lineas_ibi = [
        fila
        for fila in filas
        if len(fila) == 4
        and fila[1].endswith("recibo IBI")
    ]

    assert len(lineas_ibi) == 3

    assert [
        fila[3]
        for fila in lineas_ibi
    ] == [
        "9,74",
        "9,74",
        "9,74",
    ]

    # La suma de las líneas sería 29,22 CHF,
    # pero el subtotal se convierte desde 30,30 EUR.
    subtotal = next(
        fila
        for fila in filas
        if fila[0].startswith("Subtotal 07.01")
    )

    assert subtotal == [
        "Subtotal 07.01 — Impuesto sobre Bienes Inmuebles",
        "30,30",
        "29,21",
    ]


def test_detalle_chf_permite_modificar_tipo_cambio(
    consulta_detalle_chf,
) -> None:
    """Permite cambiar el tipo de cambio sin alterar los euros."""

    client, parametros = consulta_detalle_chf

    # El usuario consulta inicialmente con un cambio de 0,964.
    primera = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "mostrar_chf": "1",
            "tipo_cambio": "0,964",
        },
    )

    assert primera.status_code == 200

    filas_primera = _extraer_filas_detalle(primera.text)

    assert [
        "RESULTADO ECONÓMICO",
        "1.104,26",
        "1.064,51",
    ] in filas_primera

    # El usuario modifica el tipo de cambio.
    segunda = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "mostrar_chf": "1",
            "tipo_cambio": "0,8",
        },
    )

    assert segunda.status_code == 200

    filas_segunda = _extraer_filas_detalle(segunda.text)

    assert [
        "RESULTADO ECONÓMICO",
        "1.104,26",
        "883,41",
    ] in filas_segunda

    texto = " ".join(segunda.text.split())

    assert "1 EUR = 0,8 CHF" in texto
    assert "1 CHF = 1,2500 EUR" in texto

    # Finalmente, el usuario desactiva la conversión.
    tercera = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string=parametros,
    )

    assert tercera.status_code == 200

    filas_tercera = _extraer_filas_detalle(tercera.text)

    assert ["Fecha", "Concepto", "EUR"] in filas_tercera

    assert [
        "RESULTADO ECONÓMICO",
        "1.104,26",
    ] in filas_tercera


@pytest.mark.parametrize(
    "tipo_cambio",
    [
        "",
        "abc",
        "0",
        "0,000",
        "-0,964",
        "0.964",
        "0,96,4",
        "1e-3",
        "NaN",
        "Infinity",
    ],
)
def test_detalle_chf_rechaza_tipo_cambio_invalido(
    consulta_detalle_chf,
    tipo_cambio: str,
) -> None:
    """Rechaza la conversión cuando el cambio no es válido."""

    client, parametros = consulta_detalle_chf

    # El usuario activa CHF e introduce un cambio incorrecto.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "mostrar_chf": "1",
            "tipo_cambio": tipo_cambio,
        },
    )

    assert response.status_code == 400
    assert "tipo de cambio" in response.text.lower()

    # No se genera un informe con una conversión incorrecta.
    assert "RESULTADO ECONÓMICO" not in response.text


def test_detalle_chf_exige_tipo_cambio(
    consulta_detalle_chf,
) -> None:
    """No permite solicitar CHF sin proporcionar el cambio."""

    client, parametros = consulta_detalle_chf

    # El usuario solicita CHF sin indicar un tipo de cambio.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "mostrar_chf": "1",
        },
    )

    assert response.status_code == 400
    assert "tipo de cambio" in response.text.lower()

    assert "RESULTADO ECONÓMICO" not in response.text


def test_detalle_chf_muestra_informe_vacio(
    consulta_detalle_chf,
) -> None:
    """Presenta correctamente los totales cero en ambas monedas."""

    client, parametros = consulta_detalle_chf

    # El usuario consulta un ejercicio sin actividad contable.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "anio": 2025,
            "mostrar_chf": "1",
            "tipo_cambio": "0,964",
        },
    )

    assert response.status_code == 200

    html = response.text
    filas = _extraer_filas_detalle(html)

    assert ["Fecha", "Concepto", "EUR", "CHF"] in filas

    assert "Sin ingresos en este ejercicio." in html
    assert "Sin gastos en este ejercicio." in html

    assert [
        "TOTAL INGRESOS",
        "0,00",
        "0,00",
    ] in filas

    assert [
        "TOTAL GASTOS",
        "0,00",
        "0,00",
    ] in filas

    assert [
        "RESULTADO ECONÓMICO",
        "0,00",
        "0,00",
    ] in filas

    texto = " ".join(html.split())

    assert "1 EUR = 0,964 CHF" in texto
    assert "1 CHF = 1,0373 EUR" in texto

    assert "window.print()" in html


def test_detalle_xlsx_pantalla_inicial(
    consulta_detalle_chf,
) -> None:
    """Ofrece la selección conjunta, pero exige consultar primero."""
    # que la opción Todos está disponible desde el inicio, pero no se ofrece todavía la posibilidad de imprimir ni exportar.

    client, _ = consulta_detalle_chf

    # El usuario entra por primera vez en el informe.
    response = client.get(
        "/informes/detalle-ingresos-gastos"
    )

    assert response.status_code == 200

    html = response.text

    assert 'value="todos"' in html
    assert "Todos los inmuebles" in html

    assert "Consultar" in html

    assert "Exportar a Excel" not in html
    assert "window.print()" not in html

    assert _extraer_enlace_exportacion_detalle(
        html
    ) is None


def test_detalle_xlsx_enlace_tras_consultar(
    consulta_detalle_chf,
) -> None:
    """Permite imprimir y exportar el informe consultado."""

    client, parametros = consulta_detalle_chf

    # El usuario consulta el informe de un inmueble.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string=parametros,
    )

    assert response.status_code == 200

    html = response.text

    assert "RESULTADO ECONÓMICO" in html
    assert "Consultar" in html
    assert "Imprimir" in html
    assert "window.print()" in html
    assert "Exportar a Excel" in html

    enlace = _extraer_enlace_exportacion_detalle(
        html
    )

    assert enlace is not None

    partes = urlsplit(enlace)

    assert partes.path == (
        "/informes/detalle-ingresos-gastos"
    )

    assert parse_qs(partes.query) == {
        "anio": ["2026"],
        "inmueble_id": [
            str(parametros["inmueble_id"])
        ],
        "exportar": ["xlsx"],
    }


def test_detalle_xlsx_enlace_con_chf(
    consulta_detalle_chf,
) -> None:
    """Conserva en la exportación los parámetros monetarios."""

    client, parametros = consulta_detalle_chf

    # El usuario consulta el informe con conversión a CHF.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "mostrar_chf": "1",
            "tipo_cambio": "0,964123",
        },
    )

    assert response.status_code == 200

    enlace = _extraer_enlace_exportacion_detalle(
        response.text
    )

    assert enlace is not None

    assert parse_qs(
        urlsplit(enlace).query
    ) == {
        "anio": ["2026"],
        "inmueble_id": [
            str(parametros["inmueble_id"])
        ],
        "mostrar_chf": ["1"],
        "tipo_cambio": ["0,964123"],
        "exportar": ["xlsx"],
    }


def test_detalle_xlsx_exporta_inmueble(
    consulta_detalle_chf,
) -> None:
    """Descarga el informe consultado en formato XLSX."""
    # Esta prueba reproduce la secuencia completa de utilización del informe:
    # consultar y, después, pulsar Exportar a Excel.

    client, parametros = consulta_detalle_chf

    # El usuario consulta un inmueble sin conversión.
    consulta = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string=parametros,
    )

    assert consulta.status_code == 200

    enlace = _extraer_enlace_exportacion_detalle(
        consulta.text
    )

    assert enlace is not None

    # El usuario pulsa Exportar a Excel.
    response = client.get(enlace)

    assert response.status_code == 200

    assert response.mimetype == (
        "application/vnd.openxmlformats-officedocument."
        "spreadsheetml.sheet"
    )

    disposicion = response.headers[
        "Content-Disposition"
    ]

    assert "attachment" in disposicion

    assert (
        "detalle_ingresos_gastos_2026_LOCAL-CHF.xlsx"
        in disposicion
    )

    libro = load_workbook(
        BytesIO(response.data)
    )

    assert libro.sheetnames == [
        "LOCAL-CHF",
    ]

    hoja = libro["LOCAL-CHF"]

    assert hoja.max_column == 3

    assert hoja["A1"].value == (
        "Detalle de ingresos y gastos del año 2026"
    )

    assert hoja["A2"].value == (
        "LOCAL-CHF — Local comercial"
    )

    fila_alquiler = _fila_exportacion_detalle(
        hoja,
        "Alquiler enero",
    )

    assert hoja.cell(fila_alquiler, 3).value == 1234.56
    assert hoja.cell(fila_alquiler, 3).data_type == "n"

    fila_devolucion = _fila_exportacion_detalle(
        hoja,
        "Devolución tasa de residuos",
    )

    assert hoja.cell(fila_devolucion, 3).value == -20

    fila_ingresos = _fila_exportacion_detalle(
        hoja,
        "TOTAL INGRESOS",
    )

    fila_gastos = _fila_exportacion_detalle(
        hoja,
        "TOTAL GASTOS",
    )

    fila_resultado = _fila_exportacion_detalle(
        hoja,
        "RESULTADO ECONÓMICO",
    )

    assert hoja.cell(fila_resultado, 3).value == (
        f"=ROUND(C{fila_ingresos}-C{fila_gastos},2)"
    )


def test_detalle_xlsx_exporta_inmueble_con_chf(
    consulta_detalle_chf,
) -> None:
    """Exporta las dos monedas y el tipo de cambio consultado."""

    client, parametros = consulta_detalle_chf

    # El usuario consulta el informe con CHF.
    consulta = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "mostrar_chf": "1",
            "tipo_cambio": "0,964",
        },
    )

    assert consulta.status_code == 200

    enlace = _extraer_enlace_exportacion_detalle(
        consulta.text
    )

    assert enlace is not None

    # El usuario descarga el informe.
    response = client.get(enlace)

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    assert libro.sheetnames == [
        "LOCAL-CHF",
    ]

    hoja = libro["LOCAL-CHF"]

    assert hoja.max_column == 4

    assert hoja["C3"].value == 0.964
    assert hoja["C3"].data_type == "n"

    assert hoja["C4"].value == (
        "=ROUND(1/$C$3,4)"
    )

    fila_alquiler = _fila_exportacion_detalle(
        hoja,
        "Alquiler enero",
    )

    assert hoja.cell(fila_alquiler, 3).value == 1234.56

    assert hoja.cell(fila_alquiler, 4).value == (
        f"=ROUND(C{fila_alquiler}*$C$3,2)"
    )

    subtotal = _fila_exportacion_detalle(
        hoja,
        "Subtotal 07.01 — Impuesto sobre Bienes Inmuebles",
    )

    assert hoja.cell(subtotal, 4).value == (
        f"=ROUND(C{subtotal}*$C$3,2)"
    )

    resultado = _fila_exportacion_detalle(
        hoja,
        "RESULTADO ECONÓMICO",
    )

    assert hoja.cell(resultado, 4).value == (
        f"=ROUND(C{resultado}*$C$3,2)"
    )


def test_detalle_xlsx_consulta_todos(
    consulta_detalle_todos,
) -> None:
    """La consulta conjunta permite exportar, pero no imprimir."""

    client, _ = consulta_detalle_todos

    # El usuario selecciona todos los inmuebles
    # y pulsa Consultar.
    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            "anio": "2026",
            "inmueble_id": "todos",
        },
    )

    assert response.status_code == 200
    assert response.mimetype == "text/html"

    html = response.text

    assert "El informe conjunto no se muestra en pantalla." in html

    assert "Exportar a Excel" in html

    assert (
        "se generará una hoja por cada inmueble"
        in html
    )

    assert "Consultar" in html

    assert "window.print()" not in html
    assert "RESULTADO ECONÓMICO" not in html

    assert _extraer_filas_detalle(html) == []

    opcion = re.search(
        r'<option\b[^>]*\bvalue="todos"[^>]*>',
        html,
    )

    assert opcion is not None
    assert "selected" in opcion.group()

    enlace = _extraer_enlace_exportacion_detalle(
        html
    )

    assert enlace is not None

    assert parse_qs(
        urlsplit(enlace).query
    ) == {
        "anio": ["2026"],
        "inmueble_id": ["todos"],
        "exportar": ["xlsx"],
    }


@pytest.mark.parametrize(
    "mostrar_chf",
    [False, True],
)
def test_detalle_xlsx_exporta_todos(
    consulta_detalle_todos,
    mostrar_chf: bool,
) -> None:
    """Exporta todos los inmuebles en hojas independientes."""

    client, _ = consulta_detalle_todos

    parametros = {
        "anio": "2026",
        "inmueble_id": "todos",
    }

    if mostrar_chf:
        parametros.update({
            "mostrar_chf": "1",
            "tipo_cambio": "0,964",
        })

    # El usuario consulta todos los inmuebles.
    consulta = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string=parametros,
    )

    assert consulta.status_code == 200

    enlace = _extraer_enlace_exportacion_detalle(
        consulta.text
    )

    assert enlace is not None

    # El usuario pulsa Exportar a Excel.
    response = client.get(enlace)

    assert response.status_code == 200

    assert response.mimetype == (
        "application/vnd.openxmlformats-officedocument."
        "spreadsheetml.sheet"
    )

    assert (
        "detalle_ingresos_gastos_2026.xlsx"
        in response.headers["Content-Disposition"]
    )

    libro = load_workbook(
        BytesIO(response.data)
    )

    # Se incluyen los inmuebles inactivos y los que
    # no tienen actividad contable, ordenados por referencia.
    assert libro.sheetnames == [
        "A-PISO",
        "B-LOCAL",
        "C-GARAJE",
    ]

    for hoja in libro.worksheets:
        assert hoja.max_column == (
            4 if mostrar_chf else 3
        )

        if mostrar_chf:
            assert hoja["C3"].value == 0.964

            assert hoja["C4"].value == (
                "=ROUND(1/$C$3,4)"
            )

    # El inmueble inactivo conserva sus apuntes históricos.
    piso = libro["A-PISO"]

    comunidad_piso = _fila_exportacion_detalle(
        piso,
        "Comunidad del piso",
    )

    assert piso.cell(comunidad_piso, 3).value == 150

    # El local contiene exclusivamente sus propios apuntes
    # correspondientes al ejercicio consultado.
    local = libro["B-LOCAL"]

    alquiler_local = _fila_exportacion_detalle(
        local,
        "Alquiler del local",
    )

    comunidad_local = _fila_exportacion_detalle(
        local,
        "Comunidad del local",
    )

    assert local.cell(alquiler_local, 3).value == 1000
    assert local.cell(comunidad_local, 3).value == 120

    conceptos_local = [
        celda.value
        for fila in local.iter_rows(
            min_col=1,
            max_col=2,
        )
        for celda in fila
    ]

    assert "Comunidad del piso" not in conceptos_local

    assert (
        "Alquiler del ejercicio anterior"
        not in conceptos_local
    )

    # El garaje, aunque esté vacío, tiene su propio informe.
    garaje = libro["C-GARAJE"]

    _fila_exportacion_detalle(
        garaje,
        "Sin ingresos en este ejercicio.",
    )

    _fila_exportacion_detalle(
        garaje,
        "Sin gastos en este ejercicio.",
    )

    total_ingresos = _fila_exportacion_detalle(
        garaje,
        "TOTAL INGRESOS",
    )

    total_gastos = _fila_exportacion_detalle(
        garaje,
        "TOTAL GASTOS",
    )

    assert garaje.cell(total_ingresos, 3).value == "=0"
    assert garaje.cell(total_gastos, 3).value == "=0"


def test_detalle_xlsx_exporta_inmueble_inactivo(
    consulta_detalle_todos,
) -> None:
    """Permite exportar individualmente un inmueble inactivo."""

    client, identificadores = consulta_detalle_todos

    # El usuario consulta el inmueble inactivo.
    consulta = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            "anio": "2026",
            "inmueble_id": identificadores["A-PISO"],
        },
    )

    assert consulta.status_code == 200

    enlace = _extraer_enlace_exportacion_detalle(
        consulta.text
    )

    assert enlace is not None

    # El usuario exporta el informe histórico.
    response = client.get(enlace)

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    assert libro.sheetnames == [
        "A-PISO",
    ]

    hoja = libro["A-PISO"]

    fila = _fila_exportacion_detalle(
        hoja,
        "Comunidad del piso",
    )

    assert hoja.cell(fila, 3).value == 150


def test_detalle_xlsx_exporta_sin_inmuebles() -> None:
    """Permite exportar desde una contabilidad vacía."""

    app = _crear_app_test()
    client = app.test_client()

    client.post("/", data={"database": "test"})

    # El usuario consulta todos los inmuebles
    # de una contabilidad todavía vacía.
    consulta = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            "anio": "2026",
            "inmueble_id": "todos",
        },
    )

    assert consulta.status_code == 200

    enlace = _extraer_enlace_exportacion_detalle(
        consulta.text
    )

    assert enlace is not None

    # El usuario exporta la consulta vacía.
    response = client.get(enlace)

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    assert libro.sheetnames == [
        "Sin inmuebles",
    ]

    assert libro.active["A1"].value == (
        "No hay inmuebles para exportar."
    )


def test_detalle_xlsx_exige_inmueble(
    consulta_detalle_chf,
) -> None:
    """No permite exportar sin seleccionar un inmueble."""

    client, _ = consulta_detalle_chf

    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            "anio": "2026",
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 400

    assert (
        "Debe seleccionar un inmueble"
        in response.text
    )

    assert "Content-Disposition" not in response.headers


@pytest.mark.parametrize(
    ("cambios", "estado", "mensaje"),
    [
        (
            {"anio": ""},
            400,
            "ejercicio válido",
        ),
        (
            {"anio": "abc"},
            400,
            "ejercicio válido",
        ),
        (
            {"anio": "10000"},
            400,
            "ejercicio válido",
        ),
        (
            {"inmueble_id": "abc"},
            400,
            "inmueble válido",
        ),
        (
            {"inmueble_id": "0"},
            400,
            "inmueble válido",
        ),
        (
            {"inmueble_id": "-1"},
            400,
            "inmueble válido",
        ),
        (
            {"inmueble_id": "999999"},
            404,
            "El inmueble seleccionado no existe.",
        ),
        (
            {
                "mostrar_chf": "1",
                "tipo_cambio": "",
            },
            400,
            "tipo de cambio",
        ),
        (
            {
                "mostrar_chf": "1",
                "tipo_cambio": "0.964",
            },
            400,
            "tipo de cambio",
        ),
        (
            {
                "mostrar_chf": "1",
                "tipo_cambio": "0",
            },
            400,
            "tipo de cambio",
        ),
        (
            {
                "inmueble_id": "todos",
                "mostrar_chf": "1",
                "tipo_cambio": "abc",
            },
            400,
            "tipo de cambio",
        ),
    ],
)
def test_detalle_xlsx_rechaza_parametros_invalidos(
    consulta_detalle_chf,
    cambios: dict,
    estado: int,
    mensaje: str,
) -> None:
    """Aplica las mismas validaciones al consultar y exportar."""

    client, parametros = consulta_detalle_chf

    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "exportar": "xlsx",
            **cambios,
        },
    )

    assert response.status_code == estado

    assert mensaje.lower() in response.text.lower()

    assert "Content-Disposition" not in response.headers


def test_detalle_xlsx_ignora_cambio_desactivado(
    consulta_detalle_chf,
) -> None:
    """Exporta solo EUR aunque se reciba un cambio inválido."""

    client, parametros = consulta_detalle_chf

    response = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "exportar": "xlsx",
            "tipo_cambio": "abc",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro["LOCAL-CHF"]

    assert hoja.max_column == 3

    assert hoja["C3"].value is None


def test_detalle_xlsx_conserva_parametros_consultados(
    consulta_detalle_chf,
) -> None:
    """Cada enlace reproduce los parámetros de su consulta."""

    client, parametros = consulta_detalle_chf

    # El usuario realiza una primera consulta con CHF.
    primera = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "mostrar_chf": "1",
            "tipo_cambio": "0,964",
        },
    )

    assert primera.status_code == 200

    enlace_primero = (
        _extraer_enlace_exportacion_detalle(
            primera.text
        )
    )

    assert enlace_primero is not None

    # El usuario consulta posteriormente otro ejercicio
    # con un tipo de cambio diferente.
    segunda = client.get(
        "/informes/detalle-ingresos-gastos",
        query_string={
            **parametros,
            "anio": "2025",
            "mostrar_chf": "1",
            "tipo_cambio": "0,8",
        },
    )

    assert segunda.status_code == 200

    enlace_segundo = (
        _extraer_enlace_exportacion_detalle(
            segunda.text
        )
    )

    assert enlace_segundo is not None
    assert enlace_primero != enlace_segundo

    # La exportación de la segunda consulta utiliza
    # el nuevo ejercicio y el nuevo cambio.
    response = client.get(enlace_segundo)

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    assert libro.active["A1"].value == (
        "Detalle de ingresos y gastos del año 2025"
    )

    assert libro.active["C3"].value == 0.8

    # El enlace de la primera consulta sigue reproduciendo
    # sus parámetros originales.
    response = client.get(enlace_primero)

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    assert libro.active["A1"].value == (
        "Detalle de ingresos y gastos del año 2026"
    )

    assert libro.active["C3"].value == 0.964


def test_irpf_pantalla_inicial():
    """Muestra el formulario sin preparar todavía el informe."""

    app = _crear_app_test()
    client = app.test_client()

    client.post("/", data={"database": "test"})

    # El usuario accede al informe de IRPF.
    response = client.get("/informes/irpf")

    assert response.status_code == 200
    assert response.mimetype == "text/html"

    assert "IRPF. Informe anual" in response.text

    # El ejercicio predeterminado es el actual.
    assert 'name="anio"' in response.text
    assert (
        f'value="{date.today().year}"'
        in response.text
    )

    # Todavía no hay ningún inmueble seleccionado.
    assert 'name="inmueble_id"' in response.text
    assert "Seleccione..." in response.text
    assert "Consultar" in response.text

    # El informe todavía no se ha generado.
    assert 'id="resumen-irpf"' not in response.text
    assert 'id="repartos-irpf"' not in response.text
    assert 'id="detalle-irpf"' not in response.text

    assert "Volver a informes" in response.text
    assert 'href="/informes/"' in response.text


def test_irpf_selector_inmuebles(consulta_irpf):
    """Permite seleccionar únicamente inmuebles fiscales."""

    client, identificadores = consulta_irpf

    # El usuario accede al formulario de consulta.
    response = client.get("/informes/irpf")

    assert response.status_code == 200

    selector = re.search(
        r'<select\b[^>]*name="inmueble_id"[^>]*>'
        r'(.*?)</select>',
        response.text,
        flags=re.DOTALL,
    )

    assert selector is not None

    opciones = re.findall(
        r'<option\b[^>]*value="([^"]*)"[^>]*>',
        selector.group(1),
    )

    # Se incluyen los inmuebles independientes,
    # también los inactivos, y el inmueble padre.
    assert opciones == [
        "",
        str(identificadores["IRPF-GARAJE"]),
        str(identificadores["IRPF-PADRE"]),
        str(identificadores["IRPF-PISO"]),
    ]


@pytest.mark.parametrize(
    "referencia",
    [
        "IRPF-PISO",
        "IRPF-GARAJE",
        "IRPF-PADRE",
    ],
)
def test_irpf_muestra_informe(
    consulta_irpf,
    referencia,
):
    """Muestra las tres secciones del inmueble seleccionado."""

    client, identificadores = consulta_irpf

    # El usuario selecciona el inmueble y el ejercicio.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": 2025,
            "inmueble_id": identificadores[referencia],
        },
    )

    assert response.status_code == 200
    assert response.mimetype == "text/html"

    assert referencia in response.text
    assert 'value="2025"' in response.text

    # El informe contiene las tres secciones previstas.
    assert 'id="resumen-irpf"' in response.text
    assert 'id="repartos-irpf"' in response.text
    assert 'id="detalle-irpf"' in response.text

    # Las secciones aparecen en el orden establecido.
    assert (
        response.text.index('id="resumen-irpf"')
        < response.text.index('id="repartos-irpf"')
        < response.text.index('id="detalle-irpf"')
    )


def test_irpf_muestra_datos_del_inmueble(
    consulta_irpf,
):
    """Utiliza los datos identificativos reales del inmueble."""

    client, identificadores = consulta_irpf

    # El usuario consulta el informe de su piso.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": 2025,
            "inmueble_id": identificadores["IRPF-PISO"],
        },
    )

    assert response.status_code == 200

    assert "Calle del Piso, 10" in response.text
    assert "1234567VK4713A0001AB" in response.text


@pytest.mark.parametrize(
    "anio",
    [
        "",
        "abc",
        "0",
        "-1",
        "10000",
    ],
)
def test_irpf_rechaza_ejercicio_invalido(anio):
    """Rechaza ejercicios contables no válidos."""

    app = _crear_app_test()
    client = app.test_client()

    client.post("/", data={"database": "test"})

    response = client.get(
        "/informes/irpf",
        query_string={"anio": anio},
    )

    assert response.status_code == 400
    assert (
        "Debe indicar un ejercicio válido."
        in response.text
    )


@pytest.mark.parametrize(
    "inmueble_id",
    [
        "abc",
        "0",
        "-1",
        "todos",
    ],
)
def test_irpf_rechaza_inmueble_invalido(
    inmueble_id,
):
    """Rechaza identificadores de inmueble no válidos."""

    app = _crear_app_test()
    client = app.test_client()

    client.post("/", data={"database": "test"})

    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": 2025,
            "inmueble_id": inmueble_id,
        },
    )

    assert response.status_code == 400
    assert (
        "Debe seleccionar un inmueble válido."
        in response.text
    )


def test_irpf_rechaza_inmueble_inexistente():
    """Rechaza la consulta de un inmueble inexistente."""

    app = _crear_app_test()
    client = app.test_client()

    client.post("/", data={"database": "test"})

    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": 2025,
            "inmueble_id": 999999,
        },
    )

    assert response.status_code == 404
    assert (
        "El inmueble seleccionado no existe."
        in response.text
    )


def test_irpf_rechaza_consulta_inmueble_hijo(
    consulta_irpf,
):
    """Un inmueble hijo debe declararse junto con su padre."""

    client, identificadores = consulta_irpf

    # Se intenta acceder directamente al informe de un hijo,
    # aunque no aparezca en el selector de inmuebles.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": 2025,
            "inmueble_id": identificadores["IRPF-HIJO-1"],
        },
    )

    assert response.status_code == 400
    assert (
        "Debe seleccionar el inmueble padre."
        in response.text
    )


@pytest.mark.parametrize(
    ("referencia", "con_iva", "con_retenciones"),
    [
        ("IRPF-PISO", False, False),
        ("IRPF-GARAJE", True, False),
        ("IRPF-PADRE", True, True),
    ],
)
def test_irpf_muestra_iva_y_retenciones(
    consulta_irpf,
    referencia: str,
    con_iva: bool,
    con_retenciones: bool,
) -> None:
    """Muestra únicamente la información fiscal necesaria."""

    client, identificadores = consulta_irpf

    # El usuario selecciona el inmueble y consulta
    # su informe anual de IRPF.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores[referencia],
        },
    )

    assert response.status_code == 200

    html = response.text

    # Se comprueban las filas del resumen fiscal.
    resumen_html = html[
        html.index('id="resumen-irpf"'):
        html.index('id="repartos-irpf"')
    ]

    filas_resumen = _extraer_filas_detalle(
        resumen_html
    )

    conceptos = [
        fila[0]
        for fila in filas_resumen
        if fila
    ]

    assert ("IVA repercutido" in conceptos) == con_iva

    assert (
        "Retenciones" in conceptos
    ) == con_retenciones

    assert "Rendimiento neto reducido" in conceptos

    assert (
        "Reducción por arrendamiento de vivienda"
        in conceptos
    ) == (referencia == "IRPF-PISO")

    # Se comprueban las columnas de todas las
    # tablas de detalle de los contratos.
    detalle_html = html[
        html.index('id="detalle-irpf"'):
    ]

    filas_detalle = _extraer_filas_detalle(
        detalle_html
    )

    cabeceras = [
        fila
        for fila in filas_detalle
        if fila and fila[0] == "Fecha"
    ]

    assert cabeceras

    for cabecera in cabeceras:
        assert "Ingresos (€)" in cabecera
        assert "Gastos (€)" in cabecera

        assert ("IVA (€)" in cabecera) == con_iva

        assert (
            "Retención (€)" in cabecera
        ) == con_retenciones


@pytest.mark.parametrize(
    "referencia",
    [
        "IRPF-PISO",
        "IRPF-PADRE",
    ],
)
def test_irpf_muestra_totales_de_control(
    consulta_irpf,
    referencia: str,
) -> None:
    """Los totales finales reproducen el resumen fiscal."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores[referencia]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    # El usuario ha registrado los datos fiscales
    # correspondientes al ejercicio consultado.
    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        inmueble.importe_adquisicion = 18000000
        inmueble.gastos_adquisicion = 300000

        inmueble.datos_fiscales.append(
            DatosFiscalesInmueble(
                ejercicio=2025,
                valor_catastral=12000000,
                valor_suelo=4000000,
                valor_construccion=8000000,
                anio_revision_catastral=2018,
                amortizacion_aplicada=0,
            )
        )

        session.commit()

    # El usuario solicita el informe de un inmueble.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores[referencia],
        },
    )

    assert response.status_code == 200

    html = response.text

    posicion_resumen = html.index('id="resumen-irpf"')
    posicion_repartos = html.index('id="repartos-irpf"')
    posicion_detalle = html.index('id="detalle-irpf"')

    # El usuario encuentra los totales de control
    # después del detalle de todos los períodos.
    assert 'id="totales-control-irpf"' in html

    posicion_totales = html.index(
        'id="totales-control-irpf"'
    )

    assert (
        posicion_resumen
        < posicion_repartos
        < posicion_detalle
        < posicion_totales
    )

    resumen_html = html[
        posicion_resumen:posicion_repartos
    ]

    filas_resumen = {
        fila[0]: fila
        for fila in _extraer_filas_detalle(resumen_html)
        if fila
    }

    totales_html = html[posicion_totales:]

    filas_totales = [
        fila
        for fila in _extraer_filas_detalle(totales_html)
        if fila and fila[0] != "Concepto"
    ]

    # Solo se incluyen los tres conceptos
    # acordados para el contraste con Renta WEB.
    assert [
        fila[0] for fila in filas_totales
    ] == [
        "Renta inmobiliaria imputada",
        "Rendimiento neto reducido del capital inmobiliario",
        "Retenciones e ingresos a cuenta",
    ]

    assert all(
        len(fila) == 2
        for fila in filas_totales
    )

    totales = {
        fila[0]: fila[1]
        for fila in filas_totales
    }

    # El importe coincide con la renta imputada
    # calculada a partir de los datos reales.
    renta_esperada = (
        "112,11"
        if referencia == "IRPF-PISO"
        else "67,27"
    )

    assert (
        totales["Renta inmobiliaria imputada"]
        == renta_esperada
    )

    # El rendimiento reducido final coincide
    # con la columna Total del resumen.
    assert (
        totales[
            "Rendimiento neto reducido del capital inmobiliario"
        ]
        == filas_resumen["Rendimiento neto reducido"][-1]
    )

    assert (
        totales[
            "Rendimiento neto reducido del capital inmobiliario"
        ]
        != "—"
    )

    # Las retenciones finales coinciden con el
    # resumen o son cero si no hay retenciones.
    retenciones_resumen = (
        filas_resumen["Retenciones"][-1]
        if "Retenciones" in filas_resumen
        else "0,00"
    )

    assert (
        totales["Retenciones e ingresos a cuenta"]
        == retenciones_resumen
    )

    # La renta imputada coincide con la mostrada
    # en el bloque de períodos desalquilados.
    texto_resumen = " ".join(
        re.sub(
            r"<[^>]+>",
            "",
            resumen_html,
        ).split()
    )

    assert (
        "Renta imputada: "
        + totales["Renta inmobiliaria imputada"]
        + " €"
        in texto_resumen
    )

    # El usuario exporta a Excel el informe consultado.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    inicio_totales = _fila_resumen_irpf_xlsx(
        hoja,
        "Totales de control IRPF",
    )

    inicio_detalle = _fila_resumen_irpf_xlsx(
        hoja,
        "Detalle por períodos",
    )

    # El bloque contiene únicamente los tres conceptos
    # necesarios para realizar el contraste con Renta WEB.
    assert inicio_totales > inicio_detalle

    assert [
        hoja.cell(fila, 1).value
        for fila in range(
            inicio_totales + 1,
            hoja.max_row + 1,
        )
    ] == [
        "Renta inmobiliaria imputada",
        "Rendimiento neto reducido del capital inmobiliario",
        "Retenciones e ingresos a cuenta",
    ]

    renta = _celda_dato_irpf_xlsx(
        hoja,
        "Renta imputada",
    )

    renta_control = _celda_dato_irpf_xlsx(
        hoja,
        "Renta inmobiliaria imputada",
    )

    # La renta imputada final depende del apartado
    # de períodos desalquilados.
    assert renta_control.value == (
        f'=IF(ISNUMBER({renta.coordinate}),'
        f'{renta.coordinate},"")'
    )

    columna_total = (
        6 if referencia == "IRPF-PADRE" else 5
    )

    fila_reducido = _fila_resumen_irpf_xlsx(
        hoja,
        "Rendimiento neto reducido",
    )

    total_reducido = hoja.cell(
        fila_reducido,
        columna_total,
    )

    reducido_control = _celda_dato_irpf_xlsx(
        hoja,
        "Rendimiento neto reducido del capital inmobiliario",
    )

    # El resultado reducido procede de la columna
    # Total del resumen, no de un cálculo independiente.
    assert reducido_control.value == (
        f'=IF(ISNUMBER({total_reducido.coordinate}),'
        f'{total_reducido.coordinate},"")'
    )

    retenciones_control = _celda_dato_irpf_xlsx(
        hoja,
        "Retenciones e ingresos a cuenta",
    )

    if referencia == "IRPF-PADRE":

        fila_retenciones = _fila_resumen_irpf_xlsx(
            hoja,
            "Retenciones",
        )

        total_retenciones = hoja.cell(
            fila_retenciones,
            columna_total,
        )

        assert retenciones_control.value == (
            f'=IF(ISNUMBER({total_retenciones.coordinate}),'
            f'{total_retenciones.coordinate},"")'
        )

    else:

        # La inexistencia de retenciones es un cero conocido.
        assert retenciones_control.value == 0
        assert retenciones_control.data_type == "n"

    # Los tres importes conservan el formato monetario
    # y la alineación del resto del informe.
    for celda in (
        renta_control,
        reducido_control,
        retenciones_control,
    ):
        assert "0.00" in celda.number_format
        assert celda.alignment.horizontal == "right"


@pytest.mark.parametrize(
    (
        "referencia",
        "tipo_adquisicion",
        "etiqueta_adquisicion",
        "fecha_transmision",
    ),
    [
        (
            "IRPF-PISO",
            "ONEROSA",
            "Onerosa",
            date(2025, 11, 30),
        ),
        (
            "IRPF-PADRE",
            "LUCRATIVA",
            "Lucrativa",
            None,
        ),
    ],
)
def test_irpf_cabecera_datos_fiscales(
    consulta_irpf,
    referencia: str,
    tipo_adquisicion: str,
    etiqueta_adquisicion: str,
    fecha_transmision: date | None,
) -> None:
    """Muestra los datos reales de propiedad y del ejercicio."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores[referencia]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(Inmueble, inmueble_id)

        inmueble.tipo_adquisicion = tipo_adquisicion
        inmueble.fecha_transmision = fecha_transmision
        inmueble.porcentaje_titular = 5000
        inmueble.importe_adquisicion = 10000000
        inmueble.gastos_adquisicion = 1000000

        inmueble.datos_fiscales = [
            DatosFiscalesInmueble(
                ejercicio=2024,
                valor_catastral=12000000,
                valor_suelo=4000000,
                valor_construccion=8000000,
                anio_revision_catastral=2018,
                amortizacion_aplicada=210000,
            ),
            DatosFiscalesInmueble(
                ejercicio=2025,
                valor_catastral=13000000,
                valor_suelo=4000000,
                valor_construccion=9000000,
                anio_revision_catastral=2019,
                amortizacion_aplicada=220000,
            ),
            DatosFiscalesInmueble(
                ejercicio=2026,
                valor_catastral=14000000,
                valor_suelo=4000000,
                valor_construccion=10000000,
                anio_revision_catastral=2020,
                amortizacion_aplicada=230000,
            ),
        ]

        session.commit()

    # El usuario consulta el informe de 2025.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
        },
    )

    assert response.status_code == 200

    cabecera_html = response.text.split(
        "<h3>Datos del inmueble</h3>",
        1,
    )[1].split("</table>", 1)[0]

    filas = _extraer_filas_detalle(cabecera_html)

    # La tabla contiene uno o dos pares concepto-valor
    # en cada fila.
    datos = {
        fila[i]: fila[i + 1]
        for fila in filas
        for i in range(0, len(fila) - 1, 2)
    }

    # Los datos de adquisición son los registrados
    # para el inmueble completo.
    assert (
        datos["Tipo de adquisición"]
        == etiqueta_adquisicion
    )

    assert datos["Titularidad"] == "50 %"

    assert (
        datos["Importe de adquisición"]
        == "100.000,00"
    )

    assert (
        datos["Gastos de adquisición"]
        == "10.000,00"
    )

    # Los valores catastrales corresponden al año
    # solicitado y no al último ejercicio disponible.
    assert datos["Valor catastral"] == "130.000,00"
    assert datos["Valor del suelo"] == "40.000,00"
    assert datos["Valor de construcción"] == "90.000,00"
    assert datos["Última revisión catastral"] == "2019"

    # Solo se incluye la amortización registrada
    # antes de 2025, sin aplicar la titularidad.
    assert (
        datos["Amortización registrada en ejercicios anteriores"]
        == "2.100,00"
    )

    # La fecha de transmisión solo se muestra
    # cuando está registrada.
    if fecha_transmision is not None:
        assert datos["Fecha de transmisión"] == "30/11/2025"
    else:
        assert "Fecha de transmisión" not in datos


def test_irpf_cabecera_sin_amortizaciones_anteriores(
    consulta_irpf,
) -> None:
    """No presenta como cero una amortización desconocida."""

    client, identificadores = consulta_irpf

    # El usuario consulta un inmueble que todavía
    # no tiene datos fiscales registrados.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-GARAJE"],
        },
    )

    assert response.status_code == 200

    cabecera_html = response.text.split(
        "<h3>Datos del inmueble</h3>",
        1,
    )[1].split("</table>", 1)[0]

    filas = _extraer_filas_detalle(cabecera_html)

    datos = {
        fila[i]: fila[i + 1]
        for fila in filas
        for i in range(0, len(fila) - 1, 2)
    }

    assert datos["Valor catastral"] == "—"
    assert datos["Última revisión catastral"] == "—"

    assert (
        datos["Amortización registrada en ejercicios anteriores"]
        == "—"
    )

    assert "Fecha de transmisión" not in datos


def test_irpf_muestra_periodos_reales(
    consulta_irpf,
):
    """Presenta los datos contractuales del usuario."""

    client, identificadores = consulta_irpf

    # El usuario consulta el informe de su piso.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-PISO"],
        },
    )

    assert response.status_code == 200

    html = response.text

    resumen_html = html[
        html.index('id="resumen-irpf"'):
        html.index('id="repartos-irpf"')
    ]

    filas = _extraer_filas_detalle(resumen_html)

    # El resumen muestra los datos reales del contrato.
    assert [
        "NIF de los inquilinos",
        "NIF-IRPF-1",
        "",
    ] in filas

    assert [
        "Inicio del contrato",
        "01/02/2025",
        "",
    ] in filas

    assert [
        "Fin del contrato",
        "31/12/2025",
        "",
    ] in filas

    assert [
        "Días arrendado",
        "334",
        "334",
    ] in filas

    assert [
        "01/01/2025 – 31/01/2025",
        "31",
    ] in filas

    # El detalle utiliza también los datos reales
    # y ya no aparecen los NIF simulados.
    detalle_html = html[
        html.index('id="detalle-irpf"'):
    ]

    assert "NIF-IRPF-1" in detalle_html
    assert "NIF-1-1" not in html


def test_irpf_informa_de_contratos_solapados(
    consulta_irpf,
):
    """Informa de la incoherencia sin generar un informe erróneo."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-PISO"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    # Se incorpora una incoherencia en los datos:
    # otro contrato solapado con el existente.
    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        contrato = _crear_contrato_prueba_irpf(
            inmueble,
            date(2025, 6, 1),
            date(2025, 7, 31),
            "NIF-SOLAPADO",
        )

        session.add(contrato)
        session.commit()

    # El usuario solicita el informe del inmueble.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
        },
    )

    assert response.status_code == 400
    assert "contratos solapados" in response.text.lower()


def test_irpf_muestra_renta_imputada_pendiente(
    consulta_irpf,
):
    """No presenta como cero una renta que no se ha calculado."""

    client, identificadores = consulta_irpf

    # El usuario consulta un inmueble con días
    # desalquilados y sin datos fiscales registrados.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-GARAJE"],
        },
    )

    assert response.status_code == 200

    html = response.text

    resumen_html = html[
        html.index('id="resumen-irpf"'):
        html.index('id="repartos-irpf"')
    ]

    texto_resumen = " ".join(
        re.sub(
            r"<[^>]+>",
            "",
            resumen_html,
        ).split()
    )

    # El usuario puede identificar que el cálculo
    # está pendiente y conocer el motivo.
    assert "Pendiente de cálculo" in texto_resumen
    assert "datos fiscales" in texto_resumen.lower()

    # El total de control tampoco presenta
    # un importe inexistente como si fuera cero.
    totales_html = html[
        html.index('id="totales-control-irpf"'):
    ]

    filas = _extraer_filas_detalle(totales_html)

    assert [
        "Renta inmobiliaria imputada",
        "—",
    ] in filas


def test_irpf_muestra_ingresos_reales_y_complementarios(
    consulta_irpf,
):
    """Diferencia los importes contables y fiscales."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-PISO"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        inmueble.porcentaje_titular = 5000

        # El usuario registra las rentas atribuidas
        # por una comunidad de propietarios.
        session.add(
            ApunteContable(
                inmueble=inmueble,
                fecha=date(2025, 12, 1),
                naturaleza="INGRESO",
                categoria="ING_INGRESOS",
                subcategoria="RENTAS_COMUNIDAD",
                concepto="Rentas de la comunidad",
                base=100000,
                iva_importe=0,
                retencion_importe=19000,
                total=81000,
                tratamiento="CONTABILIZAR",
                tercero_nombre="Comunidad de propietarios",
                tercero_nif="NIF-COMUNIDAD",
            )
        )

        # Existe un ingreso sin contrato identificable.
        session.add(
            ApunteContable(
                inmueble=inmueble,
                fecha=date(2025, 1, 15),
                naturaleza="INGRESO",
                categoria="ING_INGRESOS",
                subcategoria="ALQUILERES",
                concepto="Alquiler sin asignación",
                base=75000,
                iva_importe=0,
                retencion_importe=0,
                total=75000,
                tratamiento="CONTABILIZAR",
            )
        )

        session.commit()

    # El usuario consulta el informe anual.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
        },
    )

    assert response.status_code == 200

    html = response.text

    resumen_html = html[
        html.index('id="resumen-irpf"'):
        html.index('id="repartos-irpf"')
    ]

    filas_resumen = _extraer_filas_detalle(
        resumen_html
    )

    # El resumen muestra los importes
    # correspondientes al 50 % de titularidad.
    assert [
        "Ingresos íntegros",
        "6.000,00",
        "6.000,00",
    ] in filas_resumen

    # El detalle conserva el importe completo
    # del apunte registrado en contabilidad.
    detalle_html = html[
        html.index('id="detalle-irpf"'):
        html.index('id="totales-control-irpf"')
    ]

    filas_detalle = _extraer_filas_detalle(
        detalle_html
    )

    assert any(
        len(fila) >= 4
        and fila[2] == "Alquiler de prueba"
        and fila[3] == "12.000,00"
        for fila in filas_detalle
    )

    # Las rentas atribuidas se muestran aparte.
    comunidad_html = html.split(
        'id="rentas-comunidad-irpf"',
        1,
    )[1].split("</section>", 1)[0]

    assert "NIF-COMUNIDAD" in comunidad_html
    assert "Rentas de la comunidad" in comunidad_html
    assert "500,00" in comunidad_html
    assert "95,00" in comunidad_html

    # El usuario puede localizar el ingreso
    # pendiente de asignación.
    pendientes_html = html.split(
        'id="ingresos-sin-asignar-irpf"',
        1,
    )[1].split("</section>", 1)[0]

    assert "Alquiler sin asignación" in pendientes_html
    assert "750,00" in pendientes_html

    # Las retenciones de la comunidad no se
    # incorporan a los totales de los alquileres.
    totales_html = html[
        html.index('id="totales-control-irpf"'):
    ]

    assert [
        "Retenciones e ingresos a cuenta",
        "0,00",
    ] in _extraer_filas_detalle(totales_html)

    # El usuario exporta a Excel el mismo informe.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    pendientes = _fila_resumen_irpf_xlsx(
        hoja,
        "Ingresos por alquiler sin asignar",
    )

    comunidad = _fila_resumen_irpf_xlsx(
        hoja,
        "Rentas atribuidas por comunidades",
    )

    assert pendientes < comunidad

    # Los ingresos sin asignación conservan
    # su importe contable y el motivo.
    fila_pendiente = next(
        fila[0].row
        for fila in hoja.iter_rows(
            min_row=pendientes + 1,
            max_row=comunidad - 1,
        )
        if fila[2].value == "Alquiler sin asignación"
    )

    assert hoja.cell(
        fila_pendiente, 1
    ).value.date() == date(2025, 1, 15)

    assert hoja.cell(
        fila_pendiente, 2
    ).value == "IRPF-PISO"

    assert hoja.cell(
        fila_pendiente, 4
    ).value == 750

    assert hoja.cell(
        fila_pendiente, 5
    ).value == 0

    assert hoja.cell(
        fila_pendiente, 6
    ).value

    # Las rentas atribuidas por comunidades
    # conservan los datos del tercero.
    fila_comunidad = next(
        fila[0].row
        for fila in hoja.iter_rows(
            min_row=comunidad + 1,
        )
        if isinstance(fila[2].value, str)
        and fila[2].value.startswith(
            "Rentas de la comunidad"
        )
    )

    assert hoja.cell(
        fila_comunidad, 1
    ).value.date() == date(2025, 12, 1)

    assert hoja.cell(
        fila_comunidad, 2
    ).value == "IRPF-PISO"

    assert hoja.cell(
        fila_comunidad, 3
    ).value == (
        "Rentas de la comunidad\n"
        "Comunidad de propietarios (NIF-COMUNIDAD)"
    )

    assert hoja.cell(
        fila_comunidad, 4
    ).value == 1000

    assert hoja.cell(
        fila_comunidad, 5
    ).value == 190

    # Los importes atribuidos se calculan a partir
    # de los correspondientes totales contables.
    fila_total = fila_comunidad + 1

    assert hoja.cell(
        fila_total, 1
    ).value == "Total"

    assert hoja.cell(
        fila_total, 4
    ).value == (
        f"=ROUND(SUM(D{fila_comunidad}:"
        f"D{fila_comunidad}),2)"
    )

    assert hoja.cell(
        fila_total, 5
    ).value == (
        f"=ROUND(SUM(E{fila_comunidad}:"
        f"E{fila_comunidad}),2)"
    )

    titularidad = _celda_dato_irpf_xlsx(
        hoja,
        "Titularidad",
    )

    referencia_titularidad = (
        f"${titularidad.column_letter}"
        f"${titularidad.row}"
    )

    ingresos_atribuidos = _celda_dato_irpf_xlsx(
        hoja,
        "Ingresos atribuidos",
    )

    retenciones_atribuidas = _celda_dato_irpf_xlsx(
        hoja,
        "Retenciones atribuidas",
    )

    assert ingresos_atribuidos.value == (
        f"=ROUND(D{fila_total}"
        f"*{referencia_titularidad},2)"
    )

    assert retenciones_atribuidas.value == (
        f"=ROUND(E{fila_total}"
        f"*{referencia_titularidad},2)"
    )

    # Las retenciones de la comunidad no forman
    # parte del resumen de los alquileres.
    inicio_resumen = _fila_resumen_irpf_xlsx(
        hoja,
        "Rendimiento neto reducido",
    )

    assert not any(
        fila[0].value == "Retenciones"
        for fila in hoja.iter_rows(
            min_row=inicio_resumen,
            max_row=pendientes - 1,
            max_col=1,
        )
    )

    # Las retenciones atribuidas por comunidades
    # no se trasladan al total de los alquileres.
    retenciones_control = _celda_dato_irpf_xlsx(
        hoja,
        "Retenciones e ingresos a cuenta",
    )

    assert retenciones_control.value == 0
    assert retenciones_control.data_type == "n"


def test_irpf_oculta_secciones_complementarias_vacias(
    consulta_irpf,
):
    """No muestra secciones que no aportan información."""

    client, identificadores = consulta_irpf

    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-PISO"],
        },
    )

    assert response.status_code == 200

    assert (
        'id="rentas-comunidad-irpf"'
        not in response.text
    )

    assert (
        'id="ingresos-sin-asignar-irpf"'
        not in response.text
    )

    assert (
        'id="gastos-amortizables-irpf"'
        not in response.text
    )

    assert (
        'id="gastos-pendientes-revision-irpf"'
        not in response.text
    )

    assert (
        'id="desglose-proveedores-irpf"'
        not in response.text
    )

    # Las mismas secciones vacías se omiten en Excel.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-PISO"],
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    secciones = {
        fila[0].value
        for fila in libro.active.iter_rows(
            max_col=1,
        )
    }

    assert not secciones.intersection({
        "Ingresos por alquiler sin asignar",
        "Rentas atribuidas por comunidades",
        "Gastos amortizables",
        "Gastos pendientes de revisión fiscal",
    })


def test_irpf_muestra_gastos_ordinarios_reales(
    consulta_irpf,
    tmp_path,
):
    """Presenta los gastos contables y fiscales reales."""

    client, identificadores = consulta_irpf

    # El usuario utiliza una denominación fiscal
    # distinta de la denominación contable.
    ruta_config = tmp_path / "contab.ini"

    contenido = ruta_config.read_text(
        encoding="utf-8",
    )

    ruta_config.write_text(
        contenido.replace(
            "COMUNIDAD = Comunidad | DEDUCIR | GAS_COMUNIDAD",
            "COMUNIDAD = Gastos de comunidad | DEDUCIR | GAS_COMUNIDAD",
        ),
        encoding="utf-8",
    )

    inmueble_id = identificadores["IRPF-PISO"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        inmueble.porcentaje_titular = 5000

        # El usuario contabiliza una cuota de comunidad
        # durante la vigencia del contrato.
        session.add(
            ApunteContable(
                inmueble=inmueble,
                fecha=date(2025, 3, 5),
                naturaleza="GASTO",
                categoria="GAS_COMUNIDAD",
                concepto="Comunidad marzo de prueba",
                periodo_desde=date(2025, 3, 1),
                periodo_hasta=date(2025, 3, 31),
                dia_hasta_incluido=True,
                base=12000,
                iva_importe=0,
                retencion_importe=0,
                total=12000,
                tratamiento="CONTABILIZAR",
            )
        )

        session.commit()

    # El usuario consulta el informe anual.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
        },
    )

    assert response.status_code == 200

    html = response.text

    resumen_html = html[
        html.index('id="resumen-irpf"'):
        html.index('id="repartos-irpf"')
    ]

    filas_resumen = _extraer_filas_detalle(
        resumen_html
    )

    # El resumen presenta el gasto correspondiente
    # al 50 % de titularidad.
    assert [
        "Gastos de comunidad",
        "60,00",
        "60,00",
    ] in filas_resumen

    detalle_html = html[
        html.index('id="detalle-irpf"'):
        html.index('id="totales-control-irpf"')
    ]

    filas_detalle = _extraer_filas_detalle(
        detalle_html
    )

    # El detalle conserva el importe completo
    # registrado en la contabilidad.
    assert any(
        len(fila) >= 5
        and fila[1] == "Gastos de comunidad"
        and fila[2] == "Comunidad marzo de prueba"
        and fila[4] == "120,00"
        for fila in filas_detalle
    )

    # Ya no aparece el gasto ordinario simulado.
    assert "Reparación menor" not in html


def test_irpf_muestra_reparto_espacial_real(
    consulta_irpf,
):
    """Presenta todos los repartos en una tabla compacta."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-PADRE"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        local1 = session.get(
            Inmueble,
            identificadores["IRPF-HIJO-1"],
        )

        local2 = session.get(
            Inmueble,
            identificadores["IRPF-HIJO-2"],
        )

        # El usuario contabiliza un gasto común
        # cuyo período comprende un cambio de ocupación.
        gasto_enero = ApunteContable(
            inmueble=inmueble,
            fecha=date(2025, 2, 1),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Comunidad parcial enero",
            periodo_desde=date(2025, 1, 15),
            periodo_hasta=date(2025, 2, 14),
            dia_hasta_incluido=True,
            base=31000,
            iva_importe=0,
            retencion_importe=0,
            total=31000,
            tratamiento="CONTABILIZAR",
        )

        # Contabiliza otro gasto común durante
        # un período en que ambos locales están alquilados.
        gasto_febrero = ApunteContable(
            inmueble=inmueble,
            fecha=date(2025, 2, 20),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Comunidad general febrero",
            periodo_desde=date(2025, 2, 1),
            periodo_hasta=date(2025, 2, 28),
            dia_hasta_incluido=True,
            base=10000,
            iva_importe=0,
            retencion_importe=0,
            total=10000,
            tratamiento="CONTABILIZAR",
        )

        # Los gastos conservan las participaciones
        # históricas del reparto contable.
        for apunte, base1, base2 in (
            (gasto_enero, 9300, 21700),
            (gasto_febrero, 3000, 7000),
        ):
            apunte.distribuciones = [
                DistribucionApunte(
                    inmueble=local1,
                    participacion=3000,
                    base=base1,
                    iva_importe=0,
                    retencion_importe=0,
                    total=base1,
                ),
                DistribucionApunte(
                    inmueble=local2,
                    participacion=7000,
                    base=base2,
                    iva_importe=0,
                    retencion_importe=0,
                    total=base2,
                ),
            ]

            session.add(apunte)

        session.commit()

    # El usuario consulta el informe del inmueble.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
        },
    )

    assert response.status_code == 200

    html = response.text

    repartos_html = html[
        html.index('id="repartos-irpf"'):
        html.index('id="detalle-irpf"')
    ]

    # Todos los apuntes comparten una única tabla
    # y una única cabecera.
    assert repartos_html.count("<table") == 1
    assert repartos_html.count("<thead") == 1

    # Los datos comunes de cada apunte aparecen
    # una sola vez.
    assert repartos_html.count(
        "Comunidad parcial enero"
    ) == 1

    assert repartos_html.count(
        "Comunidad general febrero"
    ) == 1

    # Las celdas compartidas abarcan todas las
    # imputaciones del apunte correspondiente.
    assert repartos_html.count('rowspan="3"') == 3
    assert repartos_html.count('rowspan="2"') == 3

    filas = _extraer_filas_detalle(
        repartos_html
    )

    # El primer gasto tiene tres destinos:
    # local 1, local 2 desalquilado y local 2 alquilado.
    assert [
        "01/02/2025",
        "Comunidad parcial enero 15/01/2025 – 14/02/2025",
        "310,00",
        "IRPF-HIJO-1 — Contrato 1",
        "31",
        "30 %",
        "93,00",
    ] in filas

    assert [
        "IRPF-HIJO-2 — Desalquilado 15/01/2025 – 31/01/2025",
        "17",
        "70 %",
        "119,00",
    ] in filas

    assert [
        "IRPF-HIJO-2 — Contrato 1 01/02/2025 – 14/02/2025",
        "14",
        "70 %",
        "98,00",
    ] in filas

    # El segundo gasto solo requiere reparto espacial.
    assert [
        "20/02/2025",
        "Comunidad general febrero 01/02/2025 – 28/02/2025",
        "100,00",
        "IRPF-HIJO-1 — Contrato 1",
        "28",
        "30 %",
        "30,00",
    ] in filas

    assert [
        "IRPF-HIJO-2 — Contrato 1",
        "28",
        "70 %",
        "70,00",
    ] in filas

    # No se repiten los totales individuales.
    assert "Total repartido" not in repartos_html

    # Una cabecera y cinco filas de imputaciones.
    assert len(filas) == 6

    assert "Seguro anual" not in repartos_html

    # El usuario exporta a Excel el mismo informe.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    inicio = _fila_resumen_irpf_xlsx(
        hoja,
        "Repartos",
    )

    cabecera = inicio + 1

    assert [
        hoja.cell(cabecera, columna).value
        for columna in range(1, 8)
    ] == [
        "Fecha",
        "Concepto y período",
        "Destino",
        "Días",
        "Participación",
        "Original (€)",
        "Importe (€)",
    ]

    primera = cabecera + 1
    segunda = primera + 3

    # Los datos comunes de los apuntes aparecen
    # una sola vez y conservan sus tipos de Excel.
    assert hoja.cell(
        primera, 1
    ).value.date() == date(2025, 2, 1)

    assert hoja.cell(
        primera, 2
    ).value == (
        "Comunidad parcial enero\n"
        "15/01/2025 – 14/02/2025"
    )

    assert hoja.cell(
        primera, 6
    ).value == 310

    assert hoja.cell(
        segunda, 1
    ).value.date() == date(2025, 2, 20)

    assert hoja.cell(
        segunda, 2
    ).value == (
        "Comunidad general febrero\n"
        "01/02/2025 – 28/02/2025"
    )

    assert hoja.cell(
        segunda, 6
    ).value == 100

    # Las celdas comunes se combinan verticalmente.
    rangos = {
        str(rango)
        for rango in hoja.merged_cells.ranges
    }

    for columna in ("A", "B", "F"):

        assert (
            f"{columna}{primera}:"
            f"{columna}{primera + 2}"
        ) in rangos

        assert (
            f"{columna}{segunda}:"
            f"{columna}{segunda + 1}"
        ) in rangos

    # Se conservan las imputaciones y los porcentajes
    # históricos de distribución.
    imputaciones = [
        (
            "IRPF-HIJO-1 — Contrato 1",
            31,
            0.3,
            93,
        ),
        (
            "IRPF-HIJO-2 — Desalquilado\n"
            "15/01/2025 – 31/01/2025",
            17,
            0.7,
            119,
        ),
        (
            "IRPF-HIJO-2 — Contrato 1\n"
            "01/02/2025 – 14/02/2025",
            14,
            0.7,
            98,
        ),
        (
            "IRPF-HIJO-1 — Contrato 1",
            28,
            0.3,
            30,
        ),
        (
            "IRPF-HIJO-2 — Contrato 1",
            28,
            0.7,
            70,
        ),
    ]

    for fila, datos in enumerate(
        imputaciones,
        start=primera,
    ):
        destino, dias, participacion, importe = datos

        assert hoja.cell(fila, 3).value == destino
        assert hoja.cell(fila, 4).value == dias

        celda_participacion = hoja.cell(fila, 5)

        assert celda_participacion.value == participacion
        assert "%" in celda_participacion.number_format

        celda_importe = hoja.cell(fila, 7)

        assert celda_importe.value == importe
        assert celda_importe.data_type == "n"

    assert not any(
        hoja.cell(fila, 1).value == "Total repartido"
        for fila in range(inicio, hoja.max_row + 1)
    )


def test_irpf_enlace_inicio_informe(consulta_irpf):
    """Permite volver al inicio sin abandonar el informe."""

    client, identificadores = consulta_irpf

    # El usuario consulta el informe de un inmueble.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-PISO"],
        },
    )

    assert response.status_code == 200

    html = response.text

    # Existe un destino al comienzo del informe.
    assert 'id="inicio-irpf"' in html

    # El usuario puede volver a dicho destino
    # desde el final del informe.
    assert 'href="#inicio-irpf"' in html
    assert "Ir al inicio del informe" in html

    assert (
        html.index('id="inicio-irpf"')
        < html.index('id="resumen-irpf"')
        < html.rindex("Volver a informes")
        < html.index('href="#inicio-irpf"')
    )


@pytest.mark.parametrize(
    (
        "derecho",
        "adquisicion",
        "gastos",
        "base_esperada",
        "total_esperado",
        "titular_esperado",
        "rendimiento_esperado",
        "apartado_renta",
    ),
    [
        (
            "PLENA_PROPIEDAD",
            12000000,
            500000,
            "100.000,00",
            "3.000,00",
            "1.500,00",
            "4.500,00",
            "Amortización del inmueble",
        ),
        (
            "USUFRUCTO",
            6000000,
            300000,
            "63.000,00",
            "1.890,00",
            "945,00",
            "5.055,00",
            "Amortización en casos especiales",
        ),
    ],
)
def test_irpf_muestra_amortizacion_real(
    consulta_irpf,
    derecho,
    adquisicion,
    gastos,
    base_esperada,
    total_esperado,
    titular_esperado,
    rendimiento_esperado,
    apartado_renta,
):
    """Justifica la amortización y la incorpora al resumen."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-PISO"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        # El usuario registra los datos completos
        # de un inmueble cuya titularidad es del 50 %.
        inmueble.tipo_derecho = derecho
        inmueble.porcentaje_titular = 5000

        inmueble.porcentaje_derecho = (
            10000
            if derecho == "PLENA_PROPIEDAD"
            else 3000
        )

        inmueble.importe_adquisicion = adquisicion
        inmueble.gastos_adquisicion = gastos

        # El inmueble está arrendado todo el ejercicio.
        inmueble.contratos[0].fecha_inicio = date(
            2025, 1, 1
        )

        if derecho == "PLENA_PROPIEDAD":
            inmueble.datos_fiscales.append(
                DatosFiscalesInmueble(
                    ejercicio=2025,
                    valor_catastral=10000000,
                    valor_suelo=2000000,
                    valor_construccion=8000000,
                    anio_revision_catastral=2018,
                    amortizacion_aplicada=0,
                )
            )

        session.commit()

    # El usuario consulta el informe anual de IRPF.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
        },
    )

    assert response.status_code == 200

    html = response.text

    # El bloque justificativo aparece antes del resumen.
    assert (
        html.index('id="amortizacion-irpf"')
        < html.index('id="resumen-irpf"')
    )

    amortizacion_html = html[
        html.index('id="amortizacion-irpf"'):
        html.index('id="resumen-irpf"')
    ]

    filas_amortizacion = _extraer_filas_detalle(
        amortizacion_html
    )

    assert [
        "Base amortizable",
        base_esperada,
    ] in filas_amortizacion

    assert [
        "Porcentaje de amortización",
        "3 %",
    ] in filas_amortizacion

    # Se muestran los dos importes que necesita
    # el usuario para la contabilidad y el IRPF.
    assert any(
        fila[:2] == [
            "Amortización total",
            total_esperado,
        ]
        for fila in filas_amortizacion
    )

    assert [
        "Amortización ajustada a la titularidad (50 %)",
        titular_esperado,
    ] in filas_amortizacion

    # Se identifica el apartado de Renta WEB.
    assert apartado_renta in amortizacion_html

    if derecho == "PLENA_PROPIEDAD":
        # Renta WEB necesita los importes de adquisición
        # correspondientes al porcentaje de titularidad.
        assert [
            "Importe de adquisición (titularidad)",
            "60.000,00",
        ] in filas_amortizacion

        assert [
            "Gastos de adquisición (titularidad)",
            "2.500,00",
        ] in filas_amortizacion

        assert [
            "Porcentaje de construcción",
            "80 %",
        ] in filas_amortizacion

    else:
        # El usufructo no utiliza la proporción catastral.
        assert "Porcentaje de construcción" not in (
            amortizacion_html
        )

    resumen_html = html[
        html.index('id="resumen-irpf"'):
        html.index('id="repartos-irpf"')
    ]

    filas_resumen = _extraer_filas_detalle(
        resumen_html
    )

    # El resumen utiliza exclusivamente la amortización
    # correspondiente a la titularidad.
    assert [
        "Amortización",
        titular_esperado,
        titular_esperado,
    ] in filas_resumen

    # Los ingresos del titular son de 6.000 euros.
    assert [
        "Ingresos íntegros",
        "6.000,00",
        "6.000,00",
    ] in filas_resumen

    assert [
        "Rendimiento neto antes de reducciones",
        rendimiento_esperado,
        rendimiento_esperado,
    ] in filas_resumen


def test_irpf_muestra_amortizacion_pendiente(
    consulta_irpf,
):
    """No presenta como definitivos importes no calculables."""

    client, identificadores = consulta_irpf

    # El usuario consulta el informe de un inmueble
    # cuyos datos de amortización todavía están incompletos.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-GARAJE"],
        },
    )

    assert response.status_code == 200

    html = response.text

    amortizacion_html = html[
        html.index('id="amortizacion-irpf"'):
        html.index('id="resumen-irpf"')
    ]

    assert "Pendiente de cálculo" in amortizacion_html

    filas_amortizacion = _extraer_filas_detalle(
        amortizacion_html
    )

    assert [
        "Amortización total",
        "—",
    ] in filas_amortizacion

    assert [
        "Amortización ajustada a la titularidad (100 %)",
        "—",
    ] in filas_amortizacion

    resumen_html = html[
        html.index('id="resumen-irpf"'):
        html.index('id="repartos-irpf"')
    ]

    filas_resumen = _extraer_filas_detalle(
        resumen_html
    )

    # Los ingresos reales siguen disponibles.
    assert [
        "Ingresos íntegros",
        "12.000,00",
        "12.000,00",
    ] in filas_resumen

    # No se generan amortizaciones ni rendimientos
    # ficticios cuando faltan datos.
    for concepto in (
        "Amortización",
        "Rendimiento neto antes de reducciones",
        "Rendimiento neto reducido",
    ):
        assert [
            concepto,
            "—",
            "—",
        ] in filas_resumen

    totales_html = html[
        html.index('id="totales-control-irpf"'):
    ]

    # El total de control conserva la indicación
    # de que el rendimiento no puede calcularse.
    assert [
        "Rendimiento neto reducido del capital inmobiliario",
        "—",
    ] in _extraer_filas_detalle(totales_html)


@pytest.mark.parametrize(
    (
        "referencia",
        "inicio",
        "porcentaje",
        "reduccion",
        "reducido",
    ),
    [
        (
            "IRPF-PISO",
            date(2023, 5, 25),
            "60 %",
            "6.543,00",
            "4.362,00",
        ),
        (
            "IRPF-PISO",
            date(2023, 5, 26),
            "50 %",
            "5.452,50",
            "5.452,50",
        ),
        (
            "IRPF-GARAJE",
            None,
            None,
            None,
            None,
        ),
        (
            "IRPF-PADRE",
            None,
            None,
            None,
            None,
        ),
    ],
)
def test_irpf_muestra_porcentaje_reduccion(
    consulta_irpf,
    referencia,
    inicio,
    porcentaje,
    reduccion,
    reducido,
):
    """Muestra la reducción únicamente para viviendas."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores[referencia]

    if referencia == "IRPF-PISO":

        session_factory = client.application.extensions[
            "contab_databases"
        ]["test"]

        with session_factory() as session:
            inmueble = session.get(
                Inmueble,
                inmueble_id,
            )

            # El usuario tiene registrados los datos
            # necesarios para calcular la amortización.
            inmueble.importe_adquisicion = 5475000
            inmueble.gastos_adquisicion = 0

            inmueble.datos_fiscales.append(
                DatosFiscalesInmueble(
                    ejercicio=2025,
                    valor_catastral=5475000,
                    valor_suelo=1825000,
                    valor_construccion=3650000,
                    anio_revision_catastral=2018,
                    amortizacion_aplicada=0,
                )
            )

            # El contrato se celebró antes o después
            # del cambio normativo de mayo de 2023.
            inmueble.contratos[0].fecha_inicio = inicio

            session.commit()

    # El usuario selecciona el inmueble y consulta
    # su informe anual.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
        },
    )

    assert response.status_code == 200

    html = response.text

    resumen_html = html[
        html.index('id="resumen-irpf"'):
        html.index('id="repartos-irpf"')
    ]

    filas = {
        fila[0]: fila
        for fila in _extraer_filas_detalle(resumen_html)
        if fila
    }

    if porcentaje is None:

        # Los garajes y locales no muestran
        # conceptos relativos a la reducción.
        assert "Porcentaje de reducción" not in filas

        assert (
            "Reducción por arrendamiento de vivienda"
            not in filas
        )

    else:

        # Se muestra el porcentaje aplicado al contrato,
        # sin un porcentaje total carente de significado.
        assert filas["Porcentaje de reducción (* Revisar)"] == [
            "Porcentaje de reducción (* Revisar)",
            porcentaje,
            "—",
        ]

        assert filas[
            "Rendimiento neto antes de reducciones"
        ] == [
            "Rendimiento neto antes de reducciones",
            "10.905,00",
            "10.905,00",
        ]

        assert filas[
            "Reducción por arrendamiento de vivienda"
        ] == [
            "Reducción por arrendamiento de vivienda",
            reduccion,
            reduccion,
        ]

        assert filas[
            "Rendimiento neto reducido"
        ] == [
            "Rendimiento neto reducido",
            reducido,
            reducido,
        ]

        # El porcentaje aparece inmediatamente antes
        # del importe de la reducción.
        conceptos = list(filas)

        assert (
            conceptos.index("Porcentaje de reducción (* Revisar)") + 1
            == conceptos.index(
                "Reducción por arrendamiento de vivienda"
            )
        )

        totales_html = html[
            html.index('id="totales-control-irpf"'):
        ]

        # El importe final de control coincide
        # con el rendimiento reducido del resumen.
        assert [
            "Rendimiento neto reducido del capital inmobiliario",
            reducido,
        ] in _extraer_filas_detalle(totales_html)


@pytest.mark.parametrize(
    ("original", "sustitucion", "identificador"),
    [
        (
            "[clasificacion_fiscal_irpf]",
            "[otra_clasificacion]",
            "clasificacion_fiscal_irpf",
        ),
        (
            "COMUNIDAD = Comunidad | DEDUCIR | GAS_COMUNIDAD",
            "",
            "GAS_COMUNIDAD",
        ),
    ],
)
def test_irpf_informa_error_configuracion_fiscal(
    consulta_irpf,
    tmp_path,
    original,
    sustitucion,
    identificador,
):
    """Detecta errores fiscales solamente al solicitar el informe."""

    client, identificadores = consulta_irpf

    parametros = {
        "anio": 2025,
        "inmueble_id": identificadores["IRPF-PISO"],
    }

    ruta_config = tmp_path / "contab.ini"

    contenido = ruta_config.read_text(
        encoding="utf-8",
    )

    # El usuario obtiene correctamente el informe.
    response = client.get(
        "/informes/irpf",
        query_string=parametros,
    )

    assert response.status_code == 200
    assert 'id="resumen-irpf"' in response.text

    # El usuario introduce un error en la configuración fiscal.
    ruta_config.write_text(
        contenido.replace(original, sustitucion, 1),
        encoding="utf-8",
    )

    # El índice de informes continúa disponible.
    response = client.get("/informes/")

    assert response.status_code == 200

    # El formulario de consulta de IRPF también está disponible.
    response = client.get("/informes/irpf")

    assert response.status_code == 200

    # Al solicitar el informe, Contab detecta el error fiscal.
    response = client.get(
        "/informes/irpf",
        query_string=parametros,
    )

    assert response.status_code == 400
    assert identificador in response.text
    assert 'id="resumen-irpf"' not in response.text

    # El usuario corrige el archivo de configuración.
    ruta_config.write_text(
        contenido,
        encoding="utf-8",
    )

    # Puede obtener nuevamente el informe sin reiniciar Contab.
    response = client.get(
        "/informes/irpf",
        query_string=parametros,
    )

    assert response.status_code == 200
    assert 'id="resumen-irpf"' in response.text


@pytest.mark.parametrize(
    (
        "referencia",
        "incluir_amortizables",
        "incluir_revision",
    ),
    [
        ("IRPF-PISO", True, True),
        ("IRPF-PADRE", True, True),
        ("IRPF-PISO", True, False),
        ("IRPF-PISO", False, True),
    ],
)
def test_irpf_muestra_gastos_complementarios(
    consulta_irpf,
    referencia,
    incluir_amortizables,
    incluir_revision,
):
    """Muestra los gastos excluidos de la deducción directa."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores[referencia]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    subdividido = referencia == "IRPF-PADRE"

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        inmueble.porcentaje_titular = 5000

        unidad = (
            session.get(
                Inmueble,
                identificadores["IRPF-HIJO-1"],
            )
            if subdividido
            else inmueble
        )

        if incluir_amortizables:
            # El usuario contabiliza una inversión
            # y una devolución parcial de su importe.
            for fecha, concepto, base, negativo in (
                (
                    date(2025, 3, 15),
                    "Mejora de prueba",
                    150000,
                    False,
                ),
                (
                    date(2025, 3, 20),
                    "Devolución de mejora",
                    10000,
                    True,
                ),
            ):
                session.add(
                    ApunteContable(
                        inmueble=unidad,
                        fecha=fecha,
                        naturaleza="GASTO",
                        categoria="GAS_INVERSIONES",
                        concepto=concepto,
                        base=base,
                        iva_importe=0,
                        retencion_importe=0,
                        total=base,
                        importe_negativo=negativo,
                        tratamiento="CONTABILIZAR",
                    )
                )

        if incluir_revision:
            # El usuario contabiliza un gasto cuyo
            # tratamiento fiscal debe revisar.
            apunte_revision = ApunteContable(
                inmueble=inmueble,
                fecha=date(2025, 1, 15),
                naturaleza="GASTO",
                categoria="GAS_SERVICIOS",
                concepto="Informe técnico de prueba",
                base=48000,
                iva_importe=0,
                retencion_importe=0,
                total=48000,
                tratamiento="CONTABILIZAR",
            )

            session.add(apunte_revision)

        referencia_unidad = unidad.referencia

        session.commit()

        apunte_revision_id = (
            apunte_revision.id
            if incluir_revision
            else None
        )

    # El usuario obtiene el informe anual.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
        },
    )

    assert response.status_code == 200

    html = response.text

    resumen_html = html[
        html.index('id="resumen-irpf"'):
        html.index('id="repartos-irpf"')
    ]

    filas_resumen = _extraer_filas_detalle(
        resumen_html,
    )

    # Ninguno de estos gastos se ha deducido
    # directamente en el resumen fiscal.
    fila_gastos = next(
        fila
        for fila in filas_resumen
        if fila[0] == "Total gastos contabilizados"
    )

    assert all(
        importe == "0,00"
        for importe in fila_gastos[1:]
    )

    # La identificación de la unidad solo es necesaria
    # en los inmuebles subdivididos.
    cabecera = ["Fecha"]

    if subdividido:
        cabecera.append("Unidad")

    cabecera.extend([
        "Categoría",
        "Concepto",
        "Importe (€)",
    ])

    id_amortizables = 'id="gastos-amortizables-irpf"'
    id_revision = 'id="gastos-pendientes-revision-irpf"'

    if incluir_amortizables:
        assert id_amortizables in html

        inicio = html.index(id_amortizables)

        fin = html.index("</section>", inicio)

        filas_amortizables = _extraer_filas_detalle(
            html[inicio:fin],
        )

        datos_unidad = (
            [referencia_unidad]
            if subdividido
            else []
        )

        # Los importes son los originales, sin aplicar
        # el 50 % de titularidad.
        assert filas_amortizables == [
            cabecera,
            [
                "15/03/2025",
                *datos_unidad,
                "Inversiones y mejoras",
                "Mejora de prueba",
                "1.500,00",
            ],
            [
                "20/03/2025",
                *datos_unidad,
                "Inversiones y mejoras",
                "Devolución de mejora",
                "-100,00",
            ],
            ["Total", "1.400,00"],
        ]

    else:
        assert id_amortizables not in html

    if incluir_revision:
        assert id_revision in html

        inicio = html.index(id_revision)

        fin = html.index("</section>", inicio)

        filas_revision = _extraer_filas_detalle(
            html[inicio:fin],
        )

        datos_unidad = (
            [referencia]
            if subdividido
            else []
        )

        # El gasto pendiente de revisión aparece por
        # su importe íntegro, aunque no sea deducible.
        assert filas_revision == [
            [*cabecera, "Acción"],
            [
                "15/01/2025",
                *datos_unidad,
                "Gastos pendientes de revisión",
                "Informe técnico de prueba",
                "480,00",
                "Editar",
            ],
            ["Total", "480,00", ""],
        ]

        # El usuario dispone de un enlace para editar
        # directamente el apunte pendiente de revisión.
        enlace = re.search(
            r"<a\b[^>]*>\s*Editar\s*</a>",
            html[inicio:fin],
        )

        assert enlace is not None

        assert (
            f'href="/contabilidad/{apunte_revision_id}/editar"'
            in enlace.group(0)
        )

        # La edición se abre en una pestaña independiente.
        assert 'target="_blank"' in enlace.group(0)

    else:
        assert id_revision not in html

    # El usuario exporta a Excel los gastos
    # que no se han deducido directamente.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    apartados = {
        fila[0].value: fila[0].row
        for fila in hoja.iter_rows(
            max_col=1,
        )
        if fila[0].value in (
            "Gastos amortizables",
            "Gastos pendientes de revisión fiscal",
        )
    }

    assert (
        "Gastos amortizables" in apartados
    ) == incluir_amortizables

    assert (
        "Gastos pendientes de revisión fiscal" in apartados
    ) == incluir_revision

    columna_categoria = 3 if subdividido else 2
    columna_concepto = 4 if subdividido else 3
    columna_importe = 7 if subdividido else 4

    letra_importe = (
        "G" if subdividido else "D"
    )

    if incluir_amortizables:

        inicio = apartados["Gastos amortizables"]

        # En los inmuebles subdivididos se identifica
        # la unidad a la que corresponde la inversión.
        primera = next(
            fila[0].row
            for fila in hoja.iter_rows(
                min_row=inicio + 1,
            )
            if fila[0].value == "Fecha"
        ) + 1

        if subdividido:
            assert hoja.cell(
                primera, 2
            ).value == referencia_unidad

        assert hoja.cell(
            primera, columna_categoria
        ).value == "Inversiones y mejoras"

        assert hoja.cell(
            primera, columna_concepto
        ).value == "Mejora de prueba"

        assert hoja.cell(
            primera, columna_importe
        ).value == 1500

        assert hoja.cell(
            primera + 1, columna_concepto
        ).value == "Devolución de mejora"

        assert hoja.cell(
            primera + 1, columna_importe
        ).value == -100

        # El total se recalcula a partir de los
        # importes completos, incluida la devolución.
        assert hoja.cell(
            primera + 2, 1
        ).value == "Total"

        assert hoja.cell(
            primera + 2, columna_importe
        ).value == (
            f"=ROUND(SUM({letra_importe}{primera}:"
            f"{letra_importe}{primera + 1}),2)"
        )

    if incluir_revision:

        inicio = apartados[
            "Gastos pendientes de revisión fiscal"
        ]

        primera = next(
            fila[0].row
            for fila in hoja.iter_rows(
                min_row=inicio + 1,
            )
            if fila[0].value == "Fecha"
        ) + 1

        if subdividido:
            assert hoja.cell(
                primera, 2
            ).value == referencia

        assert hoja.cell(
            primera, columna_categoria
        ).value == "Gastos pendientes de revisión"

        assert hoja.cell(
            primera, columna_concepto
        ).value == "Informe técnico de prueba"

        assert hoja.cell(
            primera, columna_importe
        ).value == 480

        assert hoja.cell(
            primera + 1, 1
        ).value == "Total"

        assert hoja.cell(
            primera + 1, columna_importe
        ).value == (
            f"=ROUND(SUM({letra_importe}{primera}:"
            f"{letra_importe}{primera}),2)"
        )

    # Los gastos complementarios no modifican
    # los gastos deducibles de los contratos.
    fila_gastos = _fila_resumen_irpf_xlsx(
        hoja,
        "Total gastos contabilizados",
    )

    numero_contratos = 2 if subdividido else 1

    for columna in range(
        4,
        4 + numero_contratos,
    ):
        assert hoja.cell(
            fila_gastos,
            columna,
        ).value == 0


@pytest.mark.parametrize(
    ("incluir_restantes", "incluir_sin_nif"),
    [
        (False, False),
        (True, False),
        (False, True),
        (True, True),
    ],
)
def test_irpf_muestra_desglose_proveedores(
    consulta_irpf,
    incluir_restantes,
    incluir_sin_nif,
):
    """Presenta los datos de proveedores para Renta WEB."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-PISO"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        inmueble.porcentaje_titular = 5000

        # El usuario contabiliza gastos de dos proveedores
        # que podrán identificarse individualmente.
        apuntes = [
            ("NIF-A", "Empresa A", "Limpieza", 40000),
            ("NIF-B", "Empresa B", "Vigilancia", 30000),
        ]

        if incluir_restantes:
            # Existe otro proveedor que no cabe
            # individualmente en Renta WEB.
            apuntes.append(
                (
                    "NIF-C",
                    "Empresa C",
                    "Desinfección",
                    9000,
                )
            )

        if incluir_sin_nif:
            # El usuario ha registrado gastos cuyo NIF
            # todavía no ha cumplimentado.
            apuntes.extend([
                (
                    "",
                    "Empresa D",
                    "Limpieza adicional",
                    6000,
                ),
                (
                    "",
                    "Empresa E",
                    "Otro servicio",
                    4000,
                ),
            ])

        apuntes_resto = []

        for numero, datos in enumerate(
            apuntes,
            start=1,
        ):
            nif, nombre, concepto, base = datos

            apunte = ApunteContable(
                inmueble=inmueble,
                fecha=date(2025, 3, numero),
                naturaleza="GASTO",
                categoria="GAS_SERVICIOS_PERSONALES",
                concepto=concepto,
                tercero_nif=nif,
                tercero_nombre=nombre,
                base=base,
                iva_importe=0,
                retencion_importe=0,
                total=base,
                tratamiento="CONTABILIZAR",
            )

            session.add(apunte)

            if numero > 2:
                apuntes_resto.append(apunte)

        session.flush()

        identificadores_resto = [
            apunte.id
            for apunte in apuntes_resto
        ]

        session.commit()

    # El usuario obtiene el informe anual de IRPF.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
        },
    )

    assert response.status_code == 200

    html = response.text

    inicio = html.index(
        'id="desglose-proveedores-irpf"'
    )

    fin = html.index("</section>", inicio)

    apartado = html[inicio:fin]

    # El desglose aparece inmediatamente después
    # del resumen y antes de los repartos.
    assert (
        html.index('id="resumen-irpf"')
        < inicio
        < html.index('id="repartos-irpf"')
    )

    assert "Desglose de gastos por proveedores" in apartado
    assert "IRPF-PISO — Contrato 1" in apartado
    assert "Servicios personales de terceros" in apartado

    # Los importes mostrados corresponden
    # al 50 % de titularidad.
    filas_esperadas = [
        ["NIF", "Proveedor", "Importe (€)"],
        ["NIF-A", "Empresa A", "200,00"],
        ["NIF-B", "Empresa B", "150,00"],
    ]

    resto = (
        (45 if incluir_restantes else 0)
        + (50 if incluir_sin_nif else 0)
    )

    if resto:
        filas_esperadas.append(
            ["", "Resto gastos", f"{resto},00"]
        )

    filas_esperadas.append(
        ["Total", f"{350 + resto},00"]
    )

    # El detalle del resto se presenta solamente
    # cuando existen apuntes que lo justifican.
    if resto:
        filas_esperadas.append([
            "Fecha",
            "NIF",
            "Proveedor / Concepto",
            "Importe (€)",
            "Acción",
        ])

        if incluir_restantes:
            filas_esperadas.extend([
                [
                    "03/03/2025",
                    "NIF-C",
                    "Empresa C Desinfección",
                    "45,00",
                    "Editar",
                ],
                [
                    "Subtotal proveedores restantes",
                    "45,00",
                    "",
                ],
            ])

        if incluir_sin_nif:
            dia = 4 if incluir_restantes else 3

            filas_esperadas.extend([
                [
                    f"{dia:02}/03/2025",
                    "Sin NIF",
                    "Empresa D Limpieza adicional",
                    "30,00",
                    "Editar",
                ],
                [
                    f"{dia + 1:02}/03/2025",
                    "Sin NIF",
                    "Empresa E Otro servicio",
                    "20,00",
                    "Editar",
                ],
                [
                    "Subtotal gastos sin NIF",
                    "50,00",
                    "",
                ],
            ])

        filas_esperadas.append(
            ["Total resto gastos", f"{resto},00", ""]
        )

    assert (
        _extraer_filas_detalle(apartado)
        == filas_esperadas
    )

    # Todos los apuntes incluidos en el resto tienen
    # un enlace de edición al apunte correspondiente.
    enlaces = re.findall(
        r"<a\b[^>]*>\s*Editar\s*</a>",
        apartado,
    )

    assert len(enlaces) == len(identificadores_resto)

    for enlace, apunte_id in zip(
        enlaces,
        identificadores_resto,
    ):
        assert (
            f'href="/contabilidad/{apunte_id}/editar"'
            in enlace
        )

        assert 'target="_blank"' in enlace


def test_irpf_muestra_proveedores_por_contrato(
    consulta_irpf,
):
    """Presenta separadamente los proveedores de cada contrato."""

    client, identificadores = consulta_irpf

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        # El usuario contabiliza gastos registrados
        # en los dos locales de un inmueble subdividido.
        for numero, importe in (
            (1, 15000),
            (2, 25000),
        ):
            unidad = session.get(
                Inmueble,
                identificadores[f"IRPF-HIJO-{numero}"],
            )

            session.add(
                ApunteContable(
                    inmueble=unidad,
                    fecha=date(2025, 3, 5),
                    naturaleza="GASTO",
                    categoria="GAS_SERVICIOS_PERSONALES",
                    concepto=f"Servicio local {numero}",
                    tercero_nif=f"NIF-{numero}",
                    tercero_nombre=f"Proveedor {numero}",
                    base=importe,
                    iva_importe=0,
                    retencion_importe=0,
                    total=importe,
                    tratamiento="CONTABILIZAR",
                )
            )

        session.commit()

    # El usuario consulta el informe del inmueble padre.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-PADRE"],
        },
    )

    assert response.status_code == 200

    html = response.text

    inicio = html.index(
        'id="desglose-proveedores-irpf"'
    )

    fin = html.index("</section>", inicio)

    apartado = html[inicio:fin]

    # Los contratos aparecen separadamente y
    # en el orden establecido en el informe.
    inicio1 = apartado.index(
        "IRPF-HIJO-1 — Contrato 1"
    )

    inicio2 = apartado.index(
        "IRPF-HIJO-2 — Contrato 1"
    )

    assert inicio1 < inicio2

    filas1 = _extraer_filas_detalle(
        apartado[inicio1:inicio2],
    )

    filas2 = _extraer_filas_detalle(
        apartado[inicio2:],
    )

    assert filas1 == [
        ["NIF", "Proveedor", "Importe (€)"],
        ["NIF-1", "Proveedor 1", "150,00"],
        ["Total", "150,00"],
    ]

    assert filas2 == [
        ["NIF", "Proveedor", "Importe (€)"],
        ["NIF-2", "Proveedor 2", "250,00"],
        ["Total", "250,00"],
    ]

    assert "Detalle del resto de gastos" not in apartado


@pytest.mark.parametrize(
    "reparaciones",
    [0, 1500000],
)
def test_irpf_muestra_limite_gastos(
    consulta_irpf,
    reparaciones,
):
    """Presenta el límite únicamente cuando resulta aplicable."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-PISO"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        inmueble.porcentaje_titular = 5000

        # El usuario contabiliza una reparación
        # cuyo importe supera los ingresos anuales.
        if reparaciones:
            session.add(
                ApunteContable(
                    inmueble=inmueble,
                    fecha=date(2025, 3, 5),
                    naturaleza="GASTO",
                    categoria="GAS_REPARACIONES",
                    concepto="Reparación extraordinaria",
                    tercero_nif="NIF-REPARADOR",
                    base=reparaciones,
                    iva_importe=0,
                    retencion_importe=0,
                    total=reparaciones,
                    tratamiento="CONTABILIZAR",
                )
            )

        session.commit()

    # El usuario consulta el informe anual.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
        },
    )

    assert response.status_code == 200

    html = response.text

    if not reparaciones:
        assert 'id="limite-gastos-irpf"' not in html
        return

    # El informe muestra los importes fiscales
    # correspondientes al 50 % de titularidad.
    inicio = html.index('id="limite-gastos-irpf"')
    fin = html.index("</section>", inicio)

    filas = _extraer_filas_detalle(
        html[inicio:fin]
    )

    assert [
        "Ingresos íntegros",
        "6.000,00",
    ] in filas

    assert [
        "Gastos de reparación y conservación del ejercicio",
        "7.500,00",
    ] in filas

    assert [
        "Límite de deducción",
        "6.000,00",
    ] in filas

    assert [
        "Gastos deducibles en el ejercicio",
        "6.000,00",
    ] in filas

    assert [
        "Gastos pendientes de deducción",
        "1.500,00",
    ] in filas

    assert [
        "Ejercicios en los que podrán deducirse",
        "2026–2029",
    ] in filas


def test_irpf_muestra_limite_gastos_ingresos_negativos(
    consulta_irpf,
):
    """Distingue los ingresos negativos del límite de deducción."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-PISO"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        inmueble.porcentaje_titular = 5000

        # El usuario contabiliza una rectificación
        # superior a los ingresos del ejercicio.
        session.add(
            ApunteContable(
                inmueble=inmueble,
                fecha=date(2025, 3, 5),
                naturaleza="INGRESO",
                categoria="ING_INGRESOS",
                subcategoria="ALQUILERES",
                concepto="Rectificación de alquileres",
                base=1400000,
                iva_importe=0,
                retencion_importe=0,
                total=1400000,
                importe_negativo=True,
                tratamiento="CONTABILIZAR",
            )
        )

        # Contabiliza también un gasto de reparación.
        session.add(
            ApunteContable(
                inmueble=inmueble,
                fecha=date(2025, 4, 5),
                naturaleza="GASTO",
                categoria="GAS_REPARACIONES",
                concepto="Reparación",
                base=60000,
                iva_importe=0,
                retencion_importe=0,
                total=60000,
                tratamiento="CONTABILIZAR",
            )
        )

        session.commit()

    # El usuario consulta el informe anual.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
        },
    )

    assert response.status_code == 200

    html = response.text

    inicio = html.index('id="limite-gastos-irpf"')
    fin = html.index("</section>", inicio)

    filas = _extraer_filas_detalle(
        html[inicio:fin]
    )

    # Los ingresos conservan su signo,
    # pero el límite no puede ser negativo.
    assert [
        "Ingresos íntegros",
        "-1.000,00",
    ] in filas

    assert [
        "Gastos de reparación y conservación del ejercicio",
        "300,00",
    ] in filas

    assert [
        "Límite de deducción",
        "0,00",
    ] in filas

    assert [
        "Gastos deducibles en el ejercicio",
        "0,00",
    ] in filas

    assert [
        "Gastos pendientes de deducción",
        "300,00",
    ] in filas


@pytest.fixture
def consulta_registro_amortizacion(consulta_irpf):
    """Prepara un inmueble con amortización calculable."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-PISO"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        inmueble.porcentaje_titular = 5000
        inmueble.importe_adquisicion = 12000000
        inmueble.gastos_adquisicion = 500000

        inmueble.contratos[0].fecha_inicio = date(
            2025, 1, 1
        )

        inmueble.datos_fiscales = [
            DatosFiscalesInmueble(
                ejercicio=ejercicio,
                valor_catastral=10000000,
                valor_suelo=2000000,
                valor_construccion=8000000,
                anio_revision_catastral=2018,
                amortizacion_aplicada=amortizacion,
            )
            for ejercicio, amortizacion in (
                (2024, 250000),
                (2025, 0),
                (2026, 170000),
            )
        ]

        session.commit()

    return client, inmueble_id


@pytest.mark.parametrize(
    (
        "registrada",
        "anterior",
        "calculada",
        "texto_calculada",
    ),
    [
        (0, 250000, 300000, "3.000,00"),
        (120000, 250000, 300000, "3.000,00"),
        (300000, 250000, 300000, "3.000,00"),
        (120000, 10000000, 0, "0,00"),
    ],
)
def test_irpf_registra_amortizacion(
    consulta_registro_amortizacion,
    registrada,
    anterior,
    calculada,
    texto_calculada,
):
    """Registra exclusivamente la amortización del ejercicio."""

    client, inmueble_id = consulta_registro_amortizacion

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        datos = {
            dato.ejercicio: dato
            for dato in inmueble.datos_fiscales
        }

        datos[2024].amortizacion_aplicada = anterior
        datos[2025].amortizacion_aplicada = registrada

        session.commit()

    parametros = {
        "anio": "2025",
        "inmueble_id": inmueble_id,
    }

    # El usuario consulta el informe de IRPF.
    response = client.get(
        "/informes/irpf",
        query_string=parametros,
    )

    assert response.status_code == 200

    html = response.text

    apartado = html[
        html.index('id="amortizacion-irpf"'):
        html.index('id="resumen-irpf"')
    ]

    filas = _extraer_filas_detalle(apartado)

    # La acción Registrar aparece en la misma fila
    # que la amortización total, cuando es necesaria.
    fila_amortizacion = [
        "Amortización total",
        texto_calculada,
    ]

    if registrada != calculada:
        fila_amortizacion.append("Registrar")

    assert fila_amortizacion in filas

    # Consultar el informe no modifica los datos fiscales.
    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        datos = {
            dato.ejercicio: dato
            for dato in inmueble.datos_fiscales
        }

        assert (
            datos[2025].amortizacion_aplicada
            == registrada
        )

    if registrada == calculada:
        # No es necesario registrar nuevamente
        # una amortización que ya coincide.
        assert (
            'id="registro-amortizacion-irpf"'
            not in apartado
        )
        return

    formulario = re.search(
        r'<form\b[^>]*id="registro-amortizacion-irpf"'
        r'[^>]*>.*?</form>',
        apartado,
        flags=re.DOTALL,
    )

    assert formulario is not None

    assert 'method="post"' in formulario.group()
    assert "no-imprimir" in formulario.group()
    assert "Registrar" in formulario.group()

    # El usuario confirma el registro de la amortización.
    response = client.post(
        "/informes/irpf",
        query_string=parametros,
        data={
            "accion": "registrar_amortizacion",
            "amortizacion_esperada": str(calculada),
        },
    )

    assert response.status_code in (302, 303)

    # Contab vuelve al informe del mismo inmueble
    # y ejercicio.
    destino = urlsplit(response.headers["Location"])

    assert destino.path == "/informes/irpf"

    assert parse_qs(destino.query) == {
        "anio": ["2025"],
        "inmueble_id": [str(inmueble_id)],
    }

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        datos = {
            dato.ejercicio: dato
            for dato in inmueble.datos_fiscales
        }

        # Se registra el importe completo,
        # no el correspondiente al 50 % de titularidad.
        assert (
            datos[2025].amortizacion_aplicada
            == calculada
        )

        # No se modifican los restantes datos fiscales.
        assert datos[2025].valor_catastral == 10000000
        assert datos[2025].valor_suelo == 2000000
        assert datos[2025].valor_construccion == 8000000
        assert datos[2025].anio_revision_catastral == 2018

        # No se modifican otros ejercicios.
        assert (
            datos[2024].amortizacion_aplicada
            == anterior
        )

        assert (
            datos[2026].amortizacion_aplicada
            == 170000
        )

        assert len(datos) == 3

    # El usuario vuelve al informe y comprueba
    # que ya no se ofrece registrar la amortización.
    response = client.get(
        response.headers["Location"]
    )

    assert response.status_code == 200

    html = response.text

    apartado = html[
        html.index('id="amortizacion-irpf"'):
        html.index('id="resumen-irpf"')
    ]

    assert [
        "Amortización total",
        texto_calculada,
    ] in _extraer_filas_detalle(apartado)

    assert (
        'id="registro-amortizacion-irpf"'
        not in apartado
    )


@pytest.mark.parametrize(
    "supuesto",
    [
        "sin_datos_fiscales",
        "sin_calculo",
        "importe_distinto",
        "sin_accion",
    ],
)
def test_irpf_rechaza_registro_amortizacion(
    consulta_registro_amortizacion,
    supuesto,
):
    """Impide registrar una amortización no válida."""

    client, inmueble_id = consulta_registro_amortizacion

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        datos = {
            dato.ejercicio: dato
            for dato in inmueble.datos_fiscales
        }

        if supuesto == "sin_datos_fiscales":
            # El usufructo permite calcular la amortización
            # aun sin datos fiscales del ejercicio.
            inmueble.tipo_derecho = "USUFRUCTO"
            inmueble.porcentaje_derecho = 3000

            session.delete(datos[2025])

        elif supuesto == "sin_calculo":
            # Se elimina un dato imprescindible
            # para calcular la amortización.
            inmueble.importe_adquisicion = 0

        session.commit()

    parametros = {
        "anio": "2025",
        "inmueble_id": inmueble_id,
    }

    # El usuario consulta el informe.
    response = client.get(
        "/informes/irpf",
        query_string=parametros,
    )

    assert response.status_code == 200

    if supuesto in (
        "sin_datos_fiscales",
        "sin_calculo",
    ):
        assert (
            'id="registro-amortizacion-irpf"'
            not in response.text
        )

    formulario = {
        "accion": "registrar_amortizacion",
        "amortizacion_esperada": "300000",
    }

    if supuesto == "importe_distinto":
        # El importe confirmado no coincide con
        # el calculado por el servidor.
        formulario["amortizacion_esperada"] = "150000"

    elif supuesto == "sin_accion":
        formulario.pop("accion")

    # Se intenta realizar un registro no válido.
    response = client.post(
        "/informes/irpf",
        query_string=parametros,
        data=formulario,
    )

    assert response.status_code == 400

    # El intento no ha modificado los datos fiscales.
    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        datos = {
            dato.ejercicio: dato
            for dato in inmueble.datos_fiscales
        }

        if supuesto == "sin_datos_fiscales":
            assert 2025 not in datos
        else:
            assert datos[2025].amortizacion_aplicada == 0

        assert (
            datos[2024].amortizacion_aplicada
            == 250000
        )

        assert (
            datos[2026].amortizacion_aplicada
            == 170000
        )


@pytest.mark.parametrize(
    (
        "entrada",
        "porcentaje",
        "reduccion",
        "reducido",
    ),
    [
        ("70", "70", "3.150,00", "1.350,00"),
        ("0", "0", "0,00", "4.500,00"),
        (
            "72,5", "72,50",
            "3.262,50", "1.237,50",
        ),
    ],
)
def test_irpf_recalcula_reduccion(
    consulta_registro_amortizacion,
    entrada,
    porcentaje,
    reduccion,
    reducido,
):
    """Recalcula el informe con el porcentaje indicado."""

    client, inmueble_id = consulta_registro_amortizacion

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        contrato_id = inmueble.contratos[0].id

    campo = f"reduccion_{contrato_id}"

    parametros = {
        "anio": "2025",
        "inmueble_id": inmueble_id,
    }

    # El usuario consulta el informe por primera vez.
    response = client.get(
        "/informes/irpf",
        query_string=parametros,
    )

    assert response.status_code == 200

    html = response.text

    formulario = re.search(
        r'<form\b[^>]*id="reducciones-irpf"'
        r'[^>]*>.*?</form>',
        html,
        flags=re.DOTALL,
    )

    assert formulario is not None
    assert "no-imprimir" in formulario.group()
    assert 'method="get"' in formulario.group()

    assert (
        formulario.start()
        < html.index("<h3>Datos del inmueble</h3>")
    )

    control = re.search(
        rf'<input\b[^>]*name="{campo}"[^>]*>',
        formulario.group(),
    )

    assert control is not None
    assert 'value="50"' in control.group()

    # El usuario modifica el porcentaje y recalcula.
    response = client.get(
        "/informes/irpf",
        query_string={
            **parametros,
            campo: entrada,
        },
    )

    assert response.status_code == 200

    html = response.text

    control = re.search(
        rf'<input\b[^>]*name="{campo}"[^>]*>',
        html,
    )

    assert control is not None

    assert f'value="{porcentaje}"' in control.group()

    resumen_html = html[
        html.index('id="resumen-irpf"'):
        html.index('id="repartos-irpf"')
    ]

    filas = _extraer_filas_detalle(resumen_html)

    # El resumen imprimible refleja el nuevo porcentaje.
    assert [
        "Porcentaje de reducción (* Revisar)",
        f"{porcentaje} %",
        "—",
    ] in filas

    assert [
        "Rendimiento neto antes de reducciones",
        "4.500,00",
        "4.500,00",
    ] in filas

    assert [
        "Reducción por arrendamiento de vivienda",
        reduccion,
        reduccion,
    ] in filas

    assert [
        "Rendimiento neto reducido",
        reducido,
        reducido,
    ] in filas

    # También se actualiza el total general de control.
    totales_html = html[
        html.index('id="totales-control-irpf"'):
    ]

    assert [
        "Rendimiento neto reducido del capital inmobiliario",
        reducido,
    ] in _extraer_filas_detalle(totales_html)

    # El usuario pulsa Consultar y recupera
    # el porcentaje ordinario.
    response = client.get(
        "/informes/irpf",
        query_string=parametros,
    )

    assert response.status_code == 200

    control = re.search(
        rf'<input\b[^>]*name="{campo}"[^>]*>',
        response.text,
    )

    assert control is not None
    assert 'value="50"' in control.group()


@pytest.mark.parametrize(
    "porcentaje",
    ["-1", "101", "NaN", "abc", "50,001"],
)
def test_irpf_rechaza_porcentaje_reduccion_invalido(
    consulta_registro_amortizacion,
    porcentaje,
):
    """Rechaza porcentajes no válidos."""

    client, inmueble_id = consulta_registro_amortizacion

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        contrato_id = inmueble.contratos[0].id

    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            f"reduccion_{contrato_id}": porcentaje,
        },
    )

    assert response.status_code == 400


@pytest.mark.parametrize(
    ("referencia", "referencia_contrato"),
    [
        ("IRPF-GARAJE", "IRPF-GARAJE"),
        ("IRPF-PADRE", "IRPF-HIJO-1"),
        ("IRPF-PISO", "IRPF-GARAJE"),
    ],
)
def test_irpf_rechaza_reduccion_contrato_no_aplicable(
    consulta_irpf,
    referencia,
    referencia_contrato,
):
    """Solo admite reducciones de contratos de vivienda propios."""

    client, identificadores = consulta_irpf

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            identificadores[referencia_contrato],
        )

        contrato_id = inmueble.contratos[0].id

    parametros = {
        "anio": "2025",
        "inmueble_id": identificadores[referencia],
    }

    # Los inmuebles que no son viviendas
    # no muestran controles de reducción.
    if referencia != "IRPF-PISO":
        response = client.get(
            "/informes/irpf",
            query_string=parametros,
        )

        assert response.status_code == 200

        assert (
            'id="reducciones-irpf"'
            not in response.text
        )

    # Se intenta aplicar una reducción a un contrato
    # no admisible o perteneciente a otro inmueble.
    response = client.get(
        "/informes/irpf",
        query_string={
            **parametros,
            f"reduccion_{contrato_id}": "70",
        },
    )

    assert response.status_code == 400


def test_irpf_registro_amortizacion_conserva_reduccion(
    consulta_registro_amortizacion,
):
    """Conserva la reducción indicada al registrar la amortización."""

    client, inmueble_id = consulta_registro_amortizacion

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        contrato_id = inmueble.contratos[0].id

    campo = f"reduccion_{contrato_id}"

    # El usuario consulta el informe con una reducción
    # personalizada del 70 %.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            campo: "70",
        },
    )

    assert response.status_code == 200

    # Se localiza el formulario de registro
    # tal como aparece en el informe.
    formulario = re.search(
        r'<form\b[^>]*id="registro-amortizacion-irpf"'
        r'[^>]*action="([^"]+)"',
        response.text,
        flags=re.DOTALL,
    )

    assert formulario is not None

    accion = unescape(formulario.group(1))

    parametros = parse_qs(
        urlsplit(accion).query
    )

    assert parametros[campo] == ["70"]

    # El usuario registra la amortización.
    response = client.post(
        accion,
        data={
            "accion": "registrar_amortizacion",
            "amortizacion_esperada": "300000",
        },
    )

    assert response.status_code in (302, 303)

    destino = response.headers["Location"]

    parametros = parse_qs(
        urlsplit(destino).query
    )

    assert parametros[campo] == ["70"]

    # El informe conserva el porcentaje indicado
    # después de registrar la amortización.
    response = client.get(destino)

    assert response.status_code == 200

    assert [
        "Porcentaje de reducción (* Revisar)",
        "70 %",
        "—",
    ] in _extraer_filas_detalle(response.text)


def test_irpf_xlsx_pantalla_inicial(
    consulta_irpf,
):
    """Solo ofrece exportar cuando se ha obtenido un informe."""

    client, _ = consulta_irpf

    # El usuario accede al informe de IRPF
    # sin seleccionar todavía un inmueble.
    response = client.get("/informes/irpf")

    assert response.status_code == 200

    assert "Exportar a Excel" not in response.text

    assert (
        _extraer_enlace_exportacion_irpf(
            response.text
        ) is None
    )


def test_irpf_xlsx_exporta_inmueble(
    consulta_registro_amortizacion,
):
    """Exporta el informe consultado en una única hoja."""

    client, inmueble_id = consulta_registro_amortizacion

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        contrato_id = inmueble.contratos[0].id

    campo = f"reduccion_{contrato_id}"

    # El usuario consulta el informe aplicando
    # un porcentaje de reducción personalizado.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            campo: "70",
        },
    )

    assert response.status_code == 200

    assert "Exportar a Excel" in response.text

    enlace = _extraer_enlace_exportacion_irpf(
        response.text
    )

    assert enlace is not None

    # La exportación conserva todos los parámetros
    # utilizados para obtener el informe.
    partes = urlsplit(enlace)

    assert partes.path == "/informes/irpf"

    assert parse_qs(partes.query) == {
        "anio": ["2025"],
        "inmueble_id": [str(inmueble_id)],
        campo: ["70"],
        "exportar": ["xlsx"],
    }

    # El usuario pulsa Exportar a Excel.
    response = client.get(enlace)

    assert response.status_code == 200

    assert response.mimetype == (
        "application/vnd.openxmlformats-officedocument."
        "spreadsheetml.sheet"
    )

    disposicion = response.headers[
        "Content-Disposition"
    ]

    assert "attachment" in disposicion

    assert (
        "irpf_2025_IRPF-PISO.xlsx"
        in disposicion
    )

    # El usuario abre el archivo descargado.
    libro = load_workbook(
        BytesIO(response.data)
    )

    assert libro.sheetnames == [
        "IRPF-PISO",
    ]

    hoja = libro.active

    assert hoja["A1"].value == (
        "IRPF. Informe anual — Ejercicio 2025"
    )

    assert hoja["A2"].value == (
        "IRPF-PISO — Piso alquilado"
    )

    # Los datos identificativos corresponden
    # al inmueble seleccionado.
    assert "Calle del Piso, 10" in (
        _celda_dato_irpf_xlsx(
            hoja,
            "Dirección",
        ).value
    )

    assert _celda_dato_irpf_xlsx(
        hoja,
        "Referencia catastral",
    ).value == "1234567VK4713A0001AB"

    assert _celda_dato_irpf_xlsx(
        hoja,
        "Tipo de derecho",
    ).value == "Plena propiedad"

    assert _celda_dato_irpf_xlsx(
        hoja,
        "Tipo de adquisición",
    ).value == "Onerosa"

    # Los porcentajes son valores numéricos de Excel.
    for etiqueta, esperado in (
        ("Titularidad", 0.5),
        ("Porcentaje del derecho", 1),
    ):
        celda = _celda_dato_irpf_xlsx(
            hoja,
            etiqueta,
        )

        assert celda.value == esperado
        assert celda.data_type == "n"
        assert "%" in celda.number_format

    # Las fechas se exportan como fechas,
    # no como cadenas de texto.
    celda = _celda_dato_irpf_xlsx(
        hoja,
        "Fecha de adquisición",
    )

    assert celda.is_date
    assert celda.value.date() == date(2020, 1, 1)

    # Los importes se expresan en euros y corresponden
    # al inmueble completo, antes de aplicar la titularidad.
    for etiqueta, esperado in (
        ("Importe de adquisición", 120000),
        ("Gastos de adquisición", 5000),
        ("Valor catastral", 100000),
        ("Valor del suelo", 20000),
        ("Valor de construcción", 80000),
        (
            "Amortización registrada en ejercicios anteriores",
            2500,
        ),
    ):
        celda = _celda_dato_irpf_xlsx(
            hoja,
            etiqueta,
        )

        assert celda.value == esperado
        assert celda.data_type == "n"
        assert "0.00" in celda.number_format

    assert _celda_dato_irpf_xlsx(
        hoja,
        "Última revisión catastral",
    ).value == 2018

    # El documento permite realizar ajustes manuales.
    assert hoja.protection.sheet is False

    # La impresión se ajusta al ancho de una página,
    # sin limitar el número de páginas en altura.
    assert hoja.page_setup.fitToWidth == 1
    assert hoja.page_setup.fitToHeight == 0

    assert hoja.print_area

    # Todos los datos de identificación y fiscales
    # se alinean a la izquierda.
    for etiqueta in (
        "Dirección",
        "Referencia catastral",
        "Tipo de derecho",
        "Titularidad",
        "Porcentaje del derecho",
        "Fecha de adquisición",
        "Tipo de adquisición",
        "Importe de adquisición",
        "Gastos de adquisición",
        "Valor catastral",
        "Valor del suelo",
        "Valor de construcción",
        "Última revisión catastral",
        "Amortización registrada en ejercicios anteriores",
    ):
        assert _celda_dato_irpf_xlsx(
            hoja,
            etiqueta,
        ).alignment.horizontal == "left"


def test_irpf_xlsx_exporta_inmueble_subdividido(
    consulta_irpf,
):
    """Incluye las unidades del inmueble en una única hoja."""

    client, identificadores = consulta_irpf

    # El usuario exporta el informe del inmueble padre.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-PADRE"],
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    assert libro.sheetnames == [
        "IRPF-PADRE",
    ]

    hoja = libro.active

    assert hoja["A2"].value == (
        "IRPF-PADRE — Inmueble subdividido"
    )

    # Se identifican los locales y sus porcentajes
    # de participación dentro de la misma hoja.
    for referencia, descripcion, participacion in (
        ("IRPF-HIJO-1", "Local 1", 0.4),
        ("IRPF-HIJO-2", "Local 2", 0.6),
    ):
        filas = [
            fila
            for fila in hoja.iter_rows()
            if any(
                celda.value == referencia
                for celda in fila
            )
            and any(
                celda.value == descripcion
                for celda in fila
            )
        ]

        assert len(filas) == 1

        assert any(
            celda.value == participacion
            and celda.data_type == "n"
            and "%" in celda.number_format
            for celda in filas[0]
        )


def test_irpf_xlsx_datos_fiscales_desconocidos(
    consulta_irpf,
):
    """Distingue los importes desconocidos de los ceros."""

    client, identificadores = consulta_irpf

    # El usuario exporta el informe de un inmueble
    # que todavía no tiene datos fiscales del ejercicio.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-GARAJE"],
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    for etiqueta in (
        "Valor catastral",
        "Valor del suelo",
        "Valor de construcción",
        "Última revisión catastral",
        "Amortización registrada en ejercicios anteriores",
    ):
        assert _celda_dato_irpf_xlsx(
            hoja,
            etiqueta,
        ).value is None

    # Un importe registrado igual a cero sí constituye
    # un valor numérico conocido.
    celda = _celda_dato_irpf_xlsx(
        hoja,
        "Importe de adquisición",
    )

    assert celda.value == 0
    assert celda.data_type == "n"


def test_irpf_xlsx_exige_inmueble(
    consulta_irpf,
):
    """No permite exportar sin seleccionar un inmueble."""

    client, _ = consulta_irpf

    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 400


@pytest.mark.parametrize(
    ("porcentaje", "valor_porcentaje"),
    [
        ("70", 0.7),
        ("0", 0),
    ],
)
def test_irpf_xlsx_resumen_contrato(
    consulta_registro_amortizacion,
    porcentaje,
    valor_porcentaje,
):
    """Exporta el resumen con fórmulas y datos editables."""

    client, inmueble_id = consulta_registro_amortizacion

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        contrato_id = inmueble.contratos[0].id

        # El usuario contabiliza un gasto de comunidad.
        session.add(
            ApunteContable(
                inmueble=inmueble,
                fecha=date(2025, 3, 5),
                naturaleza="GASTO",
                categoria="GAS_COMUNIDAD",
                concepto="Cuota de comunidad",
                base=100000,
                iva_importe=0,
                retencion_importe=0,
                total=100000,
                tratamiento="CONTABILIZAR",
            )
        )

        session.commit()

    # El usuario exporta el informe aplicando
    # su porcentaje personalizado.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            f"reduccion_{contrato_id}": porcentaje,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    # Los datos justificativos de la amortización
    # corresponden al inmueble completo.
    base = _celda_dato_irpf_xlsx(
        hoja,
        "Base amortizable",
    )

    assert base.value == 100000

    tasa = _celda_dato_irpf_xlsx(
        hoja,
        "Porcentaje de amortización",
    )

    assert tasa.value == 0.03

    anual = _celda_dato_irpf_xlsx(
        hoja,
        "Amortización anual",
    )

    assert anual.value == (
        f"=ROUND({base.coordinate}"
        f"*{tasa.coordinate},2)"
    )

    # La amortización aplicada es editable y
    # corresponde al 100 % del inmueble.
    completa = _celda_dato_irpf_xlsx(
        hoja,
        "Amortización total",
    )

    assert completa.value == 3000
    assert completa.data_type == "n"

    ajustada = _celda_dato_irpf_xlsx(
        hoja,
        "Amortización ajustada a la titularidad",
    )

    titularidad = _celda_dato_irpf_xlsx(
        hoja,
        "Titularidad",
    )

    referencia_titularidad = (
        f"${titularidad.column_letter}"
        f"${titularidad.row}"
    )

    # Excel calcula la parte correspondiente al titular.
    assert ajustada.value == (
        f'=IF(ISNUMBER({completa.coordinate}),'
        f'ROUND({completa.coordinate}'
        f'*{referencia_titularidad},2),"")'
    )

    # Se identifican los datos del contrato.
    fila_nif = _fila_resumen_irpf_xlsx(
        hoja,
        "NIF de los inquilinos",
    )

    assert hoja.cell(
        fila_nif,
        4,
    ).value == "NIF-IRPF-1"

    fila_inicio = _fila_resumen_irpf_xlsx(
        hoja,
        "Inicio del contrato",
    )

    assert hoja.cell(
        fila_inicio,
        4,
    ).value.date() == date(2025, 1, 1)

    fila_dias = _fila_resumen_irpf_xlsx(
        hoja,
        "Días arrendado",
    )

    assert hoja.cell(
        fila_dias,
        4,
    ).value == 365

    # Se localizan los importes y resultados
    # correspondientes al contrato.
    filas = {
        concepto: _fila_resumen_irpf_xlsx(
            hoja,
            concepto,
        )
        for concepto in (
            "Ingresos íntegros",
            "Comunidad",
            "Total gastos contabilizados",
            "Amortización",
            "Rendimiento neto antes de reducciones",
            "Porcentaje de reducción (* Revisar)",
            "Reducción por arrendamiento de vivienda",
            "Rendimiento neto reducido",
        )
    }

    ingresos = hoja.cell(
        filas["Ingresos íntegros"],
        4,
    )

    comunidad = hoja.cell(
        filas["Comunidad"],
        4,
    )

    gastos = hoja.cell(
        filas["Total gastos contabilizados"],
        4,
    )

    amortizacion = hoja.cell(
        filas["Amortización"],
        4,
    )

    neto = hoja.cell(
        filas["Rendimiento neto antes de reducciones"],
        4,
    )

    porcentaje_excel = hoja.cell(
        filas["Porcentaje de reducción (* Revisar)"],
        4,
    )

    reduccion = hoja.cell(
        filas["Reducción por arrendamiento de vivienda"],
        4,
    )

    reducido = hoja.cell(
        filas["Rendimiento neto reducido"],
        4,
    )

    # Los importes contables completos se encuentran
    # en el detalle del contrato.
    inicio_detalle = _fila_resumen_irpf_xlsx(
        hoja,
        "Detalle por períodos",
    )

    fila_ingreso_detalle = next(
        fila[0].row
        for fila in hoja.iter_rows(
            min_row=inicio_detalle + 1,
        )
        if fila[2].value == "Alquiler de prueba"
    )

    fila_gasto_detalle = next(
        fila[0].row
        for fila in hoja.iter_rows(
            min_row=inicio_detalle + 1,
        )
        if fila[2].value == "Cuota de comunidad"
    )

    assert hoja.cell(
        fila_ingreso_detalle,
        4,
    ).value == 12000

    assert hoja.cell(
        fila_gasto_detalle,
        5,
    ).value == 1000

    # Los totales del detalle se calculan con fórmulas.
    fila_total_detalle = next(
        fila[0].row
        for fila in hoja.iter_rows(
            min_row=inicio_detalle + 1,
            max_col=1,
        )
        if fila[0].value == "Total"
    )

    total_ingresos = hoja.cell(
        fila_total_detalle,
        4,
    )

    total_gastos = hoja.cell(
        fila_total_detalle,
        5,
    )

    assert total_ingresos.value == (
        f"=ROUND(SUM(D{fila_ingreso_detalle}:"
        f"D{fila_gasto_detalle}),2)"
    )

    assert total_gastos.value == (
        f"=ROUND(SUM(E{fila_ingreso_detalle}:"
        f"E{fila_gasto_detalle}),2)"
    )

    # El resumen aplica la titularidad a los
    # correspondientes importes del detalle.
    assert ingresos.value == (
        f"=ROUND({total_ingresos.coordinate}"
        f"*{referencia_titularidad},2)"
    )

    assert comunidad.value == (
        f"=ROUND(SUM(E{fila_gasto_detalle})"
        f"*{referencia_titularidad},2)"
    )

    # Los gastos totales se calculan mediante una fórmula.
    assert gastos.value == (
        f"=ROUND(SUM({comunidad.coordinate}"
        f":{comunidad.coordinate}),2)"
    )

    # La amortización del resumen está vinculada
    # al apartado justificativo.
    assert amortizacion.value == (
        f'=IF(ISNUMBER({ajustada.coordinate}),'
        f'{ajustada.coordinate},"")'
    )

    # El rendimiento neto se recalcula al modificar
    # cualquiera de sus componentes.
    assert neto.value == (
        f'=IF(COUNT({ingresos.coordinate},'
        f'{gastos.coordinate},'
        f'{amortizacion.coordinate})=3,'
        f'ROUND({ingresos.coordinate}'
        f'-{gastos.coordinate}'
        f'-{amortizacion.coordinate},2),"")'
    )

    # El porcentaje elegido es un valor numérico editable.
    assert porcentaje_excel.value == valor_porcentaje
    assert porcentaje_excel.data_type == "n"
    assert "%" in porcentaje_excel.number_format

    # Excel solo calcula la reducción si el porcentaje
    # es numérico y está comprendido entre 0 % y 100 %.
    assert reduccion.value == (
        f'=IF(AND(ISNUMBER({porcentaje_excel.coordinate}),'
        f'{porcentaje_excel.coordinate}>=0,'
        f'{porcentaje_excel.coordinate}<=1),'
        f'IF({porcentaje_excel.coordinate}=0,0,'
        f'IF(ISNUMBER({neto.coordinate}),'
        f'ROUND(MAX(0,{neto.coordinate})'
        f'*{porcentaje_excel.coordinate},2),"")),"")'
    )

    assert reducido.value == (
        f'=IF(COUNT({neto.coordinate},'
        f'{reduccion.coordinate})=2,'
        f'ROUND({neto.coordinate}'
        f'-{reduccion.coordinate},2),"")'
    )

    # El total general utiliza la fila calculada
    # y no un importe fijo.
    total = hoja.cell(
        reducido.row,
        5,
    )

    assert total.value == (
        f'=IF(COUNT({reducido.coordinate}'
        f':{reducido.coordinate})=1,'
        f'ROUND(SUM({reducido.coordinate}'
        f':{reducido.coordinate}),2),"")'
    )


@pytest.mark.parametrize(
    "supera_limite",
    [False, True],
)
def test_irpf_xlsx_resumen_varios_contratos(
    consulta_registro_amortizacion,
    supera_limite,
):
    """Genera una columna por contrato y un total general."""

    client, inmueble_id = consulta_registro_amortizacion

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        # El primer contrato termina a mitad de año.
        contrato1 = inmueble.contratos[0]

        contrato1.fecha_fin = date(
            2025, 6, 30
        )

        # El usuario formaliza un segundo contrato.
        contrato2 = _crear_contrato_prueba_irpf(
            inmueble,
            date(2025, 7, 1),
            date(2025, 12, 31),
            "NIF-SEGUNDO-CONTRATO",
        )

        session.add(contrato2)

        # Contabiliza los ingresos del segundo contrato.
        session.add(
            ApunteContable(
                inmueble=inmueble,
                fecha=date(2025, 8, 1),
                naturaleza="INGRESO",
                categoria="ING_INGRESOS",
                subcategoria="ALQUILERES",
                concepto="Alquiler segundo contrato",
                base=800000,
                iva_importe=0,
                retencion_importe=0,
                total=800000,
                tratamiento="CONTABILIZAR",
            )
        )

        if supera_limite:

            # Se contabilizan reparaciones que superan
            # los ingresos anuales del inmueble.
            for fecha, importe in (
                (date(2025, 3, 5), 1300000),
                (date(2025, 9, 5), 900000),
            ):
                session.add(
                    ApunteContable(
                        inmueble=inmueble,
                        fecha=fecha,
                        naturaleza="GASTO",
                        categoria="GAS_REPARACIONES",
                        concepto="Reparación",
                        base=importe,
                        iva_importe=0,
                        retencion_importe=0,
                        total=importe,
                        tratamiento="CONTABILIZAR",
                    )
                )

        session.commit()

        contrato1_id = contrato1.id
        contrato2_id = contrato2.id

    # El usuario obtiene el informe con porcentajes
    # diferentes para cada contrato.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            f"reduccion_{contrato1_id}": "60",
            f"reduccion_{contrato2_id}": "70",
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    completa = _celda_dato_irpf_xlsx(
        hoja,
        "Amortización total",
    )

    # La amortización completa de 3.000 euros
    # se distribuye entre ambos contratos.
    assert completa.value == 1487.67

    completa2 = hoja.cell(
        completa.row,
        completa.column + 1,
    )

    assert completa2.value == 1512.33

    total_completo = hoja.cell(
        completa.row,
        completa.column + 2,
    )

    assert total_completo.value == (
        f'=IF(COUNT({completa.coordinate}'
        f':{completa2.coordinate})=2,'
        f'ROUND(SUM({completa.coordinate}'
        f':{completa2.coordinate}),2),"")'
    )

    # Los porcentajes de reducción se exportan
    # independientemente para cada contrato.
    fila_porcentaje = _fila_resumen_irpf_xlsx(
        hoja,
        "Porcentaje de reducción (* Revisar)",
    )

    assert hoja.cell(
        fila_porcentaje,
        4,
    ).value == 0.6

    assert hoja.cell(
        fila_porcentaje,
        5,
    ).value == 0.7

    assert hoja.cell(
        fila_porcentaje,
        6,
    ).value is None

    fila_ingresos = _fila_resumen_irpf_xlsx(
        hoja,
        "Ingresos íntegros",
    )

    # Se localizan los totales del detalle
    # de los dos contratos.
    inicio_detalle = _fila_resumen_irpf_xlsx(
        hoja,
        "Detalle por períodos",
    )

    totales = [
        fila[3]
        for fila in hoja.iter_rows(
            min_row=inicio_detalle + 1,
            max_col=4,
        )
        if fila[0].value == "Total"
    ]

    assert len(totales) == 2

    titularidad = _celda_dato_irpf_xlsx(
        hoja,
        "Titularidad",
    )

    referencia_titularidad = (
        f"${titularidad.column_letter}"
        f"${titularidad.row}"
    )

    # Cada contrato referencia únicamente
    # su propio total de ingresos.
    for columna, total in enumerate(
        totales,
        start=4,
    ):
        assert total.data_type == "f"

        assert hoja.cell(
            fila_ingresos,
            columna,
        ).value == (
            f"=ROUND({total.coordinate}"
            f"*{referencia_titularidad},2)"
        )

    fila_neto = _fila_resumen_irpf_xlsx(
        hoja,
        "Rendimiento neto antes de reducciones",
    )

    if supera_limite:

        # No se inventa una distribución del exceso
        # de gastos entre los dos contratos.
        pendiente = _celda_dato_irpf_xlsx(
            hoja,
            "Gastos pendientes de deducción",
        )

        referencia_pendiente = (
            f"${pendiente.column_letter}"
            f"${pendiente.row}"
        )

        for columna in (4, 5):
            celda = hoja.cell(
                fila_neto,
                columna,
            )

            assert celda.data_type == "f"

            assert (
                f'{referencia_pendiente}>0,"",'
                in celda.value
            )

    else:

        # Sin gastos pendientes, se mantienen
        # las fórmulas de rendimiento por contrato.
        for columna in (4, 5):
            assert hoja.cell(
                fila_neto,
                columna,
            ).data_type == "f"

    # Las cabeceras de los contratos se alinean
    # con sus correspondientes columnas de datos.
    for fila in hoja.iter_rows():
        if fila[0].value == "Concepto":
            for celda in fila[3:6]:
                assert celda.alignment.horizontal == "right"

    # Los datos del resumen se alinean a la derecha,
    # independientemente de su tipo.
    for etiqueta in (
        "NIF de los inquilinos",
        "Inicio del contrato",
        "Fin del contrato",
        "Período en el ejercicio",
        "Días arrendado",
        "Ingresos íntegros",
        "Amortización",
        "Rendimiento neto reducido",
    ):
        fila = _fila_resumen_irpf_xlsx(
            hoja,
            etiqueta,
        )

        for columna in (4, 5):
            assert hoja.cell(
                fila,
                columna,
            ).alignment.horizontal == "right"


def test_irpf_xlsx_limite_gastos(
    consulta_registro_amortizacion,
):
    """Calcula el límite de gastos mediante fórmulas."""

    client, inmueble_id = consulta_registro_amortizacion

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:

        # El usuario contabiliza una reparación
        # que supera sus ingresos anuales.
        session.add(
            ApunteContable(
                inmueble_id=inmueble_id,
                fecha=date(2025, 3, 5),
                naturaleza="GASTO",
                categoria="GAS_REPARACIONES",
                concepto="Reparación extraordinaria",
                base=1500000,
                iva_importe=0,
                retencion_importe=0,
                total=1500000,
                tratamiento="CONTABILIZAR",
            )
        )

        session.commit()

    # El usuario exporta el informe.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    fila_reparaciones = _fila_resumen_irpf_xlsx(
        hoja,
        "Reparación y conservación",
    )

    # Se conserva el gasto completo correspondiente
    # a la titularidad, sin aplicar todavía el límite.
    reparaciones = hoja.cell(
        fila_reparaciones,
        4,
    )

    # El gasto fiscal completo se conserva en el Anexo D.
    fila_gasto = next(
        fila[0].row
        for fila in hoja.iter_rows()
        if fila[2].value == "Reparación extraordinaria"
    )

    assert hoja.cell(
        fila_gasto,
        4,
    ).value == 7500

    # El resumen obtiene el importe del Anexo D
    # antes de aplicar el límite de deducción.
    total_proveedores = hoja.cell(
        _fila_resumen_irpf_xlsx(hoja, "Total"),
        4,
    )

    assert reparaciones.value == (
        f"={total_proveedores.coordinate}"
    )

    limite = _celda_dato_irpf_xlsx(
        hoja,
        "Límite de deducción",
    )

    gastos = _celda_dato_irpf_xlsx(
        hoja,
        "Gastos de reparación y conservación del ejercicio",
    )

    deducibles = _celda_dato_irpf_xlsx(
        hoja,
        "Gastos deducibles en el ejercicio",
    )

    pendientes = _celda_dato_irpf_xlsx(
        hoja,
        "Gastos pendientes de deducción",
    )

    # Tanto el límite como el gasto sujeto a él
    # dependen de las celdas del resumen.
    assert limite.data_type == "f"
    assert gastos.data_type == "f"

    assert deducibles.value == (
        f"=MIN({gastos.coordinate},"
        f"{limite.coordinate})"
    )

    assert pendientes.value == (
        f"=ROUND({gastos.coordinate}"
        f"-{deducibles.coordinate},2)"
    )

    fila_neto = _fila_resumen_irpf_xlsx(
        hoja,
        "Rendimiento neto antes de reducciones",
    )

    neto = hoja.cell(
        fila_neto,
        4,
    )

    referencia_pendientes = (
        f"${pendientes.column_letter}"
        f"${pendientes.row}"
    )

    # El rendimiento neto recupera la parte de los
    # gastos contabilizados que no resulta deducible.
    assert neto.data_type == "f"

    assert (
        f"+{referencia_pendientes}"
        in neto.value
    )


def test_irpf_xlsx_resumen_amortizacion_desconocida(
    consulta_irpf,
):
    """No convierte una amortización desconocida en cero."""

    client, identificadores = consulta_irpf

    # El usuario exporta un inmueble cuyos datos
    # no permiten calcular todavía la amortización.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-GARAJE"],
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    completa = _celda_dato_irpf_xlsx(
        hoja,
        "Amortización total",
    )

    assert completa.value is None

    fila_amortizacion = _fila_resumen_irpf_xlsx(
        hoja,
        "Amortización",
    )

    amortizacion = hoja.cell(
        fila_amortizacion,
        4,
    )

    # La fórmula distingue los importes desconocidos
    # de los importes numéricos iguales a cero.
    assert amortizacion.data_type == "f"
    assert "ISNUMBER(" in amortizacion.value
    assert ',"")' in amortizacion.value

    fila_neto = _fila_resumen_irpf_xlsx(
        hoja,
        "Rendimiento neto antes de reducciones",
    )

    neto = hoja.cell(
        fila_neto,
        4,
    )

    assert neto.data_type == "f"
    assert "COUNT(" in neto.value
    assert ',"")' in neto.value

    # Los garajes no tienen reducción de vivienda.
    assert not any(
        celda.value == "Porcentaje de reducción (* Revisar)"
        for fila in hoja.iter_rows()
        for celda in fila
    )

    # Los totales finales tampoco convierten
    # los resultados pendientes de cálculo en ceros.
    fila_reducido = _fila_resumen_irpf_xlsx(
        hoja,
        "Rendimiento neto reducido",
    )

    reducido = hoja.cell(
        fila_reducido,
        5,
    )

    reducido_control = _celda_dato_irpf_xlsx(
        hoja,
        "Rendimiento neto reducido del capital inmobiliario",
    )

    assert reducido_control.value == (
        f'=IF(ISNUMBER({reducido.coordinate}),'
        f'{reducido.coordinate},"")'
    )

    renta = _celda_dato_irpf_xlsx(
        hoja,
        "Renta imputada",
    )

    renta_control = _celda_dato_irpf_xlsx(
        hoja,
        "Renta inmobiliaria imputada",
    )

    assert renta_control.value == (
        f'=IF(ISNUMBER({renta.coordinate}),'
        f'{renta.coordinate},"")'
    )


@pytest.mark.parametrize(
    ("anio", "revision", "porcentaje", "dias_anio"),
    [
        (2025, 2018, 0.011, 365),
        (2024, 2000, 0.02, 366),
    ],
)
def test_irpf_xlsx_periodos_desalquilados(
    consulta_registro_amortizacion,
    anio,
    revision,
    porcentaje,
    dias_anio,
):
    """Calcula los días y la renta imputada mediante fórmulas."""

    client, inmueble_id = consulta_registro_amortizacion

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        # El inmueble permanece desalquilado
        # durante enero y diciembre.
        contrato = inmueble.contratos[0]

        contrato.fecha_inicio = date(
            anio, 2, 1
        )

        contrato.fecha_inicio_facturacion = (
            contrato.fecha_inicio
        )

        contrato.fecha_fin = date(
            anio, 11, 30
        )

        fiscal = next(
            dato
            for dato in inmueble.datos_fiscales
            if dato.ejercicio == anio
        )

        fiscal.anio_revision_catastral = revision

        session.commit()

    # El usuario exporta el informe anual.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": str(anio),
            "inmueble_id": inmueble_id,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    inicio = _fila_resumen_irpf_xlsx(
        hoja,
        "Desalquilado",
    )

    total_dias = _celda_dato_irpf_xlsx(
        hoja,
        "Total días desalquilado",
    )

    # Se exportan los dos intervalos con fechas
    # de Excel, no como cadenas de texto.
    periodos = [
        fila
        for fila in hoja.iter_rows(
            min_row=inicio + 1,
            max_row=total_dias.row - 1,
        )
        if fila[0].is_date
        and fila[2].is_date
    ]

    assert len(periodos) == 2

    fechas_esperadas = [
        (
            date(anio, 1, 1),
            date(anio, 1, 31),
        ),
        (
            date(anio, 12, 1),
            date(anio, 12, 31),
        ),
    ]

    for fila, (inicio_esperado, fin_esperado) in zip(
        periodos,
        fechas_esperadas,
    ):
        desde = fila[0]
        hasta = fila[2]
        dias = fila[3]

        assert desde.value.date() == inicio_esperado
        assert hasta.value.date() == fin_esperado

        # Los días se recalculan si se modifica
        # alguna de las fechas.
        assert dias.value == (
            f'=IF(COUNT({desde.coordinate},'
            f'{hasta.coordinate})=2,'
            f'{hasta.coordinate}'
            f'-{desde.coordinate}+1,"")'
        )

    primero = periodos[0][3].coordinate
    ultimo = periodos[-1][3].coordinate

    assert total_dias.value == (
        f'=IF(COUNT({primero}:{ultimo})=2,'
        f'SUM({primero}:{ultimo}),"")'
    )

    # El porcentaje de imputación es editable.
    tasa = _celda_dato_irpf_xlsx(
        hoja,
        "Porcentaje de imputación",
    )

    assert tasa.value == porcentaje
    assert tasa.data_type == "n"
    assert "%" in tasa.number_format

    # La renta imputada depende de los valores
    # catastrales y de la titularidad de la cabecera.
    catastral = _celda_dato_irpf_xlsx(
        hoja,
        "Valor catastral",
    )

    titularidad = _celda_dato_irpf_xlsx(
        hoja,
        "Titularidad",
    )

    ref_catastral = (
        f"${catastral.column_letter}"
        f"${catastral.row}"
    )

    ref_titularidad = (
        f"${titularidad.column_letter}"
        f"${titularidad.row}"
    )

    dias = total_dias.coordinate
    pct = tasa.coordinate

    renta = _celda_dato_irpf_xlsx(
        hoja,
        "Renta imputada",
    )

    assert renta.value == (
        f'=IF(COUNT({dias},{ref_titularidad})<2,"",'
        f'IF(OR({dias}=0,{ref_titularidad}=0),0,'
        f'IF(AND(COUNT({ref_catastral},{pct})=2,'
        f'{ref_catastral}>0),'
        f'ROUND({ref_catastral}*{dias}*{pct}'
        f'*{ref_titularidad}/{dias_anio},2),"")))'
    )


def test_irpf_xlsx_desalquilado_subdividido(
    consulta_irpf,
):
    """Calcula los días equivalentes según la participación."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-PADRE"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        inmueble.porcentaje_titular = 5000

        # El usuario registra los datos fiscales
        # del inmueble subdividido.
        inmueble.datos_fiscales.append(
            DatosFiscalesInmueble(
                ejercicio=2025,
                valor_catastral=10000000,
                valor_suelo=2000000,
                valor_construccion=8000000,
                anio_revision_catastral=2018,
                amortizacion_aplicada=0,
            )
        )

        session.commit()

    # El local 1 estuvo alquilado todo el año.
    # El local 2 estuvo desalquilado durante enero.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    # Se localiza la participación del local 2
    # en los datos identificativos del inmueble.
    fila_unidad = next(
        fila
        for fila in hoja.iter_rows()
        if fila[0].value == "IRPF-HIJO-2"
        and fila[2].value == "Local 2"
    )

    participacion_original = fila_unidad[6]

    assert participacion_original.value == 0.6

    inicio = _fila_resumen_irpf_xlsx(
        hoja,
        "Desalquilado",
    )

    total = _celda_dato_irpf_xlsx(
        hoja,
        "Días equivalentes desalquilado",
    )

    # Solo aparece el período desalquilado del local 2.
    periodos = [
        fila
        for fila in hoja.iter_rows(
            min_row=inicio + 1,
            max_row=total.row - 1,
        )
        if fila[2].is_date
        and fila[3].is_date
    ]

    assert len(periodos) == 1

    fila = periodos[0]

    assert fila[0].value == "IRPF-HIJO-2"

    desde = fila[2]
    hasta = fila[3]
    dias = fila[4]
    participacion = fila[5]

    assert desde.value.date() == date(
        2025, 1, 1
    )

    assert hasta.value.date() == date(
        2025, 1, 31
    )

    assert dias.value == (
        f'=IF(COUNT({desde.coordinate},'
        f'{hasta.coordinate})=2,'
        f'{hasta.coordinate}'
        f'-{desde.coordinate}+1,"")'
    )

    # La participación no se duplica como valor fijo:
    # se obtiene de los datos del local.
    referencia = (
        f"${participacion_original.column_letter}"
        f"${participacion_original.row}"
    )

    assert participacion.value == (
        f'=IF(ISNUMBER({referencia}),'
        f'{referencia},"")'
    )

    assert "%" in participacion.number_format

    # Los días equivalentes se obtienen mediante
    # la suma de días por porcentaje de participación.
    rango_dias = (
        f"{dias.coordinate}:{dias.coordinate}"
    )

    rango_participaciones = (
        f"{participacion.coordinate}"
        f":{participacion.coordinate}"
    )

    assert total.value == (
        f'=IF(COUNT({rango_dias},'
        f'{rango_participaciones})=2,'
        f'SUMPRODUCT({rango_dias},'
        f'{rango_participaciones}),"")'
    )

    tasa = _celda_dato_irpf_xlsx(
        hoja,
        "Porcentaje de imputación",
    )

    assert tasa.value == 0.011

    # La renta utiliza los días ponderados
    # sin redondearlos previamente.
    renta = _celda_dato_irpf_xlsx(
        hoja,
        "Renta imputada",
    )

    assert renta.data_type == "f"

    assert (
        f"*{total.coordinate}"
        f"*{tasa.coordinate}"
        in renta.value
    )


def test_irpf_xlsx_renta_imputada_desconocida(
    consulta_irpf,
):
    """Mantiene pendiente la renta cuando faltan datos."""

    client, identificadores = consulta_irpf

    # El usuario exporta un inmueble con días
    # desalquilados pero sin datos fiscales del ejercicio.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-GARAJE"],
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    tasa = _celda_dato_irpf_xlsx(
        hoja,
        "Porcentaje de imputación",
    )

    assert tasa.value is None

    catastral = _celda_dato_irpf_xlsx(
        hoja,
        "Valor catastral",
    )

    assert catastral.value is None

    renta = _celda_dato_irpf_xlsx(
        hoja,
        "Renta imputada",
    )

    # La fórmula no genera un resultado ficticio,
    # pero permite completar los datos directamente
    # en la hoja Excel.
    assert renta.data_type == "f"

    assert "COUNT(" in renta.value
    assert ',"")))' in renta.value

    # Se conserva el motivo por el que Contab
    # no pudo calcular la renta al exportar.
    assert any(
        isinstance(celda.value, str)
        and "Faltan los datos fiscales del ejercicio."
        in celda.value
        for fila in hoja.iter_rows()
        for celda in fila
    )


def test_irpf_xlsx_sin_periodos_desalquilados(
    consulta_registro_amortizacion,
):
    """Presenta una renta imputada igual a cero."""

    client, inmueble_id = consulta_registro_amortizacion

    # El inmueble ha estado alquilado todo el año.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    assert any(
        celda.value == "Sin períodos desalquilados."
        for fila in hoja.iter_rows()
        for celda in fila
    )

    renta = _celda_dato_irpf_xlsx(
        hoja,
        "Renta imputada",
    )

    # El cero es un resultado conocido,
    # no una renta pendiente de cálculo.
    assert renta.value == 0
    assert renta.data_type == "n"

    assert not any(
        celda.value == "Porcentaje de imputación"
        for fila in hoja.iter_rows()
        for celda in fila
    )


@pytest.mark.parametrize(
    ("incluir_restantes", "incluir_sin_nif"),
    [
        (False, False),
        (True, False),
        (False, True),
        (True, True),
    ],
)
def test_irpf_xlsx_desglose_proveedores(
    consulta_irpf,
    incluir_restantes,
    incluir_sin_nif,
):
    """Exporta el desglose de proveedores y sus fórmulas."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-PISO"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:

        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        inmueble.porcentaje_titular = 5000

        # El usuario contabiliza gastos de proveedores
        # identificados individualmente.
        apuntes = [
            ("NIF-A", "Empresa A", "Limpieza", 40000),
            ("NIF-B", "Empresa B", "Vigilancia", 30000),
        ]

        if incluir_restantes:
            apuntes.append(
                (
                    "NIF-C",
                    "Empresa C",
                    "Desinfección",
                    9000,
                )
            )

        if incluir_sin_nif:
            apuntes.extend([
                (
                    "",
                    "Empresa D",
                    "Limpieza adicional",
                    6000,
                ),
                (
                    "",
                    "Empresa E",
                    "Otro servicio",
                    4000,
                ),
            ])

        for numero, datos in enumerate(
            apuntes,
            start=1,
        ):
            nif, nombre, concepto, base = datos

            session.add(
                ApunteContable(
                    inmueble=inmueble,
                    fecha=date(2025, 3, numero),
                    naturaleza="GASTO",
                    categoria="GAS_SERVICIOS_PERSONALES",
                    concepto=concepto,
                    tercero_nif=nif,
                    tercero_nombre=nombre,
                    base=base,
                    iva_importe=0,
                    retencion_importe=0,
                    total=base,
                    tratamiento="CONTABILIZAR",
                )
            )

        session.commit()

    # El usuario exporta el informe anual.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    inicio = _fila_resumen_irpf_xlsx(
        hoja,
        "Desglose de gastos por proveedores (Anexo D)",
    )

    # Se localiza la tabla de proveedores.
    cabecera = next(
        fila[0].row
        for fila in hoja.iter_rows(
            min_row=inicio + 1,
            max_col=4,
        )
        if fila[0].value == "NIF"
    )

    assert hoja.cell(cabecera, 2).value == "Proveedor"
    assert hoja.cell(cabecera, 4).value == "Importe (€)"

    # Los importes incorporan ya la titularidad.
    primera = cabecera + 1

    assert hoja.cell(primera, 1).value == "NIF-A"
    assert hoja.cell(primera, 2).value == "Empresa A"
    assert hoja.cell(primera, 4).value == 200

    assert hoja.cell(primera + 1, 1).value == "NIF-B"
    assert hoja.cell(primera + 1, 2).value == "Empresa B"
    assert hoja.cell(primera + 1, 4).value == 150

    total = hoja.cell(
        _fila_resumen_irpf_xlsx(hoja, "Total"),
        4,
    )

    # Cuando no hay otros gastos, el total suma
    # únicamente los proveedores identificados.
    if not incluir_restantes and not incluir_sin_nif:

        assert total.value == (
            f"=ROUND(SUM(D{primera}:"
            f"D{primera + 1}),2)"
        )

        assert not any(
            celda.value == "Detalle del resto de gastos"
            for fila in hoja.iter_rows()
            for celda in fila
        )

    else:

        # El resto de gastos se obtiene del total
        # de su correspondiente tabla de detalle.
        resto = _celda_dato_irpf_xlsx(
            hoja,
            "Resto gastos",
        )

        total_resto = _celda_dato_irpf_xlsx(
            hoja,
            "Total resto gastos",
        )

        assert resto.value == f"={total_resto.coordinate}"

        assert total.value == (
            f"=ROUND(SUM(D{primera}:"
            f"{resto.coordinate}),2)"
        )

        detalle = next(
            fila[0].row
            for fila in hoja.iter_rows(
                min_row=total.row + 1,
                max_col=4,
            )
            if fila[0].value == "Fecha"
            and fila[1].value == "NIF"
        )

        fila_detalle = detalle + 1

        subtotales = []

        if incluir_restantes:

            # El proveedor restante conserva su apunte.
            assert hoja.cell(
                fila_detalle, 1
            ).value.date() == date(2025, 3, 3)

            assert hoja.cell(
                fila_detalle, 2
            ).value == "NIF-C"

            assert hoja.cell(
                fila_detalle, 3
            ).value == "Empresa C — Desinfección"

            assert hoja.cell(
                fila_detalle, 4
            ).value == 45

            subtotal = _celda_dato_irpf_xlsx(
                hoja,
                "Subtotal proveedores restantes",
            )

            assert subtotal.value == (
                f"=ROUND(SUM(D{fila_detalle}:"
                f"D{fila_detalle}),2)"
            )

            subtotales.append(subtotal.coordinate)

            fila_detalle = subtotal.row + 1

        if incluir_sin_nif:

            # Los gastos sin NIF permanecen individualizados.
            for desplazamiento, importe in (
                (0, 30),
                (1, 20),
            ):
                fila = fila_detalle + desplazamiento

                assert hoja.cell(
                    fila, 1
                ).is_date

                assert hoja.cell(
                    fila, 2
                ).value == "Sin NIF"

                assert hoja.cell(
                    fila, 4
                ).value == importe

            subtotal = _celda_dato_irpf_xlsx(
                hoja,
                "Subtotal gastos sin NIF",
            )

            assert subtotal.value == (
                f"=ROUND(SUM(D{fila_detalle}:"
                f"D{fila_detalle + 1}),2)"
            )

            subtotales.append(subtotal.coordinate)

        referencias = ",".join(subtotales)

        assert total_resto.value == (
            f"=ROUND(SUM({referencias}),2)"
        )

    # El resumen fiscal obtiene el importe del Anexo D.
    fila_resumen = _fila_resumen_irpf_xlsx(
        hoja,
        "Servicios personales de terceros",
    )

    assert hoja.cell(
        fila_resumen,
        4,
    ).value == f"={total.coordinate}"


def test_irpf_xlsx_proveedores_por_contrato(
    consulta_irpf,
):
    """Vincula cada desglose con su contrato en el resumen."""

    client, identificadores = consulta_irpf

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:

        # El usuario contabiliza gastos de servicios
        # en los dos locales de un inmueble subdividido.
        for numero, importe in (
            (1, 15000),
            (2, 25000),
        ):
            unidad = session.get(
                Inmueble,
                identificadores[f"IRPF-HIJO-{numero}"],
            )

            session.add(
                ApunteContable(
                    inmueble=unidad,
                    fecha=date(2025, 3, 5),
                    naturaleza="GASTO",
                    categoria="GAS_SERVICIOS_PERSONALES",
                    concepto=f"Servicio local {numero}",
                    tercero_nif=f"NIF-{numero}",
                    tercero_nombre=f"Proveedor {numero}",
                    base=importe,
                    iva_importe=0,
                    retencion_importe=0,
                    total=importe,
                    tratamiento="CONTABILIZAR",
                )
            )

        session.commit()

    # El usuario exporta el informe del inmueble padre.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-PADRE"],
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    inicio = _fila_resumen_irpf_xlsx(
        hoja,
        "Desglose de gastos por proveedores (Anexo D)",
    )

    fila_resumen = _fila_resumen_irpf_xlsx(
        hoja,
        "Servicios personales de terceros",
    )

    # Cada contrato conserva su propio desglose.
    fin_anexo = _fila_resumen_irpf_xlsx(
        hoja,
        "Repartos",
    ) - 1

    filas_contratos = [
        fila[0]
        for fila in hoja.iter_rows(
            min_row=inicio + 1,
            max_row=fin_anexo,
            max_col=1,
        )
        if fila[0].value in (
            "IRPF-HIJO-1 — Contrato 1",
            "IRPF-HIJO-2 — Contrato 1",
        )
    ]

    assert [
        celda.value
        for celda in filas_contratos
    ] == [
        "IRPF-HIJO-1 — Contrato 1",
        "IRPF-HIJO-2 — Contrato 1",
    ]

    for numero, importe in (
        (1, 150),
        (2, 250),
    ):
        fila_proveedor = next(
            fila[0].row
            for fila in hoja.iter_rows(
                min_row=filas_contratos[numero - 1].row,
                max_col=4,
            )
            if fila[0].value == f"NIF-{numero}"
        )

        assert hoja.cell(
            fila_proveedor,
            4,
        ).value == importe

        fila_total = fila_proveedor + 1

        assert hoja.cell(
            fila_total,
            1,
        ).value == "Total"

        assert hoja.cell(
            fila_total,
            4,
        ).value == (
            f"=ROUND(SUM(D{fila_proveedor}:"
            f"D{fila_proveedor}),2)"
        )

        # La celda del resumen referencia únicamente
        # el total de su contrato.
        assert hoja.cell(
            fila_resumen,
            3 + numero,
        ).value == f"=D{fila_total}"


def test_irpf_xlsx_sin_desglose_proveedores(
    consulta_irpf,
):
    """Omite el Anexo D cuando no contiene gastos."""

    client, identificadores = consulta_irpf

    # El usuario exporta un informe sin gastos
    # que requieran desglose de proveedores.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-PISO"],
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    assert not any(
        celda.value == (
            "Desglose de gastos por proveedores (Anexo D)"
        )
        for fila in libro.active.iter_rows()
        for celda in fila
    )


@pytest.mark.parametrize(
    "negativo",
    [False, True],
)
def test_irpf_xlsx_reparto_entre_ejercicios(
    consulta_irpf,
    negativo,
):
    """Exporta separadamente los importes fuera del ejercicio."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-PISO"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:

        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        inmueble.porcentaje_titular = 5000

        # El usuario contabiliza un gasto correspondiente
        # a diciembre y enero del siguiente ejercicio.
        session.add(
            ApunteContable(
                inmueble=inmueble,
                fecha=date(2025, 12, 20),
                naturaleza="GASTO",
                categoria="GAS_COMUNIDAD",
                concepto="Gasto entre ejercicios",
                periodo_desde=date(2025, 12, 16),
                periodo_hasta=date(2026, 1, 15),
                dia_hasta_incluido=True,
                base=3100,
                iva_importe=0,
                retencion_importe=0,
                total=3100,
                importe_negativo=negativo,
                tratamiento="CONTABILIZAR",
            )
        )

        session.commit()

    # El usuario exporta el informe del ejercicio 2025.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    inicio = _fila_resumen_irpf_xlsx(
        hoja,
        "Repartos",
    )

    cabecera = inicio + 1

    # En un inmueble independiente no existe
    # columna de participación.
    assert [
        hoja.cell(cabecera, columna).value
        for columna in range(1, 7)
    ] == [
        "Fecha",
        "Concepto y período",
        "Destino",
        "Días",
        "Original (€)",
        "Importe (€)",
    ]

    primera = cabecera + 1

    signo = -1 if negativo else 1

    assert hoja.cell(
        primera, 1
    ).value.date() == date(2025, 12, 20)

    assert hoja.cell(
        primera, 2
    ).value == (
        "Gasto entre ejercicios\n"
        "16/12/2025 – 15/01/2026"
    )

    assert hoja.cell(
        primera, 3
    ).value == (
        "IRPF-PISO — Contrato 1\n"
        "16/12/2025 – 31/12/2025"
    )

    assert hoja.cell(
        primera, 4
    ).value == 16

    # Los repartos conservan el importe completo,
    # independientemente de la titularidad.
    assert hoja.cell(
        primera, 5
    ).value == signo * 31

    assert hoja.cell(
        primera, 6
    ).value == signo * 16

    # La parte correspondiente al siguiente ejercicio
    # sigue justificándose, pero no se incluye en el resumen.
    assert hoja.cell(
        primera + 1, 3
    ).value == (
        "Fuera de los períodos del informe "
        "(no incluido en el resumen)"
    )

    assert hoja.cell(
        primera + 1, 6
    ).value == signo * 15

    rangos = {
        str(rango)
        for rango in hoja.merged_cells.ranges
    }

    for columna in ("A", "B", "E"):

        assert (
            f"{columna}{primera}:"
            f"{columna}{primera + 1}"
        ) in rangos

    assert (
        f"C{primera + 1}:D{primera + 1}"
    ) in rangos

    # El resumen solo incorpora la parte deducible
    # correspondiente al 50 % de titularidad.
    fila_comunidad = _fila_resumen_irpf_xlsx(
        hoja,
        "Comunidad",
    )

    inicio_detalle = _fila_resumen_irpf_xlsx(
        hoja,
        "Detalle por períodos",
    )

    fila_gasto = next(
        fila[0].row
        for fila in hoja.iter_rows(
            min_row=inicio_detalle + 1,
        )
        if fila[2].value == "Gasto entre ejercicios"
    )

    # El detalle conserva únicamente la parte imputada
    # al contrato del ejercicio consultado.
    assert hoja.cell(
        fila_gasto,
        5,
    ).value == signo * 16

    titularidad = _celda_dato_irpf_xlsx(
        hoja,
        "Titularidad",
    )

    referencia_titularidad = (
        f"${titularidad.column_letter}"
        f"${titularidad.row}"
    )

    assert hoja.cell(
        fila_comunidad,
        4,
    ).value == (
        f"=ROUND(SUM(E{fila_gasto})"
        f"*{referencia_titularidad},2)"
    )


def test_irpf_xlsx_sin_repartos(
    consulta_irpf,
):
    """No presenta repartos para gastos asignados íntegramente."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-PISO"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        inmueble.contratos[0].fecha_inicio = date(
            2025, 1, 1
        )

        # El usuario contabiliza el IBI anual de un piso
        # alquilado durante todo el ejercicio.
        session.add(
            ApunteContable(
                inmueble=inmueble,
                fecha=date(2025, 5, 15),
                naturaleza="GASTO",
                categoria="GAS_TRIBUTOS",
                subcategoria="IBI",
                concepto="IBI anual",
                periodo_desde=date(2025, 1, 1),
                periodo_hasta=date(2025, 12, 31),
                dia_hasta_incluido=True,
                base=36500,
                iva_importe=0,
                retencion_importe=0,
                total=36500,
                tratamiento="CONTABILIZAR",
            )
        )

        session.commit()

    parametros = {
        "anio": "2025",
        "inmueble_id": inmueble_id,
    }

    # El usuario consulta el informe en pantalla.
    response = client.get(
        "/informes/irpf",
        query_string=parametros,
    )

    assert response.status_code == 200

    html = response.text

    repartos_html = html[
        html.index('id="repartos-irpf"'):
        html.index('id="detalle-irpf"')
    ]

    assert "No hay gastos repartidos." in repartos_html
    assert "IBI anual" not in repartos_html

    detalle_html = html[
        html.index('id="detalle-irpf"'):
    ]

    assert "IBI anual" in detalle_html

    # El usuario exporta a Excel el mismo informe.
    response = client.get(
        "/informes/irpf",
        query_string={
            **parametros,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    inicio = _fila_resumen_irpf_xlsx(
        hoja,
        "Repartos",
    )

    assert hoja.cell(
        inicio + 1,
        1,
    ).value == "No hay gastos repartidos."

    inicio_detalle = _fila_resumen_irpf_xlsx(
        hoja,
        "Detalle por períodos",
    )

    # El gasto completo permanece en el detalle contable.
    filas_ibi = [
        fila
        for fila in hoja.iter_rows(
            min_row=inicio_detalle + 1,
        )
        if fila[2].value == "IBI anual"
    ]

    assert len(filas_ibi) == 1
    assert filas_ibi[0][4].value == 365


def test_irpf_xlsx_detalle_inmueble_subdividido(
    consulta_irpf,
):
    """Exporta separadamente los períodos de cada local."""

    client, identificadores = consulta_irpf

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:

        padre = session.get(
            Inmueble,
            identificadores["IRPF-PADRE"],
        )

        padre.porcentaje_titular = 5000

        local2 = session.get(
            Inmueble,
            identificadores["IRPF-HIJO-2"],
        )

        # El usuario contabiliza dos gastos de comunidad
        # correspondientes únicamente al segundo local.
        for mes, base in (
            (3, 10001),
            (4, 20000),
        ):
            session.add(
                ApunteContable(
                    inmueble=local2,
                    fecha=date(2025, mes, 5),
                    naturaleza="GASTO",
                    categoria="GAS_COMUNIDAD",
                    concepto=f"Cuota marzo-abril {mes}",
                    base=base,
                    iva_importe=0,
                    retencion_importe=0,
                    total=base,
                    tratamiento="CONTABILIZAR",
                )
            )

        session.commit()

    # El usuario exporta el informe del inmueble padre.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": identificadores["IRPF-PADRE"],
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    inicio = _fila_resumen_irpf_xlsx(
        hoja,
        "Detalle por períodos",
    )

    periodos = {
        fila[0].value: fila[0].row
        for fila in hoja.iter_rows(
            min_row=inicio + 1,
            max_col=1,
        )
        if fila[0].value in (
            "IRPF-HIJO-1 — Contrato 1",
            "IRPF-HIJO-2 — Desalquilado",
            "IRPF-HIJO-2 — Contrato 1",
        )
    }

    assert len(periodos) == 3

    assert list(periodos) == [
        "IRPF-HIJO-1 — Contrato 1",
        "IRPF-HIJO-2 — Desalquilado",
        "IRPF-HIJO-2 — Contrato 1",
    ]

    # El período desalquilado no contiene
    # información económica.
    desalquilado = periodos[
        "IRPF-HIJO-2 — Desalquilado"
    ]

    contrato2 = periodos[
        "IRPF-HIJO-2 — Contrato 1"
    ]

    assert hoja.cell(
        desalquilado + 1,
        1,
    ).value == (
        "01/01/2025 – 31/01/2025 · 31 días"
    )

    for fila in hoja.iter_rows(
        min_row=desalquilado + 1,
        max_row=contrato2 - 1,
        min_col=4,
        max_col=7,
    ):
        assert all(
            celda.value is None
            for celda in fila
        )

    # Los contratos de locales muestran IVA y retenciones.
    cabeceras = [
        fila[0].row
        for fila in hoja.iter_rows(
            min_row=inicio + 1,
            max_col=7,
        )
        if fila[0].value == "Fecha"
    ]

    assert len(cabeceras) == 2

    totales = [
        fila[0].row
        for fila in hoja.iter_rows(
            min_row=inicio + 1,
            max_col=1,
        )
        if fila[0].value == "Total"
    ]

    assert len(totales) == 2

    titularidad = _celda_dato_irpf_xlsx(
        hoja,
        "Titularidad",
    )

    referencia_titularidad = (
        f"${titularidad.column_letter}"
        f"${titularidad.row}"
    )

    for columna_resumen, cabecera, total in zip(
        (4, 5),
        cabeceras,
        totales,
    ):
        assert [
            hoja.cell(cabecera, columna).value
            for columna in range(1, 8)
        ] == [
            "Fecha",
            "Categoría",
            "Concepto",
            "Ingresos (€)",
            "Gastos (€)",
            "IVA (€)",
            "Retención (€)",
        ]

        primera = cabecera + 1

        # Los ingresos y sus componentes fiscales
        # se exportan antes de aplicar la titularidad.
        assert hoja.cell(primera, 4).value == 12000
        assert hoja.cell(primera, 6).value == 2520
        assert hoja.cell(primera, 7).value == 2280

        for concepto, letra in (
            ("Ingresos íntegros", "D"),
            ("IVA repercutido", "F"),
            ("Retenciones", "G"),
        ):
            fila_resumen = _fila_resumen_irpf_xlsx(
                hoja,
                concepto,
            )

            assert hoja.cell(
                fila_resumen,
                columna_resumen,
            ).value == (
                f"=ROUND({letra}{total}"
                f"*{referencia_titularidad},2)"
            )

    # Los gastos del segundo local se acumulan
    # antes de aplicar la titularidad y redondear.
    filas_gastos = [
        fila[0].row
        for fila in hoja.iter_rows(
            min_row=contrato2 + 1,
            max_col=5,
        )
        if fila[2].value in (
            "Cuota marzo-abril 3",
            "Cuota marzo-abril 4",
        )
    ]

    assert len(filas_gastos) == 2

    assert [
        hoja.cell(fila, 5).value
        for fila in filas_gastos
    ] == [
        100.01,
        200,
    ]

    fila_comunidad = _fila_resumen_irpf_xlsx(
        hoja,
        "Comunidad",
    )

    assert hoja.cell(
        fila_comunidad,
        4,
    ).value == 0

    referencias = ",".join(
        f"E{fila}"
        for fila in filas_gastos
    )

    assert hoja.cell(
        fila_comunidad,
        5,
    ).value == (
        f"=ROUND(SUM({referencias})"
        f"*{referencia_titularidad},2)"
    )


def test_irpf_xlsx_detalle_contrato_sin_apuntes(
    consulta_irpf,
):
    """Un contrato sin apuntes conserva totales conocidos."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-PISO"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:

        inmueble = session.get(
            Inmueble,
            inmueble_id,
        )

        # El contrato existe, pero todavía no se han
        # contabilizado ingresos ni gastos.
        for apunte in list(inmueble.apuntes_contables):
            session.delete(apunte)

        session.commit()

    # El usuario exporta el informe de ese inmueble.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    inicio = _fila_resumen_irpf_xlsx(
        hoja,
        "Detalle por períodos",
    )

    fila_total = next(
        fila[0].row
        for fila in hoja.iter_rows(
            min_row=inicio + 1,
            max_col=1,
        )
        if fila[0].value == "Total"
    )

    assert hoja.cell(fila_total, 4).value == 0
    assert hoja.cell(fila_total, 5).value == 0

    titularidad = _celda_dato_irpf_xlsx(
        hoja,
        "Titularidad",
    )

    referencia_titularidad = (
        f"${titularidad.column_letter}"
        f"${titularidad.row}"
    )

    fila_ingresos = _fila_resumen_irpf_xlsx(
        hoja,
        "Ingresos íntegros",
    )

    assert hoja.cell(
        fila_ingresos,
        4,
    ).value == (
        f"=ROUND(D{fila_total}"
        f"*{referencia_titularidad},2)"
    )


def test_irpf_xlsx_ingresos_sin_asignar_iva(
    consulta_irpf,
):
    """Conserva el IVA y las retenciones de ingresos sin asignar."""

    client, identificadores = consulta_irpf

    inmueble_id = identificadores["IRPF-GARAJE"]

    session_factory = client.application.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:

        # El usuario contabiliza un ingreso anterior
        # al comienzo del contrato del garaje.
        session.add(
            ApunteContable(
                inmueble_id=inmueble_id,
                fecha=date(2025, 1, 15),
                naturaleza="INGRESO",
                categoria="ING_INGRESOS",
                subcategoria="ALQUILERES",
                concepto="Alquiler sin contrato",
                base=10000,
                iva_importe=2100,
                retencion_importe=0,
                total=12100,
                tratamiento="CONTABILIZAR",
            )
        )

        session.commit()

    # El usuario exporta el informe anual.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    inicio = _fila_resumen_irpf_xlsx(
        hoja,
        "Ingresos por alquiler sin asignar",
    )

    cabecera = next(
        fila[0].row
        for fila in hoja.iter_rows(
            min_row=inicio + 1,
        )
        if fila[0].value == "Fecha"
    )

    assert [
        hoja.cell(cabecera, columna).value
        for columna in range(1, 8)
    ] == [
        "Fecha",
        "Unidad",
        "Concepto / Tercero",
        "Ingresos (€)",
        "IVA (€)",
        "Retención (€)",
        "Motivo",
    ]

    fila = cabecera + 1

    assert hoja.cell(fila, 1).is_date
    assert hoja.cell(fila, 2).value == "IRPF-GARAJE"

    assert hoja.cell(
        fila, 3
    ).value == "Alquiler sin contrato"

    assert hoja.cell(fila, 4).value == 100
    assert hoja.cell(fila, 5).value == 21
    assert hoja.cell(fila, 6).value == 0

    assert hoja.cell(fila, 7).value


def test_irpf_xlsx_totales_control_sin_contratos(
    consulta_registro_amortizacion,
):
    """Genera los totales de un inmueble no arrendado."""

    client, inmueble_id = consulta_registro_amortizacion

    # El usuario consulta el ejercicio anterior al
    # inicio del contrato. Existen datos fiscales de 2024.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2024",
            "inmueble_id": inmueble_id,
            "exportar": "xlsx",
        },
    )

    assert response.status_code == 200

    libro = load_workbook(
        BytesIO(response.data)
    )

    hoja = libro.active

    assert any(
        celda.value == "No hay contratos en el ejercicio."
        for fila in hoja.iter_rows()
        for celda in fila
    )

    renta = _celda_dato_irpf_xlsx(
        hoja,
        "Renta imputada",
    )

    renta_control = _celda_dato_irpf_xlsx(
        hoja,
        "Renta inmobiliaria imputada",
    )

    # La ausencia de contratos no impide calcular
    # la renta inmobiliaria imputada.
    assert renta_control.value == (
        f'=IF(ISNUMBER({renta.coordinate}),'
        f'{renta.coordinate},"")'
    )

    reducido_control = _celda_dato_irpf_xlsx(
        hoja,
        "Rendimiento neto reducido del capital inmobiliario",
    )

    retenciones_control = _celda_dato_irpf_xlsx(
        hoja,
        "Retenciones e ingresos a cuenta",
    )

    # No existen rendimientos por alquiler ni retenciones.
    assert reducido_control.value == 0
    assert reducido_control.data_type == "n"

    assert retenciones_control.value == 0
    assert retenciones_control.data_type == "n"


    # Las retenciones atribuidas por comunidades
    # no se trasladan al total de los alquileres.
    retenciones_control = _celda_dato_irpf_xlsx(
        hoja,
        "Retenciones e ingresos a cuenta",
    )

    assert retenciones_control.value == 0
    assert retenciones_control.data_type == "n"


def test_irnr_muestra_alquileres_antes_de_rentas_imputadas():
    """Agrupa las declaraciones por tipo de renta y referencia."""

    app = _crear_app_test()
    session_factory = app.extensions["contab_databases"]["test"]

    with session_factory() as session:
        inquilino = Inquilino(
            nif="12345678Z",
            nombre="Inquilino de prueba",
        )

        # El usuario dispone de dos pisos alquilados
        # durante una parte del ejercicio.
        # Se crean en orden inverso al de sus referencias.
        for letra in ("B", "A"):
            inmueble = _crear_inmueble_prueba(
                referencia=f"PISO-{letra}",
                tipo="P",
                codigo_facturacion=f"P{letra}",
                descripcion=f"Piso {letra}",
                direccion="Calle Mayor",
                poblacion="Madrid",
                provincia="Madrid",
            )

            contrato = Contrato(
                inmueble=inmueble,
                fecha_inicio=date(2025, 1, 1),
                fecha_fin=date(2025, 11, 30),
                fecha_vencimiento=date(2030, 12, 31),
                genera_factura=False,
                fecha_inicio_facturacion=date(2025, 1, 1),
                fianza=0,
                direccion_facturacion="",
                poblacion_facturacion="",
                provincia_facturacion="",
                concepto_factura="",
            )

            contrato.titulares.append(
                ContratoInquilino(
                    inquilino=inquilino,
                    orden=1,
                )
            )

            fiscal = DatosFiscalesInmueble(
                inmueble=inmueble,
                ejercicio=2025,
                valor_catastral=10000000,
                valor_suelo=3000000,
                valor_construccion=7000000,
                amortizacion_aplicada=0,
            )

            # El usuario contabiliza un ingreso de alquiler.
            alquiler = ApunteContable(
                inmueble=inmueble,
                fecha=date(2025, 1, 5),
                naturaleza="INGRESO",
                categoria="ING_INGRESOS",
                subcategoria="ALQUILERES",
                concepto="Alquiler enero",
                base=100000,
                iva_importe=0,
                retencion_importe=0,
                total=100000,
                tratamiento="CONTABILIZAR",
            )

            session.add_all([
                inmueble,
                contrato,
                fiscal,
                alquiler,
            ])

        session.commit()

    client = app.test_client()
    client.post("/", data={"database": "test"})

    # El usuario consulta las declaraciones del ejercicio.
    response = client.get(
        "/informes/irnr",
        query_string={"anio": "2025"},
    )

    assert response.status_code == 200

    # Primero deben aparecer todos los rendimientos del alquiler
    # y después todas las rentas imputadas.
    encabezados = re.findall(
        r"<h2>(Inmueble .*?)</h2>",
        response.text,
    )

    assert encabezados == [
        "Inmueble PISO-A — Rendimientos del alquiler",
        "Inmueble PISO-B — Rendimientos del alquiler",
        "Inmueble PISO-A — Renta inmobiliaria imputada",
        "Inmueble PISO-B — Renta inmobiliaria imputada",
    ]


@pytest.mark.parametrize(
    "situacion, con_otras, grupos",
    [
        ("sin_inmuebles", False, ()),
        ("arrendado", False, ("alquiler",)),
        ("desalquilado", False, ("imputada",)),
        ("parcial", False, ("alquiler", "imputada")),
        ("arrendado", True, ("alquiler", "otras")),
        ("desalquilado", True, ("imputada", "otras")),
        ("parcial", True, ("alquiler", "imputada", "otras")),
        ("solo_otras", True, ("otras",)),
    ],
)
def test_irnr_presentacion_y_separadores(
    situacion, con_otras, grupos
):
    """Separa los tipos de renta y presenta los datos como informe."""

    app = _crear_app_test()
    session_factory = app.extensions["contab_databases"]["test"]

    with session_factory() as session:

        # El usuario dispone de dos inmuebles en la misma
        # situación de arrendamiento durante el ejercicio.
        if situacion != "sin_inmuebles":
            for letra in ("A", "B"):
                inmueble = _crear_inmueble_prueba(
                    referencia=f"PISO-{letra}",
                    tipo="P",
                    codigo_facturacion=f"P{letra}",
                    descripcion=f"Piso {letra}",
                    direccion="Calle Mayor",
                    poblacion="Madrid",
                    provincia="Madrid",
                )

                session.add(inmueble)

                session.add(DatosFiscalesInmueble(
                    inmueble=inmueble,
                    ejercicio=2025,
                    valor_catastral=10000000,
                    valor_suelo=3000000,
                    valor_construccion=7000000,
                    amortizacion_aplicada=0,
                ))

                # Registra el contrato, si existe.
                if situacion in (
                    "arrendado", "parcial", "solo_otras"
                ):
                    fecha_fin = (
                        date(2025, 11, 30)
                        if situacion == "parcial"
                        else date(2025, 12, 31)
                    )

                    contrato = Contrato(
                        inmueble=inmueble,
                        fecha_inicio=date(2025, 1, 1),
                        fecha_fin=fecha_fin,
                        fecha_vencimiento=date(2030, 12, 31),
                        genera_factura=False,
                        fecha_inicio_facturacion=date(2025, 1, 1),
                        fianza=0,
                        direccion_facturacion="",
                        poblacion_facturacion="",
                        provincia_facturacion="",
                        concepto_factura="",
                    )

                    session.add(contrato)

                # Contabiliza los ingresos por alquiler.
                if situacion in ("arrendado", "parcial"):
                    session.add(ApunteContable(
                        inmueble=inmueble,
                        fecha=date(2025, 1, 5),
                        naturaleza="INGRESO",
                        categoria="ING_INGRESOS",
                        subcategoria="ALQUILERES",
                        concepto="Alquiler enero",
                        base=100000,
                        iva_importe=0,
                        retencion_importe=0,
                        total=100000,
                        tratamiento="CONTABILIZAR",
                    ))

                # Contabiliza otras rentas inmobiliarias,
                # cuando corresponde.
                if con_otras:
                    session.add(ApunteContable(
                        inmueble=inmueble,
                        fecha=date(2025, 12, 15),
                        naturaleza="INGRESO",
                        categoria="ING_INGRESOS",
                        subcategoria="RENTAS_COMUNIDAD",
                        concepto="Antena comunitaria",
                        base=20000,
                        iva_importe=0,
                        retencion_importe=0,
                        total=20000,
                        tratamiento="CONTABILIZAR",
                    ))

        session.commit()

    client = app.test_client()
    client.post("/", data={"database": "test"})

    # El usuario consulta el informe del ejercicio.
    response = client.get(
        "/informes/irnr",
        query_string={"anio": "2025"},
    )

    assert response.status_code == 200
    html = response.text

    # Los encabezados y separadores deben aparecer
    # en el orden correspondiente a cada tipo de renta.
    separador = '<hr class="irnr-separador">'

    encabezados = {
        "alquiler": [
            '<h2 class="irnr-titulo-seccion">'
            'Rendimientos del alquiler</h2>',
            "<h2>Inmueble PISO-A — Rendimientos del alquiler</h2>",
            "<h2>Inmueble PISO-B — Rendimientos del alquiler</h2>",
        ],
        "imputada": [
            '<h2 class="irnr-titulo-seccion">'
            'Rentas imputadas</h2>',
            "<h2>Inmueble PISO-A — Renta inmobiliaria imputada</h2>",
            "<h2>Inmueble PISO-B — Renta inmobiliaria imputada</h2>",
        ],
        "otras": [
            '<h2 class="irnr-titulo-seccion">'
            'Otras rentas inmobiliarias — 2025</h2>',
        ],
    }

    elementos_esperados = []

    for indice, grupo in enumerate(grupos):
        if indice > 0:
            elementos_esperados.append(separador)

        elementos_esperados.extend(encabezados[grupo])

    elementos = re.findall(
        r'<hr class="irnr-separador">'
        r'|<h2 class="irnr-titulo-seccion[^"]*">[^<]+</h2>'
        r'|<h2>Inmueble [^<]+</h2>',
        html,
    )

    assert elementos == elementos_esperados

    # Cada declaración o registro de otras rentas
    # dispone de su propia banda de resultados económicos.
    assert html.count('class="irnr-resultados"') == 2 * len(grupos)

    # El informe muestra texto, no campos de formulario
    # de solo lectura.
    assert "readonly" not in html

    # Los selectores superiores siguen disponibles.
    assert 'name="anio"' in html
    assert 'name="tipo_gravamen"' in html
    assert 'name="tipo_imputacion"' in html


def test_indice_informes_enlaza_situacion_contrato():
    """La situación económica individual está disponible en Informes."""

    app = _crear_app_test()
    client = app.test_client()
    client.post("/", data={"database": "test"})

    # El usuario abre el índice de informes.
    response = client.get("/informes/")

    assert response.status_code == 200
    assert "Situación económica de un contrato" in response.text
    assert 'href="/contratos/situacion"' in response.text

    # El usuario accede al informe desde el enlace.
    response = client.get("/contratos/situacion")

    assert response.status_code == 200
    assert "Situación económica del contrato" in response.text


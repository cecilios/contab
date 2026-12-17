"""Pruebas de las rutas web del módulo de informes."""

import re
import pytest

from datetime import date
from io import BytesIO

from contab.app import create_app
from contab.config import CategoriaContable
from contab.database import Base
from contab.models import (
    ApunteContable,
    Contrato,
    DatosFiscalesInmueble,
    Inmueble,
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


@pytest.fixture
def consulta_revision_catastral():
    """Prepara un inmueble para las pruebas de datos fiscales."""

    app = _crear_app_test()

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        inmueble = _crear_inmueble_prueba(
            referencia="PISO-CATASTRO",
            tipo="P",
            codigo_facturacion="PC",
            descripcion="Piso de prueba",
            direccion="Calle Mayor, 10",
            poblacion="Madrid",
            provincia="Madrid",
        )

        session.add(inmueble)
        session.commit()

        inmueble_id = inmueble.id

    client = app.test_client()
    client.post("/", data={"database": "test"})

    return client, session_factory, inmueble_id


@pytest.fixture
def revision_catastral_registrada(
    consulta_revision_catastral,
):
    """Prepara un ejercicio con año de revisión conocido."""

    client, session_factory, inmueble_id = (
        consulta_revision_catastral
    )

    with session_factory() as session:
        session.add(
            DatosFiscalesInmueble(
                inmueble_id=inmueble_id,
                ejercicio=2025,
                valor_catastral=12000000,
                valor_suelo=4000000,
                valor_construccion=8000000,
                amortizacion_aplicada=240000,
                anio_revision_catastral=2018,
            )
        )
        session.commit()

    return client, session_factory, inmueble_id


def _formulario_revision_catastral(**cambios) -> dict:
    """Prepara los datos válidos del formulario fiscal."""

    return {
        "accion": "nuevo",
        "ejercicio": "2025",
        "valor_catastral": "120000,00",
        "valor_suelo": "40000,00",
        "valor_construccion": "80000,00",
        "amortizacion_aplicada": "2400,00",
        "anio_revision_catastral": "2018",
        **cambios,
    }


def _extraer_campo_revision_catastral(html: str) -> str:
    """Localiza el campo de edición del año de revisión."""

    campo = re.search(
        r'<input\b[^>]*\bname="anio_revision_catastral"[^>]*>',
        html,
    )

    assert campo is not None

    return campo.group()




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



def test_pantalla_ingresos_gastos_anuales(
    monkeypatch,
) -> None:
    """Muestra apuntes y totales de un inmueble."""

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
        inmueble = _crear_inmueble_prueba(
            referencia="LOCAL-1",
            tipo="L",
            codigo_facturacion="L1",
            descripcion="Local comercial",
            direccion="Calle Mayor",
            poblacion="Pontevedra",
            provincia="Pontevedra",
        )

        gasto = ApunteContable(
            inmueble=inmueble,
            fecha=date(2026, 4, 10),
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

    response = client.get(
        "/informes/ingresos-gastos-anuales",
        query_string={
            "inmueble_id": inmueble_id,
            "anio": 2026,
        },
    )

    assert response.status_code == 200
    assert "Ingresos y gastos del año" in response.text
    assert "Comunidad abril" in response.text
    assert "De comunidad" in response.text
    assert "43,50" in response.text
    assert "Totales 2T" in response.text
    assert "Totales del año" in response.text
    assert "Imprimir" in response.text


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



def test_indice_informes_enlaza_irnr():
    app = _crear_app_test()
    client = app.test_client()
    client.post('/', data={'database': 'test'})

    response = client.get('/informes/')

    assert response.status_code == 200
    assert 'IRNR. Modelo 210' in response.text
    assert 'href="/informes/irnr"' in response.text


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


def test_revision_catastral_alta(
    consulta_revision_catastral,
) -> None:
    """Guarda el año de revisión y lo muestra en el informe."""

    client, session_factory, inmueble_id = (
        consulta_revision_catastral
    )

    url = f"/inmuebles/{inmueble_id}/datos-fiscales"

    # El usuario abre el formulario de un nuevo ejercicio.
    response = client.get(
        url,
        query_string={"nuevo": "1"},
    )

    assert response.status_code == 200

    campo = _extraer_campo_revision_catastral(
        response.text
    )

    assert 'value=""' in campo

    # El usuario introduce los datos fiscales y guarda.
    response = client.post(
        url,
        data=_formulario_revision_catastral(),
    )

    assert response.status_code == 302

    with session_factory() as session:
        inmueble = session.get(Inmueble, inmueble_id)

        assert len(inmueble.datos_fiscales) == 1

        registro = inmueble.datos_fiscales[0]

        assert registro.ejercicio == 2025
        assert registro.anio_revision_catastral == 2018

    # El usuario vuelve al listado de datos fiscales.
    response = client.get(url)

    assert response.status_code == 200
    assert "Última revisión" in response.text

    assert re.search(
        r"<td>\s*2018\s*</td>",
        response.text,
    )

    # El usuario consulta posteriormente el informe de IRPF.
    response = client.get(
        "/informes/irpf",
        query_string={
            "anio": "2025",
            "inmueble_id": inmueble_id,
        },
    )

    assert response.status_code == 200

    assert re.search(
        r"Última revisión catastral</th>"
        r"\s*<td>\s*2018\s*</td>",
        response.text,
    )


def test_revision_catastral_edicion(
    revision_catastral_registrada,
) -> None:
    """Permite corregir y eliminar el año de revisión."""

    client, session_factory, inmueble_id = (
        revision_catastral_registrada
    )

    url = f"/inmuebles/{inmueble_id}/datos-fiscales"

    # El usuario edita los datos fiscales de 2025.
    response = client.get(
        url,
        query_string={"editar": "2025"},
    )

    assert response.status_code == 200

    campo = _extraer_campo_revision_catastral(
        response.text
    )

    assert 'value="2018"' in campo

    # El usuario corrige el año de revisión y guarda.
    response = client.post(
        url,
        data=_formulario_revision_catastral(
            accion="editar",
            anio_revision_catastral="2019",
        ),
    )

    assert response.status_code == 302

    with session_factory() as session:
        inmueble = session.get(Inmueble, inmueble_id)
        registro = inmueble.datos_fiscales[0]

        assert registro.anio_revision_catastral == 2019
        assert registro.ejercicio == 2025
        assert registro.valor_catastral == 12000000

    # El usuario vuelve a editar y deja el valor en blanco.
    response = client.get(
        url,
        query_string={"editar": "2025"},
    )

    assert response.status_code == 200

    campo = _extraer_campo_revision_catastral(
        response.text
    )

    assert 'value="2019"' in campo

    response = client.post(
        url,
        data=_formulario_revision_catastral(
            accion="editar",
            anio_revision_catastral="",
        ),
    )

    assert response.status_code == 302

    with session_factory() as session:
        inmueble = session.get(Inmueble, inmueble_id)

        assert len(inmueble.datos_fiscales) == 1

        registro = inmueble.datos_fiscales[0]

        assert registro.anio_revision_catastral is None
        assert registro.ejercicio == 2025


def test_revision_catastral_copia_ejercicio(
    revision_catastral_registrada,
) -> None:
    """Propone el último año de revisión al crear un ejercicio."""

    client, session_factory, inmueble_id = (
        revision_catastral_registrada
    )

    url = f"/inmuebles/{inmueble_id}/datos-fiscales"

    # El usuario pulsa Nuevo ejercicio.
    response = client.get(
        url,
        query_string={"nuevo": "1"},
    )

    assert response.status_code == 200

    campo = _extraer_campo_revision_catastral(
        response.text
    )

    assert 'value="2018"' in campo

    assert 'value="2026"' in response.text

    # Consultar el formulario todavía no crea ningún registro.
    with session_factory() as session:
        inmueble = session.get(Inmueble, inmueble_id)

        assert len(inmueble.datos_fiscales) == 1
        assert inmueble.datos_fiscales[0].ejercicio == 2025


def test_revision_catastral_opcional(
    consulta_revision_catastral,
) -> None:
    """Permite registrar datos fiscales sin año de revisión."""

    client, session_factory, inmueble_id = (
        consulta_revision_catastral
    )

    url = f"/inmuebles/{inmueble_id}/datos-fiscales"

    # El usuario registra el ejercicio dejando el año en blanco.
    response = client.post(
        url,
        data=_formulario_revision_catastral(
            anio_revision_catastral="",
        ),
    )

    assert response.status_code == 302

    with session_factory() as session:
        inmueble = session.get(Inmueble, inmueble_id)
        registro = inmueble.datos_fiscales[0]

        assert registro.anio_revision_catastral is None

    # El listado representa el dato desconocido con un guion.
    response = client.get(url)

    assert response.status_code == 200
    assert "Última revisión" in response.text

    assert re.search(
        r"<td>\s*—\s*</td>",
        response.text,
    )


@pytest.mark.parametrize(
    "revision",
    [
        "abc",
        "0",
        "-1",
        "2018,5",
        "2026",
        "10000",
    ],
)
def test_revision_catastral_rechaza_valor_invalido(
    revision_catastral_registrada,
    revision: str,
) -> None:
    """Rechaza un año incorrecto sin alterar los datos guardados."""

    client, session_factory, inmueble_id = (
        revision_catastral_registrada
    )

    url = f"/inmuebles/{inmueble_id}/datos-fiscales"

    # El usuario intenta guardar un año de revisión inválido.
    response = client.post(
        url,
        data=_formulario_revision_catastral(
            accion="editar",
            anio_revision_catastral=revision,
            amortizacion_aplicada="3000,00",
        ),
    )

    assert response.status_code == 400
    assert "año de revisión catastral" in response.text.lower()

    # El formulario conserva el texto introducido
    # para que el usuario pueda corregirlo.
    campo = _extraer_campo_revision_catastral(
        response.text
    )

    assert f'value="{revision}"' in campo

    # No se modifica ninguno de los datos del ejercicio.
    with session_factory() as session:
        inmueble = session.get(Inmueble, inmueble_id)
        registro = inmueble.datos_fiscales[0]

        assert registro.anio_revision_catastral == 2018
        assert registro.amortizacion_aplicada == 240000



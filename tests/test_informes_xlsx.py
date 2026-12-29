
"""Pruebas de exportación XLSX de informes."""

from io import BytesIO
from datetime import date
from types import SimpleNamespace
from openpyxl import load_workbook
from decimal import Decimal

from contab.informes.xlsx import (
    generar_xlsx_detalle_ingresos_gastos,
    generar_xlsx_ingresos_gastos,
    generar_xlsx_resumen_iva,
)
from contab.informes.detalle_ingresos_gastos import (
    BloqueDetalle,
    DetalleIngresosGastos,
    GrupoDetalle,
    LineaDetalle,
    SubgrupoDetalle,
)



def _crear_informe_detalle_xlsx(
    referencia: str = "LOCAL-1",
    descripcion: str = "Local comercial",
) -> DetalleIngresosGastos:
    """Construye un informe económico para probar su exportación."""

    inmueble = SimpleNamespace(
        referencia=referencia,
        descripcion=descripcion,
    )

    alquileres = GrupoDetalle(
        codigo="00",
        nombre="Alquileres",
        lineas=[
            LineaDetalle(
                fecha=date(2026, 1, 5),
                concepto="Alquiler enero",
                importe=65000,
            ),
            LineaDetalle(
                fecha=date(2026, 2, 5),
                concepto="Alquiler febrero",
                importe=65000,
            ),
        ],
        subgrupos=[],
        total=130000,
    )

    comunidad = GrupoDetalle(
        codigo="02",
        nombre="Comunidad",
        lineas=[
            LineaDetalle(
                fecha=date(2026, 2, 10),
                concepto="Comunidad febrero",
                importe=12000,
            ),
        ],
        subgrupos=[],
        total=12000,
    )

    ibi = SubgrupoDetalle(
        codigo="07.01",
        nombre="Impuesto sobre Bienes Inmuebles",
        lineas=[
            LineaDetalle(
                fecha=date(2026, 3, 10),
                concepto="Primer recibo IBI",
                importe=1010,
            ),
            LineaDetalle(
                fecha=date(2026, 4, 10),
                concepto="Segundo recibo IBI",
                importe=1010,
            ),
            LineaDetalle(
                fecha=date(2026, 5, 10),
                concepto="Tercer recibo IBI",
                importe=1010,
            ),
        ],
        total=3030,
    )

    residuos = SubgrupoDetalle(
        codigo="07.02",
        nombre="Tasa de residuos",
        lineas=[
            LineaDetalle(
                fecha=date(2026, 6, 10),
                concepto="Recibo tasa de residuos",
                importe=10000,
            ),
            LineaDetalle(
                fecha=date(2026, 7, 10),
                concepto="Devolución tasa de residuos",
                importe=-2000,
            ),
        ],
        total=8000,
    )

    tributos = GrupoDetalle(
        codigo="07",
        nombre="Tributos y tasas",
        lineas=[
            LineaDetalle(
                fecha=date(2026, 1, 15),
                concepto="Tributo sin subcategoría",
                importe=5000,
            ),
        ],
        subgrupos=[
            ibi,
            residuos,
        ],
        total=16030,
    )

    return DetalleIngresosGastos(
        inmueble=inmueble,
        anio=2026,
        ingresos=BloqueDetalle(
            nombre="INGRESOS",
            grupos=[alquileres],
            total=130000,
        ),
        gastos=BloqueDetalle(
            nombre="GASTOS",
            grupos=[
                comunidad,
                tributos,
            ],
            total=28030,
        ),
        resultado=101970,
    )


def _fila_detalle_xlsx(
    hoja,
    texto: str,
) -> int:
    """Localiza una fila por su etiqueta en las columnas A o B."""

    filas = [
        fila[0].row
        for fila in hoja.iter_rows(
            min_col=1,
            max_col=2,
        )
        if any(
            celda.value == texto
            for celda in fila
        )
    ]

    assert len(filas) == 1, (
        f"Se esperaba una única fila para {texto!r}, "
        f"pero se encontraron {len(filas)}."
    )

    return filas[0]



def test_xlsx_resumen_iva_valores_y_formulas():
    """Conserva valores contables y genera sumas en Excel."""

    filas = [
        ["Resumen del año 2026", "", "", "", "", ""],
        ["", "", "", "", "", ""],
        [
            "Notas:",
            "Neto significa Ingr. Bruto - Gastos "
            "- Retención/Hacienda",
            "", "", "", "",
        ],
        ["", "", "", "", "", ""],
        [
            "1T - Locales comerciales",
            "Ingr. Bruto", "Gastos",
            "Retención", "IVA", "Neto",
        ],
        ["LOCAL-1", 100000, 20000, 19000, 21000, 61000],
        ["Totales Locales comerciales", 100000, 20000, 19000, 21000, 61000],
        ["", "", "", "", "", ""],
        [
            "1T - Pisos y otros",
            "Ingr. Bruto", "Gastos",
            "Hacienda (25,00%)", "IVA", "Neto",
        ],
        ["PISO-1", 80000, 20000, 15000, 0, 45000],
        ["Totales Pisos y otros", 80000, 20000, 15000, 0, 45000],
        ["", "", "", "", "", ""],
        ["Totales 1T", 180000, 40000, 34000, 21000, 85000],
        ["", "", "", "", "", ""],
        ["Totales del año 2026", 180000, 40000, 34000, 21000, 85000],
    ]

    contenido = generar_xlsx_resumen_iva(filas)

    libro = load_workbook(BytesIO(contenido))
    hoja = libro["Resumen anual IVA"]

    # Importes contables como números en euros.
    assert hoja["B6"].value == 1000
    assert hoja["C6"].value == 200
    assert hoja["D6"].value == 190
    assert hoja["E6"].value == 210

    assert hoja["B10"].value == 800
    assert hoja["D10"].value == 150

    # Neto y totales como fórmulas.
    assert hoja["F6"].value == "=B6-C6-D6"
    assert hoja["F10"].value == "=B10-C10-D10"

    assert hoja["B7"].value == "=SUM(B6:B6)"
    assert hoja["B11"].value == "=SUM(B10:B10)"
    assert hoja["B13"].value == "=SUM(B7,B11)"
    assert hoja["B15"].value == "=SUM(B13)"

    assert hoja["B6"].number_format != "General"
    assert hoja.column_dimensions["A"].width == 30


def test_xlsx_ingresos_gastos_hojas_importes_y_totales():
    """Exporta datos contables sin reproducir sus cálculos."""

    categorias = (
        ("GAS_COMUNIDAD", "De comunidad"),
        ("GAS_SEGUROS", "Primas de seguros"),
    )

    def importes(ingresos=0, comunidad=0, seguros=0,
                 iva=0, retencion=0):
        return {
            "ingresos": ingresos,
            "gastos": {
                "GAS_COMUNIDAD": comunidad,
                "GAS_SEGUROS": seguros,
            },
            "total_gastos": comunidad + seguros,
            "iva": iva,
            "retencion": retencion,
        }

    trimestres = [
        {
            "numero": 1,
            "filas": [
                {
                    "fecha": date(2026, 1, 5),
                    "concepto": "Alquiler enero",
                    **importes(
                        ingresos=100000,
                        iva=21000,
                        retencion=19000,
                    ),
                },
                {
                    "fecha": date(2026, 2, 10),
                    "concepto": "Comunidad febrero",
                    **importes(comunidad=4350),
                },
            ],
            "totales": importes(
                ingresos=100000,
                comunidad=4350,
                iva=21000,
                retencion=19000,
            ),
        },
        *[
            {
                "numero": numero,
                "filas": [],
                "totales": importes(),
            }
            for numero in (2, 3, 4)
        ],
    ]

    informe = {
        "inmueble": SimpleNamespace(
            referencia="LOCAL-1",
            descripcion="Local comercial",
        ),
        "anio": 2026,
        "categorias_gasto": categorias,
        "trimestres": trimestres,
        "totales_anuales": importes(
            ingresos=100000,
            comunidad=4350,
            iva=21000,
            retencion=19000,
        ),
    }

    # Dos referencias iguales deben producir hojas distintas.
    contenido = generar_xlsx_ingresos_gastos(
        [informe, informe]
    )

    libro = load_workbook(BytesIO(contenido))

    assert libro.sheetnames == [
        "LOCAL-1",
        "LOCAL-1 (2)",
    ]

    hoja = libro["LOCAL-1"]

    # Cada hoja identifica el ejercicio en su título,
    # sus encabezados trimestrales y sus totales.
    for hoja_inmueble in libro.worksheets:
        assert hoja_inmueble["A1"].value.startswith(
            "Ingresos y gastos del año 2026"
        )

        etiquetas = [
            celda.value
            for celda in hoja_inmueble["B"]
        ]

        for trimestre in range(1, 5):
            assert (
                f"{trimestre}T 2026 - Concepto"
                in etiquetas
            )

            assert etiquetas.count(
                f"Totales {trimestre}T 2026"
            ) == 2

        assert etiquetas.count(
            "Totales del año 2026"
        ) == 2

    # Cabecera dinámica: A fecha, B concepto, C ingreso,
    # D y E categorías, F IVA, G retención.
    assert hoja["D3"].value == "De comunidad"
    assert hoja["E3"].value == "Primas de seguros"
    assert hoja["F3"].value == "IVA"
    assert hoja["G3"].value == "Retención"

    # Los importes de detalle son números en euros.
    assert hoja["C4"].value == 1000
    assert hoja["F4"].value == 210
    assert hoja["G4"].value == 190
    assert hoja["D5"].value == 43.50

    # No hay columna de total de gastos en el detalle.
    assert hoja["H3"].value is None

    # Totales trimestrales mediante fórmulas Excel.
    assert hoja["C6"].value == "=SUM(C4:C5)"
    assert hoja["D6"].value == "=SUM(D4:D5)"

    # Resumen: ingresos en C y gastos en D.
    # La fila de resumen sigue a una fila en blanco.
    assert hoja["C9"].value == "=C6"
    assert hoja["D9"].value == "=SUM(D6,E6)"

    # Comprobamos los totales anuales
    totales_anuales = [
        fila
        for fila in hoja.iter_rows()
        if fila[1].value == "Totales del año 2026"
        and fila[2].data_type == "f"
    ]

    # Una fila corresponde al desglose por categorías;
    # la otra, al resumen anual.
    assert len(totales_anuales) == 2

    fila_desglose, fila_resumen = totales_anuales

    # El desglose suma los cuatro trimestres.
    assert fila_desglose[2].value.startswith("=SUM(")

    # El resumen toma los ingresos del desglose anual.
    assert fila_resumen[2].value == (
        f"=C{fila_desglose[2].row}"
    )

    # Los gastos del resumen suman las categorías anuales.
    assert fila_resumen[3].value == (
        f"=SUM(D{fila_desglose[2].row},"
        f"E{fila_desglose[2].row})"
    )


def test_xlsx_detalle_ingresos_gastos_estructura():
    """Exporta un inmueble con la estructura económica del informe."""

    informe = _crear_informe_detalle_xlsx()

    contenido = generar_xlsx_detalle_ingresos_gastos(
        [informe]
    )

    libro = load_workbook(BytesIO(contenido))

    assert libro.sheetnames == ["LOCAL-1"]

    hoja = libro["LOCAL-1"]

    assert hoja.max_column == 3

    assert hoja["A1"].value == (
        "Detalle de ingresos y gastos del año 2026"
    )

    assert hoja["A2"].value == (
        "LOCAL-1 — Local comercial"
    )

    fila_cabecera = _fila_detalle_xlsx(
        hoja,
        "Fecha",
    )

    assert [
        hoja.cell(fila_cabecera, columna).value
        for columna in range(1, 4)
    ] == [
        "Fecha",
        "Concepto",
        "EUR",
    ]

    etiquetas = [
        "INGRESOS",
        "00 — Alquileres",
        "Alquiler enero",
        "Alquiler febrero",
        "Total 00 — Alquileres",
        "TOTAL INGRESOS",
        "GASTOS",
        "02 — Comunidad",
        "Comunidad febrero",
        "Total 02 — Comunidad",
        "07 — Tributos y tasas",
        "Tributo sin subcategoría",
        "07.01 — Impuesto sobre Bienes Inmuebles",
        "Primer recibo IBI",
        "Segundo recibo IBI",
        "Tercer recibo IBI",
        "Subtotal 07.01 — Impuesto sobre Bienes Inmuebles",
        "07.02 — Tasa de residuos",
        "Recibo tasa de residuos",
        "Devolución tasa de residuos",
        "Subtotal 07.02 — Tasa de residuos",
        "Total 07 — Tributos y tasas",
        "TOTAL GASTOS",
        "RESULTADO ECONÓMICO",
    ]

    filas = [
        _fila_detalle_xlsx(hoja, etiqueta)
        for etiqueta in etiquetas
    ]

    assert filas == sorted(filas)

    assert fila_cabecera < filas[0]

    assert not any(
        celda.value in {"CHF", "1 EUR =", "1 CHF ="}
        for fila in hoja.iter_rows()
        for celda in fila
    )


def test_xlsx_detalle_ingresos_gastos_fechas_e_importes():
    """Exporta fechas reales e importes numéricos en euros."""

    informe = _crear_informe_detalle_xlsx()

    contenido = generar_xlsx_detalle_ingresos_gastos(
        [informe]
    )

    libro = load_workbook(BytesIO(contenido))
    hoja = libro["LOCAL-1"]

    datos = [
        (
            "Alquiler enero",
            date(2026, 1, 5),
            650,
        ),
        (
            "Alquiler febrero",
            date(2026, 2, 5),
            650,
        ),
        (
            "Comunidad febrero",
            date(2026, 2, 10),
            120,
        ),
        (
            "Tributo sin subcategoría",
            date(2026, 1, 15),
            50,
        ),
        (
            "Primer recibo IBI",
            date(2026, 3, 10),
            10.10,
        ),
        (
            "Segundo recibo IBI",
            date(2026, 4, 10),
            10.10,
        ),
        (
            "Tercer recibo IBI",
            date(2026, 5, 10),
            10.10,
        ),
        (
            "Recibo tasa de residuos",
            date(2026, 6, 10),
            100,
        ),
        (
            "Devolución tasa de residuos",
            date(2026, 7, 10),
            -20,
        ),
    ]

    for concepto, fecha, importe in datos:
        fila = _fila_detalle_xlsx(
            hoja,
            concepto,
        )

        celda_fecha = hoja.cell(fila, 1)
        celda_importe = hoja.cell(fila, 3)

        assert celda_fecha.is_date
        assert celda_fecha.value.date() == fecha

        assert celda_fecha.number_format == "DD/MM/YYYY"

        assert celda_importe.data_type == "n"
        assert celda_importe.value == importe

        assert celda_importe.number_format == (
            "#,##0.00;[Red]-#,##0.00"
        )

        assert celda_importe.alignment.horizontal == "right"


def test_xlsx_detalle_ingresos_gastos_formulas_totales():
    """Calcula los totales sin duplicar líneas ni subtotales."""

    informe = _crear_informe_detalle_xlsx()

    contenido = generar_xlsx_detalle_ingresos_gastos(
        [informe]
    )

    libro = load_workbook(BytesIO(contenido))
    hoja = libro["LOCAL-1"]

    alquiler_enero = _fila_detalle_xlsx(
        hoja,
        "Alquiler enero",
    )

    alquiler_febrero = _fila_detalle_xlsx(
        hoja,
        "Alquiler febrero",
    )

    total_alquileres = _fila_detalle_xlsx(
        hoja,
        "Total 00 — Alquileres",
    )

    total_ingresos = _fila_detalle_xlsx(
        hoja,
        "TOTAL INGRESOS",
    )

    comunidad = _fila_detalle_xlsx(
        hoja,
        "Comunidad febrero",
    )

    total_comunidad = _fila_detalle_xlsx(
        hoja,
        "Total 02 — Comunidad",
    )

    tributo_directo = _fila_detalle_xlsx(
        hoja,
        "Tributo sin subcategoría",
    )

    primer_ibi = _fila_detalle_xlsx(
        hoja,
        "Primer recibo IBI",
    )

    tercer_ibi = _fila_detalle_xlsx(
        hoja,
        "Tercer recibo IBI",
    )

    subtotal_ibi = _fila_detalle_xlsx(
        hoja,
        "Subtotal 07.01 — Impuesto sobre Bienes Inmuebles",
    )

    recibo_residuos = _fila_detalle_xlsx(
        hoja,
        "Recibo tasa de residuos",
    )

    devolucion_residuos = _fila_detalle_xlsx(
        hoja,
        "Devolución tasa de residuos",
    )

    subtotal_residuos = _fila_detalle_xlsx(
        hoja,
        "Subtotal 07.02 — Tasa de residuos",
    )

    total_tributos = _fila_detalle_xlsx(
        hoja,
        "Total 07 — Tributos y tasas",
    )

    total_gastos = _fila_detalle_xlsx(
        hoja,
        "TOTAL GASTOS",
    )

    resultado = _fila_detalle_xlsx(
        hoja,
        "RESULTADO ECONÓMICO",
    )

    # Totales de categorías sin subcategorías.
    assert hoja.cell(total_alquileres, 3).value == (
        f"=ROUND(SUM(C{alquiler_enero}:"
        f"C{alquiler_febrero}),2)"
    )

    assert hoja.cell(total_comunidad, 3).value == (
        f"=ROUND(SUM(C{comunidad}:C{comunidad}),2)"
    )

    # Subtotales de las subcategorías.
    assert hoja.cell(subtotal_ibi, 3).value == (
        f"=ROUND(SUM(C{primer_ibi}:C{tercer_ibi}),2)"
    )

    assert hoja.cell(subtotal_residuos, 3).value == (
        f"=ROUND(SUM(C{recibo_residuos}:"
        f"C{devolucion_residuos}),2)"
    )

    # La categoría contiene una línea directa y dos
    # subcategorías. Solo deben sumarse esos elementos.
    assert hoja.cell(total_tributos, 3).value == (
        f"=ROUND(SUM(C{tributo_directo},"
        f"C{subtotal_ibi},C{subtotal_residuos}),2)"
    )

    # Los totales de bloque suman los totales de grupo.
    assert hoja.cell(total_ingresos, 3).value == (
        f"=ROUND(SUM(C{total_alquileres}),2)"
    )

    assert hoja.cell(total_gastos, 3).value == (
        f"=ROUND(SUM(C{total_comunidad},"
        f"C{total_tributos}),2)"
    )

    # El resultado económico resta los gastos a los ingresos.
    assert hoja.cell(resultado, 3).value == (
        f"=ROUND(C{total_ingresos}-C{total_gastos},2)"
    )

    for fila in [
        total_alquileres,
        total_comunidad,
        subtotal_ibi,
        subtotal_residuos,
        total_tributos,
        total_ingresos,
        total_gastos,
        resultado,
    ]:
        celda = hoja.cell(fila, 3)

        assert celda.data_type == "f"

        assert celda.number_format == (
            "#,##0.00;[Red]-#,##0.00"
        )


def test_xlsx_detalle_ingresos_gastos_con_chf():
    """Incluye el tipo de cambio y la segunda columna monetaria."""

    informe = _crear_informe_detalle_xlsx()

    contenido = generar_xlsx_detalle_ingresos_gastos(
        [informe],
        tipo_cambio=Decimal("0.964"),
    )

    libro = load_workbook(BytesIO(contenido))
    hoja = libro["LOCAL-1"]

    assert hoja.max_column == 4

    assert hoja["A3"].value is None
    assert hoja["A4"].value is None

    assert hoja["B3"].value == "1 EUR = "
    assert hoja["C3"].value == 0.964
    assert hoja["C3"].data_type == "n"
    assert hoja["D3"].value == "CHF"

    assert hoja["C3"].number_format != "General"

    assert hoja["B4"].value == "1 CHF = "
    assert hoja["C4"].value == "=ROUND(1/$C$3,4)"
    assert hoja["C4"].data_type == "f"
    assert hoja["C4"].number_format == "0.0000"
    assert hoja["D4"].value == "EUR"

    for fila in (3, 4):
        assert hoja.cell(fila, 2).alignment.horizontal == "right"
        assert hoja.cell(fila, 3).alignment.horizontal == "center"
        assert hoja.cell(fila, 4).alignment.horizontal == "left"

    fila_cabecera = _fila_detalle_xlsx(
        hoja,
        "Fecha",
    )

    assert fila_cabecera > 4

    assert [
        hoja.cell(fila_cabecera, columna).value
        for columna in range(1, 5)
    ] == [
        "Fecha",
        "Concepto",
        "EUR",
        "CHF",
    ]

    alquiler = _fila_detalle_xlsx(
        hoja,
        "Alquiler enero",
    )

    assert hoja.cell(alquiler, 3).value == 650

    assert hoja.cell(alquiler, 4).value == (
        f"=ROUND(C{alquiler}*$C$3,2)"
    )

    devolucion = _fila_detalle_xlsx(
        hoja,
        "Devolución tasa de residuos",
    )

    assert hoja.cell(devolucion, 3).value == -20

    assert hoja.cell(devolucion, 4).value == (
        f"=ROUND(C{devolucion}*$C$3,2)"
    )

    assert hoja.cell(devolucion, 4).data_type == "f"

    assert hoja.cell(devolucion, 4).number_format == (
        "#,##0.00;[Red]-#,##0.00"
    )


def test_xlsx_detalle_ingresos_gastos_conversion_independiente():
    """Convierte cada importe CHF desde su correspondiente EUR."""

    informe = _crear_informe_detalle_xlsx()

    contenido = generar_xlsx_detalle_ingresos_gastos(
        [informe],
        tipo_cambio=Decimal("0.964"),
    )

    libro = load_workbook(BytesIO(contenido))
    hoja = libro["LOCAL-1"]

    conceptos = [
        "Alquiler enero",
        "Alquiler febrero",
        "Total 00 — Alquileres",
        "TOTAL INGRESOS",
        "Comunidad febrero",
        "Total 02 — Comunidad",
        "Tributo sin subcategoría",
        "Primer recibo IBI",
        "Segundo recibo IBI",
        "Tercer recibo IBI",
        "Subtotal 07.01 — Impuesto sobre Bienes Inmuebles",
        "Recibo tasa de residuos",
        "Devolución tasa de residuos",
        "Subtotal 07.02 — Tasa de residuos",
        "Total 07 — Tributos y tasas",
        "TOTAL GASTOS",
        "RESULTADO ECONÓMICO",
    ]

    for concepto in conceptos:
        fila = _fila_detalle_xlsx(
            hoja,
            concepto,
        )

        celda_eur = hoja.cell(fila, 3)
        celda_chf = hoja.cell(fila, 4)

        assert celda_eur.data_type in {"n", "f"}

        assert celda_chf.data_type == "f"

        assert celda_chf.value == (
            f"=ROUND(C{fila}*$C$3,2)"
        )

        assert celda_chf.number_format == (
            "#,##0.00;[Red]-#,##0.00"
        )

        assert celda_chf.alignment.horizontal == "right"


def test_xlsx_detalle_ingresos_gastos_varios_inmuebles():
    """Genera una hoja autónoma por cada inmueble."""

    informes = [
        _crear_informe_detalle_xlsx(
            referencia="LOCAL-1",
            descripcion="Local comercial",
        ),
        _crear_informe_detalle_xlsx(
            referencia="PISO-1",
            descripcion="Vivienda",
        ),
        _crear_informe_detalle_xlsx(
            referencia="GARAJE-1",
            descripcion="Plaza de garaje",
        ),
    ]

    contenido = generar_xlsx_detalle_ingresos_gastos(
        informes,
        tipo_cambio=Decimal("0.964"),
    )

    libro = load_workbook(BytesIO(contenido))

    assert libro.sheetnames == [
        "LOCAL-1",
        "PISO-1",
        "GARAJE-1",
    ]

    for informe, hoja in zip(informes, libro.worksheets):
        assert hoja["A1"].value == (
            "Detalle de ingresos y gastos del año 2026"
        )

        assert hoja["A2"].value == (
            f"{informe.inmueble.referencia} — "
            f"{informe.inmueble.descripcion}"
        )

        assert hoja["C3"].value == 0.964
        assert hoja["C4"].value == "=ROUND(1/$C$3,4)"

        resultado = _fila_detalle_xlsx(
            hoja,
            "RESULTADO ECONÓMICO",
        )

        assert hoja.cell(resultado, 4).value == (
            f"=ROUND(C{resultado}*$C$3,2)"
        )


def test_xlsx_detalle_ingresos_gastos_nombres_hojas():
    """Adapta las referencias a nombres de hoja válidos y únicos."""

    informes = [
        _crear_informe_detalle_xlsx(
            referencia="LOCAL/1",
        ),
        _crear_informe_detalle_xlsx(
            referencia="LOCAL:1",
        ),
        _crear_informe_detalle_xlsx(
            referencia="local-1",
        ),
        _crear_informe_detalle_xlsx(
            referencia="X" * 40,
        ),
    ]

    contenido = generar_xlsx_detalle_ingresos_gastos(
        informes
    )

    libro = load_workbook(BytesIO(contenido))

    assert libro.sheetnames == [
        "LOCAL-1",
        "LOCAL-1 (2)",
        "local-1 (3)",
        "X" * 31,
    ]

    # La identificación del inmueble conserva la
    # referencia original, aunque cambie el nombre de hoja.
    assert libro["LOCAL-1"]["A2"].value == (
        "LOCAL/1 — Local comercial"
    )

    assert libro["LOCAL-1 (2)"]["A2"].value == (
        "LOCAL:1 — Local comercial"
    )


def test_xlsx_detalle_ingresos_gastos_informe_vacio():
    """Exporta los bloques vacíos y sus totales cero."""

    informe = DetalleIngresosGastos(
        inmueble=SimpleNamespace(
            referencia="PISO-VACIO",
            descripcion="Vivienda sin actividad",
        ),
        anio=2026,
        ingresos=BloqueDetalle(
            nombre="INGRESOS",
            grupos=[],
            total=0,
        ),
        gastos=BloqueDetalle(
            nombre="GASTOS",
            grupos=[],
            total=0,
        ),
        resultado=0,
    )

    contenido = generar_xlsx_detalle_ingresos_gastos(
        [informe],
        tipo_cambio=Decimal("0.964"),
    )

    libro = load_workbook(BytesIO(contenido))

    assert libro.sheetnames == [
        "PISO-VACIO",
    ]

    hoja = libro["PISO-VACIO"]

    assert hoja["C3"].value == 0.964

    ingresos = _fila_detalle_xlsx(
        hoja,
        "INGRESOS",
    )

    sin_ingresos = _fila_detalle_xlsx(
        hoja,
        "Sin ingresos en este ejercicio.",
    )

    total_ingresos = _fila_detalle_xlsx(
        hoja,
        "TOTAL INGRESOS",
    )

    gastos = _fila_detalle_xlsx(
        hoja,
        "GASTOS",
    )

    sin_gastos = _fila_detalle_xlsx(
        hoja,
        "Sin gastos en este ejercicio.",
    )

    total_gastos = _fila_detalle_xlsx(
        hoja,
        "TOTAL GASTOS",
    )

    resultado = _fila_detalle_xlsx(
        hoja,
        "RESULTADO ECONÓMICO",
    )

    assert (
        ingresos
        < sin_ingresos
        < total_ingresos
        < gastos
        < sin_gastos
        < total_gastos
        < resultado
    )

    assert hoja.cell(total_ingresos, 3).value == "=0"
    assert hoja.cell(total_gastos, 3).value == "=0"

    assert hoja.cell(resultado, 3).value == (
        f"=ROUND(C{total_ingresos}-C{total_gastos},2)"
    )

    for fila in [
        total_ingresos,
        total_gastos,
        resultado,
    ]:
        assert hoja.cell(fila, 4).value == (
            f"=ROUND(C{fila}*$C$3,2)"
        )


def test_xlsx_detalle_ingresos_gastos_sin_inmuebles():
    """Genera un libro válido aunque no haya inmuebles."""

    contenido = generar_xlsx_detalle_ingresos_gastos(
        []
    )

    libro = load_workbook(BytesIO(contenido))

    assert libro.sheetnames == [
        "Sin inmuebles",
    ]

    hoja = libro["Sin inmuebles"]

    assert hoja["A1"].value == (
        "No hay inmuebles para exportar."
    )


def test_xlsx_detalle_ingresos_gastos_conceptos_como_texto():
    """No interpreta los conceptos contables como fórmulas."""

    informe = _crear_informe_detalle_xlsx()

    informe.ingresos.grupos[0].lineas[0].concepto = (
        "=1+2"
    )

    contenido = generar_xlsx_detalle_ingresos_gastos(
        [informe]
    )

    libro = load_workbook(BytesIO(contenido))
    hoja = libro["LOCAL-1"]

    fila = _fila_detalle_xlsx(
        hoja,
        "'=1+2",
    )

    celda = hoja.cell(fila, 2)

    assert celda.data_type == "s"
    assert celda.value == "'=1+2"

    assert hoja.cell(fila, 3).value == 650


def test_xlsx_detalle_ingresos_gastos_presentacion_impresion():
    """Configura una hoja legible e imprimible en A4 vertical."""

    informe = _crear_informe_detalle_xlsx()

    contenido = generar_xlsx_detalle_ingresos_gastos(
        [informe],
        tipo_cambio=Decimal("0.964"),
    )

    libro = load_workbook(BytesIO(contenido))
    hoja = libro["LOCAL-1"]

    assert hoja.sheet_view.showGridLines is False

    # Cabecera del informe.
    assert hoja["A1"].font.name == "Liberation Sans"
    assert hoja["A1"].font.sz == 14
    assert hoja["A1"].font.bold

    assert hoja["A1"].alignment.horizontal == "center"
    assert hoja["A2"].alignment.horizontal == "center"
    assert hoja["A2"].font.bold

    rangos_combinados = {
        str(rango)
        for rango in hoja.merged_cells.ranges
    }

    assert "A1:D1" in rangos_combinados
    assert "A2:D2" in rangos_combinados

    # Sangría de las líneas pertenecientes a subcategorías.
    fila_directa = _fila_detalle_xlsx(
        hoja,
        "Tributo sin subcategoría",
    )

    fila_subgrupo = _fila_detalle_xlsx(
        hoja,
        "Primer recibo IBI",
    )

    assert (
        hoja.cell(fila_subgrupo, 2).alignment.indent
        > hoja.cell(fila_directa, 2).alignment.indent
    )

    # Las filas de totales aparecen destacadas.
    total_ingresos = _fila_detalle_xlsx(
        hoja,
        "TOTAL INGRESOS",
    )

    gastos = _fila_detalle_xlsx(
        hoja,
        "GASTOS",
    )

    total_gastos = _fila_detalle_xlsx(
        hoja,
        "TOTAL GASTOS",
    )

    resultado = _fila_detalle_xlsx(
        hoja,
        "RESULTADO ECONÓMICO",
    )

    for fila in [
        total_ingresos,
        total_gastos,
        resultado,
    ]:
        assert hoja.cell(fila, 3).font.bold
        assert hoja.cell(fila, 4).font.bold

    # Se conserva la separación entre bloques.
    assert gastos > total_ingresos + 1
    assert resultado > total_gastos + 1

    # Separación entre subgrupos consecutivos.
    subtotal_ibi = _fila_detalle_xlsx(
        hoja,
        "Subtotal 07.01 — Impuesto sobre Bienes Inmuebles",
    )

    cabecera_residuos = _fila_detalle_xlsx(
        hoja,
        "07.02 — Tasa de residuos",
    )

    assert cabecera_residuos == subtotal_ibi + 2

    assert all(
        celda.value is None
        for celda in hoja[subtotal_ibi + 1]
    )

    # Separación entre grupos consecutivos.
    total_comunidad = _fila_detalle_xlsx(
        hoja,
        "Total 02 — Comunidad",
    )

    cabecera_tributos = _fila_detalle_xlsx(
        hoja,
        "07 — Tributos y tasas",
    )

    assert cabecera_tributos == total_comunidad + 2

    assert all(
        celda.value is None
        for celda in hoja[total_comunidad + 1]
    )

    # No se introduce separación entre el último
    # grupo y el total del bloque.
    total_tributos = _fila_detalle_xlsx(
        hoja,
        "Total 07 — Tributos y tasas",
    )

    assert total_gastos == total_tributos + 1

    # Separación entre el último subtotal
    # y el total del grupo.
    subtotal_residuos = _fila_detalle_xlsx(
        hoja,
        "Subtotal 07.02 — Tasa de residuos",
    )

    total_tributos = _fila_detalle_xlsx(
        hoja,
        "Total 07 — Tributos y tasas",
    )

    assert total_tributos == subtotal_residuos + 2

    assert all(
        celda.value is None
        for celda in hoja[subtotal_residuos + 1]
    )

    # Los grupos sin subgrupos no necesitan esta separación.
    comunidad = _fila_detalle_xlsx(
        hoja,
        "Comunidad febrero",
    )

    total_comunidad = _fila_detalle_xlsx(
        hoja,
        "Total 02 — Comunidad",
    )

    assert total_comunidad == comunidad + 1

    # Alineación horizontal de los literales de total de grupo.
    for etiqueta in [
        "Total 00 — Alquileres",
        "Total 02 — Comunidad",
        "Total 07 — Tributos y tasas",
    ]:
        fila = _fila_detalle_xlsx(hoja, etiqueta)

        assert hoja.cell(fila, 1).alignment.horizontal == "right"

    # Los demás totales y subtotales conservan
    # la alineación horizontal a la izquierda.
    for etiqueta in [
        "Subtotal 07.01 — Impuesto sobre Bienes Inmuebles",
        "Subtotal 07.02 — Tasa de residuos",
        "TOTAL INGRESOS",
        "TOTAL GASTOS",
        "RESULTADO ECONÓMICO",
    ]:
        fila = _fila_detalle_xlsx(hoja, etiqueta)

        assert hoja.cell(fila, 1).alignment.horizontal == "left"

    # Todos los literales e importes de las filas
    # de totales y subtotales se centran verticalmente.
    for etiqueta in [
        "Total 00 — Alquileres",
        "Total 02 — Comunidad",
        "Total 07 — Tributos y tasas",
        "Subtotal 07.01 — Impuesto sobre Bienes Inmuebles",
        "Subtotal 07.02 — Tasa de residuos",
        "TOTAL INGRESOS",
        "TOTAL GASTOS",
        "RESULTADO ECONÓMICO",
    ]:
        fila = _fila_detalle_xlsx(hoja, etiqueta)

        for columna in (1, 3, 4):
            assert (
                hoja.cell(fila, columna).alignment.vertical
                == "center"
            )

        for columna in (3, 4):
            assert (
                hoja.cell(fila, columna).alignment.horizontal
                == "right"
            )

    # Configuración de impresión.
    assert hoja.page_setup.orientation == "portrait"
    assert hoja.page_setup.paperSize == int(hoja.PAPERSIZE_A4)

    assert hoja.sheet_properties.pageSetUpPr.fitToPage
    assert hoja.page_setup.fitToWidth == 1
    assert hoja.page_setup.fitToHeight == 0

    assert hoja.print_options.horizontalCentered

    # Se repite la cabecera de columnas en cada página.
    cabecera = _fila_detalle_xlsx(
        hoja,
        "Fecha",
    )

    assert hoja.print_title_rows == (
        f"${cabecera}:${cabecera}"
    )

    assert f"$A$1:$D${hoja.max_row}" in hoja.print_area


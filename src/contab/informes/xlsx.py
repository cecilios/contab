
"""Exportación Excel de los informes contables."""

import re

from collections.abc import Sequence
from copy import copy
from datetime import date
from decimal import Decimal
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.pagebreak import Break
from openpyxl.worksheet.worksheet import Worksheet

from contab.informes.detalle_ingresos_gastos import (
    DetalleIngresosGastos,
)
from contab.informes.irpf import InformeIRPF




_FORMATO_IMPORTE_IRPF = "#,##0.00;[Red]-#,##0.00"
_FORMATO_PORCENTAJE_IRPF = "0.00%"
_FORMATO_FECHA_IRPF = "DD/MM/YYYY"



def _nombre_hoja_inmueble(referencia: str, usados: set[str]) -> str:
    """Obtiene un nombre de hoja válido y no repetido."""

    nombre = re.sub(r"[\[\]:*?/\\]", "-", referencia).strip()
    nombre = nombre.strip("'") or "Inmueble"
    nombre = nombre[:31]

    candidato = nombre
    numero = 2

    while candidato.casefold() in usados:
        sufijo = f" ({numero})"
        candidato = nombre[:31 - len(sufijo)] + sufijo
        numero += 1

    usados.add(candidato.casefold())
    return candidato


def _texto_excel(valor: str) -> str:
    """Impide interpretar como fórmula un texto de un apunte."""
    return "'" + valor if valor.startswith("=") else valor


def generar_xlsx_ingresos_gastos(
    informes: Sequence[dict],
) -> bytes:
    """Exporta uno o varios informes de ingresos y gastos.

    Cada inmueble ocupa una hoja independiente.
    Los importes contables proceden de los informes
    preparados, expresados en céntimos.
    """

    libro = Workbook()
    usados: set[str] = set()

    formato_importe = '#,##0.00;[Red]-#,##0.00'
    formato_fecha = "DD/MM/YYYY"

    fondo_cabecera = PatternFill(
        "solid", fgColor="DCDCDC"
    )
    fondo_total = PatternFill(
        "solid", fgColor="FFFFFF"   #EDFFED"
    )
    lado_fino = Side(style="thin", color="000000")

    borde_apunte = Border(
        left=lado_fino,
        right=lado_fino,
        top=lado_fino,
        bottom=lado_fino,
    )

    for indice, informe in enumerate(informes):
        hoja = libro.active if indice == 0 else libro.create_sheet()

        hoja.title = _nombre_hoja_inmueble(
            informe["inmueble"].referencia,
            usados,
        )
        hoja.sheet_view.showGridLines = True

        categorias = informe["categorias_gasto"]
        numero_categorias = len(categorias)

        # A: Fecha; B: Concepto; C: Ingresos;
        # D...: Categorías; últimas: IVA y Retención.
        columna_iva = 4 + numero_categorias
        columna_retencion = columna_iva + 1
        ultima_columna = columna_retencion

        hoja.column_dimensions["A"].width = 13
        hoja.column_dimensions["B"].width = 38

        # Todas las columnas de importes:
        # Ingresos, categorías de gastos, IVA y Retención.
        for numero in range(3, ultima_columna + 1):
            letra = get_column_letter(numero)
            hoja.column_dimensions[letra].width = 11

        def escribir_importe(
            fila: int,
            columna: int,
            valor: int | str,
        ) -> None:
            celda = hoja.cell(fila, columna)

            celda.value = (
                round(valor / 100, 2)
                if isinstance(valor, int)
                else valor
            )
            celda.number_format = formato_importe
            celda.alignment = Alignment(horizontal="right")

        def fila_cabecera(
            fila: int,
            etiquetas: list[str],
        ) -> None:
            for columna, etiqueta in enumerate(etiquetas, start=1):
                celda = hoja.cell(
                    fila, columna, _texto_excel(etiqueta)
                )
                celda.fill = fondo_cabecera
                celda.font = Font(bold=True, size=10)
                celda.alignment = Alignment(
                    horizontal="right" if columna >= 3 else "left",
                    vertical="bottom",
                    wrap_text=True,
                )

            hoja.row_dimensions[fila].height = 48

        def fila_total(
            fila: int,
            etiqueta: str,
            importes: dict,
            inicio_detalle: int | None = None,
            filas_origen: list[int] | None = None,
        ) -> None:
            hoja.cell(fila, 2, etiqueta)

            columnas = [
                (3, importes["ingresos"]),
                *[
                    (4 + posicion, importes["gastos"][codigo])
                    for posicion, (codigo, _) in enumerate(categorias)
                ],
                (columna_iva, importes["iva"]),
                (columna_retencion, importes["retencion"]),
            ]

            for columna, valor in columnas:
                letra = get_column_letter(columna)

                if filas_origen is not None:
                    referencias = ",".join(
                        f"{letra}{origen}"
                        for origen in filas_origen
                    )
                    resultado = (
                        f"=SUM({referencias})"
                        if referencias
                        else 0
                    )
                elif inicio_detalle is not None and inicio_detalle < fila:
                    resultado = (
                        f"=SUM({letra}{inicio_detalle}:"
                        f"{letra}{fila - 1})"
                    )
                else:
                    resultado = valor

                escribir_importe(fila, columna, resultado)

            for columna in range(1, ultima_columna + 1):
                celda = hoja.cell(fila, columna)
                celda.fill = fondo_total
                celda.font = Font(bold=True)

        def resumen(
            fila: int,
            etiqueta: str,
            fila_total_detalle: int,
        ) -> int:
            """Escribe cabecera y totales del resumen compacto."""

            encabezados = [
                "Concepto", "Ingresos", "Gastos",
                "IVA", "Retención",
            ]

            for columna, texto in enumerate(encabezados, start=2):
                celda = hoja.cell(fila, columna, texto)
                celda.fill = fondo_cabecera
                celda.font = Font(bold=True)
                celda.alignment = Alignment(
                    horizontal="right" if columna > 2 else "left"
                )

            fila += 1
            hoja.cell(fila, 2, etiqueta)

            escribir_importe(
                fila, 3, f"=C{fila_total_detalle}"
            )

            columnas_gasto = [
                get_column_letter(4 + posicion)
                for posicion in range(numero_categorias)
            ]

            referencias = ",".join(
                f"{letra}{fila_total_detalle}"
                for letra in columnas_gasto
            )
            escribir_importe(
                fila, 4,
                f"=SUM({referencias})" if referencias else 0,
            )

            escribir_importe(
                fila, 5,
                f"={get_column_letter(columna_iva)}"
                f"{fila_total_detalle}",
            )
            escribir_importe(
                fila, 6,
                f"={get_column_letter(columna_retencion)}"
                f"{fila_total_detalle}",
            )

            for columna in range(2, 7):
                celda = hoja.cell(fila, columna)
                celda.fill = fondo_total
                celda.font = Font(bold=True)

            return fila + 1

        hoja.cell(
            1, 1,
            "Ingresos y gastos del año "
            f"{informe['anio']} — "
            f"{_texto_excel(informe['inmueble'].referencia)}"
            f" - {_texto_excel(informe['inmueble'].descripcion)}",
        )
        hoja.cell(1, 1).font = Font(bold=True, size=14)
        hoja.row_dimensions[1].height = 24

        fila = 3
        filas_totales_trimestres = []

        for trimestre in informe["trimestres"]:
            etiquetas = [
                "Fecha",
                f"{trimestre['numero']}T - Concepto",
                "Ingresos",
                *(nombre for _, nombre in categorias),
                "IVA",
                "Retención",
            ]

            fila_cabecera(fila, etiquetas)
            fila += 1
            inicio_detalle = fila

            for apunte in trimestre["filas"]:
                fecha = hoja.cell(
                    fila, 1, apunte["fecha"]
                )
                fecha.number_format = formato_fecha
                fecha.alignment = Alignment(horizontal="left")

                hoja.cell(
                    fila, 2, _texto_excel(apunte["concepto"])
                )

                if apunte["ingresos"]:
                    escribir_importe(fila, 3, apunte["ingresos"])

                for posicion, (codigo, _) in enumerate(categorias):
                    importe = apunte["gastos"][codigo]
                    if importe:
                        escribir_importe(
                            fila, 4 + posicion, importe
                        )

                if apunte["iva"]:
                    escribir_importe(
                        fila, columna_iva, apunte["iva"]
                    )

                if apunte["retencion"]:
                    escribir_importe(
                        fila, columna_retencion,
                        apunte["retencion"],
                    )

                # Bordes en todas las celdas del apunte,
                # incluidas las que no tienen importe.
                for columna in range(1, ultima_columna + 1):
                    hoja.cell(fila, columna).border = borde_apunte

                fila += 1

            fila_total_trimestre = fila

            fila_total(
                fila,
                f"Totales {trimestre['numero']}T",
                trimestre["totales"],
                inicio_detalle=inicio_detalle,
            )

            filas_totales_trimestres.append(fila)
            fila += 2

            fila = resumen(
                fila,
                f"Totales {trimestre['numero']}T",
                fila_total_trimestre,
            )

            fila += 2

        # Totales anuales, separados del cuarto trimestre.
        fila_cabecera(
            fila,
            [
                "Fecha", "Año", "Ingresos",
                *(nombre for _, nombre in categorias),
                "IVA", "Retención",
            ],
        )
        fila += 1

        fila_total_anual = fila

        fila_total(
            fila,
            "Totales del año",
            informe["totales_anuales"],
            filas_origen=filas_totales_trimestres,
        )

        fila += 2
        resumen(fila, "Totales del año", fila_total_anual)

        hoja.sheet_properties.pageSetUpPr.fitToPage = True
        hoja.page_setup.orientation = "landscape"
        hoja.page_setup.paperSize = hoja.PAPERSIZE_A3
        hoja.page_setup.fitToWidth = 1
        hoja.page_setup.fitToHeight = 0

        hoja.print_options.horizontalCentered = True
        hoja.print_area = (
            f"A1:{get_column_letter(ultima_columna)}"
            f"{hoja.max_row}"
        )

        # Aplicar Liberation Sans 11pt a todas las celdas de la hoja
        for fila_celdas in hoja.iter_rows():
            for celda in fila_celdas:
                fuente = copy(celda.font)
                fuente.name = "Liberation Sans"
                fuente.sz = 11
                celda.font = fuente

    # El título de la hoja a 14pt
    hoja["A1"].font = Font(
        name="Liberation Sans",
        size=14,
        bold=True,
    )

    if not informes:
        libro.active.title = "Sin inmuebles"
        libro.active["A1"] = "No hay inmuebles para exportar."

    salida = BytesIO()
    libro.save(salida)
    return salida.getvalue()


def generar_xlsx_resumen_iva(
    filas: list[list[str | int]],
) -> bytes:
    """Genera el XLSX a partir de las filas ya calculadas.

    Los importes están expresados en céntimos.
    Las fórmulas solo realizan operaciones entre celdas.
    """

    libro = Workbook()
    hoja = libro.active
    hoja.title = "Resumen anual IVA"
    hoja.sheet_view.showGridLines = False

    hoja.column_dimensions["A"].width = 30

    for columna in "BCEF":
        hoja.column_dimensions[columna].width = 12
    hoja.column_dimensions["D"].width = 18

    formato_importe = '#,##0.00;[Red]-#,##0.00'

    fondo_cabecera = PatternFill(
        "solid",
        fgColor="DCDCDC",
    )
    fondo_total = PatternFill(
        "solid",
        fgColor="E6FFE6",
    )

    inicio_detalle = None
    totales_grupo = []
    totales_trimestre = []

    for numero_fila, valores in enumerate(filas, start=1):
        concepto = valores[0]

        es_cabecera = (
            " - Locales comerciales" in concepto
            or " - Pisos y otros" in concepto
        )

        es_total_grupo = concepto in (
            "Totales Locales comerciales",
            "Totales Pisos y otros",
        )

        es_total_trimestre = concepto in (
            "Totales 1T",
            "Totales 2T",
            "Totales 3T",
            "Totales 4T",
        )

        es_total_anual = concepto.startswith(
            "Totales del año "
        )

        es_detalle = (
            not es_cabecera
            and not concepto.startswith("Totales ")
            and any(
                isinstance(valor, int)
                for valor in valores[1:]
            )
        )

        for numero_columna, valor in enumerate(valores, start=1):
            celda = hoja.cell(
                row=numero_fila,
                column=numero_columna,
            )
            celda.font = Font(name="Liberation Sans", size=11)

            if isinstance(valor, int):
                celda.value = valor / 100
                celda.number_format = formato_importe
                celda.alignment = Alignment(horizontal="right")
            else:
                # Las referencias de inmuebles son texto,
                # nunca fórmulas aportadas por los datos.
                if valor.startswith("="):
                    valor = "'" + valor

                celda.value = valor

        if es_cabecera:
            inicio_detalle = numero_fila + 1

        if es_detalle:
            # El neto excluye el IVA:
            # ingresos - gastos - retención/Hacienda.
            hoja.cell(
                row=numero_fila,
                column=6,
                value=(
                    f"=B{numero_fila}-C{numero_fila}"
                    f"-D{numero_fila}"
                ),
            )

        if es_total_grupo:
            for numero_columna in range(2, 7):
                letra = get_column_letter(numero_columna)

                if inicio_detalle < numero_fila:
                    formula = (
                        f"=SUM({letra}{inicio_detalle}:"
                        f"{letra}{numero_fila - 1})"
                    )
                    hoja.cell(
                        row=numero_fila,
                        column=numero_columna,
                        value=formula,
                    )

            totales_grupo.append(numero_fila)

        if es_total_trimestre:
            for numero_columna in range(2, 7):
                letra = get_column_letter(numero_columna)
                referencias = ",".join(
                    f"{letra}{fila}"
                    for fila in totales_grupo
                )

                hoja.cell(
                    row=numero_fila,
                    column=numero_columna,
                    value=f"=SUM({referencias})",
                )

            totales_trimestre.append(numero_fila)
            totales_grupo = []
            if concepto == "Totales 2T":
                hoja.row_breaks.append(Break(id=numero_fila))

        if es_total_anual:
            for numero_columna in range(2, 7):
                letra = get_column_letter(numero_columna)
                referencias = ",".join(
                    f"{letra}{fila}"
                    for fila in totales_trimestre
                )

                hoja.cell(
                    row=numero_fila,
                    column=numero_columna,
                    value=f"=SUM({referencias})",
                )

        if es_cabecera or concepto.startswith("Totales "):
            for celda in hoja[numero_fila]:
                celda.font = Font(
                    name="Liberation Sans",
                    size=10,
                    bold=True,
                )
                celda.fill = (
                    fondo_cabecera
                    if es_cabecera
                    else fondo_total
                )

        if es_cabecera:
            for numero_columna in range(2, 7):
                hoja.cell(
                    row=numero_fila,
                    column=numero_columna,
                ).alignment = Alignment(horizontal="right")

        if numero_fila == 1:
            hoja.cell(1, 1).font = Font(
                name="Liberation Sans",
                bold=True,
                size=14,
            )

        # Todas las celdas numéricas, incluidas las
        # que contienen fórmulas, usan el mismo formato.
        for numero_columna in range(2, 7):
            celda = hoja.cell(
                numero_fila,
                numero_columna,
            )

            if isinstance(celda.value, (int, float)) or (
                isinstance(celda.value, str)
                and celda.value.startswith("=")
            ):
                celda.number_format = formato_importe
                celda.alignment = Alignment(
                    horizontal="right"
                )

    hoja.merge_cells("A1:F1")
    hoja.merge_cells("B3:F3")

    hoja.freeze_panes = "B5"

    hoja.sheet_properties.pageSetUpPr.fitToPage = True
    hoja.page_setup.orientation = "portrait"
    hoja.page_setup.fitToWidth = 1
    hoja.page_setup.fitToHeight = 0
    hoja.print_options.horizontalCentered = True

    salida = BytesIO()
    libro.save(salida)

    return salida.getvalue()


def generar_xlsx_detalle_ingresos_gastos(
    informes: Sequence[DetalleIngresosGastos],
    tipo_cambio: Decimal | None = None,
) -> bytes:
    """Exporta el detalle de ingresos y gastos de uno o varios inmuebles.

    Cada inmueble ocupa una hoja independiente. Los importes de
    detalle proceden del informe preparado y los totales se expresan
    mediante fórmulas Excel.

    Si se proporciona un tipo de cambio, cada importe CHF se obtiene
    convirtiendo su correspondiente importe EUR, incluidos los
    subtotales y los totales.
    """

    libro = Workbook()
    usados: set[str] = set()

    mostrar_chf = tipo_cambio is not None
    ultima_columna = 4 if mostrar_chf else 3
    ultima_letra = get_column_letter(ultima_columna)

    formato_importe = "#,##0.00;[Red]-#,##0.00"
    formato_fecha = "DD/MM/YYYY"

    fuente_normal = Font(
        name="Liberation Sans",
        size=11,
    )

    fuente_negrita = Font(
        name="Liberation Sans",
        size=11,
        bold=True,
    )

    fuente_titulo = Font(
        name="Liberation Sans",
        size=14,
        bold=True,
    )

    fuente_aviso = Font(
        name="Liberation Sans",
        size=11,
        italic=True,
    )

    fondo_bloque = PatternFill(
        "solid",
        fgColor="DCDCDC",
    )

    fondo_grupo = PatternFill(
        "solid",
        fgColor="EEEEEE",
    )

    fondo_resultado = PatternFill(
        "solid",
        fgColor="DCDCDC",
    )

    fondo_cambio = PatternFill(
        "solid",
        fgColor="FFF2CC",
    )

    lado_fino = Side(
        style="thin",
        color="999999",
    )

    lado_medio = Side(
        style="medium",
        color="666666",
    )

    for indice, informe in enumerate(informes):
        hoja = (
            libro.active
            if indice == 0
            else libro.create_sheet()
        )

        hoja.title = _nombre_hoja_inmueble(
            informe.inmueble.referencia,
            usados,
        )

        hoja.sheet_view.showGridLines = False

        hoja.column_dimensions["A"].width = 13
        hoja.column_dimensions["B"].width = (
            55 if mostrar_chf else 65
        )
        hoja.column_dimensions["C"].width = 16

        if mostrar_chf:
            hoja.column_dimensions["D"].width = 16

        def escribir_importes(
            fila: int,
            valor: int | str,
        ) -> None:
            """Escribe el importe EUR y, opcionalmente, CHF."""

            celda = hoja.cell(fila, 3)

            celda.value = (
                valor / 100
                if isinstance(valor, int)
                else valor
            )

            celda.number_format = formato_importe
            celda.alignment = Alignment(horizontal="right")
            celda.font = fuente_normal

            if mostrar_chf:
                celda = hoja.cell(fila, 4)

                celda.value = f"=ROUND(C{fila}*$C$3,2)"
                celda.number_format = formato_importe
                celda.alignment = Alignment(horizontal="right")
                celda.font = fuente_normal

        def escribir_cabecera(
            fila: int,
            texto: str,
            fondo: PatternFill | None = None,
            sangria: int = 0,
        ) -> None:
            """Escribe una cabecera que ocupa toda la fila."""

            hoja.merge_cells(
                start_row=fila,
                start_column=1,
                end_row=fila,
                end_column=ultima_columna,
            )

            celda = hoja.cell(fila, 1)
            celda.value = _texto_excel(texto)
            celda.font = fuente_negrita

            celda.alignment = Alignment(
                horizontal="left",
                vertical="center",
                indent=sangria,
            )

            if fondo is not None:
                for columna in range(1, ultima_columna + 1):
                    hoja.cell(fila, columna).fill = fondo

            hoja.row_dimensions[fila].height = 21

        def escribir_linea(
            fila: int,
            linea,
            sangria: int = 0,
        ) -> None:
            """Escribe una línea de detalle del informe."""

            celda_fecha = hoja.cell(
                fila,
                1,
                linea.fecha,
            )

            celda_fecha.number_format = formato_fecha
            celda_fecha.font = fuente_normal

            celda_fecha.alignment = Alignment(
                horizontal="left",
                vertical="top",
            )

            celda_concepto = hoja.cell(
                fila,
                2,
                _texto_excel(linea.concepto),
            )

            celda_concepto.font = fuente_normal

            celda_concepto.alignment = Alignment(
                horizontal="left",
                vertical="top",
                indent=sangria,
                wrap_text=True,
            )

            escribir_importes(
                fila,
                linea.importe,
            )


        def escribir_total(
            fila: int,
            texto: str,
            formula: str,
            sangria: int = 0,
            destacado: bool = False,
            fondo: PatternFill | None = None,
            alineacion: str = "left",
        ) -> None:
            """Escribe un subtotal o total mediante una fórmula."""

            hoja.merge_cells(
                start_row=fila,
                start_column=1,
                end_row=fila,
                end_column=2,
            )

            celda = hoja.cell(fila, 1)
            celda.value = _texto_excel(texto)

            celda.alignment = Alignment(
                horizontal=alineacion,
                vertical="center",
                indent=sangria,
                wrap_text=True,
            )

            escribir_importes(
                fila,
                formula,
            )

            borde = Border(
                top=lado_medio if destacado else lado_fino,
                bottom=lado_medio if destacado else Side(),
            )

            for columna in range(1, ultima_columna + 1):
                celda = hoja.cell(fila, columna)
                celda.font = fuente_negrita
                celda.border = borde

                if columna >= 3:
                    celda.alignment = Alignment(
                        horizontal="right",
                        vertical="center",
                    )

                if fondo is not None:
                    celda.fill = fondo

            hoja.row_dimensions[fila].height = 24

        def formula_suma(
            referencias: Sequence[str],
        ) -> str:
            """Construye una suma de las referencias indicadas."""

            if not referencias:
                return "=0"

            return (
                f"=ROUND(SUM({','.join(referencias)}),2)"
            )

        def escribir_bloque(
            fila: int,
            bloque,
        ) -> tuple[int, int]:
            """Escribe un bloque y devuelve la siguiente fila y su total."""

            escribir_cabecera(
                fila,
                bloque.nombre,
                fondo=fondo_bloque,
            )

            fila += 1
            referencias_grupos = []

            for indice_grupo, grupo in enumerate(
                bloque.grupos
            ):
                if indice_grupo > 0:
                    hoja.row_dimensions[fila].height = 20
                    fila += 1

                escribir_cabecera(
                    fila,
                    f"{grupo.codigo} — {grupo.nombre}",
                    fondo=fondo_grupo,
                )

                fila += 1

                referencias_grupo = []
                inicio_lineas = fila

                # Líneas pertenecientes directamente al grupo.
                for linea in grupo.lineas:
                    escribir_linea(
                        fila,
                        linea,
                    )

                    referencias_grupo.append(
                        f"C{fila}"
                    )

                    fila += 1

                # Si el grupo no tiene subgrupos, se utiliza
                # una referencia al rango completo de detalle.
                if grupo.lineas and not grupo.subgrupos:
                    referencias_grupo = [
                        f"C{inicio_lineas}:C{fila - 1}"
                    ]

                # Subgrupos y sus respectivos subtotales.
                for indice_subgrupo, subgrupo in enumerate(
                    grupo.subgrupos
                ):
                    if indice_subgrupo > 0:
                        hoja.row_dimensions[fila].height = 15
                        fila += 1

                    escribir_cabecera(
                        fila,
                        f"{subgrupo.codigo} — {subgrupo.nombre}",
                        sangria=1,
                    )

                    fila += 1
                    inicio_subgrupo = fila

                    for linea in subgrupo.lineas:
                        escribir_linea(
                            fila,
                            linea,
                            sangria=1,
                        )

                        fila += 1

                    referencias_subgrupo = (
                        [f"C{inicio_subgrupo}:C{fila - 1}"]
                        if subgrupo.lineas
                        else []
                    )

                    escribir_total(
                        fila,
                        f"Subtotal {subgrupo.codigo} — "
                        f"{subgrupo.nombre}",
                        formula_suma(referencias_subgrupo),
                        sangria=1,
                    )

                    # El grupo suma el subtotal, no las
                    # líneas que ya están incluidas en él.
                    referencias_grupo.append(
                        f"C{fila}"
                    )

                    fila += 1

                # Separación entre el último subtotal
                # y el total del grupo.
                if grupo.subgrupos:
                    hoja.row_dimensions[fila].height = 15
                    fila += 1

                escribir_total(
                    fila,
                    f"Total {grupo.codigo} — {grupo.nombre}",
                    formula_suma(referencias_grupo),
                    alineacion="right",
                )

                referencias_grupos.append(
                    f"C{fila}"
                )

                fila += 1

            if not bloque.grupos:
                escribir_cabecera(
                    fila,
                    f"Sin {bloque.nombre.lower()} en este ejercicio.",
                )

                hoja.cell(fila, 1).font = fuente_aviso
                fila += 1

            fila_total = fila

            escribir_total(
                fila_total,
                f"TOTAL {bloque.nombre}",
                formula_suma(referencias_grupos),
                destacado=True,
                fondo=fondo_grupo,
            )

            return fila_total + 1, fila_total

        # Título e identificación del inmueble.

        hoja.merge_cells(
            f"A1:{ultima_letra}1"
        )

        hoja["A1"] = (
            f"Detalle de ingresos y gastos del año {informe.anio}"
        )

        hoja["A1"].font = fuente_titulo

        hoja["A1"].alignment = Alignment(
            horizontal="center",
            vertical="center",
        )

        hoja.row_dimensions[1].height = 26

        hoja.merge_cells(
            f"A2:{ultima_letra}2"
        )

        hoja["A2"] = _texto_excel(
            f"{informe.inmueble.referencia} — "
            f"{informe.inmueble.descripcion}"
        )

        hoja["A2"].font = fuente_negrita

        hoja["A2"].alignment = Alignment(
            horizontal="center",
            vertical="center",
            wrap_text=True,
        )

        hoja.row_dimensions[2].height = 22

        # Tipo de cambio directo e inverso.

        if mostrar_chf:
            hoja["B3"] = "1 EUR = "
            hoja["C3"] = tipo_cambio
            hoja["D3"] = "CHF"

            hoja["B4"] = "1 CHF = "
            hoja["C4"] = "=ROUND(1/$C$3,4)"
            hoja["D4"] = "EUR"

            for fila in (3, 4):
                for columna in range(2, 5):
                    hoja.cell(fila, columna).font = fuente_normal

                hoja.cell(fila, 2).alignment = Alignment(
                    horizontal="right"
                )

                hoja.cell(fila, 3).alignment = Alignment(
                    horizontal="center"
                )

                hoja.cell(fila, 4).alignment = Alignment(
                    horizontal="left"
                )

            hoja["C3"].number_format = "0.0##############"
            hoja["C3"].fill = fondo_cambio
            hoja["C3"].font = fuente_negrita

            hoja["C4"].number_format = "0.0000"

            fila = 6

        else:
            fila = 4

        # Cabecera de columnas.

        fila_cabecera = fila

        etiquetas = [
            "Fecha",
            "Concepto",
            "EUR",
        ]

        if mostrar_chf:
            etiquetas.append("CHF")

        for columna, etiqueta in enumerate(
            etiquetas,
            start=1,
        ):
            celda = hoja.cell(
                fila_cabecera,
                columna,
                etiqueta,
            )

            celda.font = fuente_negrita
            celda.fill = fondo_bloque
            celda.border = Border(bottom=lado_fino)

            celda.alignment = Alignment(
                horizontal="right" if columna >= 3 else "left",
                vertical="center",
            )

        hoja.row_dimensions[fila_cabecera].height = 22

        fila += 1

        # Bloque de ingresos.

        fila, fila_total_ingresos = escribir_bloque(
            fila,
            informe.ingresos,
        )

        # Separación entre ingresos y gastos.

        hoja.row_dimensions[fila].height = 30
        fila += 1

        # Bloque de gastos.

        fila, fila_total_gastos = escribir_bloque(
            fila,
            informe.gastos,
        )

        # Separación antes del resultado económico.

        hoja.row_dimensions[fila].height = 30
        fila += 1

        # Resultado económico.

        escribir_total(
            fila,
            "RESULTADO ECONÓMICO",
            (
                f"=ROUND(C{fila_total_ingresos}"
                f"-C{fila_total_gastos},2)"
            ),
            destacado=True,
            fondo=fondo_resultado,
        )

        # Configuración de impresión.

        hoja.sheet_properties.pageSetUpPr.fitToPage = True

        # el informe deberá ocupar una única página de ancho, pero podrá extenderse
        # verticalmente tantas páginas como sea necesario
        hoja.page_setup.orientation = "portrait"
        hoja.page_setup.paperSize = hoja.PAPERSIZE_A4
        hoja.page_setup.fitToWidth = 1
        hoja.page_setup.fitToHeight = 0

        hoja.print_options.horizontalCentered = True

        # Repetir las cabeceras en cada página impresa
        hoja.print_title_rows = (
            f"{fila_cabecera}:{fila_cabecera}"
        )

        hoja.print_area = (
            f"A1:{ultima_letra}{hoja.max_row}"
        )

    if not informes:
        libro.active.title = "Sin inmuebles"
        libro.active["A1"] = "No hay inmuebles para exportar."
        libro.active["A1"].font = fuente_normal
        libro.active.column_dimensions["A"].width = 40

    salida = BytesIO()
    libro.save(salida)

    return salida.getvalue()


def _importe_irpf_xlsx(
    importe: int | None,
) -> float | None:
    """Convierte céntimos a euros."""

    return importe / 100 if importe is not None else None


def _porcentaje_irpf_xlsx(
    porcentaje: int | None,
) -> float | None:
    """Convierte un porcentaje al formato numérico de Excel."""

    return (
        porcentaje / 10000
        if porcentaje is not None
        else None
    )


def _escribir_celda_irpf_xlsx(
    hoja: Worksheet,
    fila: int,
    columna: int,
    valor: str | int | float | date | None,
    *,
    hasta_columna: int | None = None,
    formato: str | None = None,
    negrita: bool = False,
    fondo: str | None = None,
    tamano: int = 11,
) -> None:
    """Escribe una celda del informe de IRPF."""

    if (
        hasta_columna is not None
        and hasta_columna > columna
    ):
        hoja.merge_cells(
            start_row=fila,
            start_column=columna,
            end_row=fila,
            end_column=hasta_columna,
        )

    celda = hoja.cell(fila, columna)

    celda.value = (
        _texto_excel(valor)
        if isinstance(valor, str)
        else valor
    )

    celda.font = Font(
        name="Liberation Sans",
        size=tamano,
        bold=negrita,
    )

    celda.alignment = Alignment(
        horizontal=(
            "right" if formato else "left"
        ),
        vertical="center",
        wrap_text=True,
    )

    if formato is not None:
        celda.number_format = formato

    if fondo is not None:
        celda.fill = PatternFill(
            "solid",
            fgColor=fondo,
        )


def _escribir_titulo_irpf_xlsx(
    hoja: Worksheet,
    fila: int,
    titulo: str,
    ultima_columna: int,
) -> None:
    """Escribe la cabecera de una sección."""

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        1,
        titulo,
        hasta_columna=ultima_columna,
        negrita=True,
        fondo="DCDCDC",
    )


def _escribir_dato_irpf_xlsx(
    hoja: Worksheet,
    fila: int,
    etiqueta: str,
    valor: str | int | float | date | None,
    *,
    columna: int = 1,
    ancho_etiqueta: int = 2,
    ancho_valor: int = 1,
    formato: str | None = None,
) -> None:
    """Escribe una etiqueta seguida de su valor."""

    columna_valor = (
        columna + ancho_etiqueta
    )

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        columna,
        etiqueta,
        hasta_columna=columna_valor - 1,
        negrita=True,
    )

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        columna_valor,
        valor,
        hasta_columna=(
            columna_valor + ancho_valor - 1
        ),
        formato=formato,
    )


def _escribir_datos_inmueble_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    fila: int,
    ultima_columna: int,
) -> int:
    """Escribe los datos identificativos y fiscales."""

    inmueble = informe.inmueble
    fiscal = informe.datos_fiscales

    _escribir_titulo_irpf_xlsx(
        hoja,
        fila,
        "Datos del inmueble",
        ultima_columna,
    )

    fila += 1

    direccion = (
        f"{inmueble.direccion}, "
        f"{inmueble.codigo_postal or ''} "
        f"{inmueble.poblacion} "
        f"({inmueble.provincia})"
    )

    _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        "Dirección",
        direccion,
        ancho_valor=5,
    )

    fila += 1

    tipo_derecho = {
        "PLENA_PROPIEDAD": "Plena propiedad",
        "USUFRUCTO": "Usufructo",
    }.get(inmueble.tipo_derecho)

    # Cada elemento contiene los dos datos
    # que se presentan en una misma fila.
    filas_datos = [
        (
            (
                "Referencia catastral",
                inmueble.ref_catastral or None,
                None,
            ),
            (
                "Titularidad",
                _porcentaje_irpf_xlsx(
                    inmueble.porcentaje_titular
                ),
                _FORMATO_PORCENTAJE_IRPF,
            ),
        ),
        (
            (
                "Tipo de derecho",
                tipo_derecho,
                None,
            ),
            (
                "Porcentaje del derecho",
                _porcentaje_irpf_xlsx(
                    inmueble.porcentaje_derecho
                ),
                _FORMATO_PORCENTAJE_IRPF,
            ),
        ),
        (
            (
                "Fecha de adquisición",
                inmueble.fecha_adquisicion,
                _FORMATO_FECHA_IRPF,
            ),
            (
                "Tipo de adquisición",
                (
                    inmueble.tipo_adquisicion.capitalize()
                    if inmueble.tipo_adquisicion
                    else None
                ),
                None,
            ),
        ),
    ]

    if inmueble.fecha_transmision is not None:
        filas_datos.append(
            (
                (
                    "Fecha de transmisión",
                    inmueble.fecha_transmision,
                    _FORMATO_FECHA_IRPF,
                ),
                None,
            )
        )

    filas_datos.extend([
        (
            (
                "Importe de adquisición",
                _importe_irpf_xlsx(
                    inmueble.importe_adquisicion
                ),
                _FORMATO_IMPORTE_IRPF,
            ),
            (
                "Gastos de adquisición",
                _importe_irpf_xlsx(
                    inmueble.gastos_adquisicion
                ),
                _FORMATO_IMPORTE_IRPF,
            ),
        ),
        (
            (
                "Valor catastral",
                _importe_irpf_xlsx(
                    fiscal.valor_catastral
                    if fiscal else None
                ),
                _FORMATO_IMPORTE_IRPF,
            ),
            (
                "Última revisión catastral",
                (
                    fiscal.anio_revision_catastral
                    if fiscal else None
                ),
                "0",
            ),
        ),
        (
            (
                "Valor del suelo",
                _importe_irpf_xlsx(
                    fiscal.valor_suelo
                    if fiscal else None
                ),
                _FORMATO_IMPORTE_IRPF,
            ),
            (
                "Valor de construcción",
                _importe_irpf_xlsx(
                    fiscal.valor_construccion
                    if fiscal else None
                ),
                _FORMATO_IMPORTE_IRPF,
            ),
        ),
    ])

    for izquierda, derecha in filas_datos:

        etiqueta, valor, formato = izquierda

        _escribir_dato_irpf_xlsx(
            hoja,
            fila,
            etiqueta,
            valor,
            formato=formato,
        )

        if derecha is not None:

            etiqueta, valor, formato = derecha

            _escribir_dato_irpf_xlsx(
                hoja,
                fila,
                etiqueta,
                valor,
                columna=4,
                ancho_etiqueta=3,
                formato=formato,
            )

        fila += 1

    _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        "Amortización registrada en ejercicios anteriores",
        _importe_irpf_xlsx(
            informe.amortizacion_anterior_registrada
        ),
        ancho_etiqueta=4,
        ancho_valor=3,
        formato=_FORMATO_IMPORTE_IRPF,
    )

    return fila + 1


def _escribir_unidades_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    fila: int,
    ultima_columna: int,
) -> int:
    """Escribe los locales del inmueble subdividido."""

    if informe.inmueble.tipo != "T":
        return fila

    _escribir_titulo_irpf_xlsx(
        hoja,
        fila,
        "Unidades del inmueble",
        ultima_columna,
    )

    fila += 1

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        1,
        "Referencia",
        hasta_columna=2,
        negrita=True,
    )

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        3,
        "Descripción",
        hasta_columna=6,
        negrita=True,
    )

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        7,
        "Participación",
        negrita=True,
    )

    fila += 1

    for unidad in sorted(
        informe.inmueble.locales,
        key=lambda unidad: unidad.referencia,
    ):
        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            unidad.referencia,
            hasta_columna=2,
        )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            3,
            unidad.descripcion,
            hasta_columna=6,
        )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            7,
            _porcentaje_irpf_xlsx(
                unidad.participacion
            ),
            formato=_FORMATO_PORCENTAJE_IRPF,
        )

        fila += 1

    return fila


def generar_xlsx_irpf(
    informe: InformeIRPF,
) -> bytes:
    """Exporta el informe anual de IRPF en una única hoja."""

    libro = Workbook()
    hoja = libro.active

    hoja.title = _nombre_hoja_inmueble(
        informe.inmueble.referencia,
        set(),
    )

    hoja.sheet_view.showGridLines = False

    hoja.sheet_format.defaultRowHeight = 17

    # Cuadrícula común para las distintas secciones.
    # Se amplía si existen muchos contratos.
    ultima_columna = max(
        7,
        4 + len(informe.resumen.contratos),
    )

    anchuras = {
        "A": 13,
        "B": 22,
        "C": 36,
        "D": 14,
        "E": 14,
        "F": 14,
        "G": 16,
    }

    for columna, anchura in anchuras.items():
        hoja.column_dimensions[columna].width = anchura

    for columna in range(
        8,
        ultima_columna + 1,
    ):
        letra = get_column_letter(columna)

        hoja.column_dimensions[letra].width = 16

    # Cabecera del informe.
    _escribir_celda_irpf_xlsx(
        hoja,
        1,
        1,
        f"IRPF. Informe anual — Ejercicio {informe.anio}",
        hasta_columna=ultima_columna,
        negrita=True,
        tamano=14,
    )

    hoja.row_dimensions[1].height = 23

    _escribir_celda_irpf_xlsx(
        hoja,
        2,
        1,
        (
            f"{informe.inmueble.referencia}"
            f" — {informe.inmueble.descripcion}"
        ),
        hasta_columna=ultima_columna,
        negrita=True,
    )

    fila = 4

    # Datos identificativos y fiscales.
    fila = _escribir_datos_inmueble_irpf_xlsx(
        hoja,
        informe,
        fila,
        ultima_columna,
    )

    # Locales pertenecientes al inmueble subdividido.
    fila = _escribir_unidades_irpf_xlsx(
        hoja,
        informe,
        fila + 1,
        ultima_columna,
    )

    # Configuración de impresión.
    hoja.sheet_properties.pageSetUpPr.fitToPage = True

    hoja.page_setup.orientation = "landscape"
    hoja.page_setup.paperSize = hoja.PAPERSIZE_A4

    hoja.page_setup.fitToWidth = 1
    hoja.page_setup.fitToHeight = 0

    hoja.print_options.horizontalCentered = True

    ultima_letra = get_column_letter(
        ultima_columna
    )

    hoja.print_area = (
        f"A1:{ultima_letra}{hoja.max_row}"
    )

    salida = BytesIO()

    libro.save(salida)

    return salida.getvalue()



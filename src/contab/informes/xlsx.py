
"""Exportación Excel de los informes contables."""

import re

from collections.abc import Sequence
from copy import copy
from datetime import date
from decimal import Decimal
from io import BytesIO
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import (
    absolute_coordinate,
    get_column_letter,
)
from openpyxl.worksheet.pagebreak import Break
from openpyxl.worksheet.worksheet import Worksheet
from textwrap import wrap

from contab.informes.detalle_ingresos_gastos import (
    DetalleIngresosGastos,
)
from contab.informes.gastos_irpf import (
    GastoComplementarioIRPF,
)
from contab.informes.irpf import (
    DesgloseProveedoresIRPF,
    DetallePeriodoIRPF,
    InformeIRPF,
    IngresoComplementarioIRPF,
)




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
                f"{trimestre['numero']}T {informe['anio']} - Concepto",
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
                f"Totales {trimestre['numero']}T {informe['anio']}",
                trimestre["totales"],
                inicio_detalle=inicio_detalle,
            )

            filas_totales_trimestres.append(fila)
            fila += 2

            fila = resumen(
                fila,
                f"Totales {trimestre['numero']}T {informe['anio']}",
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
            f"Totales del año {informe['anio']}",
            informe["totales_anuales"],
            filas_origen=filas_totales_trimestres,
        )

        fila += 2

        resumen(
            fila,
            f"Totales del año {informe['anio']}",
            fila_total_anual,
        )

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
    formula: bool = False,
    alineacion: str | None = None,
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
        if isinstance(valor, str) and not formula
        else valor
    )

    celda.font = Font(
        name="Liberation Sans",
        size=tamano,
        bold=negrita,
    )

    celda.alignment = Alignment(
        horizontal=(
            alineacion
            or ("right" if formato else "left")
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
    formula: bool = False,
    alineacion_valor: str = "right",
) -> str:
    """Escribe una etiqueta y devuelve la referencia del valor."""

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
        formula=formula,
        alineacion=alineacion_valor,
    )

    return hoja.cell(
        fila,
        columna_valor,
    ).coordinate


def _escribir_datos_inmueble_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    fila: int,
    ultima_columna: int,
) -> tuple[int, dict[str, str]]:
    """Escribe los datos identificativos y fiscales."""

    inmueble = informe.inmueble
    fiscal = informe.datos_fiscales
    referencias: dict[str, str] = {}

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
        alineacion_valor="left",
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

        referencias[etiqueta] = (
            _escribir_dato_irpf_xlsx(
                hoja,
                fila,
                etiqueta,
                valor,
                formato=formato,
                alineacion_valor="left",
            )
        )

        if derecha is not None:

            etiqueta, valor, formato = derecha

            referencias[etiqueta] = (
                _escribir_dato_irpf_xlsx(
                    hoja,
                    fila,
                    etiqueta,
                    valor,
                    columna=4,
                    ancho_etiqueta=3,
                    formato=formato,
                    alineacion_valor="left",
                )
            )

        fila += 1

    etiqueta = (
        "Amortización registrada en ejercicios anteriores"
    )

    referencias[etiqueta] = (
        _escribir_dato_irpf_xlsx(
            hoja,
            fila,
            etiqueta,
            _importe_irpf_xlsx(
                informe.amortizacion_anterior_registrada
            ),
            ancho_etiqueta=4,
            ancho_valor=3,
            formato=_FORMATO_IMPORTE_IRPF,
            alineacion_valor="left",
        )
    )

    return fila + 1, referencias


def _escribir_unidades_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    fila: int,
    ultima_columna: int,
) -> tuple[int, dict[str, str]]:
    """Escribe los locales y conserva las referencias
    de sus porcentajes de participación.
    """

    referencias: dict[str, str] = {}

    if informe.inmueble.tipo != "T":
        return fila, referencias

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
        alineacion="right",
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

        referencias[unidad.referencia] = (
            hoja.cell(fila, 7).coordinate
        )

        fila += 1

    return fila, referencias


def _escribir_formula_importe_irpf_xlsx(
    hoja: Worksheet,
    fila: int,
    columna: int,
    formula: str,
) -> None:
    """Escribe una fórmula con formato monetario."""

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        columna,
        formula,
        formato=_FORMATO_IMPORTE_IRPF,
        formula=True,
    )


def _escribir_total_contratos_irpf_xlsx(
    hoja: Worksheet,
    fila: int,
    numero_contratos: int,
) -> None:
    """Totaliza una fila sin convertir datos desconocidos en ceros."""

    if not numero_contratos:
        return

    primera = f"D{fila}"

    ultima = (
        f"{get_column_letter(3 + numero_contratos)}"
        f"{fila}"
    )

    rango = f"{primera}:{ultima}"

    formula = (
        f'=IF(COUNT({rango})={numero_contratos},'
        f'ROUND(SUM({rango}),2),"")'
    )

    _escribir_formula_importe_irpf_xlsx(
        hoja,
        fila,
        4 + numero_contratos,
        formula,
    )


def _escribir_fila_contratos_irpf_xlsx(
    hoja: Worksheet,
    fila: int,
    concepto: str,
    valores: Sequence[
        str | int | float | date | None
    ],
    *,
    formato: str | None = None,
    totalizar: bool = False,
) -> None:
    """Escribe un concepto y sus valores por contrato."""

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        1,
        concepto,
        hasta_columna=3,
        negrita=True,
    )

    for columna, valor in enumerate(
        valores,
        start=4,
    ):
        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna,
            valor,
            formato=formato,
            alineacion="right",
        )

    if totalizar:
        _escribir_total_contratos_irpf_xlsx(
            hoja,
            fila,
            len(valores),
        )


def _escribir_amortizacion_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    fila: int,
    ultima_columna: int,
    referencias_datos: dict[str, str],
) -> tuple[int, list[str]]:
    """Escribe la amortización y devuelve sus referencias fiscales."""

    amortizacion = informe.amortizacion
    contratos = informe.resumen.contratos

    titularidad = absolute_coordinate(
        referencias_datos["Titularidad"]
    )

    _escribir_titulo_irpf_xlsx(
        hoja,
        fila,
        "Amortización",
        ultima_columna,
    )

    fila += 1

    if amortizacion.motivo:
        texto = (
            "Pendiente de cálculo — "
            f"{amortizacion.motivo}"
        )

    elif amortizacion.base_amortizable is None:
        texto = "Sin períodos arrendados."

    else:
        texto = (
            "Renta WEB: "
            f"{informe.apartado_amortizacion_renta_web}"
        )

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        1,
        texto,
        hasta_columna=ultima_columna,
    )

    fila += 1

    # Datos justificativos del cálculo.
    if amortizacion.base_amortizable is not None:

        if (
            informe.apartado_amortizacion_renta_web
            == "Amortización del inmueble"
            and informe.inmueble.porcentaje_titular != 10000
        ):
            for etiqueta in (
                "Importe de adquisición",
                "Gastos de adquisición",
            ):
                referencia = referencias_datos[etiqueta]

                _escribir_dato_irpf_xlsx(
                    hoja,
                    fila,
                    f"{etiqueta} (titularidad)",
                    (
                        f'=IF(ISNUMBER({referencia}),'
                        f'ROUND({referencia}'
                        f'*{titularidad},2),"")'
                    ),
                    ancho_etiqueta=3,
                    formato=_FORMATO_IMPORTE_IRPF,
                    formula=True,
                )

                fila += 1

        if amortizacion.porcentaje_construccion is not None:

            _escribir_dato_irpf_xlsx(
                hoja,
                fila,
                "Porcentaje de construcción",
                _porcentaje_irpf_xlsx(
                    amortizacion.porcentaje_construccion
                ),
                ancho_etiqueta=3,
                formato=_FORMATO_PORCENTAJE_IRPF,
            )

            fila += 1

            etiqueta_limite = (
                "Coste de adquisición de la construcción "
                "(límite acumulado)"
            )

        else:
            etiqueta_limite = "Límite acumulado"

        _escribir_dato_irpf_xlsx(
            hoja,
            fila,
            etiqueta_limite,
            _importe_irpf_xlsx(
                amortizacion.limite_acumulado
            ),
            ancho_etiqueta=3,
            formato=_FORMATO_IMPORTE_IRPF,
        )

        fila += 1

        base = _escribir_dato_irpf_xlsx(
            hoja,
            fila,
            "Base amortizable",
            _importe_irpf_xlsx(
                amortizacion.base_amortizable
            ),
            ancho_etiqueta=3,
            formato=_FORMATO_IMPORTE_IRPF,
        )

        fila += 1

        porcentaje = _escribir_dato_irpf_xlsx(
            hoja,
            fila,
            "Porcentaje de amortización",
            _porcentaje_irpf_xlsx(
                amortizacion.porcentaje
            ),
            ancho_etiqueta=3,
            formato=_FORMATO_PORCENTAJE_IRPF,
        )

        fila += 1

        _escribir_dato_irpf_xlsx(
            hoja,
            fila,
            "Amortización anual",
            f"=ROUND({base}*{porcentaje},2)",
            ancho_etiqueta=3,
            formato=_FORMATO_IMPORTE_IRPF,
            formula=True,
        )

        fila += 1

        datos = [
            (
                "Amortización por días arrendados",
                amortizacion.amortizacion_por_dias,
            ),
            (
                "Límite restante según registros",
                amortizacion.limite_pendiente,
            ),
        ]

        if amortizacion.limite_ingresos is not None:
            datos.append(
                (
                    "Límite por ingresos íntegros",
                    amortizacion.limite_ingresos,
                )
            )

        for etiqueta, valor in datos:

            _escribir_dato_irpf_xlsx(
                hoja,
                fila,
                etiqueta,
                _importe_irpf_xlsx(valor),
                ancho_etiqueta=3,
                formato=_FORMATO_IMPORTE_IRPF,
            )

            fila += 1

    # Si hay varios contratos, se identifican
    # los importes de amortización de cada uno.
    if len(contratos) > 1:

        _escribir_fila_contratos_irpf_xlsx(
            hoja,
            fila,
            "Concepto",
            [p.etiqueta for p in contratos] + ["Total"],
        )

        hoja.row_dimensions[fila].height = 32

        fila += 1

    if amortizacion.importes is None:
        importes = [None] * len(contratos)

    elif contratos:
        importes = [
            _importe_irpf_xlsx(importe)
            for importe in amortizacion.importes
        ]

    else:
        importes = [0]

    fila_completa = fila

    _escribir_fila_contratos_irpf_xlsx(
        hoja,
        fila,
        "Amortización total",
        importes,
        formato=_FORMATO_IMPORTE_IRPF,
        totalizar=len(contratos) > 1,
    )

    fila += 1

    fila_ajustada = fila

    _escribir_fila_contratos_irpf_xlsx(
        hoja,
        fila,
        "Amortización ajustada a la titularidad",
        [None] * len(importes),
        formato=_FORMATO_IMPORTE_IRPF,
        totalizar=len(contratos) > 1,
    )

    referencias = []

    for indice in range(len(importes)):

        columna = 4 + indice

        completa = hoja.cell(
            fila_completa,
            columna,
        ).coordinate

        if indice == 0:

            formula = (
                f'=IF(ISNUMBER({completa}),'
                f'ROUND({completa}'
                f'*{titularidad},2),"")'
            )

        else:

            # La titularidad se aplica sobre los
            # importes acumulados para conservar céntimos.
            primera = absolute_coordinate(
                hoja.cell(
                    fila_completa,
                    4,
                ).coordinate
            )

            anterior = hoja.cell(
                fila_completa,
                columna - 1,
            ).coordinate

            rango = f"{primera}:{completa}"

            anteriores = (
                f"{primera}:{anterior}"
            )

            formula = (
                f'=IF(COUNT({rango})={indice + 1},'
                f'ROUND('
                f'ROUND(SUM({rango})*{titularidad},2)'
                f'-ROUND(SUM({anteriores})'
                f'*{titularidad},2),2),"")'
            )

        _escribir_formula_importe_irpf_xlsx(
            hoja,
            fila_ajustada,
            columna,
            formula,
        )

        if contratos:
            referencias.append(
                hoja.cell(
                    fila_ajustada,
                    columna,
                ).coordinate
            )

    fila += 1

    if amortizacion.base_amortizable is not None:

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            (
                "El límite acumulado se comprueba con las "
                "amortizaciones registradas en Contab; "
                "el histórico puede estar incompleto."
            ),
            hasta_columna=ultima_columna,
        )

        fila += 1

    return fila, referencias


def _escribir_resumen_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    fila: int,
    ultima_columna: int,
) -> tuple[int, dict[str, int], dict[str, int]]:
    """Escribe el resumen y conserva las referencias de sus filas."""

    resumen = informe.resumen

    contratos = resumen.contratos

    filas: dict[str, int] = {}
    categorias: dict[str, int] = {}

    _escribir_titulo_irpf_xlsx(
        hoja,
        fila,
        "Resumen IRPF",
        ultima_columna,
    )

    fila += 1

    if not contratos:

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            "No hay contratos en el ejercicio.",
            hasta_columna=ultima_columna,
        )

        return fila + 1, filas, categorias

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        1,
        "Importes correspondientes a la titularidad.",
        hasta_columna=ultima_columna,
    )

    fila += 1

    _escribir_fila_contratos_irpf_xlsx(
        hoja,
        fila,
        "Concepto",
        [p.etiqueta for p in contratos] + ["Total"],
    )

    hoja.row_dimensions[fila].height = 32

    fila += 1

    datos_contratos = [
        (
            "NIF de los inquilinos",
            [", ".join(p.nifs) for p in contratos],
            None,
        ),
        (
            "Inicio del contrato",
            [p.inicio_contrato for p in contratos],
            _FORMATO_FECHA_IRPF,
        ),
        (
            "Fin del contrato",
            [p.fin_contrato for p in contratos],
            _FORMATO_FECHA_IRPF,
        ),
        (
            "Período en el ejercicio",
            [
                f"{p.desde:%d/%m/%Y} – {p.hasta:%d/%m/%Y}"
                for p in contratos
            ],
            None,
        ),
        (
            "Días arrendado",
            [p.dias for p in contratos],
            "0",
        ),
    ]

    if informe.inmueble.tipo == "T":
        datos_contratos.append(
            (
                "Participación",
                [
                    _porcentaje_irpf_xlsx(
                        p.unidad.participacion
                    )
                    for p in contratos
                ],
                _FORMATO_PORCENTAJE_IRPF,
            )
        )

    for concepto, valores, formato in datos_contratos:

        _escribir_fila_contratos_irpf_xlsx(
            hoja,
            fila,
            concepto,
            valores,
            formato=formato,
        )

        if concepto == "Período en el ejercicio":
            hoja.row_dimensions[fila].height = 32

        if (
            concepto == "Días arrendado"
            and informe.inmueble.tipo != "T"
        ):
            ultima = get_column_letter(
                3 + len(contratos)
            )

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                4 + len(contratos),
                f"=SUM(D{fila}:{ultima}{fila})",
                formato="0",
                formula=True,
            )

        fila += 1

    # Estas filas recibirán después sus fórmulas.
    conceptos_calculados = {
        "Total gastos contabilizados",
        "Amortización",
        "Rendimiento neto antes de reducciones",
        "Reducción por arrendamiento de vivienda",
        "Rendimiento neto reducido",
    }

    for dato in resumen.filas:

        concepto = dato.concepto

        if (
            dato.codigo_fiscal is None
            and concepto == "Reducción por arrendamiento de vivienda"
        ):
            etiqueta = (
                "Porcentaje de reducción (* Revisar)"
            )

            filas[etiqueta] = fila

            _escribir_fila_contratos_irpf_xlsx(
                hoja,
                fila,
                etiqueta,
                [
                    _porcentaje_irpf_xlsx(valor)
                    for valor in resumen.porcentajes_reduccion
                ],
                formato=_FORMATO_PORCENTAJE_IRPF,
            )

            fila += 1

        if dato.codigo_fiscal is not None:
            categorias[dato.codigo_fiscal] = fila

        else:
            filas[concepto] = fila

        if (
            dato.codigo_fiscal is None
            and concepto in conceptos_calculados
        ):
            importes = [None] * len(contratos)

        else:
            importes = [
                _importe_irpf_xlsx(importe)
                for importe in dato.importes
            ]

        _escribir_fila_contratos_irpf_xlsx(
            hoja,
            fila,
            concepto,
            importes,
            formato=_FORMATO_IMPORTE_IRPF,
            totalizar=True,
        )

        fila += 1

    return fila, filas, categorias


def _escribir_desalquilados_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    fila: int,
    ultima_columna: int,
    referencias_datos: dict[str, str],
    referencias_unidades: dict[str, str],
) -> tuple[int, str]:
    """Escribe los períodos desalquilados y las fórmulas
    para calcular la renta imputada.
    """

    resumen = informe.resumen
    periodos = resumen.desalquilados
    subdividido = informe.inmueble.tipo == "T"

    _escribir_titulo_irpf_xlsx(
        hoja,
        fila,
        "Desalquilado",
        ultima_columna,
    )

    fila += 1

    if not periodos:

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            "Sin períodos desalquilados.",
            hasta_columna=ultima_columna,
        )

        fila += 1

        referencia_renta = _escribir_dato_irpf_xlsx(
            hoja,
            fila,
            "Renta imputada",
            _importe_irpf_xlsx(
                resumen.renta_imputada
            ),
            ancho_etiqueta=3,
            formato=_FORMATO_IMPORTE_IRPF,
        )

        fila += 1

        if resumen.aviso_renta_imputada:
            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                1,
                f"Al exportar: {resumen.aviso_renta_imputada}",
                hasta_columna=ultima_columna,
            )

            fila += 1

        return fila, referencia_renta

    # Cabecera de los intervalos desalquilados.
    if subdividido:
        encabezados = [
            (1, "Local", 2),
            (3, "Desde", 3),
            (4, "Hasta", 4),
            (5, "Días", 5),
            (6, "Participación", 6),
        ]
    else:
        encabezados = [
            (1, "Desde", 2),
            (3, "Hasta", 3),
            (4, "Días", 4),
        ]

    for columna, etiqueta, hasta_columna in encabezados:

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna,
            etiqueta,
            hasta_columna=hasta_columna,
            negrita=True,
            alineacion=(
                "left" if etiqueta == "Local"
                else "right"
            ),
        )

    fila += 1

    primera_fila = fila

    # Intervalos y días desalquilados.
    for periodo in periodos:

        if subdividido:

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                1,
                periodo.unidad.referencia,
                hasta_columna=2,
            )

            columna_desde = 3
            columna_hasta = 4
            columna_dias = 5

        else:

            columna_desde = 1
            columna_hasta = 3
            columna_dias = 4

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna_desde,
            periodo.desde,
            hasta_columna=(
                columna_desde
                if subdividido else 2
            ),
            formato=_FORMATO_FECHA_IRPF,
        )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna_hasta,
            periodo.hasta,
            formato=_FORMATO_FECHA_IRPF,
        )

        desde = hoja.cell(
            fila, columna_desde
        ).coordinate

        hasta = hoja.cell(
            fila, columna_hasta
        ).coordinate

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna_dias,
            (
                f'=IF(COUNT({desde},{hasta})=2,'
                f'{hasta}-{desde}+1,"")'
            ),
            formato="0",
            formula=True,
        )

        if subdividido:

            participacion = absolute_coordinate(
                referencias_unidades[
                    periodo.unidad.referencia
                ]
            )

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                6,
                (
                    f'=IF(ISNUMBER({participacion}),'
                    f'{participacion},"")'
                ),
                formato=_FORMATO_PORCENTAJE_IRPF,
                formula=True,
            )

        fila += 1

    ultima_fila = fila - 1
    numero_periodos = len(periodos)

    # Total de días reales o equivalentes.
    if subdividido:

        dias = f"E{primera_fila}:E{ultima_fila}"

        participaciones = (
            f"F{primera_fila}:F{ultima_fila}"
        )

        etiqueta = "Días equivalentes desalquilado"

        formula_dias = (
            f'=IF(COUNT({dias},{participaciones})'
            f'={numero_periodos * 2},'
            f'SUMPRODUCT({dias},{participaciones}),"")'
        )

        formato_dias = "0.####"

    else:

        dias = f"D{primera_fila}:D{ultima_fila}"

        etiqueta = "Total días desalquilado"

        formula_dias = (
            f'=IF(COUNT({dias})={numero_periodos},'
            f'SUM({dias}),"")'
        )

        formato_dias = "0"

    referencia_dias = _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        etiqueta,
        formula_dias,
        ancho_etiqueta=3,
        formato=formato_dias,
        formula=True,
    )

    fila += 1

    # El porcentaje fiscal lo determina Contab,
    # pero puede modificarse en la hoja Excel.
    referencia_porcentaje = _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        "Porcentaje de imputación",
        _porcentaje_irpf_xlsx(
            resumen.porcentaje_imputacion
        ),
        ancho_etiqueta=3,
        formato=_FORMATO_PORCENTAJE_IRPF,
    )

    fila += 1

    # Datos necesarios para calcular la renta imputada.
    titularidad = absolute_coordinate(
        referencias_datos["Titularidad"]
    )

    catastral = absolute_coordinate(
        referencias_datos["Valor catastral"]
    )

    dias_anio = (
        date(informe.anio, 12, 31)
        - date(informe.anio, 1, 1)
    ).days + 1

    formula_renta = (
        f'=IF(COUNT({referencia_dias},{titularidad})<2,"",'
        f'IF(OR({referencia_dias}=0,{titularidad}=0),0,'
        f'IF(AND(COUNT({catastral},{referencia_porcentaje})=2,'
        f'{catastral}>0),'
        f'ROUND({catastral}*{referencia_dias}'
        f'*{referencia_porcentaje}'
        f'*{titularidad}/{dias_anio},2),"")))'
    )

    referencia_renta = _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        "Renta imputada",
        formula_renta,
        ancho_etiqueta=3,
        formato=_FORMATO_IMPORTE_IRPF,
        formula=True,
    )

    fila += 1

    if resumen.aviso_renta_imputada:

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            f"Al exportar: {resumen.aviso_renta_imputada}",
            hasta_columna=ultima_columna,
        )

        fila += 1

    return fila, referencia_renta


def _escribir_limite_gastos_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    fila: int,
    ultima_columna: int,
    filas: dict[str, int],
    categorias: dict[str, int],
) -> tuple[int, str | None]:
    """Escribe las fórmulas del límite anual de deducción."""

    if informe.resumen.limite_gastos is None:
        return fila, None

    _escribir_titulo_irpf_xlsx(
        hoja,
        fila,
        "Límite de deducción de gastos de reparación y conservación",
        ultima_columna,
    )

    fila += 1

    columna_total = (
        4 + len(informe.resumen.contratos)
    )

    total_ingresos = hoja.cell(
        filas["Ingresos íntegros"],
        columna_total,
    ).coordinate

    total_reparaciones = hoja.cell(
        categorias["REPARACIONES"],
        columna_total,
    ).coordinate

    ingresos = _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        "Ingresos íntegros",
        f"={total_ingresos}",
        ancho_etiqueta=3,
        formato=_FORMATO_IMPORTE_IRPF,
        formula=True,
    )

    fila += 1

    gastos = _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        "Gastos de reparación y conservación del ejercicio",
        f"={total_reparaciones}",
        ancho_etiqueta=3,
        formato=_FORMATO_IMPORTE_IRPF,
        formula=True,
    )

    fila += 1

    limite = _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        "Límite de deducción",
        f"=MAX(0,{ingresos})",
        ancho_etiqueta=3,
        formato=_FORMATO_IMPORTE_IRPF,
        formula=True,
    )

    fila += 1

    deducibles = _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        "Gastos deducibles en el ejercicio",
        f"=MIN({gastos},{limite})",
        ancho_etiqueta=3,
        formato=_FORMATO_IMPORTE_IRPF,
        formula=True,
    )

    fila += 1

    pendientes = _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        "Gastos pendientes de deducción",
        f"=ROUND({gastos}-{deducibles},2)",
        ancho_etiqueta=3,
        formato=_FORMATO_IMPORTE_IRPF,
        formula=True,
    )

    fila += 1

    _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        "Ejercicios en los que podrán deducirse",
        (
            f'=IF({pendientes}>0,'
            f'"{informe.anio + 1}–{informe.anio + 4}",'
            f'"")'
        ),
        ancho_etiqueta=3,
        formula=True,
    )

    fila += 1

    if len(informe.resumen.contratos) > 1:

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            (
                "Si se supera el límite, el rendimiento neto "
                "por contrato deberá determinarse en Renta WEB."
            ),
            hasta_columna=ultima_columna,
        )

        fila += 1

    return fila, absolute_coordinate(pendientes)


def _completar_formulas_resumen_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    filas: dict[str, int],
    categorias: dict[str, int],
    amortizaciones: list[str],
    pendientes: str | None,
) -> None:
    """Completa las fórmulas fiscales del resumen."""

    contratos = informe.resumen.contratos

    if not contratos:
        return

    numero_contratos = len(contratos)

    fila_gastos = filas[
        "Total gastos contabilizados"
    ]

    fila_amortizacion = filas[
        "Amortización"
    ]

    fila_neto = filas[
        "Rendimiento neto antes de reducciones"
    ]

    fila_reducido = filas[
        "Rendimiento neto reducido"
    ]

    fila_reduccion = filas.get(
        "Reducción por arrendamiento de vivienda"
    )

    fila_porcentaje = filas.get(
        "Porcentaje de reducción (* Revisar)"
    )

    for indice in range(numero_contratos):

        columna = 4 + indice
        letra = get_column_letter(columna)

        # Total de los gastos contabilizados.
        if categorias:

            primera = (
                f"{letra}{min(categorias.values())}"
            )

            ultima = (
                f"{letra}{max(categorias.values())}"
            )

            _escribir_formula_importe_irpf_xlsx(
                hoja,
                fila_gastos,
                columna,
                f"=ROUND(SUM({primera}:{ultima}),2)",
            )

        else:

            _escribir_celda_irpf_xlsx(
                hoja,
                fila_gastos,
                columna,
                0,
                formato=_FORMATO_IMPORTE_IRPF,
            )

        # La amortización del resumen se obtiene
        # de su correspondiente apartado.
        referencia = amortizaciones[indice]

        _escribir_formula_importe_irpf_xlsx(
            hoja,
            fila_amortizacion,
            columna,
            (
                f'=IF(ISNUMBER({referencia}),'
                f'{referencia},"")'
            ),
        )

        ingresos = (
            f"{letra}{filas['Ingresos íntegros']}"
        )

        gastos = f"{letra}{fila_gastos}"

        amortizacion = (
            f"{letra}{fila_amortizacion}"
        )

        operandos = (
            f"{ingresos},{gastos},{amortizacion}"
        )

        expresion = (
            f"{ingresos}-{gastos}-{amortizacion}"
        )

        numero_operandos = 3

        if pendientes is not None and numero_contratos == 1:

            # Se excluye del gasto deducible la parte
            # que excede el límite anual.
            expresion += f"+{pendientes}"

            operandos += f",{pendientes}"

            numero_operandos += 1

        formula_neto = (
            f'=IF(COUNT({operandos})={numero_operandos},'
            f'ROUND({expresion},2),"")'
        )

        if pendientes is not None and numero_contratos > 1:

            # El importe deducible global es conocido,
            # pero no su distribución entre contratos.
            formula_neto = (
                f'=IF({pendientes}>0,"",'
                f'{formula_neto[1:]})'
            )

        _escribir_formula_importe_irpf_xlsx(
            hoja,
            fila_neto,
            columna,
            formula_neto,
        )

        neto = f"{letra}{fila_neto}"

        # Reducción por arrendamiento de vivienda.
        if (
            fila_reduccion is not None
            and fila_porcentaje is not None
        ):
            porcentaje = (
                f"{letra}{fila_porcentaje}"
            )

            reduccion = (
                f"{letra}{fila_reduccion}"
            )

            formula_reduccion = (
                f'=IF(AND(ISNUMBER({porcentaje}),'
                f'{porcentaje}>=0,'
                f'{porcentaje}<=1),'
                f'IF({porcentaje}=0,0,'
                f'IF(ISNUMBER({neto}),'
                f'ROUND(MAX(0,{neto})'
                f'*{porcentaje},2),"")),"")'
            )

            _escribir_formula_importe_irpf_xlsx(
                hoja,
                fila_reduccion,
                columna,
                formula_reduccion,
            )

            formula_reducido = (
                f'=IF(COUNT({neto},{reduccion})=2,'
                f'ROUND({neto}-{reduccion},2),"")'
            )

        else:

            formula_reducido = (
                f'=IF(ISNUMBER({neto}),{neto},"")'
            )

        _escribir_formula_importe_irpf_xlsx(
            hoja,
            fila_reducido,
            columna,
            formula_reducido,
        )


def _escribir_resto_proveedores_irpf_xlsx(
    hoja: Worksheet,
    desglose: DesgloseProveedoresIRPF,
    fila: int,
) -> tuple[int, str]:
    """Escribe el detalle del resto de gastos por proveedores."""

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        1,
        "Detalle del resto de gastos",
        hasta_columna=4,
        negrita=True,
    )

    fila += 1

    encabezados = [
        ("Fecha", "right"),
        ("NIF", "right"),
        ("Proveedor / Concepto", "left"),
        ("Importe (€)", "right"),
    ]

    for columna, (etiqueta, alineacion) in enumerate(
        encabezados,
        start=1,
    ):
        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna,
            etiqueta,
            negrita=True,
            alineacion=alineacion,
        )

    fila += 1

    grupos = [
        (
            "Subtotal proveedores restantes",
            desglose.resto_identificados,
        ),
        (
            "Subtotal gastos sin NIF",
            desglose.sin_nif,
        ),
    ]

    subtotales = []

    for etiqueta, gastos in grupos:

        if not gastos:
            continue

        primera_fila = fila

        for gasto in gastos:

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                1,
                gasto.fecha,
                formato=_FORMATO_FECHA_IRPF,
            )

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                2,
                gasto.nif or "Sin NIF",
                alineacion="right",
            )

            concepto = " — ".join(
                texto
                for texto in (
                    gasto.nombre,
                    gasto.concepto,
                )
                if texto
            )

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                3,
                concepto,
            )

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                4,
                _importe_irpf_xlsx(gasto.importe),
                formato=_FORMATO_IMPORTE_IRPF,
            )

            fila += 1

        # Subtotal de este grupo de gastos.
        referencia = _escribir_dato_irpf_xlsx(
            hoja,
            fila,
            etiqueta,
            (
                f"=ROUND(SUM(D{primera_fila}:"
                f"D{fila - 1}),2)"
            ),
            ancho_etiqueta=3,
            formato=_FORMATO_IMPORTE_IRPF,
            formula=True,
        )

        subtotales.append(referencia)

        fila += 1

    # Total del resto de gastos, sin volver a sumar
    # los apuntes ya incluidos en los subtotales.
    referencias = ",".join(subtotales)

    total_resto = _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        "Total resto gastos",
        f"=ROUND(SUM({referencias}),2)",
        ancho_etiqueta=3,
        formato=_FORMATO_IMPORTE_IRPF,
        formula=True,
    )

    return fila + 1, total_resto


def _escribir_categoria_proveedores_irpf_xlsx(
    hoja: Worksheet,
    desglose: DesgloseProveedoresIRPF,
    fila: int,
    ultima_columna: int,
) -> tuple[int, str]:
    """Escribe el desglose de proveedores de una categoría."""

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        1,
        desglose.categoria,
        hasta_columna=ultima_columna,
        negrita=True,
    )

    fila += 1

    # Cabecera de los datos que se trasladan a Renta WEB.
    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        1,
        "NIF",
        negrita=True,
        alineacion="right",
    )

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        2,
        "Proveedor",
        hasta_columna=3,
        negrita=True,
    )

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        4,
        "Importe (€)",
        negrita=True,
        alineacion="right",
    )

    fila += 1

    primera_fila = fila

    # Proveedores que se identifican individualmente.
    for proveedor in desglose.proveedores:

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            proveedor.nif,
            alineacion="right",
        )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            2,
            proveedor.nombre,
            hasta_columna=3,
        )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            4,
            _importe_irpf_xlsx(proveedor.importe),
            formato=_FORMATO_IMPORTE_IRPF,
        )

        fila += 1

    fila_resto = None

    # Reservar la celda para el importe agrupado.
    # Su fórmula se escribirá después del detalle.
    if (
        desglose.resto_identificados
        or desglose.sin_nif
    ):

        fila_resto = fila

        _escribir_dato_irpf_xlsx(
            hoja,
            fila,
            "Resto gastos",
            None,
            columna=2,
            ancho_etiqueta=2,
            formato=_FORMATO_IMPORTE_IRPF,
        )

        fila += 1

    # Total fiscal de esta categoría y contrato.
    total = _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        "Total",
        (
            f"=ROUND(SUM(D{primera_fila}:"
            f"D{fila - 1}),2)"
        ),
        ancho_etiqueta=3,
        formato=_FORMATO_IMPORTE_IRPF,
        formula=True,
    )

    fila += 1

    if fila_resto is not None:

        fila, total_resto = (
            _escribir_resto_proveedores_irpf_xlsx(
                hoja,
                desglose,
                fila + 1,
            )
        )

        # Vincular el importe agrupado con su detalle.
        _escribir_formula_importe_irpf_xlsx(
            hoja,
            fila_resto,
            4,
            f"={total_resto}",
        )

    return fila, total


def _escribir_desglose_proveedores_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    fila: int,
    ultima_columna: int,
    categorias: dict[str, int],
) -> int:
    """Escribe el Anexo D y vincula sus totales al resumen."""

    if not informe.desglose_proveedores:
        return fila

    _escribir_titulo_irpf_xlsx(
        hoja,
        fila,
        "Desglose de gastos por proveedores (Anexo D)",
        ultima_columna,
    )

    fila += 1

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        1,
        "Importes correspondientes a la titularidad.",
        hasta_columna=ultima_columna,
    )

    fila += 1

    for indice, periodo in enumerate(
        informe.resumen.contratos
    ):

        desgloses = [
            desglose
            for desglose in informe.desglose_proveedores
            if desglose.periodo == periodo
        ]

        if not desgloses:
            continue

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            periodo.etiqueta,
            hasta_columna=ultima_columna,
            negrita=True,
        )

        fila += 1

        for desglose in desgloses:

            fila, total = (
                _escribir_categoria_proveedores_irpf_xlsx(
                    hoja,
                    desglose,
                    fila,
                    ultima_columna,
                )
            )

            # El resumen obtiene el gasto fiscal
            # del Anexo D del contrato correspondiente.
            _escribir_formula_importe_irpf_xlsx(
                hoja,
                categorias[desglose.codigo_fiscal],
                4 + indice,
                f"={total}",
            )

            fila += 1

    return fila


def _altura_texto_irpf_xlsx(
    texto: str,
    anchura: int,
) -> int:
    """Estima la altura necesaria para un texto multilínea."""

    numero_lineas = sum(
        max(1, len(wrap(linea, width=anchura)))
        for linea in texto.splitlines()
    )

    return max(17, numero_lineas * 15 + 2)


def _escribir_repartos_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    fila: int,
    ultima_columna: int,
) -> int:
    """Escribe la tabla justificativa de repartos."""

    _escribir_titulo_irpf_xlsx(
        hoja,
        fila,
        "Repartos",
        ultima_columna,
    )

    fila += 1

    if not informe.repartos:

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            "No hay gastos repartidos.",
            hasta_columna=ultima_columna,
        )

        return fila + 1

    subdividido = informe.inmueble.tipo == "T"

    columna_original = 6 if subdividido else 5
    columna_importe = columna_original + 1

    encabezados = [
        ("Fecha", "right"),
        ("Concepto y período", "left"),
        ("Destino", "left"),
        ("Días", "right"),
    ]

    if subdividido:
        encabezados.append(
            ("Participación", "right")
        )

    encabezados.extend([
        ("Original (€)", "right"),
        ("Importe (€)", "right"),
    ])

    for columna, (etiqueta, alineacion) in enumerate(
        encabezados,
        start=1,
    ):
        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna,
            etiqueta,
            negrita=True,
            alineacion=alineacion,
        )

    fila += 1

    for reparto in informe.repartos:

        primera_fila = fila

        concepto = (
            f"{reparto.concepto}\n"
            f"{reparto.desde:%d/%m/%Y} – "
            f"{reparto.hasta:%d/%m/%Y}"
        )

        # Datos comunes del apunte.
        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            reparto.fecha,
            formato=_FORMATO_FECHA_IRPF,
        )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            2,
            concepto,
        )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna_original,
            _importe_irpf_xlsx(
                reparto.importe_original
            ),
            formato=_FORMATO_IMPORTE_IRPF,
        )

        # Destinos e importes del reparto.
        for imputacion in reparto.imputaciones:

            destino = imputacion.periodo.etiqueta

            if (
                imputacion.desde != reparto.desde
                or imputacion.hasta != reparto.hasta
            ):
                destino += (
                    f"\n{imputacion.desde:%d/%m/%Y} – "
                    f"{imputacion.hasta:%d/%m/%Y}"
                )

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                3,
                destino,
            )

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                4,
                imputacion.dias,
                formato="0",
            )

            if subdividido:

                _escribir_celda_irpf_xlsx(
                    hoja,
                    fila,
                    5,
                    _porcentaje_irpf_xlsx(
                        imputacion.participacion
                    ),
                    formato=_FORMATO_PORCENTAJE_IRPF,
                )

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                columna_importe,
                _importe_irpf_xlsx(
                    imputacion.importe
                ),
                formato=_FORMATO_IMPORTE_IRPF,
            )

            # Reservar altura suficiente para el destino
            # y su intervalo cuando sea necesario.
            hoja.row_dimensions[fila].height = (
                _altura_texto_irpf_xlsx(destino, 33)
            )

            fila += 1

        # Parte del gasto que queda fuera de los períodos
        # contemplados en el informe.
        if (
            reparto.importe_fuera_periodos
            or not reparto.imputaciones
        ):

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                3,
                (
                    "Fuera de los períodos del informe "
                    "(no incluido en el resumen)"
                ),
                hasta_columna=columna_original - 1,
            )

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                columna_importe,
                _importe_irpf_xlsx(
                    reparto.importe_fuera_periodos
                ),
                formato=_FORMATO_IMPORTE_IRPF,
            )

            hoja.row_dimensions[fila].height = 32

            fila += 1

        # Combinar verticalmente las celdas que contienen
        # los datos comunes del apunte.
        ultima_fila = fila - 1

        if ultima_fila > primera_fila:

            for columna in (
                1,
                2,
                columna_original,
            ):
                hoja.merge_cells(
                    start_row=primera_fila,
                    start_column=columna,
                    end_row=ultima_fila,
                    end_column=columna,
                )

        # Asegurar que el conjunto de filas dispone
        # de altura suficiente para el concepto.
        altura_necesaria = (
            _altura_texto_irpf_xlsx(concepto, 20)
        )

        altura_disponible = sum(
            hoja.row_dimensions[numero_fila].height or 17
            for numero_fila in range(
                primera_fila,
                fila,
            )
        )

        if altura_necesaria > altura_disponible:

            dimension = hoja.row_dimensions[primera_fila]

            dimension.height = (
                (dimension.height or 17)
                + altura_necesaria
                - altura_disponible
            )

    return fila


def _escribir_detalle_contrato_irpf_xlsx(
    hoja: Worksheet,
    detalle: DetallePeriodoIRPF,
    fila: int,
    mostrar_iva: bool,
    mostrar_retenciones: bool,
) -> tuple[int, dict[str, str], dict[str, list[str]]]:
    """Escribe los apuntes de un contrato y sus totales."""

    conceptos = [
        ("Ingresos íntegros", "Ingresos (€)"),
        ("Total gastos contabilizados", "Gastos (€)"),
    ]

    if mostrar_iva:
        conceptos.append(
            ("IVA repercutido", "IVA (€)")
        )

    if mostrar_retenciones:
        conceptos.append(
            ("Retenciones", "Retención (€)")
        )

    columnas_importes = {
        concepto: columna
        for columna, (concepto, _) in enumerate(
            conceptos,
            start=4,
        )
    }

    encabezados = [
        "Fecha",
        "Categoría",
        "Concepto",
        *[etiqueta for _, etiqueta in conceptos],
    ]

    for columna, etiqueta in enumerate(
        encabezados,
        start=1,
    ):
        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna,
            etiqueta,
            negrita=True,
            alineacion=(
                "left"
                if columna in (2, 3)
                else "right"
            ),
        )

    fila += 1

    primera_fila = fila

    gastos_por_categoria: dict[str, list[str]] = {}

    for linea in detalle.lineas:

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            linea.fecha,
            formato=_FORMATO_FECHA_IRPF,
        )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            2,
            linea.categoria,
        )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            3,
            linea.concepto,
        )

        # Los importes corresponden al inmueble completo,
        # antes de aplicar el porcentaje de titularidad.
        importes = {
            "Ingresos íntegros": (
                linea.importe
                if linea.es_ingreso
                else None
            ),
            "Total gastos contabilizados": (
                linea.importe
                if not linea.es_ingreso
                else None
            ),
            "IVA repercutido": (
                linea.iva_importe
                if linea.es_ingreso and linea.iva_importe
                else None
            ),
            "Retenciones": (
                linea.retencion_importe
                if linea.es_ingreso and linea.retencion_importe
                else None
            ),
        }

        for concepto, columna in columnas_importes.items():

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                columna,
                _importe_irpf_xlsx(
                    importes[concepto]
                ),
                formato=_FORMATO_IMPORTE_IRPF,
            )

        # Conservar las referencias de los gastos
        # mediante su código fiscal, no su descripción.
        if (
            not linea.es_ingreso
            and linea.codigo_fiscal is not None
        ):

            referencia = hoja.cell(
                fila,
                columnas_importes[
                    "Total gastos contabilizados"
                ],
            ).coordinate

            gastos_por_categoria.setdefault(
                linea.codigo_fiscal,
                [],
            ).append(referencia)

        hoja.row_dimensions[fila].height = max(
            _altura_texto_irpf_xlsx(
                linea.categoria,
                20,
            ),
            _altura_texto_irpf_xlsx(
                linea.concepto,
                33,
            ),
        )

        fila += 1

    # Totales contables del contrato.
    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        1,
        "Total",
        hasta_columna=3,
        negrita=True,
    )

    totales: dict[str, str] = {}

    for concepto, columna in columnas_importes.items():

        letra = get_column_letter(columna)

        if detalle.lineas:

            valor = (
                f"=ROUND(SUM({letra}{primera_fila}:"
                f"{letra}{fila - 1}),2)"
            )

            formula = True

        else:

            # La ausencia de apuntes representa
            # un importe conocido de cero euros.
            valor = 0

            formula = False

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna,
            valor,
            formato=_FORMATO_IMPORTE_IRPF,
            negrita=True,
            formula=formula,
        )

        totales[concepto] = hoja.cell(
            fila,
            columna,
        ).coordinate

    return fila + 1, totales, gastos_por_categoria

def _escribir_detalle_periodos_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    fila: int,
    ultima_columna: int,
    referencias_datos: dict[str, str],
    filas: dict[str, int],
    categorias: dict[str, int],
) -> int:
    """Escribe el detalle por períodos y lo vincula al resumen."""

    _escribir_titulo_irpf_xlsx(
        hoja,
        fila,
        "Detalle por períodos",
        ultima_columna,
    )

    fila += 1

    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        1,
        "Importes contables antes de aplicar la titularidad.",
        hasta_columna=ultima_columna,
    )

    fila += 1

    titularidad = absolute_coordinate(
        referencias_datos["Titularidad"]
    )

    # Identificar los gastos que ya se encuentran
    # vinculados al resumen mediante el Anexo D.
    categorias_anexo_d = {
        (
            desglose.periodo.contrato.id,
            desglose.codigo_fiscal,
        )
        for desglose in informe.desglose_proveedores
    }

    columna_contrato = {
        periodo.contrato.id: columna
        for columna, periodo in enumerate(
            informe.resumen.contratos,
            start=4,
        )
    }

    for detalle in informe.detalle:

        periodo = detalle.periodo

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            periodo.etiqueta,
            hasta_columna=ultima_columna,
            negrita=True,
        )

        fila += 1

        # Intervalo efectivo dentro del ejercicio.
        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            (
                f"{periodo.desde:%d/%m/%Y} – "
                f"{periodo.hasta:%d/%m/%Y} · "
                f"{periodo.dias} días"
            ),
            hasta_columna=ultima_columna,
        )

        fila += 1

        if periodo.desalquilado:

            # Los períodos sin alquilar no contienen
            # tablas de ingresos ni de gastos.
            fila += 1
            continue

        # Datos identificativos del contrato.
        datos_contrato = (
            f"NIF: {', '.join(periodo.nifs)}"
            f" · Inicio del contrato: "
            f"{periodo.inicio_contrato:%d/%m/%Y}"
        )

        if periodo.fin_contrato is not None:
            datos_contrato += (
                f" · Fin del contrato: "
                f"{periodo.fin_contrato:%d/%m/%Y}"
            )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            datos_contrato,
            hasta_columna=ultima_columna,
        )

        fila += 1

        # Tabla de apuntes y referencias a sus importes.
        fila, totales, gastos = (
            _escribir_detalle_contrato_irpf_xlsx(
                hoja,
                detalle,
                fila,
                informe.resumen.mostrar_iva,
                informe.resumen.mostrar_retenciones,
            )
        )

        columna = columna_contrato[
            periodo.contrato.id
        ]

        # Vincular los ingresos, IVA y retenciones
        # del resumen con los totales del detalle.
        for concepto in (
            "Ingresos íntegros",
            "IVA repercutido",
            "Retenciones",
        ):

            if concepto not in totales:
                continue

            referencia = totales[concepto]

            _escribir_formula_importe_irpf_xlsx(
                hoja,
                filas[concepto],
                columna,
                (
                    f"=ROUND({referencia}"
                    f"*{titularidad},2)"
                ),
            )

        # Vincular los gastos de cada categoría fiscal
        # que no se obtienen del Anexo D.
        for codigo, referencias in gastos.items():

            if (
                periodo.contrato.id,
                codigo,
            ) in categorias_anexo_d:
                continue

            referencias_gastos = ",".join(
                referencias
            )

            _escribir_formula_importe_irpf_xlsx(
                hoja,
                categorias[codigo],
                columna,
                (
                    f"=ROUND(SUM({referencias_gastos})"
                    f"*{titularidad},2)"
                ),
            )

        fila += 1

    return fila


def _escribir_ingresos_complementarios_irpf_xlsx(
    hoja: Worksheet,
    ingresos: list[IngresoComplementarioIRPF],
    fila: int,
    mostrar_motivo: bool = False,
) -> tuple[int, dict[str, str]]:
    """Escribe una tabla de ingresos complementarios."""

    mostrar_iva = any(
        ingreso.linea.iva_importe
        for ingreso in ingresos
    )

    conceptos = [
        ("Ingresos", "Ingresos (€)"),
    ]

    if mostrar_iva:
        conceptos.append(
            ("IVA", "IVA (€)")
        )

    conceptos.append(
        ("Retenciones", "Retención (€)")
    )

    columnas_importes = {
        concepto: columna
        for columna, (concepto, _) in enumerate(
            conceptos,
            start=4,
        )
    }

    encabezados = [
        "Fecha",
        "Unidad",
        "Concepto / Tercero",
        *[etiqueta for _, etiqueta in conceptos],
    ]

    for columna, etiqueta in enumerate(
        encabezados,
        start=1,
    ):
        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna,
            etiqueta,
            negrita=True,
            alineacion=(
                "left" if columna == 3 else "right"
            ),
        )

    columna_motivo = len(encabezados) + 1

    if mostrar_motivo:

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna_motivo,
            "Motivo",
            hasta_columna=7,
            negrita=True,
        )

    fila += 1

    primera_fila = fila

    for ingreso in ingresos:

        linea = ingreso.linea

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            linea.fecha,
            formato=_FORMATO_FECHA_IRPF,
        )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            2,
            ingreso.unidad.referencia,
            alineacion="right",
        )

        # Incluir el nombre y NIF del tercero
        # en la misma celda que el concepto.
        tercero = ingreso.tercero_nombre

        if ingreso.tercero_nif:
            tercero = (
                f"{tercero} ({ingreso.tercero_nif})"
                if tercero
                else ingreso.tercero_nif
            )

        concepto = linea.concepto

        if tercero:
            concepto += f"\n{tercero}"

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            3,
            concepto,
        )

        importes = {
            "Ingresos": linea.importe,
            "IVA": linea.iva_importe,
            "Retenciones": linea.retencion_importe,
        }

        for nombre, columna in columnas_importes.items():

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                columna,
                _importe_irpf_xlsx(
                    importes[nombre]
                ),
                formato=_FORMATO_IMPORTE_IRPF,
            )

        altura = _altura_texto_irpf_xlsx(
            concepto,
            33,
        )

        if mostrar_motivo:

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                columna_motivo,
                ingreso.motivo,
                hasta_columna=7,
            )

            # Sin IVA hay dos columnas disponibles
            # para mostrar el motivo.
            anchura = (
                14 if mostrar_iva else 28
            )

            altura = max(
                altura,
                _altura_texto_irpf_xlsx(
                    ingreso.motivo or "",
                    anchura,
                ),
            )

        hoja.row_dimensions[fila].height = altura

        fila += 1

    # Totales de los importes contables completos.
    _escribir_celda_irpf_xlsx(
        hoja,
        fila,
        1,
        "Total",
        hasta_columna=3,
        negrita=True,
    )

    totales: dict[str, str] = {}

    for concepto, columna in columnas_importes.items():

        letra = get_column_letter(columna)

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna,
            (
                f"=ROUND(SUM({letra}{primera_fila}:"
                f"{letra}{fila - 1}),2)"
            ),
            formato=_FORMATO_IMPORTE_IRPF,
            negrita=True,
            formula=True,
        )

        totales[concepto] = hoja.cell(
            fila,
            columna,
        ).coordinate

    return fila + 1, totales


def _escribir_gastos_complementarios_irpf_xlsx(
    hoja: Worksheet,
    gastos: list[GastoComplementarioIRPF],
    fila: int,
    subdividido: bool,
) -> int:
    """Escribe los gastos no deducidos directamente."""

    columna_categoria = 3 if subdividido else 2
    columna_concepto = columna_categoria + 1

    columna_importe = 7 if subdividido else 4

    encabezados = [
        (1, "Fecha", 1, "right"),
    ]

    if subdividido:
        encabezados.append(
            (2, "Unidad", 2, "right")
        )

    encabezados.extend([
        (
            columna_categoria,
            "Categoría",
            columna_categoria,
            "left",
        ),
        (
            columna_concepto,
            "Concepto",
            columna_importe - 1,
            "left",
        ),
        (
            columna_importe,
            "Importe (€)",
            columna_importe,
            "right",
        ),
    ])

    for columna, etiqueta, hasta, alineacion in encabezados:

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna,
            etiqueta,
            hasta_columna=hasta,
            negrita=True,
            alineacion=alineacion,
        )

    fila += 1

    primera_fila = fila

    for gasto in gastos:

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            gasto.fecha,
            formato=_FORMATO_FECHA_IRPF,
        )

        if subdividido:

            _escribir_celda_irpf_xlsx(
                hoja,
                fila,
                2,
                gasto.unidad.referencia,
                alineacion="right",
            )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna_categoria,
            gasto.categoria,
        )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna_concepto,
            gasto.concepto,
            hasta_columna=columna_importe - 1,
        )

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            columna_importe,
            _importe_irpf_xlsx(gasto.importe),
            formato=_FORMATO_IMPORTE_IRPF,
        )

        hoja.row_dimensions[fila].height = max(
            _altura_texto_irpf_xlsx(
                gasto.categoria,
                33 if subdividido else 20,
            ),
            _altura_texto_irpf_xlsx(
                gasto.concepto,
                39 if subdividido else 33,
            ),
        )

        fila += 1

    # Total de los gastos complementarios.
    letra = get_column_letter(columna_importe)

    _escribir_dato_irpf_xlsx(
        hoja,
        fila,
        "Total",
        (
            f"=ROUND(SUM({letra}{primera_fila}:"
            f"{letra}{fila - 1}),2)"
        ),
        ancho_etiqueta=columna_importe - 1,
        formato=_FORMATO_IMPORTE_IRPF,
        formula=True,
    )

    return fila + 1


def _escribir_complementarios_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    fila: int,
    ultima_columna: int,
    referencias_datos: dict[str, str],
) -> int:
    """Escribe los apartados complementarios del informe."""

    titularidad = absolute_coordinate(
        referencias_datos["Titularidad"]
    )

    # Ingresos por alquiler sin contrato asignado.
    if informe.ingresos_sin_asignar:

        _escribir_titulo_irpf_xlsx(
            hoja,
            fila,
            "Ingresos por alquiler sin asignar",
            ultima_columna,
        )

        fila += 1

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            (
                "Ingresos no asociados a un contrato. "
                "No incluidos en el resumen IRPF."
            ),
            hasta_columna=ultima_columna,
        )

        fila += 1

        fila, _ = (
            _escribir_ingresos_complementarios_irpf_xlsx(
                hoja,
                informe.ingresos_sin_asignar,
                fila,
                mostrar_motivo=True,
            )
        )

        fila += 1

    # Rentas atribuidas por comunidades de propietarios.
    if informe.rentas_comunidad:

        _escribir_titulo_irpf_xlsx(
            hoja,
            fila,
            "Rentas atribuidas por comunidades",
            ultima_columna,
        )

        fila += 1

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            (
                "Importes contables no incluidos "
                "en los rendimientos por alquiler."
            ),
            hasta_columna=ultima_columna,
        )

        fila += 1

        fila, totales = (
            _escribir_ingresos_complementarios_irpf_xlsx(
                hoja,
                informe.rentas_comunidad,
                fila,
            )
        )

        fila += 1

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            "Importes correspondientes a la titularidad",
            hasta_columna=ultima_columna,
            negrita=True,
        )

        fila += 1

        for etiqueta, concepto in (
            ("Ingresos atribuidos", "Ingresos"),
            ("Retenciones atribuidas", "Retenciones"),
        ):

            referencia = totales[concepto]

            _escribir_dato_irpf_xlsx(
                hoja,
                fila,
                etiqueta,
                (
                    f"=ROUND({referencia}"
                    f"*{titularidad},2)"
                ),
                ancho_etiqueta=3,
                formato=_FORMATO_IMPORTE_IRPF,
                formula=True,
            )

            fila += 1

        fila += 1

    # Gastos amortizables y gastos pendientes de revisión.
    apartados_gastos = [
        (
            "Gastos amortizables",
            (
                "Importes contables completos, "
                "no incluidos como gastos deducibles."
            ),
            informe.gastos_amortizables,
        ),
        (
            "Gastos pendientes de revisión fiscal",
            (
                "Gastos cuyo tratamiento fiscal debe "
                "determinar el usuario. "
                "No incluidos en el resumen IRPF."
            ),
            informe.gastos_pendientes_revision,
        ),
    ]

    for titulo, descripcion, gastos in apartados_gastos:

        if not gastos:
            continue

        _escribir_titulo_irpf_xlsx(
            hoja,
            fila,
            titulo,
            ultima_columna,
        )

        fila += 1

        _escribir_celda_irpf_xlsx(
            hoja,
            fila,
            1,
            descripcion,
            hasta_columna=ultima_columna,
        )

        fila += 1

        fila = _escribir_gastos_complementarios_irpf_xlsx(
            hoja,
            gastos,
            fila,
            subdividido=informe.inmueble.tipo == "T",
        )

        fila += 1

    return fila


def _escribir_totales_control_irpf_xlsx(
    hoja: Worksheet,
    informe: InformeIRPF,
    fila: int,
    ultima_columna: int,
    filas: dict[str, int],
    referencia_renta_imputada: str,
) -> int:
    """Escribe los totales para el contraste con Renta WEB."""

    _escribir_titulo_irpf_xlsx(
        hoja,
        fila,
        "Totales de control IRPF",
        ultima_columna,
    )

    fila += 1

    columna_total = (
        4 + len(informe.resumen.contratos)
    )

    conceptos = [
        (
            "Rendimiento neto reducido del capital inmobiliario",
            "Rendimiento neto reducido",
        ),
        (
            "Retenciones e ingresos a cuenta",
            "Retenciones",
        ),
    ]

    referencias: list[tuple[str, str | None]] = [
        (
            "Renta inmobiliaria imputada",
            referencia_renta_imputada,
        ),
    ]

    # Obtener las referencias de la columna Total
    # de los correspondientes conceptos del resumen.
    for etiqueta, concepto in conceptos:

        fila_resumen = filas.get(concepto)

        referencia = (
            hoja.cell(
                fila_resumen,
                columna_total,
            ).coordinate
            if fila_resumen is not None
            else None
        )

        referencias.append(
            (etiqueta, referencia)
        )

    for etiqueta, referencia in referencias:

        if referencia is None:

            # No existen contratos o retenciones.
            valor = 0

            formula = False

        else:

            # Mantener vacío un resultado desconocido,
            # distinguiéndolo de un cero conocido.
            valor = (
                f'=IF(ISNUMBER({referencia}),'
                f'{referencia},"")'
            )

            formula = True

        _escribir_dato_irpf_xlsx(
            hoja,
            fila,
            etiqueta,
            valor,
            ancho_etiqueta=3,
            formato=_FORMATO_IMPORTE_IRPF,
            formula=formula,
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
    fila, referencias_datos = (
        _escribir_datos_inmueble_irpf_xlsx(
            hoja,
            informe,
            fila,
            ultima_columna,
        )
    )

    # Locales pertenecientes al inmueble subdividido.
    fila, referencias_unidades = (
        _escribir_unidades_irpf_xlsx(
            hoja,
            informe,
            fila + 1,
            ultima_columna,
        )
    )

    # Amortización.
    fila, amortizaciones = (
        _escribir_amortizacion_irpf_xlsx(
            hoja,
            informe,
            fila + 1,
            ultima_columna,
            referencias_datos,
        )
    )

    # Resumen fiscal por contrato.
    fila, filas, categorias = (
        _escribir_resumen_irpf_xlsx(
            hoja,
            informe,
            fila + 1,
            ultima_columna,
        )
    )

    # Períodos desalquilados y renta imputada.
    fila, referencia_renta_imputada = (
        _escribir_desalquilados_irpf_xlsx(
            hoja,
            informe,
            fila + 1,
            ultima_columna,
            referencias_datos,
            referencias_unidades,
        )
    )

    # Límite de deducción.
    fila, pendientes = (
        _escribir_limite_gastos_irpf_xlsx(
            hoja,
            informe,
            fila + 1,
            ultima_columna,
            filas,
            categorias,
        )
    )

    # Completar las fórmulas cuando ya conocemos
    # todas las referencias necesarias.
    _completar_formulas_resumen_irpf_xlsx(
        hoja,
        informe,
        filas,
        categorias,
        amortizaciones,
        pendientes,
    )

    # Desglose de gastos por proveedores (Anexo D).
    fila = _escribir_desglose_proveedores_irpf_xlsx(
        hoja,
        informe,
        fila + 1,
        ultima_columna,
        categorias,
    )

    # Repartos de gastos.
    fila = _escribir_repartos_irpf_xlsx(
        hoja,
        informe,
        fila + 1,
        ultima_columna,
    )

    # Detalle de ingresos y gastos por períodos.
    fila = _escribir_detalle_periodos_irpf_xlsx(
        hoja,
        informe,
        fila + 1,
        ultima_columna,
        referencias_datos,
        filas,
        categorias,
    )

    # Ingresos y gastos complementarios.
    fila = _escribir_complementarios_irpf_xlsx(
        hoja,
        informe,
        fila + 1,
        ultima_columna,
        referencias_datos,
    )

    # Totales generales de control.
    fila = _escribir_totales_control_irpf_xlsx(
        hoja,
        informe,
        fila + 1,
        ultima_columna,
        filas,
        referencia_renta_imputada,
    )

    # Recalcular las fórmulas al abrir el libro.
    libro.calculation.calcMode = "auto"
    libro.calculation.fullCalcOnLoad = True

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



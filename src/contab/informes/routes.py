"""Define las rutas web para informes y exportaciones."""

import re

from datetime import date
from decimal import (
    Decimal,
    InvalidOperation,
    ROUND_HALF_UP,
)
from flask import (
    Blueprint,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from io import BytesIO
from sqlalchemy import select
from werkzeug.datastructures import MultiDict
from werkzeug.utils import secure_filename

from contab.calculos import (
    convertir_importe,
    tipo_cambio_inverso,
)
from contab.config import (
    ConfigError,
    cargar_categorias_contables,
    cargar_clasificacion_fiscal_irpf,
)
from contab.context import (
    get_database_name,
    get_session_factory,
)
from contab.formato import (
    fecha_a_texto,
    importe_a_texto,
    porcentaje_a_texto_entrada,
    texto_a_porcentaje,
    texto_a_tipo_cambio,
)
from contab.informes.detalle_ingresos_gastos import (
    preparar_detalle_ingresos_gastos,
)
from contab.informes.irnr import (
    preparar_rendimientos_irnr,
    preparar_rentas_imputadas_irnr,
    preparar_otras_rentas_irnr,
)
from contab.informes.irpf import (
    preparar_informe_irpf,
)
from contab.informes.services import (
    preparar_ingresos_gastos_anuales,
    preparar_resumen_anual_iva,
)
from contab.informes.xlsx import (
    generar_xlsx_detalle_ingresos_gastos,
    generar_xlsx_ingresos_gastos,
    generar_xlsx_irpf,
    generar_xlsx_resumen_iva,
)
from contab.models import (
    ApunteContable,
    Contrato,
    Inmueble,
)



bp = Blueprint(
    "informes",
    __name__,
    url_prefix="/informes",
    template_folder="templates",
)



def _porcentaje_a_entero(valor: str) -> int:
    """Convierte un porcentaje a centésimas de porcentaje."""
    texto = valor.strip().replace(",", ".")

    try:
        porcentaje = Decimal(texto)
    except InvalidOperation as exc:
        raise ValueError from exc

    return int(
        (porcentaje * 100).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )
    )


def _leer_porcentajes_reduccion_irpf(
    parametros: MultiDict[str, str],
) -> dict[int, int]:
    """Obtiene los porcentajes personalizados del informe."""

    porcentajes = {}

    for nombre, valores in parametros.lists():

        if not nombre.startswith("reduccion_"):
            continue

        contrato_texto = nombre.removeprefix(
            "reduccion_"
        )

        if not re.fullmatch(
            r"[1-9][0-9]*",
            contrato_texto,
        ):
            raise ValueError(
                "Identificador de contrato no válido."
            )

        if len(valores) != 1:
            raise ValueError(
                "Se ha indicado más de un porcentaje "
                "para el mismo contrato."
            )

        valor = valores[0].strip()

        if not re.fullmatch(
            r"[0-9]{1,3}(?:[,.][0-9]{1,2})?",
            valor,
        ):
            raise ValueError(
                "El porcentaje de reducción debe ser "
                "un número entre 0 y 100 con un máximo "
                "de dos decimales."
            )

        porcentajes[int(contrato_texto)] = (
            texto_a_porcentaje(valor)
        )

    return porcentajes




@bp.get("/")
def indice():
    """Muestra los informes y exportaciones disponibles."""
    return render_template(
        "informes/indice.html",
        database_name=get_database_name(),
    )


@bp.get("/iva-resumen-anual")
def resumen_anual_iva():
    """Consulta el resumen anual de IVA en pantalla."""

    anio_texto = request.args.get(
        "anio",
        str(date.today().year),
    ).strip()

    porcentaje_texto = request.args.get(
        "porcentaje_irpf_estimado",
        "24,00",
    ).strip()

    # La primera visita utiliza el criterio predeterminado.
    # En consultas posteriores, una casilla desmarcada
    # no aparece entre los parámetros del formulario.
    descontar_gastos = (
        "descontar_gastos" in request.args
        if request.args
        else True
    )

    try:
        anio = int(anio_texto)
        porcentaje_irpf_estimado = _porcentaje_a_entero(
            porcentaje_texto
        )

        if not 1 <= anio <= 9999:
            raise ValueError

        if not 0 <= porcentaje_irpf_estimado <= 10000:
            raise ValueError

    except ValueError:
        return (
            "Debe indicar un año y un porcentaje "
            "IRPF / IRNR válidos.",
            400,
        )

    session_factory = get_session_factory()

    with session_factory() as session:
        inmuebles = session.scalars(
            select(Inmueble).order_by(
                Inmueble.referencia
            )
        ).all()

        contratos = session.scalars(
            select(Contrato)
        ).all()

        apuntes = session.scalars(
            select(ApunteContable)
            .where(
                ApunteContable.fecha >= date(anio, 1, 1),
                ApunteContable.fecha <= date(anio, 12, 31),
            )
            .order_by(
                ApunteContable.fecha,
                ApunteContable.id,
            )
        ).all()

        filas = preparar_resumen_anual_iva(
            inmuebles=inmuebles,
            contratos=contratos,
            apuntes=apuntes,
            anio=anio,
            porcentaje_irpf_estimado=porcentaje_irpf_estimado,
            descontar_gastos=descontar_gastos,
        )

        if request.args.get("exportar") == "xlsx":
            contenido = generar_xlsx_resumen_iva(filas)

            return send_file(
                BytesIO(contenido),
                as_attachment=True,
                download_name=(
                    f"iva-resumen-anual-{anio}.xlsx"
                ),
                mimetype=(
                    "application/vnd.openxmlformats-officedocument."
                    "spreadsheetml.sheet"
                ),
            )

        return render_template(
            "informes/iva_resumen_anual.html",
            filas=filas,
            anio=anio,
            porcentaje_irpf_estimado=porcentaje_texto,
            importe_a_texto=importe_a_texto,
            database_name=get_database_name(),
            descontar_gastos=descontar_gastos,
        )


@bp.get("/ingresos-gastos-anuales")
def ingresos_gastos_anuales():
    """Consulta o exporta ingresos y gastos anuales."""

    anio_texto = request.args.get(
        "anio",
        str(date.today().year),
    ).strip()

    seleccion = request.args.get(
        "inmueble_id",
        "",
    ).strip()

    exportar = request.args.get("exportar") == "xlsx"

    try:
        anio = int(anio_texto)

        if not 1 <= anio <= 9999:
            raise ValueError

    except ValueError:
        return "Debe indicar un ejercicio válido.", 400

    if seleccion not in {"", "todos"}:
        try:
            inmueble_id = int(seleccion)
        except ValueError:
            return "Debe seleccionar un inmueble válido.", 400
    else:
        inmueble_id = None

    if exportar and not seleccion:
        return "Debe seleccionar un inmueble.", 400

    session_factory = get_session_factory()

    with session_factory() as session:
        inmuebles = session.scalars(
            select(Inmueble).order_by(Inmueble.referencia)
        ).all()

        informes = []

        if seleccion:
            if seleccion == "todos":
                seleccionados = inmuebles
            else:
                inmueble = session.get(Inmueble, inmueble_id)

                if inmueble is None:
                    return (
                        "El inmueble seleccionado no existe.",
                        404,
                    )

                seleccionados = [inmueble]

            if exportar or seleccion != "todos":
                categorias = cargar_categorias_contables()

                # Incluye apuntes propios y los que tengan
                # distribuciones persistidas a los hijos.
                apuntes = session.scalars(
                    select(ApunteContable)
                    .where(
                        ApunteContable.fecha >= date(anio, 1, 1),
                        ApunteContable.fecha <= date(anio, 12, 31),
                    )
                    .order_by(
                        ApunteContable.fecha,
                        ApunteContable.id,
                    )
                ).all()

                informes = [
                    preparar_ingresos_gastos_anuales(
                        inmueble=inmueble,
                        apuntes=apuntes,
                        categorias=categorias,
                        anio=anio,
                    )
                    for inmueble in seleccionados
                ]

        if exportar:
            contenido = generar_xlsx_ingresos_gastos(informes)

            nombre = (
                f"ingresos-gastos-{anio}.xlsx"
                if seleccion == "todos"
                else (
                    "ingresos-gastos-"
                    f"{secure_filename(informes[0]['inmueble'].referencia)}"
                    f"-{anio}.xlsx"
                )
            )

            return send_file(
                BytesIO(contenido),
                as_attachment=True,
                download_name=nombre,
                mimetype=(
                    "application/vnd.openxmlformats-officedocument."
                    "spreadsheetml.sheet"
                ),
            )

        informe = informes[0] if informes else None

        return render_template(
            "informes/ingresos_gastos_anuales.html",
            inmuebles=inmuebles,
            seleccion=seleccion,
            anio=anio,
            informe=informe,
            importe_a_texto=importe_a_texto,
            database_name=get_database_name(),
        )


@bp.get("/detalle-ingresos-gastos")
def detalle_ingresos_gastos():
    """Consulta o exporta el detalle anual de ingresos y gastos."""

    anio_texto = request.args.get(
        "anio",
        str(date.today().year),
    ).strip()

    seleccion = request.args.get(
        "inmueble_id",
        "",
    ).strip()

    exportar = request.args.get("exportar") == "xlsx"

    mostrar_chf = (
        request.args.get("mostrar_chf") == "1"
    )

    tipo_cambio_texto = request.args.get(
        "tipo_cambio",
        "",
    ).strip()

    tipo_cambio = None
    inverso_texto = ""

    try:
        anio = int(anio_texto)

        if not 1 <= anio <= 9999:
            raise ValueError

    except ValueError:
        return "Debe indicar un ejercicio válido.", 400

    inmueble_id = None

    if seleccion not in {"", "todos"}:
        try:
            inmueble_id = int(seleccion)

            if inmueble_id <= 0:
                raise ValueError

        except ValueError:
            return "Debe seleccionar un inmueble válido.", 400

        seleccion = str(inmueble_id)

    if exportar and not seleccion:
        return "Debe seleccionar un inmueble.", 400

    if mostrar_chf:
        try:
            tipo_cambio = texto_a_tipo_cambio(
                tipo_cambio_texto,
            )

        except ValueError as exc:
            return str(exc), 400, {
                "Content-Type": "text/plain; charset=utf-8",
            }

        inverso_texto = format(
            tipo_cambio_inverso(tipo_cambio),
            ".4f",
        ).replace(".", ",")

    session_factory = get_session_factory()

    with session_factory() as session:
        inmuebles = session.scalars(
            select(Inmueble).order_by(
                Inmueble.referencia
            )
        ).all()

        informes = []
        seleccionados = []

        if seleccion == "todos":
            if exportar:
                seleccionados = inmuebles

        elif inmueble_id is not None:
            inmueble = session.get(
                Inmueble,
                inmueble_id,
            )

            if inmueble is None:
                return (
                    "El inmueble seleccionado no existe.",
                    404,
                )

            seleccionados = [inmueble]

        if seleccionados:
            categorias = cargar_categorias_contables()

            # Obtener los apuntes potencialmente aplicables
            # al ejercicio, incluidas las distribuciones.
            apuntes = session.scalars(
                select(ApunteContable)
                .where(
                    ApunteContable.fecha >= date(anio, 1, 1),
                    ApunteContable.fecha <= date(anio, 12, 31),
                )
                .order_by(
                    ApunteContable.fecha,
                    ApunteContable.id,
                )
            ).all()

            try:
                informes = [
                    preparar_detalle_ingresos_gastos(
                        inmueble=inmueble,
                        apuntes=apuntes,
                        categorias=categorias,
                        anio=anio,
                    )
                    for inmueble in seleccionados
                ]

            except ValueError as exc:
                return str(exc), 400, {
                    "Content-Type": "text/plain; charset=utf-8",
                }

        if exportar:
            contenido = generar_xlsx_detalle_ingresos_gastos(
                informes,
                tipo_cambio=tipo_cambio,
            )

            if seleccion == "todos":
                nombre = (
                    f"detalle_ingresos_gastos_{anio}.xlsx"
                )

            else:
                referencia = secure_filename(
                    informes[0].inmueble.referencia
                ) or str(inmueble_id)

                nombre = (
                    f"detalle_ingresos_gastos_{anio}_"
                    f"{referencia}.xlsx"
                )

            return send_file(
                BytesIO(contenido),
                as_attachment=True,
                download_name=nombre,
                mimetype=(
                    "application/vnd.openxmlformats-officedocument."
                    "spreadsheetml.sheet"
                ),
            )

        informe = informes[0] if informes else None

        return render_template(
            "informes/detalle_ingresos_gastos.html",
            inmuebles=inmuebles,
            seleccion=seleccion,
            anio=anio,
            informe=informe,
            mostrar_chf=mostrar_chf,
            tipo_cambio=tipo_cambio,
            tipo_cambio_texto=tipo_cambio_texto,
            inverso_texto=inverso_texto,
            convertir_importe=convertir_importe,
            importe_a_texto=importe_a_texto,
            fecha_a_texto=fecha_a_texto,
            database_name=get_database_name(),
        )


@bp.get("/irnr")
def irnr():
    """Consulta el informe anual del modelo 210."""

    anio_actual = date.today().year

    try:
        anio = int(
            request.args.get("anio", str(anio_actual))
        )
        tipo_gravamen = int(
            request.args.get("tipo_gravamen", "2400")
        )
        tipo_imputacion = int(
            request.args.get("tipo_imputacion", "110")
        )

        if not 2024 <= anio <= anio_actual:
            raise ValueError

        if tipo_gravamen not in (1900, 2400):
            raise ValueError

        if tipo_imputacion not in (110, 200):
            raise ValueError

    except ValueError:
        return "Debe indicar parámetros IRNR válidos.", 400

    session_factory = get_session_factory()

    with session_factory() as session:
        rendimientos = preparar_rendimientos_irnr(
            session,
            anio=anio,
            tipo_gravamen=tipo_gravamen,
        )

        imputadas = preparar_rentas_imputadas_irnr(
            session,
            anio=anio,
            tipo_gravamen=tipo_gravamen,
            tipo_imputacion=tipo_imputacion,
        )

        otras_rentas = preparar_otras_rentas_irnr(
            session,
            anio=anio,
            tipo_gravamen=tipo_gravamen,
        )

        declaraciones = sorted(
            rendimientos + imputadas,
            key=lambda d: (
                d.inmueble.referencia,
                d.tipo_renta == "02",
            ),
        )

        return render_template(
            "informes/irnr.html",
            anio=anio,
            anios=range(anio_actual, 2023, -1),
            ejercicio_en_curso=anio == anio_actual,
            tipo_gravamen=tipo_gravamen,
            tipo_imputacion=tipo_imputacion,
            declaraciones=declaraciones,
            otras_rentas=otras_rentas,
            importe_a_texto=importe_a_texto,
            porcentaje_a_texto_entrada=porcentaje_a_texto_entrada,
            database_name=get_database_name(),
        )


@bp.route("/irpf", methods=["GET", "POST"])
def irpf():
    """Consulta el informe anual y registra la amortización."""

    anio_texto = request.args.get(
        "anio",
        str(date.today().year),
    ).strip()

    seleccion = request.args.get(
        "inmueble_id",
        "",
    ).strip()

    registrar_amortizacion = request.method == "POST"

    exportar = request.args.get("exportar") == "xlsx"

    if exportar and not seleccion:
        return "Debe seleccionar un inmueble.", 400

    if exportar and registrar_amortizacion:
        return "Solicitud de exportación no válida.", 400

    if registrar_amortizacion and (
        request.form.get("accion") != "registrar_amortizacion"
        or not seleccion
        or "anio" not in request.args
    ):
        return "Solicitud de registro no válida.", 400

    try:
        anio = int(anio_texto)

        if not 1 <= anio <= 9999:
            raise ValueError

    except ValueError:
        return "Debe indicar un ejercicio válido.", 400

    inmueble_id = None

    if seleccion:
        try:
            inmueble_id = int(seleccion)

            if inmueble_id <= 0:
                raise ValueError

        except ValueError:
            return "Debe seleccionar un inmueble válido.", 400

    try:
        porcentajes_reduccion = (
            _leer_porcentajes_reduccion_irpf(
                request.args
            )
        )

        if porcentajes_reduccion and inmueble_id is None:
            raise ValueError(
                "Debe seleccionar un inmueble."
            )

    except ValueError as exc:
        return (
            str(exc),
            400,
            {"Content-Type": "text/plain; charset=utf-8"},
        )

    parametros_reduccion = {
        f"reduccion_{contrato_id}":
            porcentaje_a_texto_entrada(valor)
        for contrato_id, valor in
            porcentajes_reduccion.items()
    }

    session_factory = get_session_factory()

    with session_factory() as session:
        inmuebles = session.scalars(
            select(Inmueble)
            .where(Inmueble.inmueble_padre_id.is_(None))
            .order_by(Inmueble.referencia)
        ).all()

        informe = None

        if inmueble_id is not None:
            inmueble = session.get(Inmueble, inmueble_id)

            if inmueble is None:
                return (
                    "El inmueble seleccionado no existe.",
                    404,
                )

            if inmueble.inmueble_padre_id is not None:
                return (
                    "Debe seleccionar el inmueble padre.",
                    400,
                )

            try:
                clasificacion_fiscal = (
                    cargar_clasificacion_fiscal_irpf()
                )

                informe = preparar_informe_irpf(
                    inmueble=inmueble,
                    anio=anio,
                    clasificacion_fiscal=clasificacion_fiscal,
                    porcentajes_reduccion=porcentajes_reduccion,
                )

            except (ConfigError, ValueError) as exc:
                return (
                    str(exc),
                    400,
                    {"Content-Type": "text/plain; charset=utf-8"},
                )

            if registrar_amortizacion:

                fiscal = informe.datos_fiscales
                importe = informe.amortizacion.total

                if fiscal is None:
                    return (
                        "No existen datos fiscales del ejercicio.",
                        400,
                    )

                if importe is None:
                    return (
                        "No se ha podido calcular la amortización.",
                        400,
                    )

                if (
                    request.form.get("amortizacion_esperada")
                    != str(importe)
                ):
                    return (
                        "El importe de la amortización no coincide. "
                        "Consulte nuevamente el informe.",
                        400,
                    )

                fiscal.amortizacion_aplicada = importe

                session.commit()

                return redirect(
                    url_for(
                        "informes.irpf",
                        inmueble_id=inmueble_id,
                        anio=anio,
                        _anchor="amortizacion-irpf",
                        **parametros_reduccion,
                    )
                )

        if exportar:

            contenido = generar_xlsx_irpf(
                informe
            )

            referencia = secure_filename(
                informe.inmueble.referencia
            ) or str(inmueble_id)

            nombre = (
                f"irpf_{anio}_{referencia}.xlsx"
            )

            return send_file(
                BytesIO(contenido),
                as_attachment=True,
                download_name=nombre,
                mimetype=(
                    "application/vnd.openxmlformats-officedocument."
                    "spreadsheetml.sheet"
                ),
            )

        return render_template(
            "informes/irpf.html",
            inmuebles=inmuebles,
            seleccion=(
                str(inmueble_id)
                if inmueble_id is not None
                else ""
            ),
            anio=anio,
            informe=informe,
            parametros_reduccion=parametros_reduccion,
            importe_a_texto=importe_a_texto,
            fecha_a_texto=fecha_a_texto,
            porcentaje_a_texto_entrada=porcentaje_a_texto_entrada,
            database_name=get_database_name(),
        )



"""Define las rutas web para consultar y mantener apuntes contables."""

import hashlib
import hmac
import json

from calendar import monthrange
from dataclasses import replace
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from flask import (
    Blueprint,
    current_app,
    redirect,
    render_template,
    request,
    url_for,
)
from sqlalchemy import func, select
from sqlalchemy.orm import joinedload

from contab.conciliacion.services import (
    ConciliacionError,
)
from contab.config import (
    CategoriaContable,
    cargar_categorias_contables,
    categorias_contables_activas,
)
from contab.contabilidad.services import (
    ContabilidadError,
    buscar_documentos_duplicados,
    crear_apunte_contable,
    eliminar_apunte_contable,
    modificar_apunte_contable,
    preparar_modificacion_apunte_contable,
    preparar_registro_contable,
    proponer_nombre_documento,
    puede_reclasificarse_como_alquiler,
    restricciones_edicion_apunte,
    validar_modificacion_apunte_contable,
)
from contab.context import (
    get_database_name,
    get_session_factory,
)
from contab.formato import (
    fecha_a_texto,
    importe_a_texto,
    periodo_a_texto,
    texto_a_fecha,
)
from contab.models import ApunteContable, Inmueble



CAMPOS_VALIDACION = (
    "inmueble_id",
    "fecha",
    "clasificacion",
    "concepto",
    "periodo_desde",
    "periodo_hasta",
    "dia_hasta_incluido",
    "tratamiento",
    "criterio_reparto",
    "base",
    "iva_importe",
    "retencion_importe",
    "nombre_documento",
    "tercero_nombre",
    "tercero_nif",
    "referencia_documento",
    "crear_movimiento",
    "fecha_prevista_desde",
    "fecha_prevista_hasta",
)

TRATAMIENTOS_APUNTE = {
    "CONTABILIZAR": "Contabilizar",
    "REPERCUTIR": "Trasladar gasto",
    "FACTURAR": "Facturar",
}

NATURALEZAS_APUNTE = {
    "INGRESO": "Ingreso",
    "GASTO": "Gasto",
}

bp = Blueprint(
    "contabilidad",
    __name__,
    url_prefix="/contabilidad",
    template_folder="templates",
)



def _clasificacion_a_texto(
    apunte: ApunteContable,
    categorias,
) -> str:
    """Obtiene el literal humano de la clasificación."""

    try:
        return _proponer_concepto(
            categorias,
            apunte.categoria,
            apunte.subcategoria or "",
        )
    except (KeyError, ValueError):
        if apunte.subcategoria:
            return (
                f"{apunte.categoria}."
                f"{apunte.subcategoria}"
            )

        return apunte.categoria


def _firma_formulario(datos) -> str:
    """Firma los datos que deben permanecer tras la validación."""

    contenido = {
        campo: datos.get(campo, "")
        for campo in CAMPOS_VALIDACION
    }

    texto = json.dumps(
        contenido,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )

    clave = current_app.secret_key

    if not clave:
        raise RuntimeError(
            "La aplicación no tiene configurada una clave secreta."
        )

    return hmac.new(
        clave.encode("utf-8"),
        texto.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def _formulario_sigue_validado(datos) -> bool:
    """Comprueba que no se modificaron los datos validados."""

    firma_recibida = datos.get(
        "firma_validacion",
        "",
    )

    if not firma_recibida:
        return False

    firma_actual = _firma_formulario(datos)

    return hmac.compare_digest(
        firma_recibida,
        firma_actual,
    )


def _validar_nombre_documento(nombre: str) -> str:
    """Valida y normaliza el nombre del documento."""

    nombre = nombre.strip()

    if not nombre:
        raise ValueError(
            "El nombre del documento es obligatorio."
        )

    if "/" in nombre or "\\" in nombre:
        raise ValueError(
            "El nombre del documento no puede contener "
            "barras inclinadas."
        )

    return nombre


def _fechas_previstas(
    desde_texto: str,
    hasta_texto: str,
) -> tuple[date | None, date | None]:
    """Interpreta las fechas opcionales de un movimiento previsto."""

    desde_texto = desde_texto.strip()
    hasta_texto = hasta_texto.strip()

    if not desde_texto and not hasta_texto:
        return None, None

    if not desde_texto:
        raise ValueError(
            "La fecha prevista final requiere una fecha inicial."
        )

    desde = texto_a_fecha(desde_texto)

    if not hasta_texto:
        return desde, None

    hasta = texto_a_fecha(hasta_texto)

    if hasta < desde:
        raise ValueError(
            "La fecha prevista final no puede ser anterior "
            "a la fecha inicial."
        )

    return desde, hasta


def _periodo(
    desde_texto: str,
    hasta_texto: str,
) -> tuple[date | None, date | None, bool | None]:
    """Interpreta un período vacío, anual, mensual o entre dos fechas."""

    desde_texto = desde_texto.strip()
    hasta_texto = hasta_texto.strip()

    if not desde_texto and not hasta_texto:
        return None, None, None

    if not desde_texto:
        raise ValueError(
            "El período no puede tener fecha final sin fecha inicial."
        )

    if not hasta_texto:
        try:
            if len(desde_texto) == 4:
                anio = datetime.strptime(
                    desde_texto,
                    "%Y",
                ).year

                return (
                    date(anio, 1, 1),
                    date(anio, 12, 31),
                    True,
                )

            mes = datetime.strptime(
                desde_texto,
                "%m/%Y",
            ).date()
        except ValueError as exc:
            raise ValueError(
                "Un período anual debe tener el formato aaaa "
                "y uno mensual el formato mm/aaaa. "
                "Para un intervalo deben indicarse ambas fechas."
            ) from exc

        ultimo_dia = monthrange(
            mes.year,
            mes.month,
        )[1]

        return (
            date(mes.year, mes.month, 1),
            date(mes.year, mes.month, ultimo_dia),
            True,
        )

    return (
        texto_a_fecha(desde_texto),
        texto_a_fecha(hasta_texto),
        None,
    )


def _periodo_para_formulario(
    periodo_desde: date | None,
    periodo_hasta: date | None,
) -> tuple[str, str]:
    """Convierte un período al formato del formulario."""

    if periodo_desde is None or periodo_hasta is None:
        return "", ""

    ultimo_dia = monthrange(
        periodo_desde.year,
        periodo_desde.month,
    )[1]

    if (
        periodo_desde.day == 1
        and periodo_hasta
        == date(
            periodo_desde.year,
            periodo_desde.month,
            ultimo_dia,
        )
    ):
        return (
            periodo_a_texto(periodo_desde),
            "",
        )

    return (
        fecha_a_texto(periodo_desde),
        fecha_a_texto(periodo_hasta),
    )


def _periodo_a_texto(apunte: ApunteContable) -> str:
    """Muestra el período de un apunte de forma compacta."""

    desde, hasta = _periodo_para_formulario(
        apunte.periodo_desde,
        apunte.periodo_hasta,
    )

    if not desde:
        return ""

    if not hasta:
        return desde

    return f"{desde} a {hasta}"


def _proponer_concepto(
    categorias,
    categoria_codigo: str,
    subcategoria_codigo: str,
) -> str:
    """Obtiene el literal humano de una clasificación."""

    categoria = categorias[categoria_codigo]

    if not subcategoria_codigo:
        return categoria.nombre

    for subcategoria in categoria.subcategorias:
        if subcategoria.codigo == subcategoria_codigo:
            return subcategoria.nombre

    raise ValueError(
        "La subcategoría contable indicada no es válida."
    )


def _completar_concepto_automatico(
    concepto: str,
    periodo_desde: date | None,
    periodo_hasta: date | None,
) -> str:
    """Añade el período al concepto automático."""

    if periodo_desde is None or periodo_hasta is None:
        return concepto

    ultimo_dia = monthrange(
        periodo_desde.year,
        periodo_desde.month,
    )[1]

    es_mes_completo = (
        periodo_desde.day == 1
        and periodo_hasta
        == date(
            periodo_desde.year,
            periodo_desde.month,
            ultimo_dia,
        )
    )

    if es_mes_completo:
        return (
            f"{concepto} "
            f"{periodo_desde:%m/%Y}"
        )

    return (
        f"{concepto}. "
        f"{periodo_desde:%d/%m/%Y}"
        f" a {periodo_hasta:%d/%m/%Y}"
    )


def _preparar_campos_automaticos(
    *,
    inmueble: Inmueble,
    categorias,
    valores: dict,
    datos_formulario: dict,
) -> None:
    """Propone concepto y nombre sin sobrescribir cambios manuales."""

    concepto = valores["concepto"].strip()
    concepto_anterior = datos_formulario.get(
        "concepto_automatico",
        "",
    ).strip()

    concepto_base = _proponer_concepto(
        categorias,
        valores["categoria"],
        valores["subcategoria"],
    )

    concepto_es_automatico = (
        not concepto
        or concepto == concepto_anterior
    )

    if concepto_es_automatico:
        concepto = _completar_concepto_automatico(
            concepto_base,
            valores["periodo_desde"],
            valores["periodo_hasta"],
        )
        datos_formulario[
            "concepto_automatico"
        ] = concepto
    else:
        datos_formulario[
            "concepto_automatico"
        ] = ""

    valores["concepto"] = concepto
    datos_formulario["concepto"] = concepto

    nombre = valores["nombre_documento"].strip()
    nombre_anterior = datos_formulario.get(
        "nombre_documento_automatico",
        "",
    ).strip()

    if not nombre or nombre == nombre_anterior:
        nombre = proponer_nombre_documento(
            inmueble=inmueble,
            concepto=(
                concepto_base
                if concepto_es_automatico
                else concepto
            ),
            periodo_desde=valores["periodo_desde"],
            periodo_hasta=valores["periodo_hasta"],
        )
        datos_formulario[
            "nombre_documento_automatico"
        ] = nombre
    else:
        datos_formulario[
            "nombre_documento_automatico"
        ] = ""

    nombre = _validar_nombre_documento(nombre)

    valores["nombre_documento"] = nombre
    datos_formulario["nombre_documento"] = nombre


def _importe_a_centimos(texto: str) -> int:
    """Convierte un importe escrito en euros a céntimos."""

    texto = texto.strip().replace(",", ".")

    try:
        importe = Decimal(texto)
    except InvalidOperation as exc:
        raise ValueError(
            "El importe indicado no es válido."
        ) from exc

    return int(
        (importe * 100).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )
    )


def _separar_clasificacion(
    texto: str,
    categorias,
) -> tuple[str, str, str]:
    """Obtiene naturaleza, categoría y subcategoría."""

    partes = texto.strip().upper().split(".", maxsplit=1)
    categoria_codigo = partes[0]

    categoria = categorias.get(categoria_codigo)

    if categoria is None:
        raise ValueError(
            "La clasificación contable indicada no es válida."
        )

    subcategoria = (
        partes[1]
        if len(partes) == 2
        else ""
    )

    return (
        categoria.naturaleza,
        categoria_codigo,
        subcategoria,
    )


def _campos_bloqueados_formulario(
    campos_protegidos: set[str],
) -> set[str]:
    """Identifica los controles que no admiten ninguna modificación."""

    campos_bloqueados = campos_protegidos.intersection({
        "fecha",
        "periodo_desde",
        "periodo_hasta",
        "dia_hasta_incluido",
        "base",
        "iva_importe",
        "retencion_importe",
        "tratamiento",
        "tercero_nombre",
        "tercero_nif",
        "referencia_documento",
    })

    if "inmueble" in campos_protegidos:
        campos_bloqueados.add("inmueble_id")

    if {
        "naturaleza",
        "categoria",
        "subcategoria",
    }.issubset(campos_protegidos):
        campos_bloqueados.add("clasificacion")

    return campos_bloqueados


def _datos_apunte_persistido(
    apunte: ApunteContable,
) -> dict:
    """Convierte los datos persistidos al formato del formulario."""

    clasificacion = apunte.categoria

    if apunte.subcategoria:
        clasificacion += f".{apunte.subcategoria}"

    periodo_desde, periodo_hasta = _periodo_para_formulario(
        apunte.periodo_desde,
        apunte.periodo_hasta,
    )

    return {
        "inmueble_id": str(apunte.inmueble_id),
        "fecha": fecha_a_texto(apunte.fecha),
        "clasificacion": clasificacion,
        "concepto": apunte.concepto,
        "periodo_desde": periodo_desde,
        "periodo_hasta": periodo_hasta,
        "dia_hasta_incluido": (
            ""
            if apunte.dia_hasta_incluido is None
            else "1"
            if apunte.dia_hasta_incluido
            else "0"
        ),
        "tratamiento": apunte.tratamiento,
        "criterio_reparto": apunte.criterio_reparto or "",
        "base": _importe_para_formulario(
            -apunte.base
            if apunte.importe_negativo
            else apunte.base
        ),
        "iva_importe": _importe_para_formulario(
            apunte.iva_importe
        ),
        "retencion_importe": _importe_para_formulario(
            apunte.retencion_importe
        ),
        "importe_a_pagar": _importe_para_formulario(
            -apunte.total
            if apunte.importe_negativo
            else apunte.total
        ),
        "nombre_documento": apunte.nombre_documento,
        "tercero_nombre": apunte.tercero_nombre,
        "tercero_nif": apunte.tercero_nif,
        "referencia_documento": apunte.referencia_documento,
    }


def _categorias_disponibles_formulario(
    categorias: dict[str, CategoriaContable],
    apunte: ApunteContable | None = None,
) -> tuple[CategoriaContable, ...]:
    """Obtiene las clasificaciones activas y la histórica del apunte."""

    resultado = []

    for categoria in categorias.values():
        es_categoria_original = (
            apunte is not None
            and categoria.codigo == apunte.categoria
        )

        if categoria.subcategorias:
            subcategorias = tuple(
                subcategoria
                for subcategoria in categoria.subcategorias
                if (
                    categoria.activa
                    and subcategoria.activa
                )
                or (
                    es_categoria_original
                    and subcategoria.codigo == apunte.subcategoria
                )
            )

            if not subcategorias:
                continue

            resultado.append(
                replace(
                    categoria,
                    subcategorias=subcategorias,
                )
            )

        elif categoria.activa or (
            es_categoria_original
            and apunte.subcategoria is None
        ):
            resultado.append(categoria)

    return tuple(resultado)


def _categorias_para_editar_apunte(
    categorias: tuple[CategoriaContable, ...],
    apunte: ApunteContable,
    campos_protegidos: set[str],
) -> tuple[CategoriaContable, ...]:
    """Limita las clasificaciones según las restricciones del apunte."""

    resultado = []

    for categoria in categorias:
        if (
            "naturaleza" in campos_protegidos
            and categoria.naturaleza != apunte.naturaleza
        ):
            continue

        if (
            "categoria" in campos_protegidos
            and categoria.codigo != apunte.categoria
        ):
            continue

        subcategorias = categoria.subcategorias

        if (
            categoria.codigo == "ING_INGRESOS"
            and not puede_reclasificarse_como_alquiler(apunte)
        ):
            subcategorias = tuple(
                subcategoria
                for subcategoria in subcategorias
                if subcategoria.codigo != "ALQUILERES"
            )

        if "subcategoria" in campos_protegidos:
            subcategorias = tuple(
                subcategoria
                for subcategoria in subcategorias
                if subcategoria.codigo == apunte.subcategoria
            )

        if categoria.subcategorias and not subcategorias:
            continue

        categoria = replace(
            categoria,
            subcategorias=subcategorias,
        )

        resultado.append(categoria)

    return tuple(resultado)


def _mostrar_formulario_apunte(
    *,
    titulo: str,
    datos,
    error: str | None,
    status_code: int = 200,
    permitir_movimiento: bool = False,
    aviso: str | None = None,
    aviso_continuidad: tuple[str, int] | None = None,
    apunte_id: int | None = None,
):
    """Muestra el formulario con sus opciones y restricciones."""

    categorias_configuradas = cargar_categorias_contables()

    categorias = _categorias_disponibles_formulario(
        categorias_configuradas
    )

    session_factory = get_session_factory()

    with session_factory() as session:
        inmuebles = session.scalars(
            select(Inmueble)
            .where(Inmueble.activo.is_(True))
            .order_by(Inmueble.referencia)
        ).all()

        campos_protegidos = set()
        avisos_restricciones = []

        if apunte_id is not None:
            apunte = session.get(
                ApunteContable,
                apunte_id,
            )

            if apunte is not None:
                if not apunte.inmueble.activo:
                    inmuebles.append(apunte.inmueble)
                    inmuebles.sort( key=lambda inmueble: inmueble.referencia )

                (
                    campos_protegidos,
                    avisos_restricciones,
                ) = restricciones_edicion_apunte(
                    session,
                    apunte,
                )

                categorias = _categorias_disponibles_formulario(
                    categorias_configuradas,
                    apunte,
                )

                categorias = _categorias_para_editar_apunte(
                    categorias,
                    apunte,
                    campos_protegidos,
                )

        campos_bloqueados = _campos_bloqueados_formulario(
            campos_protegidos
        )

        if (
            error is not None
            and apunte_id is not None
            and apunte is not None
        ):
            datos_originales = _datos_apunte_persistido(
                apunte
            )

            for campo in campos_bloqueados:
                datos[campo] = datos_originales[campo]

            if {
                "base",
                "iva_importe",
                "retencion_importe",
            }.issubset(campos_bloqueados):
                datos["importe_a_pagar"] = (
                    datos_originales["importe_a_pagar"]
                )

        codigo_categoria = datos.get(
            "clasificacion",
            "",
        ).split(".", 1)[0]

        naturaleza_seleccionada = next(
            (
                categoria.naturaleza
                for categoria in categorias
                if categoria.codigo == codigo_categoria
            ),
            None,
        )

        contenido = render_template(
            "contabilidad/formulario.html",
            titulo=titulo,
            datos=datos,
            categorias=categorias,
            inmuebles=inmuebles,
            error=error,
            database_name=get_database_name(),
            permitir_movimiento=permitir_movimiento,
            aviso=aviso,
            aviso_continuidad=aviso_continuidad,
            campos_bloqueados=campos_bloqueados,
            avisos_restricciones=avisos_restricciones,
            naturaleza_seleccionada=naturaleza_seleccionada,
            apunte_id=apunte_id,
        )

    return contenido, status_code


def _importe_para_formulario(importe: int) -> str:
    """Convierte céntimos con signo al formato del formulario."""

    signo = "-" if importe < 0 else ""
    euros, centimos = divmod(abs(importe), 100)

    return f"{signo}{euros},{centimos:02d}"


def _comprobar_documento_duplicado(
    session,
    *,
    inmueble: Inmueble,
    valores: dict,
    excluir_id: int | None = None,
) -> str | None:
    """Bloquea duplicados locales o avisa de otros inmuebles."""

    duplicados = buscar_documentos_duplicados(
        session,
        tercero_nombre=valores["tercero_nombre"],
        tercero_nif=valores["tercero_nif"],
        referencia_documento=valores[
            "referencia_documento"
        ],
        excluir_id=excluir_id,
    )

    if not duplicados:
        return None

    if any(
        apunte.inmueble_id == inmueble.id
        for apunte in duplicados
    ):
        raise ContabilidadError(
            "Ya existe un apunte de este inmueble con "
            "la misma referencia y el mismo emisor."
        )

    referencias = sorted({
        apunte.inmueble.referencia
        for apunte in duplicados
    })

    return (
        "Ya existe un documento con la misma referencia "
        "y el mismo emisor en otro inmueble: "
        f"{', '.join(referencias)}. "
        "Puede guardarlo si corresponde repartir el "
        "documento entre varios inmuebles."
    )


def _comprobar_continuidad_suministro(
    session,
    *,
    inmueble_id: int,
    categoria: str,
    subcategoria: str | None,
    naturaleza: str,
    periodo_desde: date | None,
    periodo_hasta: date | None,
    dia_hasta_incluido: bool | None,
    excluir_id: int | None = None,
) -> tuple[str, int] | None:
    """Devuelve el aviso de continuidad y el ID del recibo anterior."""

    if (
        naturaleza != "GASTO"
        or categoria != "GAS_SUMINISTROS"
        or subcategoria not in {
            "AGUA",
            "GAS",
            "ELECTRICIDAD",
        }
        or periodo_desde is None
        or periodo_hasta is None
        or dia_hasta_incluido is None
    ):
        return None

    consulta = (
        select(ApunteContable)
        .where(
            ApunteContable.inmueble_id == inmueble_id,
            ApunteContable.naturaleza == naturaleza,
            ApunteContable.categoria == categoria,
            ApunteContable.subcategoria == subcategoria,
            ApunteContable.periodo_desde < periodo_desde,
            ApunteContable.periodo_hasta.is_not(None),
        )
        .order_by(
            ApunteContable.periodo_desde.desc(),
            ApunteContable.id.desc(),
        )
        .limit(1)
    )

    if excluir_id is not None:
        consulta = consulta.where(
            ApunteContable.id != excluir_id
        )

    anterior = session.scalar(consulta)

    if anterior is None:
        return None

    # Último día efectivamente cubierto por el recibo anterior.
    ultimo_dia = anterior.periodo_hasta

    if anterior.dia_hasta_incluido is False:
        ultimo_dia -= timedelta(days=1)

    # Los recibos actuales incluyen siempre el día desde.
    primer_dia_nuevo = periodo_desde

    dia_esperado = ultimo_dia + timedelta(days=1)

    if primer_dia_nuevo == dia_esperado:
        return None

    suministro = subcategoria.lower()

    if primer_dia_nuevo > dia_esperado:
        ultimo_dia_sin_cubrir = (
            primer_dia_nuevo - timedelta(days=1)
        )

        mensaje = (
            f"Posible discontinuidad en los recibos de "
            f"{suministro}. El recibo anterior cubre hasta "
            f"{fecha_a_texto(ultimo_dia)}. "
            f"Falta el período desde "
            f"{fecha_a_texto(dia_esperado)} hasta "
            f"{fecha_a_texto(ultimo_dia_sin_cubrir)}."
        )

    else:
        mensaje = (
            f"Posible solapamiento en los recibos de "
            f"{suministro}. El recibo anterior cubre hasta "
            f"{fecha_a_texto(ultimo_dia)}, pero el nuevo "
            f"comienza el {fecha_a_texto(primer_dia_nuevo)}."
        )

    return mensaje, anterior.id


def _datos_apunte_formulario(
    datos,
    categorias,
) -> tuple[int, dict, dict]:
    """Interpreta y normaliza los datos enviados por el formulario."""

    inmueble_id = int(datos["inmueble_id"])
    fecha = texto_a_fecha(datos["fecha"])

    naturaleza, categoria, subcategoria = _separar_clasificacion(
        datos["clasificacion"],
        categorias,
    )

    periodo_desde, periodo_hasta, inclusion_automatica = _periodo(
        datos.get("periodo_desde", ""),
        datos.get("periodo_hasta", ""),
    )

    valor_inclusion = datos.get("dia_hasta_incluido", "").strip()

    if inclusion_automatica is not None:
        dia_hasta_incluido = inclusion_automatica
    elif periodo_desde is None:
        dia_hasta_incluido = None
    elif valor_inclusion == "1":
        dia_hasta_incluido = True
    elif valor_inclusion == "0":
        dia_hasta_incluido = False
    elif not valor_inclusion:
        dia_hasta_incluido = None
    else:
        raise ValueError(
            "El indicador de inclusión del día final no es válido."
        )

    crear_movimiento = (
        datos.get("crear_movimiento") == "on"
    )

    if crear_movimiento:
        (
            fecha_prevista_desde,
            fecha_prevista_hasta,
        ) = _fechas_previstas(
            datos.get("fecha_prevista_desde", ""),
            datos.get("fecha_prevista_hasta", ""),
        )
    else:
        fecha_prevista_desde = None
        fecha_prevista_hasta = None

    movimiento = {
        "crear": crear_movimiento,
        "fecha_prevista_desde": fecha_prevista_desde,
        "fecha_prevista_hasta": fecha_prevista_hasta,
    }

    base = _importe_a_centimos(datos["base"])
    importe_negativo = base < 0
    base = abs(base)

    tratamiento = datos.get(
        "tratamiento",
        "CONTABILIZAR",
    )

    criterio_reparto = (
        datos.get("criterio_reparto", "").strip()
        or None
    )

    if (
        tratamiento == "REPERCUTIR"
        and criterio_reparto is None
    ):
        raise ValueError(
            "Debe seleccionar un criterio de reparto."
        )

    valores = {
        "categorias": categorias,
        "fecha": fecha,
        "naturaleza": naturaleza,
        "categoria": categoria,
        "subcategoria": subcategoria,
        "concepto": datos["concepto"],
        "base": base,
        "importe_negativo": importe_negativo,
        "iva_importe": _importe_a_centimos(datos["iva_importe"]),
        "retencion_importe": _importe_a_centimos(datos["retencion_importe"]),
        "tercero_nombre": datos["tercero_nombre"],
        "tercero_nif": datos["tercero_nif"],
        "referencia_documento": datos["referencia_documento"],
        "ruta_documento": datos.get("ruta_documento", ""),
        "notas": datos.get("notas", ""),
        "periodo_desde": periodo_desde,
        "periodo_hasta": periodo_hasta,
        "dia_hasta_incluido": dia_hasta_incluido,
        "tratamiento": tratamiento,
        "criterio_reparto": criterio_reparto,
        "nombre_documento": datos.get("nombre_documento", "",),
    }

    return inmueble_id, valores, movimiento


def _render_eliminar_apunte(
    *,
    apunte: ApunteContable,
    error: str | None,
):
    """Muestra la confirmación para eliminar un apunte."""
    return render_template(
        "contabilidad/eliminar.html",
        apunte=apunte,
        error=error,
        database_name=get_database_name(),
    )



@bp.get("/")
def listar_apuntes():
    """Muestra los apuntes ordenados, filtrados y paginados."""

    pagina = request.args.get(
        "pagina",
        default=1,
        type=int,
    )

    pagina = max(pagina, 1)
    por_pagina = 25

    inmueble_id = request.args.get(
        "inmueble_id",
        default=None,
        type=int,
    )
    fecha_desde_texto = request.args.get(
        "fecha_desde",
        "",
    ).strip()

    try:
        fecha_desde = (
            texto_a_fecha(fecha_desde_texto)
            if fecha_desde_texto
            else None
        )
    except ValueError as exc:
        return str(exc), 400

    condiciones = []

    if inmueble_id is not None:
        condiciones.append(
            ApunteContable.inmueble_id
            == inmueble_id
        )

    if fecha_desde is not None:
        condiciones.append(
            ApunteContable.fecha
            >= fecha_desde
        )

    categorias = cargar_categorias_contables()
    session_factory = get_session_factory()

    with session_factory() as session:
        inmuebles = session.scalars(
            select(Inmueble)
            .order_by(Inmueble.referencia)
        ).all()

        consulta_total = select(
            func.count(ApunteContable.id)
        )

        if condiciones:
            consulta_total = consulta_total.where(
                *condiciones
            )

        total = session.scalar(
            consulta_total
        ) or 0

        total_paginas = max(
            1,
            (
                total
                + por_pagina
                - 1
            ) // por_pagina,
        )

        pagina = min(
            pagina,
            total_paginas,
        )

        consulta_apuntes = (
            select(ApunteContable)
            .options(
                joinedload(ApunteContable.inmueble)
            )
        )

        if condiciones:
            consulta_apuntes = (
                consulta_apuntes.where(
                    *condiciones
                )
            )

        apuntes = session.scalars(
            consulta_apuntes
            .order_by(
                ApunteContable.fecha.desc(),
                ApunteContable.id.desc(),
            )
            .offset(
                (pagina - 1) * por_pagina
            )
            .limit(por_pagina)
        ).all()

        return render_template(
            "contabilidad/lista.html",
            apuntes=apuntes,
            pagina=pagina,
            total_paginas=total_paginas,
            categorias=categorias,
            naturalezas=NATURALEZAS_APUNTE,
            tratamientos=TRATAMIENTOS_APUNTE,
            clasificacion_a_texto=(
                _clasificacion_a_texto
            ),
            importe_a_texto=importe_a_texto,
            database_name=get_database_name(),
            inmuebles=inmuebles,
            inmueble_id=inmueble_id,
            fecha_desde=fecha_desde_texto,
        )


@bp.route("/nuevo", methods=["GET", "POST"])
def nuevo_apunte():
    """Permite validar y crear un apunte contable."""

    if request.method == "GET":
        contenido, _ = _mostrar_formulario_apunte(
            titulo="Nuevo apunte contable",
            datos={
                "fecha": fecha_a_texto(date.today()),
                "tratamiento": "CONTABILIZAR",
                "crear_movimiento": "on",
            },
            error=None,
            permitir_movimiento=True,
        )

        return contenido

    categorias = cargar_categorias_contables()
    datos_formulario = dict(request.form)

    try:
        inmueble_id, valores, movimiento = (
            _datos_apunte_formulario(
                request.form,
                categorias,
            )
        )

        accion = request.form.get("accion", "")

        if accion not in {"validar", "guardar"}:
            raise ValueError(
                "La acción solicitada no es válida."
            )

        if accion == "guardar":
            if not _formulario_sigue_validado(
                request.form
            ):
                raise ValueError(
                    "Los datos han cambiado desde la última "
                    "validación. Debe validarlos de nuevo."
                )

            valores["nombre_documento"] = (
                _validar_nombre_documento(
                    valores["nombre_documento"]
                )
            )

        session_factory = get_session_factory()

        with session_factory() as session:
            inmueble = session.get(
                Inmueble,
                inmueble_id,
            )

            if inmueble is None:
                raise ValueError(
                    "El inmueble seleccionado no existe."
                )

            if accion == "validar":
                _preparar_campos_automaticos(
                    inmueble=inmueble,
                    categorias=categorias,
                    valores=valores,
                    datos_formulario=datos_formulario,
                )

                apunte = crear_apunte_contable(
                    inmueble=inmueble,
                    **valores,
                )

                aviso = _comprobar_documento_duplicado(
                    session,
                    inmueble=inmueble,
                    valores=valores,
                )

                aviso_continuidad = _comprobar_continuidad_suministro(
                    session,
                    inmueble_id=inmueble_id,
                    categoria=valores["categoria"],
                    subcategoria=valores["subcategoria"],
                    naturaleza=valores["naturaleza"],
                    periodo_desde=valores["periodo_desde"],
                    periodo_hasta=valores["periodo_hasta"],
                    dia_hasta_incluido=valores["dia_hasta_incluido"],
                )

                datos_formulario["nombre_documento"] = (
                    apunte.nombre_documento
                )

                total_firmado = (
                    -apunte.total
                    if apunte.importe_negativo
                    else apunte.total
                )

                datos_formulario["importe_a_pagar"] = (
                    _importe_para_formulario(
                        total_firmado
                    )
                )

                datos_formulario["firma_validacion"] = (
                    _firma_formulario(
                        datos_formulario
                    )
                )

                return _mostrar_formulario_apunte(
                    titulo="Nuevo apunte contable",
                    datos=datos_formulario,
                    error=None,
                    permitir_movimiento=True,
                    aviso=aviso,
                    aviso_continuidad=aviso_continuidad,
                )

        with session_factory() as session:
            with session.begin():
                inmueble = session.get(
                    Inmueble,
                    inmueble_id,
                )

                if inmueble is None:
                    raise ValueError(
                        "El inmueble seleccionado no existe."
                    )

                _comprobar_documento_duplicado(
                    session,
                    inmueble=inmueble,
                    valores=valores,
                )

                registro = preparar_registro_contable(
                    inmueble=inmueble,
                    crear_movimiento=movimiento["crear"],
                    fecha_prevista_desde=movimiento[
                        "fecha_prevista_desde"
                    ],
                    fecha_prevista_hasta=movimiento[
                        "fecha_prevista_hasta"
                    ],
                    **valores,
                )

                session.add(registro.apunte)

                if registro.movimiento_previsto is not None:
                    session.add(registro.movimiento_previsto)

    except (
        KeyError,
        ValueError,
        ContabilidadError,
        ConciliacionError,
    ) as exc:
        datos_formulario.pop(
            "firma_validacion",
            None,
        )
        datos_formulario.pop(
            "importe_a_pagar",
            None,
        )

        return _mostrar_formulario_apunte(
            titulo="Nuevo apunte contable",
            datos=datos_formulario,
            error=str(exc),
            status_code=400,
            permitir_movimiento=True,
        )

    return redirect(
        url_for("contabilidad.listar_apuntes")
    )


@bp.route(
    "/<int:apunte_id>/editar",
    methods=["GET", "POST"],
)
def editar_apunte(apunte_id: int):
    """Permite validar y modificar un apunte contable."""

    session_factory = get_session_factory()

    if request.method == "GET":
        with session_factory() as session:
            apunte = session.get(
                ApunteContable,
                apunte_id,
            )

            if apunte is None:
                return "Apunte contable no encontrado.", 404

            categorias = cargar_categorias_contables()

            concepto_base = _proponer_concepto(
                categorias,
                apunte.categoria,
                apunte.subcategoria or "",
            )

            concepto_esperado = _completar_concepto_automatico(
                concepto_base,
                apunte.periodo_desde,
                apunte.periodo_hasta,
            )

            concepto_es_automatico = (
                apunte.concepto == concepto_esperado
            )

            concepto_automatico = (
                concepto_esperado
                if concepto_es_automatico
                else ""
            )

            nombre_esperado = proponer_nombre_documento(
                inmueble=apunte.inmueble,
                concepto=(
                    concepto_base
                    if concepto_es_automatico
                    else apunte.concepto
                ),
                periodo_desde=apunte.periodo_desde,
                periodo_hasta=apunte.periodo_hasta,
            )

            nombre_automatico = (
                nombre_esperado
                if apunte.nombre_documento == nombre_esperado
                else ""
            )

            datos = _datos_apunte_persistido(apunte)

            datos.update({
                "concepto_automatico": concepto_automatico,
                "nombre_documento_automatico": nombre_automatico,
            })

        contenido, _ = _mostrar_formulario_apunte(
            titulo="Editar apunte contable",
            datos=datos,
            apunte_id=apunte_id,
            error=None,
        )

        return contenido

    categorias = cargar_categorias_contables()
    datos_formulario = dict(request.form)

    try:
        inmueble_id, valores, _ = (
            _datos_apunte_formulario(
                request.form,
                categorias,
            )
        )

        accion = request.form.get("accion", "")

        if accion not in {"validar", "guardar"}:
            raise ValueError(
                "La acción solicitada no es válida."
            )

        if accion == "guardar":
            if not _formulario_sigue_validado(
                request.form
            ):
                raise ValueError(
                    "Los datos han cambiado desde la última "
                    "validación. Debe validarlos de nuevo."
                )

            valores["nombre_documento"] = (
                _validar_nombre_documento(
                    valores["nombre_documento"]
                )
            )

        with session_factory() as session:
            apunte = session.get(
                ApunteContable,
                apunte_id,
            )

            if apunte is None:
                return (
                    "Apunte contable no encontrado.",
                    404,
                )

            inmueble = session.get(
                Inmueble,
                inmueble_id,
            )

            if inmueble is None:
                raise ValueError(
                    "El inmueble seleccionado no existe."
                )

            if accion == "validar":
                _preparar_campos_automaticos(
                    inmueble=inmueble,
                    categorias=categorias,
                    valores=valores,
                    datos_formulario=datos_formulario,
                )

                datos_validados, _ = (
                    preparar_modificacion_apunte_contable(
                        session,
                        apunte=apunte,
                        inmueble=inmueble,
                        **valores,
                    )
                )

                aviso = _comprobar_documento_duplicado(
                    session,
                    inmueble=inmueble,
                    valores=valores,
                    excluir_id=apunte_id,
                )

                aviso_continuidad = _comprobar_continuidad_suministro(
                    session,
                    inmueble_id=inmueble_id,
                    categoria=valores["categoria"],
                    subcategoria=valores["subcategoria"],
                    naturaleza=valores["naturaleza"],
                    periodo_desde=valores["periodo_desde"],
                    periodo_hasta=valores["periodo_hasta"],
                    dia_hasta_incluido=valores["dia_hasta_incluido"],
                    excluir_id=apunte_id,
                )

                datos_formulario["nombre_documento"] = (
                    datos_validados["nombre_documento"]
                )

                total_firmado = (
                    -datos_validados["total"]
                    if datos_validados["importe_negativo"]
                    else datos_validados["total"]
                )

                datos_formulario["importe_a_pagar"] = (
                    _importe_para_formulario(
                        total_firmado
                    )
                )

                datos_formulario["firma_validacion"] = (
                    _firma_formulario(
                        datos_formulario
                    )
                )

                return _mostrar_formulario_apunte(
                    titulo="Editar apunte contable",
                    datos=datos_formulario,
                    error=None,
                    aviso=aviso,
                    aviso_continuidad=aviso_continuidad,
                    apunte_id=apunte_id,
                )

        with session_factory() as session:
            with session.begin():
                apunte = session.get(
                    ApunteContable,
                    apunte_id,
                )

                if apunte is None:
                    return (
                        "Apunte contable no encontrado.",
                        404,
                    )

                inmueble = session.get(
                    Inmueble,
                    inmueble_id,
                )

                if inmueble is None:
                    raise ValueError(
                        "El inmueble seleccionado no existe."
                    )

                if "ruta_documento" not in request.form:
                    valores["ruta_documento"] = (
                        apunte.ruta_documento
                    )

                if "notas" not in request.form:
                    valores["notas"] = (
                        apunte.notas or ""
                    )

                _comprobar_documento_duplicado(
                    session,
                    inmueble=inmueble,
                    valores=valores,
                    excluir_id=apunte_id,
                )

                modificar_apunte_contable(
                    session,
                    apunte=apunte,
                    inmueble=inmueble,
                    **valores,
                )

    except (
        KeyError,
        ValueError,
        ContabilidadError,
    ) as exc:
        datos_formulario.pop(
            "firma_validacion",
            None,
        )
        datos_formulario.pop(
            "importe_a_pagar",
            None,
        )

        return _mostrar_formulario_apunte(
            titulo="Editar apunte contable",
            datos=datos_formulario,
            error=str(exc),
            status_code=400,
            apunte_id=apunte_id,
        )

    return redirect(
        url_for("contabilidad.listar_apuntes")
    )


@bp.route(
    "/<int:apunte_id>/eliminar",
    methods=["GET", "POST"],
)
def eliminar_apunte(apunte_id: int):
    """Solicita confirmación y elimina un apunte."""

    session_factory = get_session_factory()

    if request.method == "GET":
        with session_factory() as session:
            apunte = session.get(
                ApunteContable,
                apunte_id,
            )

            if apunte is None:
                return "Apunte contable no encontrado.", 404

            movimientos_pendientes = sum(
                movimiento.estado == "PENDIENTE"
                for movimiento in apunte.movimientos_previstos
            )

            tiene_conciliados = any(
                movimiento.estado == "CONCILIADO"
                for movimiento in apunte.movimientos_previstos
            )

            return _render_eliminar_apunte(
                apunte=apunte,
                error=None,
            )

    try:
        with session_factory() as session:
            with session.begin():
                apunte = session.get(
                    ApunteContable,
                    apunte_id,
                )

                if apunte is None:
                    return (
                        "Apunte contable no encontrado.",
                        404,
                    )

                eliminar_apunte_contable(
                    session,
                    apunte,
                )

    except ContabilidadError as exc:
        with session_factory() as session:
            apunte = session.get(
                ApunteContable,
                apunte_id,
            )

            if apunte is None:
                return "Apunte contable no encontrado.", 404

            movimientos_pendientes = sum(
                movimiento.estado == "PENDIENTE"
                for movimiento in apunte.movimientos_previstos
            )

            return (
                _render_eliminar_apunte(
                    apunte=apunte,
                    error=str(exc),
                ),
                400,
            )

    return redirect(
        url_for("contabilidad.listar_apuntes")
    )




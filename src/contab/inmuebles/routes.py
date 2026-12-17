"""Define las rutas web para consultar y mantener inmuebles."""

import re

from datetime import date
from decimal import (
    Decimal,
    InvalidOperation,
    ROUND_HALF_UP,
)
from flask import (
    Blueprint,
    abort,
    redirect,
    render_template,
    request,
    url_for,
)
from sqlalchemy import select

from contab.context import (
    get_database_name,
    get_session_factory,
)
from contab.formato import (
    fecha_a_texto,
    importe_a_texto_entrada,
    porcentaje_a_texto_entrada,
    texto_a_fecha,
)
from contab.models import (
    DatosFiscalesInmueble,
    Inmueble,
)


"""Variables globales de este archivo -------------------------------------------------"""

bp = Blueprint(
    "inmuebles",
    __name__,
    url_prefix="/inmuebles",
    template_folder="templates",
)

TIPOS_INMUEBLE = {
    "T": "Inmueble subdividido",
    "P": "Piso",
    "L": "Local",
    "G": "Garaje",
}


""" Helpers ---------------------------------------------------------------------------"""

def _participacion_a_entero(valor: str) -> int:
    """Convierte un porcentaje escrito por el usuario a centésimas."""
    texto = valor.strip().replace(",", ".")

    try:
        porcentaje = Decimal(texto)
    except InvalidOperation as exc:
        raise ValueError(
            "La participación debe ser un porcentaje válido."
        ) from exc

    if porcentaje <= 0:
        raise ValueError(
            "La participación debe ser superior al 0 %."
        )

    if porcentaje > 100:
        raise ValueError(
            "La participación no puede superar el 100 %."
        )

    return int(
        (porcentaje * 100).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )
    )


def _validar_datos_inmueble(datos) -> tuple[dict, str | None]:
    """Valida los datos del formulario y devuelve valores normalizados."""
    campos_obligatorios = (
        ("referencia", "La referencia es obligatoria."),
        ("tipo", "El tipo de inmueble es obligatorio."),
        ("referencia", "La referencia es obligatoria."),
        ("codigo_facturacion", "El código de facturación es obligatorio."),
        ("descripcion", "La descripción es obligatoria."),
        ("direccion", "La dirección es obligatoria."),
        ("poblacion", "La población es obligatoria."),
        ("provincia", "La provincia es obligatoria."),
    )

    for campo, mensaje in campos_obligatorios:
        if not datos[campo].strip():
            return {}, mensaje

    try:
        participacion = _participacion_a_entero(datos["participacion"])
    except ValueError as exc:
        return {}, str(exc)

    tipo = datos["tipo"].strip()

    if tipo not in TIPOS_INMUEBLE:
        return {}, "El tipo de inmueble indicado no es válido."

    es_parte_inmueble = (
        "es_parte_inmueble" in datos
    )

    if tipo == "T":
        if es_parte_inmueble:
            return (
                {},
                "Un inmueble subdividido no puede formar "
                "parte de otro inmueble.",
            )

        if participacion != 10000:
            return (
                {},
                "Un inmueble subdividido debe tener una "
                "participación del 100 %.",
            )

    inmueble_padre_id = None

    if es_parte_inmueble:
        inmueble_padre_texto = datos.get(
            "inmueble_padre_id",
            "",
        ).strip()

        if not inmueble_padre_texto:
            return (
                {},
                "Debe seleccionar el inmueble subdividido "
                "al que pertenece.",
            )

        try:
            inmueble_padre_id = int(
                inmueble_padre_texto
            )
        except ValueError:
            return (
                {},
                "El inmueble subdividido seleccionado "
                "no es válido.",
            )

    valores = {
        "inmueble_padre_id": inmueble_padre_id,
        "referencia": datos["referencia"].strip(),
        "tipo": tipo,
        "codigo_facturacion": datos["codigo_facturacion"].strip(),
        "descripcion": datos["descripcion"].strip(),
        "direccion": datos["direccion"].strip(),
        "codigo_postal": datos["codigo_postal"].strip() or None,
        "poblacion": datos["poblacion"].strip(),
        "provincia": datos["provincia"].strip(),
        "ref_catastral": datos["ref_catastral"].strip() or None,
        "seguro": datos["seguro"].strip() or None,
        "participacion": participacion,
        "notas": datos["notas"].strip() or None,
    }

    return valores, None


def _datos_propiedad_iniciales(
    inmueble_padre_id: int | None,
) -> dict:
    """Prepara los datos de propiedad para un inmueble nuevo."""

    campos = (
        "porcentaje_titular",
        "tipo_derecho",
        "porcentaje_derecho",
        "fecha_adquisicion",
        "tipo_adquisicion",
        "importe_adquisicion",
        "gastos_adquisicion",
        "fecha_transmision",
    )

    if inmueble_padre_id is not None:
        return dict.fromkeys(campos)

    return {
        "porcentaje_titular": 10000,
        "tipo_derecho": "PLENA_PROPIEDAD",
        "porcentaje_derecho": 10000,
        "fecha_adquisicion": date.today(),
        "tipo_adquisicion": "ONEROSA",
        "importe_adquisicion": 0,
        "gastos_adquisicion": 0,
        "fecha_transmision": None,
    }


def _datos_propiedad_formulario(
    datos,
    inmueble_padre_id: int | None,
) -> dict:
    """Valida los campos de propiedad enviados por el formulario."""

    campos = (
        "porcentaje_titular",
        "tipo_derecho",
        "porcentaje_derecho",
        "fecha_adquisicion",
        "tipo_adquisicion",
        "importe_adquisicion",
        "gastos_adquisicion",
        "fecha_transmision",
    )

    if inmueble_padre_id is not None:
        return dict.fromkeys(campos)

    def porcentaje(campo):
        texto = datos.get(campo, "").strip().replace(",", ".")
        try:
            valor = Decimal(texto) * 100
        except InvalidOperation as exc:
            raise ValueError(
                f"El campo {campo} debe ser un porcentaje válido."
            ) from exc

        if (
            not valor.is_finite()
            or valor != valor.to_integral_value()
            or not 0 <= valor <= 10000
        ):
            raise ValueError(
                f"El campo {campo} debe estar entre 0 y 100 "
                "con un máximo de dos decimales."
            )

        return int(valor)

    def importe(campo):
        texto = datos.get(campo, "").strip().replace(",", ".")
        try:
            valor = Decimal(texto) * 100
        except InvalidOperation as exc:
            raise ValueError(
                f"El campo {campo} debe ser un importe válido."
            ) from exc

        if (
            not valor.is_finite()
            or valor < 0
            or valor != valor.to_integral_value()
        ):
            raise ValueError(
                f"El campo {campo} debe ser un importe "
                "no negativo con un máximo de dos decimales."
            )

        return int(valor)

    tipo_derecho = datos.get("tipo_derecho", "").strip()
    if tipo_derecho not in ("PLENA_PROPIEDAD", "USUFRUCTO"):
        raise ValueError("El tipo de derecho no es válido.")

    tipo_adquisicion = datos.get("tipo_adquisicion", "").strip()
    if tipo_adquisicion not in ("ONEROSA", "LUCRATIVA"):
        raise ValueError("El tipo de adquisición no es válido.")

    fecha_adquisicion = texto_a_fecha(
        datos.get("fecha_adquisicion", "")
    )

    texto_transmision = datos.get(
        "fecha_transmision", ""
    ).strip()

    fecha_transmision = (
        texto_a_fecha(texto_transmision)
        if texto_transmision
        else None
    )

    if (
        fecha_transmision is not None
        and fecha_transmision < fecha_adquisicion
    ):
        raise ValueError(
            "La fecha de transmisión no puede ser anterior "
            "a la fecha de adquisición."
        )

    return {
        "porcentaje_titular": porcentaje("porcentaje_titular"),
        "tipo_derecho": tipo_derecho,
        "porcentaje_derecho": porcentaje("porcentaje_derecho"),
        "fecha_adquisicion": fecha_adquisicion,
        "tipo_adquisicion": tipo_adquisicion,
        "importe_adquisicion": importe("importe_adquisicion"),
        "gastos_adquisicion": importe("gastos_adquisicion"),
        "fecha_transmision": fecha_transmision,
    }


def _buscar_duplicado(
    session,
    referencia: str,
    codigo_facturacion: str,
    excluir_id: int | None = None,
) -> str | None:
    """Detecta referencias o códigos de facturación ya utilizados."""
    inmueble_referencia = session.scalar(
        select(Inmueble).where(
            Inmueble.referencia == referencia
        )
    )

    if (
        inmueble_referencia is not None
        and inmueble_referencia.id != excluir_id
    ):
        return "Ya existe un inmueble con esa referencia."

    inmueble_codigo = session.scalar(
        select(Inmueble).where(
            Inmueble.codigo_facturacion == codigo_facturacion
        )
    )

    if (
        inmueble_codigo is not None
        and inmueble_codigo.id != excluir_id
    ):
        return "Ya existe un inmueble con ese código de facturación."

    return None


def _inmueble_tiene_historico(
    inmueble: Inmueble,
) -> bool:
    """Indica si el inmueble tiene histórico contractual o económico."""

    return bool(
        inmueble.contratos
        or inmueble.apuntes_contables
        or inmueble.movimientos_previstos
    )


def _inmueble_tiene_facturas(
    inmueble: Inmueble,
) -> bool:
    """Indica si existen facturas registradas para el inmueble."""

    return any(
        contrato.facturas
        for contrato in inmueble.contratos
    )


def _inmueble_tiene_repartos(
    inmueble: Inmueble,
) -> bool:
    """Indica si existen distribuciones de gastos del inmueble."""

    return any(
        apunte.distribuciones
        for apunte in inmueble.apuntes_contables
    )


def _participacion_inmueble_protegida(
    inmueble: Inmueble,
) -> bool:
    """Protege la participación cuando el padre tiene repartos."""

    return (
        inmueble.inmueble_padre is not None
        and _inmueble_tiene_repartos(
            inmueble.inmueble_padre
        )
    )


def _tipos_inmueble_permitidos(
    inmueble: Inmueble,
) -> dict[str, str]:
    """Obtiene los tipos compatibles con la estructura y el histórico."""

    if inmueble.tipo == "T":
        if (
            inmueble.locales
            or _inmueble_tiene_historico(inmueble)
        ):
            return {
                "T": TIPOS_INMUEBLE["T"],
            }

    elif (
        inmueble.inmueble_padre_id is not None
        or _inmueble_tiene_historico(inmueble)
    ):
        return {
            tipo: etiqueta
            for tipo, etiqueta in TIPOS_INMUEBLE.items()
            if tipo != "T"
        }

    return TIPOS_INMUEBLE.copy()


def _validar_integridad_edicion_inmueble(
    inmueble: Inmueble,
    valores: dict,
) -> str | None:
    """Valida las modificaciones estructurales de un inmueble."""

    if (
        inmueble.inmueble_padre_id
        != valores["inmueble_padre_id"]
    ):
        return (
            "Por ahora no se puede cambiar "
            "la pertenencia de un inmueble "
            "a una propiedad subdividida."
        )

    if valores["tipo"] not in _tipos_inmueble_permitidos(
        inmueble
    ):
        if inmueble.tipo == "T" and inmueble.locales:
            return (
                "No se puede cambiar el tipo de un "
                "inmueble subdividido que tiene hijos."
            )

        return (
            "No se puede cambiar el tipo del inmueble "
            "de forma incompatible con su histórico "
            "contractual o económico."
        )

    if (
        valores["participacion"] != inmueble.participacion
        and _participacion_inmueble_protegida(inmueble)
    ):
        return (
            "No se puede modificar la participación "
            "de un inmueble cuyo padre tiene "
            "repartos registrados."
        )

    return None


def _validar_inmueble_padre(
    session,
    *,
    tipo: str,
    inmueble_padre_id: int | None,
    inmueble_id: int | None = None,
) -> str | None:
    """Valida la relación con un inmueble subdividido."""

    if inmueble_padre_id is None:
        return None

    if tipo == "T":
        return (
            "Un inmueble subdividido no puede formar "
            "parte de otro inmueble."
        )

    if inmueble_padre_id == inmueble_id:
        return (
            "Un inmueble no puede formar parte "
            "de sí mismo."
        )

    inmueble_padre = session.get(
        Inmueble,
        inmueble_padre_id,
    )

    if inmueble_padre is None:
        return (
            "El inmueble subdividido seleccionado "
            "no existe."
        )

    if inmueble_padre.tipo != "T":
        return (
            "El inmueble seleccionado como padre "
            "no es un inmueble subdividido."
        )

    # Estas restricciones se aplican al alta de nuevos hijos.
    # No impiden editar un hijo que ya pertenece al inmueble.
    if inmueble_id is None:
        if not inmueble_padre.activo:
            return (
                "No se pueden incorporar locales "
                "a un inmueble subdividido inactivo."
            )

        if _inmueble_tiene_repartos(inmueble_padre):
            return (
                "No se pueden incorporar locales "
                "a un inmueble subdividido con "
                "repartos registrados."
            )

    return None


def _inmuebles_subdivididos_formulario(session):
    """Obtiene los inmuebles totales disponibles."""

    return session.scalars(
        select(Inmueble)
        .where(Inmueble.tipo == "T")
        .order_by(Inmueble.referencia)
    ).all()


def _render_formulario_inmueble(
    session,
    *,
    datos,
    titulo: str,
    error: str | None,
    inmueble: Inmueble | None = None,
):
    """Renderiza el formulario con sus opciones y restricciones."""

    datos = dict(datos)

    tipos_permitidos = TIPOS_INMUEBLE.copy()

    participacion_protegida = False
    advertencia_codigo_facturacion = False
    pertenencia_protegida = inmueble is not None

    inmuebles_subdivididos = (
        _inmuebles_subdivididos_formulario(session)
    )

    if inmueble is not None:
        tipos_permitidos = _tipos_inmueble_permitidos(
            inmueble
        )

        participacion_protegida = (
            _participacion_inmueble_protegida(inmueble)
        )

        advertencia_codigo_facturacion = (
            _inmueble_tiene_facturas(inmueble)
        )

        # Recuperar el tipo registrado cuando el usuario
        # ha intentado realizar un cambio no permitido.
        if datos.get("tipo") not in tipos_permitidos:
            datos["tipo"] = inmueble.tipo

        if participacion_protegida:
            datos["participacion"] = (
                porcentaje_a_texto_entrada(
                    inmueble.participacion
                )
            )

        # La pertenencia a un inmueble subdividido
        # no puede modificarse desde la edición.
        datos["es_parte_inmueble"] = (
            inmueble.inmueble_padre_id is not None
        )

        datos["inmueble_padre_id"] = (
            str(inmueble.inmueble_padre_id)
            if inmueble.inmueble_padre_id is not None
            else ""
        )

        inmuebles_subdivididos = [
            padre
            for padre in inmuebles_subdivididos
            if padre.id == inmueble.inmueble_padre_id
        ]

    else:
        # En las altas únicamente se ofrecen padres
        # activos y sin repartos registrados.
        inmuebles_subdivididos = [
            padre
            for padre in inmuebles_subdivididos
            if (
                padre.activo
                and not _inmueble_tiene_repartos(padre)
            )
        ]

    return render_template(
        "inmuebles/nuevo.html",
        datos=datos,
        tipos_inmueble=tipos_permitidos,
        inmuebles_subdivididos=inmuebles_subdivididos,
        participacion_protegida=participacion_protegida,
        pertenencia_protegida=pertenencia_protegida,
        advertencia_codigo_facturacion=(
            advertencia_codigo_facturacion
        ),
        codigo_facturacion_original=(
            inmueble.codigo_facturacion
            if inmueble is not None
            else ""
        ),
        error=error,
        titulo=titulo,
        database_name=get_database_name(),
    )


def _datos_fiscales_formulario(datos) -> dict:
    """Valida los importes y el ejercicio del formulario."""

    ejercicio_texto = datos.get("ejercicio", "").strip()

    if (
        not ejercicio_texto.isdecimal()
        or not 1 <= int(ejercicio_texto) <= 9999
    ):
        raise ValueError("El ejercicio no es válido.")

    valores = {"ejercicio": int(ejercicio_texto)}

    revision_texto = datos.get(
        "anio_revision_catastral", ""
    ).strip()

    if revision_texto:
        if (
            not re.fullmatch(r"[0-9]{1,4}", revision_texto)
            or not 1 <= int(revision_texto) <= valores["ejercicio"]
        ):
            raise ValueError(
                "El año de revisión catastral debe ser "
                "un año válido y no posterior al ejercicio."
            )

        valores["anio_revision_catastral"] = int(
            revision_texto
        )
    else:
        valores["anio_revision_catastral"] = None

    campos = {
        "valor_catastral": "valor catastral",
        "valor_suelo": "valor del suelo",
        "valor_construccion": "valor de la construcción",
        "amortizacion_aplicada": "amortización aplicada",
    }

    for campo, etiqueta in campos.items():
        texto = datos.get(campo, "").strip()

        if not re.fullmatch(r"\d+(?:[,.]\d{1,2})?", texto):
            raise ValueError(
                f"El campo {etiqueta} debe ser un importe "
                "no negativo con un máximo de dos decimales."
            )

        valor = Decimal(texto.replace(",", ".")) * 100
        valores[campo] = int(valor)

    if (
        valores["valor_suelo"]
        + valores["valor_construccion"]
        != valores["valor_catastral"]
    ):
        raise ValueError(
            "El valor del suelo más el valor de la "
            "construcción debe ser igual al valor catastral."
        )

    return valores


def _datos_fiscales_a_formulario(datos) -> dict:
    """Prepara los valores de un ejercicio para su edición."""

    campos = (
        "valor_catastral",
        "valor_suelo",
        "valor_construccion",
        "amortizacion_aplicada",
    )

    return {
        "ejercicio": str(datos.ejercicio),
        "anio_revision_catastral": (
            str(datos.anio_revision_catastral)
            if datos.anio_revision_catastral is not None
            else ""
        ),
        **{
            campo: importe_a_texto_entrada(
                getattr(datos, campo)
            )
            for campo in campos
        },
    }



@bp.get("/")
def listar_inmuebles():
    """Muestra los inmuebles registrados."""

    session_factory = get_session_factory()

    with session_factory() as session:
        inmuebles = session.scalars(
            select(Inmueble).order_by(
                Inmueble.referencia
            )
        ).all()

        locales_por_padre: dict[
            int,
            list[Inmueble],
        ] = {}

        for inmueble in inmuebles:
            if inmueble.inmueble_padre_id is not None:
                locales_por_padre.setdefault(
                    inmueble.inmueble_padre_id,
                    [],
                ).append(inmueble)

        inmuebles_subdivididos = [
            inmueble
            for inmueble in inmuebles
            if inmueble.tipo == "T"
        ]

        grupos = [
            (
                inmueble_subdividido,
                locales_por_padre.get(
                    inmueble_subdividido.id,
                    [],
                ),
            )
            for inmueble_subdividido in inmuebles_subdivididos
        ]

        independientes = [
            inmueble
            for inmueble in inmuebles
            if (
                inmueble.tipo != "T"
                and inmueble.inmueble_padre_id is None
            )
        ]

        return render_template(
            "inmuebles/lista.html",
            grupos=grupos,
            independientes=independientes,
            tipos_inmueble=TIPOS_INMUEBLE,
            database_name=get_database_name(),
        )


@bp.route("/nuevo", methods=["GET", "POST"])
def nuevo_inmueble():
    """Permite introducir y guardar un nuevo inmueble."""

    session_factory = get_session_factory()

    if request.method == "GET":
        with session_factory() as session:
            return _render_formulario_inmueble(
                session,
                datos={},
                titulo="Nuevo inmueble",
                error=None,
            )

    valores, error = _validar_datos_inmueble(
        request.form
    )

    if error:
        with session_factory() as session:
            return (
                _render_formulario_inmueble(
                    session,
                    datos=request.form,
                    titulo="Nuevo inmueble",
                    error=error,
                ),
                400,
            )

    with session_factory() as session:
        with session.begin():
            error_padre = _validar_inmueble_padre(
                session,
                tipo=valores["tipo"],
                inmueble_padre_id=valores[
                    "inmueble_padre_id"
                ],
            )

            if error_padre:
                return (
                    _render_formulario_inmueble(
                        session,
                        datos=request.form,
                        titulo="Nuevo inmueble",
                        error=error_padre,
                    ),
                    400,
                )

            error_duplicado = _buscar_duplicado(
                session,
                valores["referencia"],
                valores["codigo_facturacion"],
            )

            if error_duplicado:
                return (
                    _render_formulario_inmueble(
                        session,
                        datos=request.form,
                        titulo="Nuevo inmueble",
                        error=error_duplicado,
                    ),
                    400,
                )

            try:
                valores.update(
                    _datos_propiedad_formulario(
                        request.form,
                        valores["inmueble_padre_id"],
                    )
                )
            except ValueError as exc:
                return (
                    _render_formulario_inmueble(
                        session,
                        datos=request.form,
                        titulo="Nuevo inmueble",
                        error=str(exc),
                    ),
                    400,
                )

            inmueble = Inmueble(**valores)
            session.add(inmueble)

    return redirect(
        url_for("inmuebles.listar_inmuebles")
    )


@bp.route("/<int:inmueble_id>/editar", methods=["GET", "POST"])
def editar_inmueble(inmueble_id: int):
    """Permite modificar los datos de un inmueble existente."""
    session_factory = get_session_factory()

    if request.method == "GET":
        with session_factory() as session:
            inmueble = session.get(Inmueble, inmueble_id)

            if inmueble is None:
                return "Inmueble no encontrado.", 404

            datos = {
                "referencia": inmueble.referencia,
                "tipo": inmueble.tipo,
                "codigo_facturacion": inmueble.codigo_facturacion,
                "descripcion": inmueble.descripcion,
                "direccion": inmueble.direccion,
                "codigo_postal": inmueble.codigo_postal or "",
                "poblacion": inmueble.poblacion,
                "provincia": inmueble.provincia,
                "ref_catastral": inmueble.ref_catastral or "",
                "seguro": inmueble.seguro or "",
                "participacion": (
                    f"{inmueble.participacion / 100:.2f}"
                    .replace(".", ",")
                ),
                "porcentaje_titular": (
                    porcentaje_a_texto_entrada(inmueble.porcentaje_titular)
                    if inmueble.porcentaje_titular is not None else ""
                ),
                "tipo_derecho": inmueble.tipo_derecho or "",
                "porcentaje_derecho": (
                    porcentaje_a_texto_entrada(inmueble.porcentaje_derecho)
                    if inmueble.porcentaje_derecho is not None else ""
                ),
                "fecha_adquisicion": (
                    fecha_a_texto(inmueble.fecha_adquisicion)
                    if inmueble.fecha_adquisicion else ""
                ),
                "tipo_adquisicion": inmueble.tipo_adquisicion or "",
                "importe_adquisicion": (
                    importe_a_texto_entrada(inmueble.importe_adquisicion)
                    if inmueble.importe_adquisicion is not None else ""
                ),
                "gastos_adquisicion": (
                    importe_a_texto_entrada(inmueble.gastos_adquisicion)
                    if inmueble.gastos_adquisicion is not None else ""
                ),
                "fecha_transmision": (
                    fecha_a_texto(inmueble.fecha_transmision)
                    if inmueble.fecha_transmision else ""
                ),

                "notas": inmueble.notas or "",
                "es_parte_inmueble": (
                    inmueble.inmueble_padre_id is not None
                ),
                "inmueble_padre_id": (
                    str(inmueble.inmueble_padre_id)
                    if inmueble.inmueble_padre_id is not None
                    else ""
                ),
            }

            return _render_formulario_inmueble(
                session,
                datos=datos,
                error=None,
                titulo="Editar inmueble",
                inmueble=inmueble,
            )

    valores, error = _validar_datos_inmueble(request.form)

    if error:
        with session_factory() as session:
            inmueble = session.get(
                Inmueble,
                inmueble_id,
            )

            if inmueble is None:
                return "Inmueble no encontrado.", 404

            return (
                _render_formulario_inmueble(
                    session,
                    datos=request.form,
                    error=error,
                    titulo="Editar inmueble",
                    inmueble=inmueble,
                ),
                400,
            )

    with session_factory() as session:
        with session.begin():
            inmueble = session.get(
                Inmueble,
                inmueble_id,
            )

            if inmueble is None:
                return "Inmueble no encontrado.", 404

            error_padre = _validar_inmueble_padre(
                session,
                tipo=valores["tipo"],
                inmueble_padre_id=valores[
                    "inmueble_padre_id"
                ],
                inmueble_id=inmueble.id,
            )

            if error_padre:
                return (
                    _render_formulario_inmueble(
                        session,
                        datos=request.form,
                        error=error_padre,
                        titulo="Editar inmueble",
                        inmueble=inmueble,
                    ),
                    400,
                )

            error_duplicado = _buscar_duplicado(
                session,
                valores["referencia"],
                valores["codigo_facturacion"],
                excluir_id=inmueble.id,
            )

            if error_duplicado:
                return (
                    _render_formulario_inmueble(
                       session,
                        datos=request.form,
                        error=error_duplicado,
                        titulo="Editar inmueble",
                        inmueble=inmueble,
                    ),
                    400,
                )


            error_integridad = (
                _validar_integridad_edicion_inmueble(
                    inmueble,
                    valores,
                )
            )

            if error_integridad:
                return (
                    _render_formulario_inmueble(
                        session,
                        datos=request.form,
                        error=error_integridad,
                        titulo="Editar inmueble",
                        inmueble=inmueble,
                    ),
                    400,
                )

            try:
                valores.update(
                    _datos_propiedad_formulario(
                        request.form,
                        valores["inmueble_padre_id"],
                    )
                )
            except ValueError as exc:
                return (
                    _render_formulario_inmueble(
                        session,
                        datos=request.form,
                        titulo="Editar inmueble",
                        error=str(exc),
                        inmueble=inmueble,
                    ),
                    400,
                )

            for campo, valor in valores.items():
                setattr(inmueble, campo, valor)

    return redirect(
        url_for("inmuebles.listar_inmuebles")
    )


def _validar_cambio_estado_inmueble(
    inmueble: Inmueble,
    fecha: date,
) -> str | None:
    """Comprueba si el inmueble puede cambiar de estado."""

    if inmueble.activo:
        # Desactivación de un inmueble subdividido.
        if inmueble.tipo == "T":
            if any(
                hijo.activo
                for hijo in inmueble.locales
            ):
                return (
                    "Para desactivar un inmueble subdividido "
                    "debe desactivar previamente todos "
                    "sus inmuebles hijos."
                )

        # Desactivación de una unidad arrendable.
        elif any(
            contrato.fecha_fin is None
            or contrato.fecha_fin >= fecha
            for contrato in inmueble.contratos
        ):
            return (
                "No se puede desactivar un inmueble "
                "con contratos vigentes o de inicio futuro."
            )

    else:
        # Activación de un inmueble hijo.
        if (
            inmueble.inmueble_padre is not None
            and not inmueble.inmueble_padre.activo
        ):
            return (
                "Para activar este inmueble debe activar "
                "previamente el inmueble subdividido "
                "al que pertenece."
            )

    return None


@bp.route("/<int:inmueble_id>/estado", methods=["GET", "POST"])
def cambiar_estado_inmueble(inmueble_id: int):
    """Permite activar o desactivar un inmueble previa confirmación."""

    session_factory = get_session_factory()

    with session_factory() as session:
        with session.begin():
            inmueble = session.get(
                Inmueble,
                inmueble_id,
            )

            if inmueble is None:
                return "Inmueble no encontrado.", 404

            accion = (
                "Desactivar"
                if inmueble.activo
                else "Activar"
            )

            error = _validar_cambio_estado_inmueble(
                inmueble,
                date.today(),
            )

            if request.method == "GET" or error:
                return (
                    render_template(
                        "inmuebles/estado.html",
                        inmueble=inmueble,
                        accion=accion,
                        error=error,
                        database_name=get_database_name(),
                    ),
                    400
                    if request.method == "POST"
                    else 200,
                )

            inmueble.activo = not inmueble.activo

    return redirect(
        url_for("inmuebles.listar_inmuebles")
    )


@bp.route(
    "/<int:inmueble_id>/datos-fiscales",
    methods=["GET", "POST"],
)
def listar_datos_fiscales(inmueble_id: int):
    """Lista, crea y modifica los datos fiscales anuales."""

    session_factory = get_session_factory()

    with session_factory() as session:
        inmueble = session.get(Inmueble, inmueble_id)

        if (
            inmueble is None
            or inmueble.inmueble_padre_id is not None
        ):
            abort(404)

        registros = session.scalars(
            select(DatosFiscalesInmueble)
            .where(
                DatosFiscalesInmueble.inmueble_id
                == inmueble_id
            )
            .order_by(
                DatosFiscalesInmueble.ejercicio.desc()
            )
        ).all()

        fila_edicion = None
        formulario = {}
        error = None
        estado = 200

        if request.method == "POST":
            accion = request.form.get("accion", "")
            ejercicio_texto = request.form.get(
                "ejercicio", ""
            ).strip()

            if accion not in ("nuevo", "editar"):
                abort(400)

            if accion == "editar":
                if not ejercicio_texto.isdecimal():
                    abort(400)

                ejercicio = int(ejercicio_texto)
                registro = next(
                    (
                        item for item in registros
                        if item.ejercicio == ejercicio
                    ),
                    None,
                )

                if registro is None:
                    abort(404)

                fila_edicion = ejercicio
            else:
                registro = None
                fila_edicion = "nuevo"

            formulario = {
                campo: request.form.get(campo, "")
                for campo in (
                    "ejercicio",
                    "valor_catastral",
                    "valor_suelo",
                    "valor_construccion",
                    "anio_revision_catastral",
                    "amortizacion_aplicada",
                )
            }

            try:
                valores = _datos_fiscales_formulario(
                    request.form
                )

                if accion == "nuevo":
                    if any(
                        item.ejercicio == valores["ejercicio"]
                        for item in registros
                    ):
                        raise ValueError(
                            "Ya existen datos fiscales "
                            "para ese ejercicio."
                        )

                    session.add(
                        DatosFiscalesInmueble(
                            inmueble_id=inmueble_id,
                            **valores,
                        )
                    )
                else:
                    # El ejercicio identifica al registro;
                    # no se permite modificarlo.
                    for campo in (
                        "valor_catastral",
                        "valor_suelo",
                        "valor_construccion",
                        "anio_revision_catastral",
                        "amortizacion_aplicada",
                    ):
                        setattr(
                            registro,
                            campo,
                            valores[campo],
                        )

                session.commit()

                return redirect(
                    url_for(
                        "inmuebles.listar_datos_fiscales",
                        inmueble_id=inmueble_id,
                    )
                )

            except ValueError as exc:
                error = str(exc)
                estado = 400

        elif request.args.get("nuevo") == "1":
            fila_edicion = "nuevo"

            if registros:
                formulario = _datos_fiscales_a_formulario(
                    registros[0]
                )
                formulario["ejercicio"] = str(
                    registros[0].ejercicio + 1
                )
            else:
                formulario = {
                    "ejercicio": str(date.today().year),
                    "valor_catastral": "0,00",
                    "valor_suelo": "0,00",
                    "valor_construccion": "0,00",
                    "anio_revision_catastral": "",
                    "amortizacion_aplicada": "0,00",
                }

            formulario["amortizacion_aplicada"] = "0,00"

        elif "editar" in request.args:
            ejercicio_texto = request.args["editar"]

            if not ejercicio_texto.isdecimal():
                abort(404)

            ejercicio = int(ejercicio_texto)

            registro = next(
                (
                    item for item in registros
                    if item.ejercicio == ejercicio
                ),
                None,
            )

            if registro is None:
                abort(404)

            fila_edicion = ejercicio
            formulario = _datos_fiscales_a_formulario(
                registro
            )

        return (
            render_template(
                "inmuebles/datos_fiscales.html",
                inmueble=inmueble,
                datos_fiscales=registros,
                fila_edicion=fila_edicion,
                formulario=formulario,
                error=error,
                formato_importe=importe_a_texto_entrada,
                database_name=get_database_name(),
            ),
            estado,
        )


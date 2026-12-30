"""Define las rutas web para consultar y mantener contratos."""

from datetime import datetime, date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from flask import Blueprint, redirect, render_template, request, url_for
from sqlalchemy import or_, select

from contab.contabilidad.situacion_contrato import (
    calcular_situacion_contrato,
)
from contab.contabilidad.services import (
    buscar_gastos_repercutibles_pendientes,
)
from contab.context import get_database_name, get_session_factory
from contab.contratos.services import (
    ContratoError,
    RevisionRentaError,
    contrato_tiene_alquileres_registrados,
    crear_anexo_carencia,
    crear_anexo_prorroga,
    crear_anexo_renta_permanente,
    crear_anexo_renta_temporal,
    crear_contrato,
    crear_revision_renta,
    fecha_inicio_contrato_protegida,
    identidad_contrato_protegida,
    primera_revision,
    primera_revision_protegida,
    renta_inicial as obtener_renta_inicial,
    renta_inicial_protegida,
    validar_coherencia_historica_edicion,
    validar_condiciones_economicas_edicion,
    validar_datos_contrato,
    validar_datos_primera_revision,
    validar_fecha_fin_contrato,
    validar_identidad_contrato,
    validar_solapamiento_contratos,
    METODOS_REVISION,
)
from contab.formato import (
    fecha_a_texto,
    importe_a_texto,
    texto_a_fecha,
)
from contab.models import (
    Contrato,
    ContratoInquilino,
    Inmueble,
    Inquilino,
    MovimientoPrevisto,
    RentaContrato,
    RevisionRenta,
)


bp = Blueprint(
    "contratos",
    __name__,
    url_prefix="/contratos",
    template_folder="templates",
)


def _importe_a_centimos(valor: str) -> int:
    """Convierte un importe introducido por el usuario a céntimos."""
    texto = valor.strip().replace(",", ".")

    try:
        importe = Decimal(texto)
    except InvalidOperation as exc:
        raise ValueError("El importe indicado no es válido.") from exc

    return int(
        (importe * 100).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )
    )


def _porcentaje_a_entero(valor: str) -> int:
    """Convierte un porcentaje a centésimas de porcentaje."""
    texto = valor.strip().replace(",", ".")

    try:
        porcentaje = Decimal(texto)
    except InvalidOperation as exc:
        raise ValueError("El porcentaje indicado no es válido.") from exc

    return int(
        (porcentaje * 100).quantize(
            Decimal("1"),
            rounding=ROUND_HALF_UP,
        )
    )


def _inmuebles_formulario(
    session,
    inmueble_actual_id: int | None = None,
):
    """Obtiene los inmuebles seleccionables en el formulario."""

    condicion = (
        Inmueble.activo.is_(True)
        & (Inmueble.tipo != "T")
    )

    if inmueble_actual_id is not None:
        condicion = or_(
            condicion,
            Inmueble.id == inmueble_actual_id,
        )

    return session.scalars(
        select(Inmueble)
        .where(condicion)
        .order_by(Inmueble.referencia)
    ).all()


def _renta_actual(contrato: Contrato) -> RentaContrato:
    """Devuelve la renta contractual más reciente del contrato."""
    if not contrato.rentas:
        raise ContratoError(
            "El contrato no tiene ninguna renta registrada."
        )

    return max(
        contrato.rentas,
        key=lambda renta: renta.fecha_desde,
    )


def _fecha_a_texto(valor: date) -> str:
    """Convierte una fecha al formato visual dd/mm/aaaa."""
    return fecha_a_texto(valor)


def _fecha_opcional(texto: str) -> date | None:
    """Convierte una fecha opcional del formulario."""
    texto = texto.strip()

    return texto_a_fecha(texto) if texto else None


def _centimos_a_texto(valor: int) -> str:
    """Convierte céntimos a un importe con dos decimales."""
    return f"{valor / 100:.2f}".replace(".", ",")


def _datos_contrato_formulario(contrato: Contrato) -> dict[str, str]:
    """Prepara los datos actuales de un contrato para su edición."""
    renta = obtener_renta_inicial(contrato)
    revision = primera_revision(contrato)

    return {
        "inmueble_id": str(contrato.inmueble_id),
        "destino": contrato.destino,
        "fecha_inicio": _fecha_a_texto(contrato.fecha_inicio),
        "fecha_vencimiento": (
            _fecha_a_texto(contrato.fecha_vencimiento)
            if contrato.fecha_vencimiento is not None
            else ""
        ),
        "genera_factura": contrato.genera_factura,
        "fecha_inicio_facturacion": _fecha_a_texto(
            contrato.fecha_inicio_facturacion
        ),
        "fianza": _centimos_a_texto(contrato.fianza),
        "iva_porcentaje": _centimos_a_texto(
            contrato.iva_porcentaje
        ),
        "retencion_porcentaje": _centimos_a_texto(
            contrato.retencion_porcentaje
        ),
        "direccion_facturacion": contrato.direccion_facturacion,
        "codigo_postal_facturacion": (
            contrato.codigo_postal_facturacion or ""
        ),
        "poblacion_facturacion": contrato.poblacion_facturacion,
        "provincia_facturacion": contrato.provincia_facturacion,
        "concepto_factura": contrato.concepto_factura,
        "renta_inicial": _centimos_a_texto(renta.importe),
        "fecha_primera_revision": (
            _fecha_a_texto(revision.fecha_prevista)
            if revision is not None
            else ""
        ),
        "metodo_revision": (
            revision.metodo
            if revision is not None
            else ""
        ),
        "fecha_fin": (
            _fecha_a_texto(contrato.fecha_fin)
            if contrato.fecha_fin
            else ""
        ),
    }


def _reemplazar_titulares(
    session,
    contrato: Contrato,
    titulares_resueltos: list[tuple[Inquilino, int]],
) -> None:
    """Sustituye los titulares del contrato respetando su orden."""
    anteriores = list(contrato.titulares)

    for titular in anteriores:
        session.delete(titular)

    session.flush()

    for inquilino, orden in titulares_resueltos:
        contrato.titulares.append(
            ContratoInquilino(
                inquilino=inquilino,
                orden=orden,
            )
        )


def _render_formulario_contrato(
    session,
    *,
    titulo: str,
    datos,
    error: str | None,
    contrato: Contrato | None = None,
):
    """Muestra el formulario con sus restricciones de edición."""

    restricciones = {
        "identidad": False,
        "fecha_inicio": False,
        "alquileres": False,
        "renta_inicial": False,
        "primera_revision": False,
    }

    advertencia_gastos = False
    inmueble_actual_id = None

    datos = dict(datos)

    if contrato is not None:
        inmueble_actual_id = contrato.inmueble_id

        restricciones = {
            "identidad": identidad_contrato_protegida(
                contrato
            ),
            "fecha_inicio": fecha_inicio_contrato_protegida(
                contrato
            ),
            "alquileres": contrato_tiene_alquileres_registrados(
                contrato
            ),
            "renta_inicial": renta_inicial_protegida(
                contrato
            ),
            "primera_revision": primera_revision_protegida(
                contrato
            ),
        }

        advertencia_gastos = bool(
            contrato.imputaciones
            or contrato.solicitudes_reembolso
        )

        # Los campos protegidos muestran siempre
        # los valores registrados en la base de datos.
        datos_originales = _datos_contrato_formulario(
            contrato
        )

        campos_protegidos = {
            "identidad": (
                "inmueble_id",
            ),
            "fecha_inicio": (
                "fecha_inicio",
            ),
            "alquileres": (
                "fecha_inicio_facturacion",
                "genera_factura",
            ),
            "renta_inicial": (
                "renta_inicial",
            ),
            "primera_revision": (
                "fecha_primera_revision",
                "metodo_revision",
            ),
        }

        for restriccion, campos in campos_protegidos.items():
            if restricciones[restriccion]:
                for campo in campos:
                    datos[campo] = datos_originales[campo]

        # Si la identidad está protegida, se conserva
        # el orden propuesto únicamente cuando contiene
        # exactamente los mismos titulares originales.
        if restricciones["identidad"]:
            originales = [
                (
                    titular.inquilino.nombre,
                    titular.inquilino.nif,
                )
                for titular in sorted(
                    contrato.titulares,
                    key=lambda titular: titular.orden,
                )
            ]

            propuestos = []

            for posicion in range(1, 5):
                nombre = datos.get(
                    f"titular_{posicion}_nombre", ""
                ).strip()

                nif = datos.get(
                    f"titular_{posicion}_nif", ""
                ).strip()

                if nombre or nif:
                    propuestos.append((nombre, nif))

            if sorted(propuestos) != sorted(originales):
                for posicion in range(1, 5):
                    nombre, nif = (
                        originales[posicion - 1]
                        if posicion <= len(originales)
                        else ("", "")
                    )

                    datos[
                        f"titular_{posicion}_nombre"
                    ] = nombre

                    datos[
                        f"titular_{posicion}_nif"
                    ] = nif

    return render_template(
        "contratos/formulario.html",
        titulo=titulo,
        datos=datos,
        inmuebles=_inmuebles_formulario(
            session,
            inmueble_actual_id,
        ),
        metodos_revision=METODOS_REVISION,
        restricciones=restricciones,
        advertencia_gastos=advertencia_gastos,
        error=error,
        database_name=get_database_name(),
    )


def _render_finalizar_contrato(
    *,
    contrato: Contrato,
    error: str | None,
):
    """Muestra el formulario para finalizar un contrato."""
    return render_template(
        "contratos/finalizar.html",
        contrato=contrato,
        error=error,
        database_name=get_database_name(),
    )


def _render_anexo_prorroga(
    *,
    contrato: Contrato,
    datos,
    error: str | None,
):
    """Muestra el formulario de un anexo de prórroga."""
    return render_template(
        "contratos/anexo_prorroga.html",
        contrato=contrato,
        datos=datos,
        error=error,
        database_name=get_database_name(),
    )


def _render_anexo_renta_permanente(
    *,
    contrato: Contrato,
    datos,
    error: str | None,
):
    """Muestra el formulario de cambio permanente de renta."""
    return render_template(
        "contratos/anexo_renta_permanente.html",
        contrato=contrato,
        renta_actual=_renta_actual(contrato),
        datos=datos,
        error=error,
        database_name=get_database_name(),
    )


def _render_anexo_renta_temporal(
    *,
    contrato: Contrato,
    datos,
    error: str | None,
):
    """Muestra el formulario de cambio temporal de renta."""
    return render_template(
        "contratos/anexo_renta_temporal.html",
        contrato=contrato,
        renta_actual=_renta_actual(contrato),
        datos=datos,
        error=error,
        database_name=get_database_name(),
    )


def _render_anexo_carencia(
    *,
    contrato: Contrato,
    datos,
    error: str | None,
):
    """Muestra el formulario de un período de carencia."""

    return render_template(
        "contratos/anexo_carencia.html",
        contrato=contrato,
        datos=datos,
        error=error,
        database_name=get_database_name(),
    )


def _titulares_formulario(datos) -> list[tuple[str, str, int]]:
    """Obtiene y valida los titulares introducidos en el formulario."""
    titulares = []

    for orden in range(1, 5):
        nombre = datos.get(
            f"titular_{orden}_nombre",
            "",
        ).strip()

        nif = datos.get(
            f"titular_{orden}_nif",
            "",
        ).strip()

        if not nombre and not nif:
            continue

        if not nombre or not nif:
            raise ValueError(
                f"El titular {orden} debe indicar nombre y NIF."
            )

        titulares.append((nombre, nif, orden))

    if not titulares:
        raise ValueError(
            "El contrato debe tener al menos un titular."
        )

    nifs = [nif for _, nif, _ in titulares]

    if len(set(nifs)) != len(nifs):
        raise ValueError(
            "No puede repetirse el mismo NIF entre los titulares."
        )

    return titulares


def _resolver_titulares(
    session,
    titulares_formulario: list[tuple[str, str, int]],
) -> list[tuple[Inquilino, int]]:
    """Busca o crea los inquilinos indicados en el formulario."""
    titulares = []

    for nombre, nif, orden in titulares_formulario:
        inquilino = session.scalar(
            select(Inquilino).where(
                Inquilino.nif == nif
            )
        )

        if inquilino is None:
            inquilino = Inquilino(
                nombre=nombre,
                nif=nif,
            )
            session.add(inquilino)

        elif inquilino.nombre != nombre:
            raise ContratoError(
                f"El NIF {nif} ya pertenece a "
                f"'{inquilino.nombre}', no a '{nombre}'."
            )

        titulares.append(
            (
                inquilino,
                orden,
            )
        )

    return titulares


def _numero_anexo_formulario() -> int:
    """Obtiene y valida el número del anexo."""

    try:
        numero = int(request.form.get("numero", "").strip())
    except ValueError as exc:
        raise ValueError(
            "Debe indicar un número de anexo válido."
        ) from exc

    if numero <= 0:
        raise ValueError(
            "El número de anexo debe ser positivo."
        )

    return numero


def _fecha_hasta_consulta(hoy: date) -> date:
    """Obtiene y valida la fecha final de una consulta económica."""

    fecha_hasta_texto = request.args.get(
        "fecha_hasta",
        "",
    ).strip()

    fecha_hasta = (
        texto_a_fecha(fecha_hasta_texto)
        if fecha_hasta_texto
        else hoy
    )

    if fecha_hasta > hoy:
        raise ValueError(
            "La fecha final no puede ser posterior a hoy."
        )

    return fecha_hasta




@bp.get("/")
def listar_contratos():
    """Muestra los contratos registrados."""
    session_factory = get_session_factory()

    with session_factory() as session:
        contratos = session.scalars(
            select(Contrato).order_by(
                Contrato.fecha_inicio.desc(),
                Contrato.id.desc(),
            )
        ).all()

        vigentes = sorted(
            (
                contrato
                for contrato in contratos
                if contrato.fecha_fin is None
            ),
            key=lambda contrato: (
                contrato.inmueble.referencia,
                contrato.fecha_inicio,
            )
        )

        finalizados = sorted(
            (
                contrato
                for contrato in contratos
                if contrato.fecha_fin is not None
            ),
            key=lambda contrato: (
                contrato.inmueble.referencia,
                contrato.fecha_inicio,
            )
        )

        return render_template(
            "contratos/lista.html",
            vigentes=vigentes,
            finalizados=finalizados,
            database_name=get_database_name(),
        )


@bp.route("/nuevo", methods=["GET", "POST"])
def nuevo_contrato():
    """Permite crear un contrato completo."""
    session_factory = get_session_factory()

    if request.method == "GET":
        with session_factory() as session:
            return _render_formulario_contrato(
                session,
                titulo="Nuevo contrato",
                datos={
                    "genera_factura": True,
                },
                error=None,
            )

    try:
        inmueble_id = int(request.form["inmueble_id"])

        titulares_formulario = _titulares_formulario(
            request.form
        )

        fecha_inicio = texto_a_fecha(
            request.form["fecha_inicio"]
        )
        fecha_vencimiento = _fecha_opcional(
            request.form.get("fecha_vencimiento", "")
        )
        fecha_fin = _fecha_opcional(
            request.form.get("fecha_fin", "")
        )

        genera_factura = "genera_factura" in request.form

        if genera_factura:
            iva_porcentaje = _porcentaje_a_entero(
                request.form["iva_porcentaje"]
            )
            retencion_porcentaje = _porcentaje_a_entero(
                request.form["retencion_porcentaje"]
            )

            direccion_facturacion = (
                request.form["direccion_facturacion"].strip()
            )
            codigo_postal_facturacion = (
                request.form["codigo_postal_facturacion"].strip()
            )
            poblacion_facturacion = (
                request.form["poblacion_facturacion"].strip()
            )
            provincia_facturacion = (
                request.form["provincia_facturacion"].strip()
            )
            concepto_factura = (
                request.form["concepto_factura"].strip()
            )

            if not direccion_facturacion:
                raise ValueError(
                    "La dirección de facturación es obligatoria."
                )

            if not poblacion_facturacion:
                raise ValueError(
                    "La población de facturación es obligatoria."
                )

            if not provincia_facturacion:
                raise ValueError(
                    "La provincia de facturación es obligatoria."
                )

            if not concepto_factura:
                raise ValueError(
                    "El concepto de factura es obligatorio."
                )

        else:
            iva_porcentaje = 0
            retencion_porcentaje = 0
            direccion_facturacion = ""
            codigo_postal_facturacion = ""
            poblacion_facturacion = ""
            provincia_facturacion = ""
            concepto_factura = ""

        fecha_inicio_facturacion = texto_a_fecha(request.form["fecha_inicio_facturacion"])
        fianza = _importe_a_centimos(request.form["fianza"])
        renta_inicial = _importe_a_centimos(request.form["renta_inicial"])
        fecha_revision_texto = request.form.get(
            "fecha_primera_revision",
            "",
        ).strip()

        fecha_primera_revision = (
            texto_a_fecha(fecha_revision_texto)
            if fecha_revision_texto
            else None
        )

        metodo_revision = request.form.get(
            "metodo_revision",
            "",
        ).strip()

    except (KeyError, ValueError) as exc:
        with session_factory() as session:
            return (
                _render_formulario_contrato(
                    session,
                    titulo="Nuevo contrato",
                    datos=request.form,
                    error=str(exc),
                ),
                400,
            )

    try:
        with session_factory() as session:
            with session.begin():
                inmueble = session.get(
                    Inmueble,
                    inmueble_id,
                )

                if inmueble is None:
                    raise ContratoError(
                        "El inmueble seleccionado no existe."
                    )

                titulares_resueltos = _resolver_titulares(
                    session,
                    titulares_formulario,
                )

                titulares = [
                    inquilino
                    for inquilino, _ in titulares_resueltos
                ]

                contrato = crear_contrato(
                    inmueble=inmueble,
                    titulares=titulares,
                    fecha_inicio=fecha_inicio,
                    fecha_vencimiento=fecha_vencimiento,
                    fecha_fin=fecha_fin,
                    genera_factura=genera_factura,
                    fecha_inicio_facturacion=(fecha_inicio_facturacion),
                    fianza=fianza,
                    iva_porcentaje=iva_porcentaje,
                    retencion_porcentaje=(retencion_porcentaje),
                    direccion_facturacion=direccion_facturacion,
                    codigo_postal_facturacion=(codigo_postal_facturacion),
                    poblacion_facturacion=(poblacion_facturacion),
                    provincia_facturacion=(provincia_facturacion),
                    concepto_factura=concepto_factura,
                    metodo_revision=metodo_revision,
                    renta_inicial=renta_inicial,
                    fecha_primera_revision=(fecha_primera_revision),
                    destino=request.form.get("destino", ""),
                )

                session.add(contrato)

    except ContratoError as exc:
        with session_factory() as session:
            return (
                _render_formulario_contrato(
                    session,
                    titulo="Nuevo contrato",
                    datos=request.form,
                    error=str(exc),
                ),
                400,
            )

    return redirect(
        url_for("contratos.listar_contratos")
    )


@bp.route("/<int:contrato_id>/editar", methods=["GET", "POST"])
def editar_contrato(contrato_id: int):
    """Permite corregir los datos de un contrato existente."""
    session_factory = get_session_factory()

    if request.method == "GET":
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            if contrato is None:
                return "Contrato no encontrado.", 404

            datos = _datos_contrato_formulario(contrato)

            for posicion, titular in enumerate(
                sorted(
                    contrato.titulares,
                    key=lambda titular: titular.orden,
                ),
                start=1,
            ):
                datos[f"titular_{posicion}_nombre"] = titular.inquilino.nombre
                datos[f"titular_{posicion}_nif"] = titular.inquilino.nif

            return _render_formulario_contrato(
                session,
                titulo="Editar contrato",
                datos=datos,
                error=None,
                contrato=contrato,
            )

    try:
        inmueble_id = int(request.form["inmueble_id"])
        titulares_formulario = _titulares_formulario(request.form)
        fecha_inicio = texto_a_fecha(request.form["fecha_inicio"])
        fecha_vencimiento = _fecha_opcional(
            request.form.get("fecha_vencimiento", "")
        )
        genera_factura = "genera_factura" in request.form
        fecha_inicio_facturacion = texto_a_fecha(request.form["fecha_inicio_facturacion"])
        fecha_revision_texto = request.form.get(
            "fecha_primera_revision",
            "",
        ).strip()

        fecha_primera_revision = (
            texto_a_fecha(fecha_revision_texto)
            if fecha_revision_texto
            else None
        )

        metodo_revision = request.form.get(
            "metodo_revision",
            "",
        ).strip()
        fianza = _importe_a_centimos(request.form["fianza"])
        renta_inicial = _importe_a_centimos(request.form["renta_inicial"])
        iva_texto = request.form["iva_porcentaje"].strip()
        retencion_texto = request.form["retencion_porcentaje"].strip()
        direccion_facturacion = request.form["direccion_facturacion"].strip()
        codigo_postal_facturacion = request.form["codigo_postal_facturacion"].strip()
        poblacion_facturacion = request.form["poblacion_facturacion"].strip()
        provincia_facturacion = request.form["provincia_facturacion"].strip()
        concepto_factura = request.form["concepto_factura"].strip()

        if genera_factura:
            iva_porcentaje = _porcentaje_a_entero(iva_texto)
            retencion_porcentaje = _porcentaje_a_entero(retencion_texto)

            if not direccion_facturacion:
                raise ValueError(
                    "La dirección de facturación es obligatoria."
                )

            if not poblacion_facturacion:
                raise ValueError(
                    "La población de facturación es obligatoria."
                )

            if not provincia_facturacion:
                raise ValueError(
                    "La provincia de facturación es obligatoria."
                )

            if not concepto_factura:
                raise ValueError(
                    "El concepto de factura es obligatorio."
                )

        else:
            iva_porcentaje = (
                _porcentaje_a_entero(iva_texto)
                if iva_texto
                else 0
            )

            retencion_porcentaje = (
                _porcentaje_a_entero(retencion_texto)
                if retencion_texto
                else 0
            )

        fecha_fin = _fecha_opcional(
            request.form.get("fecha_fin", "")
        )

        validar_datos_contrato(
            fecha_inicio=fecha_inicio,
            fecha_vencimiento=fecha_vencimiento,
            fecha_inicio_facturacion=fecha_inicio_facturacion,
            fecha_fin=fecha_fin,
            fianza=fianza,
            iva_porcentaje=iva_porcentaje,
            retencion_porcentaje=retencion_porcentaje,
            renta_inicial=renta_inicial,
            genera_factura=genera_factura,
            fecha_primera_revision=fecha_primera_revision,
            metodo_revision=metodo_revision,
        )

    except (KeyError, ValueError, ContratoError) as exc:
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            if contrato is None:
                return "Contrato no encontrado.", 404

            return (
                _render_formulario_contrato(
                    session,
                    titulo="Editar contrato",
                    datos=request.form,
                    error=str(exc),
                    contrato=contrato,
                ),
                400,
            )

    try:
        with session_factory() as session:
            with session.begin():
                contrato = session.get(
                    Contrato,
                    contrato_id,
                )

                if contrato is None:
                    raise LookupError

                inmueble = session.get(
                    Inmueble,
                    inmueble_id,
                )

                if inmueble is None:
                    raise ContratoError(
                        "El inmueble seleccionado no existe."
                    )

                if inmueble.tipo == "T":
                    raise ContratoError(
                        "Un contrato no puede asociarse "
                        "a un inmueble subdividido."
                    )

                if (
                    not inmueble.activo
                    and inmueble.id != contrato.inmueble_id
                ):
                    raise ContratoError(
                        "No puede asociarse el contrato "
                        "a otro inmueble inactivo."
                    )

                renta = obtener_renta_inicial(contrato)
                revision = primera_revision(contrato)

                if (
                    revision is not None
                    and fecha_primera_revision is None
                ):
                    raise ContratoError(
                        "No puede eliminarse una revisión de renta "
                        "existente desde la edición del contrato."
                    )

                validar_coherencia_historica_edicion(
                    contrato=contrato,
                    fecha_inicio=fecha_inicio,
                    fecha_vencimiento=fecha_vencimiento,
                    fecha_inicio_facturacion=fecha_inicio_facturacion,
                    fecha_fin=fecha_fin,
                    fecha_primera_revision=fecha_primera_revision,
                )

                validar_solapamiento_contratos(
                    inmueble=inmueble,
                    fecha_inicio=fecha_inicio,
                    fecha_fin=fecha_fin,
                    excluir_id=contrato_id,
                )

                titulares_resueltos = _resolver_titulares(
                    session,
                    titulares_formulario,
                )

                validar_identidad_contrato(
                    contrato=contrato,
                    inmueble_id=inmueble.id,
                    inquilinos_ids=[
                        inquilino.id
                        for inquilino, _ in titulares_resueltos
                    ],
                )

                validar_condiciones_economicas_edicion(
                    contrato=contrato,
                    importe_renta_inicial=renta_inicial,
                    fecha_primera_revision=fecha_primera_revision,
                    metodo_revision=metodo_revision,
                    genera_factura=genera_factura,
                )

                contrato.inmueble = inmueble

                if "destino" in request.form:
                    contrato.destino = request.form["destino"].strip()

                contrato.fecha_inicio = fecha_inicio
                contrato.fecha_inicio = fecha_inicio
                contrato.fecha_vencimiento = fecha_vencimiento
                contrato.genera_factura = genera_factura
                contrato.fecha_inicio_facturacion = (
                    fecha_inicio_facturacion
                )
                contrato.fecha_fin = fecha_fin
                contrato.fianza = fianza
                contrato.iva_porcentaje = iva_porcentaje
                contrato.retencion_porcentaje = retencion_porcentaje
                contrato.direccion_facturacion = direccion_facturacion
                contrato.codigo_postal_facturacion = codigo_postal_facturacion
                contrato.poblacion_facturacion = poblacion_facturacion
                contrato.provincia_facturacion = provincia_facturacion
                contrato.concepto_factura = concepto_factura

                renta.fecha_desde = fecha_inicio
                renta.importe = renta_inicial

                if revision is not None:
                    # Se modifica la revisión existente,
                    # conservando su identidad.
                    revision.fecha_prevista = (
                        fecha_primera_revision
                    )
                    revision.metodo = metodo_revision

                elif fecha_primera_revision is not None:
                    # Se incorpora la primera revisión
                    # a un contrato que todavía no tenía ninguna.
                    try:
                        nueva_revision = crear_revision_renta(
                            contrato=contrato,
                            fecha_prevista=fecha_primera_revision,
                            metodo=metodo_revision,
                        )
                    except RevisionRentaError as exc:
                        raise ContratoError(str(exc)) from exc

                    session.add(nueva_revision)

                _reemplazar_titulares(
                    session,
                    contrato,
                    titulares_resueltos,
                )

    except LookupError:
        return "Contrato no encontrado.", 404

    except ContratoError as exc:
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            if contrato is None:
                return "Contrato no encontrado.", 404

            return (
                _render_formulario_contrato(
                    session,
                    titulo="Editar contrato",
                    datos=request.form,
                    error=str(exc),
                    contrato=contrato,
                ),
                400,
            )

    return redirect(
        url_for("contratos.listar_contratos")
    )


@bp.route("/<int:contrato_id>/finalizar", methods=["GET", "POST"])
def finalizar_contrato(contrato_id: int):
    """Permite finalizar un contrato indicando su fecha de fin."""
    session_factory = get_session_factory()

    if request.method == "GET":
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            if contrato is None:
                return "Contrato no encontrado.", 404

            return _render_finalizar_contrato(
                contrato=contrato,
                error=None,
            )

    try:
        fecha_fin = texto_a_fecha(request.form["fecha_fin"])
    except (KeyError, ValueError) as exc:
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            if contrato is None:
                return "Contrato no encontrado.", 404

            return (
                _render_finalizar_contrato(
                    contrato=contrato,
                    error=str(exc),
                ),
                400,
            )

    try:
        with session_factory() as session:
            with session.begin():
                contrato = session.get(Contrato, contrato_id)

                if contrato is None:
                    raise LookupError

                validar_fecha_fin_contrato(
                    contrato=contrato,
                    fecha_inicio=contrato.fecha_inicio,
                    fecha_fin=fecha_fin,
                )

                validar_solapamiento_contratos(
                    inmueble=contrato.inmueble,
                    fecha_inicio=contrato.fecha_inicio,
                    fecha_fin=fecha_fin,
                    excluir_id=contrato.id,
                )

                contrato.fecha_fin = fecha_fin

    except LookupError:
        return "Contrato no encontrado.", 404

    except ContratoError as exc:
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            return (
                _render_finalizar_contrato(
                    contrato=contrato,
                    error=str(exc),
                ),
                400,
            )

    return redirect(
        url_for("contratos.listar_contratos")
    )


@bp.get("/<int:contrato_id>/anexo")
def seleccionar_tipo_anexo(contrato_id: int):
    """Permite elegir el tipo de anexo que se desea añadir."""
    session_factory = get_session_factory()

    with session_factory() as session:
        contrato = session.get(Contrato, contrato_id)

        if contrato is None:
            return "Contrato no encontrado.", 404

        return render_template(
            "contratos/anexo_seleccion.html",
            contrato=contrato,
            database_name=get_database_name(),
        )


@bp.route(
    "/<int:contrato_id>/anexo/carencia",
    methods=["GET", "POST"],
)
def formulario_anexo_carencia(contrato_id: int):
    """Permite crear un anexo que establece un período de carencia."""

    session_factory = get_session_factory()

    if request.method == "GET":
        with session_factory() as session:
            contrato = session.get(
                Contrato,
                contrato_id,
            )

            if contrato is None:
                return "Contrato no encontrado.", 404

            return _render_anexo_carencia(
                contrato=contrato,
                datos={},
                error=None,
            )

    try:
        numero = _numero_anexo_formulario()
        fecha = texto_a_fecha(
            request.form["fecha"]
        )
        fecha_desde = texto_a_fecha(
            request.form["fecha_desde"]
        )
        fecha_hasta = texto_a_fecha(
            request.form["fecha_hasta"]
        )

    except (KeyError, ValueError) as exc:
        with session_factory() as session:
            contrato = session.get(
                Contrato,
                contrato_id,
            )

            if contrato is None:
                return "Contrato no encontrado.", 404

            return (
                _render_anexo_carencia(
                    contrato=contrato,
                    datos=request.form,
                    error=str(exc),
                ),
                400,
            )

    try:
        with session_factory() as session:
            with session.begin():
                contrato = session.get(
                    Contrato,
                    contrato_id,
                )

                if contrato is None:
                    raise LookupError

                anexo = crear_anexo_carencia(
                    contrato=contrato,
                    numero=numero,
                    fecha=fecha,
                    fecha_desde=fecha_desde,
                    fecha_hasta=fecha_hasta,
                    descripcion=(
                        request.form.get(
                            "descripcion",
                            "",
                        ).strip()
                        or None
                    ),
                )

                session.add(anexo)

    except LookupError:
        return "Contrato no encontrado.", 404

    except ContratoError as exc:
        with session_factory() as session:
            contrato = session.get(
                Contrato,
                contrato_id,
            )

            return (
                _render_anexo_carencia(
                    contrato=contrato,
                    datos=request.form,
                    error=str(exc),
                ),
                400,
            )

    return redirect(
        url_for("contratos.listar_contratos")
    )


@bp.route(
    "/<int:contrato_id>/anexo/prorroga",
    methods=["GET", "POST"],
)
def formulario_anexo_prorroga(contrato_id: int):
    """Permite crear un anexo de prórroga."""
    session_factory = get_session_factory()

    if request.method == "GET":
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            if contrato is None:
                return "Contrato no encontrado.", 404

            return _render_anexo_prorroga(
                contrato=contrato,
                datos={},
                error=None,
            )

    try:
        numero = _numero_anexo_formulario()
        fecha = texto_a_fecha(request.form["fecha"])
        nueva_fecha_vencimiento = texto_a_fecha(
            request.form["nueva_fecha_vencimiento"]
        )
    except (KeyError, ValueError) as exc:
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            if contrato is None:
                return "Contrato no encontrado.", 404

            return (
                _render_anexo_prorroga(
                    contrato=contrato,
                    datos=request.form,
                    error=str(exc),
                ),
                400,
            )

    try:
        with session_factory() as session:
            with session.begin():
                contrato = session.get(Contrato, contrato_id)

                if contrato is None:
                    raise LookupError

                anexo = crear_anexo_prorroga(
                    contrato=contrato,
                    numero=numero,
                    fecha=fecha,
                    nueva_fecha_vencimiento=nueva_fecha_vencimiento,
                    descripcion=(
                        request.form.get("descripcion", "").strip()
                        or None
                    ),
                )

                session.add(anexo)

    except LookupError:
        return "Contrato no encontrado.", 404

    except ContratoError as exc:
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            return (
                _render_anexo_prorroga(
                    contrato=contrato,
                    datos=request.form,
                    error=str(exc),
                ),
                400,
            )

    return redirect(
        url_for("contratos.listar_contratos")
    )


@bp.route(
    "/<int:contrato_id>/anexo/renta-permanente",
    methods=["GET", "POST"],
)
def formulario_anexo_renta_permanente(contrato_id: int):
    """Permite crear un anexo de cambio permanente de renta."""
    session_factory = get_session_factory()

    if request.method == "GET":
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            if contrato is None:
                return "Contrato no encontrado.", 404

            return _render_anexo_renta_permanente(
                contrato=contrato,
                datos={},
                error=None,
            )

    try:
        numero = _numero_anexo_formulario()
        fecha = texto_a_fecha(request.form["fecha"])
        fecha_desde = texto_a_fecha(request.form["fecha_desde"])
        importe = _importe_a_centimos(
            request.form["importe"]
        )

    except (KeyError, ValueError) as exc:
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            if contrato is None:
                return "Contrato no encontrado.", 404

            renta_actual = _renta_actual(contrato)

            return (
                _render_anexo_renta_permanente(
                    contrato=contrato,
                    datos=request.form,
                    error=str(exc),
                ),
                400,
            )

    try:
        with session_factory() as session:
            with session.begin():
                contrato = session.get(Contrato, contrato_id)

                if contrato is None:
                    raise LookupError

                anexo, renta = crear_anexo_renta_permanente(
                    contrato=contrato,
                    numero=numero,
                    fecha=fecha,
                    fecha_desde=fecha_desde,
                    importe=importe,
                    descripcion=(
                        request.form.get("descripcion", "").strip()
                        or None
                    ),
                )

                session.add(anexo)

    except LookupError:
        return "Contrato no encontrado.", 404

    except ContratoError as exc:
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            return (
                _render_anexo_renta_permanente(
                    contrato=contrato,
                    datos=request.form,
                    error=str(exc),
                ),
                400,
            )

    return redirect(
        url_for("contratos.listar_contratos")
    )


@bp.route(
    "/<int:contrato_id>/anexo/renta-temporal",
    methods=["GET", "POST"],
)
def formulario_anexo_renta_temporal(contrato_id: int):
    """Permite crear un anexo de cambio temporal de renta."""
    session_factory = get_session_factory()

    if request.method == "GET":
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            if contrato is None:
                return "Contrato no encontrado.", 404

            return _render_anexo_renta_temporal(
                contrato=contrato,
                datos={},
                error=None,
            )

    try:
        numero = _numero_anexo_formulario()
        fecha = texto_a_fecha(request.form["fecha"])
        fecha_desde = texto_a_fecha(request.form["fecha_desde"])
        fecha_hasta = texto_a_fecha(request.form["fecha_hasta"])

        tipo = request.form["tipo"]

        if tipo == "REDUCCION_PORCENTUAL":
            valor = _porcentaje_a_entero(
                request.form["valor"]
            )
        else:
            valor = _importe_a_centimos(
                request.form["valor"]
            )

    except (KeyError, ValueError) as exc:
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            if contrato is None:
                return "Contrato no encontrado.", 404

            return (
                _render_anexo_renta_temporal(
                    contrato=contrato,
                    datos=request.form,
                    error=str(exc),
                ),
                400,
            )

    try:
        with session_factory() as session:
            with session.begin():
                contrato = session.get(Contrato, contrato_id)

                if contrato is None:
                    raise LookupError

                anexo, ajuste = crear_anexo_renta_temporal(
                    contrato=contrato,
                    numero=numero,
                    fecha=fecha,
                    fecha_desde=fecha_desde,
                    fecha_hasta=fecha_hasta,
                    tipo=tipo,
                    valor=valor,
                    descripcion=(
                        request.form.get("descripcion", "").strip()
                        or None
                    ),
                )

                session.add(anexo)

    except LookupError:
        return "Contrato no encontrado.", 404

    except ContratoError as exc:
        with session_factory() as session:
            contrato = session.get(Contrato, contrato_id)

            return (
                _render_anexo_renta_temporal(
                    contrato=contrato,
                    datos=request.form,
                    error=str(exc),
                ),
                400,
            )

    return redirect(
        url_for("contratos.listar_contratos")
    )


@bp.get("/<int:contrato_id>/anexos")
def historico_anexos(contrato_id: int):
    """Muestra el histórico de anexos de un contrato."""
    session_factory = get_session_factory()

    with session_factory() as session:
        contrato = session.get(Contrato, contrato_id)

        if contrato is None:
            return "Contrato no encontrado.", 404

        anexos = sorted(
            contrato.anexos,
            key=lambda anexo: (
                anexo.fecha,
                anexo.id or 0,
            ),
        )

        return render_template(
            "contratos/anexos.html",
            contrato=contrato,
            anexos=anexos,
            database_name=get_database_name(),
        )


@bp.get("/situacion")
def situacion_contrato():
    """Muestra la situación económica de un contrato en un período."""

    hoy = date.today()

    inmueble_id = request.args.get(
        "inmueble_id",
        default=None,
        type=int,
    )

    contrato_id = request.args.get(
        "contrato_id",
        default=None,
        type=int,
    )

    fecha_desde_texto = request.args.get(
        "fecha_desde",
        "",
    ).strip()

    try:
        fecha_hasta = _fecha_hasta_consulta(hoy)

        fecha_desde = (
            texto_a_fecha(fecha_desde_texto)
            if fecha_desde_texto
            else date(fecha_hasta.year, 1, 1)
        )

    except ValueError as exc:
        return str(exc), 400

    if fecha_desde > fecha_hasta:
        return (
            "La fecha inicial no puede ser posterior a la final.",
            400,
        )

    session_factory = get_session_factory()

    with session_factory() as session:
        inmuebles = session.scalars(
            select(Inmueble)
            .where(Inmueble.tipo != "T")
            .order_by(Inmueble.referencia)
        ).all()


        # Ofrecer únicamente los contratos que estuvieron
        # vigentes en algún momento del período seleccionado.
        consulta_contratos = (
            select(Contrato)
            .where(
                Contrato.fecha_inicio <= fecha_hasta,
                or_(
                    Contrato.fecha_fin.is_(None),
                    Contrato.fecha_fin >= fecha_desde,
                ),
            )
            .order_by(
                Contrato.fecha_inicio.desc(),
                Contrato.id.desc(),
            )
        )

        # Si se ha seleccionado un inmueble,
        # mostrar solo sus contratos vigentes.
        if inmueble_id is not None:
            if not any(
                inmueble.id == inmueble_id
                for inmueble in inmuebles
            ):
                return "Inmueble no encontrado.", 404

            consulta_contratos = consulta_contratos.where(
                Contrato.inmueble_id == inmueble_id
            )

        contratos = session.scalars(
            consulta_contratos
        ).all()

        # Sin contrato seleccionado, se muestra
        # únicamente el formulario de consulta.
        contrato = None
        situacion = None

        if contrato_id is not None:
            contrato = session.get(
                Contrato,
                contrato_id,
            )

            if contrato is None:
                return "Contrato no encontrado.", 404

            if (
                inmueble_id is not None
                and contrato.inmueble_id != inmueble_id
            ):
                return (
                    "El contrato no pertenece al inmueble "
                    "seleccionado.",
                    400,
                )

            # Se utiliza el servicio económico ya probado.
            situacion = calcular_situacion_contrato(
                session,
                contrato_id=contrato.id,
                fecha_desde=fecha_desde,
                fecha_hasta=fecha_hasta,
            )

        return render_template(
            "contratos/situacion.html",
            inmuebles=inmuebles,
            contratos=contratos,
            inmueble_id=inmueble_id,
            contrato_id=contrato_id,
            contrato=contrato,
            fecha_desde=fecha_a_texto(fecha_desde),
            fecha_hasta=fecha_a_texto(fecha_hasta),
            situacion=situacion,
            importe_a_texto=importe_a_texto,
            database_name=get_database_name(),
        )


@bp.get("/resumen")
def resumen_contratos():
    """Muestra el resumen económico hasta la fecha seleccionada."""

    hoy = date.today()

    try:
        fecha_hasta = _fecha_hasta_consulta(hoy)
    except ValueError as exc:
        return str(exc), 400

    ejercicio = fecha_hasta.year
    fecha_desde = date(ejercicio, 1, 1)

    session_factory = get_session_factory()

    with session_factory() as session:
        # Solo contratos comenzados y no finalizados
        # antes del ejercicio seleccionado.
        contratos = session.scalars(
            select(Contrato)
            .where(
                Contrato.fecha_inicio <= fecha_hasta,
                or_(
                    Contrato.fecha_fin.is_(None),
                    Contrato.fecha_fin >= fecha_desde,
                ),
            )
            .order_by(
                Contrato.fecha_inicio,
                Contrato.id,
            )
        ).all()

        filas = []

        total_a_ingresar = 0
        total_ingresado = 0
        saldo_pendiente = 0
        reembolsos_pendientes_total = 0

        for contrato in contratos:
            situacion = calcular_situacion_contrato(
                session,
                contrato_id=contrato.id,
                fecha_desde=fecha_desde,
                fecha_hasta=fecha_hasta,
            )

            gastos_pendientes = buscar_gastos_repercutibles_pendientes(
                session,
                contrato=contrato,
            )

            reembolsos_pendientes = sum(
                (
                    -gasto.imputacion.importe
                    if gasto.apunte.importe_negativo
                    else gasto.imputacion.importe
                )
                for gasto in gastos_pendientes
                if gasto.apunte.fecha <= fecha_hasta
            )

            # Vigente en la fecha de referencia:
            # se muestra aunque su saldo sea cero.
            vigente = (
                contrato.fecha_fin is None
                or contrato.fecha_fin >= fecha_hasta
            )

            # Los finalizados durante el ejercicio solo se muestran si conservan
            # saldo o reembolsos pendientes
            if (
                not vigente
                and situacion.saldo == 0
                and reembolsos_pendientes == 0
            ):
                continue

            filas.append(
                {
                    "contrato": contrato,
                    "total_a_ingresar": situacion.total_exigible,
                    "total_ingresado": situacion.total_cobrado,
                    "saldo_pendiente": situacion.saldo,
                    "reembolsos_pendientes": reembolsos_pendientes,
                }
            )

            total_a_ingresar += situacion.total_exigible
            total_ingresado += situacion.total_cobrado
            saldo_pendiente += situacion.saldo
            reembolsos_pendientes_total += reembolsos_pendientes

        # Agrupar por inmueble y ordenar los contratos
        # por fecha inicial.
        filas.sort(
            key=lambda fila: (
                fila["contrato"].inmueble.referencia,
                fila["contrato"].fecha_inicio,
                fila["contrato"].id,
            )
        )

        return render_template(
            "contratos/resumen.html",
            filas=filas,
            ejercicio=ejercicio,
            fecha_desde=fecha_a_texto(fecha_desde),
            fecha_hasta=fecha_a_texto(fecha_hasta),
            total_a_ingresar=total_a_ingresar,
            total_ingresado=total_ingresado,
            saldo_pendiente=saldo_pendiente,
            importe_a_texto=importe_a_texto,
            database_name=get_database_name(),
            reembolsos_pendientes_total=reembolsos_pendientes_total,
        )


"""Define las rutas web para preparar reembolsos de gastos."""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from flask import (
    Blueprint,
    redirect,
    render_template,
    request,
    url_for,
)

from contab.context import (
    get_database_name,
    get_session_factory,
)
from contab.contabilidad.services import (
    GastoRepercutiblePendiente,
    buscar_gastos_repercutibles_pendientes,
    consultar_gastos_repercutibles,
)
from contab.formato import (
    fecha_a_texto,
    importe_a_texto,
)
from contab.models import (
    ApunteContable,
    Contrato,
    ImputacionContrato,
    Inmueble,
    MovimientoPrevisto,
    SolicitudReembolso,
)
from contab.reembolsos.services import (
    ReembolsoError,
    SolicitudReembolsoPreparada,
    confirmar_solicitud_reembolso,
    preparar_eliminacion_solicitud_reembolso,
    preparar_gastos_asumidos,
    preparar_restauracion_gasto_asumido,
    preparar_solicitud_reembolso,
)


bp = Blueprint(
    "reembolsos",
    __name__,
    url_prefix="/reembolsos",
    template_folder="templates",
)


@dataclass(frozen=True)
class ReembolsosContratoPendientes:
    """Agrupa los gastos pendientes visibles de un contrato."""

    contrato: Contrato
    destinatario: str
    gastos: tuple[
        GastoRepercutiblePendiente,
        ...,
    ]


@dataclass(frozen=True)
class SolicitudReembolsoVisible:
    """Datos visibles de una solicitud enviada."""

    solicitud: SolicitudReembolso
    destinatario: str


@dataclass(frozen=True)
class GastoAsumidoVisible:
    """Datos visibles de un gasto asumido por el propietario."""

    imputacion: ImputacionContrato
    apunte: ApunteContable
    destinatario: str



def _destinatario_contrato(
    contrato: Contrato,
) -> str:
    """Obtiene los titulares del contrato como texto."""

    titulares = sorted(
        contrato.titulares,
        key=lambda titular: titular.orden,
    )

    return " / ".join(
        titular.inquilino.nombre
        for titular in titulares
    )


def _clave_origen(
    gasto: GastoRepercutiblePendiente,
) -> str:
    """Identifica el origen persistente de un gasto pendiente."""

    imputacion = gasto.imputacion

    if imputacion.apunte is not None:
        return f"A:{imputacion.apunte.id}"

    distribucion = (
        imputacion.distribucion_apunte
    )

    return f"D:{distribucion.id}"


def _seleccionar_gastos(
    pendientes: list[
        GastoRepercutiblePendiente
    ],
    origenes: list[str],
) -> list[GastoRepercutiblePendiente]:
    """Resuelve una selección contra los pendientes actuales."""

    por_origen = {
        _clave_origen(gasto): gasto
        for gasto in pendientes
    }

    seleccionados: list[
        GastoRepercutiblePendiente
    ] = []

    vistos: set[str] = set()

    for origen in origenes:
        if origen in vistos:
            raise ReembolsoError(
                "La selección contiene un gasto duplicado."
            )

        vistos.add(origen)

        gasto = por_origen.get(origen)

        if gasto is None:
            raise ReembolsoError(
                "Uno de los gastos seleccionados "
                "ya no está pendiente."
            )

        seleccionados.append(gasto)

    if not seleccionados:
        raise ReembolsoError(
            "Debe seleccionarse al menos un gasto."
        )

    return seleccionados


def _texto_linea(
    linea,
) -> str:
    """Explica una línea preparada de reembolso."""

    texto = (
        f"- {linea.concepto}, de "
        f"{importe_a_texto(linea.importe_total)} €."
    )

    prorrateo = linea.prorrateo_temporal

    if prorrateo is not None:
        if linea.importe_total < 0:
            explicacion = "Te corresponde una devolución por"
            signo = -1
        else:
            explicacion = "Te corresponde abonar"
            signo = 1

        importe_base = signo * prorrateo.importe_base
        importe_resultante = signo * prorrateo.importe_resultante

        texto += (
            f" {explicacion} "
            f"{prorrateo.dias_contrato} de los "
            f"{prorrateo.dias_totales} días, es decir: "
            f"{importe_a_texto(importe_base)}"
            f" × {prorrateo.dias_contrato}"
            f" / {prorrateo.dias_totales}"
            f" = {importe_a_texto(importe_resultante)} €."
        )

    return texto


def _texto_solicitud(
    solicitud: SolicitudReembolsoPreparada,
) -> str:
    """Genera el texto que puede copiarse al correo."""

    lineas = [
        _texto_linea(linea)
        for linea in solicitud.lineas
    ]

    total = solicitud.total

    if total > 0:
        texto_final = (
            "Total a abonar: "
            f"{importe_a_texto(total)} €."
        )

    elif total < 0:
        texto_final = (
            "Total a tu favor: "
            f"{importe_a_texto(abs(total))} €."
        )

    else:
        texto_final = (
            "Los importes se compensan íntegramente. "
            "No queda ninguna cantidad pendiente de "
            "abonar o devolver."
        )

    return "\n\n".join([
        *lineas,
        "",
        texto_final,
    ])


def _render_revision(
    *,
    solicitud: SolicitudReembolsoPreparada,
    origenes: list[str],
):
    """Muestra la revisión de una solicitud preparada."""

    return render_template(
        "reembolsos/revision.html",
        solicitud=solicitud,
        origenes=origenes,
        destinatario=_destinatario_contrato(
            solicitud.contrato
        ),
        database_name=get_database_name(),
        fecha_a_texto=fecha_a_texto,
        importe_a_texto=importe_a_texto,
        texto_copiable=_texto_solicitud(
            solicitud
        ),
    )


def _gastos_asumidos_visibles(
    session,
) -> list[GastoAsumidoVisible]:
    """Obtiene los gastos asumidos por el propietario."""

    imputaciones = session.scalars(
        select(ImputacionContrato).where(
            ImputacionContrato.asumido_por_propietario.is_(True)
        )
    ).all()

    gastos = []

    for imputacion in imputaciones:
        apunte = (
            imputacion.apunte
            if imputacion.apunte is not None
            else imputacion.distribucion_apunte.apunte
        )

        gastos.append(
            GastoAsumidoVisible(
                imputacion=imputacion,
                apunte=apunte,
                destinatario=_destinatario_contrato(
                    imputacion.contrato
                ),
            )
        )

    return sorted(
        gastos,
        key=lambda gasto: (
            gasto.apunte.fecha,
            gasto.imputacion.id,
        ),
        reverse=True,
    )




@bp.get("/")
def listar_pendientes():
    """Muestra los gastos pendientes agrupados por contrato."""

    session_factory = get_session_factory()

    with session_factory() as session:
        contratos = session.scalars(
            select(Contrato)
            .order_by(Contrato.id)
        ).all()

        consulta = consultar_gastos_repercutibles(
            session
        )

        grupos: list[
            ReembolsosContratoPendientes
        ] = []

        for contrato in contratos:
            gastos = consulta.pendientes_por_contrato.get(
                contrato.id, []
            )

            if not gastos:
                continue

            grupos.append(
                ReembolsosContratoPendientes(
                    contrato=contrato,
                    destinatario=(
                        _destinatario_contrato(
                            contrato
                        )
                    ),
                    gastos=tuple(gastos),
                )
            )

        solicitudes_candidatas = session.scalars(
            select(SolicitudReembolso)
            .outerjoin(
                SolicitudReembolso.movimiento_previsto
            )
            .where(
                MovimientoPrevisto.estado.in_(
                    (
                        "PENDIENTE",
                        "PARCIAL",
                        "CANCELADO",
                    )
                )
                | MovimientoPrevisto.id.is_(None)
            )
            .order_by(
                SolicitudReembolso.fecha_envio.desc(),
                SolicitudReembolso.id.desc(),
            )
        ).all()

        solicitudes_activas = [
            solicitud
            for solicitud in solicitudes_candidatas
            if (
                solicitud.movimiento_previsto is not None
                or (
                    solicitud.lineas
                    and solicitud.total == 0
                )
            )
        ]
        solicitudes = [
            SolicitudReembolsoVisible(
                solicitud=solicitud,
                destinatario=_destinatario_contrato(
                    solicitud.contrato
                ),
            )
            for solicitud in solicitudes_activas
        ]

        gastos_asumidos = _gastos_asumidos_visibles(
            session
        )

        anio_actual = date.today().year

        ejercicios = sorted(
            {anio_actual}
            | {
                gasto.apunte.fecha.year
                for gasto in gastos_asumidos
            },
            reverse=True,
        )

        ejercicio = request.args.get(
            "ejercicio",
            default=anio_actual,
            type=int,
        )

        if ejercicio not in ejercicios:
            ejercicio = anio_actual

        gastos_asumidos = [
            gasto
            for gasto in gastos_asumidos
            if gasto.apunte.fecha.year == ejercicio
        ]

        return render_template(
            "reembolsos/pendientes.html",
            grupos=grupos,
            conflictos=consulta.conflictos,
            solicitudes=solicitudes,
            database_name=get_database_name(),
            fecha_a_texto=fecha_a_texto,
            importe_a_texto=importe_a_texto,
            clave_origen=_clave_origen,
            gastos_asumidos=gastos_asumidos,
            ejercicios=ejercicios,
            ejercicio=ejercicio,
        )


@bp.get("/historico")
def historico_reembolsos():
    """Consulta las solicitudes enviadas en un ejercicio."""

    anio_actual = date.today().year

    ejercicio_texto = request.args.get(
        "ejercicio", ""
    ).strip()

    inmueble_texto = request.args.get(
        "inmueble_id", ""
    ).strip()

    contrato_texto = request.args.get(
        "contrato_id", ""
    ).strip()

    try:
        ejercicio = (
            int(ejercicio_texto)
            if ejercicio_texto
            else anio_actual
        )

        inmueble_id = (
            int(inmueble_texto)
            if inmueble_texto
            else None
        )

        contrato_id = (
            int(contrato_texto)
            if contrato_texto
            else None
        )

    except ValueError:
        return "Los filtros seleccionados no son válidos.", 400

    if not 1 <= ejercicio <= 9999:
        return "El ejercicio no es válido.", 400

    session_factory = get_session_factory()

    with session_factory() as session:
        fechas_solicitudes = session.scalars(
            select(SolicitudReembolso.fecha_envio)
            .distinct()
        ).all()

        ejercicios = sorted(
            {anio_actual, ejercicio}
            | {
                fecha.year
                for fecha in fechas_solicitudes
            },
            reverse=True,
        )

        inmuebles = session.scalars(
            select(Inmueble)
            .where(Inmueble.tipo != "T")
            .order_by(Inmueble.referencia)
        ).all()

        if inmueble_id is not None:
            if not any(
                inmueble.id == inmueble_id
                for inmueble in inmuebles
            ):
                return "Inmueble no encontrado.", 404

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

        consulta_contratos = (
            select(Contrato)
            .join(Contrato.inmueble)
            .order_by(
                Inmueble.referencia,
                Contrato.fecha_inicio.desc(),
                Contrato.id.desc(),
            )
        )

        if inmueble_id is not None:
            consulta_contratos = consulta_contratos.where(
                Contrato.inmueble_id == inmueble_id
            )

        contratos = session.scalars(
            consulta_contratos
        ).all()

        destinatarios = {
            contrato.id: _destinatario_contrato(contrato)
            for contrato in contratos
        }

        consulta = (
            select(SolicitudReembolso)
            .join(SolicitudReembolso.contrato)
            .where(
                SolicitudReembolso.fecha_envio
                >= date(ejercicio, 1, 1),
                SolicitudReembolso.fecha_envio
                <= date(ejercicio, 12, 31),
            )
            .order_by(
                SolicitudReembolso.fecha_envio.desc(),
                SolicitudReembolso.id.desc(),
            )
        )

        if inmueble_id is not None:
            consulta = consulta.where(
                Contrato.inmueble_id == inmueble_id
            )

        if contrato_id is not None:
            consulta = consulta.where(
                SolicitudReembolso.contrato_id == contrato_id
            )

        solicitudes = session.scalars(consulta).all()

        return render_template(
            "reembolsos/historico.html",
            solicitudes=solicitudes,
            inmuebles=inmuebles,
            contratos=contratos,
            destinatarios=destinatarios,
            ejercicios=ejercicios,
            ejercicio=ejercicio,
            inmueble_id=inmueble_id,
            contrato_id=contrato_id,
            fecha_a_texto=fecha_a_texto,
            importe_a_texto=importe_a_texto,
            database_name=get_database_name(),
        )


@bp.post("/<int:contrato_id>/preparar")
def revisar_solicitud(
    contrato_id: int,
):
    """Prepara una solicitud sin persistirla."""

    origenes = request.form.getlist(
        "origen"
    )

    session_factory = get_session_factory()

    try:
        with session_factory() as session:
            contrato = session.get(
                Contrato,
                contrato_id,
            )

            if contrato is None:
                return "Contrato no encontrado.", 404

            pendientes = (
                buscar_gastos_repercutibles_pendientes(
                    session,
                    contrato=contrato,
                )
            )

            seleccionados = _seleccionar_gastos(
                pendientes,
                origenes,
            )

            solicitud = (
                preparar_solicitud_reembolso(
                    contrato=contrato,
                    gastos=seleccionados,
                )
            )

            return _render_revision(
                solicitud=solicitud,
                origenes=origenes,
            )

    except ReembolsoError as exc:
        return str(exc), 400


@bp.post("/<int:contrato_id>/enviar")
def marcar_como_enviado(
    contrato_id: int,
):
    """Confirma que una solicitud de reembolso ha sido enviada."""

    origenes = request.form.getlist(
        "origen"
    )

    session_factory = get_session_factory()

    try:
        with session_factory() as session:
            with session.begin():
                contrato = session.get(
                    Contrato,
                    contrato_id,
                )

                if contrato is None:
                    return (
                        "Contrato no encontrado.",
                        404,
                    )

                pendientes = (
                    buscar_gastos_repercutibles_pendientes(
                        session,
                        contrato=contrato,
                    )
                )

                seleccionados = _seleccionar_gastos(
                    pendientes,
                    origenes,
                )

                preparada = (
                    preparar_solicitud_reembolso(
                        contrato=contrato,
                        gastos=seleccionados,
                    )
                )

                confirmacion = (
                    confirmar_solicitud_reembolso(
                        preparada=preparada,
                        fecha_envio=date.today(),
                    )
                )

                session.add(confirmacion.solicitud)
                session.add_all(confirmacion.imputaciones)

                if confirmacion.movimiento is not None:
                    session.add(confirmacion.movimiento)

    except ReembolsoError as exc:
        return str(exc), 400

    return redirect(
        url_for(
            "reembolsos.listar_pendientes"
        )
    )


@bp.post("/<int:contrato_id>/asumir")
def asumir_gastos(
    contrato_id: int,
):
    """Registra los gastos asumidos por el propietario."""

    origenes = request.form.getlist(
        "origen"
    )

    session_factory = get_session_factory()

    try:
        with session_factory() as session:
            with session.begin():
                contrato = session.get(
                    Contrato,
                    contrato_id,
                )

                if contrato is None:
                    return (
                        "Contrato no encontrado.",
                        404,
                    )

                pendientes = (
                    buscar_gastos_repercutibles_pendientes(
                        session,
                        contrato=contrato,
                    )
                )

                seleccionados = _seleccionar_gastos(
                    pendientes,
                    origenes,
                )

                imputaciones = preparar_gastos_asumidos(
                    contrato=contrato,
                    gastos=seleccionados,
                )

                session.add_all(imputaciones)

    except ReembolsoError as exc:
        return str(exc), 400

    return redirect(
        url_for(
            "reembolsos.listar_pendientes"
        )
    )


@bp.post("/<int:imputacion_id>/restaurar")
def restaurar_gasto_asumido(
    imputacion_id: int,
):
    """Restaura como pendiente un gasto asumido por el propietario."""

    ejercicio = request.form.get(
        "ejercicio",
        type=int,
    )

    session_factory = get_session_factory()

    try:
        with session_factory() as session:
            with session.begin():
                imputacion = session.get(
                    ImputacionContrato,
                    imputacion_id,
                )

                if imputacion is None:
                    return (
                        "Imputación no encontrada.",
                        404,
                    )

                restaurada = (
                    preparar_restauracion_gasto_asumido(
                        imputacion
                    )
                )

                session.delete(restaurada)

    except ReembolsoError as exc:
        return str(exc), 400

    return redirect(
        url_for(
            "reembolsos.listar_pendientes",
            ejercicio=ejercicio,
        )
    )


@bp.post("/<int:solicitud_id>/eliminar")
def eliminar_solicitud_reembolso(
    solicitud_id: int,
):
    """Elimina una solicitud reversible y restaura sus gastos pendientes."""

    session_factory = get_session_factory()

    try:
        with session_factory() as session:
            with session.begin():
                solicitud = session.get(
                    SolicitudReembolso,
                    solicitud_id,
                )

                if solicitud is None:
                    return (
                        "Solicitud de reembolso no encontrada.",
                        404,
                    )

                eliminacion = (
                    preparar_eliminacion_solicitud_reembolso(
                        solicitud
                    )
                )

                if eliminacion.movimiento is not None:
                    session.delete(
                        eliminacion.movimiento
                    )

                for linea in eliminacion.lineas:
                    session.delete(
                        linea
                    )

                for imputacion in eliminacion.imputaciones:
                    session.delete(
                        imputacion
                    )

                session.delete(
                    eliminacion.solicitud
                )

    except ReembolsoError as exc:
        return str(exc), 400

    return redirect(
        url_for(
            "reembolsos.listar_pendientes"
        )
    )



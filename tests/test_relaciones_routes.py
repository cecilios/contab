
"""Pruebas de consulta y navegación de relaciones contables."""

import pytest
import re

from datetime import date
from html import unescape
from sqlalchemy import select

from contab.app import create_app
from contab.database import Base
from contab.models import (
    ApunteContable,
    Conciliacion,
    Contrato,
    ContratoInquilino,
    DistribucionApunte,
    Factura,
    ImputacionContrato,
    Inmueble,
    Inquilino,
    MovimientoBancario,
    MovimientoPrevisto,
    SolicitudReembolso,
    SolicitudReembolsoLinea,
)
from contab.conciliacion.services import deshacer_asociacion_bancaria



def _sesiones_relaciones(client):
    return client.application.extensions[
        "contab_databases"
    ]["test"]


def _buscar_id_relaciones(client, modelo, campo, valor):
    with _sesiones_relaciones(client)() as session:
        identificador = session.scalar(
            select(modelo.id).where(
                getattr(modelo, campo) == valor
            )
        )
        assert identificador is not None
        return identificador


def _fila_reparto(html, atributo, identificador):
    """Localiza una fila de la tabla de reparto."""

    coincidencia = re.search(
        rf'<tr[^>]*data-reparto-{atributo}="{identificador}"'
        rf'[^>]*>(.*?)</tr>',
        html,
        re.DOTALL,
    )

    assert coincidencia is not None

    return coincidencia.group(1)


def _celdas_reparto(fila):
    """Obtiene el texto visible de las celdas de una fila."""

    celdas = re.findall(
        r"<td[^>]*>(.*?)</td>",
        fila,
        re.DOTALL,
    )

    return [
        " ".join(
            unescape(
                re.sub(r"<[^>]+>", "", celda)
            ).split()
        )
        for celda in celdas
    ]


def _crear_contrato_reparto(
    session,
    inmueble,
    fecha_inicio,
    fecha_fin=None,
):
    """Registra un contrato para las pruebas de reparto."""

    contrato = Contrato(
        inmueble=inmueble,
        fecha_inicio=fecha_inicio,
        fecha_fin=fecha_fin,
        fecha_vencimiento=(
            fecha_fin
            if fecha_fin is not None
            else date(2031, 12, 31)
        ),
        fecha_inicio_facturacion=fecha_inicio.replace(day=1),
        genera_factura=False,
        fianza=0,
        direccion_facturacion="Dirección de prueba",
        poblacion_facturacion="Madrid",
        provincia_facturacion="Madrid",
        concepto_factura="Alquiler",
    )

    # La fecha de inicio de facturación no puede
    # ser anterior al comienzo del contrato.
    if fecha_inicio.day != 1:
        contrato.fecha_inicio_facturacion = (
            fecha_inicio.replace(
                year=fecha_inicio.year + 1,
                month=1,
                day=1,
            )
            if fecha_inicio.month == 12
            else fecha_inicio.replace(
                month=fecha_inicio.month + 1,
                day=1,
            )
        )

    session.add(contrato)
    session.flush()

    return contrato




@pytest.fixture
def escenario():
    """Dos previstos comparten un bancario; uno tiene otro cobro."""

    app = create_app(
        databases={"test": "sqlite:///:memory:"},
        secret_key="test-secret-key",
    )
    session_factory = app.extensions["contab_databases"]["test"]
    engine = session_factory.kw["bind"]
    Base.metadata.create_all(engine)

    with session_factory() as session:
        inmueble = Inmueble(
            referencia="LOCAL-REL",
            codigo_facturacion="REL",
            tipo="L",
            descripcion="Local de relaciones",
            direccion="Calle de prueba",
            poblacion="Madrid",
            provincia="Madrid",
            porcentaje_titular=10000,
            tipo_derecho="PLENA_PROPIEDAD",
            porcentaje_derecho=10000,
            fecha_adquisicion=date(2020, 1, 1),
            tipo_adquisicion="ONEROSA",
            importe_adquisicion=0,
            gastos_adquisicion=0,
        )

        def apunte(concepto, importe):
            return ApunteContable(
                inmueble=inmueble,
                fecha=date(2026, 11, 1),
                naturaleza="INGRESO",
                categoria="ING_ALQUILERES",
                concepto=concepto,
                tratamiento="CONTABILIZAR",
                base=importe,
                iva_importe=0,
                retencion_importe=0,
                total=importe,
            )

        apunte_a = apunte("APUNTE RELACIONES A", 100000)
        apunte_b = apunte("APUNTE RELACIONES B", 50000)

        def factura(apunte, secuencia):
            contrato = Contrato(
                inmueble=inmueble,
                fecha_inicio=date(2025, 1, 1),
                fecha_vencimiento=date(2030, 12, 31),
                genera_factura=True,
                fecha_inicio_facturacion=date(2025, 1, 1),
                fianza=0,
                iva_porcentaje=0,
                retencion_porcentaje=0,
                direccion_facturacion="Calle de prueba",
                poblacion_facturacion="Madrid",
                provincia_facturacion="Madrid",
                concepto_factura="Alquiler",
            )

            return Factura(
                contrato=contrato,
                apunte_contable=apunte,
                numero_secuencia=secuencia,
                anio=2026,
                numero_factura=f"{secuencia:02d}/2026REL",
                referencia_inmueble=inmueble.referencia,
                descripcion_inmueble=inmueble.descripcion,
                direccion_facturacion=contrato.direccion_facturacion,
                poblacion_facturacion=contrato.poblacion_facturacion,
                provincia_facturacion=contrato.provincia_facturacion,
                fecha_emision=date(2026, 11, 1),
                periodo=date(2026, 11, 1),
                base=apunte.base,
                iva_porcentaje=0,
                iva_importe=0,
                retencion_porcentaje=0,
                retencion_importe=0,
                total=apunte.total,
                estado="EMITIDA",
            )


        factura_a = factura(apunte_a, 1)
        factura_b = factura(apunte_b, 2)

        previsto_a = MovimientoPrevisto(
            inmueble=inmueble,
            apunte=apunte_a,
            naturaleza="INGRESO",
            concepto="PREVISTO RELACIONES A",
            importe_esperado=100000,
            estado="CONCILIADO",
        )
        previsto_b = MovimientoPrevisto(
            inmueble=inmueble,
            apunte=apunte_b,
            naturaleza="INGRESO",
            concepto="PREVISTO RELACIONES B",
            importe_esperado=50000,
            estado="CONCILIADO",
        )

        bancario_compartido = MovimientoBancario(
            fecha=date(2026, 11, 12),
            naturaleza="INGRESO",
            importe=130000,
            tipo_original="TRANSFERENCIA",
            descripcion_original="BANCARIO COMPARTIDO RELACIONES",
            huella_importacion="relaciones-compartido",
            estado="CONCILIADO",
        )
        bancario_adicional = MovimientoBancario(
            fecha=date(2026, 11, 13),
            naturaleza="INGRESO",
            importe=20000,
            tipo_original="TRANSFERENCIA",
            descripcion_original="BANCARIO ADICIONAL RELACIONES",
            huella_importacion="relaciones-adicional",
            estado="CONCILIADO",
        )

        apunte_manual = ApunteContable(
            inmueble=inmueble,
            fecha=date(2026, 11, 1),
            naturaleza="INGRESO",
            categoria="ING_OTRAS_RENTAS",
            concepto="Origen cobro manual",
            tratamiento="CONTABILIZAR",
            base=30000,
            iva_importe=0,
            retencion_importe=0,
            total=30000,
        )

        apunte_pendiente = ApunteContable(
            inmueble=inmueble,
            fecha=date(2026, 11, 1),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Origen gasto pendiente",
            tratamiento="CONTABILIZAR",
            base=40000,
            iva_importe=0,
            retencion_importe=0,
            total=40000,
        )

        previsto_manual = MovimientoPrevisto(
            inmueble=inmueble,
            naturaleza="INGRESO",
            concepto="PREVISTO MANUAL RELACIONES",
            importe_esperado=30000,
            estado="CONCILIADO",
            metodo_conciliacion="MANUAL",
            notas="Cobro comprobado externamente",
            apunte=apunte_manual,
        )
        previsto_pendiente = MovimientoPrevisto(
            inmueble=inmueble,
            naturaleza="GASTO",
            concepto="PREVISTO PENDIENTE RELACIONES",
            importe_esperado=40000,
            estado="PENDIENTE",
            apunte=apunte_pendiente,
        )

        session.add_all([
            previsto_a,
            previsto_b,
            bancario_compartido,
            bancario_adicional,
            previsto_manual,
            previsto_pendiente,
            factura_a,
            factura_b,
        ])
        session.flush()

        session.add_all([
            Conciliacion(
                movimiento_previsto=previsto_a,
                movimiento_bancario=bancario_compartido,
                importe_asociado=80000,
            ),
            Conciliacion(
                movimiento_previsto=previsto_b,
                movimiento_bancario=bancario_compartido,
                importe_asociado=50000,
            ),
            Conciliacion(
                movimiento_previsto=previsto_a,
                movimiento_bancario=bancario_adicional,
                importe_asociado=20000,
            ),
        ])
        session.flush()

        ids = {
            "apunte_a": apunte_a.id,
            "apunte_b": apunte_b.id,
            "previsto_a": previsto_a.id,
            "previsto_b": previsto_b.id,
            "bancario_compartido": bancario_compartido.id,
            "bancario_adicional": bancario_adicional.id,
            "previsto_manual": previsto_manual.id,
            "previsto_pendiente": previsto_pendiente.id,
        }
        session.commit()

    client = app.test_client()
    client.post("/", data={"database": "test"})

    yield client, ids

    engine.dispose()


@pytest.fixture
def escenario_reembolso(escenario, request):
    """Prepara una solicitud con gastos directos y distribuidos."""

    client, _ = escenario

    caso = getattr(request, "param", "CONCILIADO")

    importe_directo = {
        "CERO": 4000,
        "NEGATIVO": 5000,
    }.get(caso, 3000)

    negativo = caso in {"CERO", "NEGATIVO"}

    with _sesiones_relaciones(client)() as session:

        def crear_inmueble(
            referencia,
            tipo,
            padre=None,
            participacion=10000,
        ):
            propiedad = (
                {
                    "porcentaje_titular": 10000,
                    "tipo_derecho": "PLENA_PROPIEDAD",
                    "porcentaje_derecho": 10000,
                    "fecha_adquisicion": date(2020, 1, 1),
                    "tipo_adquisicion": "ONEROSA",
                    "importe_adquisicion": 0,
                    "gastos_adquisicion": 0,
                }
                if padre is None
                else {}
            )

            return Inmueble(
                referencia=referencia,
                tipo=tipo,
                codigo_facturacion=referencia,
                descripcion=referencia,
                direccion="Dirección de prueba",
                poblacion="Madrid",
                provincia="Madrid",
                inmueble_padre=padre,
                participacion=participacion,
                **propiedad,
            )

        padre = crear_inmueble("PADRE-RE", "T")
        local = crear_inmueble(
            "LOCAL-RE",
            "L",
            padre,
            4000,
        )
        otro_local = crear_inmueble(
            "OTRO-LOCAL-RE",
            "L",
            padre,
            6000,
        )

        contrato = Contrato(
            inmueble=local,
            fecha_inicio=date(2026, 10, 1),
            fecha_vencimiento=date(2031, 9, 30),
            fecha_inicio_facturacion=date(2026, 10, 1),
            genera_factura=False,
            fianza=0,
            direccion_facturacion="Dirección de prueba",
            poblacion_facturacion="Madrid",
            provincia_facturacion="Madrid",
            concepto_factura="Alquiler",
        )

        inquilino = Inquilino(
            nombre="Inquilino de reembolso",
            nif="12345678Z",
        )

        contrato.titulares.append(
            ContratoInquilino(
                inquilino=inquilino,
                orden=1,
            )
        )

        apunte_directo = ApunteContable(
            inmueble=local,
            fecha=date(2026, 11, 5),
            naturaleza="GASTO",
            categoria="GAS_AGUA",
            concepto="Agua del local",
            tratamiento="REPERCUTIR",
            criterio_reparto="FECHA",
            importe_negativo=negativo,
            base=importe_directo,
            iva_importe=0,
            retencion_importe=0,
            total=importe_directo,
        )

        apunte_comun = ApunteContable(
            inmueble=padre,
            fecha=date(2026, 11, 6),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Tasa de residuos del inmueble",
            tratamiento="REPERCUTIR",
            criterio_reparto="FECHA",
            base=10000,
            iva_importe=0,
            retencion_importe=0,
            total=10000,
        )

        distribucion = DistribucionApunte(
            apunte=apunte_comun,
            inmueble=local,
            participacion=4000,
            base=4000,
            iva_importe=0,
            retencion_importe=0,
            total=4000,
        )

        otra_distribucion = DistribucionApunte(
            apunte=apunte_comun,
            inmueble=otro_local,
            participacion=6000,
            base=6000,
            iva_importe=0,
            retencion_importe=0,
            total=6000,
        )

        imputacion_directa = ImputacionContrato(
            apunte=apunte_directo,
            contrato=contrato,
            base=importe_directo,
            iva_importe=0,
            retencion_importe=0,
            importe=importe_directo,
        )

        imputacion_distribuida = ImputacionContrato(
            distribucion_apunte=distribucion,
            contrato=contrato,
            base=4000,
            iva_importe=0,
            retencion_importe=0,
            importe=4000,
        )

        solicitud = SolicitudReembolso(
            contrato=contrato,
            fecha_envio=date(2026, 11, 15),
        )

        solicitud.lineas.extend([
            SolicitudReembolsoLinea(
                apunte=apunte_directo,
                concepto="Agua incluida en la solicitud",
                importe=importe_directo,
            ),
            SolicitudReembolsoLinea(
                distribucion_apunte=distribucion,
                concepto="Tasa incluida en la solicitud",
                importe=4000,
            ),
        ])

        # El pago al proveedor es independiente del reembolso.
        pago_proveedor = MovimientoPrevisto(
            inmueble=padre,
            apunte=apunte_comun,
            naturaleza="GASTO",
            concepto="PAGO PROVEEDOR INDEPENDIENTE",
            importe_esperado=10000,
        )

        session.add_all([
            solicitud,
            imputacion_directa,
            imputacion_distribuida,
            otra_distribucion,
            pago_proveedor,
        ])

        previsto = None
        asociaciones = []

        if solicitud.total != 0:
            estado = (
                "CONCILIADO"
                if caso == "MANUAL"
                else "PENDIENTE"
                if caso == "NEGATIVO"
                else caso
            )

            previsto = MovimientoPrevisto(
                inmueble=local,
                contrato=contrato,
                solicitud_reembolso=solicitud,
                naturaleza=(
                    "INGRESO"
                    if solicitud.total > 0
                    else "GASTO"
                ),
                concepto="PREVISTO DEL REEMBOLSO",
                importe_esperado=abs(solicitud.total),
                estado=estado,
                metodo_conciliacion=(
                    "MANUAL"
                    if caso == "MANUAL"
                    else None
                ),
                notas=(
                    "Reembolso cobrado fuera del banco"
                    if caso == "MANUAL"
                    else None
                ),
            )

            session.add(previsto)

            importes = {
                "CONCILIADO": [2500, 4500],
                "PARCIAL": [2500],
            }.get(caso, [])

            for numero, importe in enumerate(
                importes,
                start=1,
            ):
                bancario = MovimientoBancario(
                    fecha=date(2026, 11, 20),
                    naturaleza="INGRESO",
                    importe=importe,
                    tipo_original="TRANSFERENCIA",
                    descripcion_original=(
                        f"BANCARIO REEMBOLSO {numero}"
                    ),
                    huella_importacion=(
                        f"bancario-reembolso-{numero}"
                    ),
                    estado="CONCILIADO",
                )

                asociacion = Conciliacion(
                    movimiento_previsto=previsto,
                    movimiento_bancario=bancario,
                    importe_asociado=importe,
                )

                asociaciones.append(asociacion)
                session.add(asociacion)

        session.flush()

        ids = {
            "solicitud": solicitud.id,
            "contrato": contrato.id,
            "apunte_directo": apunte_directo.id,
            "apunte_comun": apunte_comun.id,
            "distribucion": distribucion.id,
            "imputaciones": [
                imputacion_directa.id,
                imputacion_distribuida.id,
            ],
            "lineas": [
                linea.id
                for linea in solicitud.lineas
            ],
            "previsto": (
                previsto.id
                if previsto is not None
                else None
            ),
            "pago_proveedor": pago_proveedor.id,
            "asociaciones": [
                asociacion.id
                for asociacion in asociaciones
            ],
            "bancarios": [
                asociacion.movimiento_bancario.id
                for asociacion in asociaciones
            ],
        }

        session.commit()

    return client, ids





def test_relaciones_desde_bancario_muestra_todos_sus_previstos(
    escenario,
):
    client, ids = escenario

    response = client.get(
        f"/conciliacion/relaciones/bancario/"
        f"{ids['bancario_compartido']}"
    )

    assert response.status_code == 200
    assert "BANCARIO COMPARTIDO RELACIONES" in response.text
    assert "PREVISTO RELACIONES A" in response.text
    assert "PREVISTO RELACIONES B" in response.text
    assert "APUNTE RELACIONES A" in response.text
    assert "APUNTE RELACIONES B" in response.text

    # El otro bancario de A queda fuera de este recorrido.
    assert "BANCARIO ADICIONAL RELACIONES" in response.text
    assert "Otros movimientos bancarios asociados" in response.text

    # El bancario no se repite en las relaciones
    assert response.text.count(
        "BANCARIO COMPARTIDO RELACIONES"
    ) == 1


def test_relaciones_desde_previsto_no_expande_otros_previstos(
    escenario,
):
    client, ids = escenario

    response = client.get(
        f"/conciliacion/relaciones/previsto/"
        f"{ids['previsto_a']}"
    )

    assert response.status_code == 200
    assert "PREVISTO RELACIONES A" in response.text
    assert "APUNTE RELACIONES A" in response.text
    assert "BANCARIO COMPARTIDO RELACIONES" in response.text
    assert "BANCARIO ADICIONAL RELACIONES" in response.text

    assert "PREVISTO RELACIONES B" not in response.text
    assert "APUNTE RELACIONES B" not in response.text


def test_relaciones_desde_apunte_muestra_su_previsto_y_bancarios(
    escenario,
):
    client, ids = escenario

    response = client.get(
        f"/conciliacion/relaciones/apunte/"
        f"{ids['apunte_a']}"
    )

    assert response.status_code == 200
    assert "APUNTE RELACIONES A" in response.text
    assert "PREVISTO RELACIONES A" in response.text
    assert "BANCARIO COMPARTIDO RELACIONES" in response.text
    assert "BANCARIO ADICIONAL RELACIONES" in response.text

    assert "PREVISTO RELACIONES B" not in response.text
    assert "APUNTE RELACIONES B" not in response.text


@pytest.mark.parametrize(
    "tipo",
    ["apunte", "previsto", "bancario", "reembolso"],
)
def test_relaciones_inexistentes_devuelven_404(
    escenario,
    tipo,
):
    client, _ = escenario

    response = client.get(
        f"/conciliacion/relaciones/{tipo}/999999"
    )

    assert response.status_code == 404


def test_relaciones_previsto_pendiente_sin_bancarios(
    escenario,
):
    client, ids = escenario

    response = client.get(
        f"/conciliacion/relaciones/previsto/"
        f"{ids['previsto_pendiente']}"
    )

    assert response.status_code == 200
    assert "PREVISTO PENDIENTE RELACIONES" in response.text
    assert "BANCARIO COMPARTIDO RELACIONES" not in response.text


def test_relaciones_conciliacion_manual_no_inventa_bancario(
    escenario,
):
    client, ids = escenario

    response = client.get(
        f"/conciliacion/relaciones/previsto/"
        f"{ids['previsto_manual']}"
    )

    assert response.status_code == 200
    assert "PREVISTO MANUAL RELACIONES" in response.text
    assert "Cobro comprobado externamente" in response.text
    assert "BANCARIO COMPARTIDO RELACIONES" not in response.text


def test_relaciones_bancario_compartido_permite_ir_a_cada_previsto(
    escenario,
):
    client, ids = escenario

    response = client.get(
        f"/conciliacion/relaciones/bancario/"
        f"{ids['bancario_compartido']}"
    )

    assert response.status_code == 200

    for previsto in ("previsto_a", "previsto_b"):
        assert (
            f"/conciliacion/relaciones/previsto/{ids[previsto]}"
            in response.text
        )


def test_relaciones_desde_bancario_muestra_facturas_de_cada_previsto(
    escenario,
):
    client, ids = escenario

    response = client.get(
        f"/conciliacion/relaciones/bancario/"
        f"{ids['bancario_compartido']}"
    )

    assert response.status_code == 200
    assert "01/2026REL" in response.text
    assert "02/2026REL" in response.text
    assert "APUNTE RELACIONES A" in response.text
    assert "APUNTE RELACIONES B" in response.text


@pytest.mark.parametrize(
    "origen, identificador",
    [
        ("previsto", "previsto_a"),
        ("apunte", "apunte_a"),
    ],
)
def test_relaciones_no_muestra_facturas_de_otros_previstos(
    escenario,
    origen,
    identificador,
):
    client, ids = escenario

    response = client.get(
        f"/conciliacion/relaciones/{origen}/"
        f"{ids[identificador]}"
    )

    assert response.status_code == 200
    assert "01/2026REL" in response.text
    assert "02/2026REL" not in response.text


def test_relaciones_previsto_pendiente_muestra_acciones(
    escenario,
):
    client, _ = escenario

    previsto_id = _buscar_id_relaciones(
        client,
        MovimientoPrevisto,
        "concepto",
        "PREVISTO PENDIENTE RELACIONES",
    )

    response = client.get(
        f"/conciliacion/relaciones/previsto/{previsto_id}"
    )

    assert response.status_code == 200
    assert "Conciliar manualmente" in response.text
    assert "Anular previsto" in response.text
    assert "Restaurar previsto" not in response.text
    assert "Deshacer conciliación manual" not in response.text


def test_relaciones_previsto_cancelado_solo_permite_restaurar(
    escenario,
):
    client, _ = escenario

    previsto_id = _buscar_id_relaciones(
        client,
        MovimientoPrevisto,
        "concepto",
        "PREVISTO PENDIENTE RELACIONES",
    )

    with _sesiones_relaciones(client)() as session:
        previsto = session.get(
            MovimientoPrevisto,
            previsto_id,
        )
        previsto.estado = "CANCELADO"
        session.commit()

    response = client.get(
        f"/conciliacion/relaciones/previsto/{previsto_id}"
    )

    assert response.status_code == 200
    assert "Restaurar previsto" in response.text
    assert "Anular previsto" not in response.text
    assert "Conciliar manualmente" not in response.text


def test_relaciones_conciliacion_manual_permite_deshacer(
    escenario,
):
    client, _ = escenario

    previsto_id = _buscar_id_relaciones(
        client,
        MovimientoPrevisto,
        "concepto",
        "PREVISTO MANUAL RELACIONES",
    )

    response = client.get(
        f"/conciliacion/relaciones/previsto/{previsto_id}"
    )

    assert response.status_code == 200
    assert "Deshacer conciliación manual" in response.text
    assert "Conciliar manualmente" not in response.text
    assert "Anular previsto" not in response.text


def test_anular_previsto_desde_relaciones_conserva_origen(
    escenario,
):
    client, _ = escenario

    previsto_id = _buscar_id_relaciones(
        client,
        MovimientoPrevisto,
        "concepto",
        "PREVISTO PENDIENTE RELACIONES",
    )

    response = client.post(
        f"/conciliacion/previstos/{previsto_id}/cancelar",
        data={
            "relaciones_tipo": "previsto",
            "relaciones_id": previsto_id,
        },
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.location.endswith(
        f"/conciliacion/relaciones/previsto/{previsto_id}"
    )

    with _sesiones_relaciones(client)() as session:
        previsto = session.get(
            MovimientoPrevisto,
            previsto_id,
        )
        assert previsto.estado == "CANCELADO"


def test_relaciones_bancario_compartido_muestra_deshacer_por_previsto(
    escenario,
):
    client, _ = escenario

    bancario_id = _buscar_id_relaciones(
        client,
        MovimientoBancario,
        "descripcion_original",
        "BANCARIO COMPARTIDO RELACIONES",
    )

    with _sesiones_relaciones(client)() as session:
        asociaciones = session.scalars(
            select(Conciliacion).where(
                Conciliacion.movimiento_bancario_id == bancario_id
            )
        ).all()

        acciones_esperadas = [
            (
                f"/conciliacion/previstos/"
                f"{asociacion.movimiento_previsto_id}"
                f"/asociaciones/{asociacion.id}/deshacer"
            )
            for asociacion in asociaciones
        ]

    assert len(acciones_esperadas) == 2

    response = client.get(
        f"/conciliacion/relaciones/bancario/{bancario_id}"
    )

    assert response.status_code == 200

    for accion in acciones_esperadas:
        assert f'action="{accion}"' in response.text


def test_relaciones_previsto_muestra_deshacer_por_bancario(
    escenario,
):
    client, _ = escenario

    previsto_id = _buscar_id_relaciones(
        client,
        MovimientoPrevisto,
        "concepto",
        "PREVISTO RELACIONES A",
    )

    with _sesiones_relaciones(client)() as session:
        asociaciones = session.scalars(
            select(Conciliacion).where(
                Conciliacion.movimiento_previsto_id == previsto_id
            )
        ).all()

        acciones_esperadas = [
            (
                f"/conciliacion/previstos/{previsto_id}"
                f"/asociaciones/{asociacion.id}/deshacer"
            )
            for asociacion in asociaciones
        ]

    assert len(acciones_esperadas) == 2

    response = client.get(
        f"/conciliacion/relaciones/previsto/{previsto_id}"
    )

    assert response.status_code == 200

    for accion in acciones_esperadas:
        assert f'action="{accion}"' in response.text


def test_deshacer_una_asociacion_no_elimina_las_demas(
    escenario,
):
    client, _ = escenario

    previsto_id = _buscar_id_relaciones(
        client,
        MovimientoPrevisto,
        "concepto",
        "PREVISTO RELACIONES A",
    )

    with _sesiones_relaciones(client)() as session:
        asociaciones = session.scalars(
            select(Conciliacion).where(
                Conciliacion.movimiento_previsto_id == previsto_id
            )
            .order_by(Conciliacion.id)
        ).all()

        assert len(asociaciones) == 2

        eliminada_id = asociaciones[0].id
        conservada_id = asociaciones[1].id

    response = client.post(
        (
            f"/conciliacion/previstos/{previsto_id}"
            f"/asociaciones/{eliminada_id}/deshacer"
        ),
        data={
            "relaciones_tipo": "previsto",
            "relaciones_id": previsto_id,
        },
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.location.endswith(
        f"/conciliacion/relaciones/previsto/{previsto_id}"
    )

    with _sesiones_relaciones(client)() as session:
        assert session.get(
            Conciliacion,
            eliminada_id,
        ) is None

        assert session.get(
            Conciliacion,
            conservada_id,
        ) is not None


def test_relaciones_desde_apunte_no_ofrece_deshacer_bancarios(
    escenario,
):
    client, _ = escenario

    apunte_id = _buscar_id_relaciones(
        client,
        ApunteContable,
        "concepto",
        "APUNTE RELACIONES A",
    )

    response = client.get(
        f"/conciliacion/relaciones/apunte/{apunte_id}"
    )

    assert response.status_code == 200
    assert "Deshacer conciliación (" not in response.text


def test_relaciones_no_permite_eliminar_apunte_con_factura(
    escenario,
):
    client, _ = escenario

    apunte_id = _buscar_id_relaciones(
        client,
        ApunteContable,
        "concepto",
        "APUNTE RELACIONES A",
    )

    response = client.get(
        f"/conciliacion/relaciones/apunte/{apunte_id}"
    )

    assert response.status_code == 200
    assert (
        f'href="/contabilidad/{apunte_id}/eliminar"'
        not in response.text
    )


def test_eliminacion_directa_apunte_con_factura_se_rechaza(
    escenario,
):
    client, _ = escenario

    apunte_id = _buscar_id_relaciones(
        client,
        ApunteContable,
        "concepto",
        "APUNTE RELACIONES A",
    )

    response = client.post(
        f"/contabilidad/{apunte_id}/eliminar"
    )

    assert response.status_code == 400
    assert "factura vinculada" in response.text

    with _sesiones_relaciones(client)() as session:
        assert session.get(
            ApunteContable,
            apunte_id,
        ) is not None


def test_relaciones_no_muestra_eliminar_factura_conciliada(
    escenario,
):
    client, _ = escenario

    apunte_id = _buscar_id_relaciones(
        client,
        ApunteContable,
        "concepto",
        "APUNTE RELACIONES A",
    )

    factura_id = _buscar_id_relaciones(
        client,
        Factura,
        "numero_factura",
        "01/2026REL",
    )

    response = client.get(
        f"/conciliacion/relaciones/apunte/{apunte_id}"
    )

    assert response.status_code == 200

    assert (
        f'action="/facturacion/facturas/{factura_id}/eliminar"'
        not in response.text
    )


def test_relaciones_ofrece_eliminar_ultima_factura_pendiente(
    escenario,
):
    client, _ = escenario

    previsto_id = _buscar_id_relaciones(
        client,
        MovimientoPrevisto,
        "concepto",
        "PREVISTO RELACIONES B",
    )

    factura_id = _buscar_id_relaciones(
        client,
        Factura,
        "numero_factura",
        "02/2026REL",
    )

    with _sesiones_relaciones(client)() as session:
        previsto = session.get(
            MovimientoPrevisto,
            previsto_id,
        )

        for asociacion in list(previsto.conciliaciones):
            deshacer_asociacion_bancaria(asociacion)

        session.commit()

    response = client.get(
        f"/conciliacion/relaciones/previsto/{previsto_id}"
    )

    assert response.status_code == 200

    assert (
        f'action="/facturacion/facturas/{factura_id}/eliminar"'
        in response.text
    )


def test_eliminar_factura_pendiente_elimina_sus_relaciones(
    escenario,
):
    client, _ = escenario

    previsto_id = _buscar_id_relaciones(
        client,
        MovimientoPrevisto,
        "concepto",
        "PREVISTO RELACIONES B",
    )

    apunte_id = _buscar_id_relaciones(
        client,
        ApunteContable,
        "concepto",
        "APUNTE RELACIONES B",
    )

    factura_id = _buscar_id_relaciones(
        client,
        Factura,
        "numero_factura",
        "02/2026REL",
    )

    with _sesiones_relaciones(client)() as session:
        previsto = session.get(
            MovimientoPrevisto,
            previsto_id,
        )

        for asociacion in list(previsto.conciliaciones):
            deshacer_asociacion_bancaria(asociacion)

        session.commit()

    response = client.post(
        f"/facturacion/facturas/{factura_id}/eliminar",
        follow_redirects=False,
    )

    assert response.status_code == 302

    with _sesiones_relaciones(client)() as session:
        assert session.get(Factura, factura_id) is None
        assert session.get(ApunteContable, apunte_id) is None
        assert session.get(MovimientoPrevisto, previsto_id) is None


def test_relaciones_reembolso_muestra_gastos_y_conciliaciones(
    escenario_reembolso,
):
    client, ids = escenario_reembolso

    # El usuario consulta las relaciones de la solicitud.
    response = client.get(
        f"/conciliacion/relaciones/reembolso/"
        f"{ids['solicitud']}"
    )

    assert response.status_code == 200
    html = response.text

    assert "Solicitud de reembolso de origen" in html
    assert "LOCAL-RE" in html
    assert "Inquilino de reembolso" in html
    assert "01/10/2026" in html
    assert "15/11/2026" in html
    assert "70,00" in html

    # Puede identificar los gastos incluidos y sus importes.
    assert "Agua incluida en la solicitud" in html
    assert "Tasa incluida en la solicitud" in html
    assert "30,00" in html
    assert "40,00" in html

    for clave in ("apunte_directo", "apunte_comun"):
        assert (
            f'href="/conciliacion/relaciones/apunte/{ids[clave]}"'
            in html
        )

    # Puede consultar el previsto y los dos cobros bancarios.
    assert "PREVISTO DEL REEMBOLSO" in html
    assert "CONCILIADO" in html
    assert "BANCARIO REEMBOLSO 1" in html
    assert "BANCARIO REEMBOLSO 2" in html

    for bancario_id in ids["bancarios"]:
        assert (
            f'href="/conciliacion/relaciones/bancario/'
            f'{bancario_id}"'
            in html
        )

    # No se confunde el reembolso con el pago al proveedor.
    assert "PAGO PROVEEDOR INDEPENDIENTE" not in html
    assert "PREVISTO RELACIONES A" not in html


@pytest.mark.parametrize(
    "tipo",
    ["previsto", "bancario"],
)
def test_relaciones_permite_acceder_a_solicitud_reembolso(
    escenario_reembolso,
    tipo,
):
    client, ids = escenario_reembolso

    identificador = (
        ids["previsto"]
        if tipo == "previsto"
        else ids["bancarios"][0]
    )

    # El usuario parte de un previsto o de un movimiento bancario.
    response = client.get(
        f"/conciliacion/relaciones/{tipo}/{identificador}"
    )

    assert response.status_code == 200

    enlace = (
        f"/conciliacion/relaciones/reembolso/"
        f"{ids['solicitud']}"
    )

    assert f'href="{enlace}"' in response.text

    # Sigue el enlace hasta el detalle de la solicitud.
    response = client.get(enlace)

    assert response.status_code == 200
    assert "Agua incluida en la solicitud" in response.text
    assert "Tasa incluida en la solicitud" in response.text


@pytest.mark.parametrize(
    "escenario_reembolso",
    [
        "PENDIENTE",
        "CANCELADO",
        "PARCIAL",
        "CONCILIADO",
        "MANUAL",
        "CERO",
        "NEGATIVO",
    ],
    indirect=True,
)
def test_relaciones_reembolso_acciones_segun_estado(
    escenario_reembolso,
    request,
):
    client, ids = escenario_reembolso

    caso = request.node.callspec.params["escenario_reembolso"]

    response = client.get(
        f"/conciliacion/relaciones/reembolso/"
        f"{ids['solicitud']}"
    )

    assert response.status_code == 200
    html = response.text

    acciones = {
        "Conciliar manualmente": caso in {
            "PENDIENTE", "NEGATIVO"
        },
        "Anular previsto": caso in {
            "PENDIENTE", "NEGATIVO"
        },
        "Restaurar previsto": caso == "CANCELADO",
        "Deshacer conciliación manual": caso == "MANUAL",
        "Eliminar solicitud": caso in {
            "PENDIENTE", "CANCELADO", "CERO", "NEGATIVO"
        },
    }

    for accion, disponible in acciones.items():
        assert (accion in html) == disponible

    eliminar = (
        f"/reembolsos/{ids['solicitud']}/eliminar"
    )

    assert (
        f'action="{eliminar}"' in html
    ) == acciones["Eliminar solicitud"]

    # Las conciliaciones bancarias pueden deshacerse individualmente.
    for asociacion_id in ids["asociaciones"]:
        accion = (
            f"/conciliacion/previstos/{ids['previsto']}"
            f"/asociaciones/{asociacion_id}/deshacer"
        )

        assert f'action="{accion}"' in html

    if caso == "MANUAL":
        assert "Reembolso cobrado fuera del banco" in html
        assert "BANCARIO REEMBOLSO" not in html

    if caso == "CERO":
        assert "Sin movimiento previsto" in html
        assert "0,00" in html
        assert "-40,00" in html
        assert "PREVISTO DEL REEMBOLSO" not in html

    if caso == "NEGATIVO":
        assert "-50,00" in html
        assert "-10,00" in html


def test_relaciones_reembolso_deshace_una_asociacion(
    escenario_reembolso,
):
    client, ids = escenario_reembolso

    url = (
        f"/conciliacion/relaciones/reembolso/"
        f"{ids['solicitud']}"
    )

    eliminada, conservada = ids["asociaciones"]

    accion = (
        f"/conciliacion/previstos/{ids['previsto']}"
        f"/asociaciones/{eliminada}/deshacer"
    )

    # El usuario consulta la solicitud conciliada.
    response = client.get(url)

    assert response.status_code == 200
    assert f'action="{accion}"' in response.text

    # Deshace solamente una de las dos asociaciones.
    response = client.post(
        accion,
        data={
            "relaciones_tipo": "reembolso",
            "relaciones_id": ids["solicitud"],
        },
    )

    assert response.status_code == 302
    assert response.location.endswith(url)

    # Al regresar, la solicitud está parcialmente conciliada.
    response = client.get(url)

    assert response.status_code == 200
    assert "PARCIAL" in response.text
    assert "BANCARIO REEMBOLSO 1" not in response.text
    assert "BANCARIO REEMBOLSO 2" in response.text
    assert "Eliminar solicitud" not in response.text

    # Los gastos e imputaciones originales permanecen intactos.
    with _sesiones_relaciones(client)() as session:
        assert session.get(Conciliacion, eliminada) is None
        assert session.get(Conciliacion, conservada) is not None

        solicitud = session.get(
            SolicitudReembolso,
            ids["solicitud"],
        )

        assert solicitud.total == 7000
        assert solicitud.movimiento_previsto.estado == "PARCIAL"

        for imputacion_id in ids["imputaciones"]:
            assert session.get(
                ImputacionContrato,
                imputacion_id,
            ) is not None

        for linea_id in ids["lineas"]:
            assert session.get(
                SolicitudReembolsoLinea,
                linea_id,
            ) is not None


@pytest.mark.parametrize(
    "escenario_reembolso",
    ["PENDIENTE"],
    indirect=True,
)
def test_relaciones_reembolso_acciones_conservan_origen(
    escenario_reembolso,
):
    client, ids = escenario_reembolso

    url = (
        f"/conciliacion/relaciones/reembolso/"
        f"{ids['solicitud']}"
    )

    previsto = (
        f"/conciliacion/previstos/{ids['previsto']}"
    )

    contexto = {
        "relaciones_tipo": "reembolso",
        "relaciones_id": ids["solicitud"],
    }

    # El usuario consulta una solicitud pendiente.
    response = client.get(url)

    assert response.status_code == 200
    assert "Anular previsto" in response.text

    # Anula su movimiento previsto.
    response = client.post(
        f"{previsto}/cancelar",
        data=contexto,
    )

    assert response.status_code == 302
    assert response.location.endswith(url)

    response = client.get(url)

    assert "CANCELADO" in response.text
    assert "Restaurar previsto" in response.text

    # Restaura el movimiento previsto.
    response = client.post(
        f"{previsto}/restaurar",
        data=contexto,
    )

    assert response.status_code == 302
    assert response.location.endswith(url)

    response = client.get(url)

    assert "PENDIENTE" in response.text

    # Abre el formulario de conciliación manual.
    response = client.get(
        f"{previsto}/conciliar-manualmente",
        query_string={
            **contexto,
            "origen": "relaciones",
        },
    )

    assert response.status_code == 200
    assert f'href="{url}"' in response.text

    # Confirma el cobro manual.
    response = client.post(
        f"{previsto}/conciliar-manualmente",
        data={
            **contexto,
            "origen": "relaciones",
            "notas": "Cobro comprobado manualmente",
        },
    )

    assert response.status_code == 302
    assert response.location.endswith(url)

    response = client.get(url)

    assert "CONCILIADO" in response.text
    assert "Cobro comprobado manualmente" in response.text
    assert "Deshacer conciliación manual" in response.text

    # Deshace la conciliación manual.
    response = client.post(
        f"{previsto}/deshacer-conciliacion-manual",
        data=contexto,
    )

    assert response.status_code == 302
    assert response.location.endswith(url)

    response = client.get(url)

    assert "PENDIENTE" in response.text

    with _sesiones_relaciones(client)() as session:
        solicitud = session.get(
            SolicitudReembolso,
            ids["solicitud"],
        )

        assert solicitud.total == 7000
        assert len(solicitud.lineas) == 2

        movimiento = solicitud.movimiento_previsto

        assert movimiento.estado == "PENDIENTE"
        assert movimiento.metodo_conciliacion is None
        assert movimiento.notas is None


@pytest.mark.parametrize(
    "escenario_reembolso",
    ["PENDIENTE", "CANCELADO", "CERO"],
    indirect=True,
)
def test_relaciones_reembolso_elimina_solicitud_reversible(
    escenario_reembolso,
):
    client, ids = escenario_reembolso

    url = (
        f"/conciliacion/relaciones/reembolso/"
        f"{ids['solicitud']}"
    )

    accion = (
        f"/reembolsos/{ids['solicitud']}/eliminar"
    )

    # El usuario comprueba que la solicitud puede eliminarse.
    response = client.get(url)

    assert response.status_code == 200
    assert f'action="{accion}"' in response.text

    # Confirma la eliminación.
    response = client.post(accion)

    assert response.status_code == 302
    assert response.location.endswith("/reembolsos/")

    # La solicitud deja de existir.
    response = client.get(url)

    assert response.status_code == 404

    # Se eliminan sus efectos, pero no los gastos originales.
    with _sesiones_relaciones(client)() as session:
        assert session.get(
            SolicitudReembolso,
            ids["solicitud"],
        ) is None

        for linea_id in ids["lineas"]:
            assert session.get(
                SolicitudReembolsoLinea,
                linea_id,
            ) is None

        for imputacion_id in ids["imputaciones"]:
            assert session.get(
                ImputacionContrato,
                imputacion_id,
            ) is None

        if ids["previsto"] is not None:
            assert session.get(
                MovimientoPrevisto,
                ids["previsto"],
            ) is None

        for clave in ("apunte_directo", "apunte_comun"):
            assert session.get(
                ApunteContable,
                ids[clave],
            ) is not None

        assert session.get(
            DistribucionApunte,
            ids["distribucion"],
        ) is not None

        assert session.get(
            MovimientoPrevisto,
            ids["pago_proveedor"],
        ) is not None


@pytest.mark.parametrize(
    "escenario_reembolso",
    [
        "CONCILIADO",
        "NEGATIVO",
    ],
    indirect=True,
)
def test_relaciones_reparto_gasto_directo(
    escenario_reembolso,
):
    client, ids = escenario_reembolso

    apunte_id = ids["apunte_directo"]

    with _sesiones_relaciones(client)() as session:
        apunte = session.get(
            ApunteContable,
            apunte_id,
        )

        negativo = apunte.importe_negativo

    # El usuario consulta las relaciones del gasto original.
    response = client.get(
        f"/conciliacion/relaciones/apunte/{apunte_id}"
    )

    assert response.status_code == 200
    html = response.text

    assert "Reparto del gasto" in html
    assert "Cálculo actual" in html
    assert "Imputado" in html

    # No existe distribución espacial porque el gasto
    # corresponde directamente al local.
    assert "Distribución por inmueble" not in html

    fila = _fila_reparto(
        html,
        "contrato-id",
        ids["contrato"],
    )

    celdas = _celdas_reparto(fila)

    importe = "-50,00" if negativo else "30,00"

    assert celdas[1:3] == [importe, importe]

    estado = "PENDIENTE" if negativo else "CONCILIADO"

    assert estado in fila

    # El usuario puede seguir el enlace hasta la solicitud.
    enlace = (
        f"/conciliacion/relaciones/reembolso/"
        f"{ids['solicitud']}"
    )

    assert f'href="{enlace}"' in fila

    response = client.get(enlace)

    assert response.status_code == 200
    assert "Agua incluida en la solicitud" in response.text


@pytest.mark.parametrize(
    "escenario_reembolso",
    ["CANCELADO"],
    indirect=True,
)
@pytest.mark.parametrize(
    "anterior_gestionado",
    [False, True],
)
def test_relaciones_reparto_subdividido_conflictivo(
    escenario_reembolso,
    anterior_gestionado,
):
    client, ids = escenario_reembolso

    with _sesiones_relaciones(client)() as session:
        apunte = session.get(
            ApunteContable,
            ids["apunte_comun"],
        )

        distribucion = session.get(
            DistribucionApunte,
            ids["distribucion"],
        )

        contrato_actual = session.get(
            Contrato,
            ids["contrato"],
        )

        # Se registra el contrato que terminó en septiembre.
        anterior = _crear_contrato_reparto(
            session,
            contrato_actual.inmueble,
            date(2026, 1, 1),
            date(2026, 9, 30),
        )

        otra_distribucion = next(
            item
            for item in apunte.distribuciones
            if item.id != distribucion.id
        )

        # El otro local ha estado alquilado todo el año.
        otro_contrato = _crear_contrato_reparto(
            session,
            otra_distribucion.inmueble,
            date(2025, 1, 1),
        )

        # Se reproduce la modificación histórica del período
        # después de haber imputado el gasto completo.
        apunte.periodo_desde = date(2026, 1, 1)
        apunte.periodo_hasta = date(2026, 12, 31)
        apunte.dia_hasta_incluido = True
        apunte.criterio_reparto = "PERIODO"

        solicitud_anterior = None

        if anterior_gestionado:
            # El usuario llegó a solicitar también la parte
            # correspondiente al contrato finalizado.
            imputacion = ImputacionContrato(
                distribucion_apunte=distribucion,
                contrato=anterior,
                importe=2992,
                base=2992,
                iva_importe=0,
                retencion_importe=0,
            )

            solicitud_anterior = SolicitudReembolso(
                contrato=anterior,
                fecha_envio=date(2026, 12, 31),
            )

            solicitud_anterior.lineas.append(
                SolicitudReembolsoLinea(
                    distribucion_apunte=distribucion,
                    concepto="Tasa del contrato anterior",
                    importe=2992,
                )
            )

            previsto = MovimientoPrevisto(
                inmueble=anterior.inmueble,
                contrato=anterior,
                solicitud_reembolso=solicitud_anterior,
                naturaleza="INGRESO",
                concepto="Reembolso del contrato anterior",
                importe_esperado=2992,
                estado="PENDIENTE",
            )

            session.add_all([
                imputacion,
                solicitud_anterior,
                previsto,
            ])

        session.flush()

        anterior_id = anterior.id
        otro_contrato_id = otro_contrato.id
        local_id = distribucion.inmueble_id
        otro_local_id = otra_distribucion.inmueble_id

        solicitud_anterior_id = (
            solicitud_anterior.id
            if solicitud_anterior is not None
            else None
        )

        session.commit()

    # El usuario consulta el apunte común desde Relaciones.
    response = client.get(
        f"/conciliacion/relaciones/apunte/"
        f"{ids['apunte_comun']}"
    )

    assert response.status_code == 200
    html = response.text

    assert "Reparto del gasto" in html
    assert "Distribución por inmueble" in html
    assert "01/01/2026" in html
    assert "31/12/2026" in html

    # La distribución espacial conserva sus importes originales.
    fila_local = _fila_reparto(
        html,
        "inmueble-id",
        local_id,
    )

    celdas = _celdas_reparto(fila_local)

    assert celdas[0:3] == [
        "LOCAL-RE",
        "40,00 %",
        "40,00",
    ]

    assert celdas[3:7] == [
        "69,92" if anterior_gestionado else "40,00",
        "0,00",
        "0,00" if anterior_gestionado else "29,92",
        "29,92",
    ]

    # El otro local no queda afectado por el conflicto.
    fila_otro_local = _fila_reparto(
        html,
        "inmueble-id",
        otro_local_id,
    )

    assert _celdas_reparto(fila_otro_local) == [
        "OTRO-LOCAL-RE",
        "60,00 %",
        "60,00",
        "0,00",
        "60,00",
        "0,00",
        "0,00",
    ]

    # El cálculo actual y el reparto histórico son diferentes.
    fila_actual = _fila_reparto(
        html,
        "contrato-id",
        ids["contrato"],
    )

    assert _celdas_reparto(fila_actual)[1:3] == [
        "10,08",
        "40,00",
    ]

    assert "CANCELADO" in fila_actual

    assert (
        f'href="/conciliacion/relaciones/reembolso/'
        f'{ids["solicitud"]}"'
        in fila_actual
    )

    fila_anterior = _fila_reparto(
        html,
        "contrato-id",
        anterior_id,
    )

    assert _celdas_reparto(fila_anterior)[1:3] == [
        "29,92",
        "29,92" if anterior_gestionado else "—",
    ]

    if anterior_gestionado:
        assert "PENDIENTE" in fila_anterior

        assert (
            f'href="/conciliacion/relaciones/reembolso/'
            f'{solicitud_anterior_id}"'
            in fila_anterior
        )
    else:
        assert "Bloqueado" in fila_anterior

        assert (
            "/conciliacion/relaciones/reembolso/"
            not in fila_anterior
        )

    fila_otro_contrato = _fila_reparto(
        html,
        "contrato-id",
        otro_contrato_id,
    )

    assert _celdas_reparto(fila_otro_contrato)[1:3] == [
        "60,00",
        "—",
    ]

    assert "Pendiente de repercutir" in fila_otro_contrato

    # Consultar las relaciones no altera las imputaciones.
    with _sesiones_relaciones(client)() as session:
        imputaciones = session.scalars(
            select(ImputacionContrato).where(
                ImputacionContrato.distribucion_apunte_id
                == ids["distribucion"]
            )
        ).all()

        assert sorted(
            imputacion.importe
            for imputacion in imputaciones
        ) == (
            [2992, 4000]
            if anterior_gestionado
            else [4000]
        )


def test_relaciones_reparto_asumido_y_sin_contrato(
    escenario_reembolso,
):
    client, ids = escenario_reembolso

    with _sesiones_relaciones(client)() as session:
        actual = session.get(
            Contrato,
            ids["contrato"],
        )

        # El local permaneció vacío durante diez días.
        anterior = _crear_contrato_reparto(
            session,
            actual.inmueble,
            date(2026, 9, 21),
            date(2026, 9, 30),
        )

        apunte = ApunteContable(
            inmueble=actual.inmueble,
            fecha=date(2026, 10, 10),
            naturaleza="GASTO",
            categoria="GAS_AGUA",
            concepto="Agua con período sin inquilino",
            tratamiento="REPERCUTIR",
            criterio_reparto="PERIODO",
            periodo_desde=date(2026, 9, 11),
            periodo_hasta=date(2026, 10, 10),
            dia_hasta_incluido=True,
            base=12000,
            iva_importe=0,
            retencion_importe=0,
            total=12000,
        )

        # El usuario decidió asumir la parte del contrato anterior.
        asumida = ImputacionContrato(
            apunte=apunte,
            contrato=anterior,
            base=4000,
            iva_importe=0,
            retencion_importe=0,
            importe=4000,
            asumido_por_propietario=True,
        )

        session.add_all([apunte, asumida])
        session.flush()

        apunte_id = apunte.id
        anterior_id = anterior.id
        inmueble_id = actual.inmueble_id

        session.commit()

    # Consulta las relaciones para comprobar el destino del gasto.
    response = client.get(
        f"/conciliacion/relaciones/apunte/{apunte_id}"
    )

    assert response.status_code == 200
    html = response.text

    fila_anterior = _fila_reparto(
        html,
        "contrato-id",
        anterior_id,
    )

    assert _celdas_reparto(fila_anterior)[1:3] == [
        "40,00",
        "40,00",
    ]

    assert "Asumido por el propietario" in fila_anterior

    assert (
        "/conciliacion/relaciones/reembolso/"
        not in fila_anterior
    )

    fila_actual = _fila_reparto(
        html,
        "contrato-id",
        ids["contrato"],
    )

    assert _celdas_reparto(fila_actual)[1:3] == [
        "40,00",
        "—",
    ]

    assert "Pendiente de repercutir" in fila_actual

    # Los días sin contrato se muestran separadamente.
    fila_resto = _fila_reparto(
        html,
        "resto-inmueble-id",
        inmueble_id,
    )

    assert "Sin asignar a contratos" in fila_resto
    assert "40,00" in fila_resto

    # No se han creado imputaciones para el contrato actual.
    with _sesiones_relaciones(client)() as session:
        imputaciones = session.scalars(
            select(ImputacionContrato).where(
                ImputacionContrato.apunte_id == apunte_id
            )
        ).all()

        assert len(imputaciones) == 1
        assert imputaciones[0].asumido_por_propietario
        assert imputaciones[0].importe == 4000


def test_relaciones_reparto_conserva_imputacion_historica(
    escenario_reembolso,
):
    client, ids = escenario_reembolso

    with _sesiones_relaciones(client)() as session:
        apunte = session.get(
            ApunteContable,
            ids["apunte_directo"],
        )

        actual = session.get(
            Contrato,
            ids["contrato"],
        )

        anterior = _crear_contrato_reparto(
            session,
            actual.inmueble,
            date(2026, 1, 1),
            date(2026, 9, 30),
        )

        # Una corrección externa de la fecha hace que
        # el cálculo actual corresponda a otro contrato.
        apunte.fecha = date(2026, 9, 15)

        session.commit()

        anterior_id = anterior.id

    # El usuario investiga las imputaciones del apunte.
    response = client.get(
        f"/conciliacion/relaciones/apunte/"
        f"{ids['apunte_directo']}"
    )

    assert response.status_code == 200
    html = response.text

    # El contrato ya imputado sigue apareciendo aunque
    # no corresponda al reparto calculado actualmente.
    fila_actual = _fila_reparto(
        html,
        "contrato-id",
        ids["contrato"],
    )

    assert _celdas_reparto(fila_actual)[1:3] == [
        "—",
        "30,00",
    ]

    assert "CONCILIADO" in fila_actual

    assert (
        f'href="/conciliacion/relaciones/reembolso/'
        f'{ids["solicitud"]}"'
        in fila_actual
    )

    # La nueva imputación calculada no puede repercutirse
    # porque el importe original ya está gestionado.
    fila_anterior = _fila_reparto(
        html,
        "contrato-id",
        anterior_id,
    )

    assert _celdas_reparto(fila_anterior)[1:3] == [
        "30,00",
        "—",
    ]

    assert "Bloqueado" in fila_anterior


def test_relaciones_reparto_no_aplica_a_contabilizar(
    escenario,
):
    client, _ = escenario

    apunte_id = _buscar_id_relaciones(
        client,
        ApunteContable,
        "concepto",
        "Origen gasto pendiente",
    )

    response = client.get(
        f"/conciliacion/relaciones/apunte/{apunte_id}"
    )

    assert response.status_code == 200
    assert "Reparto del gasto" not in response.text
    assert "Distribución por inmueble" not in response.text


def test_editar_criterio_con_reembolso_conciliado(
    escenario_reembolso,
    tmp_path,
    monkeypatch,
) -> None:
    client, ids = escenario_reembolso

    ruta = tmp_path / "contab.ini"

    ruta.write_text(
        """
[categorias_contables]
GAS_COMUNIDAD = GASTO | 03 | Comunidad
GAS_AGUA = GASTO | 04 | Agua

[subcategorias_contables]
""".strip(),
        encoding="utf-8",
    )

    monkeypatch.setenv(
        "CONTAB_CONFIG",
        str(ruta),
    )

    with _sesiones_relaciones(client)() as session:
        apunte = session.get(
            ApunteContable,
            ids["apunte_comun"],
        )

        contrato = session.get(
            Contrato,
            ids["contrato"],
        )

        # Existió un contrato anterior durante el ejercicio.
        _crear_contrato_reparto(
            session,
            contrato.inmueble,
            date(2026, 1, 1),
            date(2026, 9, 30),
        )

        # Se reproduce la modificación histórica del período
        # después de haber conciliado el reembolso completo.
        apunte.periodo_desde = date(2026, 1, 1)
        apunte.periodo_hasta = date(2026, 12, 31)
        apunte.dia_hasta_incluido = True
        apunte.criterio_reparto = "PERIODO"

        session.commit()

        datos = {
            "inmueble_id": str(apunte.inmueble_id),
            "fecha": "06/11/2026",
            "clasificacion": apunte.categoria,
            "concepto": apunte.concepto,
            "periodo_desde": "01/01/2026",
            "periodo_hasta": "31/12/2026",
            "dia_hasta_incluido": "1",
            "tratamiento": "REPERCUTIR",
            "criterio_reparto": "FECHA",
            "base": "100,00",
            "iva_importe": "0,00",
            "retencion_importe": "0,00",
            "nombre_documento": "",
            "tercero_nombre": "",
            "tercero_nif": "",
            "referencia_documento": "",
            "accion": "validar",
        }

    url = f"/contabilidad/{ids['apunte_comun']}/editar"

    # El usuario abre el apunte para corregir su criterio.
    response = client.get(url)

    assert response.status_code == 200

    grupo = re.search(
        r'<fieldset\b[^>]*\bid="grupo_criterio_reparto"[^>]*>',
        response.text,
        re.DOTALL,
    )

    assert grupo is not None
    assert "disabled" not in grupo.group(0)

    # El usuario selecciona el reparto por fecha y lo valida.
    response = client.post(url, data=datos)

    assert response.status_code == 200

    for campo in ("nombre_documento", "firma_validacion"):
        coincidencia = re.search(
            rf'name="{campo}"[^>]*value="([^"]*)"',
            response.text,
            re.DOTALL,
        )

        assert coincidencia is not None

        datos[campo] = unescape(coincidencia.group(1))

    assert datos["firma_validacion"]

    # El usuario guarda el criterio corregido.
    datos["accion"] = "guardar"

    response = client.post(url, data=datos)

    assert response.status_code == 302

    # Comprobar que se conserva el reembolso conciliado.
    with _sesiones_relaciones(client)() as session:
        apunte = session.get(
            ApunteContable,
            ids["apunte_comun"],
        )

        assert apunte.criterio_reparto == "FECHA"
        assert apunte.periodo_desde == date(2026, 1, 1)
        assert apunte.periodo_hasta == date(2026, 12, 31)

        solicitud = session.get(
            SolicitudReembolso,
            ids["solicitud"],
        )

        assert solicitud is not None
        assert solicitud.total == 7000

        assert sorted(
            linea.id for linea in solicitud.lineas
        ) == sorted(ids["lineas"])

        assert sorted(
            linea.importe for linea in solicitud.lineas
        ) == [3000, 4000]

        previsto = session.get(
            MovimientoPrevisto,
            ids["previsto"],
        )

        assert previsto.estado == "CONCILIADO"
        assert previsto.importe_esperado == 7000
        assert previsto.solicitud_reembolso_id == solicitud.id

        asociaciones = [
            session.get(Conciliacion, identificador)
            for identificador in ids["asociaciones"]
        ]

        assert all(
            asociacion is not None
            for asociacion in asociaciones
        )

        assert sorted(
            asociacion.importe_asociado
            for asociacion in asociaciones
        ) == [2500, 4500]

        assert all(
            asociacion.movimiento_previsto_id == previsto.id
            for asociacion in asociaciones
        )

        imputaciones = [
            session.get(ImputacionContrato, identificador)
            for identificador in ids["imputaciones"]
        ]

        assert all(
            imputacion is not None
            for imputacion in imputaciones
        )

        assert sorted(
            imputacion.importe
            for imputacion in imputaciones
        ) == [3000, 4000]


@pytest.mark.parametrize(
    "criterio,texto_esperado",
    [
        (
            "PERIODO",
            "Prorratear entre los contratos del período",
        ),
        (
            "FECHA",
            "Atribuir al contrato vigente en la fecha del apunte",
        ),
    ],
)
def test_relaciones_muestra_criterio_reparto(
    escenario_reembolso,
    criterio,
    texto_esperado,
) -> None:
    client, ids = escenario_reembolso

    apunte_id = ids["apunte_directo"]

    with _sesiones_relaciones(client)() as session:
        apunte = session.get(
            ApunteContable,
            apunte_id,
        )

        apunte.periodo_desde = date(2026, 10, 1)
        apunte.periodo_hasta = date(2026, 12, 31)
        apunte.dia_hasta_incluido = True
        apunte.criterio_reparto = criterio

        session.commit()

    # El usuario consulta cómo se ha repartido el gasto.
    response = client.get(
        f"/conciliacion/relaciones/apunte/{apunte_id}"
    )

    assert response.status_code == 200
    assert "Reparto del gasto" in response.text

    assert "Criterio de reparto:" in response.text
    assert texto_esperado in response.text

    # El período se muestra independientemente del criterio.
    assert "01/10/2026" in response.text
    assert "31/12/2026" in response.text


@pytest.mark.parametrize(
    "consulta",
    ["relaciones", "historico"],
)
def test_reembolso_muestra_criterio_actual_de_cada_gasto(
    escenario_reembolso,
    consulta,
) -> None:
    client, ids = escenario_reembolso

    with _sesiones_relaciones(client)() as session:
        directo = session.get(
            ApunteContable,
            ids["apunte_directo"],
        )

        comun = session.get(
            ApunteContable,
            ids["apunte_comun"],
        )

        # La solicitud incluye gastos con distintos
        # criterios de reparto.
        directo.criterio_reparto = "FECHA"

        comun.periodo_desde = date(2026, 10, 1)
        comun.periodo_hasta = date(2026, 12, 31)
        comun.dia_hasta_incluido = True
        comun.criterio_reparto = "PERIODO"

        session.commit()

    if consulta == "relaciones":
        # El usuario consulta los gastos de la solicitud.
        response = client.get(
            f"/conciliacion/relaciones/reembolso/"
            f"{ids['solicitud']}"
        )

        assert response.status_code == 200
        assert "Criterio actual" in response.text

        filas = re.findall(
            r"<tr\b[^>]*>(.*?)</tr>",
            response.text,
            re.DOTALL,
        )

        filas = [
            " ".join(
                unescape(
                    re.sub(r"<[^>]+>", " ", fila)
                ).split()
            )
            for fila in filas
        ]

        fila_directo = next(
            fila
            for fila in filas
            if "Agua incluida en la solicitud" in fila
        )

        fila_comun = next(
            fila
            for fila in filas
            if "Tasa incluida en la solicitud" in fila
        )

        assert "Por fecha" in fila_directo
        assert "Por período" not in fila_directo

        assert "Por período" in fila_comun
        assert "Por fecha" not in fila_comun

    else:
        # El usuario consulta la solicitud en el histórico.
        response = client.get(
            "/reembolsos/historico",
            query_string={"ejercicio": 2026},
        )

        assert response.status_code == 200

        fila = re.search(
            rf'<tr[^>]*data-solicitud-id="{ids["solicitud"]}"'
            r'[^>]*>(.*?)</tr>',
            response.text,
            re.DOTALL,
        )

        assert fila is not None

        texto = " ".join(
            unescape(
                re.sub(r"<[^>]+>", " ", fila.group(1))
            ).split()
        )

        assert (
            "Agua incluida en la solicitud (por fecha)"
            in texto
        )

        assert (
            "Tasa incluida en la solicitud (por período)"
            in texto
        )

        assert "70,00" in texto
        assert "CONCILIADO" in texto



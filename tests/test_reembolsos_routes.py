"""Pruebas de las rutas web del módulo de reembolsos."""

import pytest
import re

from datetime import date
from sqlalchemy import select

from contab.app import create_app
from contab.config import CategoriaContable
from contab.contabilidad.services import (
    crear_apunte_contable,
)
from contab.database import Base
from contab.models import (
    ApunteContable,
    Conciliacion,
    Contrato,
    ContratoInquilino,
    ImputacionContrato,
    Inmueble,
    Inquilino,
    MovimientoBancario,
    MovimientoPrevisto,
    SolicitudReembolso,
    SolicitudReembolsoLinea,
)



@pytest.fixture
def app():
    """Crea una aplicación aislada para las pruebas de reembolsos."""

    app = create_app(
        databases={
            "test": "sqlite:///:memory:",
        },
        secret_key="test-secret-key",
    )

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    engine = session_factory.kw["bind"]

    Base.metadata.create_all(
        engine
    )

    try:
        yield app
    finally:
        engine.dispose()


def _seleccionar_base(client) -> None:
    """Selecciona la base de datos utilizada por la prueba."""

    response = client.post(
        "/",
        data={
            "database": "test",
        },
    )

    assert response.status_code == 302


def _categorias_gastos():
    return {
        "GAS_COMUNIDAD": CategoriaContable(
            codigo="GAS_COMUNIDAD",
            naturaleza="GASTO",
            nombre="Comunidad",
            activa=True,
            subcategorias=(),
        ),
    }


def _crear_contrato(
    session,
    *,
    fecha_inicio: date = date(2026, 1, 1),
) -> Contrato:
    """Crea un contrato con un titular para las pruebas."""

    inmueble = Inmueble(
        referencia="LOCAL-A",
        tipo="L",
        codigo_facturacion="A",
        descripcion="Local A",
        direccion="Dirección",
        poblacion="Pontevedra",
        provincia="Pontevedra",
        porcentaje_titular=10000,
        tipo_derecho="PLENA_PROPIEDAD",
        porcentaje_derecho=10000,
        fecha_adquisicion=date(2020, 1, 1),
        tipo_adquisicion="ONEROSA",
        importe_adquisicion=0,
        gastos_adquisicion=0,
    )

    contrato = Contrato(
        inmueble=inmueble,
        fecha_inicio=fecha_inicio,
        fecha_vencimiento=date(2035, 12, 31),
        genera_factura=True,
        fecha_inicio_facturacion=fecha_inicio,
        fianza=0,
        direccion_facturacion="Dirección",
        poblacion_facturacion="Pontevedra",
        provincia_facturacion="Pontevedra",
        concepto_factura="Alquiler",
    )

    contrato.titulares.append(
        ContratoInquilino(
            inquilino=Inquilino(
                nombre="Empresa Inquilina, S.L.",
                nif="A12345678",
            ),
            orden=1,
        )
    )

    session.add(contrato)
    session.commit()

    return contrato

def _crear_apuntes_compensados(session) -> tuple[int, list[int]]:
    """Crea dos apuntes repercutibles cuyo saldo es cero."""

    contrato = _crear_contrato(session)
    categorias = _categorias_gastos()

    # El usuario registra un gasto repercutible de 100 €.
    gasto = crear_apunte_contable(
        inmueble=contrato.inmueble,
        categorias=categorias,
        fecha=date(2026, 10, 1),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Comunidad octubre",
        base=10000,
        tratamiento="REPERCUTIR",
    )

    # Posteriormente registra una devolución de 100 €.
    abono = crear_apunte_contable(
        inmueble=contrato.inmueble,
        categorias=categorias,
        fecha=date(2026, 10, 15),
        naturaleza="GASTO",
        categoria="GAS_COMUNIDAD",
        concepto="Devolución comunidad",
        base=10000,
        importe_negativo=True,
        tratamiento="REPERCUTIR",
    )

    session.add_all([gasto, abono])
    session.commit()

    return contrato.id, [gasto.id, abono.id]


@pytest.fixture
def escenario_historico_reembolsos(app, monkeypatch):
    """Prepara solicitudes de distintos ejercicios y estados."""

    class FechaPrueba(date):
        @classmethod
        def today(cls):
            return cls(2027, 6, 15)

    monkeypatch.setattr(
        "contab.reembolsos.routes.date",
        FechaPrueba,
    )

    monkeypatch.setattr(
        "contab.contratos.routes.date",
        FechaPrueba,
    )

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:

        anterior = _crear_contrato(
            session,
            fecha_inicio=date(2024, 1, 1),
        )

        anterior.fecha_fin = date(2025, 12, 31)

        inmueble_a = anterior.inmueble

        inmueble_b = Inmueble(
            referencia="LOCAL-HIST-INACTIVO",
            tipo="L",
            codigo_facturacion="B",
            descripcion="Local inactivo",
            direccion="Dirección",
            poblacion="Pontevedra",
            provincia="Pontevedra",
            activo=False,
            porcentaje_titular=10000,
            tipo_derecho="PLENA_PROPIEDAD",
            porcentaje_derecho=10000,
            fecha_adquisicion=date(2020, 1, 1),
            tipo_adquisicion="ONEROSA",
            importe_adquisicion=0,
            gastos_adquisicion=0,
        )

        def crear_contrato(
            inmueble,
            inicio,
            nombre,
            nif,
            fin=None,
        ):
            contrato = Contrato(
                inmueble=inmueble,
                fecha_inicio=inicio,
                fecha_fin=fin,
                fecha_vencimiento=date(2035, 12, 31),
                fecha_inicio_facturacion=inicio,
                genera_factura=False,
                fianza=0,
                direccion_facturacion="Dirección",
                poblacion_facturacion="Pontevedra",
                provincia_facturacion="Pontevedra",
                concepto_factura="Alquiler",
            )

            contrato.titulares.append(
                ContratoInquilino(
                    inquilino=Inquilino(
                        nombre=nombre,
                        nif=nif,
                    ),
                    orden=1,
                )
            )

            session.add(contrato)

            return contrato

        actual = crear_contrato(
            inmueble_a,
            date(2026, 1, 1),
            "Inquilino actual",
            "12345678Z",
        )

        finalizado = crear_contrato(
            inmueble_b,
            date(2023, 1, 1),
            "Inquilino del local inactivo",
            "11111111H",
            fin=date(2025, 12, 31),
        )

        def crear_solicitud(
            contrato,
            fecha_gasto,
            fecha_envio,
            importes,
            estado,
        ):
            solicitud = SolicitudReembolso(
                contrato=contrato,
                fecha_envio=fecha_envio,
            )

            for importe in importes:
                concepto = (
                    f"Abono del {fecha_gasto:%d/%m/%Y}"
                    if importe < 0
                    else f"Gasto del {fecha_gasto:%d/%m/%Y}"
                )

                apunte = ApunteContable(
                    inmueble=contrato.inmueble,
                    fecha=fecha_gasto,
                    naturaleza="GASTO",
                    categoria="GAS_COMUNIDAD",
                    concepto=concepto,
                    tratamiento="REPERCUTIR",
                    criterio_reparto="FECHA",
                    importe_negativo=importe < 0,
                    base=abs(importe),
                    iva_importe=0,
                    retencion_importe=0,
                    total=abs(importe),
                )

                imputacion = ImputacionContrato(
                    apunte=apunte,
                    contrato=contrato,
                    base=abs(importe),
                    iva_importe=0,
                    retencion_importe=0,
                    importe=abs(importe),
                )

                solicitud.lineas.append(
                    SolicitudReembolsoLinea(
                        apunte=apunte,
                        concepto=apunte.concepto,
                        importe=abs(importe),
                    )
                )

                session.add(imputacion)

            session.add(solicitud)

            if solicitud.total != 0:
                movimiento = MovimientoPrevisto(
                    inmueble=contrato.inmueble,
                    contrato=contrato,
                    solicitud_reembolso=solicitud,
                    naturaleza=(
                        "INGRESO"
                        if solicitud.total > 0
                        else "GASTO"
                    ),
                    concepto="Reembolso del histórico",
                    importe_esperado=abs(solicitud.total),
                    estado=estado,
                )

                session.add(movimiento)

                if estado in {"PARCIAL", "CONCILIADO"}:
                    importe_asociado = (
                        abs(solicitud.total)
                        if estado == "CONCILIADO"
                        else abs(solicitud.total) // 2
                    )

                    bancario = MovimientoBancario(
                        fecha=fecha_envio,
                        naturaleza=movimiento.naturaleza,
                        importe=importe_asociado,
                        tipo_original="TRANSFERENCIA",
                        descripcion_original="Cobro de reembolso",
                        huella_importacion=(
                            f"historico-{fecha_envio.isoformat()}"
                        ),
                        estado="CONCILIADO",
                    )

                    session.add(
                        Conciliacion(
                            movimiento_previsto=movimiento,
                            movimiento_bancario=bancario,
                            importe_asociado=importe_asociado,
                        )
                    )

            session.flush()

            return solicitud

        solicitudes = {}

        # Solicitud de un ejercicio anterior.
        solicitudes["antigua"] = crear_solicitud(
            anterior,
            date(2025, 12, 1),
            date(2025, 12, 31),
            [1000],
            "CONCILIADO",
        )

        # Solicitud enviada después de finalizar el contrato.
        solicitudes["pendiente"] = crear_solicitud(
            anterior,
            date(2025, 12, 10),
            date(2026, 1, 10),
            [2000],
            "PENDIENTE",
        )

        solicitudes["parcial"] = crear_solicitud(
            actual,
            date(2026, 1, 15),
            date(2026, 2, 1),
            [3000],
            "PARCIAL",
        )

        solicitudes["cancelada"] = crear_solicitud(
            finalizado,
            date(2025, 12, 1),
            date(2026, 2, 15),
            [5000],
            "CANCELADO",
        )

        solicitudes["negativa"] = crear_solicitud(
            finalizado,
            date(2025, 12, 20),
            date(2026, 6, 1),
            [-6000],
            "PENDIENTE",
        )

        solicitudes["conciliada"] = crear_solicitud(
            actual,
            date(2026, 12, 15),
            date(2026, 12, 31),
            [4000],
            "CONCILIADO",
        )

        # Una solicitud compensada no tiene movimiento previsto.
        solicitudes["cero"] = crear_solicitud(
            actual,
            date(2026, 12, 20),
            date(2026, 12, 31),
            [2500, -2500],
            None,
        )

        # Gasto de 2026 solicitado en el ejercicio siguiente.
        solicitudes["actual"] = crear_solicitud(
            actual,
            date(2026, 12, 30),
            date(2027, 1, 1),
            [7000],
            "PENDIENTE",
        )

        # Otro gasto todavía no se ha incluido en ninguna solicitud.
        gasto_pendiente = ApunteContable(
            inmueble=inmueble_a,
            fecha=date(2026, 11, 15),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Gasto aún no solicitado",
            tratamiento="REPERCUTIR",
            criterio_reparto="FECHA",
            base=1234,
            iva_importe=0,
            retencion_importe=0,
            total=1234,
        )

        session.add(gasto_pendiente)
        session.flush()

        ids = {
            clave: solicitud.id
            for clave, solicitud in solicitudes.items()
        }

        ids.update({
            "inmueble_a": inmueble_a.id,
            "inmueble_b": inmueble_b.id,
            "contrato_anterior": anterior.id,
            "contrato_actual": actual.id,
            "contrato_finalizado": finalizado.id,
            "gasto_pendiente": gasto_pendiente.id,
        })

        session.commit()

    client = app.test_client()
    _seleccionar_base(client)

    return client, ids


def _ids_historico_reembolsos(html):
    """Obtiene los identificadores de las solicitudes visibles."""

    return [
        int(identificador)
        for identificador in re.findall(
            r'data-solicitud-id="(\d+)"',
            html,
        )
    ]


def _fila_historico_reembolso(html, solicitud_id):
    """Localiza una solicitud concreta dentro del histórico."""

    coincidencia = re.search(
        rf'<tr[^>]*data-solicitud-id="{solicitud_id}"'
        rf'[^>]*>(.*?)</tr>',
        html,
        re.DOTALL,
    )

    assert coincidencia is not None

    return coincidencia.group(1)


def _opciones_historico_reembolsos(html, nombre):
    """Obtiene los valores numéricos de un selector."""

    coincidencia = re.search(
        rf'<select[^>]*name="{nombre}"[^>]*>'
        rf'(.*?)</select>',
        html,
        re.DOTALL,
    )

    assert coincidencia is not None

    return {
        int(valor)
        for valor in re.findall(
            r'<option[^>]*value="(\d+)"',
            coincidencia.group(1),
        )
    }





def test_reembolsos_muestra_gastos_pendientes(app) -> None:

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)

        apunte = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 8, 13),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Agua",
            base=2839,
            tratamiento="REPERCUTIR",
        )

        session.add(apunte)
        session.commit()

    client = app.test_client()
    _seleccionar_base(client)

    response = client.get(
        "/reembolsos/"
    )

    assert response.status_code == 200

    assert "LOCAL-A" in response.text
    assert "Empresa Inquilina, S.L." in response.text
    assert "Agua" in response.text
    assert "28,39" in response.text
    assert "Preparar solicitud" in response.text


def test_reembolsos_pendientes_muestra_importes_negativos(app) -> None:
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)
        categorias = _categorias_gastos()

        # El usuario registra un gasto repercutible de 100 €.
        gasto = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=categorias,
            fecha=date(2026, 10, 1),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Comunidad octubre",
            base=10000,
            tratamiento="REPERCUTIR",
        )

        # También registra una devolución de 30,25 €.
        devolucion = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=categorias,
            fecha=date(2026, 10, 15),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Devolución de comunidad",
            base=3025,
            importe_negativo=True,
            tratamiento="REPERCUTIR",
        )

        session.add_all([gasto, devolucion])
        session.commit()

    client = app.test_client()
    _seleccionar_base(client)

    # El usuario consulta los gastos pendientes de repercutir.
    response = client.get("/reembolsos/")

    assert response.status_code == 200

    # El gasto normal conserva su importe positivo.
    assert "Comunidad octubre" in response.text
    assert "100,00" in response.text

    # La devolución debe aparecer con signo negativo.
    assert "Devolución de comunidad" in response.text
    assert "-30,25" in response.text


def test_reembolsos_prepara_solicitud(app) -> None:

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)

        apunte = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 8, 13),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Agua",
            base=2839,
            tratamiento="REPERCUTIR",
        )

        session.add(apunte)
        session.commit()

        contrato_id = contrato.id
        apunte_id = apunte.id

    client = app.test_client()
    _seleccionar_base(client)

    response = client.post(
        f"/reembolsos/{contrato_id}/preparar",
        data={
            "origen": f"A:{apunte_id}",
        },
    )

    assert response.status_code == 200

    assert "Solicitud de reembolso" in response.text
    assert "LOCAL-A" in response.text
    assert "Empresa Inquilina, S.L." in response.text
    assert "Agua" in response.text

    assert response.text.count(
        "28,39"
    ) >= 2

    assert "Texto para el correo" in response.text
    assert "Marcar como enviado" in response.text


@pytest.mark.parametrize(
    ("devolucion", "texto_esperado"),
    [
        (
            3000,
            "Total a abonar: 70,00 €.",
        ),
        (
            10000,
            "Los importes se compensan íntegramente. "
            "No queda ninguna cantidad pendiente de "
            "abonar o devolver.",
        ),
        (
            12000,
            "Total a tu favor: 20,00 €.",
        ),
    ],
)
def test_texto_solicitud_distingue_cobro_devolucion_y_compensacion(
    app,
    devolucion: int,
    texto_esperado: str,
) -> None:
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)
        categorias = _categorias_gastos()

        # El usuario registra un gasto repercutible de 100 €.
        gasto = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=categorias,
            fecha=date(2026, 10, 1),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Comunidad octubre",
            base=10000,
            tratamiento="REPERCUTIR",
        )

        # Registra una devolución que puede ser menor,
        # igual o mayor que el gasto original.
        abono = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=categorias,
            fecha=date(2026, 10, 15),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Devolución comunidad",
            base=devolucion,
            importe_negativo=True,
            tratamiento="REPERCUTIR",
        )

        session.add_all([gasto, abono])
        session.commit()

        contrato_id = contrato.id
        gasto_id = gasto.id
        abono_id = abono.id

    client = app.test_client()
    _seleccionar_base(client)

    # El usuario selecciona ambos apuntes y prepara la solicitud.
    response = client.post(
        f"/reembolsos/{contrato_id}/preparar",
        data={
            "origen": [
                f"A:{gasto_id}",
                f"A:{abono_id}",
            ],
        },
    )

    assert response.status_code == 200

    # La revisión conserva el desglose de los dos conceptos.
    assert "Comunidad octubre" in response.text
    assert "Devolución comunidad" in response.text

    # El texto del correo explica quién debe pagar
    # o si ambos importes se compensan.
    assert texto_esperado in response.text


def test_texto_solicitud_no_duplica_periodo_del_concepto(
    app,
) -> None:
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)
        categorias = _categorias_gastos()

        # El usuario registra un gasto cuyo concepto ya incluye
        # el período al que corresponde.
        apunte = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=categorias,
            fecha=date(2026, 10, 31),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto=(
                "Comunidad octubre "
                "del 01/10/2026 al 31/10/2026"
            ),
            base=10000,
            periodo_desde=date(2026, 10, 1),
            periodo_hasta=date(2026, 10, 31),
            dia_hasta_incluido=True,
            tratamiento="REPERCUTIR",
        )

        session.add(apunte)
        session.commit()

        contrato_id = contrato.id
        apunte_id = apunte.id

    client = app.test_client()
    _seleccionar_base(client)

    # El usuario prepara una solicitud para este gasto.
    response = client.post(
        f"/reembolsos/{contrato_id}/preparar",
        data={
            "origen": f"A:{apunte_id}",
        },
    )

    assert response.status_code == 200

    # El texto para el correo utiliza el concepto original,
    # sin añadir otra vez el período.
    assert (
        "- Comunidad octubre del 01/10/2026 al 31/10/2026, "
        "de 100,00 €."
    ) in response.text

    # No debe aparecer la repetición del período.
    assert (
        "del 01/10/2026 al 31/10/2026, "
        "del 01/10/2026 al 31/10/2026"
    ) not in response.text


def test_reembolsos_rechaza_preparar_sin_gastos(app) -> None:

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)
        contrato_id = contrato.id

    client = app.test_client()
    _seleccionar_base(client)

    response = client.post(
        f"/reembolsos/{contrato_id}/preparar",
        data={},
    )

    assert response.status_code == 400
    assert (
        "Debe seleccionarse al menos un gasto."
        in response.text
    )


def test_reembolsos_revision_muestra_explicacion_del_prorrateo(app) -> None:

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(
            session,
            fecha_inicio=date(2026, 7, 1),
        )

        apunte = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 8, 13),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Agua. 01/06/2026 al 01/08/2026",
            base=2839,
            periodo_desde=date(2026, 6, 1),
            periodo_hasta=date(2026, 8, 1),
            dia_hasta_incluido=False,
            tratamiento="REPERCUTIR",
        )

        session.add(apunte)
        session.commit()

        contrato_id = contrato.id
        apunte_id = apunte.id

    client = app.test_client()
    _seleccionar_base(client)

    response = client.post(
        f"/reembolsos/{contrato_id}/preparar",
        data={
            "origen": f"A:{apunte_id}",
        },
    )

    assert response.status_code == 200

    # Tabla de revisión.
    assert "28,39" in response.text
    assert "14,43" in response.text

    # Explicación copiable.
    assert "31 de los 61 días" in response.text
    assert "28,39" in response.text
    assert "31" in response.text
    assert "61" in response.text
    assert "14,43" in response.text


@pytest.mark.parametrize(
    ("importe_negativo", "texto_esperado", "calculo_esperado"),
    [
        (
            False,
            "Te corresponde abonar 31 de los 61 días",
            "28,39 × 31 / 61 = 14,43 €",
        ),
        (
            True,
            "Te corresponde una devolución por 31 de los 61 días",
            "-28,39 × 31 / 61 = -14,43 €",
        ),
    ],
)
def test_texto_reembolso_prorrateado_respeta_signo(
    app,
    importe_negativo: bool,
    texto_esperado: str,
    calculo_esperado: str,
) -> None:
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(
            session,
            fecha_inicio=date(2026, 7, 1),
        )

        # El usuario registra un gasto o una devolución
        # cuyo período empieza antes del contrato.
        apunte = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 8, 13),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Agua. 01/06/2026 al 01/08/2026",
            base=2839,
            importe_negativo=importe_negativo,
            periodo_desde=date(2026, 6, 1),
            periodo_hasta=date(2026, 8, 1),
            dia_hasta_incluido=False,
            tratamiento="REPERCUTIR",
        )

        session.add(apunte)
        session.commit()

        contrato_id = contrato.id
        apunte_id = apunte.id

    client = app.test_client()
    _seleccionar_base(client)

    # El usuario prepara la solicitud y consulta
    # la explicación que copiará al correo.
    response = client.post(
        f"/reembolsos/{contrato_id}/preparar",
        data={
            "origen": f"A:{apunte_id}",
        },
    )

    assert response.status_code == 200

    assert texto_esperado in response.text
    assert calculo_esperado in response.text

    if importe_negativo:
        # Una devolución no debe describirse como
        # una cantidad que el inquilino debe abonar.
        assert (
            "Te corresponde abonar"
            not in response.text
        )


def test_reembolsos_rechaza_origen_que_no_esta_pendiente(app) -> None:

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)
        contrato_id = contrato.id

    client = app.test_client()
    _seleccionar_base(client)

    response = client.post(
        f"/reembolsos/{contrato_id}/preparar",
        data={
            "origen": "A:999999",
        },
    )

    assert response.status_code == 400
    assert (
        "ya no está pendiente"
        in response.text
    )


def test_marcar_reembolso_como_enviado_persiste_todos_los_efectos(app) -> None:

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)

        apunte = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 8, 13),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Agua",
            base=2839,
            tratamiento="REPERCUTIR",
        )

        session.add(apunte)
        session.commit()

        contrato_id = contrato.id
        apunte_id = apunte.id

    client = app.test_client()
    _seleccionar_base(client)

    response = client.post(
        f"/reembolsos/{contrato_id}/enviar",
        data={
            "origen": f"A:{apunte_id}",
        },
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        "/reembolsos/"
    )

    with session_factory() as session:
        solicitud = session.scalar(
            select(SolicitudReembolso)
        )

        assert solicitud is not None
        assert solicitud.contrato_id == contrato_id
        assert solicitud.fecha_envio == date.today()
        assert solicitud.total == 2839

        assert len(solicitud.lineas) == 1

        linea = solicitud.lineas[0]

        assert linea.apunte_id == apunte_id
        assert linea.importe == 2839

        imputacion = session.scalar(
            select(ImputacionContrato)
        )

        assert imputacion is not None
        assert imputacion.apunte_id == apunte_id
        assert imputacion.contrato_id == contrato_id
        assert imputacion.importe == 2839

        movimiento = session.scalar(
            select(MovimientoPrevisto)
            .where(
                MovimientoPrevisto
                .solicitud_reembolso_id
                == solicitud.id
            )
        )

        assert movimiento is not None
        assert movimiento.naturaleza == "INGRESO"
        assert movimiento.importe_esperado == 2839
        assert movimiento.estado == "PENDIENTE"
        assert movimiento.apunte_id is None
        assert movimiento.contrato_id == contrato_id
        assert movimiento.fecha_prevista_desde is None
        assert movimiento.fecha_prevista_hasta is None
        assert (
            movimiento.contraparte
            == "Empresa Inquilina, S.L."
        )

        response = client.get(
            "/reembolsos/"
        )

        assert "Agua" not in response.text


@pytest.mark.parametrize(
    ("devolucion", "saldo", "naturaleza_prevista"),
    [
        (10000, 0, None),
        (12000, -2000, "GASTO"),
    ],
)
def test_marcar_reembolso_negativo_como_enviado(
    app,
    devolucion: int,
    saldo: int,
    naturaleza_prevista: str | None,
) -> None:
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)
        categorias = _categorias_gastos()

        # El usuario registra un gasto repercutible de 100 €.
        gasto = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=categorias,
            fecha=date(2026, 10, 1),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Comunidad octubre",
            base=10000,
            tratamiento="REPERCUTIR",
        )

        # Posteriormente registra una devolución repercutible.
        abono = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=categorias,
            fecha=date(2026, 10, 15),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Devolución comunidad",
            base=devolucion,
            importe_negativo=True,
            tratamiento="REPERCUTIR",
        )

        session.add_all([gasto, abono])
        session.commit()

        contrato_id = contrato.id
        gasto_id = gasto.id
        abono_id = abono.id

    client = app.test_client()
    _seleccionar_base(client)

    # El usuario selecciona ambos apuntes y marca
    # la solicitud como enviada.
    response = client.post(
        f"/reembolsos/{contrato_id}/enviar",
        data={
            "origen": [
                f"A:{gasto_id}",
                f"A:{abono_id}",
            ],
        },
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        "/reembolsos/"
    )

    with session_factory() as session:
        solicitud = session.scalar(
            select(SolicitudReembolso)
        )

        assert solicitud is not None
        assert solicitud.contrato_id == contrato_id
        assert solicitud.total == saldo
        assert len(solicitud.lineas) == 2

        # Las líneas persistidas mantienen importes positivos.
        importes = {
            linea.apunte_id: linea.importe
            for linea in solicitud.lineas
        }

        assert importes == {
            gasto_id: 10000,
            abono_id: devolucion,
        }

        # Los dos apuntes tienen sus imputaciones registradas.
        imputaciones = session.scalars(
            select(ImputacionContrato).where(
                ImputacionContrato.contrato_id == contrato_id
            )
        ).all()

        assert len(imputaciones) == 2

        if saldo == 0:
            # No hay movimiento bancario que conciliar.
            assert solicitud.movimiento_previsto is None
        else:
            # El saldo negativo genera un pago previsto.
            movimiento = solicitud.movimiento_previsto

            assert movimiento is not None
            assert movimiento.naturaleza == naturaleza_prevista
            assert movimiento.importe_esperado == abs(saldo)
            assert movimiento.estado == "PENDIENTE"

    # Los apuntes ya registrados no vuelven a aparecer
    # como pendientes de repercutir.
    response = client.get("/reembolsos/")

    assert response.status_code == 200
    assert "No hay gastos pendientes de repercutir." in response.text


def test_reembolsos_lista_solicitud_con_saldo_cero(app) -> None:
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato_id, apunte_ids = (
            _crear_apuntes_compensados(session)
        )

    client = app.test_client()
    _seleccionar_base(client)

    # El usuario confirma una solicitud cuyos importes se compensan.
    response = client.post(
        f"/reembolsos/{contrato_id}/enviar",
        data={
            "origen": [
                f"A:{apunte_id}"
                for apunte_id in apunte_ids
            ],
        },
    )

    assert response.status_code == 302

    with session_factory() as session:
        solicitud = session.scalar(
            select(SolicitudReembolso)
        )

        assert solicitud is not None
        assert solicitud.total == 0
        assert solicitud.movimiento_previsto is None

        solicitud_id = solicitud.id

    # El usuario consulta las solicitudes enviadas.
    response = client.get("/reembolsos/")

    assert response.status_code == 200

    # La compensación debe aparecer aunque no exista previsto.
    assert "Solicitudes enviadas" in response.text
    assert "0,00" in response.text
    assert "Sin movimiento" in response.text

    # Debe ofrecer la posibilidad de deshacerla.
    assert (
        f"/reembolsos/{solicitud_id}/eliminar"
        in response.text
    )
    assert "Eliminar solicitud" in response.text


def test_eliminar_solicitud_reembolso_restaura_gasto_pendiente(
    app,
) -> None:
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)

        apunte = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 8, 13),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Agua",
            base=2839,
            tratamiento="REPERCUTIR",
        )

        session.add(apunte)
        session.commit()

        contrato_id = contrato.id
        apunte_id = apunte.id

    client = app.test_client()
    _seleccionar_base(client)

    # El usuario prepara y marca la solicitud como enviada.
    response = client.post(
        f"/reembolsos/{contrato_id}/enviar",
        data={
            "origen": f"A:{apunte_id}",
        },
    )

    assert response.status_code == 302

    with session_factory() as session:
        solicitud = session.scalar(
            select(SolicitudReembolso)
        )

        assert solicitud is not None
        solicitud_id = solicitud.id

        assert session.scalar(
            select(ImputacionContrato)
        ) is not None

        assert session.scalar(
            select(MovimientoPrevisto)
            .where(
                MovimientoPrevisto
                .solicitud_reembolso_id
                == solicitud_id
            )
        ) is not None

    # El usuario deshace la solicitud mientras el cobro sigue pendiente.
    response = client.post(
        f"/reembolsos/{solicitud_id}/eliminar"
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        "/reembolsos/"
    )

    with session_factory() as session:
        assert session.get(
            SolicitudReembolso,
            solicitud_id,
        ) is None

        assert session.scalar(
            select(SolicitudReembolsoLinea)
        ) is None

        assert session.scalar(
            select(ImputacionContrato)
        ) is None

        assert session.scalar(
            select(MovimientoPrevisto)
            .where(
                MovimientoPrevisto
                .solicitud_reembolso_id
                == solicitud_id
            )
        ) is None

    # El gasto vuelve a aparecer entre los pendientes.
    response = client.get(
        "/reembolsos/"
    )

    assert response.status_code == 200
    assert "Agua" in response.text
    assert "28,39" in response.text


def test_eliminar_solicitud_reembolso_rechaza_movimiento_conciliado(
    app,
) -> None:
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)

        apunte = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 8, 13),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Agua",
            base=2839,
            tratamiento="REPERCUTIR",
        )

        session.add(apunte)
        session.commit()

        contrato_id = contrato.id
        apunte_id = apunte.id

    client = app.test_client()
    _seleccionar_base(client)

    response = client.post(
        f"/reembolsos/{contrato_id}/enviar",
        data={
            "origen": f"A:{apunte_id}",
        },
    )

    assert response.status_code == 302

    with session_factory() as session:
        solicitud = session.scalar(
            select(SolicitudReembolso)
        )

        assert solicitud is not None
        solicitud_id = solicitud.id

        movimiento = solicitud.movimiento_previsto

        assert movimiento is not None

        movimiento.estado = "CONCILIADO"
        session.commit()

    response = client.post(
        f"/reembolsos/{solicitud_id}/eliminar"
    )

    assert response.status_code == 400
    assert (
        "movimiento conciliado"
        in response.text
    )

    # Nada se ha eliminado.
    with session_factory() as session:
        solicitud = session.get(
            SolicitudReembolso,
            solicitud_id,
        )

        assert solicitud is not None
        assert len(solicitud.lineas) == 1

        assert session.scalar(
            select(ImputacionContrato)
        ) is not None

        movimiento = solicitud.movimiento_previsto

        assert movimiento is not None
        assert movimiento.estado == "CONCILIADO"


def test_eliminar_solicitud_saldo_cero_restaura_pendientes(
    app,
) -> None:
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato_id, apunte_ids = (
            _crear_apuntes_compensados(session)
        )

    client = app.test_client()
    _seleccionar_base(client)

    # El usuario confirma la compensación de ambos apuntes.
    response = client.post(
        f"/reembolsos/{contrato_id}/enviar",
        data={
            "origen": [
                f"A:{apunte_id}"
                for apunte_id in apunte_ids
            ],
        },
    )

    assert response.status_code == 302

    with session_factory() as session:
        solicitud = session.scalar(
            select(SolicitudReembolso)
        )

        assert solicitud is not None
        assert solicitud.total == 0

        solicitud_id = solicitud.id

        # Ambos apuntes tienen imputaciones persistidas.
        imputaciones = session.scalars(
            select(ImputacionContrato).where(
                ImputacionContrato.contrato_id
                == contrato_id
            )
        ).all()

        assert len(imputaciones) == 2

    # El usuario elimina la solicitud de saldo cero.
    response = client.post(
        f"/reembolsos/{solicitud_id}/eliminar"
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        "/reembolsos/"
    )

    with session_factory() as session:
        # La solicitud y sus líneas han desaparecido.
        assert session.get(
            SolicitudReembolso,
            solicitud_id,
        ) is None

        assert session.scalars(
            select(SolicitudReembolsoLinea)
        ).all() == []

        # También desaparecen las imputaciones.
        assert session.scalars(
            select(ImputacionContrato)
        ).all() == []

        # Los apuntes contables originales se conservan.
        apuntes = session.scalars(
            select(ApunteContable).where(
                ApunteContable.id.in_(apunte_ids)
            )
        ).all()

        assert len(apuntes) == 2

    # Los dos apuntes vuelven a aparecer pendientes de repercutir.
    response = client.get("/reembolsos/")

    assert response.status_code == 200
    assert "Comunidad octubre" in response.text
    assert "Devolución comunidad" in response.text


def test_reembolsos_muestra_solicitud_enviada_y_permite_eliminarla(
    app,
) -> None:
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)

        apunte = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 8, 13),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Agua",
            base=2839,
            tratamiento="REPERCUTIR",
        )

        session.add(apunte)
        session.commit()

        contrato_id = contrato.id
        apunte_id = apunte.id

    client = app.test_client()
    _seleccionar_base(client)

    client.post(
        f"/reembolsos/{contrato_id}/enviar",
        data={
            "origen": f"A:{apunte_id}",
        },
    )

    response = client.get(
        "/reembolsos/"
    )

    assert response.status_code == 200

    assert "Solicitudes enviadas" in response.text
    assert "LOCAL-A" in response.text
    assert "Empresa Inquilina, S.L." in response.text
    assert "28,39" in response.text
    assert "PENDIENTE" in response.text
    assert "Eliminar solicitud" in response.text


def test_reembolsos_no_ofrece_eliminar_solicitud_conciliada(
    app,
) -> None:
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)

        apunte = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 8, 13),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Agua",
            base=2839,
            tratamiento="REPERCUTIR",
        )

        session.add(apunte)
        session.commit()

        contrato_id = contrato.id
        apunte_id = apunte.id

    client = app.test_client()
    _seleccionar_base(client)

    client.post(
        f"/reembolsos/{contrato_id}/enviar",
        data={
            "origen": f"A:{apunte_id}",
        },
    )

    with session_factory() as session:
        solicitud = session.scalar(
            select(SolicitudReembolso)
        )

        solicitud.movimiento_previsto.estado = (
            "CONCILIADO"
        )

        session.commit()

    response = client.get(
        "/reembolsos/"
    )

    assert response.status_code == 200
    assert "CONCILIADO" not in response.text
    assert "Eliminar solicitud" not in response.text


def test_reembolsos_asume_gastos_seleccionados(
    app,
) -> None:
    """Persiste los gastos asumidos sin generar reembolsos."""

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato_id, apunte_ids = (
            _crear_apuntes_compensados(session)
        )

    client = app.test_client()
    _seleccionar_base(client)

    # El usuario selecciona el gasto y su devolución.
    response = client.post(
        f"/reembolsos/{contrato_id}/asumir",
        data={
            "origen": [
                f"A:{apunte_id}"
                for apunte_id in apunte_ids
            ],
        },
    )

    assert response.status_code == 302

    # Comprueba los efectos persistidos de la operación.
    with session_factory() as session:
        imputaciones = session.scalars(
            select(ImputacionContrato)
        ).all()

        assert len(imputaciones) == 2

        assert all(
            imputacion.asumido_por_propietario is True
            for imputacion in imputaciones
        )

        assert all(
            imputacion.contrato_id == contrato_id
            for imputacion in imputaciones
        )

        assert {
            imputacion.apunte_id
            for imputacion in imputaciones
        } == set(apunte_ids)

        assert session.scalars(
            select(SolicitudReembolso)
        ).all() == []

        assert session.scalars(
            select(MovimientoPrevisto)
        ).all() == []


def test_reembolsos_asumir_rechaza_seleccion_obsoleta(
    app,
) -> None:
    """No permite asumir nuevamente un gasto ya gestionado."""

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato_id, apunte_ids = (
            _crear_apuntes_compensados(session)
        )

    client = app.test_client()
    _seleccionar_base(client)

    url = f"/reembolsos/{contrato_id}/asumir"

    # El usuario asume el primero de los gastos.
    response = client.post(
        url,
        data={
            "origen": [f"A:{apunte_ids[0]}"],
        },
    )

    assert response.status_code == 302

    # Desde una página obsoleta intenta asumir ambos gastos.
    response = client.post(
        url,
        data={
            "origen": [
                f"A:{apunte_id}"
                for apunte_id in apunte_ids
            ],
        },
    )

    assert response.status_code == 400

    # La selección incorrecta no produce efectos parciales.
    with session_factory() as session:
        imputacion = session.scalars(
            select(ImputacionContrato)
        ).one()

        assert imputacion.apunte_id == apunte_ids[0]
        assert imputacion.asumido_por_propietario is True


def test_reembolsos_asumir_rechaza_seleccion_vacia(
    app,
) -> None:
    """Exige seleccionar al menos un gasto."""

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(session)
        contrato_id = contrato.id

    client = app.test_client()
    _seleccionar_base(client)

    response = client.post(
        f"/reembolsos/{contrato_id}/asumir",
        data={},
    )

    assert response.status_code == 400

    with session_factory() as session:
        assert session.scalars(
            select(ImputacionContrato)
        ).all() == []


def test_reembolsos_restaura_gasto_asumido(
    app,
) -> None:
    """Restaura únicamente el gasto asumido seleccionado."""

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato_id, apunte_ids = (
            _crear_apuntes_compensados(session)
        )

    client = app.test_client()
    _seleccionar_base(client)

    # El usuario asume ambos gastos.
    response = client.post(
        f"/reembolsos/{contrato_id}/asumir",
        data={
            "origen": [
                f"A:{apunte_id}"
                for apunte_id in apunte_ids
            ],
        },
    )

    assert response.status_code == 302

    with session_factory() as session:
        imputacion = session.scalars(
            select(ImputacionContrato).where(
                ImputacionContrato.apunte_id == apunte_ids[0]
            )
        ).one()

        imputacion_id = imputacion.id

    # Decide restaurar únicamente el primero.
    response = client.post(
        f"/reembolsos/{imputacion_id}/restaurar"
    )

    assert response.status_code == 302

    # Comprueba que el otro gasto sigue asumido.
    with session_factory() as session:
        imputacion = session.scalars(
            select(ImputacionContrato)
        ).one()

        assert imputacion.apunte_id == apunte_ids[1]
        assert imputacion.asumido_por_propietario is True

    # El gasto restaurado vuelve a aparecer entre los pendientes.
    response = client.get("/reembolsos/")

    assert response.status_code == 200
    assert f'value="A:{apunte_ids[0]}"' in response.text
    assert f'value="A:{apunte_ids[1]}"' not in response.text


def test_reembolsos_restaurar_rechaza_imputacion_no_asumida(
    app,
) -> None:
    """No permite eliminar imputaciones ordinarias."""

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato_id, apunte_ids = (
            _crear_apuntes_compensados(session)
        )

        imputacion = ImputacionContrato(
            apunte_id=apunte_ids[0],
            contrato_id=contrato_id,
            base=10000,
            iva_importe=0,
            retencion_importe=0,
            importe=10000,
            asumido_por_propietario=False,
        )

        session.add(imputacion)
        session.commit()

        imputacion_id = imputacion.id

    client = app.test_client()
    _seleccionar_base(client)

    response = client.post(
        f"/reembolsos/{imputacion_id}/restaurar"
    )

    assert response.status_code == 400
    assert "no ha sido asumido" in response.text

    with session_factory() as session:
        imputacion = session.get(
            ImputacionContrato,
            imputacion_id,
        )

        assert imputacion is not None
        assert imputacion.asumido_por_propietario is False


def test_reembolsos_restaurar_rechaza_imputacion_inexistente(
    app,
) -> None:
    """Devuelve un error si la imputación no existe."""

    client = app.test_client()
    _seleccionar_base(client)

    response = client.post(
        "/reembolsos/9999/restaurar"
    )

    assert response.status_code == 404
    assert "Imputación no encontrada" in response.text


def test_reembolsos_muestra_gastos_asumidos(
    app,
) -> None:
    """Muestra los gastos asumidos y permite restaurarlos."""

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato_id, apunte_ids = (
            _crear_apuntes_compensados(session)
        )

    client = app.test_client()
    _seleccionar_base(client)

    # El usuario asume ambos gastos.
    response = client.post(
        f"/reembolsos/{contrato_id}/asumir",
        data={
            "origen": [
                f"A:{apunte_id}"
                for apunte_id in apunte_ids
            ],
        },
    )

    assert response.status_code == 302

    with session_factory() as session:
        imputacion_ids = session.scalars(
            select(ImputacionContrato.id)
        ).all()

    # Consulta los reembolsos del ejercicio.
    response = client.get(
        "/reembolsos/?ejercicio=2026"
    )

    assert response.status_code == 200

    assert (
        "Gastos asumidos por el propietario"
        in response.text
    )

    assert "LOCAL-A" in response.text
    assert "Empresa Inquilina, S.L." in response.text
    assert "Comunidad octubre" in response.text
    assert "Devolución comunidad" in response.text
    assert "Restaurar pendiente" in response.text
    assert 'name="ejercicio"' in response.text

    for imputacion_id in imputacion_ids:
        assert (
            f"/reembolsos/{imputacion_id}/restaurar"
            in response.text
        )

    # Ninguno de los gastos sigue pendiente de repercutir.
    assert (
        "No hay gastos pendientes de repercutir."
        in response.text
    )


@pytest.mark.parametrize(
    "ejercicio",
    [None, date.today().year, date.today().year - 1],
)
def test_reembolsos_filtra_gastos_asumidos_por_ejercicio(
    app,
    ejercicio,
) -> None:
    """El ejercicio seleccionado sólo filtra los gastos asumidos."""

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    anio_actual = date.today().year
    anio_anterior = anio_actual - 1

    with session_factory() as session:
        contrato = _crear_contrato(
            session,
            fecha_inicio=date(anio_anterior, 1, 1),
        )

        categorias = _categorias_gastos()

        # El usuario registra gastos de dos ejercicios.
        for anio in (anio_anterior, anio_actual):
            apunte = crear_apunte_contable(
                inmueble=contrato.inmueble,
                categorias=categorias,
                fecha=date(anio, 3, 1),
                naturaleza="GASTO",
                categoria="GAS_COMUNIDAD",
                concepto=f"Gasto asumido {anio}",
                base=10000,
                tratamiento="REPERCUTIR",
            )

            imputacion = ImputacionContrato(
                apunte=apunte,
                contrato=contrato,
                base=10000,
                iva_importe=0,
                retencion_importe=0,
                importe=10000,
                asumido_por_propietario=True,
            )

            session.add_all([apunte, imputacion])

        # Conserva además un gasto pendiente del año anterior.
        pendiente = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=categorias,
            fecha=date(anio_anterior, 5, 1),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Gasto antiguo pendiente",
            base=5000,
            tratamiento="REPERCUTIR",
        )

        session.add(pendiente)
        session.commit()

    client = app.test_client()
    _seleccionar_base(client)

    # Consulta la pantalla seleccionando o no un ejercicio.
    url = "/reembolsos/"

    if ejercicio is not None:
        url += f"?ejercicio={ejercicio}"

    response = client.get(url)

    assert response.status_code == 200

    seleccionado = (
        anio_actual
        if ejercicio is None
        else ejercicio
    )

    no_seleccionado = (
        anio_anterior
        if seleccionado == anio_actual
        else anio_actual
    )

    assert (
        f"Gasto asumido {seleccionado}"
        in response.text
    )

    assert (
        f"Gasto asumido {no_seleccionado}"
        not in response.text
    )

    # Los pendientes no se filtran por ejercicio.
    assert "Gasto antiguo pendiente" in response.text


def test_reembolsos_ofrece_asumir_gastos(
    app,
) -> None:
    """Ofrece la opción de asumir los gastos seleccionados."""

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato_id, _ = (
            _crear_apuntes_compensados(session)
        )

    client = app.test_client()
    _seleccionar_base(client)

    response = client.get("/reembolsos/")

    assert response.status_code == 200
    assert "Preparar solicitud" in response.text
    assert "Asumir gasto" in response.text

    assert (
        f'formaction="/reembolsos/{contrato_id}/asumir"'
        in response.text
    )


def test_reembolsos_restaurar_conserva_ejercicio(
    app,
) -> None:
    """Mantiene el ejercicio seleccionado tras restaurar un gasto."""

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    ejercicio = date.today().year - 1

    with session_factory() as session:
        contrato = _crear_contrato(
            session,
            fecha_inicio=date(ejercicio, 1, 1),
        )

        # El usuario tiene dos gastos asumidos de un ejercicio anterior.
        imputaciones = []

        for dia in (1, 15):
            apunte = crear_apunte_contable(
                inmueble=contrato.inmueble,
                categorias=_categorias_gastos(),
                fecha=date(ejercicio, 10, dia),
                naturaleza="GASTO",
                categoria="GAS_COMUNIDAD",
                concepto=f"Gasto {dia}",
                base=10000,
                tratamiento="REPERCUTIR",
            )

            imputacion = ImputacionContrato(
                apunte=apunte,
                contrato=contrato,
                base=10000,
                iva_importe=0,
                retencion_importe=0,
                importe=10000,
                asumido_por_propietario=True,
            )

            session.add_all([apunte, imputacion])
            imputaciones.append(imputacion)

        session.commit()

        imputacion_id = imputaciones[0].id

    client = app.test_client()
    _seleccionar_base(client)

    # Consulta los gastos asumidos del ejercicio anterior.
    response = client.get(
        f"/reembolsos/?ejercicio={ejercicio}"
    )

    assert response.status_code == 200
    assert f'name="ejercicio"' in response.text
    assert 'type="hidden"' in response.text

    # Restaura uno de los gastos sin cambiar de ejercicio.
    response = client.post(
        f"/reembolsos/{imputacion_id}/restaurar",
        data={
            "ejercicio": str(ejercicio),
        },
    )

    assert response.status_code == 302

    assert response.headers["Location"] == (
        f"/reembolsos/?ejercicio={ejercicio}"
    )

    # El otro gasto asumido continúa visible.
    response = client.get(
        response.headers["Location"]
    )

    assert response.status_code == 200
    assert "Gasto 15" in response.text


def test_reembolsos_bloquea_reparto_excesivo(app) -> None:
    """Informa del conflicto e impide nuevas imputaciones."""

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato_actual = _crear_contrato(
            session,
            fecha_inicio=date(2026, 10, 1),
        )

        contrato_anterior = Contrato(
            inmueble=contrato_actual.inmueble,
            fecha_inicio=date(2026, 1, 1),
            fecha_fin=date(2026, 9, 30),
            fecha_vencimiento=date(2026, 9, 30),
            genera_factura=True,
            fecha_inicio_facturacion=date(2026, 1, 1),
            fianza=0,
            direccion_facturacion="Dirección",
            poblacion_facturacion="Pontevedra",
            provincia_facturacion="Pontevedra",
            concepto_factura="Alquiler",
        )

        # El usuario tiene registrado un gasto anual.
        apunte = crear_apunte_contable(
            inmueble=contrato_actual.inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 10, 1),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Tasa anual",
            base=12700,
            periodo_desde=date(2026, 1, 1),
            periodo_hasta=date(2026, 12, 31),
            dia_hasta_incluido=True,
            tratamiento="REPERCUTIR",
        )

        # El gasto completo ya se había atribuido
        # al contrato actual en una solicitud anterior.
        imputacion = ImputacionContrato(
            apunte=apunte,
            contrato=contrato_actual,
            importe=12700,
            base=12700,
            iva_importe=0,
            retencion_importe=0,
        )

        solicitud = SolicitudReembolso(
            contrato=contrato_actual,
            fecha_envio=date(2026, 12, 9),
        )

        solicitud.lineas.append(
            SolicitudReembolsoLinea(
                apunte=apunte,
                concepto=apunte.concepto,
                importe=12700,
            )
        )

        movimiento = MovimientoPrevisto(
            inmueble=contrato_actual.inmueble,
            contrato=contrato_actual,
            solicitud_reembolso=solicitud,
            naturaleza="INGRESO",
            concepto="Reembolso. Tasa anual",
            importe_esperado=12700,
            estado="CANCELADO",
        )

        # Existe otro gasto que sí puede repercutirse
        # al contrato anterior con normalidad.
        otro_apunte = crear_apunte_contable(
            inmueble=contrato_actual.inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 7, 1),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Otro gasto",
            base=2000,
            tratamiento="REPERCUTIR",
        )

        session.add_all([
            contrato_anterior,
            apunte,
            imputacion,
            solicitud,
            movimiento,
            otro_apunte,
        ])
        session.commit()

        contrato_id = contrato_anterior.id
        apunte_id = apunte.id
        otro_apunte_id = otro_apunte.id

    client = app.test_client()
    _seleccionar_base(client)

    # El usuario consulta los reembolsos pendientes.
    response = client.get("/reembolsos/")

    assert response.status_code == 200

    html = response.get_data(as_text=True)

    # La pantalla informa del reparto incompatible.
    assert "Repartos pendientes de revisión" in html
    assert "Tasa anual" in html

    # El usuario puede investigar el origen del conflicto.
    assert (
        f'href="/conciliacion/relaciones/apunte/{apunte_id}"'
        in html
    )

    # El gasto bloqueado no se puede seleccionar.
    assert f'value="A:{apunte_id}"' not in html

    # Los restantes gastos se pueden gestionar normalmente.
    assert f'value="A:{otro_apunte_id}"' in html

    # Desde una página obsoleta, el usuario intenta
    # preparar, confirmar o asumir el gasto bloqueado.
    for accion in ("preparar", "enviar", "asumir"):
        response = client.post(
            f"/reembolsos/{contrato_id}/{accion}",
            data={
                "origen": [
                    f"A:{otro_apunte_id}",
                    f"A:{apunte_id}",
                ],
            },
        )

        assert response.status_code == 400

    # Ninguno de los intentos produce efectos parciales.
    with session_factory() as session:
        imputaciones = session.scalars(
            select(ImputacionContrato)
        ).all()

        solicitudes = session.scalars(
            select(SolicitudReembolso)
        ).all()

        movimientos = session.scalars(
            select(MovimientoPrevisto)
        ).all()

        assert len(imputaciones) == 1
        assert imputaciones[0].importe == 12700

        assert len(solicitudes) == 1
        assert solicitudes[0].total == 12700

        assert len(movimientos) == 1
        assert movimientos[0].importe_esperado == 12700
        assert movimientos[0].estado == "CANCELADO"


def test_historico_reembolsos_ejercicio_y_estados(
    escenario_historico_reembolsos,
):
    client, ids = escenario_historico_reembolsos

    # El usuario abre el histórico sin seleccionar ejercicio.
    response = client.get("/reembolsos/historico")

    assert response.status_code == 200
    assert "Histórico de reembolsos" in response.text

    assert _ids_historico_reembolsos(response.text) == [
        ids["actual"],
    ]

    assert _opciones_historico_reembolsos(
        response.text,
        "ejercicio",
    ) == {2025, 2026, 2027}

    # Selecciona el ejercicio anterior.
    response = client.get(
        "/reembolsos/historico",
        query_string={"ejercicio": 2026},
    )

    assert response.status_code == 200
    html = response.text

    # Las solicitudes se muestran por fecha descendente
    # y, a igualdad de fecha, por identificador descendente.
    esperadas = [
        "cero",
        "conciliada",
        "negativa",
        "cancelada",
        "parcial",
        "pendiente",
    ]

    assert _ids_historico_reembolsos(html) == [
        ids[clave]
        for clave in esperadas
    ]

    datos = {
        "pendiente": ("20,00", "PENDIENTE"),
        "parcial": ("30,00", "PARCIAL"),
        "cancelada": ("50,00", "CANCELADO"),
        "negativa": ("-60,00", "PENDIENTE"),
        "conciliada": ("40,00", "CONCILIADO"),
        "cero": ("0,00", "Sin movimiento previsto"),
    }

    # Comprueba el importe, el estado y el acceso a Relaciones.
    for clave, (importe, estado) in datos.items():
        fila = _fila_historico_reembolso(
            html,
            ids[clave],
        )

        assert importe in fila
        assert estado in fila

        assert (
            f'href="/conciliacion/relaciones/reembolso/'
            f'{ids[clave]}"'
            in fila
        )

    # Puede consultar una solicitud de un inmueble inactivo.
    fila = _fila_historico_reembolso(
        html,
        ids["cancelada"],
    )

    assert "LOCAL-HIST-INACTIVO" in fila
    assert "Gasto del 01/12/2025" in fila
    assert "Inquilino del local inactivo" not in fila
    assert "01/01/2023" in fila

    # Una solicitud compensada muestra todos sus conceptos.
    fila = _fila_historico_reembolso(
        html,
        ids["cero"],
    )

    assert "Gasto del 20/12/2026" in fila
    assert "Abono del 20/12/2026" in fila

    # Una solicitud negativa conserva su concepto.
    fila = _fila_historico_reembolso(
        html,
        ids["negativa"],
    )

    assert "Abono del 20/12/2025" in fila

    # Consulta un ejercicio más antiguo.
    response = client.get(
        "/reembolsos/historico",
        query_string={"ejercicio": 2025},
    )

    assert response.status_code == 200

    assert _ids_historico_reembolsos(response.text) == [
        ids["antigua"],
    ]

    # Consultar el histórico no crea ni modifica registros.
    with client.application.extensions[
        "contab_databases"
    ]["test"]() as session:

        solicitudes = session.scalars(
            select(SolicitudReembolso)
        ).all()

        imputaciones = session.scalars(
            select(ImputacionContrato)
        ).all()

        assert len(solicitudes) == 8
        assert len(imputaciones) == 9


@pytest.mark.parametrize(
    "filtros, esperadas",
    [
        (
            {"inmueble_id": "inmueble_a"},
            [
                "cero",
                "conciliada",
                "parcial",
                "pendiente",
            ],
        ),
        (
            {"inmueble_id": "inmueble_b"},
            [
                "negativa",
                "cancelada",
            ],
        ),
        (
            {"contrato_id": "contrato_anterior"},
            ["pendiente"],
        ),
        (
            {
                "inmueble_id": "inmueble_a",
                "contrato_id": "contrato_actual",
            },
            [
                "cero",
                "conciliada",
                "parcial",
            ],
        ),
    ],
)
def test_historico_reembolsos_filtra_inmueble_y_contrato(
    escenario_historico_reembolsos,
    filtros,
    esperadas,
):
    client, ids = escenario_historico_reembolsos

    # El usuario selecciona el ejercicio y los filtros.
    response = client.get(
        "/reembolsos/historico",
        query_string={
            "ejercicio": 2026,
            **{
                nombre: ids[clave]
                for nombre, clave in filtros.items()
            },
        },
    )

    assert response.status_code == 200
    html = response.text

    assert _ids_historico_reembolsos(html) == [
        ids[clave]
        for clave in esperadas
    ]

    # Los inmuebles inactivos siguen disponibles.
    assert _opciones_historico_reembolsos(
        html,
        "inmueble_id",
    ) == {
        ids["inmueble_a"],
        ids["inmueble_b"],
    }

    # Los contratos se limitan al inmueble seleccionado,
    # pero nunca se excluyen por estar finalizados.
    if filtros.get("inmueble_id") == "inmueble_a":
        assert _opciones_historico_reembolsos(
            html,
            "contrato_id",
        ) == {
            ids["contrato_anterior"],
            ids["contrato_actual"],
        }

    elif filtros.get("inmueble_id") == "inmueble_b":
        assert _opciones_historico_reembolsos(
            html,
            "contrato_id",
        ) == {
            ids["contrato_finalizado"],
        }

    else:
        assert _opciones_historico_reembolsos(
            html,
            "contrato_id",
        ) == {
            ids["contrato_anterior"],
            ids["contrato_actual"],
            ids["contrato_finalizado"],
        }


def test_historico_reembolsos_rechaza_filtros_invalidos(
    escenario_historico_reembolsos,
):
    client, ids = escenario_historico_reembolsos

    casos = [
        (
            {"ejercicio": "incorrecto"},
            400,
        ),
        (
            {"ejercicio": 0},
            400,
        ),
        (
            {"inmueble_id": "incorrecto"},
            400,
        ),
        (
            {"contrato_id": "incorrecto"},
            400,
        ),
        (
            {"inmueble_id": 999999},
            404,
        ),
        (
            {"contrato_id": 999999},
            404,
        ),
        (
            {
                "inmueble_id": ids["inmueble_a"],
                "contrato_id": ids["contrato_finalizado"],
            },
            400,
        ),
    ]

    for filtros, estado in casos:
        response = client.get(
            "/reembolsos/historico",
            query_string=filtros,
        )

        assert response.status_code == estado


def test_historico_reembolsos_sin_solicitudes(app):
    client = app.test_client()
    _seleccionar_base(client)

    # El usuario abre el histórico de una base de datos vacía.
    response = client.get("/reembolsos/historico")

    assert response.status_code == 200

    assert "Histórico de reembolsos" in response.text

    assert (
        "No hay solicitudes en el ejercicio seleccionado."
        in response.text
    )

    assert _ids_historico_reembolsos(
        response.text
    ) == []

    assert _opciones_historico_reembolsos(
        response.text,
        "ejercicio",
    ) == {date.today().year}


def test_historico_reembolsos_accesos_desde_pendientes(
    escenario_historico_reembolsos,
):
    client, ids = escenario_historico_reembolsos

    # El usuario abre la pantalla habitual de Reembolsos.
    response = client.get("/reembolsos/")

    assert response.status_code == 200
    html = response.text

    # Puede abrir el histórico completo.
    assert 'href="/reembolsos/historico"' in html

    # Puede consultar las relaciones de un gasto
    # que todavía no ha solicitado.
    assert (
        f'href="/conciliacion/relaciones/apunte/'
        f'{ids["gasto_pendiente"]}"'
        in html
    )

    # También puede consultar las relaciones de una
    # solicitud ya enviada.
    assert (
        f'href="/conciliacion/relaciones/reembolso/'
        f'{ids["pendiente"]}"'
        in html
    )

    assert (
        f'href="/conciliacion/relaciones/reembolso/'
        f'{ids["cero"]}"'
        in html
    )


def test_historico_reembolsos_acceso_desde_situacion_contrato(
    escenario_historico_reembolsos,
):
    client, ids = escenario_historico_reembolsos

    # El usuario consulta la situación económica
    # de un contrato durante 2026.
    response = client.get(
        "/contratos/situacion",
        query_string={
            "inmueble_id": ids["inmueble_a"],
            "contrato_id": ids["contrato_actual"],
            "fecha_desde": "01/01/2026",
            "fecha_hasta": "31/12/2026",
        },
    )

    assert response.status_code == 200
    html = response.text

    # Cada obligación procedente de un reembolso
    # permite acceder a las relaciones de su solicitud.
    for clave in ("parcial", "conciliada", "cero"):
        assert (
            f'href="/conciliacion/relaciones/reembolso/'
            f'{ids[clave]}"'
            in html
        )

    # No se mezclan las solicitudes de otros contratos
    # ni de ejercicios posteriores.
    for clave in (
        "pendiente",
        "cancelada",
        "negativa",
        "actual",
    ):
        assert (
            f'href="/conciliacion/relaciones/reembolso/'
            f'{ids[clave]}"'
            not in html
        )


def test_reembolsos_revision_criterio_fecha_sin_prorrateo(
    app,
) -> None:
    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    with session_factory() as session:
        contrato = _crear_contrato(
            session,
            fecha_inicio=date(2026, 7, 1),
        )

        # El usuario registra un gasto cuyo período
        # comienza antes del contrato, pero decide
        # atribuirlo íntegramente por fecha.
        apunte = crear_apunte_contable(
            inmueble=contrato.inmueble,
            categorias=_categorias_gastos(),
            fecha=date(2026, 8, 13),
            naturaleza="GASTO",
            categoria="GAS_COMUNIDAD",
            concepto="Agua del período",
            base=2839,
            periodo_desde=date(2026, 6, 1),
            periodo_hasta=date(2026, 8, 1),
            dia_hasta_incluido=False,
            tratamiento="REPERCUTIR",
            criterio_reparto="FECHA",
        )

        session.add(apunte)
        session.commit()

        contrato_id = contrato.id
        apunte_id = apunte.id

    client = app.test_client()
    _seleccionar_base(client)

    # El usuario prepara la solicitud de reembolso.
    response = client.post(
        f"/reembolsos/{contrato_id}/preparar",
        data={
            "origen": f"A:{apunte_id}",
        },
    )

    assert response.status_code == 200

    # Se solicita el importe completo, sin prorrateo.
    assert "28,39" in response.text
    assert "14,43" not in response.text
    assert "31 de los 61 días" not in response.text



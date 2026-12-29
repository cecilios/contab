"""Pruebas básicas de funcionamiento de la aplicación web."""

from importlib.metadata import version

from contab.app import create_app
from contab.models import Base


def test_index() -> None:
    """Comprueba que la página principal permite seleccionar una base de datos."""
    app = create_app(
        {
            "test": "sqlite:///:memory:",
        }
    )
    client = app.test_client()

    response = client.get("/")

    assert response.status_code == 200
    assert "Contab" in response.text
    assert "Base de datos" in response.text
    assert "test" in response.text


def test_create_app_carga_bancos_configurados(
    tmp_path,
    monkeypatch,
) -> None:
    """Carga los bancos asociados a las bases de datos."""

    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[app]
secret_key = clave-test

[databases]
test = sqlite:///:memory:

[bancos]
test = IBERCAJA
""".strip(),
        encoding="utf-8",
    )

    monkeypatch.setenv(
        "CONTAB_CONFIG",
        str(ruta),
    )

    app = create_app()

    assert app.extensions["contab_bancos"] == {
        "test": "IBERCAJA",
    }


def test_create_app_carga_alias_conciliacion_configurados(
    tmp_path,
    monkeypatch,
) -> None:
    """Carga los alias de conciliación configurados."""

    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[app]
secret_key = clave-test

[databases]
test = sqlite:///:memory:

[bancos]
test = IBERCAJA

[conciliacion:test:comunidad:AVLOGRO]
alias =
    C.P. AV. LOGROÑ
    CP.AV.LOGROÑO

[conciliacion:test:alquiler:AVLOGRO]
alias =
    GERARDO LOPEZ
""".strip(),
        encoding="utf-8",
    )

    monkeypatch.setenv(
        "CONTAB_CONFIG",
        str(ruta),
    )

    app = create_app()

    assert app.extensions["contab_alias_conciliacion"] == {
        "test": [
            (
                "COMUNIDAD",
                "AVLOGRO",
                "C.P. AV. LOGROÑ",
            ),
            (
                "COMUNIDAD",
                "AVLOGRO",
                "CP.AV.LOGROÑO",
            ),
            (
                "ALQUILER",
                "AVLOGRO",
                "GERARDO LOPEZ",
            ),
        ],
    }


def test_create_app_acepta_alias_conciliacion_inyectados() -> None:
    """Permite inyectar alias sin cargar el archivo de configuración."""

    aliases = {
        "test": [
            (
                "ALQUILER",
                "AVLOGRO",
                "GERARDO LOPEZ",
            ),
        ],
    }

    app = create_app(
        databases={
            "test": "sqlite:///:memory:",
        },
        secret_key="clave-test",
        aliases_conciliacion=aliases,
    )

    assert app.extensions["contab_alias_conciliacion"] == aliases


def test_muestra_version_instalada_en_cabecera() -> None:
    """Muestra en la cabecera la versión instalada de Contab."""

    app = create_app(
        databases={
            "test": "sqlite:///:memory:",
        },
        secret_key="test-secret-key",
    )

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    Base.metadata.create_all(
        session_factory.kw["bind"]
    )

    client = app.test_client()

    response = client.get("/")

    assert response.status_code == 200
    assert (
        f"v{version('contab')}".encode()
        in response.data
    )


def test_entrar_abre_resumen_economico() -> None:
    """Al seleccionar una base se abre el resumen económico."""

    app = create_app(
        databases={"test": "sqlite:///:memory:"},
        secret_key="test-secret-key",
    )

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    Base.metadata.create_all(
        session_factory.kw["bind"]
    )

    client = app.test_client()

    # El usuario abre Contab y selecciona su base de datos.
    response = client.post(
        "/",
        data={"database": "test"},
        follow_redirects=False,
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith(
        "/contratos/resumen"
    )

    # Comprueba que el destino muestra el informe.
    response = client.get("/contratos/resumen")

    assert response.status_code == 200
    assert "Resumen económico de contratos" in response.text


def test_cambiar_base_desde_cabecera() -> None:
    """Permite volver al selector desde el literal Base activa."""

    app = create_app(
        databases={"test": "sqlite:///:memory:"},
        secret_key="test-secret-key",
    )

    session_factory = app.extensions[
        "contab_databases"
    ]["test"]

    Base.metadata.create_all(
        session_factory.kw["bind"]
    )

    client = app.test_client()

    # El usuario selecciona su base de datos.
    response = client.post(
        "/",
        data={"database": "test"},
        follow_redirects=True,
    )

    assert response.status_code == 200
    assert '<a href="/">Base activa:</a>' in response.text
    assert "<strong>test</strong>" in response.text
    assert "Cambiar base de datos" not in response.text

    # El usuario vuelve al selector de bases de datos.
    response = client.get("/")

    assert response.status_code == 200
    assert "Base de datos" in response.text
    assert "Base activa:" not in response.text
    assert 'class="main-nav"' not in response.text


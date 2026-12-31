import pytest

from pathlib import Path
from flask import session

from contab.app import create_app
from contab.config import (
    CategoriaContable,
    ConfigError,
    SubcategoriaContable,
    cargar_alias_conciliacion,
    cargar_apuntes_automaticos,
    cargar_bancos,
    cargar_bases_datos,
    cargar_categorias_contables,
    cargar_clasificacion_fiscal_irpf,
    cargar_debug_conciliacion,
    cargar_secret_key,
    categorias_contables_activas,
    resolver_clasificacion_fiscal_irpf,
    ruta_configuracion,
    validar_clasificacion_contable,
)
from contab.context import (
    get_database_path,
    get_invoice_template_path,
)



def test_cargar_bases_datos_lee_una_base(tmp_path: Path) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[databases]
cliente = sqlite:///cliente.db
""".strip(),
        encoding="utf-8",
    )

    databases = cargar_bases_datos(ruta)

    assert databases == {
        "cliente": "sqlite:///cliente.db",
    }


def test_cargar_bases_datos_lee_varias_bases(tmp_path: Path) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[databases]
demo = sqlite:///demo.db
principal = sqlite:///contab.db
""".strip(),
        encoding="utf-8",
    )

    databases = cargar_bases_datos(ruta)

    assert databases == {
        "demo": "sqlite:///demo.db",
        "principal": "sqlite:///contab.db",
    }


def test_cargar_bases_datos_rechaza_archivo_inexistente(
    tmp_path: Path,
) -> None:
    ruta = tmp_path / "no-existe.ini"

    with pytest.raises(
        ConfigError,
        match="No se encuentra el archivo",
    ):
        cargar_bases_datos(ruta)


def test_cargar_bases_datos_rechaza_seccion_inexistente(
    tmp_path: Path,
) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[otra_seccion]
valor = prueba
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(
        ConfigError,
        match=r"\[databases\]",
    ):
        cargar_bases_datos(ruta)


def test_cargar_bases_datos_rechaza_lista_vacia(
    tmp_path: Path,
) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[databases]
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(
        ConfigError,
        match="No hay ninguna base de datos configurada",
    ):
        cargar_bases_datos(ruta)


def test_cargar_secret_key(tmp_path: Path) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[app]
secret_key = clave-de-prueba
""".strip(),
        encoding="utf-8",
    )

    assert cargar_secret_key(ruta) == "clave-de-prueba"


def test_cargar_secret_key_rechaza_clave_vacia(
    tmp_path: Path,
) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[app]
secret_key =
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(
        ConfigError,
        match="secret_key",
    ):
        cargar_secret_key(ruta)


def test_ruta_configuracion_por_defecto(
    monkeypatch,
) -> None:
    monkeypatch.delenv(
        "CONTAB_CONFIG",
        raising=False,
    )

    assert ruta_configuracion() == Path("contab.ini")


def test_ruta_configuracion_desde_variable_entorno(
    monkeypatch,
) -> None:
    monkeypatch.setenv(
        "CONTAB_CONFIG",
        "/opt/contab/contab.ini",
    )

    assert ruta_configuracion() == Path(
        "/opt/contab/contab.ini"
    )


def test_cargar_categorias_contables(tmp_path: Path) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[categorias_contables]
ING_ALQUILERES = INGRESO | 00 | Alquileres
GAS_TRIBUTOS = GASTO | 03 | Tributos, tasas y recargos

[subcategorias_contables]
GAS_TRIBUTOS.IBI = 01 | Impuesto sobre Bienes Inmuebles
GAS_TRIBUTOS.TRU = 02 | Tasa de Residuos Urbanos
""".strip(),
        encoding="utf-8",
    )

    categorias = cargar_categorias_contables(ruta)

    alquileres = categorias["ING_ALQUILERES"]

    assert alquileres.codigo == "ING_ALQUILERES"
    assert alquileres.codigo_contable == "00"
    assert alquileres.naturaleza == "INGRESO"
    assert alquileres.nombre == "Alquileres"
    assert alquileres.activa is True
    assert alquileres.subcategorias == ()

    tributos = categorias["GAS_TRIBUTOS"]

    assert tributos.codigo == "GAS_TRIBUTOS"
    assert tributos.codigo_contable == "03"
    assert tributos.naturaleza == "GASTO"
    assert tributos.nombre == "Tributos, tasas y recargos"
    assert tributos.activa is True

    assert len(tributos.subcategorias) == 2

    ibi, tru = tributos.subcategorias

    assert ibi.codigo == "IBI"
    assert ibi.codigo_contable == "01"
    assert ibi.nombre == "Impuesto sobre Bienes Inmuebles"
    assert ibi.activa is True

    assert tru.codigo == "TRU"
    assert tru.codigo_contable == "02"
    assert tru.nombre == "Tasa de Residuos Urbanos"
    assert tru.activa is True


def test_cargar_categorias_contables_con_estado_explicito(
    tmp_path: Path,
) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[categorias_contables]
GAS_TRIBUTOS = GASTO | 03 | Tributos | activa
GAS_ANTIGUO = GASTO | 99 | Gastos antiguos | inactiva

[subcategorias_contables]
GAS_TRIBUTOS.IBI = 01 | IBI | activa
GAS_TRIBUTOS.ANTIGUO = 99 | Tributo antiguo | inactiva
""".strip(),
        encoding="utf-8",
    )

    categorias = cargar_categorias_contables(ruta)

    tributos = categorias["GAS_TRIBUTOS"]
    antiguo = categorias["GAS_ANTIGUO"]

    assert tributos.activa is True
    assert tributos.codigo_contable == "03"

    assert antiguo.activa is False
    assert antiguo.codigo_contable == "99"

    ibi, subcategoria_antigua = tributos.subcategorias

    assert ibi.activa is True
    assert ibi.codigo_contable == "01"

    assert subcategoria_antigua.activa is False
    assert subcategoria_antigua.codigo_contable == "99"


@pytest.mark.parametrize(
    ("categoria", "subcategoria", "identificador"),
    [
        (
            "GASTO | Tributos",
            "01 | IBI",
            "GAS_TRIBUTOS",
        ),
        (
            "GASTO | Tributos | activa",
            "01 | IBI",
            "GAS_TRIBUTOS",
        ),
        (
            "GASTO | | Tributos",
            "01 | IBI",
            "GAS_TRIBUTOS",
        ),
        (
            "GASTO | 03 | Tributos",
            "IBI",
            "GAS_TRIBUTOS.IBI",
        ),
        (
            "GASTO | 03 | Tributos",
            "IBI | activa",
            "GAS_TRIBUTOS.IBI",
        ),
        (
            "GASTO | 03 | Tributos",
            "| IBI",
            "GAS_TRIBUTOS.IBI",
        ),
    ],
)
def test_cargar_categorias_contables_exige_codigo_contable(
    tmp_path: Path,
    categoria: str,
    subcategoria: str,
    identificador: str,
) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        f"""
[categorias_contables]
GAS_TRIBUTOS = {categoria}

[subcategorias_contables]
GAS_TRIBUTOS.IBI = {subcategoria}
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as error:
        cargar_categorias_contables(ruta)

    mensaje = str(error.value)

    assert identificador in mensaje
    assert "código contable" in mensaje.lower()


@pytest.mark.parametrize(
    "codigo",
    [
        "1",
        "001",
        "03.01",
        "AB",
        "A1",
        "1A",
        "-1",
        "+1",
        "0 1",
        "０１",
        "١٢",
    ],
)
@pytest.mark.parametrize(
    "nivel",
    [
        "categoria",
        "subcategoria",
    ],
)
def test_cargar_categorias_contables_rechaza_codigo_invalido(
    tmp_path: Path,
    codigo: str,
    nivel: str,
) -> None:
    ruta = tmp_path / "contab.ini"

    codigo_categoria = "03"
    codigo_subcategoria = "01"

    if nivel == "categoria":
        codigo_categoria = codigo
        identificador = "GAS_TRIBUTOS"
    else:
        codigo_subcategoria = codigo
        identificador = "GAS_TRIBUTOS.IBI"

    ruta.write_text(
        f"""
[categorias_contables]
GAS_TRIBUTOS = GASTO | {codigo_categoria} | Tributos

[subcategorias_contables]
GAS_TRIBUTOS.IBI = {codigo_subcategoria} | IBI
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as error:
        cargar_categorias_contables(ruta)

    mensaje = str(error.value)

    assert identificador in mensaje
    assert "código contable" in mensaje.lower()


@pytest.mark.parametrize(
    "estado",
    [
        "activa",
        "inactiva",
    ],
)
def test_cargar_categorias_contables_rechaza_codigo_categoria_duplicado(
    tmp_path: Path,
    estado: str,
) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        f"""
[categorias_contables]
ING_ALQUILERES = INGRESO | 03 | Alquileres
GAS_TRIBUTOS = GASTO | 03 | Tributos | {estado}

[subcategorias_contables]
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as error:
        cargar_categorias_contables(ruta)

    mensaje = str(error.value)

    assert "03" in mensaje
    assert "duplicado" in mensaje.lower()
    assert "ING_ALQUILERES" in mensaje
    assert "GAS_TRIBUTOS" in mensaje


@pytest.mark.parametrize(
    "estado",
    [
        "activa",
        "inactiva",
    ],
)
def test_cargar_categorias_contables_rechaza_codigo_subcategoria_duplicado(
    tmp_path: Path,
    estado: str,
) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        f"""
[categorias_contables]
GAS_TRIBUTOS = GASTO | 03 | Tributos

[subcategorias_contables]
GAS_TRIBUTOS.IBI = 01 | IBI
GAS_TRIBUTOS.TRU = 01 | Tasa de residuos | {estado}
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as error:
        cargar_categorias_contables(ruta)

    mensaje = str(error.value)

    assert "01" in mensaje
    assert "duplicado" in mensaje.lower()
    assert "GAS_TRIBUTOS.IBI" in mensaje
    assert "GAS_TRIBUTOS.TRU" in mensaje


def test_cargar_categorias_contables_permite_codigos_relativos_repetidos(
    tmp_path: Path,
) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[categorias_contables]
GAS_TRIBUTOS = GASTO | 03 | Tributos
GAS_SERVICIOS_SUMINISTROS = GASTO | 04 | Servicios y suministros

[subcategorias_contables]
GAS_TRIBUTOS.IBI = 01 | IBI
GAS_SERVICIOS_SUMINISTROS.AGUA = 01 | Agua
""".strip(),
        encoding="utf-8",
    )

    categorias = cargar_categorias_contables(ruta)

    tributos = categorias["GAS_TRIBUTOS"]
    suministros = categorias["GAS_SERVICIOS_SUMINISTROS"]

    ibi = tributos.subcategorias[0]
    agua = suministros.subcategorias[0]

    assert ibi.codigo_contable == "01"
    assert agua.codigo_contable == "01"

    assert (
        f"{tributos.codigo_contable}.{ibi.codigo_contable}"
        == "03.01"
    )

    assert (
        f"{suministros.codigo_contable}.{agua.codigo_contable}"
        == "04.01"
    )


def test_cargar_categorias_contables_conserva_orden_declaracion(
    tmp_path: Path,
) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[categorias_contables]
GAS_TRIBUTOS = GASTO | 03 | Tributos
ING_ALQUILERES = INGRESO | 00 | Alquileres
GAS_SEGUROS = GASTO | 99 | Seguros
GAS_COMUNIDAD = GASTO | 01 | Comunidad

[subcategorias_contables]
GAS_TRIBUTOS.IBI = 05 | IBI
GAS_TRIBUTOS.TRU = 01 | Tasa de residuos
GAS_TRIBUTOS.OTROS = 99 | Otros tributos
""".strip(),
        encoding="utf-8",
    )

    categorias = cargar_categorias_contables(ruta)

    assert list(categorias) == [
        "GAS_TRIBUTOS",
        "ING_ALQUILERES",
        "GAS_SEGUROS",
        "GAS_COMUNIDAD",
    ]

    assert [
        categoria.codigo_contable
        for categoria in categorias.values()
    ] == ["03", "00", "99", "01"]

    subcategorias = categorias["GAS_TRIBUTOS"].subcategorias

    assert [
        subcategoria.codigo
        for subcategoria in subcategorias
    ] == ["IBI", "TRU", "OTROS"]

    assert [
        subcategoria.codigo_contable
        for subcategoria in subcategorias
    ] == ["05", "01", "99"]


def test_categorias_contables_activas_filtra_elementos() -> None:
    categorias = {
        "ING_ALQUILERES": CategoriaContable(
            codigo="ING_ALQUILERES",
            codigo_contable="00",
            naturaleza="INGRESO",
            nombre="Alquileres",
            activa=True,
            subcategorias=(),
        ),
        "GAS_ANTIGUO": CategoriaContable(
            codigo="GAS_ANTIGUO",
            codigo_contable="99",
            naturaleza="GASTO",
            nombre="Categoría antigua",
            activa=False,
            subcategorias=(),
        ),
    }

    activas = categorias_contables_activas(categorias)

    assert len(activas) == 1

    alquileres = activas[0]

    assert alquileres.codigo == "ING_ALQUILERES"
    assert alquileres.codigo_contable == "00"
    assert alquileres.nombre == "Alquileres"
    assert alquileres.naturaleza == "INGRESO"
    assert alquileres.activa is True
    assert alquileres.subcategorias == ()


def test_validar_clasificacion_contable() -> None:
    categorias = {
        "GAS_TRIBUTOS": CategoriaContable(
            codigo="GAS_TRIBUTOS",
            naturaleza="GASTO",
            nombre="Tributos",
            activa=True,
            subcategorias=(
                SubcategoriaContable(
                    codigo="IBI",
                    nombre="IBI",
                ),
                SubcategoriaContable(
                    codigo="TRU",
                    nombre="Tasa de Residuos Urbanos",
                ),
            ),
        ),
    }

    validar_clasificacion_contable(
        categorias,
        "GASTO",
        "GAS_TRIBUTOS",
        "TRU",
    )


@pytest.mark.parametrize(
    ("naturaleza", "categoria", "subcategoria", "mensaje"),
    [
        (
            "INGRESO",
            "GAS_TRIBUTOS",
            "IBI",
            "no corresponde",
        ),
        (
            "GASTO",
            "GAS_TRIBUTOS",
            "",
            "exige una subcategoría",
        ),
        (
            "GASTO",
            "GAS_TRIBUTOS",
            "AGUA",
            "no pertenece",
        ),
    ],
)
def test_validar_clasificacion_contable_rechaza_datos_invalidos(
    naturaleza: str,
    categoria: str,
    subcategoria: str,
    mensaje: str,
) -> None:
    categorias = {
        "GAS_TRIBUTOS": CategoriaContable(
            codigo="GAS_TRIBUTOS",
            naturaleza="GASTO",
            nombre="Tributos",
            activa=True,
            subcategorias=(
                SubcategoriaContable(
                    codigo="IBI",
                    nombre="IBI",
                ),
            ),
        ),
    }

    with pytest.raises(ValueError, match=mensaje):
        validar_clasificacion_contable(
            categorias,
            naturaleza,
            categoria,
            subcategoria,
        )


def test_validar_clasificacion_contable_utiliza_identificadores_internos(
    tmp_path: Path,
) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[categorias_contables]
GAS_TRIBUTOS = GASTO | 03 | Tributos

[subcategorias_contables]
GAS_TRIBUTOS.IBI = 01 | IBI
""".strip(),
        encoding="utf-8",
    )

    categorias = cargar_categorias_contables(ruta)

    # El usuario selecciona la clasificación del apunte.
    validar_clasificacion_contable(
        categorias,
        "GASTO",
        "GAS_TRIBUTOS",
        "IBI",
    )

    # Se rechaza el código numérico como identificador de categoría.
    with pytest.raises(ValueError, match="no existe"):
        validar_clasificacion_contable(
            categorias,
            "GASTO",
            "03",
            "IBI",
        )

    # Se rechaza el código numérico como identificador de subcategoría.
    with pytest.raises(ValueError, match="no pertenece"):
        validar_clasificacion_contable(
            categorias,
            "GASTO",
            "GAS_TRIBUTOS",
            "01",
        )

    # El usuario reorganiza la numeración del plan contable.
    ruta.write_text(
        """
[categorias_contables]
GAS_TRIBUTOS = GASTO | 07 | Tributos

[subcategorias_contables]
GAS_TRIBUTOS.IBI = 05 | IBI
""".strip(),
        encoding="utf-8",
    )

    categorias = cargar_categorias_contables(ruta)

    assert categorias["GAS_TRIBUTOS"].codigo_contable == "07"

    assert (
        categorias["GAS_TRIBUTOS"].subcategorias[0].codigo_contable
        == "05"
    )

    # La clasificación original del apunte sigue siendo válida.
    validar_clasificacion_contable(
        categorias,
        "GASTO",
        "GAS_TRIBUTOS",
        "IBI",
    )


def test_validar_clasificacion_permite_codigos_inactivos_historicos() -> None:
    categorias = {
        "GAS_ANTIGUO": CategoriaContable(
            codigo="GAS_ANTIGUO",
            naturaleza="GASTO",
            nombre="Categoría antigua",
            activa=False,
            subcategorias=(
                SubcategoriaContable(
                    codigo="SUBCATEGORIA_ANTIGUA",
                    nombre="Subcategoría antigua",
                    activa=False,
                ),
            ),
        ),
    }

    validar_clasificacion_contable(
        categorias,
        "GASTO",
        "GAS_ANTIGUO",
        "SUBCATEGORIA_ANTIGUA",
        permitir_inactivas=True,
    )


def test_categorias_activas_filtra_subcategorias_inactivas() -> None:
    categorias = {
        "GAS_TRIBUTOS": CategoriaContable(
            codigo="GAS_TRIBUTOS",
            codigo_contable="03",
            naturaleza="GASTO",
            nombre="Tributos",
            activa=True,
            subcategorias=(
                SubcategoriaContable(
                    codigo="IBI",
                    codigo_contable="01",
                    nombre="IBI",
                    activa=True,
                ),
                SubcategoriaContable(
                    codigo="ANTIGUA",
                    codigo_contable="99",
                    nombre="Tributo antiguo",
                    activa=False,
                ),
            ),
        ),
    }

    activas = categorias_contables_activas(categorias)

    assert len(activas) == 1

    tributos = activas[0]

    assert tributos.codigo == "GAS_TRIBUTOS"
    assert tributos.codigo_contable == "03"

    assert len(tributos.subcategorias) == 1

    ibi = tributos.subcategorias[0]

    assert ibi.codigo == "IBI"
    assert ibi.codigo_contable == "01"
    assert ibi.nombre == "IBI"
    assert ibi.activa is True

    # El filtrado no modifica el plan contable original.
    assert len(categorias["GAS_TRIBUTOS"].subcategorias) == 2


def test_cargar_bancos(
    tmp_path,
) -> None:
    """Carga el banco asociado a cada base de datos."""

    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[databases]
cliente = sqlite:///cliente.db
hermana = sqlite:///hermana.db

[bancos]
cliente = IBERCAJA
hermana = CAIXABANK
""".strip(),
        encoding="utf-8",
    )

    bancos = cargar_bancos(ruta)

    assert bancos == {
        "cliente": "IBERCAJA",
        "hermana": "CAIXABANK",
    }


def test_cargar_bancos_exige_banco_para_cada_base(
    tmp_path,
) -> None:
    """Cada base de datos debe tener un banco configurado."""

    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[databases]
cliente = sqlite:///cliente.db
hermana = sqlite:///hermana.db

[bancos]
cliente = IBERCAJA
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(
        ConfigError,
        match="hermana",
    ):
        cargar_bancos(ruta)


def test_cargar_alias_conciliacion(
    tmp_path: Path,
) -> None:
    """Carga los alias de conciliación agrupados por base de datos."""

    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[databases]
demo = sqlite:///demo.db
principal = sqlite:///contab.db

[conciliacion:demo:comunidad:AVLOGRO]
alias =
    C.P. AV. LOGROÑ
    CP.AV.LOGROÑO
    C.P. AVENIDA LO

[conciliacion:demo:alquiler:AVLOGRO]
alias =
    FRUTERIAS EL
    GERARDO LOPEZ

[conciliacion:principal:alquiler:OTRO]
alias =
    OTRO INQUILINO
""".strip(),
        encoding="utf-8",
    )

    aliases = cargar_alias_conciliacion(ruta)

    assert aliases == {
        "demo": [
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
                "COMUNIDAD",
                "AVLOGRO",
                "C.P. AVENIDA LO",
            ),
            (
                "ALQUILER",
                "AVLOGRO",
                "FRUTERIAS EL",
            ),
            (
                "ALQUILER",
                "AVLOGRO",
                "GERARDO LOPEZ",
            ),
        ],
        "principal": [
            (
                "ALQUILER",
                "OTRO",
                "OTRO INQUILINO",
            ),
        ],
    }


def test_cargar_alias_conciliacion_rechaza_base_desconocida(
    tmp_path: Path,
) -> None:
    """Un alias debe pertenecer a una base de datos configurada."""

    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[databases]
demo = sqlite:///demo.db

[conciliacion:inexistente:alquiler:AVLOGRO]
alias =
    GERARDO LOPEZ
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(
        ConfigError,
        match="inexistente",
    ):
        cargar_alias_conciliacion(ruta)


def test_cargar_alias_conciliacion_rechaza_alias_vacios(
    tmp_path: Path,
) -> None:
    """Una sección de conciliación debe contener algún alias."""

    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        """
[databases]
demo = sqlite:///demo.db

[conciliacion:demo:alquiler:AVLOGRO]
alias =
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(
        ConfigError,
        match="ningún alias",
    ):
        cargar_alias_conciliacion(ruta)


def test_get_database_path(tmp_path) -> None:
    """Devuelve la ruta de la base de datos activa."""

    ruta_db = tmp_path / "comunidad.db"

    app = create_app(
        databases={
            "comunidad": f"sqlite:///{ruta_db}",
        },
        secret_key="test-secret-key",
    )

    with app.test_request_context():
        session["database"] = "comunidad"

        assert get_database_path() == ruta_db.resolve()


def test_get_invoice_template_path(tmp_path) -> None:
    """Obtiene la plantilla de factura asociada a la base."""

    ruta_db = tmp_path / "comunidad.db"

    app = create_app(
        databases={
            "comunidad": f"sqlite:///{ruta_db}",
        },
        secret_key="test-secret-key",
    )

    with app.test_request_context():
        session["database"] = "comunidad"

        assert get_invoice_template_path() == (
            tmp_path / "comunidad-factura.html"
        ).resolve()


def test_get_database_path_rechaza_base_en_memoria() -> None:
    """Una base SQLite en memoria no tiene recursos asociados."""

    app = create_app(
        databases={
            "test": "sqlite:///:memory:",
        },
        secret_key="test-secret-key",
    )

    with app.test_request_context():
        session["database"] = "test"

        with pytest.raises(
            RuntimeError,
            match="no tiene una ruta de archivo",
        ):
            get_database_path()


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        ("true", True),
        ("false", False),
        ("yes", True),
        ("no", False),
        ("1", True),
        ("0", False),
    ],
)
def test_cargar_debug_conciliacion(
    tmp_path,
    valor,
    esperado,
) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        f"[app]\ndebug_conciliacion = {valor}\n",
        encoding="utf-8",
    )

    assert cargar_debug_conciliacion(ruta) is esperado


def test_debug_conciliacion_desactivado_por_defecto(
    tmp_path,
) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        "[app]\nsecret_key = prueba\n",
        encoding="utf-8",
    )

    assert cargar_debug_conciliacion(ruta) is False


def test_debug_conciliacion_rechaza_valor_invalido(
    tmp_path,
) -> None:
    ruta = tmp_path / "contab.ini"
    ruta.write_text(
        "[app]\ndebug_conciliacion = quizá\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError):
        cargar_debug_conciliacion(ruta)


def test_cargar_apuntes_automaticos_segun_base(
    tmp_path: Path,
) -> None:
    """Lee exclusivamente los apuntes de la base indicada."""

    ruta_config = tmp_path / "contab.ini"

    ruta_config.write_text(
        "[app]\nsecret_key = prueba\n",
        encoding="utf-8",
    )

    # El usuario tiene configuradas dos bases de datos.
    archivo_demo = (
        tmp_path / "apuntes-automaticos-demo.txt"
    )
    archivo_principal = (
        tmp_path / "apuntes-automaticos-principal.txt"
    )

    archivo_demo.write_text(
        "DEMO-1 | GAS_COMUNIDAD.CUOTAS | Comunidad | 12,50\n",
        encoding="utf-8",
    )

    archivo_principal.write_text(
        """
# Gastos mensuales de la base principal

LOCAL-1 | GAS_COMUNIDAD.CUOTAS | Comunidad | 87,35
LOCAL-2 | gas_comunidad.cuotas | Comunidad | 64,20
""".strip(),
        encoding="utf-8",
    )

    # El usuario selecciona la base de datos principal.
    apuntes = cargar_apuntes_automaticos(
        "principal",
        ruta_config,
    )

    # Se leen sus dos apuntes, separando categoría y subcategoría.
    assert len(apuntes) == 2

    assert apuntes[0].inmueble_referencia == "LOCAL-1"
    assert apuntes[0].categoria == "GAS_COMUNIDAD"
    assert apuntes[0].subcategoria == "CUOTAS"
    assert apuntes[0].concepto == "Comunidad"
    assert apuntes[0].base == 8735

    assert apuntes[1].inmueble_referencia == "LOCAL-2"
    assert apuntes[1].categoria == "GAS_COMUNIDAD"
    assert apuntes[1].subcategoria == "CUOTAS"
    assert apuntes[1].concepto == "Comunidad"
    assert apuntes[1].base == 6420


def test_cargar_apuntes_automaticos_rechaza_archivo_inexistente(
    tmp_path: Path,
) -> None:
    ruta_config = tmp_path / "contab.ini"

    ruta_config.write_text(
        "[app]\nsecret_key = prueba\n",
        encoding="utf-8",
    )

    with pytest.raises(
        ConfigError,
        match="No se encuentra el archivo",
    ):
        cargar_apuntes_automaticos(
            "principal",
            ruta_config,
        )


def test_cargar_apuntes_automaticos_rechaza_archivo_vacio(
    tmp_path: Path,
) -> None:
    ruta_config = tmp_path / "contab.ini"
    ruta_archivo = (
        tmp_path / "apuntes-automaticos-principal.txt"
    )

    ruta_config.write_text(
        "[app]\nsecret_key = prueba\n",
        encoding="utf-8",
    )

    ruta_archivo.write_text(
        "# Todavía no hay apuntes configurados.\n",
        encoding="utf-8",
    )

    with pytest.raises(
        ConfigError,
        match="No hay apuntes automáticos",
    ):
        cargar_apuntes_automaticos(
            "principal",
            ruta_config,
        )


def test_cargar_apuntes_automaticos_rechaza_campos_incorrectos(
    tmp_path: Path,
) -> None:
    ruta_config = tmp_path / "contab.ini"
    ruta_archivo = (
        tmp_path / "apuntes-automaticos-principal.txt"
    )

    ruta_archivo.write_text(
        """
# Gastos mensuales
LOCAL-1 | GAS_COMUNIDAD.CUOTAS | Comunidad
""".strip(),
        encoding="utf-8",
    )

    with pytest.raises(
        ConfigError,
        match="línea 2",
    ):
        cargar_apuntes_automaticos(
            "principal",
            ruta_config,
        )


@pytest.mark.parametrize(
    "linea",
    [
        "| GAS_COMUNIDAD.CUOTAS | Comunidad | 87,35",
        "LOCAL-1 | | Comunidad | 87,35",
        "LOCAL-1 | GAS_COMUNIDAD.CUOTAS | | 87,35",
    ],
)
def test_cargar_apuntes_automaticos_rechaza_campos_vacios(
    tmp_path: Path,
    linea: str,
) -> None:
    ruta_config = tmp_path / "contab.ini"
    ruta_archivo = (
        tmp_path / "apuntes-automaticos-principal.txt"
    )

    ruta_archivo.write_text(
        linea,
        encoding="utf-8",
    )

    with pytest.raises(
        ConfigError,
        match="línea 1",
    ):
        cargar_apuntes_automaticos(
            "principal",
            ruta_config,
        )


@pytest.mark.parametrize(
    "clasificacion",
    [
        "GAS_COMUNIDAD",
        "GAS_COMUNIDAD.",
        ".CUOTAS",
        "GAS_COMUNIDAD..CUOTAS",
        "GAS_COMUNIDAD.CUOTAS.OTROS",
        "GAS_COMUNIDAD. ",
    ],
)
def test_cargar_apuntes_automaticos_exige_categoria_y_subcategoria(
    tmp_path: Path,
    clasificacion: str,
) -> None:
    """Exige una clasificación CATEGORIA.SUBCATEGORIA."""

    ruta_config = tmp_path / "contab.ini"
    ruta_archivo = (
        tmp_path / "apuntes-automaticos-principal.txt"
    )

    ruta_archivo.write_text(
        f"# Gastos mensuales\n"
        f"LOCAL-1 | {clasificacion} | Comunidad | 87,35\n",
        encoding="utf-8",
    )

    with pytest.raises(ConfigError) as error:
        cargar_apuntes_automaticos(
            "principal",
            ruta_config,
        )

    mensaje = str(error.value)

    assert "CATEGORIA.SUBCATEGORIA" in mensaje
    assert "línea 2" in mensaje
    assert ruta_archivo.name in mensaje


@pytest.mark.parametrize(
    "importe",
    [
        "",
        "abc",
        "0",
        "0,00",
        "-10,50",
        "10,123",
        "12.50",
    ],
)
def test_cargar_apuntes_automaticos_rechaza_importes_invalidos(
    tmp_path: Path,
    importe: str,
) -> None:
    ruta_config = tmp_path / "contab.ini"
    ruta_archivo = (
        tmp_path / "apuntes-automaticos-principal.txt"
    )

    ruta_archivo.write_text(
        f"LOCAL-1 | GAS_COMUNIDAD.CUOTAS | Comunidad | {importe}\n",
        encoding="utf-8",
    )

    with pytest.raises(
        ConfigError,
        match="importe",
    ):
        cargar_apuntes_automaticos(
            "principal",
            ruta_config,
        )


@pytest.mark.parametrize(
    ("importe", "centimos"),
    [
        ("85", 8500),
        ("85,5", 8550),
        ("85,50", 8550),
        ("0,01", 1),
        ("1234,56", 123456),
    ],
)
def test_cargar_apuntes_automaticos_convierte_importes(
    tmp_path: Path,
    importe: str,
    centimos: int,
) -> None:
    ruta_config = tmp_path / "contab.ini"
    ruta_archivo = (
        tmp_path / "apuntes-automaticos-principal.txt"
    )

    ruta_archivo.write_text(
        f"LOCAL-1 | GAS_COMUNIDAD.CUOTAS | Comunidad | {importe}\n",
        encoding="utf-8",
    )

    apuntes = cargar_apuntes_automaticos(
        "principal",
        ruta_config,
    )

    assert len(apuntes) == 1
    assert apuntes[0].base == centimos


@pytest.fixture
def ruta_clasificacion_fiscal_irpf(
    tmp_path: Path,
) -> Path:
    ruta = tmp_path / "contab.ini"

    ruta.write_text(
        """
[categorias_contables]
ING_INGRESOS = INGRESO | 00 | Ingresos
GAS_COMUNIDAD = GASTO | 01 | Comunidad
GAS_SERVICIOS = GASTO | 02 | Servicios
GAS_MANTENIMIENTO = GASTO | 03 | Mantenimiento
GAS_INVERSIONES = GASTO | 04 | Inversiones
GAS_ANTIGUO = GASTO | 99 | Gastos anteriores | inactiva

[subcategorias_contables]
GAS_SERVICIOS.LIMPIEZA = 01 | Limpieza
GAS_SERVICIOS.FORMALIZACION = 02 | Formalización
GAS_SERVICIOS.TECNICOS = 03 | Servicios técnicos
GAS_SERVICIOS.ANTIGUO = 99 | Servicio antiguo | inactiva
GAS_MANTENIMIENTO.REPARACIONES = 01 | Reparaciones
GAS_MANTENIMIENTO.MOBILIARIO = 02 | Reposición de muebles
GAS_INVERSIONES.MOBILIARIO = 01 | Mobiliario

[clasificacion_fiscal_irpf]
REPARACIONES = Reparación y conservación | DEDUCIR |
    GAS_MANTENIMIENTO

COMUNIDAD = Gastos de comunidad | DEDUCIR |
    GAS_COMUNIDAD

SERVICIOS = Servicios personales | DEDUCIR |
    GAS_SERVICIOS.LIMPIEZA,
    GAS_SERVICIOS.ANTIGUO,
    GAS_ANTIGUO

FORMALIZACION = Formalización de contratos | DEDUCIR |
    GAS_SERVICIOS.FORMALIZACION

BIENES_MUEBLES = Bienes muebles amortizables | AMORTIZAR |
    GAS_MANTENIMIENTO.MOBILIARIO,
    GAS_INVERSIONES

REVISION = Gastos pendientes de revisión | REVISAR |
    GAS_SERVICIOS.TECNICOS

NO_COMPUTAR = Gastos no computables fiscalmente | IGNORAR |
""".strip(),
        encoding="utf-8",
    )

    return ruta


def test_cargar_clasificacion_fiscal_irpf(
    ruta_clasificacion_fiscal_irpf: Path,
) -> None:
    clasificacion = (
        cargar_clasificacion_fiscal_irpf(
            ruta_clasificacion_fiscal_irpf,
        )
    )

    # Se conserva el orden de presentación configurado.
    assert list(clasificacion) == [
        "REPARACIONES",
        "COMUNIDAD",
        "SERVICIOS",
        "FORMALIZACION",
        "BIENES_MUEBLES",
        "REVISION",
        "NO_COMPUTAR",
    ]

    reparaciones = clasificacion["REPARACIONES"]

    assert reparaciones.codigo == "REPARACIONES"
    assert reparaciones.nombre == "Reparación y conservación"
    assert reparaciones.tratamiento == "DEDUCIR"

    assert (
        clasificacion["BIENES_MUEBLES"].tratamiento
        == "AMORTIZAR"
    )

    assert (
        clasificacion["REVISION"].tratamiento
        == "REVISAR"
    )

    # Una categoría fiscal puede reservarse para la
    # futura asignación particular de apuntes.
    assert (
        clasificacion["NO_COMPUTAR"].tratamiento
        == "IGNORAR"
    )


@pytest.mark.parametrize(
    ("categoria", "subcategoria", "codigo_fiscal"),
    [
        (
            "GAS_COMUNIDAD",
            "",
            "COMUNIDAD",
        ),
        (
            "GAS_MANTENIMIENTO",
            "REPARACIONES",
            "REPARACIONES",
        ),
        (
            "GAS_MANTENIMIENTO",
            "MOBILIARIO",
            "BIENES_MUEBLES",
        ),
        (
            "GAS_INVERSIONES",
            "MOBILIARIO",
            "BIENES_MUEBLES",
        ),
        (
            "GAS_SERVICIOS",
            "LIMPIEZA",
            "SERVICIOS",
        ),
        (
            "GAS_SERVICIOS",
            "FORMALIZACION",
            "FORMALIZACION",
        ),
        (
            "GAS_SERVICIOS",
            "TECNICOS",
            "REVISION",
        ),
        (
            "GAS_SERVICIOS",
            "ANTIGUO",
            "SERVICIOS",
        ),
        (
            "GAS_ANTIGUO",
            "",
            "SERVICIOS",
        ),
    ],
)
def test_resolver_clasificacion_fiscal_irpf(
    ruta_clasificacion_fiscal_irpf: Path,
    categoria: str,
    subcategoria: str,
    codigo_fiscal: str,
) -> None:
    clasificacion = (
        cargar_clasificacion_fiscal_irpf(
            ruta_clasificacion_fiscal_irpf,
        )
    )

    resultado = (
        resolver_clasificacion_fiscal_irpf(
            clasificacion,
            categoria,
            subcategoria,
        )
    )

    assert resultado == clasificacion[codigo_fiscal]


def test_clasificacion_fiscal_irpf_prioridad_subcategoria(
    ruta_clasificacion_fiscal_irpf: Path,
) -> None:
    clasificacion = (
        cargar_clasificacion_fiscal_irpf(
            ruta_clasificacion_fiscal_irpf,
        )
    )

    # El usuario modifica el orden de presentación fiscal.
    clasificacion_invertida = dict(
        reversed(list(clasificacion.items()))
    )

    # La clasificación específica sigue prevaleciendo
    # independientemente del orden de declaración.
    resultado = (
        resolver_clasificacion_fiscal_irpf(
            clasificacion_invertida,
            "GAS_MANTENIMIENTO",
            "MOBILIARIO",
        )
    )

    assert resultado.codigo == "BIENES_MUEBLES"


@pytest.mark.parametrize(
    ("original", "sustitucion", "identificador"),
    [
        # Sección fiscal inexistente.
        (
            "[clasificacion_fiscal_irpf]",
            "[otra_clasificacion]",
            "clasificacion_fiscal_irpf",
        ),
        # Categoría fiscal sin nombre.
        (
            "REPARACIONES = Reparación y conservación |",
            "REPARACIONES = |",
            "REPARACIONES",
        ),
        # Tratamiento fiscal desconocido.
        (
            "COMUNIDAD = Gastos de comunidad | DEDUCIR |",
            "COMUNIDAD = Gastos de comunidad | DESCONOCIDO |",
            "COMUNIDAD",
        ),
        # Formato incorrecto de una categoría fiscal.
        (
            "COMUNIDAD = Gastos de comunidad | DEDUCIR |",
            "COMUNIDAD = Gastos de comunidad",
            "COMUNIDAD",
        ),
        # Categoría contable inexistente.
        (
            "    GAS_COMUNIDAD\n",
            "    GAS_DESCONOCIDO\n",
            "GAS_DESCONOCIDO",
        ),
        # Subcategoría contable inexistente.
        (
            "    GAS_SERVICIOS.LIMPIEZA,",
            "    GAS_SERVICIOS.DESCONOCIDA,",
            "GAS_SERVICIOS.DESCONOCIDA",
        ),
        # Referencia a una categoría de ingresos.
        (
            "    GAS_COMUNIDAD\n",
            "    ING_INGRESOS\n",
            "ING_INGRESOS",
        ),
        # Categoría contable asignada a dos categorías fiscales.
        (
            "    GAS_COMUNIDAD\n",
            "    GAS_COMUNIDAD,\n"
            "    GAS_MANTENIMIENTO\n",
            "GAS_MANTENIMIENTO",
        ),
        # Correspondencia duplicada en una categoría fiscal.
        (
            "    GAS_COMUNIDAD\n",
            "    GAS_COMUNIDAD,\n"
            "    GAS_COMUNIDAD\n",
            "GAS_COMUNIDAD",
        ),
        # Categoría contable sin clasificación fiscal.
        (
            "    GAS_COMUNIDAD\n",
            "",
            "GAS_COMUNIDAD",
        ),
        # Subcategoría contable sin clasificación fiscal.
        (
            "    GAS_SERVICIOS.FORMALIZACION\n",
            "",
            "GAS_SERVICIOS.FORMALIZACION",
        ),
        # Categoría contable histórica sin clasificación fiscal.
        (
            "    GAS_SERVICIOS.ANTIGUO,\n"
            "    GAS_ANTIGUO\n",
            "    GAS_SERVICIOS.ANTIGUO\n",
            "GAS_ANTIGUO",
        ),
        # Subcategoría histórica sin clasificación fiscal.
        (
            "    GAS_SERVICIOS.ANTIGUO,\n",
            "",
            "GAS_SERVICIOS.ANTIGUO",
        ),
    ],
)
def test_cargar_clasificacion_fiscal_irpf_rechaza_errores(
    ruta_clasificacion_fiscal_irpf: Path,
    original: str,
    sustitucion: str,
    identificador: str,
) -> None:
    ruta = ruta_clasificacion_fiscal_irpf

    contenido = ruta.read_text(encoding="utf-8")

    assert original in contenido

    # El usuario introduce un error en la configuración.
    ruta.write_text(
        contenido.replace(original, sustitucion, 1),
        encoding="utf-8",
    )

    # Contab detecta el error e identifica su origen.
    with pytest.raises(ConfigError) as error:
        cargar_clasificacion_fiscal_irpf(
            ruta,
        )

    assert identificador in str(error.value)


def test_resolver_clasificacion_fiscal_irpf_sin_asignacion(
    ruta_clasificacion_fiscal_irpf: Path,
) -> None:
    clasificacion = (
        cargar_clasificacion_fiscal_irpf(
            ruta_clasificacion_fiscal_irpf,
        )
    )

    with pytest.raises(
        ConfigError,
        match="GAS_DESCONOCIDO",
    ):
        resolver_clasificacion_fiscal_irpf(
            clasificacion,
            "GAS_DESCONOCIDO",
            "",
        )


def test_clasificacion_fiscal_irpf_independiente_del_plan_contable(
    ruta_clasificacion_fiscal_irpf: Path,
) -> None:
    ruta = ruta_clasificacion_fiscal_irpf

    contenido = ruta.read_text(
        encoding="utf-8",
    )

    # El usuario dispone de una configuración contable
    # que todavía no contiene la sección fiscal.
    contenido = contenido.split(
        "[clasificacion_fiscal_irpf]",
        1,
    )[0]

    ruta.write_text(
        contenido,
        encoding="utf-8",
    )

    # Las funcionalidades contables siguen disponibles.
    categorias = cargar_categorias_contables(ruta)

    assert "ING_INGRESOS" in categorias
    assert "GAS_COMUNIDAD" in categorias
    assert "GAS_MANTENIMIENTO" in categorias



import os
import re

from configparser import ConfigParser
from dataclasses import dataclass
from pathlib import Path


class ConfigError(Exception):
    """Indica un error en la configuración de Contab."""


@dataclass(frozen=True)
class SubcategoriaContable:
    """Subcategoría contable definida en la configuración."""

    codigo: str
    nombre: str
    activa: bool = True
    codigo_contable: str = ""


@dataclass(frozen=True)
class CategoriaContable:
    """Categoría contable definida en la configuración."""

    codigo: str
    naturaleza: str
    nombre: str
    activa: bool
    subcategorias: tuple[SubcategoriaContable, ...]
    codigo_contable: str = ""


@dataclass(frozen=True)
class CategoriaFiscalIRPF:
    """Categoría fiscal definida para el informe de IRPF."""

    codigo: str
    nombre: str
    tratamiento: str
    clasificaciones_contables: tuple[str, ...]


@dataclass(frozen=True)
class ApunteAutomatico:
    """Datos de un apunte contable mensual configurado."""

    inmueble_referencia: str
    categoria: str
    subcategoria: str
    concepto: str
    base: int



def ruta_configuracion() -> Path:
    """Devuelve la ruta del archivo de configuración de Contab."""
    ruta = os.environ.get("CONTAB_CONFIG")

    if ruta:
        return Path(ruta)

    return Path("contab.ini")


def cargar_apuntes_automaticos(
    nombre_base: str,
    ruta: str | Path | None = None,
) -> list[ApunteAutomatico]:
    """Carga los apuntes automáticos de una base de datos."""

    if ruta is None:
        ruta = ruta_configuracion()

    ruta = Path(ruta)

    # El nombre de la base forma parte del nombre del archivo.
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", nombre_base):
        raise ConfigError(
            "El nombre de la base de datos no es válido."
        )

    archivo = ruta.parent / (
        f"apuntes-automaticos-{nombre_base}.txt"
    )

    if not archivo.is_file():
        raise ConfigError(
            f"No se encuentra el archivo de apuntes "
            f"automáticos: {archivo}"
        )

    try:
        lineas = archivo.read_text(
            encoding="utf-8"
        ).splitlines()
    except (OSError, UnicodeError) as exc:
        raise ConfigError(
            f"No se pudo leer el archivo: {archivo}"
        ) from exc

    apuntes = []

    for numero_linea, linea in enumerate(
        lineas,
        start=1,
    ):
        linea = linea.strip()

        # Se ignoran comentarios y líneas vacías.
        if not linea or linea.startswith("#"):
            continue

        campos = [
            campo.strip()
            for campo in linea.split("|")
        ]

        if len(campos) != 4:
            raise ConfigError(
                f"Formato incorrecto en la línea "
                f"{numero_linea} de {archivo.name}: "
                f"se esperan cuatro campos."
            )

        (
            inmueble_referencia,
            clasificacion,
            concepto,
            importe_texto,
        ) = campos

        if not (
            inmueble_referencia
            and clasificacion
            and concepto
        ):
            raise ConfigError(
                f"Hay campos obligatorios vacíos "
                f"en la línea {numero_linea} "
                f"de {archivo.name}."
            )

        # La categoría y la subcategoría son obligatorias.
        partes_clasificacion = [
            parte.strip().upper()
            for parte in clasificacion.split(".")
        ]

        if (
            len(partes_clasificacion) != 2
            or not all(partes_clasificacion)
        ):
            raise ConfigError(
                f"La clasificación de la línea "
                f"{numero_linea} de {archivo.name} "
                f"debe tener el formato CATEGORIA.SUBCATEGORIA."
            )

        categoria, subcategoria = partes_clasificacion

        # Se admiten importes positivos con coma decimal
        # y un máximo de dos cifras decimales.
        if not re.fullmatch(
            r"\d+(?:,\d{1,2})?",
            importe_texto,
        ):
            raise ConfigError(
                f"El importe de la línea "
                f"{numero_linea} de {archivo.name} "
                f"no es válido."
            )

        partes = importe_texto.split(",")

        euros = int(partes[0])

        centimos = (
            int(partes[1].ljust(2, "0"))
            if len(partes) == 2
            else 0
        )

        base = euros * 100 + centimos

        if base <= 0:
            raise ConfigError(
                f"El importe de la línea "
                f"{numero_linea} de {archivo.name} "
                f"debe ser positivo."
            )

        apuntes.append(
            ApunteAutomatico(
                inmueble_referencia=inmueble_referencia,
                categoria=categoria,
                subcategoria=subcategoria,
                concepto=concepto,
                base=base,
            )
        )

    if not apuntes:
        raise ConfigError(
            f"No hay apuntes automáticos "
            f"en el archivo {archivo.name}."
        )

    return apuntes


def cargar_secret_key(
    ruta: str | Path | None = None,
) -> str:
    """Carga la clave secreta de la aplicación."""
    if ruta is None:
        ruta = ruta_configuracion()

    ruta = Path(ruta)

    if not ruta.exists():
        raise ConfigError(
            f"No se encuentra el archivo de configuración: {ruta}"
        )

    config = ConfigParser()

    if not config.read(ruta, encoding="utf-8"):
        raise ConfigError(
            f"No se pudo leer el archivo de configuración: {ruta}"
        )

    if "app" not in config:
        raise ConfigError(
            "El archivo de configuración no contiene "
            "la sección [app]."
        )

    secret_key = config["app"].get("secret_key", "").strip()

    if not secret_key:
        raise ConfigError(
            "No se ha configurado secret_key en la sección [app]."
        )

    return secret_key


def cargar_bases_datos(
    ruta: str | Path | None = None,
) -> dict[str, str]:
    """Carga las bases de datos definidas en el archivo de configuración."""
    if ruta is None:
        ruta = ruta_configuracion()

    ruta = Path(ruta)

    if not ruta.exists():
        raise ConfigError(
            f"No se encuentra el archivo de configuración: {ruta}"
        )

    config = ConfigParser()

    if not config.read(ruta, encoding="utf-8"):
        raise ConfigError(
            f"No se pudo leer el archivo de configuración: {ruta}"
        )

    if "databases" not in config:
        raise ConfigError(
            "El archivo de configuración no contiene "
            "la sección [databases]."
        )

    databases = {
        nombre.strip(): url.strip()
        for nombre, url in config["databases"].items()
        if nombre.strip() and url.strip()
    }

    if not databases:
        raise ConfigError(
            "No hay ninguna base de datos configurada."
        )

    return databases


def _estado_configurado(
    texto: str,
    elemento: str,
) -> bool:
    """Convierte activa/inactiva en un booleano."""

    estado = texto.strip().lower()

    if estado == "activa":
        return True

    if estado == "inactiva":
        return False

    raise ConfigError(
        f"El estado de {elemento} debe ser activa o inactiva."
    )


def _validar_codigo_contable(
    codigo_contable: str,
    elemento: str,
) -> None:
    """Valida que un código contable tenga dos dígitos ASCII."""

    if re.fullmatch(r"[0-9]{2}", codigo_contable) is None:
        raise ConfigError(
            f"El código contable de {elemento} "
            "debe contener exactamente dos dígitos (00-99)."
        )


def cargar_categorias_contables(
    ruta: str | Path | None = None,
) -> dict[str, CategoriaContable]:
    """Carga las categorías y subcategorías contables."""

    if ruta is None:
        ruta = ruta_configuracion()

    ruta = Path(ruta)

    if not ruta.exists():
        raise ConfigError(
            f"No se encuentra el archivo de configuración: {ruta}"
        )

    config = ConfigParser(interpolation=None)

    if not config.read(ruta, encoding="utf-8"):
        raise ConfigError(
            f"No se pudo leer el archivo de configuración: {ruta}"
        )

    if "categorias_contables" not in config:
        raise ConfigError(
            "El archivo de configuración no contiene "
            "la sección [categorias_contables]."
        )

    if "subcategorias_contables" not in config:
        raise ConfigError(
            "El archivo de configuración no contiene "
            "la sección [subcategorias_contables]."
        )

    datos_categorias: dict[str, dict] = {}
    codigos_categorias: dict[str, str] = {}

    for codigo_texto, valor in config[
        "categorias_contables"
    ].items():
        codigo = codigo_texto.strip().upper()
        partes = [parte.strip() for parte in valor.split("|")]

        if len(partes) not in (3, 4):
            raise ConfigError(
                f"La categoría {codigo} debe indicar "
                "naturaleza, código contable, nombre "
                "y, opcionalmente, estado."
            )

        naturaleza, codigo_contable, nombre = partes[:3]

        naturaleza = naturaleza.upper()

        if naturaleza not in {"INGRESO", "GASTO"}:
            raise ConfigError(
                f"La categoría {codigo} tiene una naturaleza no válida."
            )

        _validar_codigo_contable(
            codigo_contable,
            f"la categoría {codigo}",
        )

        if codigo_contable in codigos_categorias:
            anterior = codigos_categorias[codigo_contable]

            raise ConfigError(
                f"Código contable duplicado {codigo_contable}: "
                f"categorías {anterior} y {codigo}."
            )

        if not nombre:
            raise ConfigError(
                f"La categoría {codigo} no tiene nombre."
            )

        activa = (
            _estado_configurado(
                partes[3],
                f"la categoría {codigo}",
            )
            if len(partes) == 4
            else True
        )

        codigos_categorias[codigo_contable] = codigo

        datos_categorias[codigo] = {
            "naturaleza": naturaleza,
            "codigo_contable": codigo_contable,
            "nombre": nombre,
            "activa": activa,
            "subcategorias": [],
        }

    if not datos_categorias:
        raise ConfigError(
            "No hay categorías contables configuradas."
        )

    codigos_subcategorias: dict[tuple[str, str], str] = {}

    for clave_texto, valor in config[
        "subcategorias_contables"
    ].items():
        clave = clave_texto.strip().upper()

        if clave.count(".") != 1:
            raise ConfigError(
                f"La subcategoría {clave} debe tener el formato "
                "CATEGORIA.SUBCATEGORIA."
            )

        categoria_codigo, codigo = clave.split(".")

        if categoria_codigo not in datos_categorias:
            raise ConfigError(
                f"La subcategoría {clave} pertenece a una "
                "categoría inexistente."
            )

        partes = [parte.strip() for parte in valor.split("|")]

        if len(partes) not in (2, 3):
            raise ConfigError(
                f"La subcategoría {clave} debe indicar "
                "código contable, nombre "
                "y, opcionalmente, estado."
            )

        codigo_contable, nombre = partes[:2]

        _validar_codigo_contable(
            codigo_contable,
            f"la subcategoría {clave}",
        )

        clave_numerica = (
            categoria_codigo,
            codigo_contable,
        )

        if clave_numerica in codigos_subcategorias:
            anterior = codigos_subcategorias[clave_numerica]

            raise ConfigError(
                f"Código contable duplicado {codigo_contable}: "
                f"subcategorías {anterior} y {clave}."
            )

        if not nombre:
            raise ConfigError(
                f"La subcategoría {clave} no tiene nombre."
            )

        activa = (
            _estado_configurado(
                partes[2],
                f"la subcategoría {clave}",
            )
            if len(partes) == 3
            else True
        )

        codigos_subcategorias[clave_numerica] = clave

        datos_categorias[categoria_codigo][
            "subcategorias"
        ].append(
            SubcategoriaContable(
                codigo=codigo,
                nombre=nombre,
                activa=activa,
                codigo_contable=codigo_contable,
            )
        )

    return {
        codigo: CategoriaContable(
            codigo=codigo,
            naturaleza=datos["naturaleza"],
            nombre=datos["nombre"],
            activa=datos["activa"],
            subcategorias=tuple(datos["subcategorias"]),
            codigo_contable=datos["codigo_contable"],
        )
        for codigo, datos in datos_categorias.items()
    }


def cargar_clasificacion_fiscal_irpf(
    ruta: str | Path | None = None,
) -> dict[str, CategoriaFiscalIRPF]:
    """Carga y valida la clasificación fiscal de los gastos."""

    if ruta is None:
        ruta = ruta_configuracion()

    ruta = Path(ruta)

    categorias = cargar_categorias_contables(ruta)

    config = ConfigParser(interpolation=None)

    if not config.read(ruta, encoding="utf-8"):
        raise ConfigError(
            f"No se pudo leer el archivo de configuración: {ruta}"
        )

    if "clasificacion_fiscal_irpf" not in config:
        raise ConfigError(
            "El archivo de configuración no contiene "
            "la sección [clasificacion_fiscal_irpf]."
        )

    tratamientos_validos = {
        "DEDUCIR",
        "AMORTIZAR",
        "IGNORAR",
        "REVISAR",
    }

    # Identificadores contables de gastos, incluidos
    # los correspondientes a clasificaciones inactivas.
    claves_contables: set[str] = set()

    for categoria in categorias.values():
        if categoria.naturaleza != "GASTO":
            continue

        claves_contables.add(categoria.codigo)

        for subcategoria in categoria.subcategorias:
            claves_contables.add(
                f"{categoria.codigo}.{subcategoria.codigo}"
            )

    clasificacion: dict[str, CategoriaFiscalIRPF] = {}
    asignaciones: dict[str, str] = {}

    for codigo_texto, valor in config[
        "clasificacion_fiscal_irpf"
    ].items():
        codigo = codigo_texto.strip().upper()

        partes = [
            parte.strip()
            for parte in valor.split("|")
        ]

        if len(partes) != 3:
            raise ConfigError(
                f"La categoría fiscal {codigo} debe indicar "
                "nombre, tratamiento y correspondencias contables."
            )

        nombre, tratamiento, correspondencias = partes

        tratamiento = tratamiento.upper()

        if not nombre:
            raise ConfigError(
                f"La categoría fiscal {codigo} no tiene nombre."
            )

        if tratamiento not in tratamientos_validos:
            raise ConfigError(
                f"La categoría fiscal {codigo} tiene un "
                f"tratamiento no válido: {tratamiento}."
            )

        clasificaciones_contables = (
            tuple(
                clave.strip().upper()
                for clave in correspondencias.split(",")
            )
            if correspondencias
            else ()
        )

        for clave in clasificaciones_contables:
            if clave not in claves_contables:
                raise ConfigError(
                    f"La clasificación contable {clave!r}, "
                    f"asignada a la categoría fiscal {codigo}, "
                    "no corresponde a una categoría o "
                    "subcategoría contable de gastos."
                )

            if clave in asignaciones:
                anterior = asignaciones[clave]

                raise ConfigError(
                    f"Clasificación fiscal duplicada para "
                    f"{clave}: {anterior} y {codigo}."
                )

            asignaciones[clave] = codigo

        clasificacion[codigo] = CategoriaFiscalIRPF(
            codigo=codigo,
            nombre=nombre,
            tratamiento=tratamiento,
            clasificaciones_contables=clasificaciones_contables,
        )

    # Comprobar que todos los gastos tienen asignada
    # una clasificación fiscal predeterminada.
    for categoria in categorias.values():
        if categoria.naturaleza != "GASTO":
            continue

        if categoria.subcategorias:
            for subcategoria in categoria.subcategorias:
                resolver_clasificacion_fiscal_irpf(
                    clasificacion,
                    categoria.codigo,
                    subcategoria.codigo,
                )
        else:
            resolver_clasificacion_fiscal_irpf(
                clasificacion,
                categoria.codigo,
            )

    return clasificacion


def resolver_clasificacion_fiscal_irpf(
    clasificacion: dict[str, CategoriaFiscalIRPF],
    categoria: str,
    subcategoria: str = "",
) -> CategoriaFiscalIRPF:
    """Determina la clasificación fiscal de un gasto."""

    categoria = categoria.strip().upper()
    subcategoria = subcategoria.strip().upper()

    claves = (
        (f"{categoria}.{subcategoria}", categoria)
        if subcategoria
        else (categoria,)
    )

    for clave in claves:
        for categoria_fiscal in clasificacion.values():
            if clave in categoria_fiscal.clasificaciones_contables:
                return categoria_fiscal

    raise ConfigError(
        f"La clasificación contable {claves[0]} "
        "no tiene asignada una clasificación fiscal."
    )


def categorias_contables_activas(
    categorias: dict[str, CategoriaContable],
) -> tuple[CategoriaContable, ...]:
    """Devuelve las categorías activas para nuevos apuntes."""

    return tuple(
        CategoriaContable(
            codigo=categoria.codigo,
            naturaleza=categoria.naturaleza,
            nombre=categoria.nombre,
            activa=True,
            subcategorias=tuple(
                subcategoria
                for subcategoria in categoria.subcategorias
                if subcategoria.activa
            ),
            codigo_contable=categoria.codigo_contable,
        )
        for categoria in categorias.values()
        if categoria.activa
    )


def validar_clasificacion_contable(
    categorias: dict[str, CategoriaContable],
    naturaleza: str,
    categoria: str,
    subcategoria: str = "",
    *,
    permitir_inactivas: bool = False,
) -> None:
    """Valida la clasificación elegida para un apunte."""

    naturaleza = naturaleza.strip().upper()
    categoria = categoria.strip().upper()
    subcategoria = subcategoria.strip().upper()

    categoria_configurada = categorias.get(categoria)

    if categoria_configurada is None:
        raise ValueError(
            f"La categoría contable {categoria} no existe."
        )

    if (
        not categoria_configurada.activa
        and not permitir_inactivas
    ):
        raise ValueError(
            f"La categoría contable {categoria} está inactiva."
        )

    if categoria_configurada.naturaleza != naturaleza:
        raise ValueError(
            f"La categoría {categoria} no corresponde "
            f"a la naturaleza {naturaleza}."
        )

    subcategorias = {
        elemento.codigo: elemento
        for elemento in categoria_configurada.subcategorias
    }

    if not subcategorias:
        if subcategoria:
            raise ValueError(
                f"La categoría {categoria} no admite subcategoría."
            )

        return

    if not subcategoria:
        raise ValueError(
            f"La categoría {categoria} exige una subcategoría."
        )

    subcategoria_configurada = subcategorias.get(subcategoria)

    if subcategoria_configurada is None:
        raise ValueError(
            f"La subcategoría {subcategoria} no pertenece "
            f"a la categoría {categoria}."
        )

    if (
        not subcategoria_configurada.activa
        and not permitir_inactivas
    ):
        raise ValueError(
            f"La subcategoría {categoria}.{subcategoria} "
            "está inactiva."
        )


def cargar_bancos(
    ruta: str | Path | None = None,
) -> dict[str, str]:
    """Carga el banco asociado a cada base de datos."""

    if ruta is None:
        ruta = ruta_configuracion()

    ruta = Path(ruta)

    if not ruta.exists():
        raise ConfigError(
            f"No se encuentra el archivo de configuración: {ruta}"
        )

    config = ConfigParser()

    if not config.read(ruta, encoding="utf-8"):
        raise ConfigError(
            f"No se pudo leer el archivo de configuración: {ruta}"
        )

    if "databases" not in config:
        raise ConfigError(
            "El archivo de configuración no contiene "
            "la sección [databases]."
        )

    if "bancos" not in config:
        raise ConfigError(
            "El archivo de configuración no contiene "
            "la sección [bancos]."
        )

    bases_datos = {
        nombre.strip()
        for nombre, url in config["databases"].items()
        if nombre.strip() and url.strip()
    }

    bancos = {
        nombre.strip(): banco.strip().upper()
        for nombre, banco in config["bancos"].items()
        if nombre.strip() and banco.strip()
    }

    for nombre in bases_datos:
        if nombre not in bancos:
            raise ConfigError(
                f"No se ha configurado el banco para "
                f"la base de datos {nombre}."
            )

    bancos_desconocidos = (
        set(bancos) - bases_datos
    )

    if bancos_desconocidos:
        nombre = sorted(bancos_desconocidos)[0]

        raise ConfigError(
            f"Se ha configurado un banco para la base "
            f"de datos inexistente {nombre}."
        )

    bancos_soportados = {
        "IBERCAJA",
        "CAIXABANK",
    }

    for nombre, banco in bancos.items():
        if banco not in bancos_soportados:
            raise ConfigError(
                f"El banco {banco} configurado para "
                f"{nombre} no está soportado."
            )

    return bancos


def cargar_alias_conciliacion(
    ruta: str | Path | None = None,
) -> dict[str, list[tuple[str, str, str]]]:
    """Carga los alias temporales usados para proponer conciliaciones."""

    if ruta is None:
        ruta = ruta_configuracion()

    ruta = Path(ruta)

    bases_datos = cargar_bases_datos(ruta)

    config = ConfigParser(interpolation=None)

    if not config.read(ruta, encoding="utf-8"):
        raise ConfigError(
            f"No se pudo leer el archivo de configuración: {ruta}"
        )

    resultado: dict[str, list[tuple[str, str, str]]] = {}

    for seccion in config.sections():
        if not seccion.lower().startswith("conciliacion:"):
            continue

        partes = [
            parte.strip()
            for parte in seccion.split(":")
        ]

        if len(partes) != 4:
            raise ConfigError(
                f"La sección [{seccion}] no tiene un formato válido."
            )

        _, base_datos, tipo, inmueble_ref = partes

        base_datos = base_datos.lower()
        tipo = tipo.upper()
        inmueble_ref = inmueble_ref.upper()

        if base_datos not in bases_datos:
            raise ConfigError(
                f"La sección [{seccion}] corresponde a "
                f"la base de datos inexistente {base_datos}."
            )

        aliases = [
            linea.strip()
            for linea in config[seccion].get("alias", "").splitlines()
            if linea.strip()
        ]

        if not aliases:
            raise ConfigError(
                f"La sección [{seccion}] no contiene ningún alias."
            )

        resultado.setdefault(
            base_datos,
            [],
        ).extend(
            (
                tipo,
                inmueble_ref,
                alias,
            )
            for alias in aliases
        )

    return resultado


def cargar_debug_conciliacion(
    ruta: str | Path | None = None,
) -> bool:
    """Indica si está habilitado el diagnóstico de conciliación."""

    if ruta is None:
        ruta = ruta_configuracion()

    config = ConfigParser(interpolation=None)

    if not config.read(ruta, encoding="utf-8"):
        raise ConfigError(
            f"No se pudo leer el archivo de configuración: {ruta}"
        )

    try:
        return config.getboolean(
            "app",
            "debug_conciliacion",
            fallback=False,
        )
    except ValueError as exc:
        raise ConfigError(
            "debug_conciliacion debe ser true o false."
        ) from exc


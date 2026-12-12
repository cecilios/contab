
"""Servicios para el informe de detalle de ingresos y gastos."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from contab.config import CategoriaContable

from contab.models import (
    ApunteContable,
    Inmueble,
)
from contab.informes.services import (
    _importe_firmado,
    _distribucion_inmueble,
    _base_propietario,
    _base_propietario_distribucion,
)



@dataclass
class LineaDetalle:
    """Línea individual de detalle de un informe."""

    fecha: date
    concepto: str
    importe: int
    apunte_id: int | None = None


@dataclass
class SubgrupoDetalle:
    """Agrupación de líneas dentro de un grupo."""

    codigo: str
    nombre: str
    lineas: list[LineaDetalle]
    total: int


@dataclass
class GrupoDetalle:
    """Grupo con líneas directas y posibles subgrupos."""

    codigo: str
    nombre: str
    lineas: list[LineaDetalle]
    subgrupos: list[SubgrupoDetalle]
    total: int


@dataclass
class BloqueDetalle:
    """Bloque de grupos con su total acumulado."""

    nombre: str
    grupos: list[GrupoDetalle]
    total: int


@dataclass
class DetalleIngresosGastos:
    """Resultado completo del informe anual de detalle."""

    inmueble: Inmueble
    anio: int
    ingresos: BloqueDetalle
    gastos: BloqueDetalle
    resultado: int


def preparar_apuntes_detalle_ingresos_gastos(
    *,
    inmueble: Inmueble,
    apuntes: Sequence[ApunteContable],
    anio: int,
) -> list[dict]:
    """Prepara los apuntes incluidos en el detalle de ingresos y gastos.

    Los importes corresponden a las bases contables atribuibles
    al propietario y se expresan en céntimos, con su signo.

    Se utilizan las distribuciones e imputaciones persistidas.
    """

    filas = []

    for apunte in apuntes:
        if apunte.fecha.year != anio:
            continue

        if apunte.tratamiento not in {
            "CONTABILIZAR",
            "FACTURAR",
            "REPERCUTIR",
        }:
            continue

        distribucion = _distribucion_inmueble(
            apunte=apunte,
            inmueble=inmueble,
        )

        if (
            apunte.inmueble_id != inmueble.id
            and distribucion is None
        ):
            continue

        if apunte.naturaleza == "INGRESO":
            base = (
                distribucion.base
                if distribucion is not None
                else apunte.base
            )

        else:
            base = (
                _base_propietario_distribucion(distribucion)
                if distribucion is not None
                else _base_propietario(apunte)
            )

            # Los gastos totalmente repercutidos al inquilino
            # no forman parte de este informe.
            if (
                apunte.tratamiento == "REPERCUTIR"
                and base == 0
            ):
                continue

        filas.append(
            {
                "apunte_id": apunte.id,
                "fecha": apunte.fecha,
                "concepto": apunte.concepto,
                "naturaleza": apunte.naturaleza,
                "categoria": apunte.categoria,
                "subcategoria": apunte.subcategoria,
                "importe": _importe_firmado(
                    apunte,
                    base,
                ),
            }
        )

    return sorted(
        filas,
        key=lambda fila: (
            fila["fecha"],
            fila["apunte_id"] or 0,
        ),
    )


def preparar_detalle_ingresos_gastos(
    *,
    inmueble: Inmueble,
    apuntes: Sequence[ApunteContable],
    categorias: dict[str, CategoriaContable],
    anio: int,
) -> DetalleIngresosGastos:
    """Prepara el informe agrupado por categorías y subcategorías.

    Los grupos y subgrupos se ordenan por código contable.
    Las líneas conservan su orden cronológico.

    Todos los importes se expresan en céntimos.
    """

    filas = preparar_apuntes_detalle_ingresos_gastos(
        inmueble=inmueble,
        apuntes=apuntes,
        anio=anio,
    )

    ingresos = BloqueDetalle(
        nombre="INGRESOS",
        grupos=[],
        total=0,
    )

    gastos = BloqueDetalle(
        nombre="GASTOS",
        grupos=[],
        total=0,
    )

    bloques = {
        "INGRESO": ingresos,
        "GASTO": gastos,
    }

    grupos: dict[str, GrupoDetalle] = {}

    subgrupos: dict[
        tuple[str, str],
        SubgrupoDetalle,
    ] = {}

    for fila in filas:
        codigo_categoria = fila["categoria"]
        codigo_subcategoria = fila["subcategoria"]
        apunte_id = fila["apunte_id"]

        categoria = categorias.get(codigo_categoria)

        if categoria is None:
            raise ValueError(
                f"La categoría contable {codigo_categoria} "
                f"del apunte {apunte_id} "
                "no está definida en el plan contable."
            )

        if categoria.naturaleza != fila["naturaleza"]:
            raise ValueError(
                f"La naturaleza del apunte {apunte_id} "
                f"no coincide con la de la categoría "
                f"{codigo_categoria}."
            )

        subcategoria = None

        if codigo_subcategoria:
            subcategoria = next(
                (
                    elemento
                    for elemento in categoria.subcategorias
                    if elemento.codigo == codigo_subcategoria
                ),
                None,
            )

            if subcategoria is None:
                raise ValueError(
                    "La subcategoría contable "
                    f"{codigo_categoria}.{codigo_subcategoria} "
                    f"del apunte {apunte_id} "
                    "no está definida en el plan contable."
                )

        bloque = bloques[categoria.naturaleza]

        # Crear el grupo cuando aparece su primera línea.
        if codigo_categoria not in grupos:
            grupo = GrupoDetalle(
                codigo=categoria.codigo_contable,
                nombre=categoria.nombre,
                lineas=[],
                subgrupos=[],
                total=0,
            )

            grupos[codigo_categoria] = grupo
            bloque.grupos.append(grupo)

        else:
            grupo = grupos[codigo_categoria]

        linea = LineaDetalle(
            fecha=fila["fecha"],
            concepto=fila["concepto"],
            importe=fila["importe"],
            apunte_id=apunte_id,
        )

        if subcategoria is None:
            # Apunte asociado directamente a la categoría.
            grupo.lineas.append(linea)

        else:
            clave_subgrupo = (
                codigo_categoria,
                codigo_subcategoria,
            )

            # Crear el subgrupo cuando aparece su primera línea.
            if clave_subgrupo not in subgrupos:
                subgrupo = SubgrupoDetalle(
                    codigo=(
                        f"{categoria.codigo_contable}."
                        f"{subcategoria.codigo_contable}"
                    ),
                    nombre=subcategoria.nombre,
                    lineas=[],
                    total=0,
                )

                subgrupos[clave_subgrupo] = subgrupo
                grupo.subgrupos.append(subgrupo)

            else:
                subgrupo = subgrupos[clave_subgrupo]

            subgrupo.lineas.append(linea)
            subgrupo.total += linea.importe

        grupo.total += linea.importe
        bloque.total += linea.importe

    # Ordenar los grupos y subgrupos por código contable.
    for bloque in bloques.values():
        bloque.grupos.sort(
            key=lambda grupo: grupo.codigo,
        )

        for grupo in bloque.grupos:
            grupo.subgrupos.sort(
                key=lambda subgrupo: subgrupo.codigo,
            )

    return DetalleIngresosGastos(
        inmueble=inmueble,
        anio=anio,
        ingresos=ingresos,
        gastos=gastos,
        resultado=ingresos.total - gastos.total,
    )


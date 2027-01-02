"""Define los modelos ORM de la base de datos de Contab."""

from datetime import date
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    ForeignKey,
    Integer,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from contab.database import Base


class Inmueble(Base):
    """Representa un inmueble o unidad arrendable gestionada por Contab."""

    __tablename__ = "inmueble"

    __table_args__ = (
        CheckConstraint(
            "participacion > 0 AND participacion <= 10000",
            name="ck_inmueble_participacion",
        ),
        CheckConstraint(
            "tipo IN ('T', 'P', 'L', 'G')",
            name="ck_inmueble_tipo",
        ),
        CheckConstraint(
            "tipo != 'T' "
            "OR ("
            "inmueble_padre_id IS NULL "
            "AND participacion = 10000"
            ")",
            name="ck_inmueble_total",
        ),
        CheckConstraint(
            "inmueble_padre_id IS NULL "
            "OR inmueble_padre_id != id",
            name="ck_inmueble_no_es_su_padre",
        ),
        CheckConstraint(
            "("
            "inmueble_padre_id IS NULL "
            "AND porcentaje_titular IS NOT NULL "
            "AND porcentaje_titular BETWEEN 0 AND 10000 "
            "AND tipo_derecho IS NOT NULL "
            "AND tipo_derecho IN ('PLENA_PROPIEDAD', 'USUFRUCTO') "
            "AND porcentaje_derecho IS NOT NULL "
            "AND porcentaje_derecho BETWEEN 0 AND 10000 "
            "AND fecha_adquisicion IS NOT NULL "
            "AND tipo_adquisicion IS NOT NULL "
            "AND tipo_adquisicion IN ('ONEROSA', 'LUCRATIVA') "
            "AND importe_adquisicion IS NOT NULL "
            "AND importe_adquisicion >= 0 "
            "AND gastos_adquisicion IS NOT NULL "
            "AND gastos_adquisicion >= 0"
            ") OR ("
            "inmueble_padre_id IS NOT NULL "
            "AND porcentaje_titular IS NULL "
            "AND tipo_derecho IS NULL "
            "AND porcentaje_derecho IS NULL "
            "AND fecha_adquisicion IS NULL "
            "AND tipo_adquisicion IS NULL "
            "AND importe_adquisicion IS NULL "
            "AND gastos_adquisicion IS NULL "
            "AND fecha_transmision IS NULL"
            ")",
            name="ck_inmueble_datos_propiedad",
        ),
        CheckConstraint(
            "fecha_transmision IS NULL "
            "OR fecha_transmision >= fecha_adquisicion",
            name="ck_inmueble_fechas_propiedad",
        ),
    )


    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    inmueble_padre_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "inmueble.id",
            name="fk_inmueble_padre",
            ondelete="RESTRICT",
        ),
    )

    tipo: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    referencia: Mapped[str] = mapped_column(Text, nullable=False, unique=True)
    codigo_facturacion: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        unique=True,
    )

    descripcion: Mapped[str] = mapped_column(Text, nullable=False)
    direccion: Mapped[str] = mapped_column(Text, nullable=False)
    codigo_postal: Mapped[str | None] = mapped_column(Text)
    poblacion: Mapped[str] = mapped_column(Text, nullable=False)
    provincia: Mapped[str] = mapped_column(Text, nullable=False)

    ref_catastral: Mapped[str | None] = mapped_column(Text)
    seguro: Mapped[str | None] = mapped_column(Text)

    # Los datos de propiedad corresponden al inmueble
    # independiente o al contenedor T.
    # En los locales hijos deben permanecer a NULL.

    porcentaje_titular: Mapped[int | None] = mapped_column(
        Integer,
    )

    tipo_derecho: Mapped[str | None] = mapped_column(
        Text,
    )

    porcentaje_derecho: Mapped[int | None] = mapped_column(
        Integer,
    )

    fecha_adquisicion: Mapped[date | None] = mapped_column(
        Date,
    )

    tipo_adquisicion: Mapped[str | None] = mapped_column(
        Text,
    )

    importe_adquisicion: Mapped[int | None] = mapped_column(
        Integer,
    )

    gastos_adquisicion: Mapped[int | None] = mapped_column(
        Integer,
    )

    fecha_transmision: Mapped[date | None] = mapped_column(
        Date,
    )

    ruta_documentos: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
    )

    participacion: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=10000,
    )

    activo: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
    )

    notas: Mapped[str | None] = mapped_column(Text)

    inmueble_padre: Mapped["Inmueble | None"] = relationship(
        back_populates="locales",
        remote_side=[id],
        foreign_keys=[inmueble_padre_id],
    )

    locales: Mapped[list["Inmueble"]] = relationship(
        back_populates="inmueble_padre",
        foreign_keys=[inmueble_padre_id],
        passive_deletes="all",
    )

    contratos: Mapped[list["Contrato"]] = relationship(
        back_populates="inmueble",
        passive_deletes="all",
    )

    apuntes_contables: Mapped[
        list["ApunteContable"]
    ] = relationship(
        back_populates="inmueble",
        passive_deletes="all",
    )

    movimientos_previstos: Mapped[
        list["MovimientoPrevisto"]
    ] = relationship(
        back_populates="inmueble",
        passive_deletes="all",
    )

    datos_fiscales: Mapped[
        list["DatosFiscalesInmueble"]
    ] = relationship(
        back_populates="inmueble",
        passive_deletes="all",
    )


class DatosFiscalesInmueble(Base):
    """Conserva los datos fiscales de un inmueble y ejercicio."""

    __tablename__ = "datos_fiscales_inmueble"

    __table_args__ = (
        UniqueConstraint(
            "inmueble_id",
            "ejercicio",
            name="uq_datos_fiscales_inmueble_ejercicio",
        ),
        CheckConstraint(
            "ejercicio BETWEEN 1 AND 9999",
            name="ck_datos_fiscales_inmueble_ejercicio",
        ),
        CheckConstraint(
            "valor_catastral >= 0 "
            "AND valor_suelo >= 0 "
            "AND valor_construccion >= 0 "
            "AND amortizacion_aplicada >= 0",
            name="ck_datos_fiscales_inmueble_importes",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    inmueble_id: Mapped[int] = mapped_column(
        ForeignKey("inmueble.id", ondelete="RESTRICT"),
        nullable=False,
    )

    ejercicio: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    valor_catastral: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    anio_revision_catastral: Mapped[int | None] = mapped_column(
        Integer,
    )

    valor_suelo: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    valor_construccion: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    amortizacion_aplicada: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    inmueble: Mapped["Inmueble"] = relationship(
        back_populates="datos_fiscales",
    )


class Inquilino(Base):
    """Representa una persona física o jurídica titular de contratos."""

    __tablename__ = "inquilino"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    nombre: Mapped[str] = mapped_column(Text, nullable=False)

    nif: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        unique=True,
    )

    direccion: Mapped[str | None] = mapped_column(Text)
    codigo_postal: Mapped[str | None] = mapped_column(Text)
    poblacion: Mapped[str | None] = mapped_column(Text)
    provincia: Mapped[str | None] = mapped_column(Text)

    email: Mapped[str | None] = mapped_column(Text)
    telefono: Mapped[str | None] = mapped_column(Text)

    notas: Mapped[str | None] = mapped_column(Text)

    contratos: Mapped[list["ContratoInquilino"]] = relationship(
        back_populates="inquilino",
        passive_deletes="all",
    )


class Contrato(Base):
    """Representa un contrato de alquiler asociado a un inmueble."""

    __tablename__ = "contrato"

    __table_args__ = (
        CheckConstraint(
            "fecha_vencimiento >= fecha_inicio",
            name="ck_contrato_fecha_vencimiento",
        ),
        CheckConstraint(
            "fecha_fin IS NULL OR fecha_fin >= fecha_inicio",
            name="ck_contrato_fecha_fin",
        ),
        CheckConstraint(
            "fecha_inicio_facturacion >= fecha_inicio",
            name="ck_contrato_fecha_inicio_facturacion",
        ),
        CheckConstraint(
            "fianza >= 0",
            name="ck_contrato_fianza",
        ),
        CheckConstraint(
            "iva_porcentaje >= 0",
            name="ck_contrato_iva",
        ),
        CheckConstraint(
            "retencion_porcentaje >= 0",
            name="ck_contrato_retencion",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    inmueble_id: Mapped[int] = mapped_column(
        ForeignKey("inmueble.id", ondelete="RESTRICT"),
        nullable=False,
    )
    fecha_inicio: Mapped[date] = mapped_column(Date, nullable=False)
    fecha_vencimiento: Mapped[date | None] = mapped_column(Date)
    fecha_fin: Mapped[date | None] = mapped_column(Date)
    genera_factura: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
    )
    fecha_inicio_facturacion: Mapped[date] = mapped_column(Date, nullable=False)
    fianza: Mapped[int] = mapped_column(Integer, nullable=False)
    iva_porcentaje: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    retencion_porcentaje: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )
    direccion_facturacion: Mapped[str] = mapped_column(Text, nullable=False)
    codigo_postal_facturacion: Mapped[str | None] = mapped_column(Text)
    poblacion_facturacion: Mapped[str] = mapped_column(Text, nullable=False)
    provincia_facturacion: Mapped[str] = mapped_column(Text, nullable=False)
    concepto_factura: Mapped[str] = mapped_column(Text, nullable=False)
    destino: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
    )
    notas: Mapped[str | None] = mapped_column(Text)
    inmueble: Mapped["Inmueble"] = relationship(
        back_populates="contratos",
    )
    titulares: Mapped[list["ContratoInquilino"]] = relationship(
        back_populates="contrato",
        passive_deletes="all",
    )
    rentas: Mapped[list["RentaContrato"]] = relationship(
        back_populates="contrato",
        passive_deletes="all",
    )
    revisiones_renta: Mapped[list["RevisionRenta"]] = relationship(
        back_populates="contrato",
        passive_deletes="all",
    )
    ajustes_renta: Mapped[list["AjusteRenta"]] = relationship(
        back_populates="contrato",
        passive_deletes="all",
    )
    anexos: Mapped[list["AnexoContrato"]] = relationship(
        back_populates="contrato",
        passive_deletes="all",
    )
    facturas: Mapped[list["Factura"]] = relationship(
        back_populates="contrato",
        passive_deletes="all",
    )
    movimientos_previstos: Mapped[
        list["MovimientoPrevisto"]
    ] = relationship(
        back_populates="contrato",
        passive_deletes="all",
    )
    imputaciones: Mapped[
        list["ImputacionContrato"]
    ] = relationship(
        back_populates="contrato",
        passive_deletes="all",
    )
    solicitudes_reembolso: Mapped[
        list["SolicitudReembolso"]
    ] = relationship(
        back_populates="contrato",
        passive_deletes="all",
    )


class ContratoInquilino(Base):
    """Relaciona un contrato con uno de sus titulares y establece su orden."""

    __tablename__ = "contrato_inquilino"

    __table_args__ = (
        CheckConstraint(
            "orden > 0",
            name="ck_contrato_inquilino_orden",
        ),
        UniqueConstraint(
            "contrato_id",
            "orden",
            name="uq_contrato_inquilino_orden",
        ),
    )

    contrato_id: Mapped[int] = mapped_column(
        ForeignKey("contrato.id", ondelete="RESTRICT"),
        primary_key=True,
    )

    inquilino_id: Mapped[int] = mapped_column(
        ForeignKey("inquilino.id", ondelete="RESTRICT"),
        primary_key=True,
    )

    orden: Mapped[int] = mapped_column(Integer, nullable=False)

    contrato: Mapped["Contrato"] = relationship(
        back_populates="titulares",
    )

    inquilino: Mapped["Inquilino"] = relationship(
        back_populates="contratos",
    )


class AnexoContrato(Base):
    """Representa una modificación contractual formalizada mediante anexo."""

    __tablename__ = "anexo_contrato"

    __table_args__ = (
        CheckConstraint(
            "tipo IN ('CAMBIO_RENTA', 'PRORROGA', 'CARENCIA')",
            name="ck_anexo_contrato_tipo",
        ),
        CheckConstraint(
            "("
            "tipo = 'CARENCIA' "
            "AND fecha_desde IS NOT NULL "
            "AND fecha_hasta IS NOT NULL"
            ") OR ("
            "tipo != 'CARENCIA' "
            "AND fecha_desde IS NULL "
            "AND fecha_hasta IS NULL"
            ")",
            name="ck_anexo_contrato_carencia_fechas",
        ),
        CheckConstraint(
            "fecha_hasta IS NULL "
            "OR fecha_desde IS NULL "
            "OR fecha_hasta >= fecha_desde",
            name="ck_anexo_contrato_periodo",
        ),
        CheckConstraint(
            "numero > 0",
            name="ck_anexo_contrato_numero",
        ),
        UniqueConstraint(
            "contrato_id",
            "numero",
            name="uq_anexo_contrato_numero",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    contrato_id: Mapped[int] = mapped_column(
        ForeignKey("contrato.id", ondelete="RESTRICT"),
        nullable=False,
    )

    numero: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    fecha: Mapped[date] = mapped_column(Date, nullable=False)

    tipo: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    nueva_fecha_vencimiento: Mapped[date | None] = mapped_column(Date)
    fecha_desde: Mapped[date | None] = mapped_column(Date)
    fecha_hasta: Mapped[date | None] = mapped_column(Date)

    descripcion: Mapped[str | None] = mapped_column(Text)

    contrato: Mapped["Contrato"] = relationship(
        back_populates="anexos",
    )

    rentas: Mapped[list["RentaContrato"]] = relationship(
        back_populates="anexo",
        passive_deletes="all",
    )

    ajustes_renta: Mapped[list["AjusteRenta"]] = relationship(
        back_populates="anexo",
        passive_deletes="all",
    )


class RentaContrato(Base):
    """Representa una renta ordinaria aplicable a un contrato desde un mes."""

    __tablename__ = "renta_contrato"

    __table_args__ = (
        CheckConstraint(
            "importe >= 0",
            name="ck_renta_contrato_importe",
        ),
        UniqueConstraint(
            "contrato_id",
            "fecha_desde",
            name="uq_renta_contrato_fecha_desde",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    contrato_id: Mapped[int] = mapped_column(
        ForeignKey("contrato.id", ondelete="RESTRICT"),
        nullable=False,
    )

    anexo_id: Mapped[int | None] = mapped_column(
        ForeignKey("anexo_contrato.id", ondelete="RESTRICT"),
    )

    fecha_desde: Mapped[date] = mapped_column(Date, nullable=False)
    importe: Mapped[int] = mapped_column(Integer, nullable=False)
    notas: Mapped[str | None] = mapped_column(Text)

    contrato: Mapped["Contrato"] = relationship(
        back_populates="rentas",
    )

    anexo: Mapped["AnexoContrato | None"] = relationship(
        back_populates="rentas",
    )


class RevisionRenta(Base):
    """Representa una revisión prevista o resuelta de la renta de un contrato."""

    __tablename__ = "revision_renta"

    __table_args__ = (
        CheckConstraint(
            "estado IN ('PENDIENTE', 'APLICADA', 'NO_APLICADA')",
            name="ck_revision_renta_estado",
        ),
        UniqueConstraint(
            "contrato_id",
            "fecha_prevista",
            name="uq_revision_renta_fecha_prevista",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    contrato_id: Mapped[int] = mapped_column(
        ForeignKey("contrato.id", ondelete="RESTRICT"),
        nullable=False,
    )

    fecha_prevista: Mapped[date] = mapped_column(Date, nullable=False)
    metodo: Mapped[str] = mapped_column(Text, nullable=False)

    estado: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="PENDIENTE",
    )

    porcentaje_aplicado: Mapped[int | None] = mapped_column(Integer)
    fecha_resolucion: Mapped[date | None] = mapped_column(Date)

    notas: Mapped[str | None] = mapped_column(Text)

    contrato: Mapped["Contrato"] = relationship(
        back_populates="revisiones_renta",
    )

    facturas: Mapped[list["Factura"]] = relationship(
        back_populates="revision_renta",
        passive_deletes="all",
    )


class AjusteRenta(Base):
    """Representa una modificación temporal de la renta facturable."""

    __tablename__ = "ajuste_renta"

    __table_args__ = (
        CheckConstraint(
            "fecha_hasta >= fecha_desde",
            name="ck_ajuste_renta_fechas",
        ),
        CheckConstraint(
            "tipo IN ('REDUCCION_PORCENTUAL', 'REDUCCION_FIJA', 'IMPORTE_FIJO')",
            name="ck_ajuste_renta_tipo",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    contrato_id: Mapped[int] = mapped_column(
        ForeignKey("contrato.id", ondelete="RESTRICT"),
        nullable=False,
    )

    anexo_id: Mapped[int | None] = mapped_column(
        ForeignKey("anexo_contrato.id", ondelete="RESTRICT"),
    )

    fecha_desde: Mapped[date] = mapped_column(Date, nullable=False)
    fecha_hasta: Mapped[date] = mapped_column(Date, nullable=False)

    tipo: Mapped[str] = mapped_column(Text, nullable=False)
    valor: Mapped[int] = mapped_column(Integer, nullable=False)

    notas: Mapped[str | None] = mapped_column(Text)

    contrato: Mapped["Contrato"] = relationship(
        back_populates="ajustes_renta",
    )

    anexo: Mapped["AnexoContrato | None"] = relationship(
        back_populates="ajustes_renta",
    )


class Factura(Base):
    """Representa una factura emitida por un contrato de alquiler."""

    __tablename__ = "factura"

    __table_args__ = (
        CheckConstraint(
            "numero_secuencia > 0",
            name="ck_factura_numero_secuencia",
        ),
        CheckConstraint(
            "anio > 0",
            name="ck_factura_anio",
        ),
        CheckConstraint(
            "iva_porcentaje >= 0",
            name="ck_factura_iva_porcentaje",
        ),
        CheckConstraint(
            "retencion_porcentaje >= 0",
            name="ck_factura_retencion_porcentaje",
        ),
        CheckConstraint(
            "estado IN ('EMITIDA', 'ANULADA')",
            name="ck_factura_estado",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    contrato_id: Mapped[int] = mapped_column(
        ForeignKey("contrato.id", ondelete="RESTRICT"),
        nullable=False,
    )

    numero_secuencia: Mapped[int] = mapped_column(Integer, nullable=False)
    anio: Mapped[int] = mapped_column(Integer, nullable=False)

    numero_factura: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        unique=True,
    )

    referencia_inmueble: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    descripcion_inmueble: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    direccion_facturacion: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    codigo_postal_facturacion: Mapped[str | None] = mapped_column(
        Text,
    )

    poblacion_facturacion: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    provincia_facturacion: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    apunte_contable_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "apunte_contable.id",
            ondelete="RESTRICT",
        ),
        unique=True,
    )

    fecha_emision: Mapped[date] = mapped_column(Date, nullable=False)
    periodo: Mapped[date] = mapped_column(Date, nullable=False)

    base: Mapped[int] = mapped_column(Integer, nullable=False)

    iva_porcentaje: Mapped[int] = mapped_column(Integer, nullable=False)
    iva_importe: Mapped[int] = mapped_column(Integer, nullable=False)

    retencion_porcentaje: Mapped[int] = mapped_column(Integer, nullable=False)
    retencion_importe: Mapped[int] = mapped_column(Integer, nullable=False)

    total: Mapped[int] = mapped_column(Integer, nullable=False)

    revision_renta_id: Mapped[int | None] = mapped_column(
        ForeignKey("revision_renta.id", ondelete="RESTRICT"),
    )

    aviso_revision: Mapped[str | None] = mapped_column(Text)

    estado: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="EMITIDA",
    )

    ruta_pdf: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
    )

    notas: Mapped[str | None] = mapped_column(Text)

    contrato: Mapped["Contrato"] = relationship(
        back_populates="facturas",
    )

    revision_renta: Mapped["RevisionRenta | None"] = relationship(
        back_populates="facturas",
    )

    lineas: Mapped[list["FacturaLinea"]] = relationship(
        back_populates="factura",
        passive_deletes="all",
    )

    destinatarios: Mapped[list["FacturaDestinatario"]] = relationship(
        back_populates="factura",
        order_by="FacturaDestinatario.orden",
        passive_deletes="all",
    )

    apunte_contable: Mapped["ApunteContable | None"] = relationship()


class FacturaDestinatario(Base):
    """Conserva un destinatario tal como figuraba en una factura emitida."""

    __tablename__ = "factura_destinatario"

    __table_args__ = (
        CheckConstraint(
            "orden > 0",
            name="ck_factura_destinatario_orden",
        ),
        UniqueConstraint(
            "factura_id",
            "orden",
            name="uq_factura_destinatario_orden",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    factura_id: Mapped[int] = mapped_column(
        ForeignKey(
            "factura.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    orden: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    nombre: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    nif: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    factura: Mapped["Factura"] = relationship(
        back_populates="destinatarios",
    )


class FacturaLinea(Base):
    """Representa un concepto económico incluido en una factura."""

    __tablename__ = "factura_linea"

    __table_args__ = (
        UniqueConstraint(
            "factura_id",
            "orden",
            name="uq_factura_linea_orden",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    factura_id: Mapped[int] = mapped_column(
        ForeignKey("factura.id", ondelete="RESTRICT"),
        nullable=False,
    )

    orden: Mapped[int] = mapped_column(Integer, nullable=False)
    concepto: Mapped[str] = mapped_column(Text, nullable=False)
    importe: Mapped[int] = mapped_column(Integer, nullable=False)

    factura: Mapped["Factura"] = relationship(
        back_populates="lineas",
    )
    imputacion_facturable: Mapped[
        "ImputacionContrato | None"
    ] = relationship(
        back_populates="factura_linea",
        uselist=False,
    )


class ApunteContable(Base):
    """Representa un ingreso o gasto atribuido a un inmueble."""

    __tablename__ = "apunte_contable"

    __table_args__ = (
        CheckConstraint(
            "naturaleza IN ('INGRESO', 'GASTO')",
            name="ck_apunte_contable_naturaleza",
        ),
        CheckConstraint(
            "base >= 0",
            name="ck_apunte_contable_base",
        ),
        CheckConstraint(
            "iva_importe >= 0",
            name="ck_apunte_contable_iva",
        ),
        CheckConstraint(
            "retencion_importe >= 0",
            name="ck_apunte_contable_retencion",
        ),
        CheckConstraint(
            "total >= 0",
            name="ck_apunte_contable_total",
        ),
        CheckConstraint(
            """
            (
                periodo_desde IS NULL
                AND periodo_hasta IS NULL
            )
            OR
            (
                periodo_desde IS NOT NULL
                AND periodo_hasta IS NOT NULL
            )
            """,
            name="ck_apunte_contable_periodo_completo",
        ),
        CheckConstraint(
            """
            periodo_desde IS NULL
            OR periodo_hasta >= periodo_desde
            """,
            name="ck_apunte_contable_periodo_orden",
        ),
        CheckConstraint(
            """
            (
                periodo_desde IS NULL
                AND periodo_hasta IS NULL
                AND dia_hasta_incluido IS NULL
            )
            OR
            (
                periodo_desde IS NOT NULL
                AND periodo_hasta IS NOT NULL
                AND dia_hasta_incluido IS NOT NULL
                AND dia_hasta_incluido IN (0, 1)
            )
            """,
            name="ck_apunte_contable_dia_hasta_incluido",
        ),
        CheckConstraint(
            """
            tratamiento IN (
                'CONTABILIZAR',
                'REPERCUTIR',
                'FACTURAR'
            )
            """,
            name="ck_apunte_contable_tratamiento",
        ),
        CheckConstraint(
            """
            (
                tratamiento = 'REPERCUTIR'
                AND criterio_reparto IS NOT NULL
                AND criterio_reparto IN ('PERIODO', 'FECHA')
            )
            OR
            (
                tratamiento != 'REPERCUTIR'
                AND criterio_reparto IS NULL
            )
            """,
            name="ck_apunte_contable_criterio_reparto",
        ),
        CheckConstraint(
            """
            criterio_reparto IS NULL
            OR criterio_reparto != 'PERIODO'
            OR (
                periodo_desde IS NOT NULL
                AND periodo_hasta IS NOT NULL
            )
            """,
            name="ck_apunte_contable_criterio_reparto_periodo",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    inmueble_id: Mapped[int] = mapped_column(
        ForeignKey("inmueble.id", ondelete="RESTRICT"),
        nullable=False,
    )

    fecha: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    naturaleza: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    categoria: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    subcategoria: Mapped[str | None] = mapped_column(Text)

    clasificacion_fiscal_irpf: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    concepto: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    periodo_desde: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )

    periodo_hasta: Mapped[date | None] = mapped_column(
        Date,
        nullable=True,
    )

    dia_hasta_incluido: Mapped[bool | None] = mapped_column(
        Boolean,
        nullable=True,
    )

    tratamiento: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="CONTABILIZAR",
    )

    criterio_reparto: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    nombre_documento: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
    )

    base: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    iva_importe: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    retencion_importe: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    total: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    importe_negativo: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="0",
    )

    tercero_nombre: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
    )

    tercero_nif: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
    )

    referencia_documento: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
    )

    ruta_documento: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
    )

    notas: Mapped[str | None] = mapped_column(Text)

    inmueble: Mapped["Inmueble"] = relationship(
        back_populates="apuntes_contables",
    )

    movimientos_previstos: Mapped[
        list["MovimientoPrevisto"]
    ] = relationship(
        back_populates="apunte",
        passive_deletes="all",
    )

    distribuciones: Mapped[
        list["DistribucionApunte"]
    ] = relationship(
        back_populates="apunte",
        passive_deletes="all",
    )
    imputaciones_contrato: Mapped[
        list["ImputacionContrato"]
    ] = relationship(
        back_populates="apunte",
        passive_deletes="all",
    )


class DistribucionApunte(Base):
    """Representa la parte de un apunte común atribuida a un local."""

    __tablename__ = "distribucion_apunte"

    __table_args__ = (
        UniqueConstraint(
            "apunte_id",
            "inmueble_id",
            name="uq_distribucion_apunte_inmueble",
        ),
        CheckConstraint(
            "participacion > 0 AND participacion <= 10000",
            name="ck_distribucion_apunte_participacion",
        ),
        CheckConstraint(
            "base >= 0",
            name="ck_distribucion_apunte_base",
        ),
        CheckConstraint(
            "iva_importe >= 0",
            name="ck_distribucion_apunte_iva",
        ),
        CheckConstraint(
            "retencion_importe >= 0",
            name="ck_distribucion_apunte_retencion",
        ),
        CheckConstraint(
            "total >= 0",
            name="ck_distribucion_apunte_total",
        ),
        CheckConstraint(
            "total = base + iva_importe - retencion_importe",
            name="ck_distribucion_apunte_total_coherente",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    apunte_id: Mapped[int] = mapped_column(
        ForeignKey(
            "apunte_contable.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    inmueble_id: Mapped[int] = mapped_column(
        ForeignKey(
            "inmueble.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    participacion: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    base: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    iva_importe: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    retencion_importe: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
    )

    total: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    apunte: Mapped["ApunteContable"] = relationship(
        back_populates="distribuciones",
    )

    inmueble: Mapped["Inmueble"] = relationship()

    imputaciones_contrato: Mapped[
        list["ImputacionContrato"]
    ] = relationship(
        back_populates="distribucion_apunte",
        passive_deletes="all",
    )


class ImputacionContrato(Base):
    """Representa la parte de un gasto atribuida a un contrato."""

    __tablename__ = "imputacion_contrato"

    __table_args__ = (
        CheckConstraint(
            """
            (
                apunte_id IS NOT NULL
                AND distribucion_apunte_id IS NULL
            )
            OR
            (
                apunte_id IS NULL
                AND distribucion_apunte_id IS NOT NULL
            )
            """,
            name="ck_imputacion_contrato_origen",
        ),
        CheckConstraint(
            "importe > 0",
            name="ck_imputacion_contrato_importe",
        ),
        CheckConstraint(
            "base >= 0",
            name="ck_imputacion_contrato_base",
        ),
        CheckConstraint(
            "iva_importe >= 0",
            name="ck_imputacion_contrato_iva",
        ),
        CheckConstraint(
            "retencion_importe >= 0",
            name="ck_imputacion_contrato_retencion",
        ),
        CheckConstraint(
            "importe = base + iva_importe - retencion_importe",
            name="ck_imputacion_contrato_total",
        ),
        UniqueConstraint(
            "apunte_id",
            "contrato_id",
            name="uq_imputacion_contrato_apunte",
        ),
        UniqueConstraint(
            "distribucion_apunte_id",
            "contrato_id",
            name="uq_imputacion_contrato_distribucion",
        ),
        UniqueConstraint(
            "factura_linea_id",
            name="uq_imputacion_contrato_factura_linea",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    apunte_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "apunte_contable.id",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )

    distribucion_apunte_id: Mapped[
        int | None
    ] = mapped_column(
        ForeignKey(
            "distribucion_apunte.id",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )

    factura_linea_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "factura_linea.id",
            name="fk_imputacion_contrato_factura_linea",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )

    contrato_id: Mapped[int] = mapped_column(
        ForeignKey(
            "contrato.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    importe: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    base: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    iva_importe: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    retencion_importe: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    asumido_por_propietario: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="0",
    )

    apunte: Mapped[
        "ApunteContable | None"
    ] = relationship(
        back_populates="imputaciones_contrato",
    )

    distribucion_apunte: Mapped[
        "DistribucionApunte | None"
    ] = relationship(
        back_populates="imputaciones_contrato",
    )

    factura_linea: Mapped[
        "FacturaLinea | None"
    ] = relationship(
        back_populates="imputacion_facturable",
    )

    contrato: Mapped["Contrato"] = relationship(
        back_populates="imputaciones",
    )


class SolicitudReembolso(Base):
    """Representa una solicitud de reembolso enviada a un contrato."""

    __tablename__ = "solicitud_reembolso"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    contrato_id: Mapped[int] = mapped_column(
        ForeignKey(
            "contrato.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    fecha_envio: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    contrato: Mapped["Contrato"] = relationship(
        back_populates="solicitudes_reembolso",
    )

    lineas: Mapped[
        list["SolicitudReembolsoLinea"]
    ] = relationship(
        back_populates="solicitud",
        passive_deletes="all",
    )

    movimiento_previsto: Mapped[
        "MovimientoPrevisto | None"
    ] = relationship(
        back_populates="solicitud_reembolso",
        uselist=False,
    )

    @property
    def total(self) -> int:
        """Devuelve el saldo firmado de la solicitud."""

        total = 0

        for linea in self.lineas:
            if linea.apunte is not None:
                apunte = linea.apunte
            else:
                apunte = linea.distribucion_apunte.apunte

            signo = -1 if apunte.importe_negativo else 1

            total += signo * linea.importe

        return total


class SolicitudReembolsoLinea(Base):
    """Conserva un gasto incluido en una solicitud de reembolso."""

    __tablename__ = "solicitud_reembolso_linea"

    __table_args__ = (
        CheckConstraint(
            """
            (
                apunte_id IS NOT NULL
                AND distribucion_apunte_id IS NULL
            )
            OR
            (
                apunte_id IS NULL
                AND distribucion_apunte_id IS NOT NULL
            )
            """,
            name="ck_solicitud_reembolso_linea_origen",
        ),
        CheckConstraint(
            "importe > 0",
            name="ck_solicitud_reembolso_linea_importe",
        ),
        UniqueConstraint(
            "solicitud_id",
            "apunte_id",
            name="uq_solicitud_reembolso_linea_apunte",
        ),
        UniqueConstraint(
            "solicitud_id",
            "distribucion_apunte_id",
            name="uq_solicitud_reembolso_linea_distribucion",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    solicitud_id: Mapped[int] = mapped_column(
        ForeignKey(
            "solicitud_reembolso.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    apunte_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "apunte_contable.id",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )

    distribucion_apunte_id: Mapped[
        int | None
    ] = mapped_column(
        ForeignKey(
            "distribucion_apunte.id",
            ondelete="RESTRICT",
        ),
        nullable=True,
    )

    concepto: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    importe: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    solicitud: Mapped[
        "SolicitudReembolso"
    ] = relationship(
        back_populates="lineas",
    )

    apunte: Mapped[
        "ApunteContable | None"
    ] = relationship()

    distribucion_apunte: Mapped[
        "DistribucionApunte | None"
    ] = relationship()


class MovimientoPrevisto(Base):
    """Representa un cobro o pago esperado para conciliación."""

    __tablename__ = "movimiento_previsto"

    __table_args__ = (
        CheckConstraint(
            "naturaleza IN ('INGRESO', 'GASTO')",
            name="ck_movimiento_previsto_naturaleza",
        ),
        CheckConstraint(
            "importe_esperado > 0",
            name="ck_movimiento_previsto_importe",
        ),
        CheckConstraint(
            "estado IN ("
            "'PENDIENTE', "
            "'PARCIAL', "
            "'CONCILIADO', "
            "'CANCELADO'"
            ")",
            name="ck_movimiento_previsto_estado",
        ),
        CheckConstraint(
            """
            fecha_prevista_hasta IS NULL
            OR fecha_prevista_desde IS NOT NULL
            """,
            name="ck_movimiento_previsto_fechas_completas",
        ),
        CheckConstraint(
            """
            fecha_prevista_desde IS NULL
            OR fecha_prevista_hasta IS NULL
            OR fecha_prevista_hasta >= fecha_prevista_desde
            """,
            name="ck_movimiento_previsto_fechas_orden",
        ),
        CheckConstraint(
            """
            metodo_conciliacion IS NULL
            OR metodo_conciliacion IN ('INDIVIDUAL', 'MANUAL')
            """,
            name="ck_movimiento_previsto_metodo_conciliacion",
        ),
        CheckConstraint(
            """
            (
                apunte_id IS NOT NULL
                AND solicitud_reembolso_id IS NULL
            )
            OR
            (
                apunte_id IS NULL
                AND solicitud_reembolso_id IS NOT NULL
            )
            """,
            name="ck_movimiento_previsto_origen",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    inmueble_id: Mapped[int] = mapped_column(
        ForeignKey("inmueble.id", ondelete="RESTRICT"),
        nullable=False,
    )

    contrato_id: Mapped[int | None] = mapped_column(
        ForeignKey("contrato.id", ondelete="RESTRICT"),
    )

    apunte_id: Mapped[int | None] = mapped_column(
        ForeignKey(
            "apunte_contable.id",
            ondelete="RESTRICT",
        ),
    )

    solicitud_reembolso_id: Mapped[
        int | None
    ] = mapped_column(
        ForeignKey(
            "solicitud_reembolso.id",
            ondelete="RESTRICT",
        ),
        unique=True,
    )

    fecha_prevista_desde: Mapped[
        date | None
    ] = mapped_column(
        Date,
        nullable=True,
    )

    fecha_prevista_hasta: Mapped[
        date | None
    ] = mapped_column(
        Date,
        nullable=True,
    )

    naturaleza: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    concepto: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    importe_esperado: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    contraparte: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
    )

    estado: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="PENDIENTE",
    )

    metodo_conciliacion: Mapped[str | None] = mapped_column(Text)

    notas: Mapped[str | None] = mapped_column(Text)

    inmueble: Mapped["Inmueble"] = relationship(
        back_populates="movimientos_previstos",
    )

    contrato: Mapped["Contrato | None"] = relationship(
        back_populates="movimientos_previstos",
    )

    apunte: Mapped["ApunteContable | None"] = relationship(
        back_populates="movimientos_previstos",
    )

    solicitud_reembolso: Mapped[
        "SolicitudReembolso | None"
    ] = relationship(
        back_populates="movimiento_previsto",
    )

    conciliaciones: Mapped[
        list["Conciliacion"]
    ] = relationship(
        back_populates="movimiento_previsto",
        passive_deletes="all",
    )


class MovimientoBancario(Base):
    """Movimiento bancario importado para su conciliación."""

    __tablename__ = "movimiento_bancario"

    __table_args__ = (
        CheckConstraint(
            "naturaleza IN ('INGRESO', 'GASTO')",
            name="ck_movimiento_bancario_naturaleza",
        ),
        CheckConstraint(
            "importe > 0",
            name="ck_movimiento_bancario_importe",
        ),
        CheckConstraint(
            "estado IN ("
            "'PENDIENTE', "
            "'PARCIAL', "
            "'CONCILIADO', "
            "'DESCARTADO'"
            ")",
            name="ck_movimiento_bancario_estado",
        ),
        UniqueConstraint(
            "huella_importacion",
            name="uq_movimiento_bancario_huella",
        ),
    )

    id: Mapped[int] = mapped_column(
        primary_key=True,
    )

    fecha: Mapped[date] = mapped_column(
        nullable=False,
    )

    naturaleza: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    importe: Mapped[int] = mapped_column(
        nullable=False,
    )

    tipo_original: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    descripcion_original: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
    )

    referencia_bancaria: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="",
    )

    huella_importacion: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    estado: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="PENDIENTE",
    )

    conciliaciones: Mapped[
        list["Conciliacion"]
    ] = relationship(
        back_populates="movimiento_bancario",
        passive_deletes="all",
    )


class Conciliacion(Base):
    """Relaciona un movimiento bancario con un movimiento previsto."""

    __tablename__ = "conciliacion"

    __table_args__ = (
        CheckConstraint(
            "importe_asociado > 0",
            name="ck_conciliacion_importe_positivo",
        ),
        UniqueConstraint(
            "movimiento_bancario_id",
            "movimiento_previsto_id",
            name="uq_conciliacion_movimientos",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    movimiento_bancario_id: Mapped[int] = mapped_column(
        ForeignKey(
            "movimiento_bancario.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    movimiento_previsto_id: Mapped[int] = mapped_column(
        ForeignKey(
            "movimiento_previsto.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    importe_asociado: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    cierra_bancario: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="0",
    )

    cierra_previsto: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default="0",
    )

    movimiento_bancario: Mapped["MovimientoBancario"] = relationship(
        back_populates="conciliaciones",
    )

    movimiento_previsto: Mapped["MovimientoPrevisto"] = relationship(
        back_populates="conciliaciones",
    )


class ElementoAmortizable(Base):
    """Representa una mejora o un bien mueble amortizable."""

    __tablename__ = "elemento_amortizable"

    __table_args__ = (
        CheckConstraint(
            "tipo IN ('MEJORA', 'BIEN_MUEBLE')",
            name="ck_elemento_amortizable_tipo",
        ),
        CheckConstraint(
            "coste > 0",
            name="ck_elemento_amortizable_coste",
        ),
        CheckConstraint(
            "fecha_inicio_amortizacion >= fecha_adquisicion",
            name="ck_elemento_amortizable_fecha_inicio",
        ),
        CheckConstraint(
            """
            fecha_baja IS NULL
            OR fecha_baja >= fecha_inicio_amortizacion
            """,
            name="ck_elemento_amortizable_fecha_baja",
        ),
        CheckConstraint(
            """
            (
                tipo = 'MEJORA'
                AND porcentaje_amortizacion IS NULL
            )
            OR
            (
                tipo = 'BIEN_MUEBLE'
                AND porcentaje_amortizacion IS NOT NULL
                AND porcentaje_amortizacion BETWEEN 1 AND 10000
            )
            """,
            name="ck_elemento_amortizable_porcentaje",
        ),
        CheckConstraint(
            """
            (
                amortizacion_acumulada_inicial IS NULL
                AND ejercicio_hasta_amortizacion_inicial IS NULL
            )
            OR
            (
                tipo = 'BIEN_MUEBLE'
                AND amortizacion_acumulada_inicial IS NOT NULL
                AND ejercicio_hasta_amortizacion_inicial IS NOT NULL
                AND amortizacion_acumulada_inicial
                    BETWEEN 0 AND coste
                AND ejercicio_hasta_amortizacion_inicial
                    BETWEEN 1 AND 9999
            )
            """,
            name="ck_elemento_amortizable_amortizacion_inicial",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    inmueble_id: Mapped[int] = mapped_column(
        ForeignKey(
            "inmueble.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    tipo: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    concepto: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    fecha_adquisicion: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    fecha_inicio_amortizacion: Mapped[date] = mapped_column(
        Date,
        nullable=False,
    )

    fecha_baja: Mapped[date | None] = mapped_column(Date)

    coste: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    porcentaje_amortizacion: Mapped[int | None] = mapped_column(
        Integer,
    )

    amortizacion_acumulada_inicial: Mapped[int | None] = mapped_column(
        Integer,
    )

    ejercicio_hasta_amortizacion_inicial: Mapped[int | None] = (
        mapped_column(Integer)
    )

    inmueble: Mapped["Inmueble"] = relationship()

    vinculaciones_apuntes: Mapped[
        list["ElementoAmortizableApunte"]
    ] = relationship(
        back_populates="elemento",
        passive_deletes="all",
    )

    amortizaciones: Mapped[
        list["AmortizacionElemento"]
    ] = relationship(
        back_populates="elemento",
        passive_deletes="all",
    )


class ElementoAmortizableApunte(Base):
    """Vincula un elemento amortizable con un apunte contable."""

    __tablename__ = "elemento_amortizable_apunte"

    elemento_id: Mapped[int] = mapped_column(
        ForeignKey(
            "elemento_amortizable.id",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    )

    apunte_id: Mapped[int] = mapped_column(
        ForeignKey(
            "apunte_contable.id",
            ondelete="RESTRICT",
        ),
        primary_key=True,
    )

    elemento: Mapped["ElementoAmortizable"] = relationship(
        back_populates="vinculaciones_apuntes",
    )

    apunte: Mapped["ApunteContable"] = relationship()


class AmortizacionElemento(Base):
    """Conserva la amortización aplicada a un bien en un ejercicio."""

    __tablename__ = "amortizacion_elemento"

    __table_args__ = (
        UniqueConstraint(
            "elemento_id",
            "ejercicio",
            name="uq_amortizacion_elemento_ejercicio",
        ),
        CheckConstraint(
            "ejercicio BETWEEN 1 AND 9999",
            name="ck_amortizacion_elemento_ejercicio",
        ),
        CheckConstraint(
            "importe >= 0",
            name="ck_amortizacion_elemento_importe",
        ),
    )

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
    )

    elemento_id: Mapped[int] = mapped_column(
        ForeignKey(
            "elemento_amortizable.id",
            ondelete="RESTRICT",
        ),
        nullable=False,
    )

    ejercicio: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    importe: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
    )

    elemento: Mapped["ElementoAmortizable"] = relationship(
        back_populates="amortizaciones",
    )



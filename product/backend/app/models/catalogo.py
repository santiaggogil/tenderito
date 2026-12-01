"""Modelos del catálogo (CMP-03) e inventario (CMP-04): productos y su trazabilidad.

La categoría vive en ``models/tienda.py`` (lote 1); aquí se referencia por id.
Montos en pesos colombianos como enteros (DD-10). Fotos como file_id de Telegram (DD-04).
"""
from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer, String, UniqueConstraint, func,
)

from app.db.session import Base

MODO_EXISTENCIAS = "EXISTENCIAS"
MODO_SIMPLE = "SIMPLE"
MODOS_INVENTARIO = (MODO_EXISTENCIAS, MODO_SIMPLE)


class Producto(Base):
    __tablename__ = "productos"
    id = Column(Integer, primary_key=True, index=True)
    tienda_id = Column(Integer, ForeignKey("tiendas.id"), nullable=False, index=True)
    categoria_id = Column(Integer, ForeignKey("categorias.id"), nullable=False)
    nombre = Column(String, nullable=False)
    descripcion = Column(String, nullable=False, default="")
    unidad = Column(String, nullable=False)
    precio = Column(Integer, nullable=False)
    foto_file_id = Column(String, nullable=False)
    # SIMPLE: se usa ``disponible``. EXISTENCIAS: se usan ``existencias`` y ``umbral_bajo``
    # y ``disponible`` se mantiene sincronizado (existencias > 0).
    modo_inventario = Column(String, nullable=False, default=MODO_SIMPLE)
    existencias = Column(Integer, nullable=True)
    disponible = Column(Boolean, nullable=False, default=True)
    umbral_bajo = Column(Integer, nullable=True)
    activo = Column(Boolean, nullable=False, default=True)
    # Último nivel alertado (None, "BAJO", "AGOTADO"): evita repetir la alerta (D-07, AC-028, AC-071).
    nivel_alerta = Column(String, nullable=True)
    creado_en = Column(DateTime, nullable=False, default=func.now())
    actualizado_en = Column(DateTime, nullable=False, default=func.now(), onupdate=func.now())
    __table_args__ = (
        UniqueConstraint("tienda_id", "nombre", "unidad", name="_producto_tienda_nombre_unidad_uc"),
        CheckConstraint("precio > 0", name="_producto_precio_positivo"),
        CheckConstraint("modo_inventario IN ('EXISTENCIAS', 'SIMPLE')", name="_producto_modo_valido"),
        CheckConstraint("existencias IS NULL OR existencias >= 0", name="_producto_existencias_no_negativas"),
        CheckConstraint("umbral_bajo IS NULL OR umbral_bajo >= 0", name="_producto_umbral_no_negativo"),
    )


class ProductoCambio(Base):
    """Trazabilidad de cambios de un producto (AC-022): solo inserción."""
    __tablename__ = "producto_cambios"
    id = Column(Integer, primary_key=True, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id"), nullable=False, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    campo = Column(String, nullable=False)
    valor_anterior = Column(String, nullable=True)
    valor_nuevo = Column(String, nullable=True)
    fecha = Column(DateTime, nullable=False, default=func.now())

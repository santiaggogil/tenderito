"""Modelos del flujo del cliente: datos del cliente (CMP-07), carrito y pedidos (CMP-06).

Fechas en UTC sin zona (``utc_ahora``); los horarios de tienda se evalúan en hora de Colombia.
Montos en pesos colombianos como enteros (DD-10).
"""
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, CheckConstraint, Column, DateTime, ForeignKey, Integer, String, UniqueConstraint,
)

from app.db.session import Base

# Estados del pedido (SPEC sección 10b). En este lote solo se crea REGISTRADO.
REGISTRADO = "REGISTRADO"
CONFIRMADO = "CONFIRMADO"
EN_PREPARACION = "EN_PREPARACION"
LISTO = "LISTO"
DESPACHADO = "DESPACHADO"
ENTREGADO = "ENTREGADO"
CANCELADO = "CANCELADO"
RECHAZADO = "RECHAZADO"
ESTADOS_PEDIDO = (REGISTRADO, CONFIRMADO, EN_PREPARACION, LISTO, DESPACHADO, ENTREGADO, CANCELADO, RECHAZADO)

RECOGIDA = "RECOGIDA"
DOMICILIO = "DOMICILIO"
MODALIDADES = (RECOGIDA, DOMICILIO)

EFECTIVO = "EFECTIVO"
TRANSFERENCIA = "TRANSFERENCIA"
MEDIOS_PAGO = (EFECTIVO, TRANSFERENCIA)


def utc_ahora() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Cliente(Base):
    """Datos del cliente (D-13): se piden en el primer pedido y se precargan después."""
    __tablename__ = "clientes"
    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False, unique=True)
    nombre = Column(String, nullable=True)
    telefono = Column(String, nullable=True)
    direccion = Column(String, nullable=True)
    zona_id = Column(Integer, ForeignKey("zonas_envio.id"), nullable=True)
    anonimizado = Column(Boolean, nullable=False, default=False)
    creado_en = Column(DateTime, nullable=False, default=utc_ahora)
    actualizado_en = Column(DateTime, nullable=False, default=utc_ahora, onupdate=utc_ahora)


class AutorizacionDatos(Base):
    """Autorización de tratamiento de datos (Ley 1581 de 2012, D-28): versión del texto y fecha."""
    __tablename__ = "autorizaciones_datos"
    id = Column(Integer, primary_key=True, index=True)
    cliente_id = Column(Integer, ForeignKey("clientes.id"), nullable=False, index=True)
    version_texto = Column(String, nullable=False)
    aceptada_en = Column(DateTime, nullable=False, default=utc_ahora)


class Carrito(Base):
    """Un carrito por usuario y tienda (D-12). No reserva existencias (D-08)."""
    __tablename__ = "carritos"
    id = Column(Integer, primary_key=True, index=True)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    tienda_id = Column(Integer, ForeignKey("tiendas.id"), nullable=False)
    actualizado_en = Column(DateTime, nullable=False, default=utc_ahora)
    __table_args__ = (UniqueConstraint("usuario_id", "tienda_id", name="_carrito_usuario_tienda_uc"),)


class ItemCarrito(Base):
    __tablename__ = "items_carrito"
    id = Column(Integer, primary_key=True, index=True)
    carrito_id = Column(Integer, ForeignKey("carritos.id"), nullable=False, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id"), nullable=False)
    cantidad = Column(Integer, nullable=False)
    # Precio que vio el cliente al agregarlo: permite informar cambios al confirmar (D-20).
    precio_referencia = Column(Integer, nullable=False)
    __table_args__ = (
        UniqueConstraint("carrito_id", "producto_id", name="_item_carrito_producto_uc"),
        CheckConstraint("cantidad > 0", name="_item_carrito_cantidad_positiva"),
    )


class Pedido(Base):
    __tablename__ = "pedidos"
    id = Column(Integer, primary_key=True, index=True)
    tienda_id = Column(Integer, ForeignKey("tiendas.id"), nullable=False, index=True)
    cliente_id = Column(Integer, ForeignKey("clientes.id"), nullable=False, index=True)
    estado = Column(String, nullable=False, default=REGISTRADO)
    modalidad = Column(String, nullable=False)
    zona_id = Column(Integer, ForeignKey("zonas_envio.id"), nullable=True)
    direccion_entrega = Column(String, nullable=True)
    medio_pago = Column(String, nullable=False)
    comprobante_file_id = Column(String, nullable=True)
    observaciones = Column(String, nullable=True)
    subtotal = Column(Integer, nullable=False)
    descuento = Column(Integer, nullable=False, default=0)
    costo_domicilio = Column(Integer, nullable=False, default=0)
    total = Column(Integer, nullable=False)
    domiciliario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=True)
    motivo = Column(String, nullable=True)
    creado_en = Column(DateTime, nullable=False, default=utc_ahora)
    __table_args__ = (
        CheckConstraint("modalidad IN ('RECOGIDA', 'DOMICILIO')", name="_pedido_modalidad_valida"),
        CheckConstraint("medio_pago IN ('EFECTIVO', 'TRANSFERENCIA')", name="_pedido_medio_pago_valido"),
        CheckConstraint("total >= 0", name="_pedido_total_no_negativo"),
    )


class ItemPedido(Base):
    """Copia de nombre y precio al registrar: el pedido no cambia si luego cambia el producto."""
    __tablename__ = "items_pedido"
    id = Column(Integer, primary_key=True, index=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id"), nullable=False, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id"), nullable=False)
    nombre = Column(String, nullable=False)
    unidad = Column(String, nullable=False)
    precio_unitario = Column(Integer, nullable=False)
    cantidad = Column(Integer, nullable=False)
    descuento = Column(Integer, nullable=False, default=0)
    __table_args__ = (CheckConstraint("cantidad > 0", name="_item_pedido_cantidad_positiva"),)


class HistorialEstado(Base):
    """Trazabilidad de estados (DD-03): solo inserción, sin edición ni borrado."""
    __tablename__ = "historial_estado"
    id = Column(Integer, primary_key=True, index=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id"), nullable=False, index=True)
    estado_anterior = Column(String, nullable=True)
    estado_nuevo = Column(String, nullable=False)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    motivo = Column(String, nullable=True)
    fecha = Column(DateTime, nullable=False, default=utc_ahora)


class NovedadEntrega(Base):
    """Novedad reportada por el domiciliario durante la entrega (AC-055). Solo inserción."""
    __tablename__ = "novedades_entrega"
    id = Column(Integer, primary_key=True, index=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id"), nullable=False, index=True)
    domiciliario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    descripcion = Column(String, nullable=False)
    fecha = Column(DateTime, nullable=False, default=utc_ahora)


DESCUENTO = "DESCUENTO"
REINTEGRO = "REINTEGRO"


class MovimientoExistencias(Base):
    """Existencias descontadas al confirmar y reintegradas al cancelar (D-08, DD-02).

    Guarda exactamente lo que se descontó por pedido y producto, así el reintegro devuelve eso
    mismo aunque el producto haya cambiado de modo de inventario después. Solo inserción.
    """
    __tablename__ = "movimientos_existencias"
    id = Column(Integer, primary_key=True, index=True)
    pedido_id = Column(Integer, ForeignKey("pedidos.id"), nullable=False, index=True)
    producto_id = Column(Integer, ForeignKey("productos.id"), nullable=False)
    tipo = Column(String, nullable=False)
    cantidad = Column(Integer, nullable=False)
    usuario_id = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    fecha = Column(DateTime, nullable=False, default=utc_ahora)
    __table_args__ = (
        CheckConstraint("tipo IN ('DESCUENTO', 'REINTEGRO')", name="_movimiento_tipo_valido"),
        CheckConstraint("cantidad > 0", name="_movimiento_cantidad_positiva"),
    )

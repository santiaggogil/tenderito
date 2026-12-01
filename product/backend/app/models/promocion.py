"""Promociones (CMP-05, D-10, D-10a, D-11).

Porcentaje (1-100) o precio especial, sobre un producto o una categoría, vigente del día ``inicio``
al día ``fin`` (fechas de Colombia, ambos incluidos), con condiciones opcionales de cantidad mínima
del producto o valor mínimo del pedido.
"""
from sqlalchemy import Boolean, CheckConstraint, Column, Date, DateTime, ForeignKey, Integer, String

from app.db.session import Base
from app.models.pedido import utc_ahora

PORCENTAJE = "PORCENTAJE"
PRECIO_ESPECIAL = "PRECIO_ESPECIAL"
TIPOS_PROMOCION = (PORCENTAJE, PRECIO_ESPECIAL)


class Promocion(Base):
    __tablename__ = "promociones"
    id = Column(Integer, primary_key=True, index=True)
    tienda_id = Column(Integer, ForeignKey("tiendas.id"), nullable=False, index=True)
    tipo = Column(String, nullable=False)
    valor = Column(Integer, nullable=False)  # porcentaje 1-100 o precio especial en pesos
    producto_id = Column(Integer, ForeignKey("productos.id"), nullable=True)
    categoria_id = Column(Integer, ForeignKey("categorias.id"), nullable=True)
    inicio = Column(Date, nullable=False)
    fin = Column(Date, nullable=False)
    cantidad_minima = Column(Integer, nullable=True)
    valor_minimo_pedido = Column(Integer, nullable=True)
    activa = Column(Boolean, nullable=False, default=True)
    creada_por = Column(Integer, ForeignKey("usuarios.id"), nullable=False)
    creada_en = Column(DateTime, nullable=False, default=utc_ahora)
    __table_args__ = (
        CheckConstraint("tipo IN ('PORCENTAJE', 'PRECIO_ESPECIAL')", name="_promocion_tipo_valido"),
        CheckConstraint("fin >= inicio", name="_promocion_fin_despues_de_inicio"),
        CheckConstraint("(tipo <> 'PORCENTAJE') OR (valor BETWEEN 1 AND 100)", name="_promocion_porcentaje_1_100"),
        CheckConstraint("valor > 0", name="_promocion_valor_positivo"),
        CheckConstraint("(producto_id IS NULL) <> (categoria_id IS NULL)", name="_promocion_un_solo_alcance"),
    )

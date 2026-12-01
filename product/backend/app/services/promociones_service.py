"""Promociones (CMP-05). Punto único de cálculo (DD-07).

Lote 6 implementará las reglas (porcentaje / precio especial, vigencia, condiciones y la de
mayor beneficio, BR-013). Por ahora no hay promociones: todo el flujo del cliente ya pasa por
aquí, así que al implementarlas el detalle, el carrito, el resumen y la revalidación las
reflejarán sin cambios adicionales.
"""
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy.orm import Session

from app.models.catalogo import Producto


@dataclass(frozen=True)
class Promocion:
    descuento_unitario: int = 0
    descripcion: str | None = None


SIN_PROMOCION = Promocion()


def calcular_promocion(db: Session, producto: Producto, cantidad: int = 1, ahora: datetime | None = None) -> Promocion:
    """Promoción vigente de mayor beneficio para ``producto`` (lote 6). Hoy: sin descuento."""
    return SIN_PROMOCION

"""Promociones (CMP-05): gestión (RF-012, RF-013) y punto único de cálculo (DD-07).

``calcular_promocion`` es la única función que decide el descuento de un producto. La usan el
catálogo, el detalle, el carrito, la previsualización y el registro del pedido, así que la
revalidación (D-20) detecta automáticamente cualquier cambio de promoción.

Reglas:
- Vigente = activa y hoy (hora de Colombia) entre ``inicio`` y ``fin``, ambos incluidos (AC-029).
- Condiciones opcionales: cantidad mínima del producto y valor mínimo del pedido (subtotal antes de
  descuentos). Si no se cumplen, no aplica (D-10a, AC-030).
- Varias aplicables: solo la de mayor beneficio para el cliente, sin acumular (D-11, AC-032).
- Solo el Administrador gestiona promociones (``verificar_acceso(..., "promociones")``).
"""
from dataclasses import dataclass
from datetime import date, datetime

from sqlalchemy.orm import Session

from app.models.catalogo import Producto
from app.models.promocion import PORCENTAJE, PRECIO_ESPECIAL, TIPOS_PROMOCION, Promocion
from app.models.tienda import Categoria
from app.services import horario_service
from app.services.auth_service import verificar_acceso
from app.services.catalogo_service import error


def pesos(valor: int) -> str:
    return "$" + f"{int(valor):,}".replace(",", ".")


@dataclass(frozen=True)
class ResultadoPromocion:
    descuento_unitario: int = 0
    descripcion: str | None = None
    promocion_id: int | None = None


SIN_PROMOCION = ResultadoPromocion()


def hoy(ahora: datetime | None = None) -> date:
    return (ahora or horario_service.ahora_local()).date()


# ------------------------------------------------------------------ cálculo (DD-07)

def descuento_unitario(promo: Promocion, precio: int) -> int:
    if promo.tipo == PORCENTAJE:
        return precio * promo.valor // 100
    return max(precio - promo.valor, 0)  # precio especial: solo beneficia si es menor al precio


def describir(promo: Promocion) -> str:
    texto = f"-{promo.valor}%" if promo.tipo == PORCENTAJE else f"Precio especial {pesos(promo.valor)}"
    condiciones = []
    if promo.cantidad_minima:
        condiciones.append(f"desde {promo.cantidad_minima} unidades")
    if promo.valor_minimo_pedido:
        condiciones.append(f"en pedidos desde {pesos(promo.valor_minimo_pedido)}")
    return texto + (f" ({', '.join(condiciones)})" if condiciones else "")


def promociones_vigentes(db: Session, producto: Producto, dia: date) -> list[Promocion]:
    return (
        db.query(Promocion).filter(
            Promocion.tienda_id == producto.tienda_id, Promocion.activa == True,  # noqa: E712
            Promocion.inicio <= dia, Promocion.fin >= dia,
            (Promocion.producto_id == producto.id) | (Promocion.categoria_id == producto.categoria_id),
        ).order_by(Promocion.id).all()
    )


def condiciones_cumplidas(promo: Promocion, cantidad: int, subtotal_pedido: int | None) -> bool:
    if promo.cantidad_minima and cantidad < promo.cantidad_minima:
        return False
    if promo.valor_minimo_pedido and (subtotal_pedido is None or subtotal_pedido < promo.valor_minimo_pedido):
        return False
    return True


def calcular_promocion(
    db: Session, producto: Producto, cantidad: int = 1, subtotal_pedido: int | None = None,
    ahora: datetime | None = None,
) -> ResultadoPromocion:
    """Promoción vigente de mayor beneficio cuyas condiciones se cumplen (sin acumular).

    ``subtotal_pedido`` es el subtotal del carrito antes de descuentos; si no se conoce (catálogo),
    las promociones con valor mínimo de pedido no aplican.
    """
    mejor, mejor_beneficio = None, 0
    for promo in promociones_vigentes(db, producto, hoy(ahora)):
        if not condiciones_cumplidas(promo, cantidad, subtotal_pedido):
            continue
        beneficio = descuento_unitario(promo, producto.precio) * cantidad
        if beneficio > mejor_beneficio:  # empate: gana la más antigua (orden por id)
            mejor, mejor_beneficio = promo, beneficio
    if mejor is None:
        return SIN_PROMOCION
    return ResultadoPromocion(descuento_unitario(mejor, producto.precio), describir(mejor), mejor.id)


def textos_vigentes(db: Session, producto: Producto, ahora: datetime | None = None) -> list[str]:
    """Promociones vigentes del producto (incluye las condicionadas) para mostrar en el detalle."""
    return [describir(p) for p in promociones_vigentes(db, producto, hoy(ahora))
            if descuento_unitario(p, producto.precio) > 0]


# ------------------------------------------------------------------ gestión (RF-012, RF-013)

def _solo_admin(db: Session, usuario_id: int, tienda_id: int) -> None:
    verificar_acceso(db, usuario_id, tienda_id, "promociones")


def validar_datos(tipo, valor, inicio: date | None, fin: date | None, cantidad_minima=None,
                  valor_minimo_pedido=None) -> None:
    """AC-072: rechaza e indica el dato inválido."""
    if tipo not in TIPOS_PROMOCION:
        raise error(422, "TIPO_INVALIDO", "El tipo debe ser porcentaje o precio especial")
    if not isinstance(valor, int) or isinstance(valor, bool):
        raise error(422, "VALOR_INVALIDO", "El valor debe ser un número entero")
    if tipo == PORCENTAJE and not 1 <= valor <= 100:
        raise error(422, "PORCENTAJE_INVALIDO", "El porcentaje debe estar entre 1 y 100")
    if tipo == PRECIO_ESPECIAL and valor <= 0:
        raise error(422, "PRECIO_INVALIDO", "El precio especial debe ser mayor a cero")
    if inicio is None or fin is None:
        raise error(422, "VIGENCIA_REQUERIDA", "Indica la fecha de inicio y la de fin")
    if fin < inicio:
        raise error(422, "VIGENCIA_INVALIDA", "La fecha de fin no puede ser anterior a la de inicio")
    if cantidad_minima is not None and cantidad_minima < 1:
        raise error(422, "CONDICION_INVALIDA", "La cantidad mínima debe ser 1 o más")
    if valor_minimo_pedido is not None and valor_minimo_pedido < 1:
        raise error(422, "CONDICION_INVALIDA", "El valor mínimo del pedido debe ser mayor a cero")


def _objetivo(db: Session, tienda_id: int, producto_id: int | None, categoria_id: int | None) -> str:
    if (producto_id is None) == (categoria_id is None):
        raise error(422, "ALCANCE_INVALIDO", "Elige un producto o una categoría")
    if producto_id is not None:
        p = db.get(Producto, producto_id)
        if not p or p.tienda_id != tienda_id:
            raise error(404, "PRODUCTO_NO_ENCONTRADO", "El producto no existe en esta tienda")
        return f"{p.nombre} ({p.unidad})"
    c = db.get(Categoria, categoria_id)
    if not c or c.tienda_id != tienda_id:
        raise error(404, "CATEGORIA_NO_ENCONTRADA", "La categoría no existe en esta tienda")
    return f"categoría {c.nombre}"


def crear_promocion(
    db: Session, tienda_id: int, admin_id: int, tipo: str, valor: int, inicio: date, fin: date,
    producto_id: int | None = None, categoria_id: int | None = None,
    cantidad_minima: int | None = None, valor_minimo_pedido: int | None = None,
) -> Promocion:
    """AC-029: queda activa y se aplica sola durante su vigencia."""
    _solo_admin(db, admin_id, tienda_id)
    validar_datos(tipo, valor, inicio, fin, cantidad_minima, valor_minimo_pedido)
    _objetivo(db, tienda_id, producto_id, categoria_id)
    promo = Promocion(tienda_id=tienda_id, tipo=tipo, valor=valor, inicio=inicio, fin=fin, producto_id=producto_id,
                      categoria_id=categoria_id, cantidad_minima=cantidad_minima,
                      valor_minimo_pedido=valor_minimo_pedido, activa=True, creada_por=admin_id)
    db.add(promo)
    db.commit()
    return promo


def estado(promo: Promocion, dia: date) -> str:
    if not promo.activa:
        return "INACTIVA"
    if dia < promo.inicio:
        return "PROGRAMADA"
    if dia > promo.fin:
        return "VENCIDA"
    return "VIGENTE"


def _fila(db: Session, promo: Promocion, dia: date) -> dict:
    return {
        "id": promo.id, "tipo": promo.tipo, "valor": promo.valor, "inicio": promo.inicio, "fin": promo.fin,
        "producto_id": promo.producto_id, "categoria_id": promo.categoria_id,
        "cantidad_minima": promo.cantidad_minima, "valor_minimo_pedido": promo.valor_minimo_pedido,
        "activa": promo.activa, "estado": estado(promo, dia), "descripcion": describir(promo),
        "objetivo": _objetivo(db, promo.tienda_id, promo.producto_id, promo.categoria_id),
    }


def listar_promociones(db: Session, tienda_id: int, admin_id: int) -> list[dict]:
    _solo_admin(db, admin_id, tienda_id)
    dia = hoy()
    orden = {"VIGENTE": 0, "PROGRAMADA": 1, "VENCIDA": 2, "INACTIVA": 3}
    filas = [_fila(db, p, dia) for p in db.query(Promocion).filter(Promocion.tienda_id == tienda_id).all()]
    return sorted(filas, key=lambda f: (orden[f["estado"]], f["inicio"], f["id"]))


def _obtener(db: Session, tienda_id: int, promo_id: int) -> Promocion:
    promo = db.get(Promocion, promo_id)
    if not promo or promo.tienda_id != tienda_id:
        raise error(404, "PROMOCION_NO_ENCONTRADA", "La promoción no existe en esta tienda")
    return promo


def ver_promocion(db: Session, tienda_id: int, admin_id: int, promo_id: int) -> dict:
    _solo_admin(db, admin_id, tienda_id)
    return _fila(db, _obtener(db, tienda_id, promo_id), hoy())


CAMPOS_EDITABLES = ("valor", "inicio", "fin", "cantidad_minima", "valor_minimo_pedido")


def actualizar_promocion(db: Session, tienda_id: int, admin_id: int, promo_id: int, cambios: dict) -> dict:
    """AC-031: edita valor, vigencia o condiciones; se valida el resultado completo (AC-072)."""
    _solo_admin(db, admin_id, tienda_id)
    promo = _obtener(db, tienda_id, promo_id)
    if not promo.activa:
        raise error(409, "PROMOCION_INACTIVA", "La promoción está desactivada")
    nuevos = {c: cambios.get(c, getattr(promo, c)) for c in CAMPOS_EDITABLES}
    validar_datos(promo.tipo, nuevos["valor"], nuevos["inicio"], nuevos["fin"], nuevos["cantidad_minima"],
                  nuevos["valor_minimo_pedido"])
    for campo, valor in nuevos.items():
        setattr(promo, campo, valor)
    db.commit()
    return _fila(db, promo, hoy())


def desactivar_promocion(db: Session, tienda_id: int, admin_id: int, promo_id: int) -> dict:
    """AC-073: la confirmación con resumen la pide el bot antes de llamar aquí."""
    _solo_admin(db, admin_id, tienda_id)
    promo = _obtener(db, tienda_id, promo_id)
    if not promo.activa:
        raise error(409, "PROMOCION_INACTIVA", "La promoción ya está desactivada")
    promo.activa = False
    db.commit()
    return _fila(db, promo, hoy())

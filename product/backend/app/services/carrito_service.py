"""Carrito (RF-018): uno por usuario y tienda (D-12).

- No reserva existencias (D-08): solo valida contra lo disponible al agregar o aumentar.
- Se vacía tras 24 h sin actividad, evaluado al acceder (DD-05, BR-029, AC-077): no hay tareas
  programadas porque el servicio gratuito se duerme.
- "Actividad" = cualquier modificación (agregar, cambiar cantidad, quitar).
"""
from datetime import timedelta

from sqlalchemy.orm import Session

from app.models.catalogo import MODO_EXISTENCIAS, Producto
from app.models.pedido import Carrito, ItemCarrito, utc_ahora
from app.services.catalogo_service import error
from app.services.exploracion_service import foto_url, obtener_tienda
from app.services.inventario_service import esta_disponible, validar_agregable_al_carrito
from app.services.promociones_service import calcular_promocion

VIGENCIA_CARRITO = timedelta(hours=24)
MAX_CANTIDAD = 999


def obtener_carrito(db: Session, usuario_id: int, tienda_id: int, crear: bool = False) -> tuple[Carrito | None, bool]:
    """Devuelve (carrito, expirado). Si pasaron 24 h sin actividad, lo vacía primero."""
    obtener_tienda(db, tienda_id)
    carrito = db.query(Carrito).filter(Carrito.usuario_id == usuario_id, Carrito.tienda_id == tienda_id).first()
    expirado = False
    if carrito and utc_ahora() - carrito.actualizado_en > VIGENCIA_CARRITO:
        n = db.query(ItemCarrito).filter(ItemCarrito.carrito_id == carrito.id).delete()
        carrito.actualizado_en = utc_ahora()
        db.commit()
        expirado = n > 0
    if carrito is None and crear:
        carrito = Carrito(usuario_id=usuario_id, tienda_id=tienda_id, actualizado_en=utc_ahora())
        db.add(carrito)
        db.flush()
    return carrito, expirado


def items_de(db: Session, carrito: Carrito | None) -> list[ItemCarrito]:
    if carrito is None:
        return []
    return db.query(ItemCarrito).filter(ItemCarrito.carrito_id == carrito.id).order_by(ItemCarrito.id).all()


def producto_de_tienda(db: Session, tienda_id: int, producto_id: int) -> Producto:
    """Aislamiento por tienda (RNF-001): un producto de otra tienda no existe para este carrito."""
    p = db.get(Producto, producto_id)
    if not p or p.tienda_id != tienda_id or not p.activo:
        raise error(404, "PRODUCTO_NO_ENCONTRADO", "El producto no existe en esta tienda o ya no está disponible")
    return p


def _cantidad_valida(cantidad) -> int:
    if not isinstance(cantidad, int) or isinstance(cantidad, bool) or cantidad < 1 or cantidad > MAX_CANTIDAD:
        raise error(422, "CANTIDAD_INVALIDA", f"La cantidad debe ser un número entero entre 1 y {MAX_CANTIDAD}")
    return cantidad


def problema_item(p: Producto | None, cantidad: int) -> str | None:
    """Motivo por el que una línea no se puede pedir (o None si está bien)."""
    if p is None or not p.activo:
        return "Ya no está disponible"
    if not esta_disponible(p):
        return "Agotado"
    if p.modo_inventario == MODO_EXISTENCIAS and cantidad > (p.existencias or 0):
        return f"Solo quedan {p.existencias} {p.unidad}"
    return None


def representar(db: Session, carrito: Carrito | None, tienda_id: int, expirado: bool = False) -> dict:
    lineas, subtotal, descuento = [], 0, 0
    items = [(item, db.get(Producto, item.producto_id)) for item in items_de(db, carrito)]
    subtotal_pedido = sum(p.precio * item.cantidad for item, p in items)  # para "valor mínimo del pedido" (D-10a)
    for item, p in items:
        promo = calcular_promocion(db, p, item.cantidad, subtotal_pedido)
        linea_subtotal = p.precio * item.cantidad
        linea_descuento = promo.descuento_unitario * item.cantidad
        subtotal += linea_subtotal
        descuento += linea_descuento
        lineas.append({
            "producto_id": p.id, "nombre": p.nombre, "unidad": p.unidad, "foto_url": foto_url(p),
            "precio_unitario": p.precio, "precio_referencia": item.precio_referencia,
            "cantidad": item.cantidad, "subtotal": linea_subtotal, "descuento": linea_descuento,
            "promocion": promo.descripcion,
            "max_cantidad": (p.existencias or 0) if p.modo_inventario == MODO_EXISTENCIAS else None,
            "problema": problema_item(p, item.cantidad),
        })
    return {
        "tienda_id": tienda_id, "items": lineas, "cantidad_items": sum(l["cantidad"] for l in lineas),
        "subtotal": subtotal, "descuento": descuento, "total": subtotal - descuento,
        "expirado": expirado, "puede_continuar": bool(lineas) and not any(l["problema"] for l in lineas),
        "mensaje_expirado": "Tu carrito se vació porque pasaron 24 horas sin actividad." if expirado else None,
    }


def ver_carrito(db: Session, usuario_id: int, tienda_id: int) -> dict:
    carrito, expirado = obtener_carrito(db, usuario_id, tienda_id)
    return representar(db, carrito, tienda_id, expirado)


def _tocar(carrito: Carrito) -> None:
    carrito.actualizado_en = utc_ahora()


def agregar_producto(db: Session, usuario_id: int, tienda_id: int, producto_id: int, cantidad: int = 1) -> dict:
    """AC-039 / AC-040: agrega (o suma) si está disponible y no supera las existencias."""
    cantidad = _cantidad_valida(cantidad)
    carrito, expirado = obtener_carrito(db, usuario_id, tienda_id, crear=True)
    p = producto_de_tienda(db, tienda_id, producto_id)
    item = db.query(ItemCarrito).filter(ItemCarrito.carrito_id == carrito.id, ItemCarrito.producto_id == p.id).first()
    total = (item.cantidad if item else 0) + cantidad
    if total > MAX_CANTIDAD:
        raise error(422, "CANTIDAD_INVALIDA", f"La cantidad máxima por producto es {MAX_CANTIDAD}")
    validar_agregable_al_carrito(p, total)
    otros = sum(db.get(Producto, i.producto_id).precio * i.cantidad for i in items_de(db, carrito) if i.producto_id != p.id)
    precio_visto = max(p.precio - calcular_promocion(db, p, total, otros + p.precio * total).descuento_unitario, 0)
    if item:
        item.cantidad = total
    else:
        db.add(ItemCarrito(carrito_id=carrito.id, producto_id=p.id, cantidad=total, precio_referencia=precio_visto))
    _tocar(carrito)
    db.commit()
    return representar(db, carrito, tienda_id, expirado)


def cambiar_cantidad(db: Session, usuario_id: int, tienda_id: int, producto_id: int, cantidad: int) -> dict:
    """Fija la cantidad; 0 quita el producto. Solo se valida existencias al aumentar."""
    if isinstance(cantidad, int) and not isinstance(cantidad, bool) and cantidad == 0:
        return quitar_producto(db, usuario_id, tienda_id, producto_id)
    cantidad = _cantidad_valida(cantidad)
    carrito, expirado = obtener_carrito(db, usuario_id, tienda_id)
    item = None if carrito is None else db.query(ItemCarrito).filter(
        ItemCarrito.carrito_id == carrito.id, ItemCarrito.producto_id == producto_id).first()
    if item is None:
        raise error(404, "ITEM_NO_ENCONTRADO", "Ese producto no está en tu carrito")
    if cantidad > item.cantidad:
        validar_agregable_al_carrito(producto_de_tienda(db, tienda_id, producto_id), cantidad)
    item.cantidad = cantidad
    _tocar(carrito)
    db.commit()
    return representar(db, carrito, tienda_id, expirado)


def quitar_producto(db: Session, usuario_id: int, tienda_id: int, producto_id: int) -> dict:
    carrito, expirado = obtener_carrito(db, usuario_id, tienda_id)
    n = 0 if carrito is None else db.query(ItemCarrito).filter(
        ItemCarrito.carrito_id == carrito.id, ItemCarrito.producto_id == producto_id).delete()
    if not n:
        raise error(404, "ITEM_NO_ENCONTRADO", "Ese producto no está en tu carrito")
    _tocar(carrito)
    db.commit()
    return representar(db, carrito, tienda_id, expirado)


def vaciar(db: Session, carrito: Carrito) -> None:
    """Se usa al registrar el pedido (sin commit: va en la misma transacción)."""
    db.query(ItemCarrito).filter(ItemCarrito.carrito_id == carrito.id).delete()
    _tocar(carrito)

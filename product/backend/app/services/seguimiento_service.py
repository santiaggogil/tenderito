"""Seguimiento del pedido en la Mini App (HU-37, RF-037) y "Volver a pedir" (HU-39, RF-039).

Solo devuelve pedidos del cliente autenticado (initData): un pedido ajeno responde 404, igual que
uno inexistente, para no revelar que existe.

* AC-125: lista con el estado actual de cada pedido.
* AC-126: línea de tiempo con los estados recorridos (fecha y hora, de ``historial_estado``, DD-03) y
  los pendientes según la modalidad (recogida: ... Listo → Entregado; domicilio: ... Listo → Despachado →
  Entregado).
* AC-127: Rechazado o Cancelado cierran la línea de tiempo con su motivo (sin pendientes).
* AC-128: se calcula en cada consulta, así que refrescar muestra el estado actual.
* AC-129 / AC-130: "Volver a pedir" (solo Entregado) agrega al carrito de esa tienda los productos que
  siguen activos y disponibles, con el precio vigente; informa los que se omitieron y por qué.
"""
from sqlalchemy.orm import Session

from app.models.catalogo import MODO_EXISTENCIAS, Producto
from app.models.pedido import (
    CANCELADO, CONFIRMADO, DESPACHADO, DOMICILIO, EN_PREPARACION, ENTREGADO, LISTO, RECHAZADO, RECOGIDA,
    REGISTRADO, HistorialEstado, ItemPedido, Pedido,
)
from app.models.tienda import Tienda
from app.services import carrito_service
from app.services.catalogo_service import error
from app.services.inventario_service import esta_disponible
from app.services.pedido_service import (
    CLIENTE, NOMBRE_ESTADO, NOMBRE_MODALIDAD, NOMBRE_PAGO, _cliente_de, cambiar_estado, fecha_local,
    transiciones_disponibles,
)

RUTA = {
    RECOGIDA: (REGISTRADO, CONFIRMADO, EN_PREPARACION, LISTO, ENTREGADO),
    DOMICILIO: (REGISTRADO, CONFIRMADO, EN_PREPARACION, LISTO, DESPACHADO, ENTREGADO),
}
FALLIDOS = (RECHAZADO, CANCELADO)
LIMITE_LISTA = 30


def descripcion(estado: str, modalidad: str) -> str:
    """Texto corto y cercano para cada paso de la línea de tiempo."""
    return {
        REGISTRADO: "Recibimos tu pedido",
        CONFIRMADO: "La tienda lo confirmó",
        EN_PREPARACION: "Están alistando tus productos",
        LISTO: "Listo para recoger en la tienda" if modalidad == RECOGIDA else "Listo para salir hacia tu dirección",
        DESPACHADO: "Va en camino",
        ENTREGADO: "¡Entregado! Gracias por tu compra",
        RECHAZADO: "La tienda no pudo aceptarlo",
        CANCELADO: "El pedido se canceló",
    }[estado]


def linea_tiempo(db: Session, pedido: Pedido) -> list[dict]:
    historial = (db.query(HistorialEstado).filter(HistorialEstado.pedido_id == pedido.id)
                 .order_by(HistorialEstado.fecha, HistorialEstado.id).all())
    pasos = [{
        "estado": h.estado_nuevo, "nombre": NOMBRE_ESTADO[h.estado_nuevo],
        "descripcion": descripcion(h.estado_nuevo, pedido.modalidad),
        "fecha": fecha_local(h.fecha), "motivo": h.motivo,
        "situacion": "fallido" if h.estado_nuevo in FALLIDOS else "hecho",
    } for h in historial]
    if pasos and pasos[-1]["situacion"] == "hecho" and pedido.estado != ENTREGADO:
        pasos[-1]["situacion"] = "actual"
    if pedido.estado in FALLIDOS:
        if pedido.motivo and not pasos[-1]["motivo"]:
            pasos[-1]["motivo"] = pedido.motivo
        return pasos
    ruta = RUTA[pedido.modalidad]
    siguientes = ruta[ruta.index(pedido.estado) + 1:] if pedido.estado in ruta else ()
    pasos += [{"estado": e, "nombre": NOMBRE_ESTADO[e], "descripcion": descripcion(e, pedido.modalidad),
               "fecha": None, "motivo": None, "situacion": "pendiente"} for e in siguientes]
    return pasos


def _pedido_del_cliente(db: Session, telegram_id, pedido_id: int) -> Pedido:
    cliente = _cliente_de(db, telegram_id)
    pedido = db.get(Pedido, pedido_id)
    if cliente is None or pedido is None or pedido.cliente_id != cliente.id:
        raise error(404, "PEDIDO_NO_ENCONTRADO", "No encontramos ese pedido entre los tuyos.")
    return pedido


def _items(db: Session, pedido: Pedido) -> list[ItemPedido]:
    return db.query(ItemPedido).filter(ItemPedido.pedido_id == pedido.id).order_by(ItemPedido.id).all()


def mis_pedidos(db: Session, telegram_id) -> list[dict]:
    """AC-125: pedidos del cliente en todas las tiendas, los más recientes primero."""
    cliente = _cliente_de(db, telegram_id)
    if cliente is None:
        return []
    pedidos = (db.query(Pedido).filter(Pedido.cliente_id == cliente.id)
               .order_by(Pedido.creado_en.desc(), Pedido.id.desc()).limit(LIMITE_LISTA).all())
    return [{
        "id": p.id, "tienda_id": p.tienda_id, "tienda": db.get(Tienda, p.tienda_id).nombre,
        "estado": p.estado, "estado_nombre": NOMBRE_ESTADO[p.estado],
        "descripcion": descripcion(p.estado, p.modalidad), "modalidad": p.modalidad,
        "total": p.total, "creado_en": fecha_local(p.creado_en),
        "cantidad_items": sum(i.cantidad for i in _items(db, p)),
    } for p in pedidos]


def detalle(db: Session, telegram_id, pedido_id: int) -> dict:
    """AC-126 / AC-127: detalle con línea de tiempo; sin datos internos (comprobante, responsables)."""
    pedido = _pedido_del_cliente(db, telegram_id, pedido_id)
    return {
        "id": pedido.id, "tienda_id": pedido.tienda_id, "tienda": db.get(Tienda, pedido.tienda_id).nombre,
        "estado": pedido.estado, "estado_nombre": NOMBRE_ESTADO[pedido.estado],
        "modalidad": pedido.modalidad, "modalidad_nombre": NOMBRE_MODALIDAD[pedido.modalidad],
        "medio_pago": NOMBRE_PAGO[pedido.medio_pago], "direccion": pedido.direccion_entrega,
        "subtotal": pedido.subtotal, "descuento": pedido.descuento, "costo_domicilio": pedido.costo_domicilio,
        "total": pedido.total, "creado_en": fecha_local(pedido.creado_en), "motivo": pedido.motivo,
        "items": [{"producto_id": i.producto_id, "nombre": i.nombre, "unidad": i.unidad, "cantidad": i.cantidad,
                   "precio_unitario": i.precio_unitario, "subtotal": i.precio_unitario * i.cantidad}
                  for i in _items(db, pedido)],
        "linea_tiempo": linea_tiempo(db, pedido),
        "puede_cancelar": CANCELADO in transiciones_disponibles(pedido, CLIENTE),
        "puede_volver_a_pedir": pedido.estado == ENTREGADO,
    }


def cancelar(db: Session, telegram_id, usuario_id: int, pedido_id: int) -> dict:
    """AC-085 desde la Mini App: el mismo ``cambiar_estado`` que usa /mis_pedidos en el bot."""
    _pedido_del_cliente(db, telegram_id, pedido_id)
    return cambiar_estado(db, pedido_id, CANCELADO, CLIENTE, usuario_id)


def volver_a_pedir(db: Session, telegram_id, usuario_id: int, pedido_id: int) -> dict:
    """AC-129 / AC-130."""
    pedido = _pedido_del_cliente(db, telegram_id, pedido_id)
    if pedido.estado != ENTREGADO:
        raise error(409, "PEDIDO_NO_ENTREGADO", "Puedes volver a pedir cuando el pedido esté Entregado.")
    agregados, omitidos = [], []
    for item in _items(db, pedido):
        p = db.get(Producto, item.producto_id)
        if p is None or p.tienda_id != pedido.tienda_id or not p.activo:
            omitidos.append({"nombre": item.nombre, "motivo": "Ya no está en el catálogo"})
            continue
        if not esta_disponible(p):
            omitidos.append({"nombre": p.nombre, "motivo": "Agotado"})
            continue
        cantidad = item.cantidad
        if p.modo_inventario == MODO_EXISTENCIAS:
            carrito, _ = carrito_service.obtener_carrito(db, usuario_id, pedido.tienda_id)
            en_carrito = sum(i.cantidad for i in carrito_service.items_de(db, carrito) if i.producto_id == p.id)
            cantidad = min(cantidad, (p.existencias or 0) - en_carrito)
            if cantidad <= 0:
                omitidos.append({"nombre": p.nombre, "motivo": "Agotado"})
                continue
        try:
            carrito_service.agregar_producto(db, usuario_id, pedido.tienda_id, p.id, cantidad)
        except Exception as e:  # noqa: BLE001  (p. ej. supera la cantidad máxima por producto)
            db.rollback()
            detalle_error = getattr(e, "detail", None)
            omitidos.append({"nombre": p.nombre, "motivo": detalle_error["message"] if isinstance(detalle_error, dict)
                             else "No se pudo agregar"})
            continue
        agregados.append({"producto_id": p.id, "nombre": p.nombre, "cantidad": cantidad, "pedida": item.cantidad,
                          "precio_unitario": p.precio})
    carrito = carrito_service.ver_carrito(db, usuario_id, pedido.tienda_id)
    if not agregados:
        mensaje = "Ninguno de los productos de ese pedido está disponible ahora."
    elif omitidos:
        mensaje = f"Agregamos {len(agregados)} producto(s) a tu carrito; {len(omitidos)} no están disponibles."
    else:
        mensaje = "¡Listo! Agregamos todos los productos a tu carrito con los precios de hoy."
    return {"tienda_id": pedido.tienda_id, "agregados": agregados, "omitidos": omitidos, "mensaje": mensaje,
            "carrito": carrito}


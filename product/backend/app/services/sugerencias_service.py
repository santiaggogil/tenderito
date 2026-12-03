"""Asistente del carrito (HU-46, RF-046; docs/SPEC-v1.3-asistente-carrito.md).

Híbrido: los candidatos salen siempre de datos reales de la tienda (comprados juntos, ofertas vigentes,
habituales del cliente) y la IA solo redacta el mensaje de hasta 3 de ellos. Sin IA, con error o
timeout, se usan plantillas (AC-146, BR-035).

* AC-144: solo productos activos, disponibles, de la tienda y fuera del carrito.
* AC-145: máximo 3, con motivo, mensaje, precio y precio anterior si hay promoción.
* AC-147: carrito vacío o sin candidatos → lista vacía.
* AC-148: "comprados juntos" usa conteos agregados de pedidos de ESA tienda; la respuesta no trae datos
  de otros clientes. "Habituales" usa solo los pedidos del cliente autenticado.
* RNF-007: como mucho una consulta de IA por usuario en la ventana de ``ia_service.permitir``; si se pide
  antes, responde con plantilla sin llamar a la IA.
"""
import logging
from collections import Counter, defaultdict

from sqlalchemy.orm import Session

from app.models.catalogo import Producto
from app.models.pedido import (
    CONFIRMADO, DESPACHADO, EN_PREPARACION, ENTREGADO, LISTO, CANCELADO, RECHAZADO, ItemPedido, Pedido,
)
from app.services import carrito_service, ia_service
from app.services.cliente_service import obtener_cliente
from app.services.exploracion_service import foto_url, obtener_tienda
from app.services.inventario_service import esta_disponible
from app.services.promociones_service import calcular_promocion

COMPRADO_JUNTO, OFERTA, HABITUAL = "comprado_junto", "oferta", "habitual"
ESTADOS_CONFIRMADOS = (CONFIRMADO, EN_PREPARACION, LISTO, DESPACHADO, ENTREGADO)
MAX_CANDIDATOS = 8
MAX_SUGERENCIAS = 3

logger = logging.getLogger(__name__)


def _valido(p: Producto | None, tienda_id: int, en_carrito: set[int]) -> bool:
    """AC-144."""
    return p is not None and p.tienda_id == tienda_id and p.activo and esta_disponible(p) and p.id not in en_carrito


def comprados_juntos(db: Session, tienda_id: int, en_carrito: set[int]) -> list[tuple[int, int]]:
    """(producto_id, id del producto del carrito con el que más se compra), por frecuencia (AC-148: solo conteos)."""
    pedidos_con_carrito = (
        db.query(ItemPedido.pedido_id).join(Pedido, Pedido.id == ItemPedido.pedido_id)
        .filter(Pedido.tienda_id == tienda_id, Pedido.estado.in_(ESTADOS_CONFIRMADOS),
                ItemPedido.producto_id.in_(en_carrito))
        .distinct().subquery()
    )
    filas = (db.query(ItemPedido.pedido_id, ItemPedido.producto_id)
             .filter(ItemPedido.pedido_id.in_(db.query(pedidos_con_carrito.c.pedido_id))).all())
    por_pedido: dict[int, set[int]] = defaultdict(set)
    for pedido_id, producto_id in filas:
        por_pedido[pedido_id].add(producto_id)
    frecuencia: Counter = Counter()
    pareja: dict[int, Counter] = defaultdict(Counter)
    for productos in por_pedido.values():
        del_carrito = productos & en_carrito
        for otro in productos - en_carrito:
            frecuencia[otro] += 1
            for c in del_carrito:
                pareja[otro][c] += 1
    return [(pid, pareja[pid].most_common(1)[0][0]) for pid, _ in
            sorted(frecuencia.items(), key=lambda kv: (-kv[1], kv[0]))]


def ofertas(db: Session, tienda_id: int, categorias_carrito: set[int]) -> list[Producto]:
    """Productos con promoción vigente que mejora el precio; primero los de categorías del carrito."""
    productos = db.query(Producto).filter(Producto.tienda_id == tienda_id, Producto.activo == True).all()  # noqa: E712
    con_promo = []
    for p in productos:
        descuento = calcular_promocion(db, p, 1).descuento_unitario
        if descuento > 0:
            con_promo.append((p.categoria_id not in categorias_carrito, -descuento, p.id, p))
    return [p for *_, p in sorted(con_promo, key=lambda x: x[:3])]


def habituales(db: Session, tienda_id: int, usuario_id: int) -> list[int]:
    """Productos de los pedidos anteriores del cliente autenticado en la tienda, por frecuencia."""
    cliente = obtener_cliente(db, usuario_id)
    if cliente is None:
        return []
    filas = (db.query(ItemPedido.producto_id).join(Pedido, Pedido.id == ItemPedido.pedido_id)
             .filter(Pedido.tienda_id == tienda_id, Pedido.cliente_id == cliente.id,
                     Pedido.estado.notin_((CANCELADO, RECHAZADO))).all())
    conteo = Counter(pid for (pid,) in filas)
    return [pid for pid, _ in sorted(conteo.items(), key=lambda kv: (-kv[1], kv[0]))]


def _ficha(db: Session, p: Producto, motivo: str, motivo_texto: str) -> dict:
    promo = calcular_promocion(db, p, 1)
    precio = max(p.precio - promo.descuento_unitario, 0)
    return {"producto_id": p.id, "nombre": p.nombre, "foto": foto_url(p), "precio": precio,
            "precio_anterior": p.precio if precio < p.precio else None,
            "motivo": motivo, "motivo_texto": motivo_texto, "categoria_id": p.categoria_id}


def candidatos(db: Session, tienda_id: int, usuario_id: int) -> tuple[list[dict], list[str]]:
    """Hasta 8 candidatos (sin duplicados; gana el primer motivo) y los nombres del carrito."""
    carrito, _ = carrito_service.obtener_carrito(db, usuario_id, tienda_id)
    items = carrito_service.items_de(db, carrito)
    if not items:
        return [], []
    productos_carrito = {i.producto_id: db.get(Producto, i.producto_id) for i in items}
    en_carrito = set(productos_carrito)
    nombres_carrito = [p.nombre for p in productos_carrito.values() if p]
    categorias = {p.categoria_id for p in productos_carrito.values() if p}

    elegidos: dict[int, dict] = {}

    def sumar(p: Producto | None, motivo: str, texto: str) -> None:
        if len(elegidos) < MAX_CANDIDATOS and _valido(p, tienda_id, en_carrito) and p.id not in elegidos:
            elegidos[p.id] = _ficha(db, p, motivo, texto)

    for pid, con in comprados_juntos(db, tienda_id, en_carrito):
        sumar(db.get(Producto, pid), COMPRADO_JUNTO, f"Comprado junto con {productos_carrito[con].nombre}")
    for p in ofertas(db, tienda_id, categorias):
        sumar(p, OFERTA, "En oferta")
    for pid in habituales(db, tienda_id, usuario_id):
        sumar(db.get(Producto, pid), HABITUAL, "Sueles llevarlo")
    return list(elegidos.values()), nombres_carrito


def plantilla(c: dict) -> str:
    """AC-146: texto cuando no hay IA."""
    if c["motivo"] == COMPRADO_JUNTO:
        return "Suele llevarse con " + c["motivo_texto"].removeprefix("Comprado junto con ")
    return "Hoy en oferta" if c["motivo"] == OFERTA else "Sueles llevarlo"


def _respuesta(c: dict, mensaje: str, fuente: str) -> dict:
    return {k: c[k] for k in ("producto_id", "nombre", "foto", "precio", "precio_anterior", "motivo", "motivo_texto")} | {
        "mensaje": mensaje, "fuente": fuente}


async def sugerencias(db: Session, tienda_id: int, usuario_id: int, telegram_id) -> dict:
    obtener_tienda(db, tienda_id)
    lista, carrito = candidatos(db, tienda_id, usuario_id)
    if not lista:  # AC-147
        return {"sugerencias": []}
    if ia_service.disponible() and ia_service.permitir(f"carrito:{telegram_id}"):  # RNF-007
        try:
            redactadas = await ia_service.redactar_sugerencias_carrito(carrito, lista)
        except ia_service.IAError as e:  # AC-146: la tarjeta sigue con plantillas
            logger.info("Sugerencias del carrito con plantilla (IA: %s)", e.code)
        else:
            por_id = {c["producto_id"]: c for c in lista}
            if redactadas:
                return {"sugerencias": [_respuesta(por_id[r["producto_id"]], r["mensaje"], "ia") for r in redactadas]}
    return {"sugerencias": [_respuesta(c, plantilla(c), "plantilla") for c in lista[:MAX_SUGERENCIAS]]}

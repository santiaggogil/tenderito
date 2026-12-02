"""Exploración del cliente (RF-014 a RF-017): tiendas, categorías, búsqueda y detalle.

El catálogo es público para cualquier usuario de Telegram (BR-014): no exige rol en la tienda.
Solo se muestran productos activos; los agotados se muestran marcados y no son agregables (D-07).
"""
import hashlib
import unicodedata

from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.catalogo import MODO_EXISTENCIAS, Producto
from app.models.tienda import Categoria, Horario, Tienda, ZonaEnvio
from app.services.catalogo_service import error, limpiar, listar_categorias, obtener_categoria
from app.services import ia_service
from app.services.checklist_service import visible_para_clientes
from app.services.horario_service import DIAS, estado_atencion
from app.services.inventario_service import catalogo_tienda, esta_disponible
from app.services.promociones_service import calcular_promocion, textos_vigentes

MAX_TIENDAS = 30


def clave_busqueda(texto: str) -> str:
    """Minúsculas, sin tildes y sin espacios repetidos: 'Lácteos ' == 'lacteos'."""
    sin_tildes = "".join(c for c in unicodedata.normalize("NFKD", texto or "") if not unicodedata.combining(c))
    return " ".join(sin_tildes.split()).casefold()


def termino_valido(q: str | None) -> str:
    """CL-07: un término vacío o solo con símbolos se rechaza con un mensaje claro."""
    termino = limpiar(q or "")
    if not any(c.isalnum() for c in termino):
        raise error(422, "BUSQUEDA_INVALIDA", "Escribe al menos una letra o número para buscar")
    return termino


def obtener_tienda(db: Session, tienda_id: int) -> Tienda:
    tienda = db.get(Tienda, tienda_id)
    if not tienda:
        raise error(404, "TIENDA_NO_ENCONTRADA", "La tienda no existe")
    return tienda


# ------------------------------------------------------------------ RF-014

def _estado(atencion) -> dict:
    """Estado de atención para la Mini App (AC-119: cierre temporal con motivo y reapertura)."""
    return {"abierta": atencion.abierta, "mensaje_horario": atencion.mensaje,
            "cerrada_temporalmente": atencion.cerrada_temporalmente, "motivo_cierre": atencion.motivo_cierre,
            "reapertura": atencion.reapertura}


def buscar_tiendas(db: Session, q: str | None) -> list[dict]:
    """AC-033 / AC-074: coincidencias por nombre (sin distinguir mayúsculas ni tildes).
    AC-114: solo tiendas con horario y al menos un producto activo."""
    clave = clave_busqueda(termino_valido(q))
    tiendas = [t for t in db.query(Tienda).order_by(Tienda.nombre).all()
               if clave in clave_busqueda(t.nombre) and visible_para_clientes(db, t.id)]
    resultado = []
    for t in tiendas[:MAX_TIENDAS]:
        resultado.append({
            "id": t.id, "nombre": t.nombre, "direccion": t.direccion, "categoria": t.categoria,
            **_estado(atencion := estado_atencion(db, t.id)), "proximo_horario": atencion.proximo_horario,  # AC-123
        })
    return resultado


def info_tienda(db: Session, tienda_id: int) -> dict:
    t = obtener_tienda(db, tienda_id)
    atencion = estado_atencion(db, t.id)
    zonas = db.query(ZonaEnvio).filter(ZonaEnvio.tienda_id == t.id).order_by(ZonaEnvio.nombre).all()
    horarios = db.query(Horario).filter(Horario.tienda_id == t.id).order_by(Horario.dia_semana, Horario.apertura).all()
    return {
        "id": t.id, "nombre": t.nombre, "direccion": t.direccion, "telefono": t.telefono, "categoria": t.categoria,
        "recogida": bool(t.recogida_tienda), "domicilio": bool(t.domicilio),
        "pedido_minimo": int(round(t.pedido_minimo or 0)),
        "zonas": [{"id": z.id, "nombre": z.nombre, "tarifa": int(round(z.tarifa))} for z in zonas],
        **_estado(atencion), "proximo_horario": atencion.proximo_horario,
        "publicada": visible_para_clientes(db, t.id),  # AC-117: el enlace de una tienda no publicada avisa
        "asistente": ia_service.disponible(),  # HU-44: sin clave de IA la Mini App oculta el asistente (BR-035)
        "horarios": [f"{DIAS[h.dia_semana].capitalize()} {h.apertura:%H:%M}-{h.cierre:%H:%M}" for h in horarios],
    }


# ------------------------------------------------------------------ RF-015 / RF-016 / RF-017

def categorias_tienda(db: Session, tienda_id: int) -> list[dict]:
    obtener_tienda(db, tienda_id)
    activos = {cid for (cid,) in db.query(Producto.categoria_id).filter(
        Producto.tienda_id == tienda_id, Producto.activo == True).distinct()}  # noqa: E712
    return [{"id": c.id, "nombre": c.nombre, "orden": c.orden, "tiene_productos": c.id in activos}
            for c in listar_categorias(db, tienda_id)]


def foto_url(producto: Producto) -> str:
    version = hashlib.sha1(producto.foto_file_id.encode()).hexdigest()[:8]
    return f"{settings.API_V1_STR}/productos/{producto.id}/foto?v={version}"


def producto_cliente(db: Session, p: Producto) -> dict:
    promo = calcular_promocion(db, p, 1)
    disponible = esta_disponible(p)
    max_cantidad = (p.existencias or 0) if p.modo_inventario == MODO_EXISTENCIAS else None
    return {
        "id": p.id, "tienda_id": p.tienda_id, "categoria_id": p.categoria_id, "nombre": p.nombre,
        "descripcion": p.descripcion, "unidad": p.unidad, "precio": p.precio,
        "precio_final": max(p.precio - promo.descuento_unitario, 0), "promocion": promo.descripcion,
        "promociones": textos_vigentes(db, p),  # incluye las que tienen condiciones (cantidad o valor mínimo)
        "modo_inventario": p.modo_inventario, "existencias": p.existencias if p.modo_inventario == MODO_EXISTENCIAS else None,
        "disponible": disponible, "agregable": disponible, "max_cantidad": max_cantidad,
        "foto_url": foto_url(p),
    }


def productos_cliente(db: Session, tienda_id: int, categoria_id: int | None = None, q: str | None = None) -> list[dict]:
    """AC-035 (solo la categoría elegida) y AC-036 (búsqueda por nombre)."""
    obtener_tienda(db, tienda_id)
    if categoria_id is not None:
        obtener_categoria(db, tienda_id, categoria_id)
    productos = catalogo_tienda(db, tienda_id, categoria_id)
    if q is not None:
        clave = clave_busqueda(termino_valido(q))
        productos = [p for p in productos if clave in clave_busqueda(p.nombre)]
    return [producto_cliente(db, p) for p in productos]


def obtener_producto_activo(db: Session, producto_id: int) -> Producto:
    p = db.get(Producto, producto_id)
    if not p or not p.activo:
        raise error(404, "PRODUCTO_NO_ENCONTRADO", "El producto no existe o ya no está disponible")
    return p


def detalle_producto(db: Session, producto_id: int) -> dict:
    """AC-038 / AC-076: foto, descripción, precio, promoción y disponibilidad."""
    p = obtener_producto_activo(db, producto_id)
    datos = producto_cliente(db, p)
    cat = db.get(Categoria, p.categoria_id)
    datos["categoria"] = cat.nombre if cat else None
    datos["mensaje_disponibilidad"] = (
        None if datos["disponible"] else "Producto agotado: no se puede agregar al carrito por ahora"
    )
    return datos


# ------------------------------------------------------------------ HU-44 asistente de compra

SIN_COINCIDENCIAS = "No encontré productos para eso en esta tienda. Prueba con otras palabras o mira el catálogo."


async def asistente_compra(db: Session, tienda_id: int, telegram_id, consulta: str) -> dict:
    """AC-141 a AC-143: sugerencias solo de productos activos y disponibles de la tienda (BR-034).

    A la IA solo se le envían id, nombre, categoría y unidad. Los ids que devuelva y no estén en esa
    lista se descartan en ``ia_service``. Errores de IA → 503 con mensaje claro; el catálogo sigue (BR-035).
    """
    obtener_tienda(db, tienda_id)
    if not ia_service.disponible():
        raise error(503, "IA_NO_DISPONIBLE", "El asistente no está disponible ahora. Busca en el catálogo como siempre.")
    if not ia_service.permitir(f"asistente:{telegram_id}"):  # RNF-007
        raise error(429, "ESPERA_UN_MOMENTO", "Espera unos segundos antes de preguntarle de nuevo al asistente.")
    categorias = {c.id: c.nombre for c in db.query(Categoria).filter(Categoria.tienda_id == tienda_id)}
    disponibles = [p for p in productos_cliente(db, tienda_id) if p["disponible"]]
    if not disponibles:
        return {"explicacion": "Esta tienda aún no tiene productos disponibles.", "productos": [], "sin_coincidencias": True}
    lista = [{"id": p["id"], "nombre": p["nombre"], "categoria": categorias.get(p["categoria_id"]), "unidad": p["unidad"]}
             for p in disponibles]
    try:
        r = await ia_service.sugerir_productos(consulta, lista)
    except ia_service.IAError as e:
        raise error(503, e.code, f"{e.message} Busca en el catálogo como siempre.") from None
    por_id = {p["id"]: p for p in disponibles}
    productos = [por_id[i] for i in r["ids"]]
    if not productos:
        return {"explicacion": SIN_COINCIDENCIAS, "productos": [], "sin_coincidencias": True}
    return {"explicacion": r["explicacion"] or "Esto te puede servir:", "productos": productos, "sin_coincidencias": False}

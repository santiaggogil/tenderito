"""Historial (RF-030) y reportes de gestión (RF-031) para el Administrador (D-25, D-26, OPEN-Q-001).

- Periodos: hoy, últimos 7 días, este mes o un rango de fechas (días de Colombia, ambos incluidos).
- Los pedidos se ubican en el periodo por su fecha de registro.
- Ventas registradas = suma del total de los pedidos Entregados (AC-098).
- Productos más solicitados: unidades pedidas, excluyendo pedidos Rechazados o Cancelados.
- Inventario: foto actual de productos activos agotados o con existencias bajas.
- Solo el Administrador de la tienda (``verificar_acceso(..., "reportes")``).
"""
import re
from collections import Counter
from datetime import date, datetime, time, timedelta

from sqlalchemy import func
from sqlalchemy.orm import Session

from app.models.catalogo import MODO_EXISTENCIAS, Producto
from app.models.pedido import CANCELADO, ENTREGADO, ESTADOS_PEDIDO, RECHAZADO, Cliente, ItemPedido, Pedido
from app.services import horario_service
from app.services.auth_service import verificar_acceso
from app.services.catalogo_service import error
from app.services.pedido_service import NOMBRE_ESTADO, detalle, fecha_local, pesos

HOY, SEMANA, MES, RANGO = "HOY", "SEMANA", "MES", "RANGO"
OFFSET_COLOMBIA = timedelta(hours=5)  # UTC = hora de Colombia + 5 h
MAX_LISTA = 30
MAX_DIAS_RANGO = 366


def _solo_admin(db: Session, usuario_id: int, tienda_id: int) -> None:
    verificar_acceso(db, usuario_id, tienda_id, "reportes")


# ------------------------------------------------------------------ periodos

def periodo(tipo: str, desde: date | None = None, hasta: date | None = None) -> tuple[date, date, str]:
    hoy = horario_service.ahora_local().date()
    if tipo == HOY:
        return hoy, hoy, "hoy"
    if tipo == SEMANA:
        return hoy - timedelta(days=6), hoy, "últimos 7 días"
    if tipo == MES:
        return hoy.replace(day=1), hoy, "este mes"
    if tipo == RANGO and desde and hasta:
        if hasta < desde:
            raise error(422, "RANGO_INVALIDO", "La fecha final no puede ser anterior a la inicial")
        if (hasta - desde).days >= MAX_DIAS_RANGO:
            raise error(422, "RANGO_INVALIDO", "El rango puede ser de máximo un año")
        return desde, hasta, f"del {desde:%d/%m/%Y} al {hasta:%d/%m/%Y}"
    raise error(422, "PERIODO_INVALIDO", "Elige hoy, semana, mes o un rango de fechas")


_FECHA = r"(\d{1,2})/(\d{1,2})/(\d{4})"


def parse_rango(texto: str) -> tuple[date, date]:
    """'01/11/2026 - 30/11/2026' o una sola fecha '05/11/2026'."""
    fechas = re.findall(_FECHA, texto or "")
    if len(fechas) not in (1, 2):
        raise error(422, "RANGO_INVALIDO", "Escribe el rango así: 01/11/2026 - 30/11/2026")
    try:
        dias = [date(int(a), int(m), int(d)) for d, m, a in fechas]
    except ValueError:
        raise error(422, "RANGO_INVALIDO", "Alguna de las fechas no existe") from None
    return dias[0], dias[-1]


def _limites_utc(desde: date, hasta: date) -> tuple[datetime, datetime]:
    return (datetime.combine(desde, time.min) + OFFSET_COLOMBIA,
            datetime.combine(hasta + timedelta(days=1), time.min) + OFFSET_COLOMBIA)


def _pedidos(db: Session, tienda_id: int, desde: date, hasta: date, estado: str | None = None):
    inicio, fin = _limites_utc(desde, hasta)
    q = db.query(Pedido).filter(Pedido.tienda_id == tienda_id, Pedido.creado_en >= inicio, Pedido.creado_en < fin)
    if estado:
        q = q.filter(Pedido.estado == estado)
    return q


# ------------------------------------------------------------------ historial (RF-030)

def historial(db: Session, tienda_id: int, admin_id: int, desde: date, hasta: date, estado: str | None = None) -> dict:
    """AC-062 / AC-097: pedidos del periodo y estado (más recientes primero)."""
    _solo_admin(db, admin_id, tienda_id)
    if estado is not None and estado not in ESTADOS_PEDIDO:
        raise error(422, "ESTADO_INVALIDO", "Estado no válido")
    q = _pedidos(db, tienda_id, desde, hasta, estado)
    total = q.count()
    pedidos = q.order_by(Pedido.creado_en.desc(), Pedido.id.desc()).limit(MAX_LISTA).all()
    filas = [{"id": p.id, "fecha": fecha_local(p.creado_en), "estado": p.estado, "estado_nombre": NOMBRE_ESTADO[p.estado],
              "cliente": db.get(Cliente, p.cliente_id).nombre, "total": p.total} for p in pedidos]
    return {"total": total, "pedidos": filas, "mostrados": len(filas)}


def trazabilidad(db: Session, tienda_id: int, admin_id: int, pedido_id: int) -> dict:
    """AC-063: cambios de estado con fecha, hora, responsable y motivo."""
    _solo_admin(db, admin_id, tienda_id)
    pedido = db.get(Pedido, pedido_id)
    if pedido is None or pedido.tienda_id != tienda_id:
        raise error(404, "PEDIDO_NO_ENCONTRADO", "El pedido no existe en esta tienda")
    return detalle(db, pedido)


# ------------------------------------------------------------------ reportes (RF-031)

def inventario_critico(db: Session, tienda_id: int) -> dict:
    productos = db.query(Producto).filter(Producto.tienda_id == tienda_id, Producto.activo == True).order_by(Producto.nombre).all()  # noqa: E712
    agotados, bajos = [], []
    for p in productos:
        if p.modo_inventario == MODO_EXISTENCIAS:
            if (p.existencias or 0) == 0:
                agotados.append(f"{p.nombre} ({p.unidad})")
            elif p.umbral_bajo and p.existencias <= p.umbral_bajo:
                bajos.append(f"{p.nombre} ({p.unidad}): {p.existencias} (umbral {p.umbral_bajo})")
        elif not p.disponible:
            agotados.append(f"{p.nombre} ({p.unidad})")
    return {"agotados": agotados, "bajos": bajos}


def reporte(db: Session, tienda_id: int, admin_id: int, desde: date, hasta: date, top: int = 5) -> dict | None:
    """AC-064 / AC-098. Devuelve None si el periodo no tiene pedidos (AC-099)."""
    _solo_admin(db, admin_id, tienda_id)
    pedidos = _pedidos(db, tienda_id, desde, hasta).all()
    if not pedidos:
        return None
    por_estado = Counter(p.estado for p in pedidos)
    entregados = [p for p in pedidos if p.estado == ENTREGADO]
    return {
        "total_pedidos": len(pedidos),
        "por_estado": {e: por_estado.get(e, 0) for e in ESTADOS_PEDIDO if por_estado.get(e)},
        "ventas": sum(p.total for p in entregados), "entregados": len(entregados),
        "mas_pedidos": mas_pedidos(db, pedidos, top),
        "por_dia": ventas_por_dia(pedidos, desde, hasta),  # HU-42: gráfica del reporte
        **inventario_critico(db, tienda_id),
    }


def mas_pedidos(db: Session, pedidos: list[Pedido], top: int = 5) -> list[dict]:
    """Unidades pedidas por producto, sin pedidos Rechazados ni Cancelados."""
    validos = [p.id for p in pedidos if p.estado not in (CANCELADO, RECHAZADO)]
    if not validos:
        return []
    filas = (db.query(ItemPedido.nombre, ItemPedido.unidad, func.sum(ItemPedido.cantidad).label("unidades"))
             .filter(ItemPedido.pedido_id.in_(validos))
             .group_by(ItemPedido.nombre, ItemPedido.unidad)
             .order_by(func.sum(ItemPedido.cantidad).desc(), ItemPedido.nombre).limit(top).all())
    return [{"producto": f"{n} ({u})", "unidades": int(c)} for n, u, c in filas]


def dia_local(p: Pedido) -> date:
    return (p.creado_en - OFFSET_COLOMBIA).date()


def ventas_por_dia(pedidos: list[Pedido], desde: date, hasta: date) -> list[dict]:
    """HU-42: por cada día del periodo, ventas (Entregados) y pedidos registrados; días sin pedidos en cero."""
    ventas, cantidad = Counter(), Counter()
    for p in pedidos:
        cantidad[dia_local(p)] += 1
        if p.estado == ENTREGADO:
            ventas[dia_local(p)] += p.total
    dias = [desde + timedelta(days=i) for i in range((hasta - desde).days + 1)]
    return [{"fecha": d.isoformat(), "ventas": ventas[d], "pedidos": cantidad[d]} for d in dias]


def ventas_semana(db: Session, tienda_id: int, admin_id: int, top: int = 5) -> dict:
    """AC-136: últimos 7 días (hoy incluido) para la gráfica del panel. AC-137: ``hay_datos`` False si no hubo pedidos."""
    _solo_admin(db, admin_id, tienda_id)
    desde, hasta, etiqueta = periodo(SEMANA)
    pedidos = _pedidos(db, tienda_id, desde, hasta).all()
    return {"etiqueta": etiqueta, "hay_datos": bool(pedidos), "por_dia": ventas_por_dia(pedidos, desde, hasta),
            "mas_pedidos": mas_pedidos(db, pedidos, top), "ventas": sum(p.total for p in pedidos if p.estado == ENTREGADO)}


def texto_reporte(tienda: str, etiqueta: str, r: dict | None) -> str:
    """AC-098: mensaje de texto estructurado para Telegram (OPEN-Q-001)."""
    if r is None:
        return f"📊 Reporte de «{tienda}» · {etiqueta}\nNo hay datos para ese periodo: no se registraron pedidos."
    lineas = [f"📊 Reporte de «{tienda}» · {etiqueta}", "", f"🧾 Pedidos: {r['total_pedidos']}"]
    lineas += [f"  · {NOMBRE_ESTADO[e]}: {n}" for e, n in r["por_estado"].items()]
    lineas += ["", f"💰 Ventas registradas (Entregados): {pesos(r['ventas'])} en {r['entregados']} pedido(s)", "",
               "🏆 Productos más solicitados:"]
    lineas += [f"  {i}. {m['producto']} — {m['unidades']} u." for i, m in enumerate(r["mas_pedidos"], 1)] or ["  (ninguno)"]
    lineas += ["", "📦 Inventario ahora:"]
    lineas += [f"  🔴 Agotado: {a}" for a in r["agotados"]]
    lineas += [f"  ⚠️ Bajo: {b}" for b in r["bajos"]]
    if not r["agotados"] and not r["bajos"]:
        lineas.append("  Sin productos agotados ni con existencias bajas.")
    return "\n".join(lineas)

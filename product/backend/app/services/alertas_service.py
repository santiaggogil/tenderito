"""Alertas de inventario (RF-011, D-07, AC-028, AC-071).

Un producto con control de existencias tiene un nivel: ``None`` (normal), ``"BAJO"`` (existencias en
o por debajo de ``umbral_bajo``) o ``"AGOTADO"`` (0). Cada vez que sus existencias cambian por
cualquier causa (actualización manual, configuración o confirmación de pedido) se llama a
``evaluar``: si el nivel empeora se genera UNA alerta y se guarda el nivel en ``nivel_alerta``; mientras
siga en ese nivel no se repite. Al reponer existencias el nivel vuelve a normal y la alerta se rearma.

Las alertas se acumulan en la sesión (``db.info``) y quien llama las envía después del commit
(``tomar``), para que un fallo de Telegram nunca revierta la operación (DD-08).
"""
from sqlalchemy.orm import Session

from app.models.catalogo import MODO_EXISTENCIAS, Producto
from app.models.tienda import RolTienda, Tienda, Usuario

BAJO, AGOTADO = "BAJO", "AGOTADO"
_GRAVEDAD = {None: 0, BAJO: 1, AGOTADO: 2}
CLAVE = "alertas_inventario"


def nivel(producto: Producto) -> str | None:
    if producto.modo_inventario != MODO_EXISTENCIAS or not producto.activo:
        return None
    existencias = producto.existencias or 0
    if existencias == 0:
        return AGOTADO
    if producto.umbral_bajo is not None and producto.umbral_bajo > 0 and existencias <= producto.umbral_bajo:
        return BAJO
    return None


def destinatarios(db: Session, tienda_id: int) -> list[str]:
    """Administrador y empleados activos con permiso de disponibilidad (D-07)."""
    filas = (
        db.query(Usuario.telegram_id).join(RolTienda, RolTienda.usuario_id == Usuario.id)
        .filter(RolTienda.tienda_id == tienda_id, RolTienda.activo == True)  # noqa: E712
        .filter((RolTienda.rol == "admin") | ((RolTienda.rol == "empleado") & (RolTienda.perm_disponibilidad == True)))  # noqa: E712
        .distinct().all()
    )
    return [t for (t,) in filas]


def evaluar(db: Session, producto: Producto) -> None:
    """Actualiza ``nivel_alerta`` y, si el nivel empeoró, deja una alerta pendiente en la sesión."""
    nuevo, anterior = nivel(producto), producto.nivel_alerta
    producto.nivel_alerta = nuevo
    if _GRAVEDAD[nuevo] <= _GRAVEDAD.get(anterior, 0):
        return
    db.info.setdefault(CLAVE, []).append({
        "producto_id": producto.id, "producto": producto.nombre, "unidad": producto.unidad, "nivel": nuevo,
        "existencias": producto.existencias or 0, "umbral": producto.umbral_bajo,
        "tienda": db.get(Tienda, producto.tienda_id).nombre,
        "destinatarios": destinatarios(db, producto.tienda_id),
    })


def tomar(db: Session) -> list[dict]:
    """Saca las alertas pendientes (llamar después del commit y antes de cerrar la sesión)."""
    return db.info.pop(CLAVE, [])


def descartar(db: Session) -> None:
    """Tras un rollback las alertas pendientes ya no son válidas."""
    db.info.pop(CLAVE, None)

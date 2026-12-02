"""Utilidades compartidas por los handlers del bot (navegación, teclados, permisos y errores)."""
import logging
import re

from pydantic import ValidationError
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, filters

from app.core.exceptions import BaseAppException, mensaje_error
from app.models.tienda import RolTienda, Tienda, Usuario
from app.services.auth_service import verificar_acceso
from app.services.tienda_service import obtener_usuario_id

logger = logging.getLogger("app.bot")

CB_MIS_TIENDAS = "mis_tiendas"
PAT_TIENDA = r"^tienda_(\d+)$"

PERMISOS = ("catalogo", "disponibilidad", "pedidos", "configuracion")


def cb_tienda(tienda_id) -> str:
    return f"tienda_{tienda_id}"


class _FlujoActivo(filters.UpdateFilter):
    """Acepta el update solo si el flujo activo del usuario es ``flujo``."""

    def __init__(self, flujo: str):
        super().__init__(name=f"FlujoActivo({flujo})")
        self.flujo = flujo
        self.application: Application | None = None

    def filter(self, update: Update) -> bool:
        if self.application is None or update.effective_user is None:
            return False
        user_data = self.application.user_data.get(update.effective_user.id) or {}
        return user_data.get("flujo") == self.flujo


def texto_en_flujo(flujo_filter: _FlujoActivo):
    return filters.TEXT & ~filters.COMMAND & flujo_filter


def foto_en_flujo(flujo_filter: _FlujoActivo):
    return filters.PHOTO & flujo_filter


def teclado(filas) -> InlineKeyboardMarkup:
    """``filas``: lista de filas; cada fila es una lista de tuplas (texto, callback_data)."""
    botones = []
    for fila in filas:
        if isinstance(fila, tuple) or any(not isinstance(b, tuple) or len(b) != 2 for b in fila):
            raise TypeError(f"Fila de teclado inválida (se esperan tuplas (texto, callback_data)): {fila!r}")
        botones.append([InlineKeyboardButton(t, callback_data=d) for t, d in fila])
    return InlineKeyboardMarkup(botones)


def teclado_volver(tienda_id) -> InlineKeyboardMarkup:
    return teclado([[("⬅️ Volver al menú", cb_tienda(tienda_id))]])


def verificar(db, telegram_id, tienda_id: int, permiso: str = "catalogo") -> int:
    """Lanza HTTPException si el usuario no tiene el permiso en la tienda; devuelve su id interno."""
    usuario_id = obtener_usuario_id(db, telegram_id)
    verificar_acceso(db, usuario_id, tienda_id, permiso)
    return usuario_id


def tiendas_usuario(db, telegram_id) -> list[Tienda]:
    """Tiendas donde el usuario tiene un rol activo (administrador o empleado)."""
    user = db.query(Usuario).filter(Usuario.telegram_id == str(telegram_id)).first()
    if not user:
        return []
    return (
        db.query(Tienda).join(RolTienda)
        .filter(RolTienda.usuario_id == user.id, RolTienda.activo == True,  # noqa: E712
                RolTienda.rol.in_(("admin", "empleado")))
        .distinct().order_by(Tienda.nombre).all()
    )


def permisos_en_tienda(db, telegram_id, tienda_id: int) -> set[str]:
    """Permisos del usuario en la tienda, para armar el menú (cada operación los vuelve a verificar)."""
    user = db.query(Usuario).filter(Usuario.telegram_id == str(telegram_id)).first()
    if not user:
        return set()
    permisos: set[str] = set()
    roles = db.query(RolTienda).filter(
        RolTienda.usuario_id == user.id, RolTienda.tienda_id == tienda_id, RolTienda.activo == True,  # noqa: E712
    ).all()
    for r in roles:
        if r.rol == "admin":
            permisos.update(PERMISOS)
        elif r.rol == "empleado":
            permisos.update(p for p, ok in (("catalogo", r.perm_catalogo),
                                             ("disponibilidad", r.perm_disponibilidad),
                                             ("pedidos", r.perm_pedidos)) if ok)
    return permisos


def es_error_negocio(e: Exception) -> bool:
    return isinstance(e, (ValidationError, BaseAppException)) or hasattr(e, "detail")


SIGUIENTE_NEGOCIO = "Revisa el dato e inténtalo de nuevo. Si tienes dudas, escribe /ayuda."
SIGUIENTE_INESPERADO = "Algo falló de nuestro lado. Inténtalo de nuevo en un momento o escribe /start para volver a tu menú."


def texto_error(e: Exception, contexto: str = "operación del bot", siguiente: str | None = None) -> str:
    """Mensaje para el usuario (solo ``message``) y qué hacer después (HU-45). Los errores inesperados
    se registran con traza, para que un fallo de programación no quede oculto tras "Ocurrió un error"."""
    negocio = es_error_negocio(e)
    if not negocio:
        logger.error("Error inesperado en %s", contexto, exc_info=e)
    paso = siguiente or (SIGUIENTE_NEGOCIO if negocio else SIGUIENTE_INESPERADO)
    return f"❌ {mensaje_error(e)}\n👉 {paso}"


async def responder(update: Update, texto: str, reply_markup=None):
    """Edita el mensaje del botón si viene de un callback; si no, envía uno nuevo."""
    if update.callback_query:
        await update.callback_query.edit_message_text(texto, reply_markup=reply_markup)
    else:
        await update.effective_message.reply_text(texto, reply_markup=reply_markup)


_ENTERO = re.compile(r"^-?\d{1,3}(?:[.,\s]\d{3})+$|^-?\d+$")


def parse_entero(texto: str) -> int | None:
    """'2500', '2.500', '2,500', '$ 2.500' → 2500; '-5' → -5; decimales o texto → None."""
    t = (texto or "").strip().replace("$", "").strip()
    if not _ENTERO.match(t):
        return None
    return int(re.sub(r"[.,\s]", "", t))


def pesos(valor) -> str:
    return "$" + f"{int(valor):,}".replace(",", ".")


def ids(patron: str, data: str) -> tuple[int, ...]:
    return tuple(int(g) for g in re.match(patron, data).groups())

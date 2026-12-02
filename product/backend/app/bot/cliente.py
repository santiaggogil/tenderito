"""Handlers del bot para el cliente (lote 3).

- /catalogo y el botón de menú abren la Mini App en MINIAPP_URL (sección 3 del documento 06).
- /mis_pedidos está en ``pedidos.py`` (lote 4).
- Comprobante de transferencia (DD-04): tras registrar un pedido por transferencia, el bot le pide
  al cliente la foto en el chat; se guarda su file_id en el pedido y se reenvía a la tienda.
  El handler se registra después de las conversaciones: una foto que pertenece a un flujo activo
  (p. ej. la foto de un producto) la atiende ese flujo primero.
"""
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update, WebAppInfo
from telegram.ext import CommandHandler, ContextTypes, MessageHandler, filters

from app.bot.comun import texto_error
from app.core.config import settings
from app.db.session import SessionLocal
from app.services import notificaciones_service, pedido_service


def miniapp_disponible() -> bool:
    """Telegram solo abre Mini Apps servidas por https."""
    return (settings.MINIAPP_URL or "").startswith("https://")


def url_miniapp(tienda_id: int | None = None) -> str:
    """HU-38 / AC-116: con ``?tienda=<id>`` la Mini App abre directo el catálogo de esa tienda."""
    base = settings.MINIAPP_URL
    if tienda_id is None:
        return base
    return f"{base}{'&' if '?' in base else '?'}tienda={int(tienda_id)}"


def boton_miniapp(texto: str = "🛒 Explorar tiendas", tienda_id: int | None = None) -> InlineKeyboardButton:
    return InlineKeyboardButton(texto, web_app=WebAppInfo(url=url_miniapp(tienda_id)))


async def catalogo_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("flujo", None)
    if not miniapp_disponible():
        await update.effective_message.reply_text(
            "El catálogo aún no está disponible: falta configurar MINIAPP_URL con una URL https.")
        return
    await update.effective_message.reply_text(
        "Busca una tienda, arma tu carrito y confirma tu pedido desde el catálogo:",
        reply_markup=InlineKeyboardMarkup([[boton_miniapp("🛒 Abrir catálogo")]]),
    )


async def recibir_comprobante(update: Update, context: ContextTypes.DEFAULT_TYPE):
    file_id = update.message.photo[-1].file_id  # mayor resolución
    db = SessionLocal()
    try:
        if context.user_data.get("flujo") and pedido_service.pedido_pendiente_de_comprobante(db, update.effective_user.id) is None:
            return  # foto en otro paso de un flujo del administrador: no es un comprobante
        info = pedido_service.adjuntar_comprobante(db, update.effective_user.id, file_id)
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(f"{texto_error(e, 'comprobante')}\nSi querías hacer otra cosa, usa /start.")
        return
    finally:
        db.close()
    await update.message.reply_text(
        f"✅ Comprobante recibido para el pedido #{info['pedido_id']}. La tienda lo validará antes de confirmar.")
    await notificaciones_service.notificar_comprobante(info, file_id, bot=context.bot)


def handlers_cliente():
    """Comandos del cliente y receptor del comprobante (registrar en el grupo 0, al final)."""
    return [
        CommandHandler("catalogo", catalogo_cmd),
        MessageHandler(filters.PHOTO & filters.ChatType.PRIVATE, recibir_comprobante),
    ]

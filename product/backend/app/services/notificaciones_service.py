"""Notificaciones por Telegram (CMP-08, D-24).

DD-08: un fallo de envío se registra pero nunca revierte la operación que lo originó.
El bot se toma de ``app.bot.bot_app`` en el momento del envío (las pruebas lo reemplazan).
"""
import logging

from app.models.pedido import DOMICILIO
from app.services.pedido_service import NOMBRE_MODALIDAD, NOMBRE_PAGO, pesos

logger = logging.getLogger(__name__)


def _bot():
    from app import bot as paquete_bot
    return getattr(paquete_bot.bot_app, "bot", None)


async def enviar(chat_id, texto: str, bot=None, **kwargs) -> bool:
    bot = bot or _bot()
    if bot is None:
        logger.warning("Bot no disponible: no se envió la notificación a %s", chat_id)
        return False
    try:
        await bot.send_message(chat_id=chat_id, text=texto, **kwargs)
        return True
    except Exception:  # noqa: BLE001
        logger.exception("No se pudo notificar a %s", chat_id)
        return False


async def enviar_foto(chat_id, file_id: str, texto: str, bot=None) -> bool:
    bot = bot or _bot()
    if bot is None:
        logger.warning("Bot no disponible: no se reenvió la foto a %s", chat_id)
        return False
    try:
        await bot.send_photo(chat_id=chat_id, photo=file_id, caption=texto)
        return True
    except Exception:  # noqa: BLE001
        logger.exception("No se pudo reenviar la foto a %s", chat_id)
        return False


def texto_cliente(p: dict) -> str:
    texto = (
        f"✅ Tu pedido #{p['pedido_id']} en «{p['tienda']}» quedó Registrado.\n"
        f"Total: {pesos(p['total'])} · {NOMBRE_MODALIDAD[p['modalidad']]} · {NOMBRE_PAGO[p['medio_pago']]}\n"
        "Te avisaremos cuando la tienda lo confirme."
    )
    if p["requiere_comprobante"]:
        texto += f"\n\n📷 Envía en este chat la foto del comprobante de la transferencia del pedido #{p['pedido_id']}."
    return texto


def texto_tienda(p: dict) -> str:
    lineas = "\n".join(f"• {i['cantidad']} × {i['nombre']} ({i['unidad']}) — {pesos(i['subtotal'])}" for i in p["items"])
    entrega = NOMBRE_MODALIDAD[p["modalidad"]]
    if p["modalidad"] == DOMICILIO:
        entrega += f": {p['direccion_entrega']} (zona {p['zona']})"
    texto = (
        f"🛎 Nuevo pedido #{p['pedido_id']} en «{p['tienda']}»\n"
        f"Cliente: {p['cliente']['nombre']} · {p['cliente']['telefono']}\n"
        f"Entrega: {entrega}\nPago: {NOMBRE_PAGO[p['medio_pago']]}\n{lineas}\n"
        f"Subtotal {pesos(p['subtotal'])} · Descuento {pesos(p['descuento'])} · "
        f"Domicilio {pesos(p['costo_domicilio'])}\nTotal: {pesos(p['total'])}"
    )
    if p.get("observaciones"):
        texto += f"\nObservaciones: {p['observaciones']}"
    if p["requiere_comprobante"]:
        texto += "\n⏳ Pago por transferencia: el cliente enviará el comprobante por el bot."
    return texto


async def notificar_pedido_registrado(p: dict) -> None:
    """AC-083: avisa al cliente y a la tienda (administrador y empleados con permiso de pedidos)."""
    await enviar(p["cliente"]["telegram_id"], texto_cliente(p))
    for chat_id in p["destinatarios_tienda"]:
        await enviar(chat_id, texto_tienda(p))


async def notificar_comprobante(info: dict, file_id: str, bot=None) -> None:
    for chat_id in info["destinatarios_tienda"]:
        await enviar_foto(chat_id, file_id, bot=bot, texto=
                          f"🧾 Comprobante de transferencia del pedido #{info['pedido_id']} "
                          f"({info['cliente']}, total {pesos(info['total'])}). Valídalo antes de confirmar.")

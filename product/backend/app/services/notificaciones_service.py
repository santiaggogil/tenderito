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


def boton_seguimiento(pedido_id: int):
    """HU-37: botón "Ver seguimiento" que abre la Mini App en el detalle del pedido (solo con https)."""
    from telegram import InlineKeyboardButton, InlineKeyboardMarkup, WebAppInfo
    from app.services import miniapp_service
    if not miniapp_service.disponible():
        return None
    return InlineKeyboardMarkup([[InlineKeyboardButton(
        "📍 Ver seguimiento", web_app=WebAppInfo(url=miniapp_service.url(pedido=pedido_id)))]])


def _con_boton(pedido_id: int) -> dict:
    markup = boton_seguimiento(pedido_id)
    return {"reply_markup": markup} if markup else {}


def para(rol: str, tienda: str | None, texto: str) -> str:
    """HU-33: los avisos indican a qué rol y tienda van dirigidos (primera línea)."""
    from app.services.contexto_service import encabezado_aviso
    return f"{encabezado_aviso(rol, tienda)}\n{texto}"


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
    await enviar(p["cliente"]["telegram_id"], para("cliente", p["tienda"], texto_cliente(p)), **_con_boton(p["pedido_id"]))
    for chat_id in p["destinatarios_tienda"]:
        await enviar(chat_id, para("equipo", p["tienda"], texto_tienda(p)))


async def notificar_comprobante(info: dict, file_id: str, bot=None) -> None:
    for chat_id in info["destinatarios_tienda"]:
        await enviar_foto(chat_id, file_id, bot=bot, texto=para("equipo", info.get("tienda"),
                          f"🧾 Comprobante de transferencia del pedido #{info['pedido_id']} "
                          f"({info['cliente']}, total {pesos(info['total'])}). Valídalo antes de confirmar."))


# ------------------------------------------------------------------ cambios de estado (HU-27, HU-28)

_DETALLE_ESTADO = {
    "CONFIRMADO": "La tienda confirmó tu pedido.",
    "EN_PREPARACION": "La tienda está preparando tu pedido.",
    "DESPACHADO": "Tu pedido va en camino.",
    "ENTREGADO": "¡Gracias por tu compra!",
}


def texto_cambio_cliente(info: dict) -> str:
    """AC-056: nuevo estado; AC-095: incluye el motivo en rechazo o cancelación."""
    from app.services.pedido_service import NOMBRE_ESTADO
    estado = info["estado"]
    texto = f"📦 Tu pedido #{info['pedido_id']} de «{info['tienda']}» ahora está: {NOMBRE_ESTADO[estado]}."
    if estado == "LISTO":
        texto += ("\nYa puedes recogerlo en la tienda." if info["modalidad"] == "RECOGIDA"
                  else "\nPronto saldrá hacia tu dirección.")
    elif estado in ("RECHAZADO", "CANCELADO"):
        if info.get("motivo"):
            texto += f"\nMotivo: {info['motivo']}"
        if info.get("medio_pago") == "TRANSFERENCIA":
            texto += "\nSi ya habías pagado por transferencia, comunícate con la tienda para el reembolso."
    elif estado in _DETALLE_ESTADO:
        texto += f"\n{_DETALLE_ESTADO[estado]}"
    return texto


async def notificar_cambio_estado(info: dict, bot=None) -> None:
    """Cliente: en cada cambio hecho por la tienda (AC-056). Tienda: cuando el cliente cancela (HU-28)."""
    if info["actor"] == "CLIENTE":
        texto = (f"❌ El cliente {info['cliente_nombre']} canceló el pedido #{info['pedido_id']} "
                 f"(total {pesos(info['total'])}).")
        for chat_id in info["destinatarios_tienda"]:
            await enviar(chat_id, para("equipo", info.get("tienda"), texto), bot=bot)
        return
    await enviar(info["cliente_telegram_id"], para("cliente", info.get("tienda"), texto_cambio_cliente(info)), bot=bot,
                 **_con_boton(info["pedido_id"]))
    if info["actor"] == "DOMICILIARIO":
        from app.services.pedido_service import NOMBRE_ESTADO
        texto = f"🛵 {info['domiciliario']} marcó el pedido #{info['pedido_id']} como {NOMBRE_ESTADO[info['estado']]}."
        for chat_id in info["destinatarios_tienda"]:
            await enviar(chat_id, para("equipo", info.get("tienda"), texto), bot=bot)


# ------------------------------------------------------------------ alertas de inventario (HU-11)

def texto_alerta(a: dict) -> str:
    if a["nivel"] == "AGOTADO":
        return (f"🔴 Agotado: «{a['producto']}» ({a['unidad']}) se quedó sin existencias en «{a['tienda']}».\n"
                "Ya no se puede agregar al carrito; actualiza las existencias cuando repongas.")
    return (f"⚠️ Existencias bajas: quedan {a['existencias']} {a['unidad']} de «{a['producto']}» en «{a['tienda']}» "
            f"(umbral {a['umbral']}).")


async def notificar_alertas(alertas: list[dict], bot=None) -> None:
    """AC-028 / AC-071: al Administrador y a los Empleados con permiso de disponibilidad."""
    for a in alertas:
        for chat_id in a["destinatarios"]:
            await enviar(chat_id, para("equipo", a.get("tienda"), texto_alerta(a)), bot=bot)


# ------------------------------------------------------------------ personal y domicilios (lote 5)

def texto_asignacion(d: dict) -> str:
    """AC-058: detalle del pedido para el domiciliario."""
    items = "\n".join(f"• {i['cantidad']} × {i['nombre']} ({i['unidad']})" for i in d["items"])
    cobro = (f"Cobrar en efectivo: {pesos(d['total'])}" if d["medio_pago"] == "EFECTIVO"
             else f"Pagado por transferencia (total {pesos(d['total'])})")
    texto = (f"🛵 Te asignaron el pedido #{d['id']} de «{d['tienda']}».\n"
             f"Cliente: {d['cliente']['nombre']} · {d['cliente']['telefono']}\n"
             f"Dirección: {d['direccion']} (zona {d['zona']})\n{items}\n{cobro}")
    if d.get("observaciones"):
        texto += f"\nObservaciones: {d['observaciones']}"
    return texto + "\nGestiónalo en /entregas."


async def notificar_asignacion(info: dict, bot=None) -> None:
    await enviar(info["domiciliario_telegram_id"], para("domiciliario", info.get("tienda"), texto_asignacion(info)), bot=bot)
    if info.get("anterior_telegram_id"):
        await enviar(info["anterior_telegram_id"], para("domiciliario", info.get("tienda"),
                     f"ℹ️ El pedido #{info['id']} se reasignó a otro domiciliario. Ya no tienes que entregarlo."), bot=bot)


async def notificar_novedad(info: dict, bot=None) -> None:
    """AC-055: la tienda (administrador y empleados con permiso de pedidos) recibe la novedad."""
    texto = (f"⚠️ Novedad en la entrega del pedido #{info['pedido_id']} ({info['cliente']}, {info['direccion']}).\n"
             f"Domiciliario: {info['domiciliario']}\n{info['descripcion']}")
    for chat_id in info["destinatarios_tienda"]:
        await enviar(chat_id, para("equipo", info.get("tienda"), texto), bot=bot)


async def notificar_invitacion_aceptada(info: dict, bot=None) -> None:
    for chat_id in info["admins"]:
        await enviar(chat_id, para("admin", info["tienda"],
                                   f"👤 {info['usuario']} se unió a «{info['tienda']}» como {info['rol_nombre']}."), bot=bot)

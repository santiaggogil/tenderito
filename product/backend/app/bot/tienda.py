"""Bot: checklist de configuración (HU-34), QR de la tienda (HU-38) y cierre temporal (HU-40).

* El checklist se muestra en el menú del Administrador (``inicio.armar_menu``) y al final de cada paso
  de configuración (``avance``). Al pasar a 100 % se envía el QR automáticamente (AC-113).
* QR: ``qr_<tienda>`` envía el PNG como foto y como archivo para imprimir (AC-115). El QR apunta a
  ``t.me/<bot>?start=tienda_<id>``; ``abrir_desde_enlace`` responde con un botón WebApp que abre la Mini
  App en el catálogo de la tienda (AC-116) o explica por qué no se puede (AC-117).
* Cierre temporal: conversación motivo → fecha opcional → resumen y confirmación (AC-118, BR-026).
"""
import logging
import re
from datetime import date

from telegram import InlineKeyboardMarkup, InputFile, Update
from telegram.ext import (
    Application, CallbackQueryHandler, ContextTypes, ConversationHandler, MessageHandler,
)

from app.bot import cliente
from app.bot.comun import _FlujoActivo, cb_tienda, responder, teclado, texto_en_flujo, texto_error, verificar
from app.db.session import SessionLocal
from app.models.tienda import ADMIN, Tienda
from app.services import checklist_service, cierre_service, contexto_service, horario_service, qr_service

logger = logging.getLogger("app.bot")

PAT_QR = r"^qr_(\d+)$"
PAT_CIERRE = r"^cierre_(\d+)$"
PAT_REABRIR = r"^reabrir_(\d+)$"
PAT_REABRIR_OK = r"^reabrirok_(\d+)$"
CB_CIERRE_SIN_FECHA, CB_CIERRE_OK, CB_CIERRE_NO = "cierre_sinfecha", "cierre_ok", "cierre_no"
FLUJO_CIERRE = "cierre"
CIE_MOTIVO, CIE_FECHA, CIE_CONFIRMAR = range(300, 303)

# Botón que abre la configuración de cada paso pendiente (AC-112). "datos" se completa al registrar.
ACCION_PASO = {
    "horarios": ("🕒 Configurar horarios", "conf_horarios_{t}"),
    "modalidades": ("🚚 Elegir modalidades", "conf_modalidades_{t}"),
    "zonas": ("📍 Agregar una zona", "conf_zonas_{t}"),
    "categoria": ("📂 Crear una categoría", "cat_nueva_{t}"),
    "producto": ("🛒 Agregar un producto", "prod_nuevo_{t}"),
}


def cb_qr(t) -> str:
    return f"qr_{t}"


# ================================================================ HU-34: checklist

def texto_checklist(chk: checklist_service.Checklist) -> str:
    """AC-111 / AC-113."""
    if chk.lista:
        return ("🎉 ¡Tu tienda está lista! Ya aparece en la búsqueda de clientes.\n"
                "📲 Descarga tu QR y ponlo en tu vitrina para que los vecinos pidan directo.")
    lineas = [f"📋 Tu tienda va en {chk.porcentaje} % ({chk.completos} de {len(chk.pasos)}):"]
    lineas += [("✅ " if p.completo else "⬜ ") + p.titulo for p in chk.pasos]
    lineas.append("👉 Toca un pendiente para configurarlo. Los clientes te verán cuando tengas horario y productos.")
    return "\n".join(lineas)


def filas_pendientes(chk: checklist_service.Checklist) -> list:
    if chk.lista:
        return []  # el botón "📲 QR de mi tienda" ya está en el menú
    return [[(f"⬜ {ACCION_PASO[p.clave][0]}", ACCION_PASO[p.clave][1].format(t=chk.tienda_id))]
            for p in chk.pendientes if p.clave in ACCION_PASO]


def estado_admin(db, tienda_id: int) -> dict:
    """Lo que el menú del Administrador agrega: checklist y cierre temporal."""
    tienda = db.get(Tienda, tienda_id)
    return {"checklist": checklist_service.calcular(db, tienda),
            "cerrada": horario_service.cierre_vigente(tienda),
            "mensaje_cierre": horario_service.mensaje_cierre(tienda) if horario_service.cierre_vigente(tienda) else None}


def recordar_checklist(user_data: dict | None, chk: checklist_service.Checklist) -> None:
    if user_data is not None:
        user_data[f"checklist_lista_{chk.tienda_id}"] = chk.lista


def avance(context: ContextTypes.DEFAULT_TYPE, telegram_id, tienda_id: int) -> tuple[str, bool]:
    """Texto que se agrega al terminar un paso de configuración (AC-112) y si la tienda acaba de quedar lista."""
    db = SessionLocal()
    try:
        ctx = contexto_service.contexto_en_tienda(db, telegram_id, tienda_id)
        if ctx is None or ctx.rol != ADMIN:
            return "", False
        chk = checklist_service.checklist(db, tienda_id)
    finally:
        db.close()
    clave = f"checklist_lista_{tienda_id}"
    antes = context.user_data.get(clave)
    recordar_checklist(context.user_data, chk)
    if chk.lista:
        recien = antes is False
        return ("\n\n🎉 ¡Tu tienda está lista! Ya aparece en la búsqueda de clientes."
                + (" Te envío tu QR para la vitrina 👇" if recien else " Tu QR está en el menú (📲)."), recien)
    faltan = ", ".join(p.titulo.lower() for p in chk.pendientes)
    return f"\n\n📋 Avance de tu tienda: {chk.porcentaje} %. Te falta: {faltan}.\n👉 Vuelve al menú para seguir.", False


# ================================================================ HU-38: QR y enlace de la tienda

async def enviar_qr(bot, chat_id, tienda_id: int) -> None:
    """AC-115: foto para verla y archivo PNG para imprimir sin compresión."""
    db = SessionLocal()
    try:
        nombre = db.get(Tienda, tienda_id).nombre
    finally:
        db.close()
    enlace = qr_service.enlace_tienda(bot.username, tienda_id)
    png = qr_service.png_tienda(nombre, enlace)
    await bot.send_photo(chat_id=chat_id, photo=png,
                         caption=f"📲 QR de «{nombre}». Escanéalo o comparte este enlace: {enlace}")
    await bot.send_document(chat_id=chat_id, document=InputFile(png, filename=qr_service.nombre_archivo(nombre)),
                            caption="🖨 Archivo PNG listo para imprimir.")


async def qr_tienda(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t = int(re.match(PAT_QR, query.data).group(1))
    db = SessionLocal()
    try:
        verificar(db, update.effective_user.id, t, "configuracion")
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(texto_error(e, "QR de la tienda"), reply_markup=teclado([[("⬅️ Volver al menú", cb_tienda(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    try:
        await enviar_qr(context.bot, update.effective_chat.id, t)
    except Exception as e:  # noqa: BLE001
        await query.message.reply_text(texto_error(e, "enviar QR"))
    return ConversationHandler.END


async def abrir_desde_enlace(update: Update, context: ContextTypes.DEFAULT_TYPE, tienda_id: int):
    """Deep link ``start=tienda_<id>`` (el QR). AC-116 / AC-117."""
    db = SessionLocal()
    try:
        tienda = db.get(Tienda, tienda_id)
        visible = tienda is not None and checklist_service.visible_para_clientes(db, tienda_id)
        if visible:
            nombre, atencion = tienda.nombre, horario_service.estado_atencion(db, tienda_id)
            # Llegó a comprar: deja de ser "nuevo" (su próximo /start va a su menú de Cliente).
            contexto_service.registrar_usuario(db, update.effective_user.id, update.effective_user.first_name)
    finally:
        db.close()
    if not visible:
        texto = ("😕 Ese enlace es de una tienda que no existe o que todavía no está disponible.\n"
                 "👉 Busca otra tienda en el catálogo.")
        markup = (InlineKeyboardMarkup([[cliente.boton_miniapp("🔎 Buscar tiendas")]]) if cliente.miniapp_disponible()
                  else teclado([[("📋 Ir a mi menú", "menu_inicio")]]))
        await update.effective_message.reply_text(texto, reply_markup=markup)
        return ConversationHandler.END
    estado = ("🔒 " + atencion.mensaje + "\nPuedes ver el catálogo, pero no hacer pedidos por ahora."
              if atencion.cerrada_temporalmente else ("🟢 " if atencion.abierta else "🕒 ") + atencion.mensaje)
    texto = f"🛒 ¡Bienvenido a «{nombre}»!\n{estado}"
    if cliente.miniapp_disponible():
        markup = InlineKeyboardMarkup([[cliente.boton_miniapp(f"🛒 Ver catálogo de {nombre}", tienda_id)]])
        texto += "\n👉 Toca el botón para ver su catálogo y hacer tu pedido."
    else:
        markup = teclado([[("📋 Ir a mi menú", "menu_inicio")]])
        texto += "\n👉 El catálogo aún no está disponible; inténtalo más tarde con /catalogo."
    await update.effective_message.reply_text(texto, reply_markup=markup)
    return ConversationHandler.END


# ================================================================ HU-40: cierre temporal

async def cierre_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t = int(re.match(PAT_CIERRE, query.data).group(1))
    db = SessionLocal()
    try:
        verificar(db, update.effective_user.id, t, "configuracion")
        nombre = db.get(Tienda, t).nombre
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(texto_error(e, "cierre temporal"), reply_markup=teclado([[("⬅️ Volver al menú", cb_tienda(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    context.user_data["tienda_id"] = t
    context.user_data["flujo"] = FLUJO_CIERRE
    context.user_data["cierre"] = {"t": t, "nombre": nombre}
    await query.edit_message_text(
        f"🔒 Cierre temporal de «{nombre}»\n"
        "Mientras esté cerrada, los clientes pueden ver tu catálogo pero no hacer pedidos.\n\n"
        "1/2 ¿Cuál es el motivo? (por ejemplo: Vacaciones, Inventario, Calamidad familiar)",
        reply_markup=teclado([[("✖️ Cancelar", CB_CIERRE_NO)]]),
    )
    return CIE_MOTIVO


async def cierre_motivo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        motivo = cierre_service.validar_motivo(update.message.text)
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(texto_error(e, "motivo de cierre", "Escribe el motivo de nuevo."),
                                        reply_markup=teclado([[("✖️ Cancelar", CB_CIERRE_NO)]]))
        return CIE_MOTIVO
    context.user_data["cierre"]["motivo"] = motivo
    await update.message.reply_text(
        "2/2 📅 ¿Qué día vuelves a abrir? Escribe la fecha (por ejemplo 15/12/2026).\n"
        "Si aún no sabes, toca «Sin fecha» y la reabres tú cuando quieras.",
        reply_markup=teclado([[("Sin fecha", CB_CIERRE_SIN_FECHA)], [("✖️ Cancelar", CB_CIERRE_NO)]]),
    )
    return CIE_FECHA


async def _resumen_cierre(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = context.user_data["cierre"]
    hasta = date.fromisoformat(datos["hasta"]) if datos.get("hasta") else None
    reapertura = (f"{horario_service.texto_fecha(hasta)} (ese día vuelve a recibir pedidos sola)" if hasta
                  else "Sin fecha: la reabres tú con «🔓 Reabrir tienda»")
    await responder(
        update,
        f"📝 Revisa el cierre temporal:\n• Tienda: {datos['nombre']}\n• Motivo: {datos['motivo']}\n"
        f"• Reapertura: {reapertura}\nMientras tanto los clientes ven tu catálogo y el motivo, pero no pueden pedir.\n"
        "¿Confirmas el cierre?",
        teclado([[("✅ Confirmar cierre", CB_CIERRE_OK)], [("✖️ Cancelar", CB_CIERRE_NO)]]),
    )
    return CIE_CONFIRMAR


async def cierre_fecha(update: Update, context: ContextTypes.DEFAULT_TYPE):
    try:
        hasta = cierre_service.leer_fecha(update.message.text)
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(
            texto_error(e, "fecha de reapertura", "Escribe otra fecha o toca «Sin fecha»."),
            reply_markup=teclado([[("Sin fecha", CB_CIERRE_SIN_FECHA)], [("✖️ Cancelar", CB_CIERRE_NO)]]))
        return CIE_FECHA
    context.user_data["cierre"]["hasta"] = hasta.isoformat()
    return await _resumen_cierre(update, context)


async def cierre_sin_fecha(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data["cierre"]["hasta"] = None
    return await _resumen_cierre(update, context)


async def cierre_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    datos = context.user_data.pop("cierre", {})
    context.user_data.pop("flujo", None)
    t = datos.get("t")
    db = SessionLocal()
    try:
        hasta = date.fromisoformat(datos["hasta"]) if datos.get("hasta") else None
        usuario_id = verificar(db, update.effective_user.id, t, "configuracion")
        estado = cierre_service.activar_cierre(db, t, usuario_id, datos.get("motivo"), hasta)
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(texto_error(e, "cerrar tienda"), reply_markup=teclado([[("⬅️ Volver al menú", cb_tienda(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    cuando = f"Vuelve a abrir sola el {estado['reapertura']}." if estado["reapertura"] else "Ábrela cuando quieras con «🔓 Reabrir tienda»."
    await query.edit_message_text(
        f"🔒 «{estado['tienda']}» quedó cerrada temporalmente ({estado['motivo']}).\n"
        f"Los clientes ven el motivo y no pueden pedir. {cuando}",
        reply_markup=teclado([[("⬅️ Volver al menú", cb_tienda(t))]]),
    )
    return ConversationHandler.END


async def cierre_cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    datos = context.user_data.pop("cierre", {})
    context.user_data.pop("flujo", None)
    t = datos.get("t") or context.user_data.get("tienda_id")
    await update.callback_query.edit_message_text(
        "Listo, no cerré la tienda; sigue recibiendo pedidos en su horario.",
        reply_markup=teclado([[("⬅️ Volver al menú", cb_tienda(t))]]) if t else None)
    return ConversationHandler.END


async def reabrir_preguntar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t = int(re.match(PAT_REABRIR, query.data).group(1))
    db = SessionLocal()
    try:
        verificar(db, update.effective_user.id, t, "configuracion")
        estado = cierre_service.estado_cierre(db, t)
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(texto_error(e, "reabrir tienda"), reply_markup=teclado([[("⬅️ Volver al menú", cb_tienda(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    await query.edit_message_text(
        f"🔓 ¿Reabrir «{estado['tienda']}»?\nVolverá a recibir pedidos en su horario de atención.",
        reply_markup=teclado([[("✅ Sí, reabrir", f"reabrirok_{t}")], [("⬅️ Volver al menú", cb_tienda(t))]]),
    )
    return ConversationHandler.END


async def reabrir_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t = int(re.match(PAT_REABRIR_OK, query.data).group(1))
    db = SessionLocal()
    try:
        estado = cierre_service.reabrir(db, t, verificar(db, update.effective_user.id, t, "configuracion"))
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(texto_error(e, "reabrir tienda"), reply_markup=teclado([[("⬅️ Volver al menú", cb_tienda(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    await query.edit_message_text(
        f"✅ «{estado['tienda']}» está abierta de nuevo y recibe pedidos en su horario.",
        reply_markup=teclado([[("⬅️ Volver al menú", cb_tienda(t))]]))
    return ConversationHandler.END


# ================================================================ registro de handlers

def handlers_navegacion() -> list:
    return [
        CallbackQueryHandler(qr_tienda, pattern=PAT_QR),
        CallbackQueryHandler(reabrir_preguntar, pattern=PAT_REABRIR),
        CallbackQueryHandler(reabrir_confirmar, pattern=PAT_REABRIR_OK),
    ]


def crear_conversaciones(application: Application, fallbacks, comunes: dict) -> list[ConversationHandler]:
    f_cierre = _FlujoActivo(FLUJO_CIERRE)
    f_cierre.application = application
    cancelar = CallbackQueryHandler(cierre_cancelar, pattern=f"^{CB_CIERRE_NO}$")
    return [ConversationHandler(
        entry_points=[CallbackQueryHandler(cierre_inicio, pattern=PAT_CIERRE)],
        states={
            CIE_MOTIVO: [MessageHandler(texto_en_flujo(f_cierre), cierre_motivo), cancelar],
            CIE_FECHA: [MessageHandler(texto_en_flujo(f_cierre), cierre_fecha),
                        CallbackQueryHandler(cierre_sin_fecha, pattern=f"^{CB_CIERRE_SIN_FECHA}$"), cancelar],
            CIE_CONFIRMAR: [CallbackQueryHandler(cierre_confirmar, pattern=f"^{CB_CIERRE_OK}$"), cancelar],
        },
        fallbacks=fallbacks(), name="cierre_temporal", **comunes,
    )]

"""Handlers del bot para el domiciliario (lote 5: HU-26).

"🛵 Mis entregas" (/entregas): solo sus pedidos asignados con entrega activa, con dirección, teléfono y
nombre del cliente (D-23, D-29, AC-053). Un pedido no asignado o ya finalizado no se muestra (AC-094).
Marca Despachado / Entregado con la máquina de estados (AC-054) y reporta novedades (AC-055).
"""
from telegram import Update
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes, ConversationHandler, MessageHandler,
)

from app.bot.comun import _FlujoActivo, ids, responder, teclado, texto_en_flujo, texto_error
from app.db.session import SessionLocal
from app.models.pedido import DESPACHADO, ENTREGADO, TRANSFERENCIA
from app.services import notificaciones_service, pedido_service
from app.services.pedido_service import DOMICILIARIO, NOMBRE_ESTADO, pesos
from app.services.tienda_service import obtener_usuario_id

NOVEDAD_TEXTO = 400
FLUJO_NOVEDAD = "novedad"

CB_ENT_LISTA = "ent_lista"
PAT_ENT_VER = r"^ent_ver_(\d+)$"
PAT_ENT_SET = r"^ent_set_(\d+)_(DESPACHADO|ENTREGADO)$"
PAT_ENT_NOV = r"^ent_nov_(\d+)$"

ACCIONES = {DESPACHADO: "🛵 Marcar Despachado (salí a entregar)", ENTREGADO: "🤝 Marcar Entregado"}


def texto_entrega(d: dict) -> str:
    items = "\n".join(f"• {i['cantidad']} × {i['nombre']} ({i['unidad']})" for i in d["items"])
    cobro = (f"Pagado por transferencia (total {pesos(d['total'])})" if d["medio_pago"] == TRANSFERENCIA
             else f"Cobrar en efectivo: {pesos(d['total'])}")
    texto = (f"🛵 Pedido #{d['id']} · {NOMBRE_ESTADO[d['estado']]}\nTienda: {d['tienda']}\n"
             f"Cliente: {d['cliente']['nombre']} · {d['cliente']['telefono']}\n"
             f"Dirección: {d['direccion']} (zona {d['zona']})\n{items}\n{cobro}")
    if d.get("observaciones"):
        texto += f"\nObservaciones: {d['observaciones']}"
    return texto


async def entregas_lista(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        await update.callback_query.answer()
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        lista = pedido_service.entregas_de_domiciliario(db, update.effective_user.id)
    finally:
        db.close()
    if not lista:
        await responder(update, "🛵 No tienes entregas asignadas en este momento.")
        return ConversationHandler.END
    filas = [[(f"#{p['id']} · {p['estado_nombre']} · {p['direccion']}", f"ent_ver_{p['id']}")] for p in lista]
    await responder(update, "🛵 Mis entregas (asignadas y activas):", teclado([*filas, [("🔄 Actualizar", CB_ENT_LISTA)]]))
    return ConversationHandler.END


async def entrega_ver(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    (p,) = ids(PAT_ENT_VER, query.data)
    db = SessionLocal()
    try:
        d = pedido_service.detalle_entrega(db, update.effective_user.id, p)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "ver entrega"), teclado([[("⬅️ Mis entregas", CB_ENT_LISTA)]]))
        return ConversationHandler.END
    finally:
        db.close()
    filas = [[(ACCIONES[x], f"ent_set_{p}_{x}")] for x in d["transiciones"] if x in ACCIONES]
    filas += [[("⚠️ Reportar novedad", f"ent_nov_{p}")], [("⬅️ Mis entregas", CB_ENT_LISTA)]]
    await query.edit_message_text(texto_entrega(d), reply_markup=teclado(filas))
    return ConversationHandler.END


async def entrega_estado(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """AC-054: Despachado / Entregado por la máquina de estados; notifica al cliente y a la tienda."""
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    p, destino = query.data.split("_", 2)[2].split("_", 1)
    p = int(p)
    db = SessionLocal()
    try:
        info = pedido_service.cambiar_estado(db, p, destino, DOMICILIARIO, obtener_usuario_id(db, update.effective_user.id))
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "actualizar entrega"),
                        teclado([[("👁 Ver pedido", f"ent_ver_{p}")], [("⬅️ Mis entregas", CB_ENT_LISTA)]]))
        return ConversationHandler.END
    finally:
        db.close()
    filas = [[("👁 Ver pedido", f"ent_ver_{p}")]] if destino == DESPACHADO else []
    await query.edit_message_text(
        f"✅ Pedido #{p} marcado como {NOMBRE_ESTADO[destino]}. Avisamos al cliente y a la tienda."
        + ("" if destino == DESPACHADO else "\nEsta entrega ya no aparecerá en tu lista."),
        reply_markup=teclado([*filas, [("⬅️ Mis entregas", CB_ENT_LISTA)]]))
    await notificaciones_service.notificar_cambio_estado(info, bot=context.bot)
    return ConversationHandler.END


# ---------------------------------------------------------------- novedad (AC-055)

async def novedad_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    (p,) = ids(PAT_ENT_NOV, query.data)
    db = SessionLocal()
    try:
        pedido_service.detalle_entrega(db, update.effective_user.id, p)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "novedad"), teclado([[("⬅️ Mis entregas", CB_ENT_LISTA)]]))
        return ConversationHandler.END
    finally:
        db.close()
    context.user_data.update(flujo=FLUJO_NOVEDAD, novedad_pedido=p)
    await query.edit_message_text(
        f"⚠️ Pedido #{p}: describe la novedad (ej: el cliente no contesta, la dirección no existe).",
        reply_markup=teclado([[("⬅️ Volver", f"ent_ver_{p}")]]))
    return NOVEDAD_TEXTO


async def novedad_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    p = context.user_data["novedad_pedido"]
    db = SessionLocal()
    try:
        info = pedido_service.reportar_novedad(db, update.effective_user.id, p, update.message.text)
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(f"{texto_error(e, 'novedad')}\nEscríbela de nuevo:")
        return NOVEDAD_TEXTO
    finally:
        db.close()
    context.user_data.pop("flujo", None)
    context.user_data.pop("novedad_pedido", None)
    await update.message.reply_text(f"✅ Novedad registrada y enviada a la tienda.",
                                    reply_markup=teclado([[("👁 Ver pedido", f"ent_ver_{p}")]]))
    await notificaciones_service.notificar_novedad(info, bot=context.bot)
    return ConversationHandler.END


# ================================================================ registro de handlers

def handlers_navegacion() -> list:
    return [
        CommandHandler("entregas", entregas_lista),
        CallbackQueryHandler(entregas_lista, pattern=f"^{CB_ENT_LISTA}$"),
        CallbackQueryHandler(entrega_ver, pattern=PAT_ENT_VER),
        CallbackQueryHandler(entrega_estado, pattern=PAT_ENT_SET),
    ]


def crear_conversaciones(application: Application, fallbacks, comunes: dict) -> list[ConversationHandler]:
    f_novedad = _FlujoActivo(FLUJO_NOVEDAD)
    f_novedad.application = application
    return [ConversationHandler(
        entry_points=[CallbackQueryHandler(novedad_inicio, pattern=PAT_ENT_NOV)],
        states={NOVEDAD_TEXTO: [MessageHandler(texto_en_flujo(f_novedad), novedad_texto)]},
        fallbacks=fallbacks(), name="novedad", **comunes,
    )]

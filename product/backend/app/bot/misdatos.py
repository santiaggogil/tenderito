"""Handlers del bot para los datos personales del cliente (lote 6: HU-29, D-29, D-30, CL-11).

"👤 Mis datos" (/misdatos): consultar (AC-059), actualizar con resumen y confirmación (AC-060) y
solicitar la eliminación (AC-061), que anonimiza nombre, teléfono y dirección y se impide si hay
pedidos sin terminar (AC-096).
"""
from telegram import Update
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes, ConversationHandler, MessageHandler,
)

from app.bot.comun import _FlujoActivo, responder, teclado, texto_en_flujo, texto_error
from app.db.session import SessionLocal
from app.models.pedido import AutorizacionDatos
from app.models.tienda import Usuario, ZonaEnvio
from app.services import cliente_service
from app.services.catalogo_service import limpiar
from app.services.pedido_service import fecha_local

MD_TEXTO, MD_CONFIRMAR = range(500, 502)
FLUJO_MISDATOS = "misdatos"
CB_MD_VER = "md_ver"
PAT_MD_EDITAR = r"^md_ed_(nombre|telefono|direccion)$"
CB_MD_OK, CB_MD_NO = "md_ok", "md_no"
CB_MD_DEL, CB_MD_DELOK = "md_del", "md_delok"
CAMPOS = {"nombre": "Nombre", "telefono": "Teléfono", "direccion": "Dirección"}


def _cliente(db, telegram_id):
    usuario = db.query(Usuario).filter(Usuario.telegram_id == str(telegram_id)).first()
    return usuario, (cliente_service.obtener_cliente(db, usuario.id) if usuario else None)


async def mis_datos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """AC-059: datos actuales y opciones para actualizar o eliminar."""
    if update.callback_query:
        await update.callback_query.answer()
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        _, c = _cliente(db, update.effective_user.id)
        if c is None or c.anonimizado:
            texto = ("👤 Mis datos\nNo tenemos datos personales tuyos guardados. Se guardan cuando confirmas tu primer "
                     "pedido, con tu autorización (Ley 1581 de 2012).")
            await responder(update, texto)
            return ConversationHandler.END
        zona = db.get(ZonaEnvio, c.zona_id).nombre if c.zona_id else "—"
        autorizacion = (db.query(AutorizacionDatos).filter(AutorizacionDatos.cliente_id == c.id)
                        .order_by(AutorizacionDatos.aceptada_en.desc()).first())
        texto = (f"👤 Mis datos\n• Nombre: {c.nombre or '—'}\n• Teléfono: {c.telefono or '—'}\n"
                 f"• Dirección: {c.direccion or '—'}\n• Última zona de entrega: {zona}")
        if autorizacion:
            texto += f"\n• Autorización de datos: aceptada el {fecha_local(autorizacion.aceptada_en)} ({autorizacion.version_texto})"
    finally:
        db.close()
    await responder(update, texto + "\n\nSolo la tienda de cada pedido (y el domiciliario mientras entrega) ve estos datos.",
                    teclado([[("✏️ Nombre", "md_ed_nombre"), ("✏️ Teléfono", "md_ed_telefono")],
                             [("✏️ Dirección", "md_ed_direccion")], [("🗑 Eliminar mis datos", CB_MD_DEL)]]))
    return ConversationHandler.END


# ---------------------------------------------------------------- actualizar (AC-060)

async def editar_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    campo = query.data[len("md_ed_"):]
    db = SessionLocal()
    try:
        _, c = _cliente(db, update.effective_user.id)
        actual = getattr(c, campo) if c and not c.anonimizado else None
    finally:
        db.close()
    if c is None or c.anonimizado:
        await query.edit_message_text("No tenemos datos tuyos guardados.")
        return ConversationHandler.END
    context.user_data.update(flujo=FLUJO_MISDATOS, md={"campo": campo, "anterior": actual or "—"})
    await query.edit_message_text(f"{CAMPOS[campo]} actual: {actual or '—'}\nEscribe el nuevo valor:",
                                  reply_markup=teclado([[("⬅️ Mis datos", CB_MD_VER)]]))
    return MD_TEXTO


async def editar_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    md = context.user_data["md"]
    nuevo = limpiar(update.message.text)
    try:
        if not nuevo:
            raise cliente_service.error(422, "DATO_VACIO", f"El {CAMPOS[md['campo']].lower()} no puede quedar vacío")
        if md["campo"] == "telefono":
            nuevo = cliente_service.validar_telefono(nuevo)
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(f"{texto_error(e)}\nEscríbelo de nuevo:")
        return MD_TEXTO
    md["nuevo"] = nuevo
    await update.message.reply_text(f"Resumen del cambio:\n• {CAMPOS[md['campo']]}: {md['anterior']} → {nuevo}\n¿Confirmar?",
                                    reply_markup=teclado([[("✅ Confirmar", CB_MD_OK), ("✖️ Cancelar", CB_MD_NO)]]))
    return MD_CONFIRMAR


async def editar_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    md = context.user_data.pop("md", {})
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        usuario, _ = _cliente(db, update.effective_user.id)
        cliente_service.guardar_datos(db, usuario.id, **{md["campo"]: md["nuevo"]})
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "actualizar mis datos"), teclado([[("⬅️ Mis datos", CB_MD_VER)]]))
        return ConversationHandler.END
    finally:
        db.close()
    await query.edit_message_text(f"✅ {CAMPOS[md['campo']]} actualizado: {md['nuevo']}. Se usará en tus próximos pedidos.",
                                  reply_markup=teclado([[("⬅️ Mis datos", CB_MD_VER)]]))
    return ConversationHandler.END


async def editar_cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data.pop("md", None)
    context.user_data.pop("flujo", None)
    await update.callback_query.edit_message_text("No se hicieron cambios.", reply_markup=teclado([[("⬅️ Mis datos", CB_MD_VER)]]))
    return ConversationHandler.END


# ---------------------------------------------------------------- eliminar (AC-061, AC-096)

async def eliminar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        usuario, _ = _cliente(db, update.effective_user.id)
        if usuario is None:
            raise cliente_service.error(404, "SIN_DATOS", "No tenemos datos personales tuyos guardados")
        cliente_service.verificar_eliminable(db, usuario.id)  # CL-11: avisa antes de pedir confirmación
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(texto_error(e, "eliminar mis datos"), reply_markup=teclado([[("⬅️ Mis datos", CB_MD_VER)]]))
        return ConversationHandler.END
    finally:
        db.close()
    await query.edit_message_text(
        "🗑 Eliminar mis datos\nSe borrarán tu nombre, teléfono y dirección (Ley 1581 de 2012). Tus pedidos anteriores "
        "se conservan sin tus datos, solo para los reportes de las tiendas. Para pedir de nuevo tendrás que volver a "
        "ingresarlos. ¿Confirmar?",
        reply_markup=teclado([[("✅ Sí, eliminar", CB_MD_DELOK), ("✖️ Cancelar", CB_MD_VER)]]))
    return ConversationHandler.END


async def eliminar_ok(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    db = SessionLocal()
    try:
        usuario, _ = _cliente(db, update.effective_user.id)
        if usuario is None:
            raise cliente_service.error(404, "SIN_DATOS", "No tenemos datos personales tuyos guardados")
        info = cliente_service.eliminar_datos(db, usuario.id)
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(texto_error(e, "eliminar mis datos"), reply_markup=teclado([[("⬅️ Mis datos", CB_MD_VER)]]))
        return ConversationHandler.END
    finally:
        db.close()
    await query.edit_message_text(f"✅ Tus datos personales fueron eliminados. Se conservaron {info['pedidos_conservados']} "
                                  "pedido(s) sin tus datos para los reportes de las tiendas.")
    return ConversationHandler.END


# ================================================================ registro de handlers

def handlers_navegacion() -> list:
    return [
        CommandHandler("misdatos", mis_datos),
        CallbackQueryHandler(mis_datos, pattern=f"^{CB_MD_VER}$"),
        CallbackQueryHandler(eliminar, pattern=f"^{CB_MD_DEL}$"),
        CallbackQueryHandler(eliminar_ok, pattern=f"^{CB_MD_DELOK}$"),
    ]


def crear_conversaciones(application: Application, fallbacks, comunes: dict) -> list[ConversationHandler]:
    f_md = _FlujoActivo(FLUJO_MISDATOS)
    f_md.application = application
    return [ConversationHandler(
        entry_points=[CallbackQueryHandler(editar_inicio, pattern=PAT_MD_EDITAR)],
        states={
            MD_TEXTO: [MessageHandler(texto_en_flujo(f_md), editar_texto)],
            MD_CONFIRMAR: [CallbackQueryHandler(editar_confirmar, pattern=f"^{CB_MD_OK}$")],
        },
        fallbacks=[CallbackQueryHandler(editar_cancelar, pattern=f"^{CB_MD_NO}$"), *fallbacks()],
        name="misdatos", **comunes,
    )]

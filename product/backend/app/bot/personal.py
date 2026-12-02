"""Handlers del bot para el personal de la tienda (lote 5: HU-04, HU-05).

Administrador ("Mis tiendas > tienda > 👥 Personal"):
  * Invitar Empleado (eligiendo permisos) o Domiciliario: código de un solo uso, 24 h, compartible
    como enlace t.me/<bot>?start=inv_<codigo> o como código escrito (D-02).
  * Ver personal, editar permisos de un empleado (resumen + confirmación) y desactivar (AC-067).
Cualquier usuario: aceptar una invitación por enlace (/start inv_...), con /unirme <código> o con el
botón "🔑 Tengo un código de invitación".
"""
from telegram import Update
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes, ConversationHandler, MessageHandler,
)

from app.bot.comun import CB_MIS_TIENDAS, _FlujoActivo, cb_tienda, ids, responder, teclado, texto_en_flujo, texto_error
from app.db.session import SessionLocal
from app.models.tienda import DOMICILIARIO, EMPLEADO
from app.services import contexto_service, notificaciones_service, personal_service
from app.services.pedido_service import fecha_local
from app.services.personal_service import NOMBRE_PERMISO, PERMISOS_EMPLEADO, PREFIJO_ENLACE
from app.services.tienda_service import obtener_usuario_id

INV_PERMISOS, PERM_EDITAR, PERM_CONFIRMAR, UNIRSE_CODIGO = range(300, 304)
FLUJO_UNIRSE = "unirse"

PAT_PERSONAL = r"^conf_personal_(\d+)$"
PAT_PER_VER = r"^per_ver_(\d+)_(\d+)$"
PAT_PER_DES = r"^per_des_(\d+)_(\d+)$"
PAT_PER_DESOK = r"^per_desok_(\d+)_(\d+)$"
PAT_INVITAR = r"^inv_(emp|dom)_(\d+)$"
PAT_INV_TOG = r"^inv_tog_(perm_disponibilidad|perm_pedidos|perm_catalogo)$"
CB_INV_GENERAR = "inv_gen"
PAT_PERMISOS = r"^per_perm_(\d+)_(\d+)$"
PAT_PERM_TOG = r"^perm_tog_(perm_disponibilidad|perm_pedidos|perm_catalogo)$"
CB_PERM_GUARDAR, CB_PERM_OK, CB_PERM_NO = "perm_guardar", "perm_ok", "perm_no"
CB_TENGO_CODIGO = "inv_codigo"

CORTO = {"perm_disponibilidad": "Disponibilidad", "perm_pedidos": "Pedidos", "perm_catalogo": "Catálogo"}


def cb_personal(t) -> str:
    return f"conf_personal_{t}"


def _lista_permisos(datos: dict) -> str:
    return ", ".join(NOMBRE_PERMISO[p] for p in PERMISOS_EMPLEADO if datos.get(p)) or "ninguno"


def _teclado_toggles(prefijo: str, permisos: dict, final):
    filas = [[(("☑️ " if permisos.get(p) else "⬜ ") + NOMBRE_PERMISO[p], f"{prefijo}{p}")] for p in PERMISOS_EMPLEADO]
    return teclado([*filas, *final])


# ================================================================ personal (HU-04 / HU-05)

async def personal_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    (t,) = ids(PAT_PERSONAL, query.data)
    db = SessionLocal()
    try:
        lista = personal_service.listar_personal(db, t, obtener_usuario_id(db, update.effective_user.id))
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "personal"), teclado([[("⬅️ Mis tiendas", CB_MIS_TIENDAS)]]))
        return ConversationHandler.END
    finally:
        db.close()
    filas = [[(f"{'🟢' if p['activo'] else '⚫'} {p['nombre']} · {p['rol_nombre']}", f"per_ver_{t}_{p['rol_id']}")] for p in lista]
    texto = "👥 Personal de la tienda (🟢 activo · ⚫ desactivado)" if lista else "👥 Aún no tienes empleados ni domiciliarios."
    await query.edit_message_text(texto, reply_markup=teclado([
        [("➕ Invitar empleado", f"inv_emp_{t}"), ("➕ Invitar domiciliario", f"inv_dom_{t}")],
        *filas, [("⬅️ Volver al menú", cb_tienda(t))],
    ]))
    return ConversationHandler.END


async def personal_ver(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    t, rid = ids(PAT_PER_VER, query.data)
    db = SessionLocal()
    try:
        p = personal_service.ver_personal(db, t, obtener_usuario_id(db, update.effective_user.id), rid)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "ver personal"), teclado([[("⬅️ Personal", cb_personal(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    texto = f"👤 {p['nombre']}\n• Rol: {p['rol_nombre']}\n• Estado: {'Activo' if p['activo'] else 'Desactivado'}"
    if p["rol"] == EMPLEADO:
        texto += f"\n• Permisos: {_lista_permisos(p)}"
    if p["pedidos_asignados"]:
        texto += f"\n• Entregas asignadas en curso: {p['pedidos_asignados']}"
    if not p["activo"]:
        texto += "\nPara reactivarlo, envíale una nueva invitación."
    filas = []
    if p["activo"] and p["rol"] == EMPLEADO:
        filas.append([("🔐 Editar permisos", f"per_perm_{t}_{rid}")])
    if p["activo"]:
        filas.append([("🚫 Desactivar", f"per_des_{t}_{rid}")])
    await query.edit_message_text(texto, reply_markup=teclado([*filas, [("⬅️ Personal", cb_personal(t))]]))
    return ConversationHandler.END


async def personal_desactivar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """AC-067: resumen de la operación; solo se desactiva con confirmación explícita."""
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    t, rid = ids(PAT_PER_DES, query.data)
    db = SessionLocal()
    try:
        p = personal_service.ver_personal(db, t, obtener_usuario_id(db, update.effective_user.id), rid)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "desactivar personal"), teclado([[("⬅️ Personal", cb_personal(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    texto = (f"🚫 Desactivar a {p['nombre']} ({p['rol_nombre']})\n"
             "Efecto: pierde el acceso a esta tienda de inmediato. Su historial se conserva.")
    if p["pedidos_asignados"]:
        texto += (f"\nTiene {p['pedidos_asignados']} entrega(s) en curso: las que están Listo quedarán sin domiciliario "
                  "para reasignarlas; las ya despachadas las cierra la tienda.")
    await query.edit_message_text(texto + "\n¿Confirmar?", reply_markup=teclado([
        [("✅ Sí, desactivar", f"per_desok_{t}_{rid}"), ("✖️ Cancelar", f"per_ver_{t}_{rid}")]]))
    return ConversationHandler.END


async def personal_desactivar_ok(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t, rid = ids(PAT_PER_DESOK, query.data)
    db = SessionLocal()
    try:
        p = personal_service.desactivar(db, t, obtener_usuario_id(db, update.effective_user.id), rid)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "desactivar personal"), teclado([[("⬅️ Personal", cb_personal(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    texto = f"✅ {p['nombre']} fue desactivado y ya no tiene acceso a la tienda."
    if p["pedidos_liberados"]:
        texto += f"\n{p['pedidos_liberados']} pedido(s) Listo quedaron sin domiciliario: reasígnalos en 🧾 Pedidos."
    await query.edit_message_text(texto, reply_markup=teclado([[("⬅️ Personal", cb_personal(t))]]))
    return ConversationHandler.END


# ---------------------------------------------------------------- invitar (HU-04)

def _texto_invitacion(rol: str, permisos: dict) -> str:
    if rol == DOMICILIARIO:
        return ("➕ Invitar domiciliario\nPodrá ver y gestionar solo los pedidos que le asignes.\n"
                "Genera la invitación y compártela con la persona.")
    return (f"➕ Invitar empleado\nElige sus permisos (toca para activar o desactivar):\n"
            f"Permisos: {_lista_permisos(permisos)}")


async def invitar_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tipo, t = query.data.split("_")[1], int(query.data.split("_")[2])
    rol = EMPLEADO if tipo == "emp" else DOMICILIARIO
    db = SessionLocal()
    try:
        personal_service.listar_personal(db, t, obtener_usuario_id(db, update.effective_user.id))  # solo admin
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "invitar"), teclado([[("⬅️ Mis tiendas", CB_MIS_TIENDAS)]]))
        return ConversationHandler.END
    finally:
        db.close()
    permisos = {p: False for p in PERMISOS_EMPLEADO}
    context.user_data.update(tienda_id=t, invitacion={"rol": rol, "permisos": permisos})
    final = [[("✅ Generar invitación", CB_INV_GENERAR)], [("⬅️ Personal", cb_personal(t))]]
    markup = _teclado_toggles("inv_tog_", permisos, final) if rol == EMPLEADO else teclado(final)
    await query.edit_message_text(_texto_invitacion(rol, permisos), reply_markup=markup)
    return INV_PERMISOS


async def invitar_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    inv = context.user_data["invitacion"]
    if inv["rol"] != EMPLEADO:
        return INV_PERMISOS
    permiso = query.data[len("inv_tog_"):]
    inv["permisos"][permiso] = not inv["permisos"][permiso]
    t = context.user_data["tienda_id"]
    await query.edit_message_text(_texto_invitacion(inv["rol"], inv["permisos"]), reply_markup=_teclado_toggles(
        "inv_tog_", inv["permisos"], [[("✅ Generar invitación", CB_INV_GENERAR)], [("⬅️ Personal", cb_personal(t))]]))
    return INV_PERMISOS


async def invitar_generar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t = context.user_data["tienda_id"]
    inv = context.user_data.pop("invitacion", {})
    db = SessionLocal()
    try:
        nueva = personal_service.crear_invitacion(
            db, t, obtener_usuario_id(db, update.effective_user.id), inv.get("rol"), **inv.get("permisos", {}))
        codigo, vence = nueva.codigo, fecha_local(nueva.expira_en)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "generar invitación"), teclado([[("⬅️ Personal", cb_personal(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    enlace = f"https://t.me/{context.bot.username}?start={PREFIJO_ENLACE}{codigo}"
    rol = "Empleado" if inv.get("rol") == EMPLEADO else "Domiciliario"
    detalle = f"\nPermisos: {_lista_permisos(inv['permisos'])}" if inv.get("rol") == EMPLEADO else ""
    await query.edit_message_text(
        f"✅ Invitación para {rol} creada.{detalle}\n\n"
        f"Enlace: {enlace}\nCódigo: {codigo}\n\n"
        f"Comparte el enlace o el código (en el bot: «🔑 Tengo un código» o /unirme {codigo}).\n"
        f"Sirve una sola vez y vence el {vence}.",
        reply_markup=teclado([[("⬅️ Personal", cb_personal(t))]]))
    return ConversationHandler.END


# ---------------------------------------------------------------- permisos (HU-05)

async def permisos_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t, rid = ids(PAT_PERMISOS, query.data)
    db = SessionLocal()
    try:
        p = personal_service.ver_personal(db, t, obtener_usuario_id(db, update.effective_user.id), rid)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "permisos"), teclado([[("⬅️ Personal", cb_personal(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    actuales = {k: p[k] for k in PERMISOS_EMPLEADO}
    context.user_data.update(tienda_id=t, permisos_edit={"rid": rid, "nombre": p["nombre"], "antes": actuales,
                                                         "nuevos": dict(actuales)})
    await query.edit_message_text(f"🔐 Permisos de {p['nombre']} (toca para cambiar):", reply_markup=_teclado_toggles(
        "perm_tog_", actuales, [[("💾 Guardar", CB_PERM_GUARDAR)], [("⬅️ Volver", f"per_ver_{t}_{rid}")]]))
    return PERM_EDITAR


async def permisos_toggle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    ed = context.user_data["permisos_edit"]
    permiso = query.data[len("perm_tog_"):]
    ed["nuevos"][permiso] = not ed["nuevos"][permiso]
    t = context.user_data["tienda_id"]
    await query.edit_message_text(f"🔐 Permisos de {ed['nombre']} (toca para cambiar):", reply_markup=_teclado_toggles(
        "perm_tog_", ed["nuevos"], [[("💾 Guardar", CB_PERM_GUARDAR)], [("⬅️ Volver", f"per_ver_{t}_{ed['rid']}")]]))
    return PERM_EDITAR


async def permisos_resumen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    ed = context.user_data["permisos_edit"]
    lineas = [f"• {NOMBRE_PERMISO[p]}: {'Sí' if ed['antes'][p] else 'No'} → {'Sí' if ed['nuevos'][p] else 'No'}"
              for p in PERMISOS_EMPLEADO if ed["antes"][p] != ed["nuevos"][p]]
    if not lineas:
        await query.edit_message_text("No cambiaste ningún permiso.", reply_markup=teclado(
            [[("⬅️ Volver", f"per_ver_{context.user_data['tienda_id']}_{ed['rid']}")]]))
        return ConversationHandler.END
    await query.edit_message_text(f"Resumen de cambios para {ed['nombre']}:\n" + "\n".join(lineas) + "\n¿Confirmar?",
                                  reply_markup=teclado([[("✅ Confirmar", CB_PERM_OK), ("✖️ Cancelar", CB_PERM_NO)]]))
    return PERM_CONFIRMAR


async def permisos_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t = context.user_data["tienda_id"]
    ed = context.user_data.pop("permisos_edit", {})
    db = SessionLocal()
    try:
        p = personal_service.actualizar_permisos(db, t, obtener_usuario_id(db, update.effective_user.id), ed["rid"], ed["nuevos"])
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "actualizar permisos"), teclado([[("⬅️ Personal", cb_personal(t))]]))
        return ConversationHandler.END
    finally:
        db.close()
    await query.edit_message_text(f"✅ Permisos de {p['nombre']} actualizados: {_lista_permisos(p)}.\nAplican de inmediato.",
                                  reply_markup=teclado([[("⬅️ Personal", cb_personal(t))]]))
    return ConversationHandler.END


async def permisos_cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    ed = context.user_data.pop("permisos_edit", {})
    t = context.user_data.get("tienda_id")
    await query.edit_message_text("No se hicieron cambios.", reply_markup=teclado(
        [[("⬅️ Volver", f"per_ver_{t}_{ed['rid']}")]] if t and ed else [[("Mis tiendas", CB_MIS_TIENDAS)]]))
    return ConversationHandler.END


# ================================================================ aceptar invitación (cualquier usuario)

async def aceptar_codigo(update: Update, context: ContextTypes.DEFAULT_TYPE, codigo: str):
    """AC-010 / AC-012 / AC-065 / AC-066."""
    context.user_data.pop("flujo", None)
    usuario = {"id": update.effective_user.id, "first_name": update.effective_user.first_name}
    db = SessionLocal()
    try:
        info = personal_service.aceptar_invitacion(db, codigo, usuario)
        # HU-33: el rol recién aceptado queda como contexto activo.
        contexto_service.elegir_contexto(db, update.effective_user.id, info["rol"], info["tienda_id"])
    except Exception as e:  # noqa: BLE001
        await update.effective_message.reply_text(texto_error(e, "aceptar invitación"))
        return False
    finally:
        db.close()
    if info["rol"] == DOMICILIARIO:
        siguiente, filas = "Verás aquí los pedidos que te asignen: usa /entregas.", [[("🛵 Mis entregas", "ent_lista")]]
    else:
        permisos = ", ".join(info["permisos"]) or "ninguno por ahora (el administrador los asignará)"
        siguiente, filas = f"Permisos: {permisos}.", [[("🏪 Ir al menú de la tienda", f"tienda_{info['tienda_id']}")]]
    await update.effective_message.reply_text(
        f"✅ ¡Listo! Ahora eres {info['rol_nombre']} de «{info['tienda']}».\n{siguiente}", reply_markup=teclado(filas))
    await notificaciones_service.notificar_invitacion_aceptada(info, bot=context.bot)
    return True


async def unirse_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        await update.callback_query.answer()
    elif context.args:  # /unirme CODIGO
        await aceptar_codigo(update, context, context.args[0])
        return ConversationHandler.END
    context.user_data["flujo"] = FLUJO_UNIRSE
    await responder(update, "🔑 Escribe el código de invitación que te compartió el administrador:")
    return UNIRSE_CODIGO


async def unirse_codigo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if await aceptar_codigo(update, context, update.message.text):
        return ConversationHandler.END
    context.user_data["flujo"] = FLUJO_UNIRSE
    await update.message.reply_text("Revisa el código y escríbelo de nuevo, o usa /start para salir.")
    return UNIRSE_CODIGO


# ================================================================ registro de handlers

NAVEGACION = [
    (PAT_PERSONAL, personal_menu),
    (PAT_PER_VER, personal_ver),
    (PAT_PER_DES, personal_desactivar),
    (PAT_PER_DESOK, personal_desactivar_ok),
]


def handlers_navegacion() -> list:
    return [CallbackQueryHandler(fn, pattern=pat) for pat, fn in NAVEGACION]


def crear_conversaciones(application: Application, fallbacks, comunes: dict) -> list[ConversationHandler]:
    f_unirse = _FlujoActivo(FLUJO_UNIRSE)
    f_unirse.application = application
    invitar = ConversationHandler(
        entry_points=[CallbackQueryHandler(invitar_inicio, pattern=PAT_INVITAR)],
        states={INV_PERMISOS: [CallbackQueryHandler(invitar_toggle, pattern=PAT_INV_TOG),
                               CallbackQueryHandler(invitar_generar, pattern=f"^{CB_INV_GENERAR}$")]},
        fallbacks=fallbacks(), name="invitar", **comunes,
    )
    permisos = ConversationHandler(
        entry_points=[CallbackQueryHandler(permisos_inicio, pattern=PAT_PERMISOS)],
        states={
            PERM_EDITAR: [CallbackQueryHandler(permisos_toggle, pattern=PAT_PERM_TOG),
                          CallbackQueryHandler(permisos_resumen, pattern=f"^{CB_PERM_GUARDAR}$")],
            PERM_CONFIRMAR: [CallbackQueryHandler(permisos_confirmar, pattern=f"^{CB_PERM_OK}$")],
        },
        fallbacks=[CallbackQueryHandler(permisos_cancelar, pattern=f"^{CB_PERM_NO}$"), *fallbacks()],
        name="permisos", **comunes,
    )
    unirse = ConversationHandler(
        entry_points=[CallbackQueryHandler(unirse_inicio, pattern=f"^{CB_TENGO_CODIGO}$"),
                      CommandHandler("unirme", unirse_inicio)],
        states={UNIRSE_CODIGO: [MessageHandler(texto_en_flujo(f_unirse), unirse_codigo)]},
        fallbacks=fallbacks(), name="unirse", **comunes,
    )
    return [invitar, permisos, unirse]

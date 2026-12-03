"""Handlers del bot para el ciclo de vida del pedido (lote 4: HU-20 a HU-23, HU-27, HU-28).

Tienda (Administrador o Empleado con perm_pedidos): "Mis tiendas > tienda > 🧾 Pedidos".
  * Confirmar muestra resumen y pide confirmación (AC-088); descuenta existencias (AC-086).
  * Rechazar y cancelar piden motivo, muestran resumen y piden confirmación.
  * En transferencia se ve el comprobante y no se puede confirmar sin él (AC-079, AC-087).
Cliente: /mis_pedidos — lista, detalle con historial y cancelación solo en Registrado (AC-085).

Toda transición pasa por ``pedido_service.cambiar_estado`` (máquina de estados única, DD-01);
el bot solo decide qué botones mostrar a partir de ``transiciones_disponibles``.
"""
from telegram import Update
from telegram.ext import (
    Application, CallbackQueryHandler, CommandHandler, ContextTypes, ConversationHandler, MessageHandler,
)

from app.bot.comun import (
    CB_MIS_TIENDAS, _FlujoActivo, cb_tienda, ids, responder, teclado, texto_en_flujo, texto_error,
)
from app.db.session import SessionLocal
from app.models.pedido import (
    CANCELADO, CONFIRMADO, DESPACHADO, DOMICILIO, EN_PREPARACION, ENTREGADO, LISTO, RECHAZADO, REGISTRADO,
    TRANSFERENCIA,
)
from app.services import alertas_service, notificaciones_service, pedido_service
from app.services.catalogo_service import limpiar
from app.services.pedido_service import CLIENTE, NOMBRE_MODALIDAD, NOMBRE_PAGO, TIENDA, pesos
from app.services.tienda_service import obtener_usuario_id

PED_MOTIVO, PED_MOTIVO_CONFIRMAR = range(200, 202)
FLUJO_PEDIDO_MOTIVO = "pedido_motivo"

PAT_PEDIDOS = r"^conf_pedidos_(\d+)$"
PAT_PED_VER = r"^ped_ver_(\d+)_(\d+)$"
PAT_PED_CONF = r"^ped_conf_(\d+)_(\d+)$"
PAT_PED_APLICAR = r"^ped_(?:ok|set)_(\d+)_(\d+)_(CONFIRMADO|EN_PREPARACION|LISTO|DESPACHADO|ENTREGADO)$"
PAT_PED_ASIGNAR = r"^ped_asig_(\d+)_(\d+)$"
PAT_PED_ASIGNAR_A = r"^ped_asigd_(\d+)_(\d+)_(\d+)$"
PAT_PED_COMP = r"^ped_comp_(\d+)_(\d+)$"
PAT_PED_MOTIVO = r"^ped_mot_(\d+)_(\d+)_(RECHAZADO|CANCELADO)$"
CB_PED_MOT_OK, CB_PED_MOT_NO = "ped_motok", "ped_motno"

CB_CLI_PEDIDOS = "cli_peds"
PAT_CLI_VER = r"^cli_ped_(\d+)$"
PAT_CLI_CAN = r"^cli_can_(\d+)$"
PAT_CLI_CANOK = r"^cli_canok_(\d+)$"

EMOJI = {REGISTRADO: "🆕", CONFIRMADO: "✅", EN_PREPARACION: "👩‍🍳", LISTO: "📦", DESPACHADO: "🛵",
         ENTREGADO: "🤝", CANCELADO: "✖️", RECHAZADO: "⛔"}


def cb_pedidos(t) -> str:
    return f"conf_pedidos_{t}"


def cb_pedido(t, p) -> str:
    return f"ped_ver_{t}_{p}"


def _botones_accion(t, p, transiciones: list[str]) -> list[list[tuple[str, str]]]:
    """Un botón por transición válida para la tienda (sin asignación habilitada incluye Despachado, AC-052)."""
    acciones = {
        CONFIRMADO: ("✅ Confirmar", f"ped_conf_{t}_{p}"),
        RECHAZADO: ("⛔ Rechazar", f"ped_mot_{t}_{p}_RECHAZADO"),
        EN_PREPARACION: ("👩‍🍳 Pasar a En preparación", f"ped_set_{t}_{p}_EN_PREPARACION"),
        LISTO: ("📦 Marcar Listo", f"ped_set_{t}_{p}_LISTO"),
        DESPACHADO: ("🛵 Marcar Despachado", f"ped_set_{t}_{p}_DESPACHADO"),
        ENTREGADO: ("🤝 Marcar Entregado", f"ped_set_{t}_{p}_ENTREGADO"),
        CANCELADO: ("✖️ Cancelar pedido", f"ped_mot_{t}_{p}_CANCELADO"),
    }
    return [[acciones[d]] for d in transiciones if d in acciones]


def texto_pedido(d: dict, para_tienda: bool) -> str:
    lineas = [f"🧾 Pedido #{d['id']} · {EMOJI[d['estado']]} {d['estado_nombre']}", f"Fecha: {d['creado_en']}"]
    if para_tienda:
        lineas.append(f"Cliente: {d['cliente']['nombre']} · {d['cliente']['telefono']}")
    else:
        lineas.append(f"Tienda: {d['tienda']}")
    entrega = NOMBRE_MODALIDAD[d["modalidad"]]
    if d["modalidad"] == DOMICILIO:
        entrega += f": {d['direccion']} (zona {d['zona']})"
    lineas.append(f"Entrega: {entrega}")
    if d.get("domiciliario"):
        lineas.append(f"Domiciliario: {d['domiciliario']}")
    pago = NOMBRE_PAGO[d["medio_pago"]]
    if d["medio_pago"] == TRANSFERENCIA:
        pago += " · comprobante " + ("recibido ✅" if d["comprobante_file_id"] else "pendiente ⏳")
    lineas.append(f"Pago: {pago}")
    lineas += [f"• {i['cantidad']} × {i['nombre']} ({i['unidad']}) — {pesos(i['subtotal'])}" for i in d["items"]]
    lineas.append(f"Subtotal {pesos(d['subtotal'])} · Descuento {pesos(d['descuento'])} · Domicilio {pesos(d['costo_domicilio'])}")
    lineas.append(f"Total: {pesos(d['total'])}")
    if d["observaciones"]:
        lineas.append(f"Observaciones: {d['observaciones']}")
    if d["motivo"]:
        lineas.append(f"Motivo: {d['motivo']}")
    lineas.append("Historial:")
    lineas += [f"  · {h['estado']} — {h['fecha']}" + (f" ({h['motivo']})" if h["motivo"] else "") for h in d["historial"]]
    return "\n".join(lineas)


async def _error(update: Update, e: Exception, contexto: str, filas):
    await responder(update, texto_error(e, contexto), teclado(filas))
    return ConversationHandler.END


# ================================================================ tienda (HU-21 a HU-23)

async def pedidos_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    (t,) = ids(PAT_PEDIDOS, query.data)
    return await mostrar_pedidos_tienda(update, context, t)


async def mostrar_pedidos_tienda(update: Update, context: ContextTypes.DEFAULT_TYPE, t: int):
    """Pedidos activos de la tienda (desde el botón o desde un mensaje de texto). verificar_acceso en el servicio."""
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        uid = obtener_usuario_id(db, update.effective_user.id)
        lista = pedido_service.pedidos_de_tienda(db, t, uid)
    except Exception as e:  # noqa: BLE001
        return await _error(update, e, "pedidos de la tienda", [[("⬅️ Mis tiendas", CB_MIS_TIENDAS)]])
    finally:
        db.close()
    filas = []
    for p in lista:
        espera = " ⏳🧾" if p["estado"] == REGISTRADO and p["medio_pago"] == TRANSFERENCIA and not p["comprobante"] else ""
        filas.append([(f"{EMOJI[p['estado']]} #{p['id']} · {p['cliente']} · {pesos(p['total'])}{espera}", cb_pedido(t, p["id"]))])
    conteo = {}
    for p in lista:
        conteo[p["estado_nombre"]] = conteo.get(p["estado_nombre"], 0) + 1
    resumen = " · ".join(f"{k}: {v}" for k, v in conteo.items())
    texto = f"🧾 Pedidos activos\n{resumen}" if lista else "🧾 No hay pedidos activos por ahora."
    await responder(
        update, texto, teclado([*filas, [("🔄 Actualizar", cb_pedidos(t))], [("⬅️ Volver al menú", cb_tienda(t))]]))
    return ConversationHandler.END


async def pedido_ver(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    t, p = ids(PAT_PED_VER, query.data)
    db = SessionLocal()
    try:
        d = pedido_service.detalle_para_tienda(db, t, obtener_usuario_id(db, update.effective_user.id), p)
    except Exception as e:  # noqa: BLE001
        return await _error(update, e, "ver pedido", [[("⬅️ Pedidos", cb_pedidos(t))]])
    finally:
        db.close()
    texto = texto_pedido(d, para_tienda=True)
    if d["estado"] == REGISTRADO and d["medio_pago"] == TRANSFERENCIA and not d["comprobante_file_id"]:
        texto += "\n\n⏳ Esperando el comprobante del cliente: no se puede confirmar todavía."
    filas = _botones_accion(t, p, d["transiciones"])
    if d["puede_asignar"]:  # AC-051: asignar no cambia el estado
        filas.insert(0, [("🛵 Reasignar domiciliario" if d["domiciliario"] else "🛵 Asignar domiciliario", f"ped_asig_{t}_{p}")])
    elif d["estado"] == LISTO and d["modalidad"] == DOMICILIO and d["asignacion_habilitada"] and d["domiciliario"]:
        texto += "\n\n🛵 El domiciliario marcará Despachado y Entregado."
    if d["comprobante_file_id"]:
        filas.insert(0, [("🧾 Ver comprobante", f"ped_comp_{t}_{p}")])
    await query.edit_message_text(texto, reply_markup=teclado([*filas, [("⬅️ Pedidos", cb_pedidos(t))]]))
    return ConversationHandler.END


async def pedido_confirmar_resumen(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """AC-088: resumen antes de confirmar; solo se aplica con el botón de confirmación."""
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    t, p = ids(PAT_PED_CONF, query.data)
    db = SessionLocal()
    try:
        d = pedido_service.detalle_para_tienda(db, t, obtener_usuario_id(db, update.effective_user.id), p)
        pedido_service.validar_transicion(db, p, CONFIRMADO, TIENDA)
    except Exception as e:  # noqa: BLE001
        return await _error(update, e, "confirmar pedido", [[("👁 Ver pedido", cb_pedido(t, p))]])
    finally:
        db.close()
    if d["medio_pago"] == TRANSFERENCIA and not d["comprobante_file_id"]:
        await query.edit_message_text(
            f"❌ El pedido #{p} es por transferencia y el cliente aún no envía el comprobante: no se puede confirmar "
            "sin validarlo. Si no llega o no es válido, recházalo indicando el motivo.",
            reply_markup=teclado([[("⛔ Rechazar", f"ped_mot_{t}_{p}_RECHAZADO")], [("👁 Ver pedido", cb_pedido(t, p))]]))
        return ConversationHandler.END
    await query.edit_message_text(
        f"{texto_pedido(d, para_tienda=True)}\n\n¿Confirmar el pedido #{p}? Se descontarán las existencias y se avisará al cliente.",
        reply_markup=teclado([[("✅ Sí, confirmar", f"ped_ok_{t}_{p}_CONFIRMADO"), ("⬅️ Volver", cb_pedido(t, p))]]))
    return ConversationHandler.END


async def _aplicar(update: Update, context, t: int, p: int, destino: str, motivo: str | None = None):
    db = SessionLocal()
    try:
        info = pedido_service.cambiar_estado(
            db, p, destino, TIENDA, obtener_usuario_id(db, update.effective_user.id), motivo=motivo, tienda_id=t)
        alertas = alertas_service.tomar(db)
    except Exception as e:  # noqa: BLE001
        return await _error(update, e, "cambiar estado del pedido",
                            [[("👁 Ver pedido", cb_pedido(t, p))], [("⬅️ Pedidos", cb_pedidos(t))]])
    finally:
        db.close()
    texto = f"✅ Pedido #{p}: {pedido_service.NOMBRE_ESTADO[info['estado_anterior']]} → {pedido_service.NOMBRE_ESTADO[destino]}."
    if motivo:
        texto += f"\nMotivo: {motivo}"
    if destino == CONFIRMADO:
        texto += "\nSe descontaron las existencias."
    if destino == CANCELADO and info["estado_anterior"] != REGISTRADO:
        texto += "\nSe reintegraron las existencias."
    texto += "\nSe avisó al cliente."
    await responder(update, texto, teclado([[("👁 Ver pedido", cb_pedido(t, p))], [("⬅️ Pedidos", cb_pedidos(t))]]))
    await notificaciones_service.notificar_cambio_estado(info, bot=context.bot)  # HU-27
    await notificaciones_service.notificar_alertas(alertas, bot=context.bot)     # HU-11
    return ConversationHandler.END


async def pedido_aplicar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data.pop("flujo", None)
    t, p, destino = update.callback_query.data.split("_", 2)[2].split("_", 2)
    return await _aplicar(update, context, int(t), int(p), destino)


async def pedido_comprobante(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """El empleado ve la foto del comprobante para validarlo (AC-079, AC-087)."""
    query = update.callback_query
    await query.answer()
    t, p = ids(PAT_PED_COMP, query.data)
    db = SessionLocal()
    try:
        d = pedido_service.detalle_para_tienda(db, t, obtener_usuario_id(db, update.effective_user.id), p)
    except Exception as e:  # noqa: BLE001
        return await _error(update, e, "ver comprobante", [[("⬅️ Pedidos", cb_pedidos(t))]])
    finally:
        db.close()
    if not d["comprobante_file_id"]:
        await query.edit_message_text(f"El pedido #{p} no tiene comprobante.",
                                      reply_markup=teclado([[("👁 Ver pedido", cb_pedido(t, p))]]))
        return ConversationHandler.END
    filas = [[("👁 Ver pedido", cb_pedido(t, p))]]
    if d["estado"] == REGISTRADO:
        filas.insert(0, [("✅ Es válido: confirmar", f"ped_conf_{t}_{p}"), ("⛔ No es válido: rechazar", f"ped_mot_{t}_{p}_RECHAZADO")])
    await context.bot.send_photo(
        chat_id=update.effective_chat.id, photo=d["comprobante_file_id"],
        caption=f"🧾 Comprobante del pedido #{p} · {d['cliente']['nombre']} · Total {pesos(d['total'])}",
        reply_markup=teclado(filas))
    return ConversationHandler.END


# ---------------------------------------------------------------- asignar domiciliario (HU-25)

async def pedido_asignar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """AC-093: solo se listan domiciliarios activos de la tienda."""
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    t, p = ids(PAT_PED_ASIGNAR, query.data)
    db = SessionLocal()
    try:
        uid = obtener_usuario_id(db, update.effective_user.id)
        d = pedido_service.detalle_para_tienda(db, t, uid, p)
        domiciliarios = pedido_service.domiciliarios_disponibles(db, t, uid)
    except Exception as e:  # noqa: BLE001
        return await _error(update, e, "asignar domiciliario", [[("⬅️ Pedidos", cb_pedidos(t))]])
    finally:
        db.close()
    if not d["puede_asignar"]:
        await query.edit_message_text(
            f"No se puede asignar domiciliario: el pedido #{p} está {d['estado_nombre']}"
            + ("" if d["asignacion_habilitada"] else " y la asignación no está habilitada") + ".",
            reply_markup=teclado([[("👁 Ver pedido", cb_pedido(t, p))]]))
        return ConversationHandler.END
    if not domiciliarios:
        await query.edit_message_text(
            "No hay domiciliarios activos en la tienda. El administrador puede invitar uno en 👥 Personal.",
            reply_markup=teclado([[("👁 Ver pedido", cb_pedido(t, p))]]))
        return ConversationHandler.END
    filas = [[(("✓ " if x["nombre"] == d["domiciliario"] else "") + f"🛵 {x['nombre']}", f"ped_asigd_{t}_{p}_{x['usuario_id']}")]
             for x in domiciliarios]
    await query.edit_message_text(f"¿A quién asignas el pedido #{p} ({d['direccion']})?",
                                  reply_markup=teclado([*filas, [("👁 Ver pedido", cb_pedido(t, p))]]))
    return ConversationHandler.END


async def pedido_asignar_a(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t, p, domiciliario_id = ids(PAT_PED_ASIGNAR_A, query.data)
    db = SessionLocal()
    try:
        info = pedido_service.asignar_domiciliario(db, t, obtener_usuario_id(db, update.effective_user.id), p, domiciliario_id)
    except Exception as e:  # noqa: BLE001
        return await _error(update, e, "asignar domiciliario", [[("👁 Ver pedido", cb_pedido(t, p))]])
    finally:
        db.close()
    await query.edit_message_text(
        f"✅ Pedido #{p} asignado a {info['domiciliario_nombre']}. Sigue en estado {info['estado_nombre']}; "
        "le enviamos el detalle de la entrega.",
        reply_markup=teclado([[("👁 Ver pedido", cb_pedido(t, p))], [("⬅️ Pedidos", cb_pedidos(t))]]))
    await notificaciones_service.notificar_asignacion(info, bot=context.bot)  # AC-058
    return ConversationHandler.END


# ---------------------------------------------------------------- rechazar / cancelar con motivo

async def pedido_motivo_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t, p, destino = query.data.split("_", 2)[2].split("_", 2)
    t, p = int(t), int(p)
    db = SessionLocal()
    try:
        d = pedido_service.detalle_para_tienda(db, t, obtener_usuario_id(db, update.effective_user.id), p)
        pedido_service.validar_transicion(db, p, destino, TIENDA)  # AC-091: avisa antes de pedir motivo
    except Exception as e:  # noqa: BLE001
        return await _error(update, e, "motivo de pedido", [[("👁 Ver pedido", cb_pedido(t, p))], [("⬅️ Pedidos", cb_pedidos(t))]])
    finally:
        db.close()
    context.user_data.update(tienda_id=t, flujo=FLUJO_PEDIDO_MOTIVO,
                             ped_mot={"p": p, "destino": destino, "cliente": d["cliente"]["nombre"], "total": d["total"],
                                      "estado": d["estado"]})
    accion = "del rechazo" if destino == RECHAZADO else "de la cancelación"
    extra = "\nSe reintegrarán las existencias descontadas." if destino == CANCELADO and d["estado"] != REGISTRADO else ""
    await responder(update, f"Pedido #{p}: escribe el motivo {accion} (se enviará al cliente).{extra}",
                    teclado([[("⬅️ Volver", cb_pedido(t, p))]]))
    return PED_MOTIVO


async def pedido_motivo_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    datos = context.user_data["ped_mot"]
    motivo = limpiar(update.message.text)
    if not motivo:
        await update.message.reply_text("El motivo es obligatorio. Escríbelo:")
        return PED_MOTIVO
    datos["motivo"] = motivo
    accion = "⛔ Rechazar" if datos["destino"] == RECHAZADO else "✖️ Cancelar"
    await update.message.reply_text(
        f"{accion} el pedido #{datos['p']}\n• Cliente: {datos['cliente']}\n• Total: {pesos(datos['total'])}\n"
        f"• Motivo: {motivo}\n¿Confirmar?",
        reply_markup=teclado([[("✅ Confirmar", CB_PED_MOT_OK), ("✖️ No", CB_PED_MOT_NO)]]))
    return PED_MOTIVO_CONFIRMAR


async def pedido_motivo_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    datos = context.user_data.pop("ped_mot", {})
    context.user_data.pop("flujo", None)
    return await _aplicar(update, context, context.user_data["tienda_id"], datos["p"], datos["destino"], datos.get("motivo"))


async def pedido_motivo_cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    datos = context.user_data.pop("ped_mot", {})
    context.user_data.pop("flujo", None)
    t = context.user_data.get("tienda_id")
    await update.callback_query.edit_message_text(
        "No se hicieron cambios.",
        reply_markup=teclado([[("👁 Ver pedido", cb_pedido(t, datos["p"]))]] if t and datos else [[("Mis tiendas", CB_MIS_TIENDAS)]]))
    return ConversationHandler.END


# ================================================================ cliente (HU-20)

async def mis_pedidos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """AC-043: estado actual de sus pedidos; el detalle muestra el histórico de estados."""
    if update.callback_query:
        await update.callback_query.answer()
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        lista = pedido_service.pedidos_de_cliente(db, update.effective_user.id)
    finally:
        db.close()
    if not lista:
        await responder(update, "Aún no tienes pedidos. Usa /catalogo para hacer uno.")
        return ConversationHandler.END
    filas = [[(f"{EMOJI[p['estado']]} #{p['id']} · {p['tienda']} · {p['estado_nombre']}", f"cli_ped_{p['id']}")] for p in lista]
    await responder(update, "📦 Tus pedidos (los más recientes primero):", teclado(filas))
    return ConversationHandler.END


async def cliente_ver(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    (p,) = ids(PAT_CLI_VER, query.data)
    db = SessionLocal()
    try:
        d = pedido_service.detalle_para_cliente(db, update.effective_user.id, p)
    except Exception as e:  # noqa: BLE001
        return await _error(update, e, "ver mi pedido", [[("⬅️ Mis pedidos", CB_CLI_PEDIDOS)]])
    finally:
        db.close()
    filas = [[("✖️ Cancelar pedido", f"cli_can_{p}")]] if d["puede_cancelar"] else []
    await query.edit_message_text(texto_pedido(d, para_tienda=False),
                                  reply_markup=teclado([*filas, [("⬅️ Mis pedidos", CB_CLI_PEDIDOS)]]))
    return ConversationHandler.END


async def cliente_cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    (p,) = ids(PAT_CLI_CAN, query.data)
    db = SessionLocal()
    try:
        d = pedido_service.detalle_para_cliente(db, update.effective_user.id, p)
        pedido_service.validar_transicion(db, p, CANCELADO, CLIENTE)  # AC-085
    except Exception as e:  # noqa: BLE001
        return await _error(update, e, "cancelar mi pedido", [[("👁 Ver pedido", f"cli_ped_{p}")], [("⬅️ Mis pedidos", CB_CLI_PEDIDOS)]])
    finally:
        db.close()
    await query.edit_message_text(
        f"¿Seguro que quieres cancelar el pedido #{p} de «{d['tienda']}» por {pesos(d['total'])}?",
        reply_markup=teclado([[("✅ Sí, cancelar", f"cli_canok_{p}"), ("✖️ No", f"cli_ped_{p}")]]))
    return ConversationHandler.END


async def cliente_cancelar_ok(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    (p,) = ids(PAT_CLI_CANOK, query.data)
    db = SessionLocal()
    try:
        info = pedido_service.cambiar_estado(db, p, CANCELADO, CLIENTE, obtener_usuario_id(db, update.effective_user.id))
    except Exception as e:  # noqa: BLE001
        return await _error(update, e, "cancelar mi pedido", [[("👁 Ver pedido", f"cli_ped_{p}")], [("⬅️ Mis pedidos", CB_CLI_PEDIDOS)]])
    finally:
        db.close()
    await query.edit_message_text(f"✅ Cancelaste el pedido #{p}. Le avisamos a la tienda.",
                                  reply_markup=teclado([[("⬅️ Mis pedidos", CB_CLI_PEDIDOS)]]))
    await notificaciones_service.notificar_cambio_estado(info, bot=context.bot)  # HU-28
    return ConversationHandler.END


# ================================================================ registro de handlers

NAVEGACION = [
    (PAT_PEDIDOS, pedidos_menu),
    (PAT_PED_VER, pedido_ver),
    (PAT_PED_CONF, pedido_confirmar_resumen),
    (PAT_PED_APLICAR, pedido_aplicar),
    (PAT_PED_COMP, pedido_comprobante),
    (PAT_PED_ASIGNAR, pedido_asignar),
    (PAT_PED_ASIGNAR_A, pedido_asignar_a),
    (f"^{CB_CLI_PEDIDOS}$", mis_pedidos),
    (PAT_CLI_VER, cliente_ver),
    (PAT_CLI_CAN, cliente_cancelar),
    (PAT_CLI_CANOK, cliente_cancelar_ok),
]


def handlers_navegacion() -> list:
    return [CommandHandler("mis_pedidos", mis_pedidos), *[CallbackQueryHandler(fn, pattern=pat) for pat, fn in NAVEGACION]]


def crear_conversaciones(application: Application, fallbacks, comunes: dict) -> list[ConversationHandler]:
    f_motivo = _FlujoActivo(FLUJO_PEDIDO_MOTIVO)
    f_motivo.application = application
    motivo = ConversationHandler(
        entry_points=[CallbackQueryHandler(pedido_motivo_inicio, pattern=PAT_PED_MOTIVO)],
        states={
            PED_MOTIVO: [MessageHandler(texto_en_flujo(f_motivo), pedido_motivo_texto)],
            PED_MOTIVO_CONFIRMAR: [CallbackQueryHandler(pedido_motivo_confirmar, pattern=f"^{CB_PED_MOT_OK}$")],
        },
        fallbacks=[CallbackQueryHandler(pedido_motivo_cancelar, pattern=f"^{CB_PED_MOT_NO}$"), *fallbacks()],
        name="pedido_motivo", **comunes,
    )
    return [motivo]

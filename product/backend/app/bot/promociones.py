"""Handlers del bot para promociones (lote 6: HU-12, HU-13). Solo el Administrador.

"Mis tiendas > tienda > 🏷 Promociones":
  * Crear: tipo (porcentaje o precio especial) → producto o categoría → valor → vigencia →
    condiciones opcionales (cantidad mínima o valor mínimo del pedido) → resumen y confirmación.
  * Ver, editar valor / vigencia / condiciones (AC-031) y desactivar con resumen y confirmación (AC-073).
Las reglas (AC-072) las valida ``promociones_service``; el bot muestra solo ``message``.
"""
from telegram import Update
from telegram.ext import Application, CallbackQueryHandler, ContextTypes, ConversationHandler, MessageHandler

from app.bot.comun import CB_MIS_TIENDAS, _FlujoActivo, cb_tienda, ids, parse_entero, responder, teclado, texto_en_flujo, texto_error
from app.db.session import SessionLocal
from app.models.promocion import PORCENTAJE, PRECIO_ESPECIAL
from app.services import promociones_service as promo_srv
from app.services.catalogo_service import listar_categorias
from app.services.promociones_service import pesos
from app.services.reportes_service import parse_rango
from app.services.tienda_service import obtener_usuario_id
from app.models.catalogo import Producto

(PR_TIPO, PR_ALCANCE, PR_OBJETIVO, PR_VALOR, PR_VIGENCIA, PR_COND, PR_COND_VALOR, PR_CONFIRMAR,
 PE_TEXTO, PE_COND, PE_COND_VALOR) = range(400, 411)
FLUJO_PROMO, FLUJO_PROMO_EDICION = "promocion", "promocion_edicion"

PAT_PROMOS = r"^conf_promos_(\d+)$"
PAT_PROMO_VER = r"^promo_ver_(\d+)_(\d+)$"
PAT_PROMO_DES = r"^promo_des_(\d+)_(\d+)$"
PAT_PROMO_DESOK = r"^promo_desok_(\d+)_(\d+)$"
PAT_PROMO_NUEVA = r"^promo_nueva_(\d+)$"
PAT_PR_TIPO = r"^pr_tipo_(PORCENTAJE|PRECIO_ESPECIAL)$"
PAT_PR_ALCANCE = r"^pr_alc_(PRODUCTO|CATEGORIA)$"
PAT_PR_OBJETIVO = r"^pr_obj_(\d+)$"
PAT_PR_COND = r"^pr_cond_(NO|CANT|VALOR)$"
CB_PR_OK, CB_PR_NO = "pr_ok", "pr_no"
PAT_PROMO_EDITAR = r"^promo_ed_(\d+)_(\d+)_(valor|vigencia|condiciones)$"
PAT_PE_COND = r"^pe2_cond_(NO|CANT|VALOR)$"

EMOJI = {"VIGENTE": "🟢", "PROGRAMADA": "🕒", "VENCIDA": "⚪", "INACTIVA": "⚫"}
NOMBRE_ESTADO = {"VIGENTE": "Vigente", "PROGRAMADA": "Programada", "VENCIDA": "Vencida", "INACTIVA": "Desactivada"}
AYUDA_VIGENCIA = "Escribe la vigencia así: 01/12/2026 - 31/12/2026 (o una sola fecha para un día)."


def cb_promos(t) -> str:
    return f"conf_promos_{t}"


def _volver(t):
    return [("⬅️ Promociones", cb_promos(t))]


def _texto_condiciones(cantidad, valor) -> str:
    partes = []
    if cantidad:
        partes.append(f"cantidad mínima {cantidad}")
    if valor:
        partes.append(f"pedido mínimo {pesos(valor)}")
    return ", ".join(partes) or "ninguna"


def _texto_valor(tipo, valor) -> str:
    return f"{valor}% de descuento" if tipo == PORCENTAJE else f"precio especial {pesos(valor)}"


def _validar_parcial(tipo, valor=1, inicio=None, fin=None, cantidad=None, minimo=None):
    """Valida un paso con las mismas reglas del servicio (AC-072) usando valores neutros en lo demás."""
    hoy = promo_srv.hoy()
    promo_srv.validar_datos(tipo, valor, inicio or hoy, fin or inicio or hoy, cantidad, minimo)


# ================================================================ lista, detalle y desactivar

async def promos_menu(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    (t,) = ids(PAT_PROMOS, query.data)
    db = SessionLocal()
    try:
        lista = promo_srv.listar_promociones(db, t, obtener_usuario_id(db, update.effective_user.id))
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "promociones"), teclado([[("⬅️ Mis tiendas", CB_MIS_TIENDAS)]]))
        return ConversationHandler.END
    finally:
        db.close()
    filas = [[(f"{EMOJI[p['estado']]} {p['descripcion']} · {p['objetivo']}", f"promo_ver_{t}_{p['id']}")] for p in lista]
    texto = ("🏷 Promociones (🟢 vigente · 🕒 programada · ⚪ vencida · ⚫ desactivada)\n"
             "Si a un producto le aplican varias, el cliente recibe solo la de mayor beneficio.")
    if not lista:
        texto = "🏷 Aún no tienes promociones."
    await query.edit_message_text(texto, reply_markup=teclado([[("➕ Nueva promoción", f"promo_nueva_{t}")], *filas,
                                                                [("⬅️ Volver al menú", cb_tienda(t))]]))
    return ConversationHandler.END


def _texto_promo(p: dict) -> str:
    return (f"🏷 {p['descripcion']}\n• Aplica a: {p['objetivo']}\n• Vigencia: {p['inicio']:%d/%m/%Y} – {p['fin']:%d/%m/%Y}\n"
            f"• Condiciones: {_texto_condiciones(p['cantidad_minima'], p['valor_minimo_pedido'])}\n"
            f"• Estado: {NOMBRE_ESTADO[p['estado']]}")


async def promo_ver(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    t, pid = ids(PAT_PROMO_VER, query.data)
    db = SessionLocal()
    try:
        p = promo_srv.ver_promocion(db, t, obtener_usuario_id(db, update.effective_user.id), pid)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "ver promoción"), teclado([_volver(t)]))
        return ConversationHandler.END
    finally:
        db.close()
    filas = []
    if p["activa"]:
        filas = [[("✏️ Valor", f"promo_ed_{t}_{pid}_valor"), ("📅 Vigencia", f"promo_ed_{t}_{pid}_vigencia")],
                 [("⚙️ Condiciones", f"promo_ed_{t}_{pid}_condiciones")], [("🚫 Desactivar", f"promo_des_{t}_{pid}")]]
    await query.edit_message_text(_texto_promo(p), reply_markup=teclado([*filas, _volver(t)]))
    return ConversationHandler.END


async def promo_desactivar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """AC-073: resumen; solo se desactiva con confirmación explícita."""
    query = update.callback_query
    await query.answer()
    t, pid = ids(PAT_PROMO_DES, query.data)
    db = SessionLocal()
    try:
        p = promo_srv.ver_promocion(db, t, obtener_usuario_id(db, update.effective_user.id), pid)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "desactivar promoción"), teclado([_volver(t)]))
        return ConversationHandler.END
    finally:
        db.close()
    await query.edit_message_text(
        f"🚫 Desactivar promoción\n{_texto_promo(p)}\n\nEfecto: deja de aplicarse de inmediato en el catálogo, los "
        "carritos y los pedidos nuevos. ¿Confirmar?",
        reply_markup=teclado([[("✅ Sí, desactivar", f"promo_desok_{t}_{pid}"), ("✖️ Cancelar", f"promo_ver_{t}_{pid}")]]))
    return ConversationHandler.END


async def promo_desactivar_ok(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t, pid = ids(PAT_PROMO_DESOK, query.data)
    db = SessionLocal()
    try:
        p = promo_srv.desactivar_promocion(db, t, obtener_usuario_id(db, update.effective_user.id), pid)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "desactivar promoción"), teclado([_volver(t)]))
        return ConversationHandler.END
    finally:
        db.close()
    await query.edit_message_text(f"✅ Promoción «{p['descripcion']}» desactivada.", reply_markup=teclado([_volver(t)]))
    return ConversationHandler.END


# ================================================================ crear (HU-12)

async def nueva_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    (t,) = ids(PAT_PROMO_NUEVA, query.data)
    db = SessionLocal()
    try:
        promo_srv.listar_promociones(db, t, obtener_usuario_id(db, update.effective_user.id))  # solo admin
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "nueva promoción"), teclado([[("⬅️ Mis tiendas", CB_MIS_TIENDAS)]]))
        return ConversationHandler.END
    finally:
        db.close()
    context.user_data.update(tienda_id=t, flujo=FLUJO_PROMO, promo={})
    await query.edit_message_text("🏷 Nueva promoción · ¿Qué tipo de descuento?", reply_markup=teclado([
        [("% Porcentaje", "pr_tipo_PORCENTAJE"), ("💲 Precio especial", "pr_tipo_PRECIO_ESPECIAL")], _volver(t)]))
    return PR_TIPO


async def nueva_tipo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data["promo"]["tipo"] = query.data.split("_", 2)[2]
    await query.edit_message_text("¿A qué aplica?", reply_markup=teclado([
        [("🛒 Un producto", "pr_alc_PRODUCTO"), ("📂 Una categoría", "pr_alc_CATEGORIA")],
        _volver(context.user_data["tienda_id"])]))
    return PR_ALCANCE


async def nueva_alcance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t = context.user_data["tienda_id"]
    alcance = query.data.split("_", 2)[2]
    db = SessionLocal()
    try:
        if alcance == "PRODUCTO":
            opciones = [(p.id, f"{p.nombre} ({p.unidad}) · {pesos(p.precio)}") for p in db.query(Producto).filter(
                Producto.tienda_id == t, Producto.activo == True).order_by(Producto.nombre).all()]  # noqa: E712
        else:
            opciones = [(c.id, c.nombre) for c in listar_categorias(db, t)]
    finally:
        db.close()
    if not opciones:
        await query.edit_message_text("No hay productos o categorías para elegir. Créalos primero.", reply_markup=teclado([_volver(t)]))
        return ConversationHandler.END
    context.user_data["promo"]["alcance"] = alcance
    context.user_data["promo"]["opciones"] = dict(opciones)
    await query.edit_message_text(f"Elige {'el producto' if alcance == 'PRODUCTO' else 'la categoría'}:",
                                  reply_markup=teclado([*[[(n, f"pr_obj_{i}")] for i, n in opciones], _volver(t)]))
    return PR_OBJETIVO


async def nueva_objetivo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    (oid,) = ids(PAT_PR_OBJETIVO, query.data)
    promo = context.user_data["promo"]
    promo["objetivo_id"], promo["objetivo"] = oid, promo["opciones"].get(oid, "")
    pregunta = ("Escribe el porcentaje de descuento (1 a 100):" if promo["tipo"] == PORCENTAJE
                else "Escribe el precio especial en pesos (ej: 3500):")
    await query.edit_message_text(pregunta, reply_markup=teclado([_volver(context.user_data["tienda_id"])]))
    return PR_VALOR


async def nueva_valor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    promo = context.user_data["promo"]
    valor = parse_entero(update.message.text)
    try:
        if valor is None:
            raise promo_srv.error(422, "VALOR_INVALIDO", "Escribe solo un número entero")
        _validar_parcial(promo["tipo"], valor)                       # AC-072: porcentaje 1-100
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(f"{texto_error(e)}\nEscríbelo de nuevo:")
        return PR_VALOR
    promo["valor"] = valor
    await update.message.reply_text(f"📅 {AYUDA_VIGENCIA}")
    return PR_VIGENCIA


async def nueva_vigencia(update: Update, context: ContextTypes.DEFAULT_TYPE):
    promo = context.user_data["promo"]
    try:
        inicio, fin = parse_rango(update.message.text)
        _validar_parcial(promo["tipo"], promo["valor"], inicio, fin)  # AC-072: fin >= inicio
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(f"{texto_error(e)}\n{AYUDA_VIGENCIA}")
        return PR_VIGENCIA
    promo["inicio"], promo["fin"] = inicio, fin
    await update.message.reply_text("¿Agregas una condición? (si no se cumple, no se aplica el descuento)", reply_markup=teclado([
        [("Sin condiciones", "pr_cond_NO")], [("Cantidad mínima del producto", "pr_cond_CANT")],
        [("Valor mínimo del pedido", "pr_cond_VALOR")]]))
    return PR_COND


async def _resumen_nueva(update: Update, context):
    promo = context.user_data["promo"]
    texto = (f"Resumen de la promoción:\n• Tipo: {_texto_valor(promo['tipo'], promo['valor'])}\n"
             f"• Aplica a: {'producto' if promo['alcance'] == 'PRODUCTO' else 'categoría'} {promo['objetivo']}\n"
             f"• Vigencia: {promo['inicio']:%d/%m/%Y} – {promo['fin']:%d/%m/%Y}\n"
             f"• Condiciones: {_texto_condiciones(promo.get('cantidad_minima'), promo.get('valor_minimo_pedido'))}\n¿Crear?")
    await responder(update, texto, teclado([[("✅ Crear", CB_PR_OK), ("✖️ Cancelar", CB_PR_NO)]]))
    return PR_CONFIRMAR


async def nueva_condicion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    opcion = query.data.split("_", 2)[2]
    promo = context.user_data["promo"]
    promo.pop("cantidad_minima", None)
    promo.pop("valor_minimo_pedido", None)
    if opcion == "NO":
        return await _resumen_nueva(update, context)
    promo["condicion"] = opcion
    await query.edit_message_text("Escribe la cantidad mínima (ej: 3):" if opcion == "CANT"
                                  else "Escribe el valor mínimo del pedido en pesos (ej: 30000):")
    return PR_COND_VALOR


async def nueva_condicion_valor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    promo = context.user_data["promo"]
    n = parse_entero(update.message.text)
    campo = "cantidad_minima" if promo["condicion"] == "CANT" else "valor_minimo_pedido"
    try:
        if n is None:
            raise promo_srv.error(422, "CONDICION_INVALIDA", "Escribe solo un número entero")
        _validar_parcial(promo["tipo"], promo["valor"], **({"cantidad": n} if campo == "cantidad_minima" else {"minimo": n}))
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(f"{texto_error(e)}\nEscríbelo de nuevo:")
        return PR_COND_VALOR
    promo[campo] = n
    return await _resumen_nueva(update, context)


async def nueva_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t = context.user_data["tienda_id"]
    promo = context.user_data.pop("promo", {})
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        alcance = {"producto_id": promo["objetivo_id"]} if promo["alcance"] == "PRODUCTO" else {"categoria_id": promo["objetivo_id"]}
        creada = promo_srv.crear_promocion(
            db, t, obtener_usuario_id(db, update.effective_user.id), promo["tipo"], promo["valor"], promo["inicio"],
            promo["fin"], cantidad_minima=promo.get("cantidad_minima"),
            valor_minimo_pedido=promo.get("valor_minimo_pedido"), **alcance)
        pid, estado = creada.id, promo_srv.estado(creada, promo_srv.hoy())
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "crear promoción"), teclado([_volver(t)]))
        return ConversationHandler.END
    finally:
        db.close()
    aviso = "Ya se está aplicando." if estado == "VIGENTE" else "Se aplicará automáticamente desde su fecha de inicio."
    await query.edit_message_text(f"✅ Promoción creada. {aviso}",
                                  reply_markup=teclado([[("👁 Ver promoción", f"promo_ver_{t}_{pid}")], _volver(t)]))
    return ConversationHandler.END


async def nueva_cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("promo", None)
    context.user_data.pop("flujo", None)
    t = context.user_data.get("tienda_id")
    await query.edit_message_text("Promoción descartada. No se guardó nada.",
                                  reply_markup=teclado([_volver(t)] if t else [[("Mis tiendas", CB_MIS_TIENDAS)]]))
    return ConversationHandler.END


# ================================================================ editar (HU-13)

async def editar_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    t, pid, campo = query.data.split("_", 2)[2].split("_", 2)
    t, pid = int(t), int(pid)
    db = SessionLocal()
    try:
        p = promo_srv.ver_promocion(db, t, obtener_usuario_id(db, update.effective_user.id), pid)
    except Exception as e:  # noqa: BLE001
        await responder(update, texto_error(e, "editar promoción"), teclado([_volver(t)]))
        return ConversationHandler.END
    finally:
        db.close()
    if not p["activa"]:
        await query.edit_message_text("La promoción está desactivada.", reply_markup=teclado([_volver(t)]))
        return ConversationHandler.END
    context.user_data.update(tienda_id=t, flujo=FLUJO_PROMO_EDICION, promo_ed={"id": pid, "campo": campo, "tipo": p["tipo"]})
    volver = teclado([[("⬅️ Volver", f"promo_ver_{t}_{pid}")]])
    if campo == "valor":
        actual = _texto_valor(p["tipo"], p["valor"])
        await query.edit_message_text(f"Actual: {actual}\nEscribe el nuevo {'porcentaje (1 a 100)' if p['tipo'] == PORCENTAJE else 'precio especial'}:",
                                      reply_markup=volver)
        return PE_TEXTO
    if campo == "vigencia":
        await query.edit_message_text(f"Actual: {p['inicio']:%d/%m/%Y} – {p['fin']:%d/%m/%Y}\n{AYUDA_VIGENCIA}", reply_markup=volver)
        return PE_TEXTO
    await query.edit_message_text(
        f"Condiciones actuales: {_texto_condiciones(p['cantidad_minima'], p['valor_minimo_pedido'])}\nElige la nueva condición:",
        reply_markup=teclado([[("Sin condiciones", "pe2_cond_NO")], [("Cantidad mínima del producto", "pe2_cond_CANT")],
                              [("Valor mínimo del pedido", "pe2_cond_VALOR")], [("⬅️ Volver", f"promo_ver_{t}_{pid}")]]))
    return PE_COND


async def _aplicar_edicion(update: Update, context, cambios: dict, estado_error: int):
    t = context.user_data["tienda_id"]
    ed = context.user_data["promo_ed"]
    db = SessionLocal()
    try:
        p = promo_srv.actualizar_promocion(db, t, obtener_usuario_id(db, update.effective_user.id), ed["id"], cambios)
    except Exception as e:  # noqa: BLE001
        await responder(update, f"{texto_error(e, 'editar promoción')}\nIntenta de nuevo:",
                        teclado([[("⬅️ Volver", f"promo_ver_{t}_{ed['id']}")]]))
        return estado_error
    finally:
        db.close()
    context.user_data.pop("flujo", None)
    context.user_data.pop("promo_ed", None)
    await responder(update, f"✅ Promoción actualizada.\n{_texto_promo(p)}",
                    teclado([[("👁 Ver promoción", f"promo_ver_{t}_{p['id']}")], _volver(t)]))
    return ConversationHandler.END


async def editar_texto(update: Update, context: ContextTypes.DEFAULT_TYPE):
    ed = context.user_data["promo_ed"]
    if ed["campo"] == "valor":
        valor = parse_entero(update.message.text)
        if valor is None:
            await update.message.reply_text("Escribe solo un número entero:")
            return PE_TEXTO
        return await _aplicar_edicion(update, context, {"valor": valor}, PE_TEXTO)
    try:
        inicio, fin = parse_rango(update.message.text)
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(f"{texto_error(e)}\n{AYUDA_VIGENCIA}")
        return PE_TEXTO
    return await _aplicar_edicion(update, context, {"inicio": inicio, "fin": fin}, PE_TEXTO)


async def editar_condicion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    opcion = query.data.split("_", 2)[2]
    if opcion == "NO":
        return await _aplicar_edicion(update, context, {"cantidad_minima": None, "valor_minimo_pedido": None}, PE_COND)
    context.user_data["promo_ed"]["condicion"] = opcion
    await query.edit_message_text("Escribe la cantidad mínima (ej: 3):" if opcion == "CANT"
                                  else "Escribe el valor mínimo del pedido en pesos (ej: 30000):")
    return PE_COND_VALOR


async def editar_condicion_valor(update: Update, context: ContextTypes.DEFAULT_TYPE):
    n = parse_entero(update.message.text)
    if n is None:
        await update.message.reply_text("Escribe solo un número entero:")
        return PE_COND_VALOR
    cambios = ({"cantidad_minima": n, "valor_minimo_pedido": None} if context.user_data["promo_ed"]["condicion"] == "CANT"
               else {"cantidad_minima": None, "valor_minimo_pedido": n})
    return await _aplicar_edicion(update, context, cambios, PE_COND_VALOR)


# ================================================================ registro de handlers

NAVEGACION = [
    (PAT_PROMOS, promos_menu),
    (PAT_PROMO_VER, promo_ver),
    (PAT_PROMO_DES, promo_desactivar),
    (PAT_PROMO_DESOK, promo_desactivar_ok),
]


def handlers_navegacion() -> list:
    return [CallbackQueryHandler(fn, pattern=pat) for pat, fn in NAVEGACION]


def crear_conversaciones(application: Application, fallbacks, comunes: dict) -> list[ConversationHandler]:
    f_nueva, f_edicion = _FlujoActivo(FLUJO_PROMO), _FlujoActivo(FLUJO_PROMO_EDICION)
    f_nueva.application = f_edicion.application = application
    nueva = ConversationHandler(
        entry_points=[CallbackQueryHandler(nueva_inicio, pattern=PAT_PROMO_NUEVA)],
        states={
            PR_TIPO: [CallbackQueryHandler(nueva_tipo, pattern=PAT_PR_TIPO)],
            PR_ALCANCE: [CallbackQueryHandler(nueva_alcance, pattern=PAT_PR_ALCANCE)],
            PR_OBJETIVO: [CallbackQueryHandler(nueva_objetivo, pattern=PAT_PR_OBJETIVO)],
            PR_VALOR: [MessageHandler(texto_en_flujo(f_nueva), nueva_valor)],
            PR_VIGENCIA: [MessageHandler(texto_en_flujo(f_nueva), nueva_vigencia)],
            PR_COND: [CallbackQueryHandler(nueva_condicion, pattern=PAT_PR_COND)],
            PR_COND_VALOR: [MessageHandler(texto_en_flujo(f_nueva), nueva_condicion_valor)],
            PR_CONFIRMAR: [CallbackQueryHandler(nueva_confirmar, pattern=f"^{CB_PR_OK}$")],
        },
        fallbacks=[CallbackQueryHandler(nueva_cancelar, pattern=f"^{CB_PR_NO}$"), *fallbacks()],
        name="promocion_nueva", **comunes,
    )
    edicion = ConversationHandler(
        entry_points=[CallbackQueryHandler(editar_inicio, pattern=PAT_PROMO_EDITAR)],
        states={
            PE_TEXTO: [MessageHandler(texto_en_flujo(f_edicion), editar_texto)],
            PE_COND: [CallbackQueryHandler(editar_condicion, pattern=PAT_PE_COND)],
            PE_COND_VALOR: [MessageHandler(texto_en_flujo(f_edicion), editar_condicion_valor)],
        },
        fallbacks=fallbacks(), name="promocion_edicion", **comunes,
    )
    return [nueva, edicion]

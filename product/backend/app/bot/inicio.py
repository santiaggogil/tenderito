"""Bienvenida, menú por rol, cambio de rol y ayuda contextual (HU-32, HU-33, HU-35, HU-45).

* /start: un usuario nuevo ve la bienvenida de Tenderito con 3 perfiles (comprar, tengo una tienda,
  trabajo en una tienda); cada uno muestra un mini tutorial de 3 pasos y lleva a su flujo. Un
  usuario existente va directo al menú de su contexto activo.
* El encabezado de cada menú indica el contexto ("🏪 Administrador · MercaTodo") y el menú solo
  muestra las opciones de ese rol. Con "🔄 Cambiar de rol" (o /rol) se elige otro rol o tienda; la
  elección se guarda por usuario (``contexto_service``).
* /ayuda y el botón "❓ Ayuda": 2-3 líneas sobre la pantalla actual para el rol activo. La pantalla
  se registra en ``user_data['pantalla']`` desde el callback_data o el comando (grupo -1, no
  interfiere con el despacho del grupo 0).
"""
import re

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update, WebAppInfo
from telegram.ext import CallbackQueryHandler, CommandHandler, ContextTypes, ConversationHandler, TypeHandler

from app.bot import cliente, tienda as tienda_bot
from app.bot.comun import permisos_en_tienda, responder, teclado, texto_error
from app.db.session import SessionLocal
from app.models.tienda import ADMIN, DOMICILIARIO, EMPLEADO
from app.services import contexto_service, miniapp_service
from app.services.contexto_service import CLIENTE, Contexto

# callback_data ↔ patterns
CB_BV_INICIO, CB_BV_COMPRAR, CB_BV_TIENDA, CB_BV_TRABAJO = "bv_inicio", "bv_comprar", "bv_tienda", "bv_trabajo"
CB_MENU = "menu_inicio"
CB_ROL_VER = "rol_ver"
PAT_ROL_SET = r"^rol_set_([a-z]+)_(\d+)$"
PAT_AYUDA = r"^ayuda_([a-z_]+)$"

# Destinos de otros módulos (texto literal para no crear importaciones circulares con bot.py).
CB_REG_START, CB_TENGO_CODIGO, CB_ENT_LISTA, CB_CLI_PEDIDOS, CB_MD_VER = (
    "reg_start", "inv_codigo", "ent_lista", "cli_peds", "md_ver")


def cb_ayuda(pantalla: str) -> str:
    return f"ayuda_{pantalla}"


def cb_rol(c: Contexto) -> str:
    return f"rol_set_{c.clave}"


# ================================================================ HU-32: bienvenida

BIENVENIDA = ("¡Hola, veci! 👋 Soy Tenderito.\n"
              "Te ayudo a comprar en las tiendas del barrio o a manejar la tuya, todo desde este chat.\n\n"
              "¿Qué quieres hacer?")

TUTORIALES = {
    CB_BV_COMPRAR: ("🛒 ¡Listo, a comprar! Así funciona:\n"
                    "1️⃣ Abre el catálogo y elige una tienda cerca.\n"
                    "2️⃣ Agrega productos a tu carrito.\n"
                    "3️⃣ Confirma tu pedido y síguelo en 📦 Mis pedidos; te aviso cada cambio."),
    CB_BV_TIENDA: ("🏪 ¡Qué bueno tenerte! Así montas tu tienda:\n"
                   "1️⃣ Registra tu tienda: nombre, dirección, teléfono y categoría.\n"
                   "2️⃣ Configura horarios, zonas de domicilio y tus productos.\n"
                   "3️⃣ Recibe y gestiona los pedidos aquí mismo; te aviso de cada uno."),
    CB_BV_TRABAJO: ("🛵 ¡Bienvenido al equipo! Así empiezas:\n"
                    "1️⃣ Pídele al administrador de la tienda tu código de invitación.\n"
                    "2️⃣ Escríbelo aquí (o abre el enlace que te compartió).\n"
                    "3️⃣ Verás tu menú de empleado o de domiciliario, con lo que te habilitaron."),
}


def teclado_bienvenida() -> InlineKeyboardMarkup:
    return teclado([[("🛒 Quiero comprar", CB_BV_COMPRAR)],
                    [("🏪 Tengo una tienda", CB_BV_TIENDA)],
                    [("🛵 Trabajo en una tienda", CB_BV_TRABAJO)],
                    [("❓ Ayuda", cb_ayuda("bienvenida"))]])


async def bienvenida(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        await update.callback_query.answer()
    context.user_data["pantalla"] = "bienvenida"
    await responder(update, BIENVENIDA, teclado_bienvenida())
    return ConversationHandler.END


async def tutorial(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    opcion = query.data
    volver = [("⬅️ Volver", CB_BV_INICIO)]
    if opcion == CB_BV_COMPRAR:
        # Elegir "comprar" ya es empezar a usar el producto: queda como Cliente y deja de ser nuevo.
        db = SessionLocal()
        try:
            contexto_service.registrar_usuario(db, update.effective_user.id, update.effective_user.first_name)
            contexto_service.elegir_contexto(db, update.effective_user.id, CLIENTE, None)
        finally:
            db.close()
        context.user_data["pantalla"] = "inicio"
        markup = teclado([[("📋 Ir a mi menú", CB_MENU)], [("❓ Ayuda", cb_ayuda("inicio"))]])
        texto = TUTORIALES[opcion]
        if cliente.miniapp_disponible():
            markup = InlineKeyboardMarkup([[cliente.boton_miniapp("🛒 Abrir catálogo")], *markup.inline_keyboard])
        else:
            texto += "\n\nEl catálogo se abre con /catalogo en cuanto la tienda lo publique."
    elif opcion == CB_BV_TIENDA:
        context.user_data["pantalla"] = "registro"
        texto, markup = TUTORIALES[opcion], teclado([[("🏪 Registrar mi tienda", CB_REG_START)], volver])
    else:
        context.user_data["pantalla"] = "unirse"
        texto, markup = TUTORIALES[opcion], teclado([[("🔑 Escribir mi código", CB_TENGO_CODIGO)], volver])
    await query.edit_message_text(texto, reply_markup=markup)
    return ConversationHandler.END


# ================================================================ HU-33: menú por rol

def filas_tienda(tienda_id: int, permisos: set[str], cerrada: bool = False) -> list:
    """Opciones de gestión de la tienda según los permisos (Administrador: todos)."""
    filas = []
    if "pedidos" in permisos:
        filas += [[("🧾 Pedidos", f"conf_pedidos_{tienda_id}")]]
    if "catalogo" in permisos:
        filas += [[("📂 Categorías", f"conf_categorias_{tienda_id}"), ("🛒 Productos", f"conf_productos_{tienda_id}")]]
    if "disponibilidad" in permisos:
        filas += [[("📦 Disponibilidad y existencias", f"conf_disponibilidad_{tienda_id}")]]
    if "configuracion" in permisos:
        filas += [[("👥 Personal", f"conf_personal_{tienda_id}"), ("🏷 Promociones", f"conf_promos_{tienda_id}")]]
        filas += [[("📊 Historial y reportes", f"conf_hist_{tienda_id}")]]
        filas += [
            [("🕒 Horarios", f"conf_horarios_{tienda_id}")],
            [("🚚 Modalidades y pedido mínimo", f"conf_modalidades_{tienda_id}")],
            [("📍 Zonas y tarifas", f"conf_zonas_{tienda_id}")],
            # HU-38 y HU-40
            [("📲 QR de mi tienda", f"qr_{tienda_id}"),
             ("🔓 Reabrir tienda", f"reabrir_{tienda_id}") if cerrada else ("🔒 Cierre temporal", f"cierre_{tienda_id}")],
        ]
    return filas


def armar_menu(ctx: Contexto, permisos: set[str], varios_roles: bool,
               admin: dict | None = None) -> tuple[str, InlineKeyboardMarkup]:
    """Encabezado con el contexto y solo las opciones del rol activo.

    ``admin`` (solo Administrador): checklist de configuración (HU-34) y cierre temporal (HU-40)."""
    if ctx.rol in (ADMIN, EMPLEADO):
        filas = filas_tienda(ctx.tienda_id, permisos, bool(admin and admin["cerrada"]))
        subtitulo = ("¿Qué hacemos hoy en la tienda?" if filas else
                     "Aún no tienes permisos en esta tienda. 👉 Pídele al administrador que te los asigne.")
        if admin:
            subtitulo = tienda_bot.texto_checklist(admin["checklist"])
            if admin["cerrada"]:
                subtitulo = f"🔒 {admin['mensaje_cierre']}\n\n{subtitulo}"
            filas += tienda_bot.filas_pendientes(admin["checklist"])
    elif ctx.rol == DOMICILIARIO:
        filas = [[("🛵 Mis entregas", CB_ENT_LISTA)]]
        subtitulo = "Aquí ves los pedidos que te asignen para entregar."
    else:
        filas = [[("📦 Mis pedidos", CB_CLI_PEDIDOS)], [("👤 Mis datos", CB_MD_VER)],
                 [("🏪 Registrar mi tienda", CB_REG_START)],
                 [("🔑 Tengo un código de invitación", CB_TENGO_CODIGO)]]
        subtitulo = "¿Qué se te antoja hoy? Abre el catálogo, elige tu tienda y haz tu pedido."
    pie = ([[("🔄 Cambiar de rol", CB_ROL_VER)]] if varios_roles else []) + [[("❓ Ayuda", cb_ayuda("inicio"))]]
    markup = teclado([*filas, *pie])
    if ctx.rol == CLIENTE and cliente.miniapp_disponible():
        markup = InlineKeyboardMarkup([[cliente.boton_miniapp()], *markup.inline_keyboard])
    elif ctx.rol in (ADMIN, EMPLEADO) and "pedidos" in permisos and miniapp_service.disponible():
        # HU-41 / AC-131: el panel visual, junto a 🧾 Pedidos (solo Administrador o Empleado con perm_pedidos).
        panel = InlineKeyboardButton("📊 Panel", web_app=WebAppInfo(url=miniapp_service.url(panel=ctx.tienda_id)))
        filas_markup = list(markup.inline_keyboard)
        markup = InlineKeyboardMarkup([*filas_markup[:1], [panel], *filas_markup[1:]])
    return f"{ctx.etiqueta}\n{subtitulo}", markup


def _datos_menu(db, telegram_id, ctx: Contexto | None = None,
                user_data: dict | None = None) -> tuple[str, InlineKeyboardMarkup]:
    ctx = ctx or contexto_service.contexto_actual(db, telegram_id)
    permisos = permisos_en_tienda(db, telegram_id, ctx.tienda_id) if ctx.tienda_id else set()
    varios = len(contexto_service.roles_activos(db, telegram_id)) > 1
    admin = None
    if ctx.rol == ADMIN:
        admin = tienda_bot.estado_admin(db, ctx.tienda_id)
        tienda_bot.recordar_checklist(user_data, admin["checklist"])
    return armar_menu(ctx, permisos, varios, admin)


async def mostrar_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/start sin enlace de invitación: bienvenida si es nuevo; si no, el menú de su contexto."""
    db = SessionLocal()
    try:
        if contexto_service.es_usuario_nuevo(db, update.effective_user.id):
            nuevo, datos = True, None
        else:
            nuevo, datos = False, _datos_menu(db, update.effective_user.id, user_data=context.user_data)
    finally:
        db.close()
    if nuevo:
        return await bienvenida(update, context)
    context.user_data["pantalla"] = "inicio"
    await update.effective_message.reply_text(datos[0], reply_markup=datos[1])
    return ConversationHandler.END


async def menu_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Botón "Ir a mi menú" / "Volver al menú": edita el mensaje con el menú del contexto activo."""
    if update.callback_query:
        await update.callback_query.answer()
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        if contexto_service.es_usuario_nuevo(db, update.effective_user.id):
            datos = (BIENVENIDA, teclado_bienvenida())
        else:
            datos = _datos_menu(db, update.effective_user.id, user_data=context.user_data)
    finally:
        db.close()
    context.user_data["pantalla"] = "inicio"
    await responder(update, *datos)
    return ConversationHandler.END


async def menu_tienda(update: Update, context: ContextTypes.DEFAULT_TYPE, tienda_id: int):
    """Menú de una tienda elegida (botón ``tienda_<id>``): también fija ese contexto."""
    db = SessionLocal()
    try:
        ctx = contexto_service.contexto_en_tienda(db, update.effective_user.id, tienda_id)
        if ctx is not None:
            ctx = contexto_service.elegir_contexto(db, update.effective_user.id, ctx.rol, ctx.tienda_id)
            datos = _datos_menu(db, update.effective_user.id, ctx, context.user_data)
    finally:
        db.close()
    if ctx is None:
        await update.callback_query.edit_message_text(
            "❌ No tiene permisos en esta tienda.\n👉 Pídele al administrador que te invite de nuevo o usa 🔄 Cambiar de rol.",
            reply_markup=teclado([[("🔄 Cambiar de rol", CB_ROL_VER)], [("⬅️ Mis tiendas", "mis_tiendas")]]))
        return ConversationHandler.END
    context.user_data["tienda_id"] = tienda_id
    context.user_data["pantalla"] = "inicio"
    await update.callback_query.edit_message_text(datos[0], reply_markup=datos[1])
    return ConversationHandler.END


# ================================================================ HU-33: cambiar de rol

async def rol_ver(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.callback_query:
        await update.callback_query.answer()
    context.user_data.pop("flujo", None)
    context.user_data["pantalla"] = "rol"
    db = SessionLocal()
    try:
        roles = contexto_service.roles_activos(db, update.effective_user.id)
        actual = contexto_service.contexto_actual(db, update.effective_user.id)
    finally:
        db.close()
    filas = [[(("✅ " if c == actual else "") + c.etiqueta, cb_rol(c))] for c in roles]
    filas += [[("➕ Registrar una tienda", CB_REG_START)], [("🔑 Tengo un código de invitación", CB_TENGO_CODIGO)],
              [("❓ Ayuda", cb_ayuda("rol"))]]
    texto = (f"🔄 Cambiar de rol\nAhora estás como: {actual.etiqueta}\n"
             + ("Elige con qué rol quieres seguir:" if len(roles) > 1 else
                "Por ahora solo tienes este rol. Si te invitan a una tienda o registras la tuya, aparecerá aquí."))
    await responder(update, texto, teclado(filas))
    return ConversationHandler.END


async def rol_elegir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    rol, tienda_id = re.match(PAT_ROL_SET, query.data).groups()
    db = SessionLocal()
    try:
        ctx = contexto_service.elegir_contexto(db, update.effective_user.id, rol, int(tienda_id))
        texto, markup = _datos_menu(db, update.effective_user.id, ctx, context.user_data)
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(texto_error(e, "cambiar de rol"), reply_markup=teclado([[("🔄 Ver mis roles", CB_ROL_VER)]]))
        return ConversationHandler.END
    finally:
        db.close()
    if ctx.tienda_id:
        context.user_data["tienda_id"] = ctx.tienda_id
    context.user_data["pantalla"] = "inicio"
    await query.edit_message_text(f"✅ Listo, cambiaste de rol.\n\n{texto}", reply_markup=markup)
    return ConversationHandler.END


# ================================================================ HU-35: ayuda contextual

AYUDA_INICIO = {
    ADMIN: ("Arriba ves el avance de tu tienda (📋): toca cada pendiente hasta llegar al 100 %. "
            "Este es el menú de tu tienda: atiende 🧾 pedidos, organiza 📂 categorías y 🛒 productos, revisa 📦 existencias "
            "y maneja 👥 personal y 🏷 promociones.\nEn 🕒 horarios, 🚚 modalidades y 📍 zonas ajustas cómo vendes. "
            "Con 🔄 Cambiar de rol pasas a otra tienda o a comprar."),
    EMPLEADO: ("Aquí ves solo lo que el administrador te habilitó: pedidos, catálogo o disponibilidad.\n"
               "Si te falta una opción, pídele al administrador ese permiso."),
    DOMICILIARIO: ("En 🛵 Mis entregas están los pedidos que te asignaron: ábrelos para ver la dirección y cuánto cobrar.\n"
                   "Márcalos como despachados o entregados, y reporta una novedad si algo sale mal."),
    CLIENTE: ("Abre el 🛒 catálogo, elige una tienda, arma tu carrito y confirma tu pedido.\n"
              "En 📦 Mis pedidos sigues su estado y en 👤 Mis datos actualizas tu información."),
}

AYUDA = {
    "bienvenida": ("Soy Tenderito: te ayudo a comprar en las tiendas del barrio o a manejar la tuya.\n"
                   "Elige 🛒 si vas a comprar, 🏪 si tienes una tienda o 🛵 si trabajas en una (necesitas el código "
                   "que te da el administrador)."),
    "rol": ("Aquí eliges con qué rol trabajas; el menú solo muestra las opciones de ese rol.\n"
            "Tu elección se guarda y puedes cambiarla cuando quieras con /rol."),
    "pedidos": ("Revisa los pedidos nuevos, confírmalos o recházalos (con motivo) y avanza su estado hasta entregarlos.\n"
                "El cliente recibe un aviso en cada cambio."),
    "catalogo": ("Crea categorías y productos con precio, unidad y foto.\n"
                 "Lo que desactives deja de verse en el catálogo del cliente."),
    "disponibilidad": ("Marca productos como disponibles o agotados y actualiza sus existencias.\n"
                       "Te aviso cuando algo esté por agotarse."),
    "personal": ("Invita empleados o domiciliarios con un código de un solo uso, ajusta sus permisos o desactívalos.\n"
                 "Los cambios aplican de inmediato."),
    "promociones": ("Crea descuentos por producto, categoría o pedido, con fecha de inicio y fin.\n"
                    "Al cliente siempre se le aplica el mejor beneficio, no se acumulan."),
    "reportes": ("Consulta el historial de pedidos y las ventas por periodo.\n"
                 "Elige el periodo y toca un pedido para ver su detalle."),
    "configuracion": ("Ajusta horarios de atención, modalidades (recogida y domicilio), pedido mínimo y zonas con su tarifa.\n"
                      "Sigue las instrucciones de cada pantalla y confirma al final."),
    "entregas": AYUDA_INICIO[DOMICILIARIO],
    "mis_pedidos": ("Aquí ves tus pedidos y su estado; toca uno para ver su historial.\n"
                    "Puedes cancelarlo mientras siga en Registrado."),
    "misdatos": ("Revisa y corrige tu nombre, teléfono y dirección de entrega.\n"
                 "También puedes pedir que eliminemos tus datos."),
    "registro": ("Te pido los datos de tu tienda uno por uno: nombre, dirección, teléfono y categoría.\n"
                 "Al final confirmas o cancelas; nada se guarda hasta que confirmes."),
    "qr": ("Te envío el QR de tu tienda como foto y como archivo PNG para imprimir.\n"
           "Quien lo escanee abre tu catálogo directo en Tenderito."),
    "cierre": ("Cierra la tienda por vacaciones o imprevistos: escribe el motivo y, si quieres, la fecha de reapertura.\n"
               "Los clientes ven el motivo y no pueden pedir; ese día (o cuando la reabras) vuelve a recibir pedidos."),
    "unirse": ("Escribe el código que te compartió el administrador de la tienda.\n"
               "Si venció o ya se usó, pídele uno nuevo."),
}


def texto_ayuda(pantalla: str, ctx: Contexto | None) -> str:
    if pantalla == "inicio" or pantalla not in AYUDA:
        cuerpo = AYUDA["bienvenida"] if ctx is None else AYUDA_INICIO[ctx.rol]
    else:
        cuerpo = AYUDA[pantalla]
    quien = "Nuevo en Tenderito" if ctx is None else ctx.etiqueta
    return f"❓ Ayuda · {quien}\n\n{cuerpo}"


async def ayuda(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """/ayuda (pantalla actual) o botón ``ayuda_<pantalla>``. No interrumpe el flujo en curso."""
    if update.callback_query:
        await update.callback_query.answer()
        pantalla = re.match(PAT_AYUDA, update.callback_query.data).group(1)
    else:
        pantalla = context.user_data.get("pantalla", "inicio")
    db = SessionLocal()
    try:
        ctx = None if contexto_service.es_usuario_nuevo(db, update.effective_user.id) else \
            contexto_service.contexto_actual(db, update.effective_user.id)
    finally:
        db.close()
    volver = [[("⬅️ Volver al inicio", CB_BV_INICIO)]] if ctx is None else [[("⬅️ Volver al menú", CB_MENU)]]
    texto = texto_ayuda(pantalla, ctx)
    if context.user_data.get("flujo"):
        texto += "\n\nPuedes seguir donde ibas: responde lo que te pedí."
    if update.callback_query:
        await update.callback_query.edit_message_text(texto, reply_markup=teclado(volver))
    else:
        await update.effective_message.reply_text(texto, reply_markup=teclado(volver))


# Pantalla según el callback_data (prefijo) o el comando; el orden importa (más específico primero).
PANTALLA_CALLBACK = [
    ("bv_", "bienvenida"), ("rol_", "rol"), (CB_MENU, "inicio"), ("tienda_", "inicio"),
    ("conf_pedidos_", "pedidos"), ("ped_", "pedidos"),
    ("conf_categorias_", "catalogo"), ("conf_productos_", "catalogo"), ("cat_", "catalogo"), ("prod_", "catalogo"),
    ("conf_disponibilidad_", "disponibilidad"), ("disp_", "disponibilidad"), ("inv_modo", "disponibilidad"),
    ("inv_set", "disponibilidad"), ("inv_disp", "disponibilidad"),
    (CB_TENGO_CODIGO, "unirse"),
    ("conf_personal_", "personal"), ("per_", "personal"), ("perm_", "personal"), ("inv_", "personal"),
    ("conf_promos_", "promociones"), ("promo_", "promociones"), ("pr_", "promociones"),
    ("conf_hist_", "reportes"), ("hist_", "reportes"), ("rep_", "reportes"),
    ("qr_", "qr"), ("cierre_", "cierre"), ("reabrir", "cierre"),
    ("conf_horarios_", "configuracion"), ("conf_modalidades_", "configuracion"), ("conf_zonas_", "configuracion"),
    ("mod_", "configuracion"),
    ("ent_", "entregas"), ("cli_", "mis_pedidos"), ("md_", "misdatos"), ("reg_", "registro"),
]
PANTALLA_COMANDO = {"start": "inicio", "catalogo": "inicio", "mis_pedidos": "mis_pedidos", "entregas": "entregas",
                    "misdatos": "misdatos", "rol": "rol", "unirme": "unirse"}


def pantalla_de(update: Update) -> str | None:
    if update.callback_query and update.callback_query.data:
        data = update.callback_query.data
        if data.startswith("ayuda_"):
            return None
        return next((p for prefijo, p in PANTALLA_CALLBACK if data.startswith(prefijo)), None)
    msg = update.effective_message
    if msg is not None and msg.text and msg.text.startswith("/"):
        comando = msg.text[1:].split()[0].split("@")[0].lower()
        return PANTALLA_COMANDO.get(comando)
    return None


async def registrar_pantalla(update: Update, context: ContextTypes.DEFAULT_TYPE):
    pantalla = pantalla_de(update) if isinstance(update, Update) else None
    if pantalla and context.user_data is not None:
        context.user_data["pantalla"] = pantalla


# ================================================================ registro de handlers

def handlers_navegacion() -> list:
    """Navegación (también como fallbacks de las conversaciones: salir a otro menú cierra el flujo)."""
    return [
        CallbackQueryHandler(bienvenida, pattern=f"^{CB_BV_INICIO}$"),
        CallbackQueryHandler(tutorial, pattern=f"^({CB_BV_COMPRAR}|{CB_BV_TIENDA}|{CB_BV_TRABAJO})$"),
        CallbackQueryHandler(menu_inicio, pattern=f"^{CB_MENU}$"),
        CallbackQueryHandler(rol_ver, pattern=f"^{CB_ROL_VER}$"),
        CallbackQueryHandler(rol_elegir, pattern=PAT_ROL_SET),
        CommandHandler("rol", rol_ver),
    ]


def handlers_ayuda() -> list:
    """Ayuda: fuera de los fallbacks, para no cerrar el flujo en curso."""
    return [CommandHandler("ayuda", ayuda), CallbackQueryHandler(ayuda, pattern=PAT_AYUDA)]


def handler_pantalla() -> TypeHandler:
    """Registrar en el grupo -1: solo anota la pantalla, no responde ni detiene el despacho."""
    return TypeHandler(Update, registrar_pantalla)


COMANDOS = [
    ("start", "🏠 Inicio y tu menú"),
    ("catalogo", "🛒 Abrir el catálogo de tiendas"),
    ("mis_pedidos", "📦 Ver mis pedidos"),
    ("entregas", "🛵 Mis entregas (domiciliarios)"),
    ("rol", "🔄 Cambiar de rol o de tienda"),
    ("ayuda", "❓ ¿Qué puedo hacer aquí?"),
    ("misdatos", "👤 Mis datos"),
    ("unirme", "🔑 Unirme a una tienda con un código"),
]

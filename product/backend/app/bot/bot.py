"""Bot de Telegram: registro de tiendas y menú de configuración.

Despacho de handlers (python-telegram-bot):
  * Grupo 0: en cada grupo solo se ejecuta el PRIMER handler que acepta el update.
    Aquí van, en orden, las conversaciones (registro, horarios, modalidades, zonas, categorias)
    y después los handlers de navegación (/start, mis tiendas, selección de tienda).
  * Grupo 1: ``unknown_callback``. Los grupos son independientes, así que un handler
    en un grupo posterior se ejecutaría AUNQUE el grupo 0 ya hubiera atendido el
    callback. Por eso ``UnhandledCallbackQueryHandler`` solo acepta el update si
    ningún handler del grupo 0 lo acepta.

Conversaciones con texto libre: usan per_message=False (per_chat + per_user), porque
con per_message=True PTB no rastrea los mensajes de texto. Como varias conversaciones
pueden quedar abiertas a la vez, los MessageHandler de texto se filtran por el flujo
activo (``context.user_data['flujo']``), así un estado "huérfano" no se queda con el
texto de otro flujo.
"""
import logging
import re
import warnings
from datetime import time as dtime

from pydantic import ValidationError
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    Application,
    BaseHandler,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
    filters,
)
from telegram.warnings import PTBUserWarning

from app.core.config import settings
from app.core.exceptions import mensaje_error
from app.db.session import SessionLocal
from app.models.tienda import RolTienda, Tienda, Usuario, ZonaEnvio, Categoria
from app.schemas.tienda import HorarioConfig, ModalidadEntregaConfig, TiendaCreate, ZonaEnvioCreate, CategoriaCreate
from app.services.auth_service import verificar_acceso
from app.services.tienda_service import (
    configurar_horarios,
    configurar_modalidades,
    obtener_usuario_id,
    registrar_tienda,
    registrar_zona,
    registrar_categoria,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Estados
(NOMBRE, DIRECCION, TELEFONO, CATEGORIA, CONFIRMAR,
 HORARIOS_INPUT, MOD_RECOGIDA, MOD_DOMICILIO, MOD_MINIMO, ZONA_INPUT,
 CAT_NOMBRE, CAT_CONFIRMAR) = range(12)

# Flujos (para filtrar el texto libre)
FLUJO_REGISTRO, FLUJO_HORARIOS, FLUJO_MODALIDADES, FLUJO_ZONAS, FLUJO_CATEGORIAS = "registro", "horarios", "modalidades", "zonas", "categorias"

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

# callback_data ↔ patterns (un único lugar para que no se desincronicen)
CB_MIS_TIENDAS = "mis_tiendas"
CB_REG_START = "reg_start"
CB_CONFIRMAR = "reg_confirmar"
CB_CANCELAR_REG = "reg_cancelar"
CB_CONFIRMAR_CAT = "cat_confirmar"
CB_CANCELAR_CAT = "cat_cancelar"
PAT_TIENDA = r"^tienda_(\d+)$"
PAT_HORARIOS = r"^conf_horarios_(\d+)$"
PAT_MODALIDADES = r"^conf_modalidades_(\d+)$"
PAT_ZONAS = r"^conf_zonas_(\d+)$"
PAT_CATEGORIAS = r"^conf_categorias_(\d+)$"
PAT_MOD_RECOGIDA = r"^mod_recogida_(si|no)$"
PAT_MOD_DOMICILIO = r"^mod_domicilio_(si|no)$"


def cb_tienda(tienda_id) -> str:
    return f"tienda_{tienda_id}"


# ---------------------------------------------------------------- utilidades

class _FlujoActivo(filters.UpdateFilter):
    """Acepta el update solo si el flujo activo del usuario es ``flujo``."""

    def __init__(self, flujo: str):
        super().__init__(name=f"FlujoActivo({flujo})")
        self.flujo = flujo
        self.application: Application | None = None

    def filter(self, update: Update) -> bool:
        if self.application is None or update.effective_user is None:
            return False
        user_data = self.application.user_data.get(update.effective_user.id) or {}
        return user_data.get("flujo") == self.flujo


class UnhandledCallbackQueryHandler(CallbackQueryHandler):
    """CallbackQueryHandler que solo actúa si ningún handler del grupo indicado lo atendería."""

    def __init__(self, callback, application: Application, group: int = 0):
        super().__init__(callback)
        self._application = application
        self._group = group

    def check_update(self, update: object):
        if not super().check_update(update):
            return None
        for handler in self._application.handlers.get(self._group, []):
            if handler is not self and handler.check_update(update):
                return None
        return True


def _teclado(filas) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup([[InlineKeyboardButton(t, callback_data=d) for t, d in fila] for fila in filas])


def _teclado_volver(tienda_id) -> InlineKeyboardMarkup:
    return _teclado([[("⬅️ Volver al menú", cb_tienda(tienda_id))]])


def _tiendas_admin(db, telegram_id) -> list[Tienda]:
    user = db.query(Usuario).filter(Usuario.telegram_id == str(telegram_id)).first()
    if not user:
        return []
    return (
        db.query(Tienda).join(RolTienda)
        .filter(RolTienda.usuario_id == user.id, RolTienda.rol == "admin", RolTienda.activo == True)  # noqa: E712
        .all()
    )


def _verificar(db, telegram_id, tienda_id: int) -> int:
    """Lanza HTTPException si el usuario no puede configurar la tienda; devuelve su id interno."""
    usuario_id = obtener_usuario_id(db, telegram_id)
    verificar_acceso(db, usuario_id, tienda_id, "catalogo")
    return usuario_id


async def _responder(update: Update, texto: str, reply_markup=None):
    """Edita el mensaje del botón si viene de un callback; si no, envía uno nuevo."""
    if update.callback_query:
        await update.callback_query.edit_message_text(texto, reply_markup=reply_markup)
    else:
        await update.effective_message.reply_text(texto, reply_markup=reply_markup)


# ---------------------------------------------------------------- navegación

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        tiendas = _tiendas_admin(db, update.effective_user.id)
    finally:
        db.close()
    if not tiendas:
        await update.effective_message.reply_text(
            "¡Bienvenido! No tienes tiendas registradas.",
            reply_markup=_teclado([[("Registrar tienda", CB_REG_START)]]),
        )
    else:
        await update.effective_message.reply_text(
            "¡Bienvenido! Selecciona una opción:",
            reply_markup=_teclado([[("Mis tiendas", CB_MIS_TIENDAS)], [("Registrar otra tienda", CB_REG_START)]]),
        )
    return ConversationHandler.END


async def mis_tiendas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        tiendas = _tiendas_admin(db, update.effective_user.id)
    finally:
        db.close()
    if not tiendas:
        await query.edit_message_text(
            "No tienes tiendas registradas.", reply_markup=_teclado([[("Registrar tienda", CB_REG_START)]])
        )
    else:
        await query.edit_message_text(
            "Selecciona una tienda:", reply_markup=_teclado([[(t.nombre, cb_tienda(t.id))] for t in tiendas])
        )
    return ConversationHandler.END


async def menu_configuracion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    tienda_id = int(re.match(PAT_TIENDA, query.data).group(1))
    context.user_data["tienda_id"] = tienda_id
    await query.edit_message_text(
        "Configuración de tienda:",
        reply_markup=_teclado([
            [("Categorías", f"conf_categorias_{tienda_id}")],
            [("Horarios", f"conf_horarios_{tienda_id}")],
            [("Modalidades y pedido mínimo", f"conf_modalidades_{tienda_id}")],
            [("Zonas y tarifas", f"conf_zonas_{tienda_id}")],
            [("⬅️ Volver", CB_MIS_TIENDAS)],
        ]),
    )
    return ConversationHandler.END


# ---------------------------------------------------------------- registro

async def reg_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data["flujo"] = FLUJO_REGISTRO
    context.user_data["registro"] = {}
    await update.callback_query.message.reply_text("Nombre de la tienda:")
    return NOMBRE


async def reg_nombre(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["registro"]["nombre"] = update.message.text.strip()
    await update.message.reply_text("Dirección:")
    return DIRECCION


async def reg_direccion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["registro"]["direccion"] = update.message.text.strip()
    await update.message.reply_text("Teléfono:")
    return TELEFONO


async def reg_telefono(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["registro"]["telefono"] = update.message.text.strip()
    await update.message.reply_text("Categoría:")
    return CATEGORIA


async def reg_categoria(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = context.user_data["registro"]
    data["categoria"] = update.message.text.strip()
    await update.message.reply_text(
        f"Resumen:\n• Nombre: {data['nombre']}\n• Dirección: {data['direccion']}\n"
        f"• Teléfono: {data['telefono']}\n• Categoría: {data['categoria']}\n¿Confirmar?",
        reply_markup=_teclado([[("Confirmar", CB_CONFIRMAR), ("Cancelar", CB_CANCELAR_REG)]]),
    )
    return CONFIRMAR


async def reg_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    datos = context.user_data.pop("registro", {})
    db = SessionLocal()
    try:
        registrar_tienda(
            db, TiendaCreate(**datos),
            {"id": update.effective_user.id, "first_name": update.effective_user.first_name},
        )
        await query.edit_message_text(
            "✅ Tienda registrada con éxito.", reply_markup=_teclado([[("Mis tiendas", CB_MIS_TIENDAS)]])
        )
    except Exception as e:  # noqa: BLE001
        if not isinstance(e, ValidationError) and not hasattr(e, "detail"):
            logger.exception("Error registrando tienda")
        await query.edit_message_text(f"❌ {mensaje_error(e)}")
    finally:
        db.close()
    return ConversationHandler.END


async def reg_cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data.pop("flujo", None)
    context.user_data.pop("registro", None)
    await update.callback_query.edit_message_text("Registro cancelado. Usa /start para volver al inicio.")
    return ConversationHandler.END


# ---------------------------------------------------------------- categorías (HU-06)

async def categorias_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tienda_id = int(re.match(PAT_CATEGORIAS, query.data).group(1))
    db = SessionLocal()
    try:
        _verificar(db, update.effective_user.id, tienda_id)
        categorias = db.query(Categoria).filter(Categoria.tienda_id == tienda_id).order_by(Categoria.orden, Categoria.nombre).all()
        actuales = "\n".join(f"• [{c.orden}] {c.nombre}" for c in categorias) or "(ninguna)"
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(f"❌ {mensaje_error(e)}", reply_markup=_teclado([[("⬅️ Volver", CB_MIS_TIENDAS)]]))
        return ConversationHandler.END
    finally:
        db.close()
    context.user_data.update(tienda_id=tienda_id, flujo=FLUJO_CATEGORIAS, cat_data={})
    await query.edit_message_text(
        f"📂 Categorías de Productos\nCategorías actuales:\n{actuales}\n\n"
        "Escribe el nombre de la nueva categoría:",
        reply_markup=_teclado_volver(tienda_id),
    )
    return CAT_NOMBRE


async def categorias_nombre(update: Update, context: ContextTypes.DEFAULT_TYPE):
    nombre = update.message.text.strip()
    if not nombre:
        await update.message.reply_text("El nombre no puede estar vacío. Escribe el nombre de la categoría:", reply_markup=_teclado_volver(context.user_data["tienda_id"]))
        return CAT_NOMBRE
    context.user_data["cat_data"]["nombre"] = nombre
    await update.message.reply_text(
        f"Resumen nueva categoría:\n• Nombre: {nombre}\n¿Confirmar creación?",
        reply_markup=_teclado([[("Confirmar", CB_CONFIRMAR_CAT), ("Cancelar", CB_CANCELAR_CAT)]]),
    )
    return CAT_CONFIRMAR


async def categorias_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tienda_id = context.user_data["tienda_id"]
    datos = context.user_data.pop("cat_data", {})
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        registrar_categoria(db, tienda_id, _verificar(db, update.effective_user.id, tienda_id), CategoriaCreate(**datos))
        await query.edit_message_text(
            f"✅ Categoría «{datos.get('nombre')}» creada exitosamente.",
            reply_markup=_teclado([["➕ Agregar otra categoría", f"conf_categorias_{tienda_id}"], ["⬅️ Volver al menú", cb_tienda(tienda_id)]])
        )
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(
            f"❌ {mensaje_error(e)}",
            reply_markup=_teclado([[("🔁 Intentar de nuevo", f"conf_categorias_{tienda_id}")], [("⬅️ Volver al menú", cb_tienda(tienda_id))]])
        )
    finally:
        db.close()
    return ConversationHandler.END


async def categorias_cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    context.user_data.pop("cat_data", None)
    tienda_id = context.user_data.get("tienda_id")
    await query.edit_message_text(
        "Creación de categoría cancelada.",
        reply_markup=_teclado_volver(tienda_id) if tienda_id else _teclado([[("Mis tiendas", CB_MIS_TIENDAS)]])
    )
    return ConversationHandler.END


# ---------------------------------------------------------------- horarios

async def horarios_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tienda_id = int(re.match(PAT_HORARIOS, query.data).group(1))
    db = SessionLocal()
    try:
        _verificar(db, update.effective_user.id, tienda_id)
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(f"❌ {mensaje_error(e)}", reply_markup=_teclado([[("⬅️ Volver", CB_MIS_TIENDAS)]]))
        return ConversationHandler.END
    finally:
        db.close()
    context.user_data.update(tienda_id=tienda_id, flujo=FLUJO_HORARIOS)
    await query.edit_message_text(
        "🕒 Horarios\nEnvía un día por línea con el formato  <día> HH:MM-HH:MM\n"
        "Días: 0=Lunes … 6=Domingo. Ejemplo:\n0 08:00-18:00\n5 09:00-13:00",
        reply_markup=_teclado_volver(tienda_id),
    )
    return HORARIOS_INPUT


_LINEA_HORARIO = re.compile(r"^\s*([0-6])\s+(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*$")


async def horarios_recibir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tienda_id = context.user_data["tienda_id"]
    horarios = []
    for linea in filter(str.strip, update.message.text.splitlines()):
        m = _LINEA_HORARIO.match(linea)
        try:
            if not m:
                raise ValueError
            d, h1, m1, h2, m2 = map(int, m.groups())
            horarios.append({"dia_semana": d, "apertura": dtime(h1, m1), "cierre": dtime(h2, m2)})
        except ValueError:
            await update.message.reply_text(
                f"Formato inválido en: «{linea.strip()}». Usa  <día> HH:MM-HH:MM, por ejemplo 0 08:00-18:00",
                reply_markup=_teclado_volver(tienda_id),
            )
            return HORARIOS_INPUT
    db = SessionLocal()
    try:
        configurar_horarios(db, tienda_id, _verificar(db, update.effective_user.id, tienda_id), HorarioConfig(horarios=horarios))
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(f"❌ {mensaje_error(e)}", reply_markup=_teclado_volver(tienda_id))
        return HORARIOS_INPUT
    finally:
        db.close()
    context.user_data.pop("flujo", None)
    resumen = "\n".join(f"• {DIAS[h['dia_semana']]}: {h['apertura']:%H:%M}-{h['cierre']:%H:%M}" for h in horarios)
    await update.message.reply_text(f"✅ Horarios guardados:\n{resumen}", reply_markup=_teclado_volver(tienda_id))
    return ConversationHandler.END


# ---------------------------------------------------------------- modalidades

async def modalidades_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tienda_id = int(re.match(PAT_MODALIDADES, query.data).group(1))
    db = SessionLocal()
    try:
        _verificar(db, update.effective_user.id, tienda_id)
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(f"❌ {mensaje_error(e)}", reply_markup=_teclado([[("⬅️ Volver", CB_MIS_TIENDAS)]]))
        return ConversationHandler.END
    finally:
        db.close()
    context.user_data.update(tienda_id=tienda_id, flujo=FLUJO_MODALIDADES, modalidades={})
    await query.edit_message_text(
        "🚚 Modalidades\n¿Ofreces recogida en tienda?",
        reply_markup=_teclado([[("Sí", "mod_recogida_si"), ("No", "mod_recogida_no")], [("⬅️ Volver al menú", cb_tienda(tienda_id))]]),
    )
    return MOD_RECOGIDA


async def modalidades_recogida(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.setdefault("modalidades", {})["recogida_tienda"] = query.data.endswith("_si")
    tienda_id = context.user_data["tienda_id"]
    await query.edit_message_text(
        "¿Ofreces envío a domicilio?",
        reply_markup=_teclado([[("Sí", "mod_domicilio_si"), ("No", "mod_domicilio_no")], [("⬅️ Volver al menú", cb_tienda(tienda_id))]]),
    )
    return MOD_DOMICILIO


async def modalidades_domicilio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.setdefault("modalidades", {})["domicilio"] = query.data.endswith("_si")
    await query.edit_message_text(
        "Escribe el valor del pedido mínimo (0 si no hay mínimo):",
        reply_markup=_teclado_volver(context.user_data["tienda_id"]),
    )
    return MOD_MINIMO


async def modalidades_minimo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tienda_id = context.user_data["tienda_id"]
    try:
        minimo = float(update.message.text.strip().replace(",", "."))
    except ValueError:
        await update.message.reply_text("Escribe solo un número, por ejemplo 15000", reply_markup=_teclado_volver(tienda_id))
        return MOD_MINIMO
    datos = {**context.user_data.get("modalidades", {}), "pedido_minimo": minimo}
    db = SessionLocal()
    try:
        configurar_modalidades(db, tienda_id, _verificar(db, update.effective_user.id, tienda_id), ModalidadEntregaConfig(**datos))
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(f"❌ {mensaje_error(e)}", reply_markup=_teclado_volver(tienda_id))
        return MOD_MINIMO
    finally:
        db.close()
    context.user_data.pop("flujo", None)
    context.user_data.pop("modalidades", None)
    si_no = lambda v: "Sí" if v else "No"  # noqa: E731
    await update.message.reply_text(
        f"✅ Modalidades guardadas:\n• Recogida en tienda: {si_no(datos['recogida_tienda'])}\n"
        f"• Domicilio: {si_no(datos['domicilio'])}\n• Pedido mínimo: {minimo:g}",
        reply_markup=_teclado_volver(tienda_id),
    )
    return ConversationHandler.END


# ---------------------------------------------------------------- zonas

async def zonas_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tienda_id = int(re.match(PAT_ZONAS, query.data).group(1))
    db = SessionLocal()
    try:
        _verificar(db, update.effective_user.id, tienda_id)
        zonas = db.query(ZonaEnvio).filter(ZonaEnvio.tienda_id == tienda_id).all()
        actuales = "\n".join(f"• {z.nombre}: {z.tarifa:g}" for z in zonas) or "(ninguna)"
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(f"❌ {mensaje_error(e)}", reply_markup=_teclado([[("⬅️ Volver", CB_MIS_TIENDAS)]]))
        return ConversationHandler.END
    finally:
        db.close()
    context.user_data.update(tienda_id=tienda_id, flujo=FLUJO_ZONAS)
    await query.edit_message_text(
        f"📍 Zonas y tarifas\nZonas actuales:\n{actuales}\n\n"
        "Envía una nueva zona con el formato  nombre, tarifa  (ej: Zona Norte, 5000)",
        reply_markup=_teclado_volver(tienda_id),
    )
    return ZONA_INPUT


async def zonas_recibir(update: Update, context: ContextTypes.DEFAULT_TYPE):
    tienda_id = context.user_data["tienda_id"]
    nombre, _, tarifa = update.message.text.rpartition(",")
    try:
        datos = ZonaEnvioCreate(nombre=nombre.strip(), tarifa=float(tarifa.strip().replace(" ", "")))
    except (ValueError, ValidationError):
        await update.message.reply_text(
            "Formato inválido. Usa  nombre, tarifa  (ej: Zona Norte, 5000)", reply_markup=_teclado_volver(tienda_id)
        )
        return ZONA_INPUT
    db = SessionLocal()
    try:
        zona = registrar_zona(db, tienda_id, _verificar(db, update.effective_user.id, tienda_id), datos)
        nombre_guardado, tarifa_guardada = zona.nombre, zona.tarifa
    except Exception as e:  # noqa: BLE001
        await update.message.reply_text(
            f"❌ {mensaje_error(e)}\nEscribe otra zona (nombre, tarifa) o vuelve al menú.",
            reply_markup=_teclado([
                [("🔁 Intentar de nuevo", f"conf_zonas_{tienda_id}")],
                [("⬅️ Volver al menú", cb_tienda(tienda_id))],
            ]),
        )
        return ZONA_INPUT
    finally:
        db.close()
    context.user_data.pop("flujo", None)
    await update.message.reply_text(
        f"✅ Zona «{nombre_guardado}» registrada con tarifa {tarifa_guardada:g}.",
        reply_markup=_teclado([[("➕ Agregar otra zona", f"conf_zonas_{tienda_id}")], [("⬅️ Volver al menú", cb_tienda(tienda_id))]]),
    )
    return ConversationHandler.END


# ---------------------------------------------------------------- fallback / errores

async def unknown_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer("Opción no válida, usa /start", show_alert=True)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Exception while handling an update", exc_info=context.error)
    if isinstance(update, Update):
        if update.callback_query:
            try:
                await update.callback_query.answer()
            except Exception:  # noqa: BLE001
                pass
        if update.effective_message:
            await update.effective_message.reply_text(mensaje_error(context.error))


# ---------------------------------------------------------------- construcción

def _fallbacks_navegacion() -> list[BaseHandler]:
    return [
        CommandHandler("start", start),
        CallbackQueryHandler(mis_tiendas, pattern=f"^{CB_MIS_TIENDAS}$"),
        CallbackQueryHandler(menu_configuracion, pattern=PAT_TIENDA),
    ]


def _texto(flujo_filter: _FlujoActivo):
    return filters.TEXT & ~filters.COMMAND & flujo_filter


def create_bot_app() -> Application:
    application = Application.builder().token(settings.BOT_TOKEN).build()

    f_registro, f_horarios = _FlujoActivo(FLUJO_REGISTRO), _FlujoActivo(FLUJO_HORARIOS)
    f_modalidades, f_zonas, f_categorias = _FlujoActivo(FLUJO_MODALIDADES), _FlujoActivo(FLUJO_ZONAS), _FlujoActivo(FLUJO_CATEGORIAS)
    for f in (f_registro, f_horarios, f_modalidades, f_zonas, f_categorias):
        f.application = application

    comunes = dict(per_chat=True, per_user=True, per_message=False, allow_reentry=True)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message=".*per_message.*", category=PTBUserWarning)
        registro = ConversationHandler(
            entry_points=[CallbackQueryHandler(reg_start, pattern=f"^{CB_REG_START}$")],
            states={
                NOMBRE: [MessageHandler(_texto(f_registro), reg_nombre)],
                DIRECCION: [MessageHandler(_texto(f_registro), reg_direccion)],
                TELEFONO: [MessageHandler(_texto(f_registro), reg_telefono)],
                CATEGORIA: [MessageHandler(_texto(f_registro), reg_categoria)],
                CONFIRMAR: [
                    CallbackQueryHandler(reg_confirmar, pattern=f"^{CB_CONFIRMAR}$"),
                    CallbackQueryHandler(reg_cancelar, pattern=f"^{CB_CANCELAR_REG}$"),
                ],
            },
            fallbacks=_fallbacks_navegacion(),
            name="registro", **comunes,
        )
        categorias = ConversationHandler(
            entry_points=[CallbackQueryHandler(categorias_inicio, pattern=PAT_CATEGORIAS)],
            states={
                CAT_NOMBRE: [MessageHandler(_texto(f_categorias), categorias_nombre)],
                CAT_CONFIRMAR: [
                    CallbackQueryHandler(categorias_confirmar, pattern=f"^{CB_CONFIRMAR_CAT}$"),
                    CallbackQueryHandler(categorias_cancelar, pattern=f"^{CB_CANCELAR_CAT}$"),
                ],
            },
            fallbacks=_fallbacks_navegacion(),
            name="categorias", **comunes,
        )
        horarios = ConversationHandler(
            entry_points=[CallbackQueryHandler(horarios_inicio, pattern=PAT_HORARIOS)],
            states={HORARIOS_INPUT: [MessageHandler(_texto(f_horarios), horarios_recibir)]},
            fallbacks=_fallbacks_navegacion(),
            name="horarios", **comunes,
        )
        modalidades = ConversationHandler(
            entry_points=[CallbackQueryHandler(modalidades_inicio, pattern=PAT_MODALIDADES)],
            states={
                MOD_RECOGIDA: [CallbackQueryHandler(modalidades_recogida, pattern=PAT_MOD_RECOGIDA)],
                MOD_DOMICILIO: [CallbackQueryHandler(modalidades_domicilio, pattern=PAT_MOD_DOMICILIO)],
                MOD_MINIMO: [MessageHandler(_texto(f_modalidades), modalidades_minimo)],
            },
            fallbacks=_fallbacks_navegacion(),
            name="modalidades", **comunes,
        )
        zonas = ConversationHandler(
            entry_points=[CallbackQueryHandler(zonas_inicio, pattern=PAT_ZONAS)],
            states={ZONA_INPUT: [MessageHandler(_texto(f_zonas), zonas_recibir)]},
            fallbacks=_fallbacks_navegacion(),
            name="zonas", **comunes,
        )

    for handler in (registro, categorias, horarios, modalidades, zonas, *_fallbacks_navegacion()):
        application.add_handler(handler, group=0)
    application.add_handler(UnhandledCallbackQueryHandler(unknown_callback, application, group=0), group=1)
    application.add_error_handler(error_handler)
    return application


bot_app = create_bot_app()

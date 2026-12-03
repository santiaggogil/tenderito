"""Bot de Telegram: registro de tiendas, menú de la tienda, configuración y comandos del cliente.

Despacho de handlers (python-telegram-bot):
  * Grupo 0: en cada grupo solo se ejecuta el PRIMER handler que acepta el update.
    Aquí van, en orden, las conversaciones (registro, catálogo e inventario de ``catalogo.py``,
    horarios, modalidades, zonas) y después los handlers de navegación (/start, mis tiendas,
    selección de tienda y pantallas del catálogo).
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
from telegram import Update
from telegram.ext import (
    Application,
    BaseHandler,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    ConversationHandler,
    MessageHandler,
)
from telegram.warnings import PTBUserWarning

from app.bot import (catalogo, cliente, entregas, inicio, intenciones, misdatos, pedidos, personal, promociones,
                     reportes, tienda as tienda_bot)
from app.bot.comun import (  # noqa: F401  (se reexportan para pruebas y compatibilidad)
    CB_MIS_TIENDAS,
    PAT_TIENDA,
    _FlujoActivo,
    cb_tienda,
    permisos_en_tienda,
    responder as _responder,
    teclado as _teclado,
    teclado_volver as _teclado_volver,
    texto_en_flujo as _texto,
    texto_error,
    tiendas_usuario,
    verificar,
)
from app.core.config import settings
from app.core.exceptions import mensaje_error
from app.db.session import SessionLocal
from app.models.tienda import ZonaEnvio
from app.services import contexto_service, qr_service
from app.schemas.tienda import HorarioConfig, ModalidadEntregaConfig, TiendaCreate, ZonaEnvioCreate
from app.services.tienda_service import (
    configurar_horarios,
    configurar_modalidades,
    registrar_tienda,
    registrar_zona,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Estados
(NOMBRE, DIRECCION, TELEFONO, CATEGORIA, CONFIRMAR,
 HORARIOS_INPUT, MOD_RECOGIDA, MOD_DOMICILIO, MOD_MINIMO, ZONA_INPUT, MOD_ASIGNACION) = range(11)

# Flujos (para filtrar el texto libre)
FLUJO_REGISTRO, FLUJO_HORARIOS, FLUJO_MODALIDADES, FLUJO_ZONAS = "registro", "horarios", "modalidades", "zonas"

DIAS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]

# callback_data ↔ patterns (un único lugar para que no se desincronicen)
CB_REG_START = "reg_start"
CB_CONFIRMAR = "reg_confirmar"
CB_CANCELAR_REG = "reg_cancelar"
PAT_HORARIOS = r"^conf_horarios_(\d+)$"
PAT_MODALIDADES = r"^conf_modalidades_(\d+)$"
PAT_ZONAS = r"^conf_zonas_(\d+)$"
PAT_MOD_RECOGIDA = r"^mod_recogida_(si|no)$"
PAT_MOD_DOMICILIO = r"^mod_domicilio_(si|no)$"
PAT_MOD_ASIGNACION = r"^mod_asignacion_(si|no)$"


# ---------------------------------------------------------------- utilidades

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


def _verificar(db, telegram_id, tienda_id: int) -> int:
    """Lanza HTTPException si el usuario no puede configurar la tienda; devuelve su id interno."""
    return verificar(db, telegram_id, tienda_id, "catalogo")


# ---------------------------------------------------------------- navegación

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """HU-32: bienvenida para el usuario nuevo; el existente va directo al menú de su rol activo (HU-33)."""
    context.user_data.pop("flujo", None)
    if context.args and context.args[0].lower().startswith(personal.PREFIJO_ENLACE):
        await personal.aceptar_codigo(update, context, context.args[0])  # deep link t.me/<bot>?start=inv_<codigo>
        return ConversationHandler.END
    if context.args and context.args[0].lower().startswith(qr_service.PREFIJO_TIENDA):
        tienda_id = qr_service.tienda_del_parametro(context.args[0])  # QR de la tienda (HU-38)
        return await tienda_bot.abrir_desde_enlace(update, context, tienda_id or 0)
    return await inicio.mostrar_inicio(update, context)


async def mis_tiendas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    db = SessionLocal()
    try:
        tiendas = tiendas_usuario(db, update.effective_user.id)
    finally:
        db.close()
    if not tiendas:
        await query.edit_message_text(
            "🏪 Aún no tienes tiendas.\n👉 Registra la tuya o pide a un administrador tu código de invitación.",
            reply_markup=_teclado([[("🏪 Registrar mi tienda", CB_REG_START)],
                                   [("🔑 Tengo un código de invitación", personal.CB_TENGO_CODIGO)]]),
        )
    else:
        await query.edit_message_text(
            "🏪 Tus tiendas. ¿En cuál quieres trabajar?",
            reply_markup=_teclado([*[[(t.nombre, cb_tienda(t.id))] for t in tiendas], [("⬅️ Volver al menú", inicio.CB_MENU)]]),
        )
    return ConversationHandler.END


async def menu_configuracion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Menú de una tienda: fija el contexto (Administrador o Empleado de esa tienda) y muestra sus opciones."""
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    tienda_id = int(re.match(PAT_TIENDA, query.data).group(1))
    return await inicio.menu_tienda(update, context, tienda_id)


# ---------------------------------------------------------------- registro

async def reg_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data["flujo"] = FLUJO_REGISTRO
    context.user_data["registro"] = {}
    await update.callback_query.message.reply_text("🏪 ¡Vamos a registrar tu tienda! Son 4 datos.\n1/4 ¿Cómo se llama tu tienda?")
    return NOMBRE


async def reg_nombre(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["registro"]["nombre"] = update.message.text.strip()
    await update.message.reply_text("2/4 📍 ¿En qué dirección queda?")
    return DIRECCION


async def reg_direccion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["registro"]["direccion"] = update.message.text.strip()
    await update.message.reply_text("3/4 📞 ¿A qué teléfono te pueden llamar?")
    return TELEFONO


async def reg_telefono(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data["registro"]["telefono"] = update.message.text.strip()
    await update.message.reply_text("4/4 🏷 ¿Qué tipo de tienda es? (por ejemplo: tienda de barrio, panadería, droguería)")
    return CATEGORIA


async def reg_categoria(update: Update, context: ContextTypes.DEFAULT_TYPE):
    data = context.user_data["registro"]
    data["categoria"] = update.message.text.strip()
    await update.message.reply_text(
        f"📝 Resumen de tu tienda:\n• Nombre: {data['nombre']}\n• Dirección: {data['direccion']}\n"
        f"• Teléfono: {data['telefono']}\n• Categoría: {data['categoria']}\n¿Confirmar?",
        reply_markup=_teclado([[("✅ Confirmar", CB_CONFIRMAR), ("✖️ Cancelar", CB_CANCELAR_REG)]]),
    )
    return CONFIRMAR


async def reg_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.pop("flujo", None)
    datos = context.user_data.pop("registro", {})
    db = SessionLocal()
    try:
        tienda = registrar_tienda(
            db, TiendaCreate(**datos),
            {"id": update.effective_user.id, "first_name": update.effective_user.first_name},
        )
        # La tienda recién registrada queda como contexto activo (Administrador · <tienda>).
        contexto_service.elegir_contexto(db, update.effective_user.id, "admin", tienda.id)
        await query.edit_message_text(
            f"✅ ¡Listo! «{tienda.nombre}» quedó registrada y ya eres su administrador.\n"
            "👉 Sigue con los horarios, las zonas y tus productos desde el menú de la tienda.",
            reply_markup=_teclado([[("🏪 Ir al menú de mi tienda", cb_tienda(tienda.id))]]),
        )
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(texto_error(e, "registrar tienda"))
    finally:
        db.close()
    return ConversationHandler.END


async def reg_cancelar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    context.user_data.pop("flujo", None)
    context.user_data.pop("registro", None)
    await update.callback_query.edit_message_text("Listo, cancelé el registro; no se guardó nada.\n👉 Usa /start para volver al inicio.")
    return ConversationHandler.END


async def _qr_si_quedo_lista(update: Update, context: ContextTypes.DEFAULT_TYPE, tienda_id: int, lista: bool):
    """AC-113: al llegar al 100 % se envía el QR de la tienda."""
    if lista:
        try:
            await tienda_bot.enviar_qr(context.bot, update.effective_chat.id, tienda_id)
        except Exception:  # noqa: BLE001  (el paso ya quedó guardado; el QR sigue en el menú)
            logger.exception("No se pudo enviar el QR de la tienda %s", tienda_id)


# ---------------------------------------------------------------- horarios

async def horarios_inicio(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tienda_id = int(re.match(PAT_HORARIOS, query.data).group(1))
    db = SessionLocal()
    try:
        _verificar(db, update.effective_user.id, tienda_id)
    except Exception as e:  # noqa: BLE001
        await query.edit_message_text(texto_error(e), reply_markup=_teclado([[("⬅️ Volver", CB_MIS_TIENDAS)]]))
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
        await update.message.reply_text(texto_error(e), reply_markup=_teclado_volver(tienda_id))
        return HORARIOS_INPUT
    finally:
        db.close()
    context.user_data.pop("flujo", None)
    resumen = "\n".join(f"• {DIAS[h['dia_semana']]}: {h['apertura']:%H:%M}-{h['cierre']:%H:%M}" for h in horarios)
    extra, lista = tienda_bot.avance(context, update.effective_user.id, tienda_id)
    await update.message.reply_text(f"✅ Horarios guardados:\n{resumen}{extra}", reply_markup=_teclado_volver(tienda_id))
    await _qr_si_quedo_lista(update, context, tienda_id, lista)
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
        await query.edit_message_text(texto_error(e), reply_markup=_teclado([[("⬅️ Volver", CB_MIS_TIENDAS)]]))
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
    domicilio = query.data.endswith("_si")
    context.user_data.setdefault("modalidades", {})["domicilio"] = domicilio
    if domicilio:
        await query.edit_message_text(
            "¿Asignas un domiciliario a cada pedido?\n"
            "• Sí: el domiciliario asignado marca Despachado y Entregado.\n"
            "• No: tú o tus empleados marcan Despachado y Entregado.",
            reply_markup=_teclado([[("Sí", "mod_asignacion_si"), ("No", "mod_asignacion_no")],
                                   [("⬅️ Volver al menú", cb_tienda(context.user_data["tienda_id"]))]]),
        )
        return MOD_ASIGNACION
    context.user_data["modalidades"]["asignacion_domiciliario"] = False
    await query.edit_message_text(
        "Escribe el valor del pedido mínimo (0 si no hay mínimo):",
        reply_markup=_teclado_volver(context.user_data["tienda_id"]),
    )
    return MOD_MINIMO


async def modalidades_asignacion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    context.user_data.setdefault("modalidades", {})["asignacion_domiciliario"] = query.data.endswith("_si")
    await query.edit_message_text(
        "Escribe el valor del pedido mínimo para domicilio (0 si no hay mínimo):",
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
        await update.message.reply_text(texto_error(e), reply_markup=_teclado_volver(tienda_id))
        return MOD_MINIMO
    finally:
        db.close()
    context.user_data.pop("flujo", None)
    context.user_data.pop("modalidades", None)
    si_no = lambda v: "Sí" if v else "No"  # noqa: E731
    extra, lista = tienda_bot.avance(context, update.effective_user.id, tienda_id)
    await update.message.reply_text(
        f"✅ Modalidades guardadas:\n• Recogida en tienda: {si_no(datos['recogida_tienda'])}\n"
        f"• Domicilio: {si_no(datos['domicilio'])}\n"
        f"• Asignación de domiciliario: {si_no(datos.get('asignacion_domiciliario'))}\n• Pedido mínimo: {minimo:g}{extra}",
        reply_markup=_teclado_volver(tienda_id),
    )
    await _qr_si_quedo_lista(update, context, tienda_id, lista)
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
        await query.edit_message_text(texto_error(e), reply_markup=_teclado([[("⬅️ Volver", CB_MIS_TIENDAS)]]))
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
            f"{texto_error(e, 'registrar zona')}\nEscribe otra zona (nombre, tarifa) o vuelve al menú.",
            reply_markup=_teclado([
                [("🔁 Intentar de nuevo", f"conf_zonas_{tienda_id}")],
                [("⬅️ Volver al menú", cb_tienda(tienda_id))],
            ]),
        )
        return ZONA_INPUT
    finally:
        db.close()
    context.user_data.pop("flujo", None)
    extra, lista = tienda_bot.avance(context, update.effective_user.id, tienda_id)
    await update.message.reply_text(
        f"✅ Zona «{nombre_guardado}» registrada con tarifa {tarifa_guardada:g}.{extra}",
        reply_markup=_teclado([[("➕ Agregar otra zona", f"conf_zonas_{tienda_id}")], [("⬅️ Volver al menú", cb_tienda(tienda_id))]]),
    )
    await _qr_si_quedo_lista(update, context, tienda_id, lista)
    return ConversationHandler.END


# ---------------------------------------------------------------- fallback / errores

async def unknown_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer("Opción no válida o vencida. Usa /start para volver a tu menú.", show_alert=True)


async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Exception while handling an update", exc_info=context.error)
    if isinstance(update, Update):
        if update.callback_query:
            try:
                await update.callback_query.answer()
            except Exception:  # noqa: BLE001
                pass
        if update.effective_message:
            try:
                await update.effective_message.reply_text(
                    f"❌ {mensaje_error(context.error)}\n👉 Inténtalo de nuevo o escribe /start para volver a tu menú.")
            except Exception:  # noqa: BLE001
                logger.exception("No se pudo informar el error al usuario")


# ---------------------------------------------------------------- construcción

def _fallbacks_navegacion() -> list[BaseHandler]:
    return [
        CommandHandler("start", start),
        *inicio.handlers_navegacion(),
        *tienda_bot.handlers_navegacion(),
        CallbackQueryHandler(mis_tiendas, pattern=f"^{CB_MIS_TIENDAS}$"),
        CallbackQueryHandler(menu_configuracion, pattern=PAT_TIENDA),
        *catalogo.handlers_navegacion(),
        *pedidos.handlers_navegacion(),
        *personal.handlers_navegacion(),
        *entregas.handlers_navegacion(),
        *promociones.handlers_navegacion(),
        *misdatos.handlers_navegacion(),
        *reportes.handlers_navegacion(),
    ]


def create_bot_app() -> Application:
    application = Application.builder().token(settings.BOT_TOKEN).build()

    f_registro, f_horarios = _FlujoActivo(FLUJO_REGISTRO), _FlujoActivo(FLUJO_HORARIOS)
    f_modalidades, f_zonas = _FlujoActivo(FLUJO_MODALIDADES), _FlujoActivo(FLUJO_ZONAS)
    for f in (f_registro, f_horarios, f_modalidades, f_zonas):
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
        conversaciones_catalogo = catalogo.crear_conversaciones(application, _fallbacks_navegacion, comunes)
        conversaciones_pedidos = pedidos.crear_conversaciones(application, _fallbacks_navegacion, comunes)
        conversaciones_personal = personal.crear_conversaciones(application, _fallbacks_navegacion, comunes)
        conversaciones_entregas = entregas.crear_conversaciones(application, _fallbacks_navegacion, comunes)
        conversaciones_lote6 = [
            *promociones.crear_conversaciones(application, _fallbacks_navegacion, comunes),
            *misdatos.crear_conversaciones(application, _fallbacks_navegacion, comunes),
            *reportes.crear_conversaciones(application, _fallbacks_navegacion, comunes),
            *tienda_bot.crear_conversaciones(application, _fallbacks_navegacion, comunes),
        ]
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
                MOD_ASIGNACION: [CallbackQueryHandler(modalidades_asignacion, pattern=PAT_MOD_ASIGNACION)],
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

    # Conversaciones primero; navegación y comandos del cliente después (el receptor de comprobantes
    # va al final para que una foto de un flujo activo la atienda ese flujo); "opción no válida" en el grupo 1.
    for handler in (registro, *conversaciones_catalogo, *conversaciones_pedidos, *conversaciones_personal,
                    *conversaciones_entregas, *conversaciones_lote6, horarios, modalidades, zonas, *_fallbacks_navegacion(),
                    *inicio.handlers_ayuda(), *cliente.handlers_cliente()):
        application.add_handler(handler, group=0)
    application.add_handler(inicio.handler_pantalla(), group=-1)  # anota la pantalla para /ayuda (HU-35)
    application.add_handler(UnhandledCallbackQueryHandler(unknown_callback, application, group=0), group=1)
    # Texto suelto que ningún flujo consumió → respuesta por palabras clave (inicio, pedidos, catálogo, ayuda).
    for handler, grupo in intenciones.handlers_texto_libre(application):
        application.add_handler(handler, group=grupo)
    application.add_error_handler(error_handler)
    return application


bot_app = create_bot_app()

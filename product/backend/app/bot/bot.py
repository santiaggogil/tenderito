import logging
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CommandHandler, CallbackQueryHandler, ConversationHandler, MessageHandler, filters, ContextTypes
from app.core.config import settings
from app.db.session import SessionLocal
from app.models.tienda import Tienda, Usuario, RolTienda
from app.services.tienda_service import registrar_tienda, configurar_horarios, configurar_modalidades, registrar_zona
from app.schemas.tienda import TiendaCreate, HorarioConfig, ModalidadEntregaConfig, ZonaEnvioCreate
from app.services.auth_service import verificar_acceso

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

(NOMBRE, DIRECCION, TELEFONO, CATEGORIA, CONFIRMAR, CONFIG_MENU, HORARIOS, MODALIDADES, ZONAS) = range(9)

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    db = SessionLocal()
    try:
        user = db.query(Usuario).filter(Usuario.telegram_id == str(update.effective_user.id)).first()
        tiendas = []
        if user:
            tiendas = db.query(Tienda).join(RolTienda).filter(RolTienda.usuario_id == user.id, RolTienda.rol == 'admin').all()
        
        if not tiendas:
            keyboard = [[InlineKeyboardButton("Registrar tienda", callback_data="reg_start")]]
            await update.message.reply_text("Bienvenido! No tienes tiendas registradas.", reply_markup=InlineKeyboardMarkup(keyboard))
        else:
            keyboard = [[InlineKeyboardButton("Mis tiendas", callback_data="mis_tiendas")], [InlineKeyboardButton("Registrar otra tienda", callback_data="reg_start")]]
            await update.message.reply_text("Bienvenido! Selecciona una opción:", reply_markup=InlineKeyboardMarkup(keyboard))
    finally:
        db.close()

async def mis_tiendas(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    db = SessionLocal()
    try:
        user = db.query(Usuario).filter(Usuario.telegram_id == str(update.effective_user.id)).first()
        tiendas = db.query(Tienda).join(RolTienda).filter(RolTienda.usuario_id == user.id, RolTienda.rol == 'admin').all()
        if not tiendas:
            await query.edit_message_text("No tienes tiendas registradas.")
            return
        keyboard = [[InlineKeyboardButton(t.nombre, callback_data=f"tienda_{t.id}")] for t in tiendas]
        await query.edit_message_text("Selecciona una tienda:", reply_markup=InlineKeyboardMarkup(keyboard))
    finally:
        db.close()

async def menu_configuracion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()
    tienda_id = query.data.split("_")[1]
    context.user_data['tienda_id'] = tienda_id
    keyboard = [
        [InlineKeyboardButton("Horarios", callback_data="conf_horarios")],
        [InlineKeyboardButton("Modalidades y pedido mínimo", callback_data="conf_modalidades")],
        [InlineKeyboardButton("Zonas y tarifas", callback_data="conf_zonas")],
        [InlineKeyboardButton("Volver", callback_data="mis_tiendas")]
    ]
    await query.edit_message_text("Configuración de tienda:", reply_markup=InlineKeyboardMarkup(keyboard))
    return CONFIG_MENU

async def reg_start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    await update.callback_query.message.reply_text("Nombre de la tienda:")
    return NOMBRE

async def reg_nombre(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['nombre'] = update.message.text
    await update.message.reply_text("Dirección:")
    return DIRECCION

async def reg_direccion(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['direccion'] = update.message.text
    await update.message.reply_text("Teléfono:")
    return TELEFONO

async def reg_telefono(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['telefono'] = update.message.text
    await update.message.reply_text("Categoría:")
    return CATEGORIA

async def reg_categoria(update: Update, context: ContextTypes.DEFAULT_TYPE):
    context.user_data['categoria'] = update.message.text
    data = context.user_data
    await update.message.reply_text(f"Resumen: {data['nombre']}, {data['direccion']}. ¿Confirmar?", reply_markup=InlineKeyboardMarkup([[InlineKeyboardButton("Confirmar", callback_data="confirmar"), InlineKeyboardButton("Cancelar", callback_data="cancelar")]]))
    return CONFIRMAR

async def reg_confirmar(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer()
    db = SessionLocal()
    try:
        registrar_tienda(db, TiendaCreate(**context.user_data), {'id': update.effective_user.id, 'first_name': update.effective_user.first_name})
        await update.callback_query.message.reply_text("Tienda registrada con éxito.")
    except Exception as e:
        await update.callback_query.message.reply_text(f"Error: {str(e)}")
    finally:
        db.close()
    return ConversationHandler.END

async def unknown_callback(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.callback_query.answer("Opción no válida, usa /start")
    await update.callback_query.message.reply_text("Opción no válida, usa /start")

async def error_handler(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error(f"Exception while handling an update: {context.error}")
    if update and isinstance(update, Update) and update.effective_message:
        await update.effective_message.reply_text("Ocurrió un error, intenta de nuevo")

def create_bot_app():
    application = Application.builder().token(settings.BOT_TOKEN).build()
    conv_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(reg_start, pattern="^reg_start$")],
        states={NOMBRE: [MessageHandler(filters.TEXT, reg_nombre)], DIRECCION: [MessageHandler(filters.TEXT, reg_direccion)], TELEFONO: [MessageHandler(filters.TEXT, reg_telefono)], CATEGORIA: [MessageHandler(filters.TEXT, reg_categoria)], CONFIRMAR: [CallbackQueryHandler(reg_confirmar, pattern="^confirmar$")]},
        fallbacks=[],
        per_message=True
    )
    config_handler = ConversationHandler(
        entry_points=[CallbackQueryHandler(menu_configuracion, pattern="^tienda_\\d+$")],
        states={CONFIG_MENU: [CallbackQueryHandler(mis_tiendas, pattern="^mis_tiendas$")]},
        fallbacks=[],
        per_message=True
    )
    application.add_handler(CommandHandler('start', start))
    application.add_handler(CallbackQueryHandler(mis_tiendas, pattern="^mis_tiendas$"))
    application.add_handler(conv_handler)
    application.add_handler(config_handler)
    application.add_handler(CallbackQueryHandler(unknown_callback, pattern=".*"))
    application.add_error_handler(error_handler)
    return application

bot_app = create_bot_app()
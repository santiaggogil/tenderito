from telegram import BotCommand, ReplyKeyboardMarkup, KeyboardButton, Update
from telegram.ext import Application, CommandHandler, ContextTypes
from app.core.config import settings

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    keyboard = [
        [KeyboardButton('/start'), KeyboardButton('/catalogo')],
        [KeyboardButton('/mis_pedidos')]
    ]
    reply_markup = ReplyKeyboardMarkup(keyboard, resize_keyboard=True, is_persistent=True)
    await update.message.reply_text('Bienvenido! Usa el menú:', reply_markup=reply_markup)

def create_bot_app():
    application = Application.builder().token(settings.BOT_TOKEN).build()
    application.add_handler(CommandHandler('start', start))
    return application

bot_app = create_bot_app()
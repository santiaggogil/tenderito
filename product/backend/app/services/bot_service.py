from telegram import Update, Bot, BotCommand
from telegram.ext import Application, CommandHandler, ContextTypes
from app.core.config import settings

async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    await update.message.reply_text("Bienvenido! Usa el menú: /catalogo, /mis_pedidos")

async def setup_bot():
    application = Application.builder().token(settings.BOT_TOKEN).build()
    application.add_handler(CommandHandler("start", start))
    await application.bot.set_my_commands([
        BotCommand("start", "Inicio"),
        BotCommand("catalogo", "Ver catálogo"),
        BotCommand("mis_pedidos", "Mis pedidos")
    ])
    return application
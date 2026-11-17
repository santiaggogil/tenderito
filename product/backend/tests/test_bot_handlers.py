from app.bot.bot import create_bot_app
from telegram.ext import CallbackQueryHandler

def test_unknown_callback_is_last_group():
    app = create_bot_app()
    handlers = app.handlers
    # El grupo 1 debe contener el unknown_callback
    group_1 = handlers.get(1, [])
    assert any(isinstance(h, CallbackQueryHandler) and h.pattern.pattern == ".*" for h in group_1)
import asyncio
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import HTTPException
from telegram import Update, User
from telegram.ext import ConversationHandler, ExtBot

from app.bot import bot as bot_module
from app.bot.bot import UnhandledCallbackQueryHandler, create_bot_app
from app.core.exceptions import mensaje_error
from app.models.tienda import Horario, RolTienda, Tienda, Usuario

TG_USER = {"id": 123, "is_bot": False, "first_name": "Admin"}
CHAT = {"id": 123, "type": "private"}
_seq = iter(range(1, 10_000))


def _callback(data: str) -> dict:
    n = next(_seq)
    return {"update_id": n, "callback_query": {
        "id": str(n), "from": TG_USER, "chat_instance": "ci", "data": data,
        "message": {"message_id": 50, "date": 0, "chat": CHAT, "from": {"id": 1, "is_bot": True, "first_name": "Bot"}, "text": "menu"},
    }}


def _texto(text: str) -> dict:
    n = next(_seq)
    return {"update_id": n, "message": {"message_id": 100 + n, "date": 0, "chat": CHAT, "from": TG_USER, "text": text}}


@pytest.fixture
def tienda_admin(db_session):
    db_session.add_all([
        Usuario(id=1, telegram_id="123", nombre="Admin"),
        Tienda(id=7, nombre="T", direccion="D", telefono="1234567", categoria="C"),
        RolTienda(usuario_id=1, tienda_id=7, rol="admin", activo=True),
    ])
    db_session.commit()
    return db_session


@pytest.fixture
def bot_env():
    """Application real (dispatch real) con la API de Telegram simulada."""
    me = User(id=1, is_bot=True, first_name="Bot", username="test_bot")

    async def fake_get_me(self, *args, **kwargs):
        self._bot_user = me  # lo mismo que cachea Bot.get_me real
        return me

    with patch.object(ExtBot, "get_me", fake_get_me), \
         patch.object(ExtBot, "answer_callback_query", AsyncMock(return_value=True)) as answer, \
         patch.object(ExtBot, "edit_message_text", AsyncMock(return_value=True)) as edit, \
         patch.object(ExtBot, "send_message", AsyncMock()) as send:
        app = create_bot_app()
        loop = asyncio.new_event_loop()
        loop.run_until_complete(app.initialize())

        def process(payload):
            loop.run_until_complete(app.process_update(Update.de_json(payload, app.bot)))

        yield app, process, {"answer": answer, "edit": edit, "send": send}
        loop.run_until_complete(app.shutdown())
        loop.close()


def _conv(app, name) -> ConversationHandler:
    return next(h for h in app.handlers[0] if isinstance(h, ConversationHandler) and h.name == name)


def test_unknown_callback_is_last_group():
    app = create_bot_app()
    assert max(app.handlers) == 1
    assert [type(h) for h in app.handlers[1]] == [UnhandledCallbackQueryHandler]


def test_entry_points_coinciden_con_callback_data():
    app = create_bot_app()
    for name, data in [("horarios", "conf_horarios_7"), ("modalidades", "conf_modalidades_7"),
                       ("zonas", "conf_zonas_7"), ("registro", "reg_start")]:
        upd = Update.de_json(_callback(data), app.bot)
        assert _conv(app, name).check_update(upd), name


def test_callback_horarios_lo_atiende_su_conversacion(bot_env, tienda_admin):
    app, process, api = bot_env
    # Los handlers guardan la referencia a la función: se espían las del handler real.
    entry = _conv(app, "horarios").entry_points[0]
    entry.callback = AsyncMock(side_effect=bot_module.horarios_inicio)
    unknown = app.handlers[1][0]
    unknown.callback = AsyncMock(side_effect=bot_module.unknown_callback)

    process(_callback("conf_horarios_7"))

    entry.callback.assert_awaited_once()
    unknown.callback.assert_not_awaited()

    # Un solo answerCallbackQuery, sin "Opción no válida" y sin mensajes extra.
    assert api["answer"].await_count == 1
    assert "no válida" not in str(api["answer"].await_args)
    api["send"].assert_not_awaited()
    api["edit"].assert_awaited_once()
    assert "Horarios" in api["edit"].await_args.kwargs.get("text", "")

    # La conversación quedó esperando el texto y lo procesa.
    process(_texto("0 08:00-18:00\n5 09:00-13:00"))
    assert tienda_admin.query(Horario).filter(Horario.tienda_id == 7).count() == 2
    assert "Horarios guardados" in api["send"].await_args.kwargs["text"]


@pytest.mark.parametrize("data", ["mis_tiendas", "tienda_7", "conf_modalidades_7", "conf_zonas_7"])
def test_callbacks_conocidos_se_procesan_una_vez(bot_env, tienda_admin, data):
    app, process, api = bot_env
    process(_callback(data))
    assert api["answer"].await_count == 1
    assert "no válida" not in str(api["answer"].await_args)
    api["send"].assert_not_awaited()


def test_callback_desconocido_responde_opcion_no_valida(bot_env):
    app, process, api = bot_env
    process(_callback("algo_raro"))
    assert api["answer"].await_count == 1
    assert "Opción no válida" in str(api["answer"].await_args)


def test_start_admin_muestra_mis_tiendas_y_registrar(bot_env, tienda_admin):
    app, process, api = bot_env
    process(_texto("/start") | {"message": {**_texto("/start")["message"],
                                             "entities": [{"type": "bot_command", "offset": 0, "length": 6}]}})
    kwargs = api["send"].await_args.kwargs
    botones = [b.callback_data for fila in kwargs["reply_markup"].inline_keyboard for b in fila]
    assert botones == ["mis_tiendas", "reg_start"]


def test_error_de_negocio_muestra_solo_message():
    exc = HTTPException(status_code=403, detail={"code": "ACCESS_DENIED", "message": "No tiene permisos"})
    assert mensaje_error(exc) == "No tiene permisos"


def test_zona_duplicada_en_bot_muestra_message_y_permite_reintentar(bot_env, tienda_admin):
    app, process, api = bot_env
    process(_callback("conf_zonas_7"))
    process(_texto("Zona Norte, 5000"))
    assert "registrada" in api["send"].await_args.kwargs["text"]

    process(_callback("conf_zonas_7"))  # "Agregar otra zona"
    process(_texto("  zona NORTE , 3000"))
    kwargs = api["send"].await_args.kwargs
    assert "Ya existe una zona" in kwargs["text"]
    assert "code" not in kwargs["text"] and "{" not in kwargs["text"]
    botones = [b.callback_data for fila in kwargs["reply_markup"].inline_keyboard for b in fila]
    assert botones == ["conf_zonas_7", "tienda_7"]

    # Sigue en la conversación: puede escribir otra zona directamente.
    process(_texto("Zona Sur, -10"))
    assert "La tarifa no puede ser negativa" in api["send"].await_args.kwargs["text"]
    process(_texto("Zona Sur, 4000"))
    assert "Zona Sur" in api["send"].await_args.kwargs["text"] and "registrada" in api["send"].await_args.kwargs["text"]


def test_horarios_sin_permiso_muestra_mensaje_legible(bot_env, db_session):
    app, process, api = bot_env
    process(_callback("conf_horarios_7"))  # usuario sin registrar
    texto = api["edit"].await_args.kwargs["text"]
    assert "No tiene permisos" in texto and "code" not in texto

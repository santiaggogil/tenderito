import os
os.environ["BOT_TOKEN"] = "test_token"
os.environ["TELEGRAM_WEBHOOK_SECRET"] = "secret"
os.environ["MINIAPP_URL"] = "http://localhost"
os.environ["DATABASE_URL"] = "sqlite:///:memory:"
os.environ["ENVIRONMENT"] = "test"

import pytest
from fastapi.testclient import TestClient
from unittest.mock import AsyncMock, patch
from main import app
from app.core.security import get_current_user
from app.db.session import Base, SessionLocal, engine
from app import models as _models  # noqa: F401  (registra los modelos; "import app.models" taparía `app`)


@pytest.fixture(autouse=True)
def mock_bot():
    # El webhook importa su propia referencia a bot_app, así que se parchean ambas.
    with patch("app.bot.bot_app", autospec=True) as mock, patch("app.api.telegram.bot_app", mock):
        mock.initialize = AsyncMock()
        mock.start = AsyncMock()
        mock.stop = AsyncMock()
        mock.shutdown = AsyncMock()
        mock.process_update = AsyncMock()
        mock.bot = None  # Update.de_json acepta bot=None; evita tocar el ExtBot real sin inicializar
        yield mock


@pytest.fixture
def db_session():
    """BD en memoria limpia por prueba (StaticPool: la comparten app, bot y prueba)."""
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    session = SessionLocal()
    try:
        yield session
    finally:
        session.close()
        Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth_client(client):
    """Cliente autenticado como el usuario de Telegram 123 (sin firmar initData)."""
    app.dependency_overrides[get_current_user] = lambda: {"id": 123, "first_name": "Test", "username": None}
    try:
        yield client
    finally:
        app.dependency_overrides.pop(get_current_user, None)


@pytest.fixture
def bot_env():
    """Application real (dispatch real) con la API de Telegram simulada.

    ``api["log"]`` guarda, en orden, los kwargs de cada mensaje enviado o editado por el bot.
    """
    import asyncio
    from telegram import Update, User
    from telegram.ext import ExtBot
    from app.bot.bot import create_bot_app

    me = User(id=1, is_bot=True, first_name="Bot", username="test_bot")
    log: list[dict] = []

    async def fake_get_me(self, *args, **kwargs):
        self._bot_user = me  # lo mismo que cachea Bot.get_me real
        return me

    def registrar(resultado):
        async def _f(*args, **kwargs):
            log.append(kwargs)
            return resultado
        return _f

    with patch.object(ExtBot, "get_me", fake_get_me), \
         patch.object(ExtBot, "answer_callback_query", AsyncMock(return_value=True)) as answer, \
         patch.object(ExtBot, "edit_message_text", AsyncMock(side_effect=registrar(True))) as edit, \
         patch.object(ExtBot, "send_message", AsyncMock(side_effect=registrar(None))) as send:
        app = create_bot_app()
        loop = asyncio.new_event_loop()
        loop.run_until_complete(app.initialize())

        def process(payload):
            loop.run_until_complete(app.process_update(Update.de_json(payload, app.bot)))

        yield app, process, {"answer": answer, "edit": edit, "send": send, "log": log}
        loop.run_until_complete(app.shutdown())
        loop.close()


@pytest.fixture
def tienda_admin(db_session):
    """Tienda 7 con el usuario de Telegram 123 como administrador (usuario interno 1)."""
    from app.models.tienda import RolTienda, Tienda, Usuario
    db_session.add_all([
        Usuario(id=1, telegram_id="123", nombre="Admin"),
        Tienda(id=7, nombre="T", direccion="D", telefono="1234567", categoria="C"),
        RolTienda(usuario_id=1, tienda_id=7, rol="admin", activo=True),
    ])
    db_session.commit()
    return db_session


@pytest.fixture
def agregar_empleado(tienda_admin):
    """Crea el empleado de Telegram 456 (usuario interno 2) en la tienda 7 con los permisos dados."""
    from app.models.tienda import RolTienda, Usuario

    def _crear(disponibilidad=False, catalogo=False, pedidos=False):
        tienda_admin.add_all([
            Usuario(id=2, telegram_id="456", nombre="Empleado"),
            RolTienda(usuario_id=2, tienda_id=7, rol="empleado", activo=True, perm_disponibilidad=disponibilidad,
                      perm_catalogo=catalogo, perm_pedidos=pedidos),
        ])
        tienda_admin.commit()
        return 2
    return _crear

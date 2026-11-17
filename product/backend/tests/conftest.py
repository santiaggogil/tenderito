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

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

@pytest.fixture(autouse=True)
def mock_bot():
    with patch("app.bot.bot_app", autospec=True) as mock:
        mock.initialize = AsyncMock()
        mock.start = AsyncMock()
        mock.stop = AsyncMock()
        mock.shutdown = AsyncMock()
        yield mock

@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c
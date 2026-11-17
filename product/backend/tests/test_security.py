import pytest
import time
import hmac
import hashlib
import json
from urllib.parse import urlencode
from app.core.security import verify_telegram_auth
from app.core.config import settings

def test_verify_telegram_auth_valid():
    user = {"id": 123, "first_name": "Test"}
    params = {"auth_date": str(int(time.time())), "user": json.dumps(user)}
    data_check_string = "\n".join([f"{k}={v}" for k, v in sorted(params.items())])
    secret_key = hmac.new("WebAppData".encode(), settings.BOT_TOKEN.encode(), hashlib.sha256).digest()
    params["hash"] = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    assert verify_telegram_auth(urlencode(params)) is not None

def test_verify_telegram_auth_invalid_signature():
    params = {"auth_date": str(int(time.time())), "hash": "wrong"}
    assert verify_telegram_auth(urlencode(params)) is None

def test_verify_telegram_auth_expired_old():
    old_time = int(time.time()) - (86400 + 61)
    params = {"auth_date": str(old_time)}
    assert verify_telegram_auth(urlencode(params)) is None

def test_verify_telegram_auth_future():
    future_time = int(time.time()) + 121
    params = {"auth_date": str(future_time)}
    assert verify_telegram_auth(urlencode(params)) is None

def test_webhook_no_secret(client):
    response = client.post("/api/v1/telegram/webhook", json={})
    assert response.status_code == 403

def test_webhook_valid_secret(client, mock_bot):
    response = client.post(
        "/api/v1/telegram/webhook", 
        json={"update_id": 1},
        headers={"X-Telegram-Bot-Api-Secret-Token": settings.TELEGRAM_WEBHOOK_SECRET}
    )
    assert response.status_code == 200
    mock_bot.process_update.assert_awaited_once()
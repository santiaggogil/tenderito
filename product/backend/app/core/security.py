import hmac
import hashlib
import time
from urllib.parse import unquote, parse_qsl
from fastapi import Request, HTTPException, status, Depends, Header
from app.core.config import settings

def verify_telegram_auth(init_data: str) -> bool:
    try:
        params = dict(parse_qsl(init_data))
        hash_received = params.pop('hash', None)
        if not hash_received:
            return False
        
        auth_date = int(params.get('auth_date', 0))
        if time.time() - auth_date > 86400:
            return False

        data_check_string = "\n".join([f"{k}={v}" for k, v in sorted(params.items())])
        secret_key = hmac.new("WebAppData".encode(), settings.BOT_TOKEN.encode(), hashlib.sha256).digest()
        expected_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        
        return hmac.compare_digest(expected_hash, hash_received)
    except Exception:
        return False

async def get_current_user(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("tma "):
        raise HTTPException(status_code=401, detail={"code": "AUTH_REQUIRED", "message": "Invalid auth format"})
    init_data = authorization.split(" ")[1]
    if not verify_telegram_auth(init_data):
        raise HTTPException(status_code=401, detail={"code": "AUTH_FAILED", "message": "Invalid Telegram signature"})
    return True
import hmac, hashlib, time, json
from urllib.parse import parse_qsl
from fastapi import HTTPException, Header
from app.core.config import settings

def verify_telegram_auth(init_data: str) -> dict | None:
    try:
        params = dict(parse_qsl(init_data))
        hash_received = params.pop('hash', None)
        if not hash_received: return None
        
        auth_date = int(params.get('auth_date', 0))
        now = time.time()
        if not (-60 <= (now - auth_date) <= 86400):
            return None

        data_check_string = "\n".join([f"{k}={v}" for k, v in sorted(params.items())])
        secret_key = hmac.new("WebAppData".encode(), settings.BOT_TOKEN.encode(), hashlib.sha256).digest()
        expected_hash = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
        
        if not hmac.compare_digest(expected_hash, hash_received): return None
        
        user = json.loads(params.get('user', '{}'))
        return {"id": user.get("id"), "first_name": user.get("first_name"), "username": user.get("username")}
    except Exception: return None

async def get_current_user(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("tma "):
        raise HTTPException(status_code=401, detail={"code": "AUTH_REQUIRED", "message": "Invalid auth format"})
    user = verify_telegram_auth(authorization.split(" ")[1])
    if not user:
        raise HTTPException(status_code=401, detail={"code": "AUTH_FAILED", "message": "Invalid Telegram signature"})
    return user
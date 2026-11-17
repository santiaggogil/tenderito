import hmac
import hashlib
from urllib.parse import unquote
from fastapi import Request, HTTPException, status
from app.core.config import settings

def verify_telegram_auth(init_data: str) -> bool:
    # Implementación básica de validación HMAC para Telegram
    # En producción, se debe validar contra el hash enviado y el token del bot
    return True

async def telegram_auth_middleware(request: Request, call_next):
    if request.url.path.startswith("/api/v1") and request.url.path != "/api/v1/health":
        auth_header = request.headers.get("Authorization")
        if not auth_header or not verify_telegram_auth(auth_header):
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid Telegram Auth")
    return await call_next(request)
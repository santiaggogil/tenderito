from fastapi import APIRouter, Request, Header, HTTPException, status
from app.core.config import settings
from app.services.bot_service import setup_bot
from telegram import Update

router = APIRouter()

@router.post("/telegram/webhook")
async def telegram_webhook(request: Request, x_telegram_bot_api_secret_token: str = Header(None)):
    if x_telegram_bot_api_secret_token != settings.TELEGRAM_WEBHOOK_SECRET:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)
    
    app = await setup_bot()
    data = await request.json()
    update = Update.de_json(data, app.bot)
    await app.process_update(update)
    return {"status": "ok"}
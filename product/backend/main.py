from contextlib import asynccontextmanager
from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.core.config import settings
from app.api.health import router as health_router
from app.api.telegram import router as telegram_router
from app.api.tiendas import router as tiendas_router
from app.api.catalogo import router as catalogo_router
from app.core.exceptions import BaseAppException, app_exception_handler, validation_exception_handler, http_exception_handler
from app.bot import bot_app
from telegram import BotCommand
from app.db.session import engine, Base
import app.models

@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    if settings.ENVIRONMENT != "test" and settings.BOT_TOKEN:
        await bot_app.initialize()
        await bot_app.bot.set_my_commands([
            BotCommand("start", "Inicio"),
            BotCommand("catalogo", "Ver catálogo"),
            BotCommand("mis_pedidos", "Mis pedidos")
        ])
        await bot_app.start()
    yield
    if settings.ENVIRONMENT != "test" and settings.BOT_TOKEN:
        await bot_app.stop()
        await bot_app.shutdown()

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json",
    lifespan=lifespan
)

app.add_exception_handler(BaseAppException, app_exception_handler)
app.add_exception_handler(StarletteHTTPException, http_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)

app.include_router(health_router)
app.include_router(health_router, prefix=settings.API_V1_STR)
app.include_router(telegram_router, prefix=settings.API_V1_STR)
app.include_router(tiendas_router, prefix=settings.API_V1_STR)
app.include_router(catalogo_router, prefix=settings.API_V1_STR)

@app.get("/")
def root():
    return {"message": "API Backend Activa"}
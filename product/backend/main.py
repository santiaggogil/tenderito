import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.core.config import settings
from app.api.health import router as health_router
from app.api.telegram import router as telegram_router
from app.api.tiendas import router as tiendas_router
from app.api.catalogo import router as catalogo_router
from app.api.cliente import router as cliente_router
from app.api.demo import router as demo_router
from app.api.diagnostico import router as diagnostico_router
from app.api.panel import router as panel_router
from app.core.exceptions import BaseAppException, app_exception_handler, validation_exception_handler, http_exception_handler
from app.bot import bot_app
from telegram import BotCommand, MenuButtonWebApp, WebAppInfo
from starlette.staticfiles import StaticFiles
from app.db.session import engine, Base
from app.db.migraciones import asegurar_columnas
import app.models

logger = logging.getLogger(__name__)

# Build de la Mini App (product/frontend/dist), servido en /app (sección 3 del documento 06).
MINIAPP_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"


async def configurar_bot_telegram(bot) -> None:
    """Comandos, botón de menú que abre la Mini App y, si se configuró, el webhook."""
    from app.bot.inicio import COMANDOS  # HU-35: comandos con descripción, incluye /ayuda y /rol
    await bot.set_my_commands([BotCommand(comando, descripcion) for comando, descripcion in COMANDOS])
    if settings.MINIAPP_URL.startswith("https://"):
        await bot.set_chat_menu_button(
            menu_button=MenuButtonWebApp(text="Catálogo", web_app=WebAppInfo(url=settings.MINIAPP_URL)))
    else:
        logger.warning("MINIAPP_URL no es https: no se configura el botón de menú de la Mini App")
    if settings.WEBHOOK_URL:
        await bot.set_webhook(url=settings.WEBHOOK_URL, secret_token=settings.TELEGRAM_WEBHOOK_SECRET)
        logger.info("Webhook registrado en %s", settings.WEBHOOK_URL)


@asynccontextmanager
async def lifespan(app: FastAPI):
    Base.metadata.create_all(bind=engine)
    asegurar_columnas(engine)  # columnas nuevas en tablas ya existentes
    if settings.ENVIRONMENT != "test" and settings.BOT_TOKEN:
        await bot_app.initialize()
        await configurar_bot_telegram(bot_app.bot)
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
app.include_router(cliente_router, prefix=settings.API_V1_STR)
app.include_router(demo_router, prefix=settings.API_V1_STR)
app.include_router(diagnostico_router, prefix=settings.API_V1_STR)
app.include_router(panel_router, prefix=settings.API_V1_STR)



class MiniAppStaticFiles(StaticFiles):
    """index.html sin caché (el webview de Telegram cachea mucho); los assets llevan hash."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.media_type == "text/html":
            response.headers["Cache-Control"] = "no-cache"
        return response


# check_dir=False: el build puede generarse después de arrancar el servidor.
app.mount("/app", MiniAppStaticFiles(directory=MINIAPP_DIST, html=True, check_dir=False), name="miniapp")


@app.get("/")
def root():
    return {"message": "API Backend Activa"}
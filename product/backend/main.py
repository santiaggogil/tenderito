from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from app.core.config import settings
from app.api.health import router as health_router
from app.api.telegram import router as telegram_router
from app.core.security import telegram_auth_middleware
from app.core.exceptions import BaseAppException, app_exception_handler, validation_exception_handler
from starlette.middleware.base import BaseHTTPMiddleware

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json"
)

app.add_exception_handler(BaseAppException, app_exception_handler)
app.add_exception_handler(RequestValidationError, validation_exception_handler)

app.add_middleware(BaseHTTPMiddleware, dispatch=telegram_auth_middleware)

app.include_router(health_router)
app.include_router(health_router, prefix=settings.API_V1_STR)
app.include_router(telegram_router, prefix=settings.API_V1_STR)

@app.get("/")
def root():
    return {"message": "API Backend Activa"}
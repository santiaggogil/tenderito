from fastapi import FastAPI
from app.core.config import settings
from app.api.health import router as health_router
from app.core.security import telegram_auth_middleware
from starlette.middleware.base import BaseHTTPMiddleware

app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json"
)

app.add_middleware(BaseHTTPMiddleware, dispatch=telegram_auth_middleware)

app.include_router(health_router)
app.include_router(health_router, prefix=settings.API_V1_STR)

@app.get("/")
def root():
    return {"message": "API Backend Activa"}
from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalizar_database_url(url: str) -> str:
    """Acepta la URL de Neon/Render tal cual y la convierte al driver psycopg 3 de SQLAlchemy.

    ``postgres://`` y ``postgresql://`` → ``postgresql+psycopg://``. Los parámetros de la URL
    (``sslmode=require``, ``channel_binding=require``) se conservan: los entiende libpq.
    """
    url = (url or "").strip()
    for prefijo in ("postgres://", "postgresql://"):
        if url.startswith(prefijo):
            return "postgresql+psycopg://" + url[len(prefijo):]
    return url


class Settings(BaseSettings):
    PROJECT_NAME: str = "Backend Telegram Mini App"
    ENVIRONMENT: str = "development"
    API_V1_STR: str = "/api/v1"
    BOT_TOKEN: str = Field(...)
    TELEGRAM_WEBHOOK_SECRET: str = Field(...)
    DATABASE_URL: str = "sqlite:///./local.db"
    # URL https de la Mini App (termina en /app/). En Render, si no se define, se deriva de
    # RENDER_EXTERNAL_URL (variable que Render pone automáticamente).
    MINIAPP_URL: str = ""
    # Si se define (o se deriva en Render), al arrancar se registra el webhook del bot en esta URL.
    WEBHOOK_URL: str = ""
    RENDER_EXTERNAL_URL: str = ""
    # Token para POST /api/v1/demo/cargar. Vacío = endpoint deshabilitado.
    DEMO_SEED_TOKEN: str = ""
    # Bloque 5 (HU-43, HU-44): API gratuita de Gemini. Vacía = funciones de IA ocultas (BR-035, RNF-006).
    GEMINI_API_KEY: str = ""
    GEMINI_MODEL: str = "gemini-3.8-flash"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    @field_validator("DATABASE_URL")
    @classmethod
    def _driver_psycopg(cls, v: str) -> str:
        return normalizar_database_url(v)

    @model_validator(mode="after")
    def _urls_publicas(self):
        base = self.RENDER_EXTERNAL_URL.rstrip("/")
        if base and not self.MINIAPP_URL:
            self.MINIAPP_URL = f"{base}/app/"
        if base and not self.WEBHOOK_URL:
            self.WEBHOOK_URL = f"{base}{self.API_V1_STR}/telegram/webhook"
        return self


settings = Settings()

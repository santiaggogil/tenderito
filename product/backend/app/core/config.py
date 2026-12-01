from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class Settings(BaseSettings):
    PROJECT_NAME: str = "Backend Telegram Mini App"
    ENVIRONMENT: str = "development"
    API_V1_STR: str = "/api/v1"
    BOT_TOKEN: str = Field(...)
    TELEGRAM_WEBHOOK_SECRET: str = Field(...)
    DATABASE_URL: str = "sqlite:///./local.db"
    MINIAPP_URL: str = Field(...)
    # Opcional: si se define, al arrancar se registra el webhook del bot en esta URL.
    WEBHOOK_URL: str = ""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
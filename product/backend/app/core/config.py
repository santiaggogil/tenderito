from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field

class Settings(BaseSettings):
    PROJECT_NAME: str = "Backend Telegram Mini App"
    ENVIRONMENT: str = "development"
    API_V1_STR: str = "/api/v1"
    BOT_TOKEN: str = Field(..., env="BOT_TOKEN")
    TELEGRAM_WEBHOOK_SECRET: str = Field(..., env="TELEGRAM_WEBHOOK_SECRET")
    DATABASE_URL: str = "sqlite:///./local.db"
    MINIAPP_URL: str = Field(..., env="MINIAPP_URL")

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

settings = Settings()
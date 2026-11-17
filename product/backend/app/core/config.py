from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    PROJECT_NAME: str = "Backend Telegram Mini App"
    ENVIRONMENT: str = "development"
    API_V1_STR: str = "/api/v1"
    BOT_TOKEN: str = "placeholder_bot_token"
    TELEGRAM_WEBHOOK_SECRET: str = "supersecret"
    DATABASE_URL: str = "postgresql://user:password@localhost:5432/dbname"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )


settings = Settings()
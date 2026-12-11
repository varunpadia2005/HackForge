from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_env: str = "development"
    log_level: str = "INFO"
    database_url: str = "postgresql+psycopg://localhost/hackforge"
    redis_url: str = "redis://localhost:6379/0"
    web_origin: str = "http://localhost:3000"
    scraper_user_agent: str = "HackForgeBot/1.0 (+https://github.com/varunpadia2005/HackForge)"


def get_settings() -> Settings:
    return Settings()

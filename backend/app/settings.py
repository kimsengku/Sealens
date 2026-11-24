from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="SEALENS_", env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://sealens:sealens@localhost:5432/sealens"
    cors_origins: list[str] = ["http://localhost:5173", "http://localhost:5174"]


settings = Settings()

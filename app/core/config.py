from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://genome:genome@postgres:5432/genome"
    upload_dir: str = "/data/uploads"


settings = Settings()

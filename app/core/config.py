from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://genome:genome@postgres:5432/genome"
    upload_dir: str = "/data/uploads"

    # worker / job queue (T-06)
    worker_poll_seconds: float = 2.0
    worker_heartbeat_seconds: float = 10.0
    job_stale_seconds: int = 60  # a running job with no heartbeat for this long is re-claimed
    job_max_attempts: int = 3


settings = Settings()

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://genome:genome@postgres:5432/genome"
    upload_dir: str = "/data/uploads"
    max_upload_mb: float = 50.0  # FR-01
    demo_vcf_path: str = "data/sample/demo_grch38.vcf"  # the "Run demo job" button

    # auth (X-01)
    jwt_secret: str = "change-me"  # set a long random value in .env
    jwt_expire_minutes: int = 24 * 60
    cookie_name: str = "access_token"
    cookie_secure: bool = False  # set COOKIE_SECURE=true when served over https

    # worker / job queue (T-06)
    worker_poll_seconds: float = 2.0
    worker_heartbeat_seconds: float = 10.0
    job_stale_seconds: int = 60  # a running job with no heartbeat for this long is re-claimed
    job_max_attempts: int = 3

    # abuse limits (X-05) and retention (X-07)
    chat_limit_per_hour: int = 20
    max_running_jobs_per_user: int = 2
    upload_retention_days: int = 7
    cleanup_every_seconds: float = 3600.0

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)


settings = Settings()

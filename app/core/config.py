from pydantic_settings import BaseSettings, SettingsConfigDict

MIN_JWT_SECRET_CHARS = 32  # HS256 needs a key of at least 256 bits (RFC 7518)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql://genome:genome@postgres:5432/genome"
    upload_dir: str = "/data/uploads"
    max_upload_mb: float = 50.0  # FR-01
    demo_vcf_path: str = "data/sample/demo_grch38.vcf"  # the "Run demo job" button
    demo_password: str = ""  # login of the job from "make seed"; empty = a random one, printed there

    max_decompressed_mb: float = 500.0  # X-04
    max_decompressed_lines: int = 5_000_000  # X-04

    app_env: str = ""  # "dev" = local development: allows a default or short jwt_secret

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
    login_tries: int = 10  # wrong passwords for one email address in login_window_minutes
    login_window_minutes: int = 15
    chat_limit_per_hour: int = 20
    max_running_jobs_per_user: int = 2
    upload_retention_days: int = 7
    cleanup_every_seconds: float = 3600.0

    @property
    def max_upload_bytes(self) -> int:
        return int(self.max_upload_mb * 1024 * 1024)

    def check_jwt_secret(self) -> None:
        """With the default (public in git) or a guessable secret, anyone could sign in as any user."""
        default = type(self).model_fields["jwt_secret"].default
        if self.app_env == "dev":
            return
        secret = self.jwt_secret.strip()
        if secret in ("", default):
            raise RuntimeError(
                "JWT_SECRET is empty or the default value: set a long random one in .env "
                "(or APP_ENV=dev, only for local development)"
            )
        if len(secret) < MIN_JWT_SECRET_CHARS:
            raise RuntimeError(
                f"JWT_SECRET is too short: it needs at least {MIN_JWT_SECRET_CHARS} characters. "
                "Set a long random one in .env (or APP_ENV=dev, only for local development)"
            )


settings = Settings()

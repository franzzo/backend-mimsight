from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    # Application
    app_env: str = "development"
    app_debug: bool = False
    log_level: str = "INFO"
    app_secret_key: str = "change-me-in-production"

    # PostgreSQL
    postgres_user: str = "mktintel"
    postgres_password: str = "mktintel_dev"
    postgres_host: str = "localhost"
    postgres_port: int = 5432
    postgres_db: str = "market_intelligence"

    # Database URLs
    database_url: str = ""
    database_url_sync: str = ""

    # JWT
    jwt_secret_key: str = "change-me-in-production-jwt-secret"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 30
    jwt_refresh_token_expire_minutes: int = 10080  # 7 days

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # Report export
    report_storage_path: str = "/tmp/reports"
    report_expiry_hours: int = 24

    # Gotenberg PDF service
    gotenberg_url: str = "http://localhost:3100"

    # CORS (Cross-Origin Resource Sharing)
    # Comma-separated list of allowed origins (e.g., "http://localhost:3000,http://127.0.0.1:3000")
    cors_origins: str = "http://localhost:3000,http://127.0.0.1:3000"
    cors_allow_credentials: bool = False

    # SendGrid email
    sendgrid_api_key: str = ""
    sendgrid_from_email: str = "noreply@example.com"
    sendgrid_from_name: str = "Market Intelligence"
    # Frontend URL (Vercel) — used to build survey links in emails.
    app_base_url: str = "http://localhost:3000"

    # Ingestion async threshold
    # Files with total_rows <= threshold are validated/loaded synchronously.
    # Files with total_rows > threshold are processed by a background arq job.
    # Override via INGESTION_ASYNC_THRESHOLD env var per environment.
    ingestion_async_threshold: int = 200

    @staticmethod
    def _with_driver(url: str, driver: str) -> str:
        """Replace the URL scheme with postgresql+<driver>://.

        Railway (and some other platforms) provide DATABASE_URL as
        ``postgres://...`` or ``postgresql://...`` without a driver suffix.
        SQLAlchemy requires the driver to be explicit, so we normalise here.
        """
        for prefix in (
            f"postgresql+{driver}://",  # already correct — leave untouched
            "postgresql+asyncpg://",
            "postgresql+psycopg://",
            "postgresql://",
            "postgres://",
        ):
            if url.startswith(prefix):
                return f"postgresql+{driver}://{url[len(prefix):]}"
        return url

    @property
    def async_database_url(self) -> str:
        if self.database_url:
            return self._with_driver(self.database_url, "asyncpg")
        return (
            f"postgresql+asyncpg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def sync_database_url(self) -> str:
        if self.database_url_sync:
            return self._with_driver(self.database_url_sync, "psycopg")
        if self.database_url:
            return self._with_driver(self.database_url, "psycopg")
        return (
            f"postgresql+psycopg://{self.postgres_user}:{self.postgres_password}"
            f"@{self.postgres_host}:{self.postgres_port}/{self.postgres_db}"
        )

    @property
    def cors_origins_list(self) -> list[str]:
        """Parse comma-separated CORS origins into a list."""
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


settings = Settings()

from functools import lru_cache

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def normalize_async_database_url(raw_url: str) -> str:
    from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit

    url = raw_url.strip()
    if url.startswith("postgres://"):
        url = "postgresql+asyncpg://" + url[len("postgres://") :]
    elif url.startswith("postgresql://") and "+asyncpg" not in url.split("://", 1)[0]:
        url = "postgresql+asyncpg://" + url[len("postgresql://") :]

    if url.startswith("postgresql+asyncpg://"):
        parts = urlsplit(url)
        query = parse_qs(parts.query, keep_blank_values=True)
        # asyncpg usa 'ssl' en vez de 'sslmode' y no soporta 'channel_binding'
        if "sslmode" in query:
            ssl_val = query.pop("sslmode")[0]
            if "ssl" not in query:
                query["ssl"] = [ssl_val]
        query.pop("channel_binding", None)
        new_query = urlencode(query, doseq=True)
        url = urlunsplit((parts.scheme, parts.netloc, parts.path, new_query, parts.fragment))

    return url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        extra="ignore",
        populate_by_name=True,
    )

    app_env: str = "local"
    port: int = 8080
    database_url: str = "sqlite+aiosqlite:///./data/cms_core.db"
    jwt_secret: str = Field(
        validation_alias=AliasChoices("JWT_SECRET", "APP_SECRET_KEY"),
    )
    jwt_algorithm: str = "HS256"
    encryption_key: str = Field(
        validation_alias=AliasChoices("ENCRYPTION_KEY", "ENCRYPTION_MASTER_KEY"),
    )
    internal_service_key: str
    cors_origins: str = "http://localhost:5173"
    ssg_base_url: str = "http://static-sites-generator:8001"
    metrics_base_url: str = "http://metrics-navigation:8000"
    metrics_admin_key: str = ""
    github_token: str = ""
    github_owner: str = ""
    github_template_landing: str = "template-astro-landing"
    github_template_blog: str = "template-astro-blog"
    github_webhook_secret: str = ""
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8080/api/v1/integrations/google/callback"
    storage_mode: str = "local"
    supabase_url: str = ""
    supabase_service_role_key: str = ""
    supabase_media_bucket: str = "media"
    seed_admin_email: str | None = None
    seed_admin_password: str | None = None
    seed_admin_full_name: str = "CMS Admin"
    dev_beacon_key: str = ""

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_db_url(cls, value: str) -> str:
        return normalize_async_database_url(str(value))

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

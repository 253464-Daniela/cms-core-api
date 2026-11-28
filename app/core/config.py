from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_env: str = "local"
    port: int = 8080
    database_url: str = "sqlite+aiosqlite:///./data/cms_core.db"
    jwt_secret: str
    jwt_algorithm: str = "HS256"
    encryption_key: str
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

    @property
    def cors_origins_list(self) -> list[str]:
        return [origin.strip() for origin in self.cors_origins.split(",") if origin.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()

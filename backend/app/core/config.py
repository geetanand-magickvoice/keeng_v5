import json
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import Field, ValidationInfo, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    """All runtime configuration comes from environment variables (or a .env file)."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "Keeng Salon API"
    environment: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    api_prefix: str = "/api/v1"

    # Database
    database_url: str = "postgresql+asyncpg://salon:salon@localhost:5432/salon"
    db_pool_size: int = 10
    db_max_overflow: int = 20
    db_echo: bool = False

    # Auth
    jwt_secret: str = Field(default="change-me-in-production-please-32-chars-min", min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_issuer: str = "keeng-api"
    jwt_audience: str = "keeng-web"
    access_token_ttl_minutes: int = 480
    refresh_token_ttl_days: int = 30
    # How long a sign-in lasts. Refreshing the page keeps it. Only logout ends it early.
    session_ttl_hours: int = 8
    password_reset_ttl_minutes: int = 30
    # Invite links stay valid long enough for delayed email opens / mobile handoff.
    invite_ttl_hours: int = 168
    refresh_cookie_name: str = "keeng_rt"
    refresh_cookie_secure: bool = True
    refresh_cookie_samesite: Literal["lax", "strict", "none"] = "strict"
    refresh_cookie_domain: str | None = None

    # Rate limiting (per process; use a shared store such as Redis when running several instances)
    login_rate_limit: int = 10
    login_rate_window_seconds: int = 60

    # CORS / frontend
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]
    frontend_url: str = "http://localhost:5173"

    # Email
    email_backend: Literal["console", "smtp"] = "console"

    # WhatsApp. console stores the message in the log.
    # aisensy = AiSensy Project API. meta = Meta WhatsApp Cloud API.
    whatsapp_backend: Literal["console", "aisensy", "meta"] = "console"
    # SandeshAI sends transactional templates. Marketing stays on the backend above.
    sandesh_api_key: str | None = None
    sandesh_base_url: str = "https://api.sandeshai.com"
    # One campaign for every transactional message. Blank uses the message kind as the campaign name.
    sandesh_campaign: str | None = None
    aisensy_base_url: str = "https://apis.aisensy.com/project-apis/v1"
    aisensy_project_id: str | None = None
    aisensy_api_password: str | None = None
    aisensy_webhook_secret: str | None = None
    aisensy_template_prefix: str = "keeng_"
    aisensy_template_language: str = "en"
    meta_graph_version: str = "v25.0"
    meta_access_token: str | None = None
    meta_phone_number_id: str | None = None
    meta_waba_id: str | None = None
    meta_app_id: str | None = None
    meta_app_secret: str | None = None
    meta_verify_token: str | None = None
    meta_template_language: str = "en"
    public_api_url: str | None = None
    smtp_host: str = "localhost"
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str = "Keeng <no-reply@keeng.app>"
    smtp_starttls: bool = True

    # Business defaults
    trial_days: int = 14

    # Bootstrap platform admin (used by `python -m app.scripts.bootstrap_platform`)
    platform_admin_email: str | None = None
    platform_admin_password: str | None = None
    platform_admin_name: str = "Platform Admin"
    platform_admin_phone: str = "9876500000"
    platform_admin_business_name: str = "Keeng"

    @field_validator(
        "aisensy_project_id",
        "aisensy_api_password",
        "aisensy_webhook_secret",
        "meta_access_token",
        "meta_phone_number_id",
        "meta_waba_id",
        "meta_app_id",
        "meta_app_secret",
        "meta_verify_token",
        "public_api_url",
        "sandesh_api_key",
        "sandesh_base_url",
        "sandesh_campaign",
        mode="before",
    )
    @classmethod
    def blank_to_none(cls, v: object, info: ValidationInfo) -> object:
        if isinstance(v, str) and not v.strip():
            if info.field_name == "sandesh_base_url":
                return "https://api.sandeshai.com"
            return None
        return v

    @field_validator("cors_origins", mode="before")
    @classmethod
    def split_origins(cls, v: object) -> object:
        # Accept either "https://a.com,https://b.com" or a JSON list.
        if isinstance(v, str):
            v = v.strip()
            if v.startswith("["):
                return json.loads(v)
            return [o.strip() for o in v.split(",") if o.strip()]
        return v

    @model_validator(mode="after")
    def check_production(self) -> "Settings":
        if self.environment == "production":
            weak = {
                "change-me-in-production-please-32-chars-min",
                "dev-secret-key-must-be-32-chars-long",
            }
            if self.jwt_secret.startswith("change-me") or self.jwt_secret in weak:
                raise ValueError("JWT_SECRET must be set to a strong random value in production")
            if self.debug:
                raise ValueError("DEBUG must be false in production")
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"


@lru_cache
def get_settings() -> Settings:
    return Settings()

from functools import lru_cache
from urllib.parse import urlsplit

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "DZMainor"
    app_env: str = "development"
    database_url: str = "sqlite:///./data/dzmainor.db"
    backend_cors_origins: str = "http://localhost:5173"
    default_timezone: str = "Europe/Moscow"
    holiday_country: str = "RU"
    max_upload_size_mb: int = Field(default=10, ge=1)
    session_cookie_name: str = "dzmainor_session"
    session_lifetime_days: int = Field(default=7, ge=1)
    session_cookie_secure: bool = False

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @field_validator("backend_cors_origins")
    @classmethod
    def validate_cors_origins(cls, value: str) -> str:
        origins = [item.strip() for item in value.split(",") if item.strip()]
        if not origins:
            raise ValueError("BACKEND_CORS_ORIGINS must contain at least one origin.")
        if len(origins) != len(set(origins)):
            raise ValueError("BACKEND_CORS_ORIGINS must not contain duplicates.")
        for origin in origins:
            parsed = urlsplit(origin)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.netloc
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.username
                or parsed.password
            ):
                raise ValueError(
                    "Each CORS origin must be an exact http(s) origin without "
                    "credentials, path, query, or fragment."
                )
        return ",".join(origins)

    @field_validator("session_cookie_name")
    @classmethod
    def validate_cookie_name(cls, value: str) -> str:
        if not value or not value.replace("_", "").replace("-", "").isalnum():
            raise ValueError("SESSION_COOKIE_NAME contains invalid characters.")
        return value

    @model_validator(mode="after")
    def validate_production_cookie(self):
        if self.app_env.lower() == "production" and not self.session_cookie_secure:
            raise ValueError("SESSION_COOKIE_SECURE must be true in production.")
        return self

    @property
    def cors_origins(self) -> list[str]:
        return self.backend_cors_origins.split(",")


@lru_cache
def get_settings() -> Settings:
    return Settings()


def get_default_timezone() -> str:
    """Return the configured timezone at model-instantiation time."""
    return get_settings().default_timezone

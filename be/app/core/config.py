from pathlib import Path

from pydantic import AnyHttpUrl, Field, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"

DRIVER_SCHEME = "postgresql+psycopg"
DEFAULT_PORTS = {"http": 80, "https": 443}


class ConfigError(Exception):
    pass


class Settings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", frozen=True, hide_input_in_errors=True)

    # Contains the database password, so it stays out of the repr.
    database_url: str = Field(repr=False)
    app_url: str
    enrichment_enabled: bool = False

    @field_validator("database_url")
    @classmethod
    def _use_psycopg(cls, value: str) -> str:
        scheme, separator, rest = value.partition("://")
        if not separator or scheme not in ("postgres", "postgresql"):
            raise ValueError("must be a Postgres address")
        url = f"{DRIVER_SCHEME}://{rest}"
        try:
            make_url(url)
        except ArgumentError, ValueError:
            raise ValueError("must be a Postgres address") from None
        return url

    @field_validator("app_url")
    @classmethod
    def _reduce_to_origin(cls, value: str) -> str:
        try:
            url = AnyHttpUrl(value)
        except ValidationError:
            raise ValueError("must be an http or https address") from None
        origin = f"{url.scheme}://{url.host}"
        if url.port != DEFAULT_PORTS[url.scheme]:
            origin += f":{url.port}"
        return origin


def load_settings() -> Settings:
    """Read the environment, then `be/.env` for anything the environment does not set."""
    try:
        return Settings(_env_file=ENV_FILE)
    except ValidationError as error:
        invalid = {item["loc"][0] for item in error.errors(include_input=False)}
    # Raised outside the except block: a chained ValidationError could show a value.
    names = ", ".join(name.upper() for name in Settings.model_fields if name in invalid)
    raise ConfigError(f"Missing or invalid environment variables: {names}")

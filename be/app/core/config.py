from pathlib import Path

from pydantic import AnyHttpUrl, Field, SecretStr, ValidationError, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"

DRIVER_SCHEME = "postgresql+psycopg"
DEFAULT_PORTS = {"http": 80, "https": 443}


class ConfigError(Exception):
    pass


class _DatabaseSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", frozen=True, hide_input_in_errors=True)

    # Contains the database password, so it stays out of the repr.
    database_url: str = Field(repr=False)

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


class Settings(_DatabaseSettings):
    """What the API reads. It never loads the keys of the search and AI services."""

    app_url: str
    enrichment_enabled: bool = False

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


class WorkerSettings(_DatabaseSettings):
    enrichment_enabled: bool = False
    enrichment_daily_limit: int = Field(default=20, ge=0)
    search_provider: str = "geekflare"
    search_api_key: SecretStr = SecretStr("")
    # All runs share this pace. A slower one could keep a run waiting for longer than the 300
    # seconds that its claim lasts.
    search_requests_per_second: float = Field(default=1, ge=0.5, allow_inf_nan=False)
    commandcode_api_key: SecretStr = SecretStr("")
    summary_provider: str = "commandcode-cli"
    summary_model: str = Field(default="deepseek/deepseek-v4.1-flash", min_length=1)


def load_settings() -> Settings:
    return _load(Settings)


def load_worker_settings(*, keys_required: bool = False) -> WorkerSettings:
    """Load what the worker needs. The keys may be missing only while enrichment is off."""
    settings = _load(WorkerSettings)
    if settings.enrichment_enabled or keys_required:
        # Imported here, so that the API does not load the worker.
        from app.worker.search import PROVIDERS
        from app.worker.writer import WRITERS

        invalid = []
        if settings.search_provider not in PROVIDERS:
            invalid.append(f"SEARCH_PROVIDER (known: {', '.join(PROVIDERS)})")
        if not _is_key(settings.search_api_key):
            invalid.append("SEARCH_API_KEY")
        if settings.summary_provider not in WRITERS:
            invalid.append(f"SUMMARY_PROVIDER (known: {', '.join(WRITERS)})")
        if not _is_key(settings.commandcode_api_key):
            invalid.append("COMMANDCODE_API_KEY")
        if invalid:
            raise _config_error(invalid)
    return settings


def _is_key(key: SecretStr) -> bool:
    """Refuse a key that cannot be sent in a header: the error for that would show the key."""
    value = key.get_secret_value()
    return bool(value) and value.isascii() and value.isprintable() and " " not in value


def _load[Loaded: BaseSettings](model: type[Loaded]) -> Loaded:
    """Read the environment, then `be/.env` for anything the environment does not set."""
    try:
        return model(_env_file=ENV_FILE)
    except ValidationError as error:
        invalid = {item["loc"][0] for item in error.errors(include_input=False)}
    # Raised outside the except block: a chained ValidationError could show a value.
    raise _config_error([name.upper() for name in model.model_fields if name in invalid])


def _config_error(invalid: list[str]) -> ConfigError:
    return ConfigError(f"Missing or invalid environment variables: {', '.join(invalid)}")

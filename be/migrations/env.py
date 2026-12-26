from logging.config import fileConfig

from alembic import context
from alembic.util import CommandError

from app.core.config import ConfigError, load_settings
from app.db.models import Base
from app.db.session import make_engine

config = context.config


def database_url() -> str:
    url = config.attributes.get("database_url")
    if url is not None:
        return str(url)
    try:
        return load_settings().database_url
    except ConfigError as error:
        raise CommandError(str(error)) from None


def run_offline() -> None:
    context.configure(
        url=database_url(),
        target_metadata=Base.metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    engine = make_engine(database_url())
    try:
        with engine.connect() as connection:
            context.configure(
                connection=connection,
                target_metadata=Base.metadata,
                compare_server_default=True,
            )
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


# Only for the command line: fileConfig would replace the logging setup of a calling program.
if config.cmd_opts is not None and config.config_file_name is not None:
    fileConfig(config.config_file_name)

if context.is_offline_mode():
    run_offline()
else:
    run_online()

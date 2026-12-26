import argparse
import sys
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from typing import NoReturn

from sqlalchemy.exc import SQLAlchemyError

from app.core.config import ConfigError
from app.db.session import Session, make_engine, make_session_factory
from app.services.accounts import AccountError

Command = Callable[[Sequence[str]], None]


class CommandError(Exception):
    """A failure the message explains fully. It is shown without a traceback."""


class CommandParser(argparse.ArgumentParser):
    """Answers any argument mistake with the usage line alone and exit status 1."""

    def __init__(self, usage: str) -> None:
        super().__init__(usage=usage, allow_abbrev=False)

    def error(self, message: str) -> NoReturn:
        print(f"Usage: {self.usage}", file=sys.stderr)
        sys.exit(1)


def non_empty(value: str) -> str:
    if not value:
        raise ValueError("must not be empty")
    return value


@contextmanager
def open_session(database_url: str) -> Iterator[Session]:
    engine = make_engine(database_url)
    try:
        with make_session_factory(engine)() as db:
            yield db
    finally:
        engine.dispose()


def run(usage: str, commands: Mapping[str, Command], argv: Sequence[str]) -> int:
    """Run the command named first in `argv` and return the exit status."""
    parser = CommandParser(usage)
    parser.add_argument("command", choices=commands)
    command = commands[parser.parse_args(argv[:1]).command]
    try:
        command(argv[1:])
    except (AccountError, ConfigError, CommandError) as error:
        print(error, file=sys.stderr)
        return 1
    except SQLAlchemyError as error:
        reason = str(getattr(error, "orig", None) or error)
        # Later lines can hold row values.
        print(f"Database error: {reason.partition('\n')[0]}", file=sys.stderr)
        return 1
    return 0

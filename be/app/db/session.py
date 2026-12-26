from sqlalchemy import Engine, create_engine, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

__all__ = ["Session", "make_engine", "make_session_factory", "ping"]


def make_engine(database_url: str) -> Engine:
    """Create an engine. It connects only when a query needs it."""
    return create_engine(
        database_url,
        hide_parameters=True,
        pool_pre_ping=True,
        connect_args={"connect_timeout": 5},
    )


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(engine)


def ping(db: Session) -> bool:
    try:
        db.execute(text("select 1"))
    except SQLAlchemyError:
        return False
    return True

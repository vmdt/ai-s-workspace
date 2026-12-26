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
        # Fail before the frontend stops waiting, which it does after 10 seconds.
        pool_timeout=5,
        connect_args={"connect_timeout": 5},
    )


def make_session_factory(engine: Engine) -> sessionmaker[Session]:
    # Otherwise reading a returned object after the commit would start a new transaction.
    return sessionmaker(engine, expire_on_commit=False)


def ping(db: Session) -> bool:
    try:
        db.execute(text("select 1"))
        db.commit()
    except SQLAlchemyError:
        db.rollback()
        return False
    return True

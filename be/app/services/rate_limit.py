from datetime import timedelta

from sqlalchemy import case, delete, func, select
from sqlalchemy.dialects.postgresql import insert

from app.db.models import RateLimit
from app.db.session import Session


def allow_attempt(
    db: Session, key: str, limit: int = 5, window: timedelta = timedelta(minutes=1)
) -> bool:
    """Count an attempt and return whether it is within the limit.

    The window starts with the first attempt, and refused attempts do not move it.
    """
    window_over = RateLimit.window_start <= func.now() - window
    # A single statement, so simultaneous attempts queue on the row and none goes uncounted.
    count = db.execute(
        insert(RateLimit)
        .values(key=key, window_start=func.now(), count=1)
        .on_conflict_do_update(
            index_elements=[RateLimit.key],
            set_={
                "window_start": case((window_over, func.now()), else_=RateLimit.window_start),
                "count": case((window_over, 1), else_=func.least(RateLimit.count + 1, limit + 1)),
            },
        )
        .returning(RateLimit.count)
    ).scalar_one()
    db.commit()

    # After the commit and skipping locked rows, so it holds up no other attempt.
    expired = (
        select(RateLimit.key)
        .where(window_over, RateLimit.key != key)
        .with_for_update(skip_locked=True)
    )
    db.execute(
        delete(RateLimit).where(RateLimit.key.in_(expired)),
        execution_options={"synchronize_session": False},
    )
    db.commit()
    return count <= limit

"""Choose the next enrichment run, across all accounts.

The queue is first come, first served for everyone, and the daily limit is shared. So nothing here
takes a `user_id`, unlike every other service. Only `app/worker/` may import this module: a claim
carries the `user_id` that the worker then passes to `app.services.enrichment`.
"""

import uuid
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import func, or_, select, update

from app.db.models import EnrichmentRun
from app.db.session import Session

MAX_CLAIMS = 3
CLAIM_LENGTH = timedelta(minutes=5)
DAY_ZONE = "Asia/Ho_Chi_Minh"

# Any fixed number, used by nothing else that takes an advisory lock in this database.
_CLAIM_LOCK = 20261227


@dataclass(frozen=True)
class ClaimedRun:
    id: uuid.UUID
    user_id: uuid.UUID
    token: uuid.UUID


def claim_next(db: Session, daily_limit: int) -> ClaimedRun | None:
    """Claim the oldest run that is waiting or whose claim ran out. None means nothing to do.

    Once `daily_limit` runs have started since midnight in Vietnam, only runs that had already
    started can be claimed.
    """
    unfinished = EnrichmentRun.state.in_(["queued", "processing"])
    unclaimed = or_(
        EnrichmentRun.claimed_until.is_(None), EnrichmentRun.claimed_until <= func.now()
    )
    try:
        # Claims go one at a time, so parallel ones cannot pass the limit. This must be a separate
        # statement: the ones after it then see what the previous holder committed.
        db.execute(select(func.pg_advisory_xact_lock(_CLAIM_LOCK)))
        # Skips locked runs: waiting for a worker stuck in a save would stop all claiming.
        used_up = (
            select(EnrichmentRun.id)
            .where(unfinished, unclaimed, EnrichmentRun.claims >= MAX_CLAIMS)
            .with_for_update(skip_locked=True)
        )
        db.execute(
            update(EnrichmentRun)
            .where(EnrichmentRun.id.in_(used_up))
            .values(
                state="failed",
                step=None,
                error_code="INTERRUPTED",
                claim_token=None,
                claimed_until=None,
                finished_at=func.now(),
            )
        )
        started_today = db.execute(
            select(func.count())
            .select_from(EnrichmentRun)
            .where(EnrichmentRun.started_at >= func.date_trunc("day", func.now(), DAY_ZONE))
        ).scalar_one()
        # Locked, because a worker whose claim ran out may be saving its result right now.
        waiting = (
            select(EnrichmentRun.id)
            # A run skipped above may be unlocked by now, and must not get another claim.
            .where(unfinished, unclaimed, EnrichmentRun.claims < MAX_CLAIMS)
            .order_by(EnrichmentRun.created_at, EnrichmentRun.id)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if started_today >= daily_limit:
            waiting = waiting.where(EnrichmentRun.started_at.is_not(None))
        run_id = db.execute(waiting).scalar_one_or_none()
        if run_id is None:
            # Keeps the runs failed above.
            db.commit()
            return None
        token = uuid.uuid4()
        user_id = db.execute(
            update(EnrichmentRun)
            .where(EnrichmentRun.id == run_id)
            .values(
                state="processing",
                step="searching",
                claims=EnrichmentRun.claims + 1,
                claim_token=token,
                claimed_until=func.now() + CLAIM_LENGTH,
                started_at=func.coalesce(EnrichmentRun.started_at, func.now()),
            )
            .returning(EnrichmentRun.user_id)
        ).scalar_one()
        db.commit()
    except Exception:
        db.rollback()
        raise
    return ClaimedRun(id=run_id, user_id=user_id, token=token)

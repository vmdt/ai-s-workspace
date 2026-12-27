import uuid
from datetime import timedelta

import pytest
from sqlalchemy import select, text

from app.core.config import Settings
from app.db.models import EnrichmentRun
from app.db.session import Session, make_engine
from app.services.enrichment import claimed_text, return_run, start_writing
from app.services.enrichment_queue import ClaimedRun, claim_next
from tests.conftest import make_account
from tests.integration.enrichment_support import (
    VIETNAM_MIDNIGHT,
    add_run,
    assert_claim_is_refused,
    expire_claim,
    queue,
    row,
)
from tests.integration.label_support import CREATED_AT, add_keyword, run_while_uncommitted

LATER = CREATED_AT + timedelta(minutes=1)
LATEST = CREATED_AT + timedelta(minutes=2)


def claim(db: Session, daily_limit: int = 10) -> ClaimedRun:
    claimed = claim_next(db, daily_limit)
    assert claimed is not None
    return claimed


def test_claiming_in_order(db: Session) -> None:
    a = make_account(db, "a@example.test")
    b = make_account(db, "b@example.test")
    # Saved out of order, so that neither the insert order nor the account decides.
    _, third = queue(db, a, "third", LATEST)
    _, first = queue(db, a, "first", CREATED_AT)
    _, second = queue(db, b, "second", LATER)

    claims = [claim(db) for _ in range(3)]

    assert [(claimed.id, claimed.user_id) for claimed in claims] == [
        (first, a.id),
        (second, b.id),
        (third, a.id),
    ]
    assert claim_next(db, 10) is None
    stored = row(db, EnrichmentRun, first)
    assert (stored["state"], stored["step"], stored["claims"]) == ("processing", "searching", 1)
    assert stored["claim_token"] == claims[0].token
    assert stored["claimed_until"] - stored["started_at"] == timedelta(minutes=5)
    assert (stored["finished_at"], stored["error_code"]) == (None, None)
    assert stored["created_at"] == CREATED_AT
    assert len({claimed.token for claimed in claims}) == 3
    assert claimed_text(db, a.id, first, claims[0].token) == "first"


def test_runs_of_the_same_moment_are_claimed_by_id(db: Session) -> None:
    owner = make_account(db)
    for number in (2, 3, 1):
        keyword_id = add_keyword(db, owner, f"keyword {number}")
        db.add(
            EnrichmentRun(
                id=uuid.UUID(int=number),
                user_id=owner.id,
                keyword_id=keyword_id,
                created_at=CREATED_AT,
            )
        )
        db.commit()

    assert [claim(db).id.int for _ in range(3)] == [1, 2, 3]


@pytest.mark.parametrize("runs", [2, 1], ids=["two runs", "one run"])
def test_two_claims_at_once(settings: Settings, db: Session, runs: int) -> None:
    owner = make_account(db)
    queued = [
        queue(db, owner, f"keyword {number}", CREATED_AT + timedelta(minutes=number))[1]
        for number in range(runs)
    ]

    leader, follower = run_while_uncommitted(
        settings, lambda one: claim_next(one, 10), lambda two: claim_next(two, 10)
    )

    first = leader.result()
    second = follower.result()
    assert first is not None
    assert first.id == queued[0]
    if runs == 1:
        assert second is None
    else:
        assert second is not None
        assert second.id == queued[1]
        assert second.token != first.token
    assert [row(db, EnrichmentRun, run_id)["claims"] for run_id in queued] == [1] * runs


def test_the_daily_limit(db: Session) -> None:
    a = make_account(db, "a@example.test")
    b = make_account(db, "b@example.test")
    _, first = queue(db, a, "first", CREATED_AT)
    _, second = queue(db, b, "second", LATER)
    _, third = queue(db, a, "third", LATEST)

    assert [claim(db, 2).id, claim(db, 2).id] == [first, second]
    assert claim_next(db, 2) is None

    stored = row(db, EnrichmentRun, third)
    assert (stored["state"], stored["claims"], stored["started_at"]) == ("queued", 0, None)
    assert claim(db, 3).id == third


def test_two_claims_at_once_cannot_pass_the_daily_limit(settings: Settings, db: Session) -> None:
    owner = make_account(db)
    _, first = queue(db, owner, "first", CREATED_AT)
    _, second = queue(db, owner, "second", LATER)

    leader, follower = run_while_uncommitted(
        settings, lambda one: claim_next(one, 1), lambda two: claim_next(two, 1)
    )

    claimed = leader.result()
    assert claimed is not None
    assert claimed.id == first
    assert follower.result() is None
    assert row(db, EnrichmentRun, second)["state"] == "queued"


def test_a_started_run_can_be_claimed_again_at_the_daily_limit(db: Session) -> None:
    owner = make_account(db)
    _, started = queue(db, owner, "started", LATER)
    claimed = claim(db, 1)
    started_at = row(db, EnrichmentRun, started)["started_at"]
    assert return_run(db, owner.id, started, claimed.token, count_claim=False) is True
    # Older, so it would come first if it could be claimed.
    _, waiting = queue(db, owner, "waiting", CREATED_AT)

    again = claim(db, 1)

    assert again.id == started
    assert row(db, EnrichmentRun, started)["started_at"] == started_at
    assert claim_next(db, 1) is None
    assert row(db, EnrichmentRun, waiting)["state"] == "queued"


@pytest.mark.parametrize(
    ("seconds", "is_claimed"), [(-1, True), (0, False)], ids=["yesterday", "today"]
)
def test_the_daily_limit_counts_from_midnight_in_vietnam(
    db: Session, seconds: int, is_claimed: bool
) -> None:
    a = make_account(db, "a@example.test")
    b = make_account(db, "b@example.test")
    # Another account's finished run: the limit is shared, and finished runs count.
    keyword_id = add_keyword(db, a)
    earlier = add_run(db, a.id, keyword_id, state="succeeded", claims=1)
    db.execute(
        text(
            f"update enrichment_run set started_at = {VIETNAM_MIDNIGHT}"
            " + make_interval(secs => :seconds), finished_at = now() where id = :id"
        ),
        {"seconds": seconds, "id": earlier},
    )
    db.commit()
    _, waiting = queue(db, b)

    claimed = claim_next(db, 1)

    assert (claimed is not None) is is_claimed
    assert row(db, EnrichmentRun, waiting)["state"] == ("processing" if is_claimed else "queued")


def test_a_claim_that_ran_out(db: Session) -> None:
    owner = make_account(db)
    _, run_id = queue(db, owner)
    old = claim(db, 1)
    assert claim_next(db, 1) is None
    expire_claim(db, run_id)
    # The claim is held until another one takes the run.
    assert start_writing(db, owner.id, run_id, old.token) is True
    db.execute(text("update enrichment_run set started_at = started_at - interval '1 hour'"))
    db.commit()
    started_at = row(db, EnrichmentRun, run_id)["started_at"]

    new = claim(db, 1)

    assert (new.id, new.user_id) == (run_id, owner.id)
    assert new.token != old.token
    stored = row(db, EnrichmentRun, run_id)
    assert (stored["state"], stored["step"], stored["claims"]) == ("processing", "searching", 2)
    assert stored["claim_token"] == new.token
    assert stored["started_at"] == started_at
    assert stored["claimed_until"] - started_at > timedelta(hours=1)
    assert_claim_is_refused(db, owner.id, run_id, old.token)
    assert claimed_text(db, owner.id, run_id, new.token) == "osmosis"


def test_a_claim_that_ran_out_three_times_interrupts_the_run(db: Session) -> None:
    owner = make_account(db)
    _, run_id = queue(db, owner)
    for claims in (1, 2, 3):
        claimed = claim(db)
        assert claimed.id == run_id
        assert row(db, EnrichmentRun, run_id)["claims"] == claims
        if claims < 3:
            expire_claim(db, run_id)
    # The third claim is still live, so the run is left alone.
    assert claim_next(db, 10) is None
    assert row(db, EnrichmentRun, run_id)["state"] == "processing"
    expire_claim(db, run_id)

    assert claim_next(db, 10) is None

    stored = row(db, EnrichmentRun, run_id)
    assert (stored["state"], stored["error_code"]) == ("failed", "INTERRUPTED")
    assert (stored["step"], stored["claim_token"], stored["claimed_until"]) == (None, None, None)
    assert stored["finished_at"] is not None
    assert stored["claims"] == 3
    assert_claim_is_refused(db, owner.id, run_id, claimed.token)


@pytest.mark.parametrize(("count_claim", "claims"), [(False, 0), (True, 1)])
def test_returning_a_run(db: Session, count_claim: bool, claims: int) -> None:
    owner = make_account(db)
    _, newer = queue(db, owner, "newer", LATER)
    _, older = queue(db, owner, "older", CREATED_AT)
    claimed = claim(db)
    assert claimed.id == older
    assert start_writing(db, owner.id, older, claimed.token) is True
    started_at = row(db, EnrichmentRun, older)["started_at"]

    assert return_run(db, owner.id, older, claimed.token, count_claim=count_claim) is True

    stored = row(db, EnrichmentRun, older)
    assert (stored["state"], stored["step"], stored["claims"]) == ("queued", None, claims)
    assert (stored["claim_token"], stored["claimed_until"]) == (None, None)
    assert (stored["created_at"], stored["started_at"]) == (CREATED_AT, started_at)
    assert (stored["finished_at"], stored["error_code"]) == (None, None)
    assert_claim_is_refused(db, owner.id, older, claimed.token)
    assert claim(db).id == older
    assert row(db, EnrichmentRun, older)["claims"] == claims + 1
    assert row(db, EnrichmentRun, newer)["state"] == "queued"


def test_a_locked_run_does_not_stop_claiming(settings: Settings, db: Session) -> None:
    owner = make_account(db)
    keyword_id = add_keyword(db, owner, "used up")
    used_up = add_run(
        db,
        owner.id,
        keyword_id,
        state="processing",
        step="writing",
        claims=3,
        claim_token=uuid.uuid4(),
        claimed_until=CREATED_AT,
        started_at=CREATED_AT,
        created_at=CREATED_AT,
    )
    _, waiting = queue(db, owner, "waiting", LATER)
    before = row(db, EnrichmentRun, used_up)
    engine = make_engine(settings.database_url)

    try:
        # As a worker that is stuck in a save holds it.
        with Session(engine) as holder:
            holder.execute(
                select(EnrichmentRun.id).where(EnrichmentRun.id == used_up).with_for_update()
            )
            # A claim that waits for the lock fails here instead of hanging.
            db.execute(text("set local lock_timeout = '2s'"))

            assert claim(db).id == waiting
            assert row(db, EnrichmentRun, used_up) == before
            holder.rollback()
    finally:
        engine.dispose()

    assert claim_next(db, 10) is None
    stored = row(db, EnrichmentRun, used_up)
    assert (stored["state"], stored["error_code"]) == ("failed", "INTERRUPTED")
    assert (stored["step"], stored["claim_token"], stored["claims"]) == (None, None, 3)

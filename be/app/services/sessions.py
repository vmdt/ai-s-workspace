from datetime import timedelta

from sqlalchemy import delete, func, insert, select, update

from app.core.security import hash_token, new_token
from app.db.models import User, UserSession
from app.db.session import Session
from app.services.accounts import SignedInUser, VerifiedUser

SESSION_LIFETIME = timedelta(days=7)
RENEW_AFTER = timedelta(days=1)

MAX_TOKEN_LENGTH = 128


def _is_plausible(token: str) -> bool:
    return 0 < len(token) <= MAX_TOKEN_LENGTH


def create_session(db: Session, verified: VerifiedUser) -> str | None:
    """Return a new token, or None if the password changed since it was verified."""
    user_id = verified.user.id
    # A password reset after the check must not leave behind a session made with the old password.
    unchanged = db.execute(
        select(User.id)
        .where(User.id == user_id, User.password_hash == verified.password_hash)
        .with_for_update(read=True)
    ).one_or_none()
    if unchanged is None:
        db.rollback()
        return None

    # Skipping locked rows keeps simultaneous sign-ins of one user from deadlocking.
    expired = (
        select(UserSession.id)
        .where(UserSession.user_id == user_id, UserSession.expires_at <= func.now())
        .with_for_update(skip_locked=True)
    )
    db.execute(
        delete(UserSession).where(UserSession.id.in_(expired)),
        execution_options={"synchronize_session": False},
    )
    token = new_token()
    db.execute(
        insert(UserSession).values(
            user_id=user_id,
            token_hash=hash_token(token),
            renewed_at=func.now(),
            expires_at=func.now() + SESSION_LIFETIME,
        )
    )
    db.commit()
    return token


def find_user(db: Session, token: str) -> SignedInUser | None:
    if not _is_plausible(token):
        return None
    row = db.execute(
        select(User.id, User.name, User.email)
        .join(UserSession, UserSession.user_id == User.id)
        .where(UserSession.token_hash == hash_token(token), UserSession.expires_at > func.now())
    ).one_or_none()
    db.commit()
    return None if row is None else SignedInUser(id=row.id, name=row.name, email=row.email)


def renew_session(db: Session, token: str) -> bool:
    """Extend a session that was last renewed over a day ago. Returns whether it is valid."""
    if not _is_plausible(token):
        return False
    valid = (UserSession.token_hash == hash_token(token), UserSession.expires_at > func.now())
    db.execute(
        update(UserSession)
        .where(*valid, UserSession.renewed_at < func.now() - RENEW_AFTER)
        .values(renewed_at=func.now(), expires_at=func.now() + SESSION_LIFETIME),
        execution_options={"synchronize_session": False},
    )
    found = db.execute(select(UserSession.id).where(*valid)).one_or_none() is not None
    db.commit()
    return found


def delete_session(db: Session, token: str) -> None:
    if not _is_plausible(token):
        return
    db.execute(
        delete(UserSession).where(UserSession.token_hash == hash_token(token)),
        execution_options={"synchronize_session": False},
    )
    db.commit()

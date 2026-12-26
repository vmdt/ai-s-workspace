import re
import uuid
from dataclasses import dataclass, field
from typing import Literal

from psycopg.errors import UniqueViolation
from sqlalchemy import delete, insert, select, update
from sqlalchemy.exc import IntegrityError

from app.core.security import generate_password, hash_password, verify_password
from app.db.models import User, UserSession
from app.db.session import Session

MAX_EMAIL_LENGTH = 254

# The rule browsers apply to <input type="email">, plus a required dot in the domain.
_LABEL = r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
_EMAIL = re.compile(rf"[a-zA-Z0-9.!#$%&'*+/=?^_`{{|}}~-]+@{_LABEL}(?:\.{_LABEL})+")

AccountErrorCode = Literal["INVALID_EMAIL", "INVALID_NAME", "EMAIL_TAKEN", "NOT_FOUND"]

_MESSAGES: dict[AccountErrorCode, str] = {
    "INVALID_EMAIL": "The email is not valid.",
    "INVALID_NAME": "The name is empty.",
    "EMAIL_TAKEN": "An account with this email already exists.",
    "NOT_FOUND": "No account has this email.",
}


class AccountError(Exception):
    def __init__(self, code: AccountErrorCode) -> None:
        super().__init__(_MESSAGES[code])
        self.code = code


@dataclass(frozen=True)
class SignedInUser:
    id: uuid.UUID
    name: str
    email: str


@dataclass(frozen=True)
class VerifiedUser:
    user: SignedInUser
    password_hash: str = field(repr=False)


@dataclass(frozen=True)
class CreatedAccount:
    user_id: uuid.UUID
    password: str = field(repr=False)


def normalize_email(email: str) -> str:
    return email.strip().lower()


def is_valid_email(email: str) -> bool:
    return len(email) <= MAX_EMAIL_LENGTH and _EMAIL.fullmatch(email) is not None


def create_account(db: Session, email: str, name: str) -> CreatedAccount:
    email = normalize_email(email)
    name = name.strip()
    if not is_valid_email(email):
        raise AccountError("INVALID_EMAIL")
    if not name:
        raise AccountError("INVALID_NAME")

    password = generate_password()
    values = {"email": email, "name": name, "password_hash": hash_password(password)}
    try:
        user_id = db.execute(insert(User).values(values).returning(User.id)).scalar_one()
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if isinstance(error.orig, UniqueViolation):
            raise AccountError("EMAIL_TAKEN") from None
        raise
    return CreatedAccount(user_id, password)


def reset_password(db: Session, email: str) -> str:
    """Set a new password and sign the user out everywhere."""
    password = generate_password()
    user_id = db.execute(
        update(User)
        .where(User.email == normalize_email(email))
        .values(password_hash=hash_password(password))
        .returning(User.id)
    ).scalar_one_or_none()
    if user_id is None:
        db.rollback()
        raise AccountError("NOT_FOUND")
    db.execute(delete(UserSession).where(UserSession.user_id == user_id))
    db.commit()
    return password


def authenticate(db: Session, email: str, password: str) -> VerifiedUser | None:
    row = db.execute(
        select(User.id, User.name, User.email, User.password_hash).where(
            User.email == normalize_email(email)
        )
    ).one_or_none()
    # Hashing is slow by design, so give the connection back first.
    db.commit()

    # Runs for an unknown email too: the response time must not reveal which accounts exist.
    correct = verify_password(row.password_hash if row else None, password)
    if row is None or not correct:
        return None
    user = SignedInUser(id=row.id, name=row.name, email=row.email)
    return VerifiedUser(user, row.password_hash)

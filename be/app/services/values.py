"""Checks on values that come from a request, made before they reach the database."""

import re
import uuid

# Stricter than uuid.UUID(), which also accepts braces, a urn: prefix and missing hyphens.
_ID = re.compile(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}")


def parse_id(value: str) -> uuid.UUID | None:
    return uuid.UUID(value) if _ID.fullmatch(value) else None


def is_storable(text: str) -> bool:
    """Postgres can store neither a NUL character nor a lone surrogate."""
    if "\x00" in text:
        return False
    try:
        text.encode()
    except UnicodeEncodeError:
        # The error holds the learner's text. Answering False keeps it out of the exception that
        # the caller raises, because nothing is left to chain.
        return False
    return True

"""Rules shared by category names and tag names."""

import unicodedata

from app.services.values import is_storable

MAX_NAME_LENGTH = 50


class InvalidName(ValueError):
    pass


class DuplicateName(Exception):
    pass


def checked_name(name: str) -> str:
    """Return the name as it is stored: trimmed, and otherwise as typed."""
    name = name.strip()
    if not name:
        raise InvalidName("The name is empty.")
    if len(name) > MAX_NAME_LENGTH:
        raise InvalidName("The name is too long.")
    if not is_storable(name):
        raise InvalidName("The name contains characters that cannot be stored.")
    return name


def normalized_name(name: str) -> str:
    """Return the form in which two equal names are identical. Diacritics still count."""
    name = " ".join(unicodedata.normalize("NFC", name).split()).lower()
    # Lowercasing can split a letter into a base letter and a combining mark.
    return unicodedata.normalize("NFC", name)

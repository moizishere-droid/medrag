"""Shared signup and sign-in validation for the API and interface."""

import unicodedata


PASSWORD_REQUIREMENTS = "Use at least 12 characters, including 2 digits, 1 special character, and 1 uppercase letter."


def normalize_name(value: str) -> str:
    # Accept ordinary names (including spaces, accents and non-Latin scripts).
    # Reserve @ for email sign-in, and retain a reasonable storage/input bound.
    name = unicodedata.normalize("NFC", value.strip()).casefold()
    if not name or len(name) > 64 or "@" in name or not name.isprintable():
        raise ValueError("Enter a non-empty name without @ or control characters (up to 64 characters).")
    return name


def validate_signup_password(value: str) -> str:
    if (not 12 <= len(value) <= 128
            or sum(char in "0123456789" for char in value) < 2
            or not any(char.isupper() for char in value)
            or not any(char.isprintable() and not char.isalnum() and not char.isspace() for char in value)):
        raise ValueError(PASSWORD_REQUIREMENTS)
    return value

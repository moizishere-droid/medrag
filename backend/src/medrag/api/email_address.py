"""Conservative mailbox syntax validation; confirmation proves ownership."""
import re


def normalize_email(value: str) -> str:
    value = value.strip().lower()
    if len(value) > 254 or value.count("@") != 1:
        raise ValueError("Enter a valid email address.")
    local, domain = value.split("@")
    if not local or len(local) > 64 or not re.fullmatch(r"[a-z0-9!#$%&'*+/=?^_`{|}~.-]+", local):
        raise ValueError("Enter a valid email address.")
    if local.startswith(".") or local.endswith(".") or ".." in local:
        raise ValueError("Enter a valid email address.")
    try:
        domain = domain.encode("idna").decode("ascii")
    except UnicodeError:
        raise ValueError("Enter a valid email address.") from None
    labels = domain.split(".")
    if len(labels) < 2 or any(not re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label) for label in labels):
        raise ValueError("Enter a valid email address.")
    normalized = f"{local}@{domain}"
    if len(normalized) > 254:
        raise ValueError("Enter a valid email address.")
    return normalized

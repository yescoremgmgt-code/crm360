import re
import unicodedata


def slugify(value: str) -> str:
    """'Hitesh Sharma' -> 'hitesh-sharma', 'Aditi 1' -> 'aditi-1'."""
    value = unicodedata.normalize("NFKD", value).encode("ascii", "ignore").decode("ascii")
    value = re.sub(r"[^a-zA-Z0-9]+", "-", value).strip("-").lower()
    return value[:140]

"""The current time as receipts keep it: UTC, ISO 8601 with microseconds and a Z. Other packages' own
formats are stored in files, so they are not merged into this one.
"""
from datetime import datetime, timezone


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")

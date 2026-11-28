"""Ids and references of the data files (DATA_FILES.md, "Ids", "Names of folders and files" and "References").

An id that exists is kept as it is; a new one is a kind prefix, a hyphen and a ULID (ten characters of time in
milliseconds and sixteen random ones, Crockford base32), so ids sort by time and two computers do not make
the same one. A label is the short name people see in a folder or file name; the id stays the identity.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
import re
import time

CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
ID = re.compile(r"[A-Za-z0-9._:-]{1,200}")  # an id a reference can name: no #, no @, no space
STORED_ID = re.compile(r"[^\x00-\x1f\x7f]{1,1000}")  # an id a record may have: kept ids are as the database has them
_PREFIX = re.compile(r"[A-Z]{1,3}")
_PART = re.compile(r"[A-Za-z0-9._-]{1,200}")
LABEL_LENGTHS = (4, 6, 8)


def _base32(number: int, length: int) -> str:
    return "".join(CROCKFORD[(number >> (5 * place)) & 31] for place in reversed(range(length)))


def new_id(prefix: str, *, now_ms: int | None = None, random_bytes: bytes | None = None) -> str:
    """A new id such as K-01JDK3M8Q2…; now_ms and random_bytes (ten bytes) only for tests."""
    if _PREFIX.fullmatch(prefix) is None:
        raise ValueError("RECORD_ID_PREFIX_INVALID")
    milliseconds = int(time.time() * 1000) if now_ms is None else now_ms
    randomness = int.from_bytes(os.urandom(10) if random_bytes is None else random_bytes, "big")
    return f"{prefix}-{_base32(milliseconds, 10)}{_base32(randomness, 16)}"


def label(prefix: str, identity: str, length: int = 4) -> str:
    """prefix, a hyphen and the first length characters (base32) of the SHA-256 of the id: P-4F2A."""
    if _PREFIX.fullmatch(prefix) is None:
        raise ValueError("RECORD_ID_PREFIX_INVALID")
    if length not in LABEL_LENGTHS:
        raise ValueError("RECORD_LABEL_LENGTH_INVALID")
    number = int.from_bytes(hashlib.sha256(identity.encode("utf-8")).digest()[:5], "big")
    return f"{prefix}-{_base32(number, 8)[:length]}"


def pick_label(prefix: str, identity: str, taken: set[str] | frozenset[str]) -> str:
    """The shortest label of the id that is not among the labels already used in the same folder."""
    for length in LABEL_LENGTHS:
        candidate = label(prefix, identity, length)
        if candidate not in taken:
            return candidate
    raise ValueError("RECORD_LABEL_TAKEN")


@dataclass(frozen=True)
class Ref:
    id: str
    part: str | None = None
    version: int | None = None

    def __str__(self) -> str:
        text = self.id
        if self.part is not None:
            text += "#" + self.part
        if self.version is not None:
            text += "@" + str(self.version)
        return text


def parse_ref(text: str) -> Ref:
    """<id>[#<part>][@<version>]: Smith2024#c0042, A-01JDK…@2, fb_91c0…"""
    if not isinstance(text, str):
        raise ValueError("RECORD_REF_INVALID")
    rest, version = text, None
    if "@" in rest:
        rest, number = rest.split("@", 1)
        if not number.isdigit() or int(number) < 1:
            raise ValueError("RECORD_REF_INVALID")
        version = int(number)
    part = None
    if "#" in rest:
        rest, part = rest.split("#", 1)
        if _PART.fullmatch(part) is None:
            raise ValueError("RECORD_REF_INVALID")
    if ID.fullmatch(rest) is None:
        raise ValueError("RECORD_REF_INVALID")
    return Ref(rest, part, version)

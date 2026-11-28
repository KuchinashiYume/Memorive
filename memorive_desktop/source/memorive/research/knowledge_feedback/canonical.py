"""COMPATIBILITY (兼容): the hashing helpers under the module name knowledge feedback and session
refinement first used; they live in platform/jcs.py and platform/hashed_payloads.py. The tests of
both import them here.
"""

from memorive.platform.jcs import canonical_json_bytes, sha256_bytes, typed_payload_hash
from memorive.platform.hashed_payloads import (
    make_hashed_payload,
    validate_hash_descriptor,
    verify_hashed_payload,
)

__all__ = [
    "canonical_json_bytes",
    "make_hashed_payload",
    "sha256_bytes",
    "typed_payload_hash",
    "validate_hash_descriptor",
    "verify_hashed_payload",
]

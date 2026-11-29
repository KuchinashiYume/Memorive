from contextlib import contextmanager
import hashlib
from pathlib import Path

import pytest

from memorive.documents.processing.evidence_package import CoreEvidencePackageAdapter
from memorive.platform.ledger.errors import EvidenceConflictError


@pytest.mark.parametrize("scenario", ["consistent_at_read", "mixed_receipt", "ordinary", "bad_digest", "bad_size", "empty"])
def test_verify_one_archive_version(tmp_path, monkeypatch, scenario):
    source = b"" if scenario == "empty" else (b"synthetic archive member" * 110000)
    replacement = b"later archive"
    path = tmp_path/"archive.zip"
    path.write_bytes(source)
    digest = hashlib.sha256(source).hexdigest()
    receipt = {"archive_sha256": "0"*64 if scenario == "bad_digest" else digest,
               "archive_size": len(replacement) if scenario == "mixed_receipt" else len(source) + (scenario == "bad_size")}
    open_original = Path.open
    reads = []
    def observing_open(self, *args, **kwargs):
        stream = open_original(self, *args, **kwargs)
        if self != path or (args[0] if args else kwargs.get("mode")) != "rb":
            return stream
        @contextmanager
        def observed():
            class Reader:
                def read(self, size=-1):
                    reads.append(size)
                    return stream.read(size)
            with stream:
                yield Reader()
            if scenario in {"consistent_at_read", "mixed_receipt"}:
                with open_original(path, "wb") as writer:
                    writer.write(replacement)
        return observed()
    monkeypatch.setattr(Path, "open", observing_open)
    try:
        CoreEvidencePackageAdapter._verify_archive(path, receipt)
        result = "accepted"
    except EvidenceConflictError as exc:
        result = str(exc)
    expected = {"bad_digest": "archive SHA-256 disagrees with receipt",
                "bad_size": "archive size disagrees with receipt",
                "mixed_receipt": "archive size disagrees with receipt"}.get(scenario, "accepted")
    assert result == expected, "hash and size described different archive versions"
    assert reads

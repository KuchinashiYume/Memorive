import errno
from pathlib import Path

import pytest

from memorive.models.gateway.local_capability import secure_storage as storage


@pytest.mark.parametrize("mode", ["unreadable", "disappeared", "healthy"])
def test_directory_copy_cannot_publish_omitted_files(tmp_path, monkeypatch, mode):
    source = tmp_path / "source"
    nested = source / "nested"
    nested.mkdir(parents=True)
    original = nested / "document.txt"
    original.write_bytes(b"synthetic content")
    destination = tmp_path / "archive"
    monkeypatch.setattr(storage, "_dpapi_protect", lambda data, entropy: b"fixture:" + data)
    monkeypatch.setattr(storage, "_dpapi_unprotect", lambda data, entropy: data.removeprefix(b"fixture:"))
    scan = storage.os.scandir

    def scandir(path):
        if mode != "healthy" and Path(path) == nested:
            code = errno.EACCES if mode == "unreadable" else errno.ENOENT
            raise OSError(code, "synthetic enumeration failure", str(path))
        return scan(path)

    monkeypatch.setattr(storage.os, "scandir", scandir)
    if mode != "healthy":
        with pytest.raises(storage.SecureStorageError, match="SOURCE_DIRECTORY_UNREADABLE"):
            storage.encrypt_selected_path(source, destination, chunk_size=4096)
        assert not destination.exists() and not list(tmp_path.glob(".secure-build-*"))
    else:
        receipt = storage.encrypt_selected_path(source, destination, chunk_size=4096)
        assert receipt["object_count"] == 1 and storage.verify_encrypted_copy(destination) == receipt
        restored = storage.restore_encrypted_copy(destination, tmp_path / "restored")
        assert (Path(restored["restored_root"]) / "nested"/"document.txt").read_bytes() == original.read_bytes()
    assert original.read_bytes() == b"synthetic content"

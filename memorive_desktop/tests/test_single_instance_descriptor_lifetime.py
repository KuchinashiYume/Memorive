"""The published desktop descriptor and its primary lock have the same owner."""
import json
from pathlib import Path
from threading import Event, Thread

import pytest

from memorive.desktop.service import single_instance as module


@pytest.mark.parametrize("failure", ["write", "replace"])
def test_failed_publication_releases_claim_and_preserves_prior_descriptor(tmp_path, monkeypatch, failure):
    first = module.SingleInstanceCoordinator(tmp_path, application_id="first")
    next_owner = module.SingleInstanceCoordinator(tmp_path, application_id="second")
    prior = b"previous descriptor"
    first.descriptor_path.write_bytes(prior)
    original_write = Path.write_bytes

    def partial_write(path, data):
        original_write(path, data[:3])
        raise OSError("synthetic write failure")

    def fail_replace(source, target):
        raise OSError("synthetic replace failure")

    try:
        with monkeypatch.context() as patch:
            if failure == "write":
                patch.setattr(Path, "write_bytes", partial_write)
            else:
                patch.setattr(module.os, "replace", fail_replace)
            with pytest.raises(OSError, match="synthetic"):
                first.acquire_primary()
        assert first.descriptor_path.read_bytes() == prior
        assert next_owner.acquire_primary()
        assert not first.acquire_primary()
        assert json.loads(next_owner.descriptor_path.read_bytes())["application_id"] == "second"
        assert not list(tmp_path.glob(".*.tmp"))
    finally:
        first.release()
        next_owner.release()


def test_previous_primary_cannot_unlink_a_successor_descriptor(tmp_path, monkeypatch):
    first = module.SingleInstanceCoordinator(tmp_path, application_id="first")
    second = module.SingleInstanceCoordinator(tmp_path, application_id="second")
    assert first.acquire_primary()
    at_unlink, proceed = Event(), Event()
    original = Path.unlink
    failures = []

    def gated_unlink(path, *args, **kwargs):
        if path == first.descriptor_path:
            at_unlink.set()
            assert proceed.wait(10)
        return original(path, *args, **kwargs)

    def release_first():
        try:
            first.release()
        except BaseException as exc:
            failures.append(exc)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "unlink", gated_unlink)
        worker = Thread(target=release_first)
        worker.start()
        try:
            assert at_unlink.wait(10)
            claimed_before_removal = second.acquire_primary()
        finally:
            proceed.set()
            worker.join(10)
    try:
        assert not worker.is_alive() and not failures
        assert not claimed_before_removal
        assert second.acquire_primary()
        assert json.loads(second.descriptor_path.read_bytes())["application_id"] == "second"
        first.release()
        assert second.descriptor_path.exists()
    finally:
        second.release()


def test_unlink_failure_still_allows_next_owner(tmp_path, monkeypatch):
    first = module.SingleInstanceCoordinator(tmp_path)
    second = module.SingleInstanceCoordinator(tmp_path)
    assert first.acquire_primary()
    original = Path.unlink

    def fail_unlink(path, *args, **kwargs):
        if path == first.descriptor_path:
            raise PermissionError("synthetic cleanup failure")
        return original(path, *args, **kwargs)

    try:
        with monkeypatch.context() as patch:
            patch.setattr(Path, "unlink", fail_unlink)
            with pytest.raises(PermissionError, match="synthetic"):
                first.release()
        assert second.acquire_primary()
    finally:
        first.release()
        second.release()

from pathlib import Path

import pytest

from memorive.desktop.api import product_api
from memorive.desktop.service import single_instance


@pytest.mark.parametrize("phase", ["construct", "start", "close"])
def test_failed_startup_releases_the_same_profile_for_retry(tmp_path, monkeypatch, phase):
    managers = []
    held = []
    Original = single_instance.SingleInstanceCoordinator
    class Watched(Original):
        def acquire_primary(self):
            held.append(self)
            return super().acquire_primary()
    class Process:
        def __init__(self, *args, **kwargs):
            if phase == "construct":
                raise OSError("constructor failed")
            managers.append("created")
        def start(self):
            raise RuntimeError("startup failed")
        def close(self):
            managers.append("closed")
            if phase == "close":
                raise OSError("shutdown failed")
    monkeypatch.setattr(single_instance, "SingleInstanceCoordinator", Watched)
    monkeypatch.setattr(product_api, "ServiceProcessManager", Process)
    source = Path(__file__).resolve().parents[1] / "source"
    try:
        with pytest.raises((OSError, RuntimeError), match={"construct": "constructor failed", "start": "startup failed",
                                                         "close": "shutdown failed"}[phase]):
            product_api.ProductApi(tmp_path / "state", source, source / "facade_method_binding.json", test_fixture_mode=True)
        assert managers == ([] if phase == "construct" else ["created", "closed"])
        [primary] = held
        retry = Original(primary.profile_root)
        try:
            assert retry.acquire_primary(), "primary lock leaked after failed startup"
        finally:
            retry.release()
    finally:
        for primary in held:
            primary.release()

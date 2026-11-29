"""Stopping background vector generation does not depend on the foreground job finishing."""
import threading
from types import SimpleNamespace

import pytest

from memorive.research.ranking import piece_vectors
from tests.test_piece_vectors import CLOUD, LOCAL, Setting


@pytest.mark.parametrize("model", [LOCAL, CLOUD])
def test_stop_releases_the_worker_while_the_question_remains_busy(tmp_path, monkeypatch, model):
    setting = Setting(tmp_path, model)
    waiting, resume, polled_again = threading.Event(), threading.Event(), threading.Event()
    def pause(_interval):
        if waiting.is_set():
            polled_again.set()
            raise AssertionError("worker waited for the ongoing foreground job after stop")
        waiting.set()
        assert resume.wait(10)
    monkeypatch.setattr(piece_vectors, "time", SimpleNamespace(sleep=pause))
    setting.busy = True
    try:
        assert setting.vectors.request("p", by_user=True)
        assert waiting.wait(10)
        thread = setting.vectors.thread
        setting.vectors.stop("p")
        resume.set()
        thread.join(10)
        assert not thread.is_alive()
        assert not polled_again.is_set()
        assert setting.vectors.status("p")["state"] == "STOPPED"
        assert setting.embedding.asked == [] and setting.stored == []
        assert setting.vectors.request("p") is False
        setting.busy = False
        assert setting.vectors.request("p", by_user=True)
        assert setting.wait()["done"] == 3
        assert setting.stored == ["p"] and len(setting.embedding.asked) == 1
    finally:
        resume.set()
        setting.vectors.close()

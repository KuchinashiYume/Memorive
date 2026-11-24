"""data_location.*: where the data is, and moving it to another place (data_move), as the settings show it."""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess
import sys
import threading
from typing import Any, Mapping

from active_place import active_place
from data_move import former, record
from data_move.check import Refusal, check
from data_move.copying import DataMoveError, tree
from data_move.run import drop, environment
from memorive.documents.storage.mover import COPYING
from product_identity import _owned_path, data_root, profile_namespace

METHODS = frozenset("data_location." + name for name in ("status", "check", "move", "discard", "remove_former"))


class DataLocation:
    """api: the window's ProductApi."""

    def __init__(self, api: Any):
        self.api = api
        self._lock = threading.Lock()
        self._sizes: dict[str, int | None] = {}  # of folders, as they were measured; None: being measured

    def call(self, method: str, params: Mapping[str, Any]) -> Any:
        fields = {"check": {"folder"}, "move": {"folder"}, "remove_former": {"folder"}}.get(method.removeprefix("data_location."), set())
        if method not in METHODS or set(params) != fields or not all(isinstance(value, str) and value for value in params.values()):
            raise ValueError("DATA_LOCATION_PARAMS_INVALID")
        return getattr(self, method.removeprefix("data_location."))(**params)

    # ── where it is ──

    def status(self) -> dict[str, Any]:
        place, data = self._place(), self._data()
        moves = record.read(place.program) if place.version is not None else {"former": [], "move": None}
        space = shutil.disk_usage(data)
        unfinished = moves["move"]
        return {
            "path": str(data), "bytes": self._size(data), "free_bytes": space.free, "total_bytes": space.total,
            "changeable": self._why_not() is None, "why_not": self._why_not(),
            "former": [{"path": move["kept_as"], "bytes": self._size(Path(move["kept_as"])), "moved_at": move["moved_at"]}
                       for move in moves["former"] if move.get("kept_as") and Path(move["kept_as"]).is_dir()],
            "unfinished": unfinished and {"target": unfinished["target"], "stage": unfinished["stage"], "total": unfinished.get("total"),
                                          "error": unfinished.get("error")},
        }

    @staticmethod
    def _place():
        return active_place(_owned_path(sys.executable))

    def _data(self) -> Path:
        place = self._place()
        if getattr(sys, "frozen", False):
            return Path(data_root(place, profile_namespace()))
        return self.api._state_dir

    def _why_not(self) -> str | None:
        if not getattr(sys, "frozen", False):
            return "DATA_LOCATION_RUN_FROM_SOURCE"
        return "DATA_LOCATION_PORTABLE" if self._place().portable else None

    def _size(self, folder: Path) -> int | None:
        """How much is in a folder. It is measured beside, which takes a while; None until then."""
        with self._lock:
            if str(folder) not in self._sizes:
                self._sizes[str(folder)] = None
                threading.Thread(target=self._measure, args=(folder,), name="memorive-data-size", daemon=True).start()
            return self._sizes[str(folder)]

    def _measure(self, folder: Path) -> None:
        try:
            size = sum(facts[0] for facts in tree(folder).files.values())
        except (OSError, DataMoveError):
            return
        with self._lock:
            self._sizes[str(folder)] = size

    # ── moving it ──

    def check(self, folder: str) -> dict[str, Any]:
        found, _keep_out = self._check(folder)
        return found

    def _check(self, folder: str) -> tuple[dict[str, Any], list[Path]]:
        if self._why_not():
            raise ValueError(self._why_not())
        locations = self.api._service.call("storage.list", {})
        keep_out = [Path(location["path"]) for location in locations["locations"] if not location["built_in"]]
        under_way = record.move_under_way(self._place().program)
        found = check(self._place().program, self._data(), Path(folder), keep_out)
        refusals = list(found.refusals)
        if under_way and Path(under_way["target"]) != found.target:
            refusals.insert(0, Refusal("DATA_MOVE_ANOTHER_UNFINISHED", under_way["target"]))
        running = [job for job in self.api._service.call("list_jobs", {}).get("jobs", ())
                   if str(job.get("job_control_state", "")).upper() in ("RUNNING", "STARTED", "IN_PROGRESS") and not self.api._sample_job(job)]
        if running:
            refusals.append(Refusal("DATA_MOVE_JOBS_RUNNING", str(len(running))))
        # Those that wait for their turn, for a job or for a drive are in the data, and wait on at its new place.
        copying = sum(paper["state"] == COPYING for paper in self.api._service.call("storage.moves", {})["moves"])
        if copying:
            refusals.append(Refusal("DATA_MOVE_PAPERS_MOVING", str(copying)))
        answers = sum(not answer.done() for answer in list(getattr(getattr(self.api, "_memo", None), "futures", {}).values()))
        if answers:
            refusals.append(Refusal("DATA_MOVE_ANSWERS_RUNNING", str(answers)))
        research = getattr(self.api, "_research", None)
        if research is not None and research.has_active_run():
            refusals.append(Refusal("DATA_MOVE_RESEARCH_RUNNING"))
        return {"from": str(self._data()), "target": str(found.target), "bytes": found.bytes, "free_bytes": found.free,
                "refusals": [{"code": refusal.code, "detail": refusal.detail} for refusal in refusals]}, keep_out

    def move(self, folder: str) -> dict[str, Any]:
        """Ask for the move and close the program; the move begins when nothing has the data open any more."""
        found, keep_out = self._check(folder)
        if found["refusals"]:
            return {"status": "REFUSED", **found}
        program, preferences = self._place().program, self.api._current_preferences()
        record.begin(program, self._data(), Path(found["target"]), keep_out=[str(location) for location in keep_out],
                     language=preferences.get("language", "zh-CN"), font_scale_percent=preferences.get("font_scale_percent", 100),
                     placement=self._window_placement())
        mover = subprocess.Popen([sys.executable, "--memo-move-data"], cwd=str(program), close_fds=True, env=environment(program))
        record.advance(program, record.REQUESTED, pid=mover.pid)
        self.api.exit_application({})
        return {"status": "WAITING_FOR_APPLICATION_EXIT", **found}

    def _window_placement(self) -> list[int] | None:
        from data_move.window import placement
        chrome = getattr(self.api, "_main_chrome", None)
        return placement(chrome.hwnd) if chrome is not None and chrome.installed else None

    def discard(self) -> dict[str, Any]:
        """Delete what was copied of a move that did not go on."""
        drop(self._place().program)
        return self.status()

    def remove_former(self, folder: str) -> dict[str, Any]:
        """Delete a folder that was the data before."""
        removed = former.remove(self._place().program, Path(folder))
        with self._lock:
            self._sizes.pop(folder, None)
        return {**removed, **self.status()}


__all__ = ["DataLocation", "METHODS"]

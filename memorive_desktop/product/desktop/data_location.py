"""data_location.*: where the data is, and moving it to another place (data_move), as the settings show it."""
from __future__ import annotations

import logging
from pathlib import Path
import shutil
import sys
import threading
from typing import Any, Mapping

import update_startup
from active_place import active_place
from data_move import former, record
from data_move.check import Refusal, check
from data_move.copying import DataMoveError, tree
from data_move.processes import users_of
from data_move.run import FAILED, Move, drop
from memorive.documents.storage.mover import COPYING
from product_identity import _owned_path, data_root, profile_namespace

METHODS = frozenset("data_location." + name for name in (
    "status", "check", "move", "progress", "cancel", "go_back", "reopen", "discard", "remove_former"))


class DataLocation:
    """api: the window's ProductApi."""

    def __init__(self, api: Any):
        self.api = api
        self._lock = threading.Lock()
        self._sizes: dict[str, int | None] = {}  # of folders, as they were measured; None: being measured
        self._move: Move | None = None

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
        if self.api._service.call("settings.workflow_exam_status", {})["state"] == "RUNNING":
            refusals.append(Refusal("DATA_MOVE_EXAM_RUNNING"))
        answers = sum(not answer.done() for answer in list(getattr(getattr(self.api, "_memo", None), "futures", {}).values()))
        if answers:
            refusals.append(Refusal("DATA_MOVE_ANSWERS_RUNNING", str(answers)))
        research = getattr(self.api, "_research", None)
        if research is not None and research.has_active_run():
            refusals.append(Refusal("DATA_MOVE_RESEARCH_RUNNING"))
        users = users_of(self._place().program)
        if users:
            refusals.append(Refusal("DATA_MOVE_PROGRAMS_CONNECTED", ", ".join(users)))
        return {"from": str(self._data()), "target": str(found.target), "bytes": found.bytes, "free_bytes": found.free,
                "refusals": [{"code": refusal.code, "detail": refusal.detail} for refusal in refusals]}, keep_out

    def move(self, folder: str) -> dict[str, Any]:
        """Begin the move. Everything else ends: from now on only progress, cancel, go_back and reopen are answered."""
        found, keep_out = self._check(folder)
        if found["refusals"]:
            return {"status": "REFUSED", **found}
        program, data = self._place().program, self._data()
        record.begin(program, data, Path(found["target"]))
        self._move = Move(program, keep_out=keep_out, stop=lambda: self._stop(data), alone=self.api._single_instance.release,
                          over=lambda: self.api._window.destroy())
        threading.Thread(target=self._move.run, name="memorive-data-move", daemon=True).start()
        return {"status": "MOVING", **found}

    def _stop(self, data: Path) -> None:
        self.api._stop_for_data_move()
        for logger in (logging.getLogger(), *map(logging.getLogger, list(logging.root.manager.loggerDict))):
            for handler in list(logger.handlers):
                if isinstance(handler, logging.FileHandler) and record.below(handler.baseFilename, data) is not None:
                    logger.removeHandler(handler)  # what it is told from now on would not be in the copy
                    handler.close()
        update_startup.release()

    def progress(self) -> dict[str, Any]:
        return self._move.state() if self._move is not None else {"phase": None}

    def cancel(self) -> dict[str, Any]:
        return self._tell("cancel")

    def go_back(self) -> dict[str, Any]:
        """To the old place, while the program has not opened at the new one."""
        return self._tell("go_back")

    def reopen(self) -> dict[str, Any]:
        """After a move that was not made: the program opens again, and this window closes."""
        if self.progress()["phase"] != FAILED:
            raise ValueError("DATA_MOVE_NOT_FAILED")
        return self._tell("reopen")

    def _tell(self, what: str) -> dict[str, Any]:
        if self._move is None:
            raise ValueError("DATA_MOVE_NOT_UNDER_WAY")
        getattr(self._move, what)()
        return self.progress()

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

"""storage.*: the methods with which the window shows and changes the storage locations."""
from __future__ import annotations

import inspect
from pathlib import Path
import re
import shutil
import sys
from typing import Any, Mapping

from memorive.documents.storage.mover import WAITING, PaperMover
from memorive.platform.folders import BUILT_IN, MaterialPlaces
from memorive.platform.windows_paths import plain_path, windows_io_path

STORAGE_METHODS = ("storage.list", "storage.add", "storage.rename", "storage.set_default", "storage.remove",
                   "storage.point_to", "storage.move", "storage.moves", "storage.stop")


def _owner(start: Path, marker: str) -> Path | None:
    """The folder above start that has the installer's marker."""
    return next((folder for folder in (start, *start.parents) if (folder / marker).is_file()), None)


class StorageService:
    def __init__(self, places: MaterialPlaces, profile_root: Path, mover: PaperMover):
        self.places = places
        self.storage = places.storage
        self.mover = mover
        profile_root = plain_path(profile_root)
        self.data = _owner(profile_root, "data-owner.json") or profile_root.parent
        program = Path(sys.executable).parent
        self.keep_out = (self.data, _owner(program, "install-owner.json") or program)

    def call(self, method: str, params: Mapping[str, Any]) -> Any:
        if method not in STORAGE_METHODS:
            raise ValueError("STORAGE_METHOD_NOT_ALLOWLISTED")
        target = getattr(self, method.removeprefix("storage."))
        try:
            inspect.signature(target).bind(**dict(params))
        except TypeError as error:
            raise ValueError(f"STORAGE_PARAMS_INVALID:{method}") from error
        return target(**dict(params))

    def list(self) -> dict[str, Any]:
        register = self.storage.register()
        papers: dict[str, set] = {}
        sizes: dict[str, int] = {}
        for paper, location, size in register.products.values():
            papers.setdefault(location, set()).add(paper)
            sizes[location] = sizes.get(location, 0) + size
        built_in = {"id": BUILT_IN, "name": "", "path": str(self.data), "built_in": True, "online": True,
                    "removed": False, "default": register.default == BUILT_IN, **self._space(self.data)}
        return {"locations": [built_in, *({
            "id": location.id, "name": location.name, "path": str(location.path), "built_in": False,
            "online": self.storage.online(location, now=True), "removed": location.removed,
            "default": register.default == location.id, "papers": len(papers.get(location.id, ())),
            "bytes": sizes.get(location.id, 0), **self._space(location.path),
        } for location in register.locations.values())],
            "moving": len(self.moves()["moves"]), "to_clear": len(register.cleanups)}

    @staticmethod
    def _space(folder: Path) -> dict[str, int | None]:
        try:
            space = shutil.disk_usage(windows_io_path(folder))
        except OSError:
            return {"free_bytes": None, "total_bytes": None}
        return {"free_bytes": space.free, "total_bytes": space.total}

    def add(self, path: str) -> dict[str, Any]:
        return self._changed(self.storage.add(path, self.keep_out).id)

    def rename(self, location_id: str, name: str) -> dict[str, Any]:
        return self._changed(self.storage.rename(location_id, name).id)

    def set_default(self, location_id: str) -> dict[str, Any]:
        self.storage.set_default(location_id)
        return self._changed(location_id)

    def remove(self, location_id: str) -> dict[str, Any]:
        self.storage.remove(location_id)
        return self._changed(location_id)

    def point_to(self, location_id: str, path: str) -> dict[str, Any]:
        self.storage.point_to(location_id, path)
        self.mover.look(*(paper for paper, state in list(self.mover.states.items())
                          if state["waits_for"] == location_id))
        return self._changed(location_id)

    def move(self, papers: list[str], location_id: str) -> dict[str, Any]:
        """Papers, by the sha256 of their source, are to go to a location. They go one after the other, each when no
        job of it is at work; a paper that was not processed goes after it was."""
        register = self.storage.register()
        if location_id != BUILT_IN and (
                location_id not in register.locations or register.locations[location_id].removed):
            raise ValueError("STORAGE_LOCATION_UNKNOWN")
        if not all(isinstance(paper, str) and re.fullmatch(r"[A-F0-9]{64}", paper) for paper in papers):
            raise ValueError("STORAGE_PARAMS_INVALID:storage.move")
        with self.storage.writing() as db:
            db.executemany("INSERT OR REPLACE INTO papers VALUES(?, ?)", [(paper, location_id) for paper in papers])
        self.mover.look(*papers)
        return self.moves()

    def moves(self) -> dict[str, Any]:
        """The papers on their way: where to, what is copied, what they wait for."""
        states = {paper: {"location_id": location, "state": WAITING, "copied": 0, "total": 0, "waits_for": None, "error": None}
                  for paper, location in self.storage.register().papers.items()}
        states.update({paper: dict(state) for paper, state in list(self.mover.states.items())})
        return {"moves": [{"paper": paper, **state} for paper, state in states.items()]}

    def stop(self, papers: list[str]) -> dict[str, Any]:
        for paper in papers:
            self.mover.stop(paper)
        return self.moves()

    def _changed(self, location_id: str) -> dict[str, Any]:
        return {"location_id": location_id, **self.list()}


__all__ = ["STORAGE_METHODS", "StorageService"]

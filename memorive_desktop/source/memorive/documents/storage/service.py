"""storage.*: the methods with which the window shows and changes the storage locations."""
from __future__ import annotations

import inspect
from pathlib import Path
import shutil
import sys
from typing import Any, Mapping

from memorive.platform.folders import BUILT_IN, MaterialPlaces
from memorive.platform.windows_paths import plain_path, windows_io_path

STORAGE_METHODS = ("storage.list", "storage.add", "storage.rename", "storage.set_default", "storage.remove",
                   "storage.point_to")


def _owner(start: Path, marker: str) -> Path | None:
    """The folder above start that has the installer's marker."""
    return next((folder for folder in (start, *start.parents) if (folder / marker).is_file()), None)


class StorageService:
    def __init__(self, places: MaterialPlaces, profile_root: Path):
        self.places = places
        self.storage = places.storage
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
        } for location in register.locations.values())]}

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
        return self._changed(self.storage.point_to(location_id, path).id)

    def _changed(self, location_id: str) -> dict[str, Any]:
        return {"location_id": location_id, **self.list()}


__all__ = ["STORAGE_METHODS", "StorageService"]

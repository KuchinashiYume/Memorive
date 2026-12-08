"""MaterialPlaces: where a profile keeps the files of its document jobs. Only this module knows the
layout (a test checks that); the other packages ask it.
- A job's folder holds what it needs to run and resume (checkpoints, receipts, model calls, logs).
- Its products, the files the library shows, lie below products(job): in that folder or in the
  storage location the paper was moved to (storage.py).
- A product is saved with its job as core-artifact:<job>:<path below the products>, so it is found
  wherever the products are now.
Folders come in the long Windows form where policy.py gives them so (titles make long paths).
"""
from __future__ import annotations

from functools import cached_property
from pathlib import Path
from typing import Callable

from memorive.platform.folders.policy import ProfileFolderManager
from memorive.platform.folders.storage import Location, StorageLocations


def product_locator(job_id: str, relative: str) -> str:
    return f"core-artifact:{job_id}:{relative}"


def product_relative(job_id: str, locator: str) -> str | None:
    prefix = product_locator(job_id, "")
    return locator[len(prefix):] if locator.startswith(prefix) else None


class MaterialPlaces:
    """profile_path gives the folder of a profile area (ProfileFolderManager.path_for)."""

    def __init__(self, profile_path: Callable[[str], Path]):
        self._profile_path = profile_path
        self.storage = StorageLocations(lambda: self.jobs / "storage.sqlite3",
                                        lambda: self._profile_path("LIBRARY") / "locations.json")

    @classmethod
    def of_workspace(cls, workspace: Path) -> "MaterialPlaces | None":
        """The places of the profile a research workspace is part of; None for a workspace of its own."""
        try:
            folders = ProfileFolderManager(workspace.parents[1])
        except (IndexError, OSError, ValueError):  # no such folders, or a program without the folder policy
            return None
        return cls(folders.path_for) if folders.path_for("WORKSPACE") / "research_workspace" == workspace else None

    @cached_property
    def library(self) -> Path:
        """The library's folder of the profile (its card versions, its storage locations)."""
        return self._profile_path("LIBRARY")

    @cached_property
    def jobs(self) -> Path:
        """The folder the job folders are in; records of all jobs (reviews, structures) lie in it too."""
        return self._profile_path("Core_JOBS")

    def job(self, job_id: str) -> Path:
        return self.jobs / job_id

    def products(self, job_id: str) -> Path:
        location = self.storage.of_job(job_id)
        return self.products_in_data(job_id) if location is None else location.products(job_id)

    def products_in_data(self, job_id: str) -> Path:
        return self.job(job_id) / "artifacts"

    def offline(self, job_id: str) -> Location | None:
        location = self.storage.of_job(job_id)
        return None if location is None or self.storage.online(location) else location

    def product_now(self, job_id: str, recorded: str) -> Path:
        """A product recorded by its absolute path, found below the products as they are now.
        COMPATIBILITY (兼容): receipts of the main workflow and page layouts of research material keep
        absolute paths; after the data or the paper moved, the file is at the same place below the job's
        products. Callers compare its hash.
        """
        parts = Path(recorded).parts
        for i in range(len(parts) - 1, 0, -1):
            if parts[i] == job_id:
                below = parts[i + 1:]
                if below[:1] == ("artifacts",):  # in the data
                    below = below[1:]
                elif parts[i - 1] == self.jobs.name:  # another folder of the job, which holds no products
                    break
                return self.products(job_id).joinpath(*below)
        return Path(recorded)

    def job_of(self, recorded: str) -> str | None:
        """The job whose product is recorded by its absolute path in the data, where every product was before
        there were storage locations."""
        parts = Path(recorded).parts
        return next((parts[i + 1] for i in range(len(parts) - 3, -1, -1)
                     if parts[i] == self.jobs.name and parts[i + 2] == "artifacts"), None)

    def product_file(self, job_id: str, locator: str) -> Path | None:
        """The file a locator names, which may be missing; None if it is no locator of this job or leads
        out of its products."""
        relative = product_relative(job_id, locator)
        if relative is None:
            return None
        products = self.products(job_id).resolve()
        path = (products / relative).resolve()
        return path if path.is_relative_to(products) else None

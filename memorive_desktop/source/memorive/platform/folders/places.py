"""MaterialPlaces: where a profile keeps the files of its document jobs.

Every job has a folder of its own with what it needs to run and to be resumed: checkpoints, receipts, model
calls, logs. Its products, the paper's files as the library shows them, lie below products(job). A product is
named by a locator, core-artifact:<job>:<path below the products>; locators are saved with the job, so a saved
product is found wherever its products are now. Only this module knows the layout (a test checks that):
the worker, the data review, the library, the discovery index and the current-task page ask it.

Titles make long paths: the folders come in the long Windows form where policy.py gives them so.
"""
from __future__ import annotations

from pathlib import Path
from typing import Callable


def product_locator(job_id: str, relative: str) -> str:
    """The name under which a product is saved with its job; relative: its path below the products."""
    return f"core-artifact:{job_id}:{relative}"


def product_relative(job_id: str, locator: str) -> str | None:
    """The path below the products that a locator of this job names; None if it is no locator of this job."""
    prefix = product_locator(job_id, "")
    return locator[len(prefix):] if locator.startswith(prefix) else None


class MaterialPlaces:
    """profile_path gives the folder of a profile area (ProfileFolderManager.path_for)."""

    def __init__(self, profile_path: Callable[[str], Path]):
        self._profile_path = profile_path

    @property
    def jobs(self) -> Path:
        """The folder the job folders are in; records of all jobs (reviews, structures) lie in it too."""
        return self._profile_path("Core_JOBS")

    def job(self, job_id: str) -> Path:
        return self.jobs / job_id

    def products(self, job_id: str) -> Path:
        return self.job(job_id) / "artifacts"

    def product_now(self, job_id: str, recorded: str) -> Path:
        """A product recorded by its absolute path, below the products as they are now.
        COMPATIBILITY (兼容): receipts of the main workflow keep absolute paths; after the data folder moved
        the file is at the same place below the job's products. Whoever uses it compares its hash."""
        parts = Path(recorded).parts
        for i in range(len(parts) - 1, 0, -1):
            if parts[i - 1:i + 1] == (job_id, self.products(job_id).name):
                return self.products(job_id).joinpath(*parts[i + 1:])
        return Path(recorded)

    def product_file(self, job_id: str, locator: str) -> Path | None:
        """The file a locator names, which may be missing; None if it is no locator of this job or leads
        out of its products."""
        relative = product_relative(job_id, locator)
        if relative is None:
            return None
        products = self.products(job_id).resolve()
        path = (products / relative).resolve()
        return path if path.is_relative_to(products) else None

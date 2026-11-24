"""The document jobs of each paper, and the products they delivered."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from memorive.platform.folders import MaterialPlaces

ENDED = frozenset({"SUCCEEDED", "FAILED", "CANCELLED", "BLOCKED_BEFORE_START"})


class PaperJobs:
    def __init__(self, facade: Any, places: MaterialPlaces):
        self.facade = facade
        self.places = places
        self._papers: dict[str, tuple[str, str]] = {}  # job id: the sha256 and the name of its paper, which stay

    def all(self) -> dict[str, dict[str, str]]:
        """sha256 of each paper: its jobs and their control states, the newest job first."""
        papers: dict[str, dict[str, str]] = {}
        jobs = [job for job in self.facade.list_jobs()["jobs"] if job.get("job_type") == "memorive-core"]
        for job in sorted(jobs, key=lambda job: (str(job["created_at"]), job["job_id"]), reverse=True):
            sha256 = self.paper_of(job["job_id"])
            if sha256:
                papers.setdefault(sha256, {})[job["job_id"]] = job["job_control_state"]
        return papers

    def paper_of(self, job_id: str) -> str:
        if job_id not in self._papers:
            job = self.facade.get_job(job_id)
            resolved = job.get("snapshots", {}).get("resolved_task_input", {}).get("content", {})
            sha256 = str(
                (resolved.get("content_sha256") if isinstance(resolved, Mapping) else None)
                or job.get("source_sha256") or "").upper()
            name = resolved.get("display_name") if isinstance(resolved, Mapping) else None
            self._papers[job_id] = (sha256, str(name or ""))
        return self._papers[job_id][0]

    def name_of(self, sha256: str) -> str:
        """The name a paper has in the library; "" if no job of it was read yet."""
        return next((name for paper, name in list(self._papers.values()) if paper == sha256 and name), "")

    def products(self, job_id: str) -> dict[str, tuple[Path, str]]:
        """artifact id: the file and its recorded sha256, of the products of a job."""
        found = {}
        for binding in self.facade.get_job(job_id).get("artifact_bindings") or []:
            file = self.places.product_file(job_id, str(binding.get("locator") or ""))
            if file is not None:
                found[str(binding.get("artifact_id"))] = (file, str(binding.get("sha256") or "").upper())
        return found

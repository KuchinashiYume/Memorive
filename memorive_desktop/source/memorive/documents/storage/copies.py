"""The copies of a paper in the data, while its products are in another storage location.

Importing and processing a paper leave copies in the data: its original in the inbox, the working copy (original,
raw and clean text, chunks, card) and, with page layouts on, the layout before it was published. They equal the
products. When the paper is in another location they are cleared; when a job of it starts again they are fetched
from the products, so that nothing is converted, or paid for, a second time.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Mapping
import uuid

import yaml

from memorive.documents.storage.files import (
    LINK_PREFIX, TEMPORARY, clear, copy_file, files_in, keep_one, remove_file, remove_folder, replace_with_link,
    sha256_of)
from memorive.documents.storage.papers import PaperJobs
from memorive.platform.folders import BUILT_IN, MaterialPlaces, StorageError, StorageOffline
from memorive.platform.windows_paths import windows_io_path

# What the working copy of a paper consists of: the product, and how its file's name begins.
_WORKING_COPY = {"core-source-document": ("[PDF]", "[Original]"), "core-raw-document": ("[RawMD]",),
                 "core-clean-document": ("[CleanMD]",), "core-chunks": ("[Chunks]",), "core-card": ("[Card]",)}
_COMING, _LEAVING = ".fetch-", ".clear-"  # beginnings of the names of working copies that are not whole


class PaperCopies:
    def __init__(self, places: MaterialPlaces, papers: PaperJobs, inbox: Any, working_root: Path):
        """working_root: the folder with the working copies and the registry of paper ids."""
        self.places = places
        self.papers = papers
        self.inbox = inbox
        self.working = Path(working_root) / "文献库"
        self.registry = Path(working_root) / "paper_id_registry.yaml"

    def elsewhere(self, sha256: str) -> bool:
        """Whether a paper's products are in another location than the data."""
        return self.places.storage.register().of_paper(sha256) != BUILT_IN

    def name_of(self, sha256: str) -> str:
        """The name a paper has in the inbox; "" if it is not there."""
        items = self.inbox.store.active_content_items(sha256, exclude_item_id="")
        return next((str(item["source_name"]) for item in items if item.get("source_name")), "")

    def check_reachable(self, sha256: str) -> None:
        """Raise StorageOffline if the products of a paper cannot be read now."""
        location = self.places.storage.register().locations.get(self.places.storage.register().of_paper(sha256))
        if location is not None and not self.places.storage.online(location, now=True):
            raise StorageOffline(location)

    # ── fetching ──

    def fetch(self, sha256: str) -> None:
        """Bring back what a job of the paper needs, if it was cleared."""
        if not self.elsewhere(sha256):
            return
        self.fetch_original(sha256)
        if not self._working_folders(sha256):
            self._fetch_working_copy(sha256)

    def fetch_original(self, sha256: str) -> None:
        originals = [path for path in self._originals(sha256) if not path.is_file()]
        if originals:
            self.check_reachable(sha256)
            delivered = self._delivered(sha256)
            if "core-source-document" not in delivered:
                return  # an original held in Zotero or Obsidian: the worker gets it from there (external.py)
            source, recorded = delivered["core-source-document"]
            for path in originals:
                copy_file(source, path, recorded)

    def _fetch_working_copy(self, sha256: str) -> None:
        self.check_reachable(sha256)
        delivered = self._delivered(sha256)
        # Without the original among the products it is held in Zotero or Obsidian: the working copy has no [PDF].
        needed = _WORKING_COPY.keys() if "core-source-document" in delivered else _WORKING_COPY.keys() - {"core-source-document"}
        if not needed <= delivered.keys():
            return  # a job of an earlier version: the paper is converted again
        folder = self.working / self._folder_name(sha256, delivered["core-raw-document"][0].parent.name)
        temporary = self.working / f"{_COMING}{uuid.uuid4().hex[:8]}"
        temporary.mkdir(parents=True)
        kept = next((path for path in self._originals(sha256) if path.is_file()), None)
        try:
            for artifact_id in needed:
                source, recorded = delivered[artifact_id]
                if artifact_id == "core-source-document" and kept is not None:
                    keep_one(kept, temporary / source.name)  # the inbox's original, fetched just before
                else:
                    copy_file(source, temporary / source.name, recorded)
            temporary.rename(folder)
        except BaseException:
            remove_folder(temporary)
            raise

    def _folder_name(self, sha256: str, otherwise: str) -> str:
        """The name the registry of paper ids has for the paper's working copy: it refuses another one."""
        begins = f"[{self._paper_id(sha256)}]"
        try:
            bound = (yaml.safe_load(self.registry.read_text(encoding="utf-8")) or {}).get(self._paper_id(sha256))
            name = Path(str(bound["folder"])).name
        except (OSError, yaml.YAMLError, KeyError, TypeError):
            name = otherwise
        return name if name.startswith(begins) else begins

    # ── clearing ──

    def clear(self, sha256: str, jobs: Mapping[str, str]) -> None:
        """Remove the copies of a paper at rest whose products are in another location. Only what equals a product.
        jobs: those of the paper, as PaperJobs gives them."""
        if not self.elsewhere(sha256) or any(self.places.offline(job) for job in jobs):
            return
        delivered = self._delivered(sha256, jobs)
        if not delivered.keys() & _WORKING_COPY.keys():
            return
        equal = {artifact_id: sha256_of(file) for artifact_id, (file, _recorded) in delivered.items()
                 if artifact_id in _WORKING_COPY and file.is_file()}
        for folder in self._working_folders(sha256):
            self._clear_working_copy(folder, equal)
        for path in self._originals(sha256):
            if path.is_file() and sha256_of(path) == equal.get("core-source-document"):
                remove_file(path)
        for job in jobs:
            candidate = self.places.job(job) / "structure-candidate"
            if candidate.is_dir():
                products = self.places.products(job)
                published = [layout.parent for layout in products.glob("*/structure/bundle.json")] if products.is_dir() else []
                clear(candidate, published, whole=True)

    @staticmethod
    def _clear_working_copy(folder: Path, equal: dict[str, str]) -> None:
        """All of it, if every file is one of the paper's, and the text that the vectors and the analysis rest on is
        the products'; the card may be the one of an earlier job."""
        files = {}
        for file in files_in(folder).values():
            artifact_id = next((key for key, starts in _WORKING_COPY.items() if file.name.startswith(starts)), None)
            if artifact_id is None or artifact_id in files:
                return
            files[artifact_id] = file
        if all(sha256_of(file) == equal.get(key) for key, file in files.items() if key != "core-card"):
            leaving = folder.with_name(f"{_LEAVING}{uuid.uuid4().hex[:8]}")
            try:
                folder.rename(leaving)  # all of it or nothing: a part of a working copy would be converted again
            except OSError:  # a file is open
                return
            remove_folder(leaving)

    def remove_remains(self) -> None:
        """What an interrupted fetch, clearing or merging of originals left."""
        for file in self.inbox.path_of("bound").rglob("*" + TEMPORARY):
            remove_file(file)
        if self.working.is_dir():
            for folder in self.working.iterdir():
                if folder.name.startswith((_COMING, _LEAVING)):
                    remove_folder(folder)
                elif folder.is_dir():
                    _remove_links_not_in_place(folder)

    # ── one original ──

    def merge_originals(self, sha256: str) -> dict[str, int]:
        """Make the copies of a paper's original that are on one drive names of one file (files.replace_with_link):
        the inbox's, the working copy's and those in the products of its jobs, in the data and in reachable storage
        locations. Only a file whose sha256 is the paper's. Returns the names linked, the bytes freed, and the names
        that stay copies (open in another program, or on a file system without links)."""
        merged = {"linked": 0, "bytes": 0, "left": 0}
        names: list[Path] = [path for path in self._originals(sha256) if path.is_file()]
        for folder in self._working_folders(sha256):
            _remove_links_not_in_place(folder)
            names += [file for file in folder.iterdir() if file.is_file() and file.name.startswith(_WORKING_COPY["core-source-document"])]
        for job in self.papers.all().get(sha256, {}):
            if self.places.offline(job) is None:
                file, _recorded = self.papers.products(job).get("core-source-document", (None, ""))
                if file is not None and file.is_file():
                    _remove_links_not_in_place(file.parent)
                    names.append(file)
        kept_on: dict[int, Path] = {}  # by drive: the name the others become names of; the inbox's first
        for name in dict.fromkeys(names):
            try:
                drive = os.stat(name).st_dev
                kept = kept_on.get(drive)
                if kept is None:
                    if sha256_of(name) == sha256.upper():
                        kept_on[drive] = name
                    continue
                if not os.path.samefile(kept, name):
                    merged["bytes"] += replace_with_link(kept, name)
                    merged["linked"] += 1
            except (OSError, StorageError):  # open elsewhere, no links there, or not the paper's original
                merged["left"] += 1
        return merged

    # ── where they are ──

    @staticmethod
    def _paper_id(sha256: str) -> str:
        return f"DOC_{sha256[:16]}"

    def _working_folders(self, sha256: str) -> list[Path]:
        if not self.working.is_dir():
            return []
        return [folder for folder in self.working.iterdir()
                if folder.is_dir() and folder.name.startswith(f"[{self._paper_id(sha256)}]")]  # as the executor finds it

    def _originals(self, sha256: str) -> list[Path]:
        """Where the inbox keeps the original; there is one file however many items have it."""
        return sorted({windows_io_path(self.inbox.path_of(item["bound_locator"]))
                       for item in self.inbox.store.active_content_items(sha256, exclude_item_id="")
                       if item.get("bound_locator")})

    def _delivered(self, sha256: str, jobs: Mapping[str, str] | None = None) -> dict[str, tuple[Path, str]]:
        """The products of the newest job of the paper that succeeded, those of a working copy above all."""
        delivered = {}
        for job, state in (self.papers.all().get(sha256, {}) if jobs is None else jobs).items():
            if state == "SUCCEEDED":
                products = self.papers.products(job)
                if _WORKING_COPY.keys() <= products.keys():
                    return products
                delivered = delivered or products
        return delivered


def _remove_links_not_in_place(folder: Path) -> None:
    """Links that keep_one or replace_with_link made and could not put in place."""
    for file in folder.glob(LINK_PREFIX + "*" + TEMPORARY):
        remove_file(file)

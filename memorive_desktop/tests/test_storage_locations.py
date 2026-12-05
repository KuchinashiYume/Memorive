"""Storage locations: folders on other drives that hold the products of papers, as a game platform has library folders.

The register says which location a job's products are in; without it they are in the data, as before. A location that
cannot be reached is offline: its papers keep their rows, and nothing is looked for or written in the data instead.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.documents.library import LibraryProductController, LibraryProductError
from memorive.documents.library.core_products import CoreProducts
from memorive.documents.storage.service import STORAGE_METHODS, StorageService
from memorive.platform.folders import BUILT_IN, MaterialPlaces, ProfileFolderManager, StorageLocations
from memorive.platform.folders.storage import FOLDER, MARKER, identity
from memorive.platform.windows_paths import plain_path
from tests.modules.document_processing.made_pdf import text_pdf

JOB = "job-1"
PAPER = b"%PDF synthetic"


def sha(data):
    return hashlib.sha256(data).hexdigest().upper()


@pytest.fixture
def storage(tmp_path):
    return StorageLocations(lambda: tmp_path / "data" / "core_jobs" / "storage.sqlite3")


@pytest.fixture
def drive(tmp_path):
    folder = tmp_path / "drive"
    folder.mkdir()
    return folder


def put(storage, job_id, location, sha256=sha(PAPER), size=10):
    """Say that a job's products are in a location."""
    with storage.writing() as db:
        db.execute("INSERT OR REPLACE INTO products VALUES(?, ?, ?, ?)", (job_id, sha256, location.id, size))


# ── adding and changing ──

def test_there_is_no_register_until_a_location_is_added(storage, tmp_path, drive):
    assert storage.register().locations == {} and storage.register().default == BUILT_IN
    assert storage.of_job(JOB) is None
    assert not (tmp_path / "data").exists()
    storage.add(drive)
    assert list(storage.register().locations) == [identity(drive)]


def test_an_empty_folder_is_taken_and_one_with_files_gets_a_folder_of_its_own(storage, tmp_path, drive):
    assert storage.add(drive).path == drive
    other = tmp_path / "other drive"
    other.mkdir()
    (other / "my file.txt").write_text("mine")
    location = storage.add(other)
    assert location.path == other / FOLDER and identity(other / FOLDER) == location.id
    assert storage.add(other) == location  # the same folder again is the same location


def test_a_folder_that_is_a_location_already_is_taken_as_that_one(storage, tmp_path, drive):
    """The drive of a computer whose register is gone, or of another copy of the program."""
    first = storage.add(drive)
    other = StorageLocations(lambda: tmp_path / "another" / "storage.sqlite3")
    assert other.add(drive).id == first.id


@pytest.mark.parametrize("name, error", [
    ("gone", "STORAGE_FOLDER_NOT_FOUND"), ("data", "STORAGE_FOLDER_IN_USE"), ("drive/inside", "STORAGE_FOLDER_IN_USE")])
def test_a_folder_that_cannot_be_a_location(storage, tmp_path, drive, name, error):
    (tmp_path / "data" / "profile").mkdir(parents=True)
    storage.add(drive)
    (drive / "inside").mkdir()
    with pytest.raises(ValueError, match=error):
        storage.add(tmp_path / name, keep_out=[tmp_path / "data"])
    assert len(storage.register().locations) == 1


def test_a_relative_folder_is_refused(storage, monkeypatch, tmp_path, drive):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ValueError, match="STORAGE_FOLDER_NOT_FOUND"):
        storage.add("drive")


def test_a_location_can_be_renamed_made_the_default_and_found_at_another_path(storage, tmp_path, drive):
    location = storage.add(drive)
    assert storage.rename(location.id, " Archive ").name == "Archive"
    storage.set_default(location.id)
    assert storage.register().default == location.id
    moved = drive.rename(tmp_path / "other letter")
    assert not storage.online(location, now=True)
    with pytest.raises(ValueError, match="STORAGE_OTHER_LOCATION"):
        storage.point_to(location.id, tmp_path)
    assert storage.point_to(location.id, moved).path == moved
    assert storage.online(storage.register().locations[location.id], now=True)


def test_another_folder_at_the_same_path_is_not_the_location(storage, drive):
    """Another drive got the letter."""
    location = storage.add(drive)
    (drive / MARKER).write_text(json.dumps({"id": "loc-of-another"}))
    assert not storage.online(location, now=True)
    (drive / MARKER).write_text("{broken")
    assert not storage.online(location, now=True)


def test_a_copy_of_a_location_is_not_taken_for_it(storage, tmp_path, drive):
    location = storage.add(drive)
    shutil.copytree(drive, tmp_path / "backup")
    for call in (lambda: storage.add(tmp_path / "backup"), lambda: storage.point_to(location.id, tmp_path / "backup")):
        with pytest.raises(ValueError, match="STORAGE_FOLDER_IS_A_COPY"):
            call()
    assert storage.register().locations[location.id].path == drive
    shutil.rmtree(drive)  # the drive is gone: the copy takes its place
    assert storage.add(tmp_path / "backup").path == tmp_path / "backup"


def test_a_location_whose_mark_was_deleted_is_found_by_its_papers(storage, tmp_path, drive):
    location = storage.add(drive)
    put(storage, JOB, location)
    (drive / JOB).mkdir()
    (drive / MARKER).unlink()
    assert not storage.online(location, now=True)
    with pytest.raises(ValueError, match="STORAGE_OTHER_LOCATION"):
        storage.point_to(location.id, tmp_path)
    storage.point_to(location.id, drive)
    assert identity(drive) == location.id and storage.online(location, now=True)
    shutil.copytree(drive, tmp_path / "copy")
    (tmp_path / "copy" / MARKER).unlink()
    with pytest.raises(ValueError, match="STORAGE_FOLDER_IS_A_COPY"):
        storage.point_to(location.id, tmp_path / "copy")
    assert identity(tmp_path / "copy") is None  # a refused folder gets no mark


def test_a_location_taken_off_the_list_keeps_its_papers_and_comes_back(storage, drive):
    location = storage.add(drive)
    put(storage, JOB, location)
    storage.set_default(location.id)
    storage.remove(location.id)
    register = storage.register()
    assert register.locations[location.id].removed and register.default == BUILT_IN
    assert storage.of_job(JOB).id == location.id and not storage.online(storage.of_job(JOB), now=True)
    assert (drive / MARKER).exists()
    again = storage.add(drive)
    assert again.id == location.id and storage.online(again, now=True)


def test_a_location_without_papers_leaves_the_register(storage, drive):
    location = storage.add(drive)
    storage.remove(location.id)
    assert storage.register().locations == {}
    with pytest.raises(ValueError, match="STORAGE_LOCATION_UNKNOWN"):
        storage.rename(location.id, "x")


def test_the_inbox_offers_the_location_that_was_chosen_there(storage, tmp_path, drive):
    assert storage.register().import_to is None
    location = storage.add(drive)
    for chosen in (location.id, BUILT_IN, location.id):
        storage.set_import_to(chosen)
        assert storage.register().import_to == chosen and storage.register().default == BUILT_IN
        assert StorageLocations(lambda: tmp_path / "data" / "core_jobs" / "storage.sqlite3").register().import_to == chosen
    storage.set_default(location.id)  # the inbox follows it until a location is chosen there again
    assert (storage.register().import_to, storage.register().default) == (None, location.id)
    storage.set_import_to(BUILT_IN)
    storage.remove(location.id)
    assert storage.register().import_to == BUILT_IN


@pytest.mark.parametrize("has_papers", [True, False])
def test_a_location_taken_off_the_list_is_not_offered_in_the_inbox(storage, drive, has_papers):
    location = storage.add(drive)
    if has_papers:
        put(storage, JOB, location)
    storage.set_import_to(location.id)
    storage.remove(location.id)
    assert storage.register().import_to is None
    for unknown in (location.id, "loc-of-another"):
        with pytest.raises(ValueError, match="STORAGE_LOCATION_UNKNOWN"):
            storage.set_import_to(unknown)
    assert storage.add(drive).id == location.id and storage.register().import_to is None


def test_another_process_sees_what_was_written(storage, tmp_path, drive):
    reader = StorageLocations(lambda: tmp_path / "data" / "core_jobs" / "storage.sqlite3")
    assert reader.register().locations == {}
    location = storage.add(drive)
    assert reader.register().locations[location.id] == location
    put(storage, JOB, location)
    assert reader.of_job(JOB) == location


# ── places ──

@pytest.fixture
def profile(tmp_path):
    return ProfileFolderManager(tmp_path / "state" / "profile")


def test_products_are_where_the_register_says(profile, drive):
    places = MaterialPlaces(profile.path_for)
    assert places.products(JOB).parts[-3:] == ("core_jobs", JOB, "artifacts") and places.offline(JOB) is None
    put(places.storage, JOB, places.storage.add(drive))
    (drive / JOB / "paper").mkdir(parents=True)
    assert places.products(JOB).samefile(drive / JOB)
    (drive / JOB / "paper" / "card.md").write_bytes(b"card")
    assert places.product_file(JOB, f"core-artifact:{JOB}:paper/card.md").read_bytes() == b"card"
    assert places.product_file(JOB, f"core-artifact:{JOB}:../card.md") is None
    assert places.job(JOB).parts[-2:] == ("core_jobs", JOB)  # checkpoints and the like stay in the data


def test_a_recorded_path_is_found_where_the_products_are_now(profile, tmp_path, drive):
    places = MaterialPlaces(profile.path_for)
    recorded = [tmp_path / "before" / "core_jobs" / JOB / "artifacts" / "paper" / "card.md",
                tmp_path / "another drive" / JOB / "paper" / "card.md"]
    stage = tmp_path / "before" / "core_jobs" / JOB / "core_stages" / "card.md"
    assert [places.product_now(JOB, path) for path in recorded] == [places.products(JOB) / "paper" / "card.md"] * 2
    assert places.product_now(JOB, stage) == stage
    put(places.storage, JOB, places.storage.add(drive))
    assert [places.product_now(JOB, path).relative_to(places.products(JOB)).as_posix() for path in recorded] == ["paper/card.md"] * 2
    assert (places.job_of(str(recorded[0])), places.job_of(str(recorded[1])), places.job_of(str(stage))) == (JOB, None, None)


def test_the_places_of_a_research_workspace(profile):
    workspace = profile.path_for("WORKSPACE") / "research_workspace"
    assert MaterialPlaces.of_workspace(workspace).jobs == MaterialPlaces(profile.path_for).jobs
    assert MaterialPlaces.of_workspace(profile.profile_root / "elsewhere" / "workspace") is None


# ── the library ──

class Desk:
    """A profile with one finished job whose products are in a location."""

    def __init__(self, profile, drive):
        self.places = MaterialPlaces(profile.path_for)
        self.location = self.places.storage.add(drive)
        self.drive = drive
        self.folder = drive / JOB / "[DOC_1] Paper"
        self.folder.mkdir(parents=True)
        self.bindings = []
        for artifact_id, name, data in (("core-source-document", "[PDF] Paper.pdf", PAPER),
                                        ("core-card", "[Card] Paper.md", b"# Card"),
                                        ("core-folder-manifest", "[FolderManifest] Paper.json", b"{}")):
            (self.folder / name).write_bytes(data)
            self.bindings.append({"artifact_id": artifact_id, "locator": f"core-artifact:{JOB}:[DOC_1] Paper/{name}",
                                  "sha256": sha(data)})
        put(self.places.storage, JOB, self.location)
        profile.path_for("INBOX").mkdir(parents=True)
        self.profile = profile

    def call(self, method, params):
        job = {"job_id": JOB, "job_type": "memorive-core", "control_state": "SUCCEEDED", "observed_version": 3,
               "source_sha256": sha(PAPER), "display_name": "Paper", "artifact_bindings": self.bindings}
        return {"jobs": [job]} if method == "list_jobs" else job

    def products(self, root):
        return CoreProducts(service=self, profile_path=self.profile.path_for, state_dir=root / "state",
                            write_json_file=lambda path, value: None, is_reparse_point=lambda path: False)

    def unplug(self):
        self.away = self.drive.rename(self.drive.with_name("unplugged"))

    def plug_in(self):
        self.away.rename(self.drive)


@pytest.fixture
def desk(profile, drive):
    return Desk(profile, drive)


def rows(products):
    products.places.storage._online.clear()  # what it knew of the drive is older than two seconds
    return {row["source_artifact_id"]: row for row in products.rows()}


def test_a_paper_in_a_location_is_listed_with_it(desk, tmp_path):
    card = rows(desk.products(tmp_path))["core-card"]
    assert Path(card["private_path"]).samefile(desk.folder / "[Card] Paper.md") and card["size_bytes"] == 6
    assert card["storage"] == {"id": desk.location.id, "name": "", "path": str(desk.drive), "online": True}


def test_a_paper_whose_drive_is_away_keeps_its_rows(desk, tmp_path):
    products = desk.products(tmp_path)
    before = rows(products)
    desk.unplug()
    for listing in (products, desk.products(tmp_path)):  # the same start, and the next one
        away = rows(listing)
        assert set(away) == set(before)
        for artifact_id, row in away.items():
            assert row["artifact_id"] == before[artifact_id]["artifact_id"]
            assert (row["content_sha256"], row["source_content_sha256"], row["kind"], row["source_file_name"]) == tuple(
                before[artifact_id][key] for key in ("content_sha256", "source_content_sha256", "kind", "source_file_name"))
            assert row["storage"]["online"] is False
    desk.plug_in()
    assert rows(products) == before


def test_a_file_of_a_paper_whose_drive_is_away_is_not_opened(desk, tmp_path):
    from memorive.desktop.service.control_store import ControlStore
    contracts = Path(__file__).resolve().parents[1] / "contracts" / "integration"
    products = desk.products(tmp_path)
    library = LibraryProductController(SimpleNamespace(call=lambda *_: {}), ControlStore(tmp_path / "control"), contracts,
                                       tmp_path / "fixtures", tmp_path / "library", include_synthetic_projection=False,
                                       core_artifact_provider=products.rows)
    card_id = rows(products)["core-card"]["artifact_id"]
    assert library.read_core_artifact(card_id)[1] == b"# Card"
    desk.unplug()
    products.places.storage._online.clear()
    with pytest.raises(LibraryProductError, match="STORAGE_LOCATION_OFFLINE"):
        library.read_core_artifact(card_id)
    document = library.get_artifact(card_id)
    assert document["file_state"] == "存储位置没有接上" and document["storage"]["online"] is False
    desk.plug_in()
    products.places.storage._online.clear()
    assert library.read_core_artifact(card_id)[1] == b"# Card"


def test_the_library_can_be_listed_by_location(desk, tmp_path):
    """The page shows a part of the list: the whole of it is filtered and counted."""
    from memorive.desktop.service.control_store import ControlStore
    in_data = "job_" + "d" * 24
    folder = desk.places.products_in_data(in_data) / "[DOC_2] Other"
    folder.mkdir(parents=True)
    bindings = []
    for artifact_id, name, data in (("core-source-document", "[PDF] Other.pdf", b"%PDF other"),
                                    ("core-card", "[Card] Other.md", b"# Other"),
                                    ("core-folder-manifest", "[FolderManifest] Other.json", b"{}")):
        (folder / name).write_bytes(data)
        bindings.append({"artifact_id": artifact_id, "locator": f"core-artifact:{in_data}:[DOC_2] Other/{name}", "sha256": sha(data)})
    first = desk.call("get_job", {})
    jobs = {JOB: first, in_data: dict(first, job_id=in_data, source_sha256=sha(b"%PDF other"), display_name="Other",
                                      artifact_bindings=bindings)}
    desk.call = lambda method, params: {"jobs": list(jobs.values())} if method == "list_jobs" else jobs[params["job_id"]]
    contracts = Path(__file__).resolve().parents[1] / "contracts" / "integration"
    products = desk.products(tmp_path)
    library = LibraryProductController(SimpleNamespace(call=lambda *_: {}), ControlStore(tmp_path / "control"), contracts,
                                       tmp_path / "fixtures", tmp_path / "library", include_synthetic_projection=False,
                                       core_artifact_provider=products.rows)

    def listed(**params):
        shown = library.call("library.list_artifacts", {"view": "literature", "sort": "name_asc", "page_size": 1, **params})
        return shown["total_count"], [row["display_name"] for row in shown["rows"]]

    assert listed() == listed(storage_filter="all") == (2, ["Other"])
    assert listed(storage_filter=desk.location.id) == (1, ["Paper"])
    assert listed(storage_filter=BUILT_IN) == (1, ["Other"])
    assert listed(storage_filter="loc-of-another") == (0, [])
    assert listed() == (2, ["Other"])  # it is not kept
    desk.unplug()
    products.places.storage._online.clear()
    assert listed(storage_filter=desk.location.id) == (1, ["Paper"])


def test_a_review_holds_while_the_drive_is_away(desk, tmp_path):
    """It is the user's word on the files; they are compared when they can be read."""
    from memorive.desktop.service.control_store import ControlStore
    contracts = Path(__file__).resolve().parents[1] / "contracts" / "integration"
    products = desk.products(tmp_path)
    library = LibraryProductController(SimpleNamespace(call=lambda *_: {}), ControlStore(tmp_path / "control"), contracts,
                                       tmp_path / "fixtures", tmp_path / "library", include_synthetic_projection=False,
                                       core_artifact_provider=products.rows)
    card_id = rows(products)["core-card"]["artifact_id"]
    library.refresh_core_products()
    library.paper_review.open(card_id)
    desk.unplug()
    rows(products)
    assert library.get_artifact(card_id)["review_files_valid"] is True
    desk.plug_in()
    (desk.folder / "[Card] Paper.md").write_bytes(b"# Other")
    rows(products)
    assert library.get_artifact(card_id)["review_files_valid"] is False


# ── other readers ──

@pytest.mark.parametrize("named", [True, False], ids=["binding of this version", "binding of an earlier version"])
def test_an_excerpt_is_cited_while_the_drive_of_its_page_layout_is_away(profile, drive, named):
    """The workspace cites its own copy; only where on the page the text stands is in the paper's products."""
    from memorive.documents.processing.document_structure.bundle import build_bundle
    from memorive.research.workspace.service import ResearchWorkspace
    places = MaterialPlaces(profile.path_for)
    folder = places.products(JOB) / "[DOC_1] Paper"
    folder.mkdir(parents=True)
    pdf, rawmd = folder / "[PDF] Paper.pdf", folder / "[RawMD] Paper.md"
    text = "Samples were incubated at 37 C for 20 minutes."
    text_pdf(pdf, text)
    rawmd.write_text(text + "\n\nThe medium was the same.\n", encoding="utf-8")
    build_bundle(pdf, rawmd, folder / "structure", {"mode": "native"})
    workspace = ResearchWorkspace(profile.path_for("WORKSPACE") / "research_workspace", catalog=lambda: [])
    try:
        workspace.index.add_library_file(
            "default", path=rawmd, root=places.products(JOB), external_id="paper",
            expected_hash=hashlib.sha256(rawmd.read_bytes()).hexdigest(), title="Paper", material_layer="original",
            source_content_hash=hashlib.sha256(pdf.read_bytes()).hexdigest(), structure_bundle=folder / "structure",
            **({"job_id": JOB} if named else {}))
        with workspace.store.tx() as db:
            [(excerpt,)] = [tuple(row) for row in db.execute("SELECT id FROM chunks")]
        before = workspace.index.read(excerpt, "default")
        assert before["structure_refs"]
        put(places.storage, JOB, places.storage.add(drive))  # the paper is moved
        (drive / JOB).mkdir()
        folder.rename(drive / JOB / folder.name)
        assert workspace.index.read(excerpt, "default") == before
        away = drive.rename(drive.with_name("unplugged"))
        workspace.index.files.places.storage._online.clear()
        cited = workspace.index.read(excerpt, "default")
        assert cited == {key: value for key, value in before.items() if key != "structure_refs"}
        away.rename(drive)
        workspace.index.files.places.storage._online.clear()
        assert workspace.index.read(excerpt, "default") == before
    finally:
        workspace.close()


def test_a_connected_device_keeps_the_results_of_a_finished_job(tmp_path):
    """They were asked for every second; now a finished job's products are read once."""
    from threading import Event
    from memorive.research.workspace import desktop_connections
    from memorive.research.workspace.connections import Connections
    from memorive.research.workspace.store import Store
    asked = []

    def files(job_id, _kinds, optional=()):
        asked.append(job_id)
        card = tmp_path / "card.md"
        card.write_text("# Card")
        return [("card", {"row": {"display_name": "Card"}, "artifact_kind": "CORE_CARD"}, card, b"# Card")]

    stopped = Event()
    stopped.set()
    workspace = SimpleNamespace(store=Store(tmp_path / "workspace"), conversations=None, connector_stop=stopped)
    workspace.connections = Connections(workspace)
    desktop_connections.bind(
        workspace, library=SimpleNamespace(core_job_files=files), stage_inbox_paths=None,
        service=SimpleNamespace(call=lambda *_: {"control_state": "SUCCEEDED"}),
        desktop_call=lambda *_: {"item_id": "item", "job_id": JOB, "state": "DONE"})
    workspace.connector_thread.join(5)
    workspace.store.put("connector_document", "doc", "default", {"project": "default", "processing": {"item_id": "item"}})
    for _second in range(3):
        document = workspace.store.get("connector_document", "doc")
        workspace.connections.observed(document, workspace.connections.processing_status(document))
    document = workspace.store.get("connector_document", "doc")
    assert asked == [JOB] and [item["markdown"] for item in workspace.connections.results_of(document)] == ["# Card"]


def test_a_connected_device_keeps_the_results_it_had_while_the_paper_is_offline(desk, tmp_path):
    """Results kept by an earlier version have no places for their card, so they are read again; while the paper's
    location is offline they are given as they were kept, and once it is back they are read."""
    from threading import Event
    from memorive.desktop.service.control_store import ControlStore
    from memorive.research.workspace import desktop_connections
    from memorive.research.workspace.connections import Connections
    from memorive.research.workspace.store import Store
    contracts = Path(__file__).resolve().parents[1] / "contracts" / "integration"
    products = desk.products(tmp_path)
    library = LibraryProductController(SimpleNamespace(call=lambda *_: {}), ControlStore(tmp_path / "control"), contracts,
                                       tmp_path / "fixtures", tmp_path / "library", include_synthetic_projection=False,
                                       core_artifact_provider=products.rows)
    stopped = Event()
    stopped.set()
    workspace = SimpleNamespace(store=Store(tmp_path / "workspace"), conversations=None, connector_stop=stopped)
    workspace.connections = Connections(workspace)
    desktop_connections.bind(
        workspace, library=library, stage_inbox_paths=None,
        service=SimpleNamespace(call=lambda *_: {"control_state": "SUCCEEDED"}),
        desktop_call=lambda *_: {"item_id": "item", "job_id": JOB, "state": "DONE"})
    workspace.connector_thread.join(5)
    kept = [{"id": "card", "title": "Card", "kind": "CORE_CARD", "markdown": "# Card"}]
    workspace.store.put("connector_document", "doc", "default", {"project": "default", "processing": {
        "item_id": "item", "job_id": JOB, "state": "DONE", "control_state": "SUCCEEDED"}})
    workspace.store.put("connector_result", "doc", "default", {"items": kept})
    document = workspace.store.get("connector_document", "doc")
    desk.unplug()
    products.places.storage._online.clear()
    assert workspace.connections.processing_status(document)["results"] == kept
    desk.plug_in()
    products.places.storage._online.clear()
    [card] = workspace.connections.processing_status(document)["results"]
    assert (card["markdown"], card["places"]) == ("# Card", {})


def test_the_discovery_index_leaves_a_paper_whose_drive_is_away_for_later(desk, tmp_path):
    from memorive.research.discovery import indexing
    from memorive.research.discovery.work_index import WorkIndex
    card = json.dumps({"title": "Growth of K12", "doi": "10.1234/k12"}).encode("utf-8")
    (desk.folder / "card.json").write_bytes(card)
    desk.bindings.append({"artifact_id": "core-card-record", "locator": f"core-artifact:{JOB}:[DOC_1] Paper/card.json",
                          "sha256": sha(card)})
    runtime = SimpleNamespace(root=tmp_path / "research", work_index=WorkIndex(tmp_path / "index"),
                              host=SimpleNamespace(profile_path=desk.profile.path_for, service=desk))

    def aliases():
        indexing.backfill(runtime)
        with closing(runtime.work_index.connect()) as db:
            return {row[0] for row in db.execute("SELECT alias FROM aliases")}

    desk.unplug()
    assert "doi:10.1234/k12" not in aliases()
    desk.plug_in()
    assert "doi:10.1234/k12" in aliases()


def test_a_paper_whose_drive_is_away_does_not_stop_a_search_for_opportunities():
    from memorive.research.opportunities import facts, groups
    row = {"display_name": "Paper", "updated_at": "2026-11-24T00:00:00Z", "storage": {"online": False}}
    card = {"job_id": JOB, "artifact_kind": "CORE_CARD", "content_sha256": sha(b"card"), "row": row}

    def resolve(_artifact_id):
        raise AssertionError("read")

    assert facts.papers({"card": card}, resolve) == []
    assert groups.library_papers({"card": card}, resolve)[JOB]["card_status"] == "offline"


# ── what the window asks ──

def test_the_window_sees_the_locations_and_changes_them(desk, tmp_path, drive):
    service = StorageService(desk.places, desk.profile.profile_root, SimpleNamespace(states={}, look=lambda *papers: None, merging=None))
    built_in, location = service.call("storage.list", {})["locations"]
    assert built_in["built_in"] and built_in["default"] and built_in["free_bytes"] > 0
    assert (location["id"], location["papers"], location["bytes"], location["online"]) == (desk.location.id, 1, 10, True)
    assert service.call("storage.list", {})["import_to"] is None
    chosen = service.call("storage.set_import_to", {"location_id": desk.location.id})
    assert (chosen["location_id"], chosen["import_to"]) == (desk.location.id, desk.location.id)
    assert service.call("storage.rename", {"location_id": desk.location.id, "name": "Archive"})["import_to"] == desk.location.id
    assert service.call("storage.set_default", {"location_id": desk.location.id})["locations"][1]["default"]
    assert service.call("storage.list", {})["import_to"] is None
    desk.unplug()
    away = service.call("storage.list", {})["locations"][1]
    assert (away["online"], away["free_bytes"], away["papers"]) == (False, None, 1)
    other = tmp_path / "third drive"
    other.mkdir()
    added = service.call("storage.add", {"path": str(other)})
    assert added["location_id"] == identity(other) and len(added["locations"]) == 3
    assert len(service.call("storage.remove", {"location_id": added["location_id"]})["locations"]) == 2
    with pytest.raises(ValueError, match="STORAGE_PARAMS_INVALID"):
        service.call("storage.add", {})
    with pytest.raises(ValueError, match="STORAGE_METHOD_NOT_ALLOWLISTED"):
        service.call("storage.call", {})
    with pytest.raises(ValueError, match="STORAGE_FOLDER_IN_USE"):
        service.call("storage.add", {"path": str(desk.profile.path_for("INBOX"))})


def test_the_window_learns_why_something_cannot_be_done(desk):
    """Other errors of a value lose their text on the way to the window."""
    from memorive.desktop.service.service import _safe_error
    service = StorageService(desk.places, desk.profile.profile_root, SimpleNamespace(states={}, look=lambda *papers: None, merging=None))
    with pytest.raises(ValueError) as caught:
        service.call("storage.add", {"path": str(desk.profile.path_for("INBOX"))})
    assert _safe_error(caught.value) == ("STORAGE_FOLDER_IN_USE", "validation", False, "STORAGE_FOLDER_IN_USE")


def test_the_window_opens_the_folder_of_a_location(desk, monkeypatch):
    from memorive.desktop.api.settings_page import SettingsPageMixin
    opened = []
    monkeypatch.setattr(os, "startfile", lambda path, how: opened.append(path), raising=False)
    service = StorageService(desk.places, desk.profile.profile_root, SimpleNamespace(states={}, look=lambda *papers: None, merging=None))
    window, quiet = SettingsPageMixin(), SettingsPageMixin()
    window._service, window._system_effects_enabled = service, True
    assert window.open_storage_location(desk.location.id)["status"] == "OPENED"
    assert opened == [str(desk.location.path)]
    # A test window (system effects off) answers the same and opens nothing.
    quiet._service, quiet._system_effects_enabled = service, False
    assert quiet.open_storage_location(desk.location.id)["status"] == "OPENED"
    assert opened == [str(desk.location.path)]
    with pytest.raises(ValueError, match="STORAGE_LOCATION_UNKNOWN"):
        window.open_storage_location("loc-of-another")
    desk.unplug()
    with pytest.raises(ValueError, match="STORAGE_LOCATION_OFFLINE"):
        SettingsPageMixin.open_storage_location(window, desk.location.id)
    assert len(opened) == 1


def test_the_uninstall_page_names_the_locations(storage, tmp_path):
    """It is native (installer/windows/storage_places.cs) and reads the register itself: what it asks is asked here."""
    native = (Path(__file__).resolve().parents[1] / "installer/windows/storage_places.cs").read_text(encoding="utf-8")
    folders = [tmp_path / name for name in ("with papers", "without", "on the list")]
    for folder in folders:
        folder.mkdir()
    papers, without, listed = [storage.add(folder) for folder in folders]
    put(storage, JOB, papers)
    for location in (papers, without):
        storage.remove(location.id)
    with closing(sqlite3.connect(tmp_path / "data" / "core_jobs" / "storage.sqlite3")) as db:
        rows = db.execute(re.search(r'"(SELECT [^"]+)"', native)[1]).fetchall()
    assert rows == [(papers.id, "", str(papers.path)), (listed.id, "", str(listed.path))]
    assert f'"{MARKER}"' in native
    state = tmp_path.resolve()
    register = plain_path(MaterialPlaces(ProfileFolderManager(state / "profile").path_for).jobs) / "storage.sqlite3"
    assert str(register.relative_to(state)) in native


def test_the_window_may_call_every_storage_method():
    from memorive.desktop.api.common import STORAGE_METHODS as allowed
    assert allowed == set(STORAGE_METHODS)

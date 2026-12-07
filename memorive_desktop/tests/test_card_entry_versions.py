"""Registering card versions (documents/library/card_versions.py): a card made again keeps an entry's id only in
the same place of the paper, a card delivered twice or a registration cut off leaves only the versions there should
be, two cards of one paper keep the parents their jobs started from, and a reference to an older version keeps
reading. Then where versions are registered: the document worker when a job succeeds (documents/workflow/worker.py)
and the library for older cards and for those whose registration failed (product_controller.py). The sample paper
and cards are those of tests/samples/card_entries; what the matching should find is in its expected.json, written
by hand.
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import pytest

from memorive.desktop.service.control_store import ControlStore
from memorive.documents.library import LibraryProductController
from memorive.documents.library import card_versions as card_versions_module
from memorive.documents.library.card_versions import (
    PARENT_FILE, CardVersionDamaged, CardVersions, card_version_id, kept_parent)
from memorive.documents.library.product_controller import LibraryProductError
from memorive.documents.workflow.contracts import CoreArtifact, CoreExecutionResult
from tests.card_entries_samples import EXPECTED, SAMPLES, SOURCE_SHA256 as SOURCE, chunk_rows
from tests.test_originals_held_elsewhere_processing import PDF, Desk

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts" / "integration"
CHUNKS = chunk_rows()
CHUNKS_BYTES = (SAMPLES / "chunks.jsonl").read_bytes()
REMADE = EXPECTED["remade"]


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def ref(name: str, job: str, source: str = SOURCE) -> tuple[dict, bytes]:
    data = (SAMPLES / name).read_bytes()
    return {"source_sha256": source, "job_id": job, "artifact_id": "core-card", "sha256": sha(data)}, data


def register(versions: CardVersions, name: str, job: str, *, parent=None, source: str = SOURCE, **options) -> dict:
    card_ref, data = ref(name, job, source)
    return versions.register(card_ref, data, CHUNKS, parent=parent, **options,
                             chunks_ref={"job_id": job, "artifact_id": "core-chunks", "sha256": sha(CHUNKS_BYTES)})


def sample_version(revision: int) -> dict:
    return json.loads((SAMPLES / "card_versions" / f"version-{revision}.json").read_text(encoding="utf-8"))


def lineage(old: dict, new: dict) -> tuple[dict, dict, list]:
    """What the new version keeps of the old one, by field path: inherited, candidates, not_extracted."""
    at = {entry["entry_id"]: entry["field_path"] for entry in old["entries"]}
    inherited = {e["field_path"]: at[e["lineage"]["inherited_from"]["entry_id"]]
                 for e in new["entries"] if e["lineage"]["inherited_from"]}
    candidates = {e["field_path"]: [[at[c["entry_id"]], c["reason"]] for c in e["lineage"]["candidates"]]
                  for e in new["entries"] if e["lineage"]["candidates"]}
    return inherited, candidates, [at[gone["entry_id"]] for gone in new["not_extracted"]]


def chain(versions: CardVersions, *names: str) -> list[str]:
    """Registers the sample cards in turn, each with the one before as parent; their version ids."""
    ids, parent = [], None
    for name in names:
        parent = register(versions, f"cards/{name}.md", f"sample-job-{name}", parent=parent)["card_version_id"]
        ids.append(parent)
    return ids


# -- registering --

def test_the_two_sample_cards_register_as_the_sample_versions(tmp_path):
    versions = CardVersions(tmp_path)
    first = register(versions, "cards/a.md", "sample-job-a")
    second = register(versions, "cards/b.md", "sample-job-b", parent=first["card_version_id"])

    assert (first["revision"], second["revision"], second["registered"], second["current"]) == (1, 2, True, True)
    for revision, done in ((1, first), (2, second)):
        assert versions.read_version(SOURCE, done["card_version_id"]) == sample_version(revision)
    listed = versions.list_versions(SOURCE)
    sample = json.loads((SAMPLES / "card_versions" / "paper.json").read_text(encoding="utf-8"))
    for version in (*listed["versions"], *sample["versions"]):
        assert re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d[+-]\d\d:\d\d", version.pop("published_at"))
    assert listed == sample


def test_a_card_made_again_keeps_an_id_only_in_the_same_place(tmp_path):
    versions = CardVersions(tmp_path)
    a, b, c = chain(versions, "a", "b", "c")
    old, new = versions.read_version(SOURCE, b), versions.read_version(SOURCE, c)

    assert versions.list_versions(SOURCE)["versions"][-1]["revision"] == REMADE["revision"]
    assert lineage(old, new) == (REMADE["inherited"], REMADE["candidates"], REMADE["not_extracted_from_b"])
    earlier = {e["entry_id"] for e in (*old["entries"], *versions.read_version(SOURCE, a)["entries"])}
    for entry in new["entries"]:
        kept = entry["lineage"]["inherited_from"]
        if kept:  # the parent's id, kept
            assert (kept["card_version_id"], kept["entry_id"]) == (b, entry["entry_id"])
        else:  # an id of this version
            assert entry["entry_id"] not in earlier
        assert all(c["card_version_id"] == b for c in entry["lineage"]["candidates"])
    # an inherited number pairs its table cell in both versions
    [number] = [e for e in new["entries"] if e["field_path"] == "/key_data/0"]
    assert [(m["old_evidence"], m["new_evidence"]) for m in number["lineage"]["matched"]] == [(0, 0)]
    assert number["lineage"]["match_basis"] == "same_table_cell"


def test_a_comparison_on_the_same_places_keeps_its_id_only_with_the_same_parts(tmp_path):
    # b.md (a v7 card) gives each comparison places of its own. Carded again with Table 4's comparison under another
    # condition, that comparison quotes the same caption and sentence but is another comparison (data contract 2.3).
    versions = CardVersions(tmp_path)
    b = register(versions, "cards/b.md", "sample-job-b")["card_version_id"]
    data = (SAMPLES / "cards/b.md").read_bytes()
    changed = data.replace(b"condition: ImageNet validation, single model, 10-crop testing",
                           b"condition: ImageNet validation, single model, multi-scale testing")
    assert changed != data
    again = versions.register(
        {"source_sha256": SOURCE, "job_id": "sample-job-b2", "artifact_id": "core-card", "sha256": sha(changed)},
        changed, CHUNKS, parent=b,
        chunks_ref={"job_id": "sample-job-b2", "artifact_id": "core-chunks", "sha256": sha(CHUNKS_BYTES)})
    inherited, candidates, gone = lineage(versions.read_version(SOURCE, b),
                                          versions.read_version(SOURCE, again["card_version_id"]))
    assert "/comparison_context/2" not in inherited and "/comparison_context/2" in gone
    assert candidates["/comparison_context/2"] == [["/comparison_context/2", "condition_changed"]]
    # The COCO comparison, on the same places with the same parts, keeps its id.
    assert inherited["/comparison_context/3"] == "/comparison_context/3"


def table_page(*rows: tuple[str, str]) -> dict:
    """passages() of one page's rows (block type, text), chunk ids c1, c2, ..."""
    return card_versions_module.passages([{"chunk_id": f"c{n}", "block_type": kind, "page_start": 6, "text": text}
                                          for n, (kind, text) in enumerate(rows, 1)])


TABLE = "| method | top-5 err. |\n|---|---|\n| ResNet-152 | 5.71 |"


def test_two_tables_next_to_each_other_take_the_captions_of_their_side_of_the_page():
    above = table_page(("figure_caption", "Table 3. 10-crop testing"), ("table", TABLE),
                       ("figure_caption", "Table 4. single-model"), ("table", TABLE))
    below = table_page(("table", TABLE), ("figure_caption", "Table 3. 10-crop testing"),
                       ("table", TABLE), ("figure_caption", "Table 4. single-model"))

    tables = lambda found: [(p["table"], p["condition"]) for p in found.values() if p["header"]]
    assert tables(above) == tables(below) == [("Table 3", "10-crop testing"), ("Table 4", "single-model")]


def test_a_key_number_of_zero_is_found_in_its_cell():
    known = table_page(("figure_caption", "Table 1. Runs that diverged, out of 5 seeds."),
                       ("table", "| model | diverged |\n|---|---|\n| plain-34 | 2 |\n| ResNet-34 | 0 |"))
    entry = {"kind": "key_data", "raw_value": {"value": 0, "unit": None},
             "anchors": [{"anchor_id": "a1", "chunk_id": "c2", "quote": "| ResNet-34 | 0 |"}]}

    [place] = card_versions_module.evidence(entry, known)
    assert (place["table"], place["row_name"], place["col_name"]) == ("Table 1", "ResNet-34", "diverged")
    text = known["c2"]["text"]
    assert {r["role"]: text[r["start"]:r["end"]] for r in place["ranges"]} == {
        "quote": "| ResNet-34 | 0 |", "value_cell": "0", "row_header": "ResNet-34"}


def test_one_delivery_registered_twice_is_one_version(tmp_path):
    versions = CardVersions(tmp_path)
    first = register(versions, "cards/a.md", "sample-job-a")
    again = register(versions, "cards/a.md", "sample-job-a")

    assert again == {**first, "registered": False}
    assert len(versions.list_versions(SOURCE)["versions"]) == 1
    # another job's card with the same bytes is a version of its own
    other = register(versions, "cards/a.md", "sample-job-a2")
    assert (other["revision"], other["registered"]) == (2, True)
    assert other["card_version_id"] != first["card_version_id"]


def test_a_registration_cut_off_before_the_list_is_seen_by_nobody_and_done_again_whole(tmp_path, monkeypatch):
    versions = CardVersions(tmp_path)
    [a] = chain(versions, "a")
    written = card_versions_module.write_atomic

    def stopped_at_the_list(path, data, **options):
        if Path(path).name == "paper.json":
            raise OSError("the app stopped")
        written(path, data, **options)

    monkeypatch.setattr(card_versions_module, "write_atomic", stopped_at_the_list)
    with pytest.raises(OSError):
        register(versions, "cards/b.md", "sample-job-b", parent=a)
    b = card_version_id(ref("cards/b.md", "sample-job-b")[0])
    assert (tmp_path / SOURCE.lower() / "v" / f"{b}.json").is_file()  # its files were written
    assert versions.read_version(SOURCE, b) is None  # but the list does not name it
    listed = versions.list_versions(SOURCE)
    assert [v["card_version_id"] for v in listed["versions"]] == [a] and listed["current"]["card_version_id"] == a

    monkeypatch.setattr(card_versions_module, "write_atomic", written)
    again = register(versions, "cards/b.md", "sample-job-b", parent=a)
    assert (again["revision"], again["registered"]) == (2, True)
    assert versions.read_version(SOURCE, b) == sample_version(2)


def test_two_cards_of_one_paper_keep_the_parent_their_jobs_started_from(tmp_path):
    versions = CardVersions(tmp_path)
    [a] = chain(versions, "a")
    # b and c both started while a was current; b was delivered first
    b = register(versions, "cards/b.md", "sample-job-b", parent=a)["card_version_id"]
    c = register(versions, "cards/c.md", "sample-job-c", parent=a)["card_version_id"]

    listed = versions.list_versions(SOURCE)
    assert [(v["revision"], v["card_version_id"], v["parent_card_version_id"]) for v in listed["versions"]] == [
        (1, a, None), (2, b, a), (3, c, a)]
    assert listed["current"]["card_version_id"] == c
    assert {e["lineage"]["inherited_from"]["card_version_id"]
            for e in versions.read_version(SOURCE, c)["entries"] if e["lineage"]["inherited_from"]} == {a}
    # b's wrap-up run again after a restart moves nothing back
    again = register(versions, "cards/b.md", "sample-job-b", parent=a)
    assert (again["registered"], again["current"]) == (False, False)
    assert versions.list_versions(SOURCE) == listed


def test_an_original_with_other_bytes_is_another_paper(tmp_path):
    versions = CardVersions(tmp_path)
    a, b = chain(versions, "a", "b")
    spec = REMADE["other_source"]
    other = sha((SAMPLES / "paper.md").read_bytes() + spec["append_to_source"].encode("utf-8"))

    done = register(versions, "cards/c.md", "sample-job-c", parent=b, source=other)
    record = versions.read_version(other, done["card_version_id"])
    assert (done["revision"], record["parent_card_version_id"]) == (spec["revision"], spec["parent"])
    assert lineage(versions.read_version(SOURCE, b), record) == (spec["inherited"], spec["candidates"],
                                                                 spec["not_extracted"])
    assert record["source_sha256"] == other and record["paper_id"] != versions.read_version(SOURCE, b)["paper_id"]
    assert [v["card_version_id"] for v in versions.list_versions(SOURCE)["versions"]] == [a, b]


def test_an_analysis_asked_of_an_older_card_goes_to_that_version(tmp_path):
    versions = CardVersions(tmp_path)
    a, b = chain(versions, "a", "b")
    listed = (tmp_path / SOURCE.lower() / "paper.json").read_bytes()
    card_a = ref("cards/a.md", "sample-job-a")[0]
    asked = {"job_id": "sample-job-asked", "artifact_id": "core-analysis", "sha256": "A" * 64,
             "based_on_card": card_a, "user_question": "Which rows have 5.71?"}

    assert versions.add_analyses(card_a, [asked]) and versions.add_analyses(card_a, [asked])
    assert versions.read_version(SOURCE, a) == {**sample_version(1), "analysis_versions": [asked]}
    assert versions.read_version(SOURCE, b) == sample_version(2)
    assert (tmp_path / SOURCE.lower() / "paper.json").read_bytes() == listed  # no version, no new current
    assert not versions.add_analyses({**card_a, "job_id": "never-registered"}, [asked])


def test_older_references_still_read_after_a_new_card(tmp_path):
    versions = CardVersions(tmp_path)
    a, b, c = chain(versions, "a", "b", "c")
    a2 = register(versions, "cards/a.md", "sample-job-a2")["card_version_id"]  # a's bytes from another job

    assert versions.read_version(SOURCE, a) == sample_version(1)
    assert versions.card_snapshot(SOURCE, a) == (SAMPLES / "cards" / "a.md").read_bytes()
    history = [{"card_version_id": vid, "revision": n} for n, vid in enumerate((a, b, c, a2), 1)]
    assert versions.resolve_visible_version({"kind": "library"}, SOURCE) == {
        "card_version_id": a2, "current_state": "available", "label": "current", "readable_history": history}
    card_a, card_b = ref("cards/a.md", "x")[0]["sha256"], ref("cards/b.md", "x")[0]["sha256"]
    project = {"kind": "project", "project_id": "p1",
               "card_materials": [{"job_id": None, "content_hash": card_a.lower()},
                                  {"job_id": "sample-job-b", "content_hash": card_b}]}
    assert versions.resolve_visible_version(project, SOURCE) == {
        "card_version_id": b, "current_state": "available", "label": "project_included",
        "readable_history": history[:2], "matched_by": "job_and_card_hash"}
    only_a = {**project, "card_materials": project["card_materials"][:1]}
    assert versions.resolve_visible_version(only_a, SOURCE)["matched_by"] == "card_hash_only"


def test_a_current_card_that_is_gone_reads_as_missing(tmp_path):
    versions = CardVersions(tmp_path)
    a, b = chain(versions, "a", "b")
    (tmp_path / SOURCE.lower() / "v" / f"{b}.card.md").unlink()

    visible = versions.resolve_visible_version({"kind": "library"}, SOURCE)
    assert (visible["card_version_id"], visible["current_state"]) == (b, "missing")
    with pytest.raises(CardVersionDamaged):
        versions.card_snapshot(SOURCE, b)
    assert versions.card_snapshot(SOURCE, a) is not None


# -- the document worker --

class Carding(Desk):
    """A job that delivers the sample card a.md and the chunks it was made from."""

    def execute(self, context, *, completed_node_ids, on_node_completed):
        super().execute(context, completed_node_ids=completed_node_ids, on_node_completed=on_node_completed)
        card = (SAMPLES / "cards" / "a.md").read_bytes()
        products = []
        for artifact_id, name, data in (("core-card", "Card.md", card), ("core-chunks", "Chunks.jsonl", CHUNKS_BYTES)):
            path = Path(context.artifact_root) / name
            path.write_bytes(data)
            products.append(CoreArtifact(artifact_id, artifact_id, path, sha(data)))
        card_ref = {"source_sha256": context.source_sha256, "job_id": context.job_id, "artifact_id": "core-card",
                    "sha256": sha(card)}
        return CoreExecutionResult(artifacts=tuple(products), metrics={"card_ref": card_ref, "analysis_versions": []})


def test_a_card_delivered_by_a_job_becomes_the_current_version(tmp_path):
    desk = Carding(tmp_path)
    item = desk.add(desk.zotero)
    desk.inbox.set_auto_run(True)

    receipt = desk.worker.run_pending_once()
    job_id = desk.inbox.store.read_item(item)["job_id"]
    assert receipt["status"] == "SUCCEEDED" and receipt["entry_registration"] == "registered"
    listed = desk.worker.card_versions.list_versions(sha(PDF))
    [version] = listed["versions"]
    assert receipt["card_version"] == {"card_version_id": version["card_version_id"], "revision": 1}
    assert listed["current"]["card_ref"] == {"source_sha256": sha(PDF), "job_id": job_id, "artifact_id": "core-card",
                                             "sha256": sha((SAMPLES / "cards" / "a.md").read_bytes())}
    record = desk.worker.card_versions.read_version(sha(PDF), version["card_version_id"])
    assert (record["registered_by"], record["parent_card_version_id"]) == ("delivery", None)
    assert record["chunks_ref"] == {"job_id": job_id, "artifact_id": "core-chunks", "sha256": sha(CHUNKS_BYTES)}
    assert kept_parent(desk.worker.places.job(job_id)) == (True, None)  # nothing was current when it started


def test_a_registration_that_fails_leaves_the_job_succeeded(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORIVE_RUNTIME_LOG_LOG_DIR", str(tmp_path / "log"))
    desk = Carding(tmp_path)

    def locked(*_args, **_kwargs):
        raise OSError(13, "Permission denied", str(tmp_path / "secret" / "paper.json"))

    monkeypatch.setattr(desk.worker.card_versions, "register", locked)
    item = desk.add(desk.zotero)
    desk.inbox.set_auto_run(True)
    receipt = desk.worker.run_pending_once()

    job_id = desk.inbox.store.read_item(item)["job_id"]
    assert receipt["status"] == "SUCCEEDED"
    assert desk.facade.get_job(job_id)["control_state"] == "SUCCEEDED"
    assert [row["state"] for row in desk.inbox.store.list_intents()] == ["TERMINAL_SUCCESS"]
    assert receipt["entry_registration"] == "pending_recovery"
    assert receipt["entry_registration_retry"]["reason_code"] == "PermissionError"  # no path
    assert receipt["entry_registration_retry"]["retried_by"] == "library.refresh"
    saved = json.loads((desk.worker.places.job(job_id) / "worker_terminal_receipt.json").read_text(encoding="utf-8"))
    assert saved["entry_registration"] == "pending_recovery"
    lines = [json.loads(line) for line in (tmp_path / "log" / "log.txt").read_text(encoding="utf-8").splitlines()]
    [logged] = [e["context"] for e in lines if (e.get("context") or {}).get("step") == "worker/登记卡片版本"]
    assert (logged["error"], logged["job_id"]) == ("PermissionError", job_id)
    assert "制卡成功，条目登记待恢复" in json.dumps(lines, ensure_ascii=False)
    assert desk.worker.card_versions.list_versions(sha(PDF)) is None


# -- the library --

class Library:
    """The sample paper's jobs as the library's provider gives them: each job's card, chunks and analysis."""

    def __init__(self, root: Path):
        self.root, self.rows = root, []
        self.versions = CardVersions(root / "library" / "card_versions")
        self.controller = LibraryProductController(
            service=None, control_store=ControlStore(root / "ui"), contract_root=CONTRACTS,
            fixture_root=root / "unused", state_root=root / "library_state", include_synthetic_projection=False,
            core_artifact_provider=lambda: self.rows, card_versions=self.versions,
            job_folder=lambda job: root / "core_jobs" / job)

    def job(self, job: str, card: str | None, *, day: int, source: str = SOURCE, analysis: bool = False,
            kept: object = None, asked: dict | None = None, offline: bool = False) -> None:
        """kept: the parent the job kept when it started (a job of v3.00); None for an older job."""
        folder = self.root / "core_jobs" / job / "artifacts"
        folder.mkdir(parents=True)
        files = {"CORE_CARD": ("Card.md", (SAMPLES / card).read_bytes()),
                 "CORE_CHUNKS": ("Chunks.jsonl", CHUNKS_BYTES)} if card else {}
        if analysis or asked:
            files["CORE_ANALYSIS"] = ("Analysis.md", f"# Analysis of {job}\n".encode("utf-8"))
        for kind, (name, data) in files.items():
            (folder / name).write_bytes(data)
            self.rows.append({
                "artifact_id": "core-product-" + hashlib.sha256(f"{job}{kind}".encode()).hexdigest()[:24],
                "job_id": job, "artifact_kind": kind, "kind": kind, "display_name": f"paper · {name}",
                "content_sha256": sha(data), "private_path": str(folder / name), "artifact_root": str(folder),
                "source_private_path": str(folder / "paper.pdf"), "source_root": str(folder),
                "source_content_sha256": source, "source_file_name": "paper.pdf",
                "updated_at": f"2026-12-{day:02d}T00:00:00Z",
                **({"storage": {"online": False}} if offline else {}),
                **({"card_analysis": {"based_on_card": asked["card"], "user_question": "Which rows have 5.71?",
                                      "question_origin": "user", "version": asked["version"]}} if asked else {}),
            })
        if kept is not None:
            (folder.parent / PARENT_FILE).write_text(json.dumps({"parent_card_version_id": kept or None}),
                                                     encoding="utf-8")

    def connect(self) -> None:
        for row in self.rows:
            row.pop("storage", None)


def test_the_first_start_registers_the_older_cards_once(tmp_path):
    library = Library(tmp_path)
    library.job("job-a", "cards/a.md", day=1, analysis=True)
    library.job("job-b", "cards/b.md", day=3)

    library.controller.start_card_version_registration().join()

    listed = library.versions.list_versions(SOURCE)
    assert [(v["revision"], v["job_id"], v["parent_card_version_id"]) for v in listed["versions"]] == [
        (1, "job-a", None), (2, "job-b", None)]
    assert listed["current"]["card_ref"]["job_id"] == "job-b"  # the card the paper row shows
    first, second = (library.versions.read_version(SOURCE, v["card_version_id"]) for v in listed["versions"])
    assert {first["registered_by"], second["registered_by"]} == {"legacy_backfill"}
    # cards made before versions were kept are not matched to each other
    assert all(not e["lineage"]["inherited_from"] and not e["lineage"]["candidates"] for e in second["entries"])
    assert second["not_extracted"] == []
    assert first["analysis_versions"] == [{"job_id": "job-a", "artifact_id": "core-analysis",
                                           "sha256": sha(b"# Analysis of job-a\n"),
                                           "based_on_card": ref("cards/a.md", "job-a")[0]}]
    marker = json.loads(library.controller.card_versions_marker.read_text(encoding="utf-8"))
    assert (marker["registered"], marker["waiting"]) == (2, 0)
    assert library.controller.start_card_version_registration() is None
    assert library.controller.register_card_versions(first_start=True) is None


def test_a_refresh_registers_the_cards_that_wait_and_a_job_event_does_not(tmp_path):
    library = Library(tmp_path)
    library.job("job-a", "cards/a.md", day=1, offline=True)

    receipt = library.controller.call("library.refresh", {})
    assert receipt["card_versions"] == {"registered": 0, "waiting": 1}
    library.connect()
    assert "card_versions" not in library.controller.call("library.refresh", {"register_cards": False})
    assert library.versions.list_versions(SOURCE) is None
    with library.controller._registering:  # the first start's registration still runs: a refresh does not wait
        assert "card_versions" not in library.controller.call("library.refresh", {})
    assert library.controller.call("library.refresh", {})["card_versions"] == {"registered": 1, "waiting": 0}
    assert library.controller.call("library.refresh", {})["card_versions"] == {"registered": 0, "waiting": 0}


def test_a_card_the_worker_registers_meanwhile_is_not_counted_again(tmp_path, monkeypatch):
    library = Library(tmp_path)
    library.job("job-a", "cards/a.md", day=1)
    register = library.versions.register

    def worker_first(card_ref, *args, **options):  # the worker registers it after the library listed the paper
        register(card_ref, *args, **options)
        return register(card_ref, *args, **options)

    monkeypatch.setattr(library.versions, "register", worker_first)
    assert library.controller.call("library.refresh", {})["card_versions"] == {"registered": 0, "waiting": 0}
    assert [v["job_id"] for v in library.versions.list_versions(SOURCE)["versions"]] == ["job-a"]


def test_a_delivery_whose_registration_failed_is_registered_as_it_would_have_been(tmp_path):
    library = Library(tmp_path)
    library.job("job-a", "cards/a.md", day=1)
    library.controller.register_card_versions()
    a = library.versions.list_versions(SOURCE)["current"]["card_version_id"]
    # b started while a was current; c too, and was delivered before b but registered after it
    library.job("job-b", "cards/b.md", day=3, kept=a)
    library.job("job-c", "cards/c.md", day=2, kept=a)

    assert library.controller.register_card_versions() == {"registered": 2, "waiting": 0}
    listed = library.versions.list_versions(SOURCE)
    assert [(v["job_id"], v["parent_card_version_id"]) for v in listed["versions"]] == [
        ("job-a", None), ("job-c", a), ("job-b", a)]
    assert listed["current"]["card_ref"]["job_id"] == "job-b"  # the newest card stays current
    b = library.versions.read_version(SOURCE, listed["versions"][2]["card_version_id"])
    assert b["registered_by"] == "delivery"
    assert lineage(library.versions.read_version(SOURCE, a), b)[0] == EXPECTED["versions"]["inherited"]


def test_an_analysis_asked_of_a_card_goes_to_its_version(tmp_path):
    library = Library(tmp_path)
    library.job("job-a", "cards/a.md", day=1)
    card_a = ref("cards/a.md", "job-a")[0]
    asked = {"job_id": "job-asked", "artifact_id": "core-analysis", "sha256": sha(b"# Analysis of job-asked\n"),
             "based_on_card": card_a, "user_question": "Which rows have 5.71?"}
    library.job("job-asked", None, day=2, asked={"card": card_a, "version": asked})

    assert library.controller.register_card_versions() == {"registered": 1, "waiting": 0}
    [version] = library.versions.list_versions(SOURCE)["versions"]
    assert library.versions.read_version(SOURCE, version["card_version_id"])["analysis_versions"] == [asked]
    assert version["job_id"] == "job-a"


def test_the_visible_version_says_why_there_is_none_and_old_versions_read_by_id(tmp_path):
    library = Library(tmp_path)
    library.job("job-a", "cards/a.md", day=1, offline=True)
    other = "B" * 64
    card_a = ref("cards/a.md", "job-a")[0]
    library.job("job-asked", None, day=2, source=other,
                asked={"card": {**card_a, "source_sha256": other}, "version": {"job_id": "job-asked"}})
    scope = {"kind": "library"}

    assert library.controller.visible_card_version(scope, SOURCE)["current_state"] == "offline"
    assert library.controller.visible_card_version(scope, other)["current_state"] == "analysis_only"
    assert library.controller.visible_card_version(scope, "C" * 64)["current_state"] is None
    library.connect()
    library.controller.call("library.refresh", {})
    visible = library.controller.visible_card_version(scope, SOURCE.lower())
    assert (visible["current_state"], len(visible["readable_history"])) == ("available", 1)

    version = visible["card_version_id"]
    assert library.controller.read_card_version(SOURCE, version)["card_ref"] == card_a
    with pytest.raises(LibraryProductError, match="CARD_VERSION_NOT_FOUND"):
        library.controller.read_card_version(SOURCE, "0" * 64)
    (tmp_path / "library" / "card_versions" / SOURCE.lower() / "v" / f"{version}.card.md").write_bytes(b"changed")
    with pytest.raises(LibraryProductError, match="CARD_VERSION_UNAVAILABLE"):
        library.controller.read_card_version(SOURCE, version)

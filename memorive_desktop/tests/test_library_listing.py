"""The library lists the files of finished document jobs without opening them; it reads only each job's own records
of how its checks ran, once per job version.

The library page asks for every row on each click. What the listing knows of a job (CoreProducts) is kept until
the job's version changes; a file's content is compared with the job's record when the file is opened.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from memorive.documents.data_review.store import ReviewStore, digest
from memorive.documents.library import LibraryProductController, LibraryProductError
from memorive.documents.library.core_products import CoreProducts

JOB = "job-1"
PAPER = b"%PDF synthetic"


def sha(data):
    return hashlib.sha256(data).hexdigest().upper()


class Desk:
    """A profile with one finished job, and the service that knows it."""

    def __init__(self, root: Path):
        self.root = root
        self.folder = root / "core_jobs" / JOB / "artifacts" / "[DOC_1] Paper"
        self.folder.mkdir(parents=True)
        (root / "inbox").mkdir()
        self.job = {"job_id": JOB, "job_type": "memorive-core", "control_state": "SUCCEEDED", "version": 5,
                    "artifact_bindings": [],
                    "snapshots": {"resolved_task_input": {"content": {
                        "display_name": "Paper", "content_sha256": sha(PAPER), "bound_locator": "bound/gone.pdf"}}}}
        for artifact_id, name, data in (("core-source-document", "[PDF] Paper.pdf", PAPER),
                                        ("core-card", "[Card] Paper.md", b"# Card"),
                                        ("core-folder-manifest", "[FolderManifest] Paper.json", b"{}")):
            self.add(artifact_id, name, data)
        self.calls = []
        self.products = CoreProducts(
            service=self, profile_path=lambda name: root / {"Core_JOBS": "core_jobs", "INBOX": "inbox"}[name],
            state_dir=root / "state", write_json_file=self.write, is_reparse_point=lambda path: False)

    def add(self, artifact_id, name, data):
        (self.folder / name).write_bytes(data)
        self.job["artifact_bindings"].append(
            {"artifact_id": artifact_id, "locator": f"core-artifact:{JOB}:[DOC_1] Paper/{name}", "sha256": sha(data)})

    @staticmethod
    def write(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(value), encoding="utf-8")

    def call(self, method, params):
        self.calls.append(method)
        if method == "list_jobs":
            return {"jobs": [{"job_id": JOB, "job_type": "memorive-core", "observed_version": self.job["version"]}]}
        return json.loads(json.dumps(self.job))

    def shown(self):
        return {row["source_artifact_id"]: row for row in self.products.rows()}


@pytest.fixture
def desk(tmp_path):
    return Desk(tmp_path)


@pytest.fixture
def no_reading(monkeypatch):
    """Opening a file fails from here on, except the job's own records of what it delivered or where it failed:
    the rows say how the job's checks ran (documents/workflow/outcome.py)."""
    read_bytes, open_ = Path.read_bytes, Path.open
    records = {"worker_result.json", "worker_failure_receipt.json", "worker_terminal_receipt.json"}

    def refuse(original):
        def opened(self, *args, **kwargs):
            if self.name in records:
                return original(self, *args, **kwargs)
            raise AssertionError(f"opened {self.name}")
        return opened

    def start():
        monkeypatch.setattr(Path, "read_bytes", refuse(read_bytes))
        monkeypatch.setattr(Path, "open", refuse(open_))
    return start


def test_a_listing_opens_no_product_file(desk, no_reading):
    no_reading()
    rows = desk.shown()
    assert set(rows) == {"core-source-document", "core-card", "core-folder-manifest"}
    card = rows["core-card"]
    assert (card["content_sha256"], card["size_bytes"]) == (sha(b"# Card"), 6)
    assert (card["source_content_sha256"], card["source_file_name"]) == (sha(PAPER), "[PDF] Paper.pdf")


def test_a_job_that_did_not_change_is_not_asked_for_again(desk):
    first = desk.shown()
    desk.calls.clear()
    assert desk.shown() == first
    assert desk.calls == ["list_jobs"]


def test_a_job_that_changed_is_read_again(desk):
    desk.shown()
    desk.add("core-analysis", "[Analysis] Paper.md", b"# Analysis")
    assert "core-analysis" not in desk.shown()
    desk.job["version"] += 1
    assert desk.shown()["core-analysis"]["content_sha256"] == sha(b"# Analysis")


def test_a_file_that_changed_is_listed_and_refused_when_opened(desk):
    (desk.folder / "[Card] Paper.md").write_bytes(b"# Other")
    card = desk.shown()["core-card"]
    assert card["content_sha256"] == sha(b"# Card")
    with pytest.raises(LibraryProductError, match="HASH_MISMATCH"):
        LibraryProductController.read_core_entry_file(
            card, root_field="artifact_root", path_field="private_path", sha256_field="content_sha256",
            error_scope="ARTIFACT")


def test_files_that_are_missing_are_looked_for_again(desk):
    card = desk.folder / "[Card] Paper.md"
    card.rename(desk.root / "away.md")
    # The paper's other files stay listed, and each row says which product is gone.
    rows = desk.shown()
    assert set(rows) == {"core-source-document", "core-folder-manifest"}
    assert all([(m["artifact_id"], m["reason"]) for m in row["processing"]["missing_products"]] == [("core-card", "FILE_MISSING")]
               for row in rows.values())
    (desk.root / "away.md").rename(card)
    rows = desk.shown()
    assert "core-card" in rows and all(row["processing"]["missing_products"] == [] for row in rows.values())
    # With every product gone, the job is one row that says so. Files found are kept until the job is read
    # again (here: it changed); the task page looks at them each time it is opened.
    for name in ("[Card] Paper.md", "[FolderManifest] Paper.json", "[PDF] Paper.pdf"):
        (desk.folder / name).unlink()
    desk.job["version"] += 1
    [row] = desk.products.rows()
    assert row["source_error_code"] == "Core_LIBRARY_FILENOTFOUNDERROR"


def test_the_page_refresh_finds_a_file_deleted_after_the_listing(desk):
    desk.shown()
    (desk.folder / "[Card] Paper.md").unlink()
    assert "core-card" in desk.shown()  # the job did not change: its files are known
    desk.products.forget_files()  # library.refresh
    rows = desk.shown()
    assert "core-card" not in rows
    assert all([(m["artifact_id"], m["reason"]) for m in row["processing"]["missing_products"]] == [("core-card", "FILE_MISSING")]
               for row in rows.values())


def test_the_rows_say_when_a_review_no_longer_holds(desk):
    """The state of a review changes without its document job changing."""
    reviews = ReviewStore(desk.root / "core_jobs")

    def report(report_id):
        value = {"report_id": report_id, "kind": "DATA", "source_id": JOB, "status": "PASS", "color": "GREEN", "scope": "ALL"}
        value["report_sha256"] = digest({k: v for k, v in value.items()})
        with reviews.connect() as db:
            db.execute("INSERT INTO review_reports VALUES(?,?,?,?,?)", (report_id, JOB, "DATA", "PUBLISHED", json.dumps(value)))

    report("data-" + "a" * 24)
    with reviews.connect() as db:
        db.execute("INSERT INTO review_jobs VALUES(?,?,?)", (JOB, 1, json.dumps(
            {"job_id": JOB, "revision": 1, "data_report_id": "data-" + "a" * 24})))
    desk.add("core-data-review-data-" + "a" * 24, "data-a.md", b"# Review")
    review = desk.shown()["core-data-review-data-" + "a" * 24]["literature_review"]
    assert (review["status"], review["stale"]) == ("PASS", False)
    reviews.update(JOB, "NEW_REPORT", {"data_report_id": "data-" + "b" * 24})
    desk.calls.clear()
    review = desk.shown()["core-data-review-data-" + "a" * 24]["literature_review"]
    assert (review["status"], review["stale"]) == ("PASS", True)
    assert desk.calls == ["list_jobs"]


@pytest.mark.parametrize("state, status, group", [
    ("FAILED", "执行异常", "error"), ("CANCELLED", "已取消", "pending"), ("PAUSED", "已暂停", "pending"), ("RUNNING", "处理中", "pending"),
    ("SUCCEEDED", "待人工复核", "pending")])
def test_a_paper_whose_task_did_not_end_well_is_not_said_to_await_review(desk, tmp_path, state, status, group):
    """Such a paper has its review reports only: there is nothing to confirm."""
    from types import SimpleNamespace
    from memorive.desktop.service.control_store import ControlStore
    report = {"report_id": "data-" + "a" * 24, "kind": "DATA", "source_id": JOB, "status": "PASS", "color": "GREEN", "scope": "ALL"}
    report["report_sha256"] = digest(dict(report))
    with ReviewStore(desk.root / "core_jobs").connect() as db:
        db.execute("INSERT INTO review_reports VALUES(?,?,?,?,?)", (report["report_id"], JOB, "DATA", "PUBLISHED", json.dumps(report)))
    desk.add("core-data-review-" + report["report_id"], "data.md", b"# Review")
    desk.job["control_state"] = state
    contracts = Path(__file__).resolve().parents[1] / "contracts" / "integration"
    library = LibraryProductController(SimpleNamespace(call=lambda *_: {}), ControlStore(tmp_path / "control"), contracts,
                                       tmp_path / "fixtures", tmp_path / "library", include_synthetic_projection=False,
                                       core_artifact_provider=desk.products.rows)
    [paper] = library.call("library.list_artifacts", {"view": "literature", "status_filter": group})["rows"]
    assert (paper["status"], paper["partial_result"], paper["review_confirmed"]) == (status, state != "SUCCEEDED", False)
    assert {file["display_name"] for file in paper["library_files"]} == {"DataReview.md", *(["Card.md"] if state == "SUCCEEDED" else [])}


def test_a_data_report_of_an_earlier_version_and_a_new_one_are_both_shown_as_datareview(desk, tmp_path):
    """The library shows a data report as DataReview.md (数据分析摘要.md before v2.10), in every language. Its
    file keeps its name and bytes: a report of an earlier version lies beside the products as <report id>.md,
    a new one is published to checks/history/. Both are listed, read and reviewed as before."""
    from types import SimpleNamespace
    from memorive.desktop.service.control_store import ControlStore
    reviews = ReviewStore(desk.root / "core_jobs")
    reviews.create(JOB, item_id="item-1", source_sha256=sha(PAPER), config={}, logic_selected=False)
    earlier = {"report_id": "data-" + "a" * 24, "kind": "DATA", "source_id": JOB, "status": "PASS", "color": "GREEN", "scope": "ALL"}
    earlier["report_sha256"] = digest(dict(earlier))
    with reviews.connect() as db:
        db.execute("INSERT INTO review_reports VALUES(?,?,?,?,?)", (earlier["report_id"], JOB, "DATA", "PUBLISHED", json.dumps(earlier)))
    saved = "# 数据分析摘要\n\nStatus: PASS\n".encode("utf-8")
    desk.add("core-data-review-" + earlier["report_id"], earlier["report_id"] + ".md", saved)
    new = {"report_id": "data-" + "b" * 24, "kind": "DATA", "source_id": JOB, "source_sha256": sha(PAPER), "status": "COMPLETED",
           "color": "GREEN", "scope": {"tables": 1}, "findings": []}
    new["report_sha256"] = digest(dict(new))
    products = desk.folder.parent
    reviews.publish(JOB, new, products=products, binder=lambda artifact: desk.job["artifact_bindings"].append(
        {"artifact_id": artifact.artifact_id, "locator": f"core-artifact:{JOB}:{artifact.path.relative_to(products).as_posix()}",
         "sha256": artifact.sha256}))
    reports = ["core-data-review-" + report["report_id"] for report in (earlier, new)]
    for language in ("zh-CN", "en-US", "ja-JP"):
        desk.products.language = lambda: language
        desk.job["version"] += 1
        rows = desk.shown()
        assert [(rows[report]["kind"], rows[report]["display_name"]) for report in reports] == [("DataReview", "Paper · DataReview")] * 2
    paths = [Path(rows[report]["private_path"]) for report in reports]
    assert [(path.parent.relative_to(products).as_posix(), path.name) for path in paths] == [
        ("[DOC_1] Paper", earlier["report_id"] + ".md"), ("checks/history", new["report_id"] + ".md")]
    for report in reports:
        LibraryProductController.read_core_entry_file(rows[report], root_field="artifact_root", path_field="private_path",
                                                       sha256_field="content_sha256", error_scope="ARTIFACT")
    assert paths[0].read_bytes() == saved  # nothing rewrites a file an earlier version saved
    contracts = Path(__file__).resolve().parents[1] / "contracts" / "integration"
    library = LibraryProductController(SimpleNamespace(call=lambda *_: {}), ControlStore(tmp_path / "control"), contracts,
                                       tmp_path / "fixtures", tmp_path / "library", include_synthetic_projection=False,
                                       core_artifact_provider=desk.products.rows)
    [paper] = library.call("library.list_artifacts", {"view": "literature", "status_filter": "pending"})["rows"]
    assert {file["file_name"]: file["display_name"] for file in paper["library_files"]} == {
        "[Card] Paper.md": "Card.md", earlier["report_id"] + ".md": "DataReview.md", new["report_id"] + ".md": "DataReview.md"}
    card = rows["core-card"]["artifact_id"]
    library.paper_review.open(card)
    assert library.get_artifact(card)["review_files_valid"] is True

def test_a_reviewed_paper_is_read_again_when_a_file_was_written(desk, no_reading, tmp_path, monkeypatch):
    from types import SimpleNamespace
    from memorive.desktop.service.control_store import ControlStore
    contracts = Path(__file__).resolve().parents[1] / "contracts" / "integration"
    library = LibraryProductController(SimpleNamespace(call=lambda *_: {}), ControlStore(tmp_path / "control"), contracts,
                                       tmp_path / "fixtures", tmp_path / "library", include_synthetic_projection=False,
                                       core_artifact_provider=desk.products.rows)
    card = desk.shown()["core-card"]["artifact_id"]
    library.refresh_core_products()
    library.paper_review.open(card)
    assert library.get_artifact(card)["review_files_valid"] is True
    with monkeypatch.context() as patch:
        patch.setattr(Path, "read_bytes", lambda self: pytest.fail(f"opened {self.name}"))
        assert library.get_artifact(card)["review_files_valid"] is True
    (desk.folder / "[Card] Paper.md").write_bytes(b"# Changed")
    assert library.get_artifact(card)["review_files_valid"] is False
    (desk.folder / "[Card] Paper.md").unlink()
    assert library.get_artifact(card)["review_files_valid"] is False
    (desk.folder / "[Card] Paper.md").write_bytes(b"# Card")
    assert library.get_artifact(card)["review_files_valid"] is True


def test_a_document_that_is_back_in_the_inbox_is_shown(desk):
    """A job without its original among its products: the inbox has it."""
    desk.job["artifact_bindings"] = [row for row in desk.job["artifact_bindings"] if row["artifact_id"] == "core-card"]
    assert desk.shown()["core-card"]["source_file_exists"] is False
    (desk.root / "inbox" / "bound").mkdir()
    (desk.root / "inbox" / "bound" / "gone.pdf").write_bytes(PAPER)
    assert desk.shown()["core-card"]["source_file_exists"] is True


def test_a_job_of_an_earlier_version_is_shown_in_a_paper_folder(desk):
    """Such a job has one folder per step and no manifest; its original is in the inbox only."""
    products = desk.folder.parent
    (products / "card").mkdir()
    (products / "card" / "card.md").write_bytes(b"# Old card")
    (desk.root / "inbox" / "bound").mkdir()
    (desk.root / "inbox" / "bound" / "gone.pdf").write_bytes(PAPER)
    desk.job["artifact_bindings"] = [
        {"artifact_id": "core-card", "locator": f"core-artifact:{JOB}:card/card.md", "sha256": sha(b"# Old card")}]
    card = desk.shown()["core-card"]
    shown = Path(card["private_path"])
    assert (shown.read_bytes(), shown.parent.parent.name, card["content_sha256"]) == (b"# Old card", "artifacts", sha(b"# Old card"))
    original = Path(card["source_private_path"])
    assert (original.read_bytes(), original.parent, card["source_content_sha256"]) == (PAPER, shown.parent, sha(PAPER))
    assert (products / "card" / "card.md").exists()  # the files of the earlier version stay
    desk.calls.clear()
    assert desk.shown()["core-card"] == card and desk.calls == ["list_jobs"]


@pytest.mark.parametrize("language, names", [("zh-CN", {"原始文献", "Card", "文件夹清单"}),
                                             ("en-US", {"Original paper", "Card", "Folder list"}),
                                             ("ja-JP", {"元の文献", "Card", "フォルダー一覧"})])
def test_the_files_of_a_paper_are_named_in_the_language_of_the_interface(desk, language, names):
    desk.products.language = lambda: language
    rows = desk.shown()
    assert {row["kind"] for row in rows.values()} == names
    assert {row["display_name"] for row in rows.values()} == {"Paper · " + name for name in names}


def test_the_names_stay_chinese_when_the_language_cannot_be_read(desk):
    def broken():
        raise RuntimeError("SETTINGS_PREFERENCES_UNAVAILABLE")
    desk.products.language = broken
    assert {row["kind"] for row in desk.shown().values()} == {"原始文献", "Card", "文件夹清单"}

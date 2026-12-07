"""Notes kept beside card entries (research/workspace/entry_notes.py): one written beside Table 4's ResNet-34 B in the
sample paper's second card, followed into the third card, which put the key numbers in another order; kept waiting
when only PReLU-net's 5.71 (the same value in another row) is left, linked again by hand, and still found after the
card is made twice more. Then what the library's card view gives the page for them (documents/library/card_reading.py):
the entry each row is, the card version, and an entry of an older version with its passages. The paper and cards are
those of tests/samples/card_entries; expected.json says where the third card put each key number. No model is asked.
"""
from __future__ import annotations

import hashlib
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.desktop.service.control_store import ControlStore
from memorive.documents.card_distillation.entries import card_entries
from memorive.documents.card_distillation.reading import card_view, places
from memorive.documents.library import LibraryProductController
from memorive.documents.library.card_versions import FOLDER, CardVersions
from memorive.documents.library.product_controller import LibraryProductError
from memorive.platform.folders.policy import ProfileFolderManager
from memorive.research.workspace.developer_api import SCHEMAS
from memorive.research.workspace.entry_notes import METHODS
from memorive.research.workspace.service import PUBLIC_METHODS, ResearchWorkspace
from tests.card_entries_samples import EXPECTED, SAMPLES, SOURCE_SHA256 as SOURCE, chunk_rows
from tests.test_card_reading import P, ROWS, paper_desk, paper_id, written
from tests.test_library_listing import PAPER

CONTRACTS = Path(__file__).resolve().parents[1] / "contracts" / "integration"
CHUNKS = chunk_rows()
CHUNKS_BYTES = (SAMPLES / "chunks.jsonl").read_bytes()
RESNET_34_B, PRELU_NET = "| ResNet-34 B | 21.84 | 5.71 |", "| PReLU-net | 24.27 | 5.71 |"
B_RESNET_34_B = "/key_data/2"  # in cards/b.md
C_RESNET_34_B = next(c for c, b in EXPECTED["remade"]["inherited"].items() if b == B_RESNET_34_B)  # in cards/c.md
PENDING = {"state": "pending", "entry_id": None, "field_path": None}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def card(name: str) -> bytes:
    return (SAMPLES / "cards" / f"{name}.md").read_bytes()


def without(name: str, quote: str) -> bytes:
    """The card made again without the key number that quotes `quote`, the rest as it was."""
    lines = card(name).decode("utf-8").split("\n")
    at = lines.index(f"  quote: '{quote}'")
    start = max(i for i in range(at) if lines[i].startswith("- "))
    end = next(i for i in range(at + 1, len(lines)) if not lines[i].startswith("  "))
    return "\n".join(lines[:start] + lines[end:]).encode("utf-8")


class Desk:
    """A data folder as the program lays it out: the sample paper's card versions in its library, each card made again
    from the one before, and the research workspace."""

    def __init__(self, root: Path):
        folders = ProfileFolderManager(root / "profile")
        self.versions = CardVersions(folders.path_for("LIBRARY") / FOLDER)
        self.ws = ResearchWorkspace(folders.path_for("WORKSPACE") / "research_workspace", catalog=lambda: [])
        self.current = None

    def card(self, data: bytes, job: str) -> str:
        card_ref = {"source_sha256": SOURCE, "job_id": job, "artifact_id": "core-card", "sha256": sha(data)}
        self.current = self.versions.register(
            card_ref, data, CHUNKS, parent=self.current,
            chunks_ref={"job_id": job, "artifact_id": "core-chunks", "sha256": sha(CHUNKS_BYTES)})["card_version_id"]
        return self.current

    def call(self, method: str, **params):
        return self.ws.call(method, params, desktop=True)

    def note(self, version: str, field_path: str, text: str, project: str = "default") -> dict:
        return self.call("memo.entry_note_add", project=project, source_sha256=SOURCE, card_version_id=version,
                         field_path=field_path, text=text)

    def shown(self, version: str, project: str | None = "default") -> dict:
        listed = self.call("memo.entry_notes", source_sha256=SOURCE, card_version_id=version, project=project)
        return {note["id"]: note["shown"] for note in listed["notes"]}


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


def test_a_note_on_resnet_34_b_follows_it_into_the_card_that_put_the_numbers_in_another_order(desk):
    b = desk.card(card("b"), "job-b")
    c = desk.card(card("c"), "job-c")
    note = desk.note(b, B_RESNET_34_B, "取 B：只在升维处用投影捷径，和 PReLU-net 同为 5.71，不是同一行。")
    kept = note["written_on"]
    assert (kept["card_version_id"], kept["revision"], kept["field_path"], kept["raw_value"]["quote"]) == (
        b, 1, B_RESNET_34_B, RESNET_34_B)
    assert (kept["evidence"][0]["table"], kept["evidence"][0]["row_name"]) == ("Table 4", "ResNet-34 B")
    entry = note["link"]["entry_id"]
    assert desk.shown(c)[note["id"]] == {"state": "attached", "entry_id": entry, "field_path": C_RESNET_34_B}
    assert desk.shown(b)[note["id"]] == {"state": "attached", "entry_id": entry, "field_path": B_RESNET_34_B}
    # The page puts the note beside the row of that place: the third card's ResNet-34 B.
    [row] = [n for n in card_view(card("c"), places(CHUNKS))["numbers"] if n["field_path"] == C_RESNET_34_B]
    assert row["sample"]["group"] == "ResNet-34 B"
    other = desk.ws.project_save("Other")["id"]
    assert desk.shown(c, other) == {} and set(desk.shown(c, None)) == {note["id"]}


def test_when_only_prelu_net_of_the_same_value_is_left_the_note_waits_and_is_linked_again_by_hand(desk):
    b = desk.card(card("b"), "job-b")
    note = desk.note(b, B_RESNET_34_B, "取 B 的 5.71。")
    left = desk.note(b, B_RESNET_34_B, "这一条不重新关联。")
    remade = without("b", RESNET_34_B)
    d = desk.card(remade, "job-d")
    [prelu] = [e for e in desk.versions.read_version(SOURCE, d)["entries"]
               if e["kind"] == "key_data" and e["raw_value"].get("quote") == PRELU_NET]
    assert prelu["raw_value"]["value"] == "5.71" and prelu["evidence"][0]["table"] == "Table 4"
    # The same value in the same table takes no note by itself.
    assert desk.shown(d) == {note["id"]: PENDING, left["id"]: PENDING}

    linked = desk.call("memo.entry_note_relink", note_id=note["id"], revision=note["revision"], card_version_id=d,
                       field_path=prelu["field_path"])
    [change] = linked["relinks"]
    assert (change["from"], change["to"], change["by"]) == (
        note["link"], {"card_version_id": d, "entry_id": prelu["entry_id"]}, "person")
    assert linked["written_on"] == note["written_on"] and linked["text"] == note["text"]
    assert desk.shown(d)[note["id"]] == {"state": "attached", "entry_id": prelu["entry_id"],
                                         "field_path": prelu["field_path"]}
    with pytest.raises(ValueError, match="REVISION_CONFLICT"):  # the page showed the note before the relink
        desk.call("memo.entry_note_relink", note_id=note["id"], revision=note["revision"], card_version_id=b,
                  field_path=B_RESNET_34_B)

    desk.card(remade, "job-e")
    f = desk.card(remade, "job-f")
    shown = desk.shown(f)
    assert shown[note["id"]]["entry_id"] == prelu["entry_id"] and shown[left["id"]] == PENDING
    # The entry the waiting note was written beside still reads in its own version, as the page opens it.
    old = desk.versions.read_version(SOURCE, left["link"]["card_version_id"])
    assert any(e["entry_id"] == left["link"]["entry_id"] and e["raw_value"]["quote"] == RESNET_34_B
               for e in old["entries"])


def test_a_note_goes_into_no_card_and_no_agent_reaches_it(desk):
    b = desk.card(card("b"), "job-b")
    folder = desk.versions.root
    before = {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()}
    note = desk.note(b, B_RESNET_34_B, "我的取舍")
    edited = desk.call("memo.entry_note_edit", note_id=note["id"], revision=note["revision"], text="我改过的取舍")
    assert {path: path.read_bytes() for path in folder.rglob("*") if path.is_file()} == before
    assert desk.shown(b)[note["id"]]["field_path"] == B_RESNET_34_B and edited["text"] == "我改过的取舍"
    assert not METHODS & (set(SCHEMAS) | PUBLIC_METHODS)
    with pytest.raises(ValueError, match="METHOD_NOT_ALLOWED"):
        desk.ws.call("memo.entry_notes", {"source_sha256": SOURCE, "card_version_id": b})
    desk.call("memo.entry_note_delete", note_id=note["id"], revision=edited["revision"])
    assert desk.shown(b) == {}


CARDS = sorted(p.relative_to(SAMPLES).as_posix() for p in (SAMPLES / "cards").rglob("*.md") if card_entries(p.read_bytes()))


@pytest.mark.parametrize("name", CARDS)
def test_each_row_of_the_card_view_names_the_entry_it_is(name):
    data = (SAMPLES / name).read_bytes()
    view = card_view(data, places(CHUNKS))
    paths = [p for part in (view["question"], view["findings"], view["conditions"], *view["more"])
             for p in part["field_paths"]]
    paths += [row["field_path"] for part in ("numbers", "limitations", "outlook", "comparisons") for row in view[part]]
    assert sorted(p for p in paths if p) == sorted(e["field_path"] for e in card_entries(data)["entries"])


def test_the_card_view_names_its_version_and_an_older_entry_opens_with_its_passages(tmp_path):
    desk = paper_desk(tmp_path, written(tmp_path))
    library = LibraryProductController(
        SimpleNamespace(call=lambda *_: {}), ControlStore(tmp_path / "control"), CONTRACTS, tmp_path / "fixtures",
        tmp_path / "state", include_synthetic_projection=False, core_artifact_provider=desk.products.rows,
        card_versions=CardVersions(tmp_path / "card_versions"))
    paper = paper_id(library)
    assert library.call("library.card_view", {"artifact_id": paper})["card_version_id"] is None  # no version yet
    library.register_card_versions()
    receipt = library.call("library.card_view", {"artifact_id": paper})
    version, source = receipt["card_version_id"], receipt["source_sha256"]
    assert source.upper() == sha(PAPER) and version
    number = receipt["view"]["numbers"][0]
    entry = next(e for e in library.read_card_version(source, version)["entries"]
                 if e["field_path"] == number["field_path"])
    asked = {"artifact_id": paper, "card_version_id": version, "entry_id": entry["entry_id"]}
    opened = library.call("library.card_version_entry", asked)
    assert (opened["raw_value"]["value"], opened["sources"][0]["state"], opened["chunks_known"]) == ("19.38", "exact", True)
    assert opened["passages"] == {f"{P}#c0003": ROWS[2]["text"]}
    (desk.folder / "[Chunks] Paper.jsonl").unlink()  # the job's passages are gone: the card's own words are left
    gone = library.call("library.card_version_entry", asked)
    assert (gone["chunks_known"], gone["passages"], gone["sources"][0]["state"]) == (False, {}, "unlocated")
    with pytest.raises(LibraryProductError, match="CARD_ENTRY_NOT_FOUND"):
        library.call("library.card_version_entry", dict(asked, entry_id="no-such-entry"))

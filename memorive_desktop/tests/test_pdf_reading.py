"""What each part of the app reads from a PDF: page counts, text, page pictures, text positions, metadata.

Every case goes through the part's own function on a PDF made here, so the expectations hold whichever
library reads the file. Positions are compared to within two points.
"""
from __future__ import annotations

import base64
import hashlib
import json
import re
import struct
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest

from memorive.documents.inbox.workload import workload_projection
from memorive.documents.processing.document_conversion import adapters
from memorive.documents.processing.document_conversion.models import DocumentConversionError
from memorive.documents.processing.document_structure import bundle, marker_runtime, providers
from memorive.documents.processing.native_section_alignment import build_native_section_index
from memorive.documents.processing.ocr_page_rescue import _PdfRenderer
from memorive.platform.pdf import open_pdf
from memorive.platform.windows_paths import windows_io_path
from memorive.research.discovery.work_index import own_file_metadata
from memorive.research.workspace import evidence, skill_bridge
from memorive.research.workspace.service import ResearchWorkspace

XMP = ('<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">'
       '<rdf:Description xmlns:prism="http://prismstandard.org/namespaces/basic/2.0/">'
       '<prism:doi>10.1234/K12</prism:doi></rdf:Description></rdf:RDF></x:xmpmeta>')


def words(*lines, size=(595, 842), rotation=0, font="helv"):
    """A page with these lines, 28 points apart, the first on y = 72."""
    def build(document):
        page = document.new_page(width=size[0], height=size[1])
        for number, line in enumerate(lines):
            page.insert_text((72, 72 + 28 * number), line, fontname=font)
        page.set_rotation(rotation)
    return build


def grey(width=40, height=20):
    pixels = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), False)
    pixels.clear_with(180)
    return pixels


def picture(*lines, font="helv"):
    """A page with a picture on top and these lines below it."""
    def build(document):
        page = document.new_page()
        page.insert_image(pymupdf.Rect(72, 72, 272, 172), pixmap=grey())
        for number, line in enumerate(lines):
            page.insert_text((72, 240 + 160 * number), line, fontname=font)
    return build


def make(path, *pages, **save):
    document = pymupdf.open()
    for build in pages:
        build(document)
    document.save(str(path), **save)
    return path


@pytest.fixture
def pdfs(tmp_path):
    """The PDFs by name: plain (two pages), rotated, scan (a picture only), figure (a picture and few words),
    described (title and DOI in its metadata), locked (needs a password), damaged and empty."""
    folder = tmp_path / "pdfs"
    folder.mkdir()
    two_pages = (words("Growth of strain K12."), words("Second page.", "With two lines."))
    made = SimpleNamespace(
        plain=make(folder / "plain.pdf", *two_pages),
        rotated=make(folder / "rotated.pdf", words("Rotated text.", size=(300, 500), rotation=90)),
        scan=make(folder / "scan.pdf", picture()),
        figure=make(folder / "figure.pdf", picture("Fig. 1")),
        locked=make(folder / "locked.pdf", *two_pages, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="u", owner_pw="o"),
        described=folder / "described.pdf", damaged=folder / "damaged.pdf", empty=folder / "empty.pdf")
    document = pymupdf.open(str(made.plain))
    document.set_metadata({"title": "Growth of K12"})
    document.set_xml_metadata(XMP)
    document.save(str(made.described))
    made.damaged.write_bytes(b"not a PDF")
    made.empty.write_bytes(b"")
    return made


def size_of(png):
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    return struct.unpack(">II", png[16:24])


# ── the inbox counts pages ──────────────────────────────────────────────────────────────────────────

def test_the_inbox_counts_the_pages_of_a_pdf(pdfs, tmp_path):
    def pages(path):
        return workload_projection(path, ".pdf", 1)["value"]

    assert [pages(pdfs.plain), pages(pdfs.locked), pages(pdfs.scan)] == [2, 2, 1]
    assert [pages(pdfs.damaged), pages(pdfs.empty), pages(tmp_path / "missing.pdf")] == ["—", "—", "—"]
    deep = tmp_path.joinpath(*["a folder with a long name"] * 10, "plain.pdf")
    windows_io_path(deep.parent).mkdir(parents=True)
    windows_io_path(deep).write_bytes(pdfs.plain.read_bytes())
    assert len(str(deep)) > 260 and pages(deep) == 2


# ── the discovery index reads a paper's own metadata ────────────────────────────────────────────────

def test_the_discovery_index_reads_title_and_doi_from_the_metadata(pdfs):
    found = own_file_metadata(pdfs.described)
    assert (found["title"], found["identifiers"]) == ("Growth of K12", {"doi": "10.1234/k12"})
    assert found["identity_evidence"] == "EXPLICIT_PDF_DOI_METADATA"
    assert own_file_metadata(pdfs.plain)["identity_evidence"] == "INSUFFICIENT"
    assert own_file_metadata(pdfs.locked)["identity_evidence"] == "INSUFFICIENT"
    assert own_file_metadata(pdfs.damaged)["identity_evidence"] == "METADATA_UNAVAILABLE"


# ── research questions: material and attachments ────────────────────────────────────────────────────

def test_research_material_is_read_page_by_page(pdfs):
    def read(path):
        return evidence.source_pages(path, path.read_bytes())

    assert read(pdfs.plain) == [(1, "Growth of strain K12.\n"), (2, "Second page.\nWith two lines.\n")]
    assert read(pdfs.figure) == [(1, "Fig. 1\n")]
    for path, error in [(pdfs.scan, "SOURCE_REQUIRES_EXISTING_OCR"), (pdfs.locked, "SOURCE_PDF_UNREADABLE"),
                        (pdfs.damaged, "SOURCE_PDF_UNREADABLE"), (pdfs.empty, "SOURCE_PDF_UNREADABLE")]:
        with pytest.raises(ValueError, match=error):
            read(path)


@pytest.fixture
def workspace(tmp_path):
    opened = ResearchWorkspace(tmp_path / "workspace", catalog=lambda: [])
    yield opened
    opened.close()


def attached(workspace, path):
    thread = workspace.thread_create()
    job = workspace.attachments.attach(thread["id"], [str(path)])
    for future in list(workspace.futures.values()):
        future.result(timeout=60)
    [item] = workspace.attachments.status(job["id"])["items"]
    return item


def test_an_attached_pdf_is_read_or_says_why_not(workspace, pdfs):
    item = attached(workspace, pdfs.plain)
    artifact = workspace.store.get("artifact", item["id"])
    assert (item["status"], artifact["page_count"]) == ("READY", 2)
    assert attached(workspace, pdfs.locked)["error"] == "ATTACHMENT_PASSWORD_REQUIRED"
    assert attached(workspace, pdfs.scan)["error"] == "ATTACHMENT_VISION_MODEL_REQUIRED"
    assert attached(workspace, pdfs.damaged)["status"] == "ERROR"


def test_pages_without_enough_words_are_shown_to_the_vision_model(workspace, pdfs):
    """A page without text, and one with few words beside a picture, are sent as pictures 1.4 times the page."""
    shown = []

    def vision(*, image_bytes, mime_type, **_):
        shown.append((mime_type, size_of(image_bytes)))
        raise ValueError("seen")

    workspace.vision = vision
    for path in (pdfs.scan, pdfs.figure):
        artifact = {"id": "art_1", "kind": "attachment", "path": str(path)}
        with pytest.raises(ValueError, match="seen"):
            workspace.attachments._pages(artifact, "profile", "job")
    assert shown == [("image/png", (833, 1179))] * 2


def test_a_skill_package_must_have_the_pages_of_its_pdf(pdfs, tmp_path):
    def load(pdf, pages):
        folder = tmp_path / f"{pdf.stem}-{pages}"
        folder.mkdir()
        (folder / "original.pdf").write_bytes(pdf.read_bytes())
        raw = "\n".join(f"Line {n}." for n in range(1, pages + 1)).encode("utf-8")
        (folder / "raw.md").write_bytes(raw)
        digest = hashlib.sha256(pdf.read_bytes()).hexdigest()
        (folder / "source.json").write_text(json.dumps({
            "schema": "memo-source/1", "source_sha256": digest, "converter": {"name": "made up"}, "warnings": [],
            "original": {"path": "original.pdf", "sha256": digest},
            "raw": {"path": "raw.md", "sha256": hashlib.sha256(raw).hexdigest()},
            "pages": [{"page": n, "line_start": n, "line_end": n} for n in range(1, pages + 1)]}), encoding="utf-8")
        return skill_bridge.load_bundle(folder / "source.json")

    assert len(load(pdfs.plain, 2)[0]["pages"]) == 2
    with pytest.raises(ValueError, match="SKILL_PAGE_COUNT_MISMATCH"):
        load(pdfs.plain, 3)
    with pytest.raises(ValueError, match="SKILL_ORIGINAL_PDF_INVALID"):
        load(pdfs.damaged, 2)


# ── document processing ─────────────────────────────────────────────────────────────────────────────

def test_ocr_gets_a_picture_of_the_page_at_200_dpi(pdfs):
    renderer = _PdfRenderer(pdfs.plain)
    try:
        assert size_of(renderer(pdfs.plain, 2)) == (1653, 2339)
        with pytest.raises(IndexError, match="3/2"):
            renderer(pdfs.plain, 3)
        with pytest.raises(IndexError, match="0/2"):
            renderer(pdfs.plain, 0)
    finally:
        renderer.close()


def chinese_paper(tmp_path, *pages):
    folder = tmp_path / "paper"
    folder.mkdir()
    pdf = make(folder / "[PDF] paper.pdf", *pages)
    return build_native_section_index(folder, hashlib.sha256(pdf.read_bytes()).hexdigest())


def test_chinese_headings_are_found_with_their_block_and_line(tmp_path):
    index, receipt = chinese_paper(tmp_path, words("1 引言", "本文研究接触角。", "2 方法", "样品在三十度测量。", font="china-s"))
    assert receipt["status"] == "READY"
    assert [(h["title"], h["page"], h["block"], h["line"]) for h in receipt["headings"]] == [
        ("1 引言", 1, 0, 0), ("2 方法", 1, 2, 0)]
    han, labels, *_ = index[1]
    assert han == "本文研究接触角样品在三十度测量"
    assert (labels[0], labels[-1]) == (("1 引言", 1, 0), ("2 方法", 3, 0))


def test_a_picture_counts_as_a_block(tmp_path):
    """Block numbers are saved with the chunks; the picture above the text is block 0."""
    _index, receipt = chinese_paper(tmp_path, picture("1 引言", "本文研究接触角。", font="china-s"))
    assert [(h["title"], h["block"]) for h in receipt["headings"]] == [("1 引言", 1)]


def test_the_structure_of_a_rotated_page_is_given_in_the_unrotated_page(pdfs):
    value = providers.native_pdf(pdfs.rotated)
    [page], [block] = value["pages"], value["blocks"]
    assert (page["physical_page"], page["rotation"], page["bbox"]) == (1, 90, [0, 0, 300, 500])
    assert (block["upstream_id"], block["text"]) == ("/page/0/NativeText/0", "Rotated text.\n")
    assert block["bbox"] == pytest.approx([72, 60.2, 134.4, 75.3], abs=2)
    assert providers.native_pdf(pdfs.scan)["empty_native_text_pages"] == [1]
    with pytest.raises(DocumentConversionError, match="unencrypted"):
        providers.native_pdf(pdfs.locked)


def test_a_block_of_a_rotated_page_is_shown_where_the_reader_sees_it(pdfs, tmp_path):
    rawmd = tmp_path / "rotated.md"
    rawmd.write_bytes(b"Rotated text.\n")
    folder = tmp_path / "bundle"
    bundle.build_bundle(pdfs.rotated, rawmd, folder, {"mode": "native"})
    _receipt, value = bundle.load(folder)
    shown = bundle.preview(folder, value["blocks"][0]["block_id"])
    assert (shown["page_width"], shown["page_height"]) == (500, 300)
    assert shown["overlay_bbox"] == pytest.approx([424.7, 72, 439.8, 134.4], abs=2)
    assert size_of(base64.b64decode(shown["page_image"].split(",")[1])) == (750, 450)


def test_marker_positions_are_fitted_to_the_page_as_shown(pdfs):
    def fitted(width, height):
        value = {"pages": [{"page_index": 0, "physical_page": 1, "bbox": [0, 0, width, height]}], "warnings": [],
                 "blocks": [{"page_index": 0, "bbox": [10, 20, 30, 40]}]}
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(bundle, "structure_id", lambda _: "made-up")
            bundle._calibrate(value, pdfs.rotated)
        return value["pages"][0], value["blocks"][0]

    page, block = fitted(1000, 600)  # twice the size of the page as shown
    assert (page["pdf_display_bbox"], page["pdf_rotation"], page["overlay_status"]) == (
        [0, 0, 500, 300], 90, "CALIBRATED_DISPLAY_POINTS")
    assert block["pdf_display_bbox"] == pytest.approx([5, 10, 15, 20])
    page, block = fitted(600, 1000)  # the other way round: no position is claimed
    assert page["overlay_status"] == "PAGE_ONLY" and "pdf_display_bbox" not in block


def test_marker_is_not_started_for_a_locked_pdf(pdfs, tmp_path):
    session = object.__new__(marker_runtime.MarkerSession)
    with pytest.raises(ValueError, match="MARKER_PDF_UNSUPPORTED"):
        session.convert(pdfs.locked, tmp_path / "out")


def test_page_text_stands_in_when_the_converter_returns_none(pdfs, monkeypatch):
    from memorive.documents.processing.engines.pymupdf_engine import PymupdfLightEngine
    monkeypatch.setattr(PymupdfLightEngine, "convert", lambda self, raw: ("", SimpleNamespace(warnings=[])))
    payload = adapters._pdf_adapter(SimpleNamespace(path=pdfs.plain))
    assert payload.selection_status == "fallback_selected"
    assert [line for line in payload.text.splitlines() if line] == [
        "<!-- memorive:page:1 -->", "Growth of strain K12.",
        "<!-- memorive:page:2 -->", "Second page.", "With two lines."]


# ── one way in ──────────────────────────────────────────────────────────────────────────────────────

def test_the_installers_check_reads_its_own_page(tmp_path):
    from install_health import HEALTH_PDF
    path = tmp_path / "health.pdf"
    path.write_bytes(HEALTH_PDF)
    with open_pdf(path) as pdf:
        assert pdf.page_count == 1 and "Memorive offline health" in pdf.text(1)


def test_a_pdf_is_opened_from_a_path_or_from_bytes(pdfs):
    for source in (pdfs.plain, str(pdfs.plain), pdfs.plain.read_bytes()):
        with open_pdf(source) as pdf:
            assert (pdf.page_count, pdf.is_pdf, pdf.locked) == (2, True, False)
            assert [pdf.text(1), pdf.has_pictures(1)] == ["Growth of strain K12.\n", False]
    with open_pdf(pdfs.locked) as pdf:
        assert pdf.locked
    with open_pdf(pdfs.rotated) as pdf:
        box = pdf.box(1)
        assert (box.width, box.height, box.rotation, box.unrotated) == (500, 300, 90, (0, 0, 300, 500))
    with open_pdf(pdfs.figure) as pdf:
        assert pdf.has_pictures(1) and pdf.text_lines(1) == [(1, ["Fig. 1"])]
        assert size_of(pdf.png(1, dpi=72)) == (595, 842) == size_of(pdf.png(1))


def test_only_the_reader_and_the_conversion_engines_import_the_pdf_library():
    """A part that only reads a PDF goes through memorive.platform.pdf, so that the library can be changed there."""
    desktop = Path(__file__).resolve().parents[1]
    engines = desktop / "source/memorive/documents/processing/engines"
    importing = {path for folder in ("source", "product") for path in (desktop / folder).rglob("*.py")
                 if re.search(r"^\s*(import|from) (pymupdf|fitz)", path.read_text(encoding="utf-8"), re.M)}
    assert {path for path in importing if path.parent != engines} == {desktop / "source/memorive/platform/pdf/reader.py"}

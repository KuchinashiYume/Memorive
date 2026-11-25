"""Memorive-PDF, the program of its own that converts what PDFium cannot (engines/pdf_component.py): when it is asked, what
becomes of its answer, and what is left without it. Most tests put a small script in its place; the last ones start the
real one (memorive_pdf/ at the top of the repository).
"""
from __future__ import annotations

import ast
import hashlib
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import pytest

from memorive.documents.processing.engines import get_engine, isolated_pdf, pdf_component
from memorive.documents.processing.errors import EngineNotAvailable
from memorive.documents.processing.types import IngestMeta, RawObject
from memorive.models.calls.ledger import ExecutionControlSignal, execution_control
from memorive.platform.pdf import PdfUnreadable
from memorive.platform.pdf.glyphs import Glyphs
from memorive.platform.windows_paths import windows_io_path
from tests.modules.document_processing.made_pdf import text_pdf

REPOSITORY = Path(__file__).resolve().parents[4]
COMPONENT = REPOSITORY / "memorive_pdf" / "source"
LINE = "The contact angle of every sample was measured three times."
GOOD = {"format": 1, "status": "PASS", "markdown": "<!-- memorive:page:1 -->\n\nfrom the component\n",
        "report": {"engine_version": "9", "pages_total": 1, "warnings": ["its own"],
                   "page_details": [{"page_number": 1, "method": "MADE_UP", "requires_page_ocr": True}]}}
ANSWER = "import json, sys\nopen(sys.argv[3], 'w', encoding='utf-8').write({text!r})\n"


def raw(path):
    return RawObject(path=path, meta=IngestMeta(source=str(path), imported_at="2026-01-01T00:00:00+00:00", data_ownership="self",
                                                doc_type="literature", original_format="pdf"))


@pytest.fixture(autouse=True)
def local(tmp_path, monkeypatch):
    """The account's LOCALAPPDATA: nothing there at first."""
    monkeypatch.setattr(pdf_component, "known_folder", lambda name: tmp_path / "local")
    return tmp_path / "local"


@pytest.fixture
def put(local, tmp_path):
    """Put a program in Memorive-PDF's place: a script, started with convert, the request and the answer file."""
    def put(script, form=pdf_component.FORMAT):
        program = tmp_path / "Memorive PDF" / "program.py"
        program.parent.mkdir(exist_ok=True)
        program.write_text(script, encoding="utf-8")
        record = local / "Memorive-PDF" / "program.json"
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps({"format": form, "version": "2.00", "command": [sys.executable, str(program)]}), encoding="utf-8")
        return program
    return put


@pytest.fixture
def paper(tmp_path, monkeypatch):
    """A paper in old fonts that PDFium alone cannot read."""
    monkeypatch.setattr(Glyphs, "old_font_family", lambda self: "YMath fonts")
    return text_pdf(tmp_path / "paper.pdf", LINE)


@pytest.fixture
def unreadable(tmp_path):
    path = tmp_path / "broken.pdf"
    path.write_bytes(b"%PDF-1.7 and nothing more")
    return path


def convert(path):
    return get_engine("pypdfium2").convert_in_process(raw(path))


def by_pdfium(path):
    markdown, report = convert(path)
    assert report.engine == "pypdfium2" and LINE in markdown
    return [warning for warning in report.warnings if "YMath" in warning]


# ---- it is there

def test_a_paper_in_old_fonts_is_converted_by_it(put, paper):
    put(ANSWER.format(text=json.dumps(GOOD)))
    markdown, report = convert(paper)
    assert markdown == GOOD["markdown"]
    assert (report.engine, report.engine_version, report.pages_total) == ("pymupdf4llm", "9", 1)
    assert report.warnings == ["这篇用了旧字体（YMath fonts），由 Memorive-PDF 转换", "its own"]
    assert report.page_details == GOOD["report"]["page_details"] and report.complete


def test_a_file_pdfium_cannot_open_is_converted_by_it(put, unreadable):
    put(ANSWER.format(text=json.dumps(GOOD)))
    markdown, report = convert(unreadable)
    assert markdown == GOOD["markdown"] and report.warnings[0].startswith("PDFium 打不开这个文件")


def test_it_is_not_asked_about_other_papers(put, tmp_path):
    asked = tmp_path / "asked"
    put(f"open({str(asked)!r}, 'w')")
    _, report = convert(text_pdf(tmp_path / "plain.pdf", LINE))
    assert report.engine == "pypdfium2" and not asked.exists()


def test_it_gets_the_path_and_the_hash_and_none_of_the_apps_python_settings(put, tmp_path, monkeypatch):
    kept = tmp_path / "kept.json"
    put("import json, os, shutil, sys\n"
        f"json.dump([json.load(open(sys.argv[2], encoding='utf-8')), [n for n in os.environ if n.startswith('PYTHON')]], open({str(kept)!r}, 'w'))\n"
        f"open(sys.argv[3], 'w', encoding='utf-8').write({json.dumps(GOOD)!r})\n")
    deep = tmp_path.joinpath(*["a folder with a long name"] * 10, "paper.pdf")
    windows_io_path(deep.parent).mkdir(parents=True)
    windows_io_path(deep).write_bytes(text_pdf(tmp_path / "paper.pdf", LINE).read_bytes())
    monkeypatch.setattr(Glyphs, "old_font_family", lambda self: "YMath fonts")
    monkeypatch.setenv("PYTHONPATH", "elsewhere")
    assert convert(deep)[0] == GOOD["markdown"] and len(str(deep)) > 260
    asked, python = json.loads(kept.read_text())
    source = Path(asked["source"])
    assert asked["format"] == pdf_component.FORMAT and hashlib.sha256(source.read_bytes()).hexdigest() == asked["source_sha256"]
    assert source == windows_io_path(deep) and python == []


def test_the_engine_can_be_chosen_by_its_old_name(put, paper):
    with pytest.raises(EngineNotAvailable, match="没有 Memorive-PDF"):
        get_engine("pymupdf4llm").convert(raw(paper))
    put(ANSWER.format(text=json.dumps(GOOD)))
    assert get_engine("pymupdf4llm").convert(raw(paper))[0] == GOOD["markdown"]


# ---- it is not there

def test_without_it_the_paper_is_read_with_gaps_and_nothing_is_said(paper, unreadable):
    assert by_pdfium(paper) == []
    with pytest.raises(PdfUnreadable):
        convert(unreadable)


@pytest.mark.parametrize("change", [
    lambda program, record: program.unlink(),                     # its folder was deleted or moved
    lambda program, record: record.write_text("{", encoding="utf-8"),
    lambda program, record: record.write_text('{"format": 1}', encoding="utf-8"),
    lambda program, record: record.write_text('{"format": 1, "version": "2.00", "command": []}', encoding="utf-8")],
    ids=["gone", "damaged record", "half a record", "nothing to start"])
def test_a_record_that_leads_nowhere_is_as_none(put, local, paper, change):
    change(put(ANSWER.format(text=json.dumps(GOOD))), local / "Memorive-PDF" / "program.json")
    assert by_pdfium(paper) == []


def test_one_of_another_format_is_not_started(put, paper, unreadable, tmp_path):
    asked = tmp_path / "asked"
    put(f"open({str(asked)!r}, 'w')", form=pdf_component.FORMAT + 1)
    [said] = by_pdfium(paper)
    assert "2.00 和这一版 Memorive 配不上，用 PDFium 的结果" in said and not asked.exists()
    with pytest.raises(PdfUnreadable, match="配不上"):
        convert(unreadable)


# ---- it fails

@pytest.mark.parametrize("script, why", [
    ("raise SystemExit(3)", "没有给出结果，退出码 3"),
    (ANSWER.format(text=json.dumps({"format": 1, "status": "ERROR", "error_type": "RuntimeError", "error_message": "refused"})), "RuntimeError: refused"),
    (ANSWER.format(text=json.dumps(GOOD)[:60]), "没有给出结果，退出码 0"),
    (ANSWER.format(text="[]"), "没有给出结果"),
    (ANSWER.format(text=json.dumps({"format": 1, "status": "PASS"})), "没有给出结果")],
    ids=["crash", "an error", "half an answer", "another answer", "no text"])
def test_when_it_fails_pdfium_stays_and_the_report_says_so(put, paper, unreadable, script, why):
    put(script)
    [said] = by_pdfium(paper)
    assert said.startswith("这篇用了旧字体（YMath fonts）；Memorive-PDF 没有转换成功") and why in said and said.endswith("用 PDFium 的结果")
    with pytest.raises(PdfUnreadable, match="Memorive-PDF 没有转换成功"):
        convert(unreadable)


def test_when_it_cannot_be_started_pdfium_stays(put, local, paper, tmp_path):
    program = tmp_path / "Memorive-PDF.exe"
    program.write_bytes(b"no program")
    put("")
    record = local / "Memorive-PDF" / "program.json"
    record.write_text(json.dumps({"format": 1, "version": "2.00", "command": [str(program)]}), encoding="utf-8")
    assert "启动不了" in by_pdfium(paper)[0]


# ---- it is stopped

def waits(note):
    """A program that says who it is, then works for a minute."""
    return f"import os, time\nopen({str(note)!r}, 'w').write(str(os.getpid()))\ntime.sleep(60)\n"


def has_ended(note):
    import ctypes
    number = int(note.read_text())
    handle = ctypes.windll.kernel32.OpenProcess(0x1000, False, number)      # what can still be asked about a process
    if not handle:
        return True
    code = ctypes.c_ulong()
    ctypes.windll.kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
    ctypes.windll.kernel32.CloseHandle(handle)
    return code.value != 259


def stop_once(note):
    def interrupt():
        if note.is_file() and note.read_text():
            raise ExecutionControlSignal("CANCEL_REQUESTED")
    return interrupt


def test_stopping_the_task_stops_it(put, paper, tmp_path):
    note = tmp_path / "pid"
    put(waits(note))
    started = time.monotonic()
    with pytest.raises(ExecutionControlSignal), execution_control(lambda: None, interrupt=stop_once(note)):
        convert(paper)
    assert has_ended(note) and time.monotonic() - started < 30


def test_stopping_the_task_stops_it_inside_the_conversions_own_process(put, paper, local, tmp_path, monkeypatch):
    """On the desktop the conversion runs in a process of its own, which starts Memorive-PDF."""
    note, temp = tmp_path / "pid", tmp_path / "temp"
    put(waits(note))
    temp.mkdir()
    monkeypatch.setattr(tempfile, "tempdir", str(temp))
    child = ("from pathlib import Path\n"
             "from memorive.documents.processing.engines import get_engine, pdf_component\n"
             "from memorive.documents.processing.types import IngestMeta, RawObject\n"
             "from memorive.platform.pdf.glyphs import Glyphs\n"
             f"pdf_component.known_folder = lambda name: Path({str(local)!r})\n"
             "Glyphs.old_font_family = lambda self: 'YMath fonts'\n"
             f"get_engine('pypdfium2').convert_in_process(RawObject(Path({str(paper)!r}), IngestMeta('', '', 'self', 'literature', 'pdf')))\n")
    monkeypatch.setattr(isolated_pdf, "_command", lambda request, response: [sys.executable, "-c", child])
    with pytest.raises(ExecutionControlSignal), execution_control(lambda: None, interrupt=stop_once(note)):
        isolated_pdf.convert_isolated(raw(paper), "pypdfium2")
    assert has_ended(note)
    assert list(temp.iterdir()) == []           # the request says where the paper is


# ---- the real one

def test_both_sides_agree():
    names = {node.targets[0].id: ast.literal_eval(node.value)
             for node in ast.parse((COMPONENT / "memorive_pdf" / "__init__.py").read_text(encoding="utf-8")).body
             if isinstance(node, ast.Assign)}
    release = json.loads((REPOSITORY / "memorive_desktop/product/desktop/update_release.json").read_text(encoding="utf-8"))
    assert names == {"VERSION": release["release_version"], "FORMAT": pdf_component.FORMAT}


def test_the_program_that_was_opened_once_converts(local, paper, tmp_path, unreadable):
    pytest.importorskip("pymupdf4llm")          # Memorive-PDF's, not among the app's packages
    subprocess.run([sys.executable, "-c", "import sys\nfrom pathlib import Path\n"
                    f"sys.path.insert(0, {str(COMPONENT)!r})\nfrom memorive_pdf import place\n"
                    f"place.register(Path({str(local / 'Memorive-PDF')!r}))"], check=True)
    markdown, report = convert(paper)
    assert LINE in markdown and report.engine == "pymupdf4llm"
    assert report.warnings[0].endswith("由 Memorive-PDF 转换") and report.engine_version
    with pytest.raises(PdfUnreadable, match="Memorive-PDF 没有转换成功") as refused:
        convert(unreadable)
    assert "broken.pdf" in str(refused.value) and str(tmp_path) not in str(refused.value).replace("\\\\", "\\")

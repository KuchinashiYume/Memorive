"""The program itself: telling Memorive where it is, and converting a PDF by a request file."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest

from memorive_pdf import FORMAT, VERSION, place

PROGRAM = Path(__file__).resolve().parents[1] / "source" / "program.py"


@pytest.fixture
def paper(tmp_path):
    with pymupdf.open() as document:
        for text in ("The first page.", "The second page."):
            document.new_page().insert_text((72, 72), text)
        document.save(tmp_path / "paper.pdf")
    return tmp_path / "paper.pdf"


def run(*args):
    return subprocess.run([sys.executable, str(PROGRAM), *map(str, args)], capture_output=True, timeout=100).returncode


def ask(source, **changed):
    request, response = source.parent / "request.json", source.parent / "response.json"
    asked = {"format": FORMAT, "source": str(source), "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest()}
    request.write_text(json.dumps({**asked, **changed}), encoding="utf-8")
    code = run("convert", request, response)
    return code, json.loads(response.read_text(encoding="utf-8"))


def test_a_pdf_becomes_markdown_with_its_pages(paper):
    code, answer = ask(paper)
    assert code == 0 and (answer["format"], answer["status"]) == (FORMAT, "PASS")
    assert answer["markdown"].split() == ["<!--", "memorive:page:1", "-->", "The", "first", "page.",
                                          "<!--", "memorive:page:2", "-->", "The", "second", "page."]
    assert answer["report"]["pages_total"] == 2 and answer["report"]["engine_version"]
    assert answer["report"]["warnings"] and answer["report"]["page_details"] == []


@pytest.mark.parametrize("changed, why", [({"format": FORMAT + 1}, "FORMAT"), ({"source_sha256": "0" * 64}, "SOURCE_CHANGED")])
def test_a_request_it_does_not_take(paper, changed, why):
    code, answer = ask(paper, **changed)
    assert code == 1 and (answer["status"], answer["error_message"]) == ("ERROR", why) and "markdown" not in answer


def test_an_error_names_the_pdf_without_its_folder(tmp_path):
    broken = tmp_path / "broken.pdf"
    broken.write_bytes(b"%PDF-1.7 and nothing more")
    code, answer = ask(broken)
    assert code == 1 and "broken.pdf" in answer["error_message"]
    assert tmp_path.name not in answer["error_message"]


def test_an_answer_is_never_written_over(paper):
    ask(paper)
    before = (paper.parent / "response.json").read_bytes()
    assert run("convert", paper.parent / "request.json", paper.parent / "response.json") == 1
    assert (paper.parent / "response.json").read_bytes() == before


def test_other_arguments_do_nothing():
    assert run("paper.pdf") == 2


def test_memorive_is_told_where_the_program_is(tmp_path):
    folder = tmp_path / "Memorive-PDF"
    for _ in range(2):      # opened again after a move
        place.register(folder)
    record = json.loads((folder / "program.json").read_text(encoding="utf-8"))
    assert record == {"format": FORMAT, "version": VERSION, "command": [sys.executable, str(PROGRAM)]}
    assert [path.name for path in folder.iterdir()] == ["program.json"]


@pytest.mark.parametrize("error", [None, OSError("no room")])
def test_the_window_says_what_happened(tmp_path, monkeypatch, error):
    shown = []

    def register(folder):
        if error:
            raise error

    monkeypatch.setattr(place, "record_folder", lambda: tmp_path)
    monkeypatch.setattr(place, "register", register)
    monkeypatch.setattr(place, "_show", lambda text, icon: shown.append((text, icon)))
    assert place.register_and_say() == (1 if error else 0)
    [(text, icon)] = shown
    assert ("no room" if error else str(PROGRAM.parent)) in text and icon == (place._ERROR if error else place._INFORMATION)


def test_every_language_has_both_texts():
    for done, failed in place._TEXTS.values():
        assert "F" in done.format(version="2.00", folder="F") and "E" in failed.format(error="E")

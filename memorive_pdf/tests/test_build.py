"""What a release of Memorive-PDF is built from."""
from __future__ import annotations

import hashlib
import importlib.metadata
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
import build_component  # noqa: E402


def test_the_source_is_this_folder_with_the_tables():
    files = build_component.own_files()
    assert {"LICENSE", "README.md", "build_component.py", "requirements.lock", "upstream.json", "source/program.py",
            "source/memorive_pdf/conversion.py", "tests/test_build.py"} <= set(files)
    for name in build_component.TABLES:
        path = files[f"source/memorive_pdf/tables/{name}"]
        assert path.name == name and path.is_file()


def test_a_file_that_the_checkout_does_not_list_is_not_published(tmp_path, monkeypatch):
    folder = tmp_path / "memorive_pdf"
    folder.mkdir()
    (folder / "README.md").write_text("listed")
    (folder / "notes.txt").write_text("my own")
    monkeypatch.setattr(build_component, "HERE", folder)
    assert "notes.txt" in build_component.own_files()           # outside a checkout: what was unpacked
    (tmp_path / "SOURCE_REVIEW_MANIFEST.json").write_text(json.dumps({"files": [{"path": "memorive_pdf/README.md"}, {"path": "LICENSE"}]}))
    assert "README.md" in build_component.own_files() and "notes.txt" not in build_component.own_files()


def test_the_archives_must_be_those_that_are_named(tmp_path, monkeypatch):
    monkeypatch.setattr(build_component, "HERE", tmp_path)
    row = {"component": "made up", "version": "1", "file": "made.tar.gz", "url": "https://example.org/made.tar.gz",
           "sha256": hashlib.sha256(b"the archive").hexdigest()}
    (tmp_path / "upstream.json").write_text(json.dumps([row]))
    with pytest.raises(SystemExit, match="made.tar.gz"):
        build_component.upstream_sources(tmp_path)
    (tmp_path / "made.tar.gz").write_bytes(b"another archive")
    with pytest.raises(SystemExit, match="made.tar.gz"):
        build_component.upstream_sources(tmp_path)
    (tmp_path / "made.tar.gz").write_bytes(b"the archive")
    assert build_component.upstream_sources(tmp_path) == [tmp_path / "made.tar.gz"]


@pytest.mark.parametrize("installed, named", [
    ({"PyMuPDF": "1.28.2", "pip": "26.1"}, None), ({"pymupdf": "1.28.1"}, "pymupdf"),
    ({"pymupdf": "1.28.2", "other": "1"}, "other"), ({}, "pymupdf")], ids=["the same", "another version", "one more", "missing"])
def test_the_packages_must_be_those_of_the_lock(tmp_path, monkeypatch, installed, named):
    monkeypatch.setattr(build_component, "HERE", tmp_path)
    (tmp_path / "requirements.lock").write_text("# made up\npymupdf==1.28.2\n")
    monkeypatch.setattr(importlib.metadata, "distributions",
                        lambda: [SimpleNamespace(metadata={"Name": name}, version=version) for name, version in installed.items()])
    if named is None:
        build_component.check_packages()
    else:
        with pytest.raises(SystemExit, match=named):
            build_component.check_packages()


def test_the_lock_and_the_list_name_the_same_versions():
    lock = dict(line.split("==") for line in (HERE / "requirements.lock").read_text(encoding="utf-8").splitlines() if "==" in line)
    upstream = {row["component"].lower(): row["version"] for row in json.loads((HERE / "upstream.json").read_text(encoding="utf-8"))}
    assert upstream == {**{name: lock[name] for name in ("pymupdf", "pymupdf4llm", "pymupdf-layout")}, "mupdf": lock["pymupdf"]}

"""The compiled modules of the packaged program: made by the build, taken by the packages, read by the program."""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

DESKTOP = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(DESKTOP / "tools"), str(DESKTOP / "installer" / "windows")]

import build_installer  # noqa: E402
import build_memorive  # noqa: E402
import build_update_packages  # noqa: E402
import package_notices  # noqa: E402

# What a process of the packaged program does: app.py sets up the imports, then a module is read from a file.
PROGRAM = """
import json, sys
from pathlib import Path
sys.frozen = True
sys.dont_write_bytecode = True
sys.path.append(sys.argv[2])
from app_files import configure_resource_imports
configure_resource_imports(Path(sys.argv[1]))
compiled = []
sys.addaudithook(lambda event, args: compiled.append(str(args[1])) if event == "compile" else None)
import memorive.thing
print(json.dumps({"value": memorive.thing.VALUE, "compiled": [p for p in compiled if "memorive" in p]}))
"""


@pytest.fixture
def package(tmp_path):
    source = tmp_path / "package" / "source"
    (source / "memorive").mkdir(parents=True)
    (source / "memorive" / "__init__.py").write_text("", encoding="utf-8")
    (source / "memorive" / "thing.py").write_text("VALUE = 1\n", encoding="utf-8")
    (source / "exam_pack").mkdir()
    (source / "exam_pack" / "scoring.py").write_text("SCORE = 1\n", encoding="utf-8")
    build_memorive.compile_modules(source)
    return tmp_path / "package"


def start(package):
    done = subprocess.run([sys.executable, "-X", "utf8", "-c", PROGRAM, str(package), str(DESKTOP / "product" / "desktop")],
                          capture_output=True, text=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_the_setup_and_the_updates_take_the_compiled_modules(package):
    names = sorted(path.relative_to(package).as_posix() for path in package.rglob("*") if path.is_file())
    assert sum(name.endswith(".pyc") for name in names) == 2
    for name in names:
        build_installer.safe("app/" + name)
        build_update_packages.relative(name)


def test_the_program_reads_the_compiled_modules(package):
    assert start(package) == {"value": 1, "compiled": []}


def test_a_changed_module_is_compiled_again(package):
    path = package / "source" / "memorive" / "thing.py"
    path.write_text("VALUE = 2\n", encoding="utf-8")
    assert start(package) == {"value": 2, "compiled": [str(path)]}


def test_only_the_modules_of_the_program_are_compiled(package):
    assert [path.name for path in (package / "source" / "exam_pack").iterdir()] == ["scoring.py"]


@pytest.mark.parametrize("name", ["pymupdf", "pymupdf4llm-1", "PyMuPDF-1", "pymupdf_layout-1", "mupdfcpp64", "_mupdf", "fitz"])
def test_pymupdf_in_the_package_stops_the_build(name):
    """It is under the AGPL and belongs to Memorive-PDF."""
    with pytest.raises(ValueError, match="PYMUPDF_IN_PACKAGE"):
        build_memorive.check_without_pymupdf(["memorive", name])
    build_memorive.check_without_pymupdf(["memorive", "pypdfium2", "integrations", "fitzgerald"])


def test_the_locks_of_the_program_name_no_pymupdf():
    for lock in ("requirements-build.lock", "source/requirements.lock", "source/requirements.txt"):
        assert "pymupdf" not in (DESKTOP / lock).read_text(encoding="utf-8").lower()


def test_the_notices_of_a_package_lead_nowhere_else():
    """What is for the people who publish Memorive stays in the repository; what comes along links to what comes along."""
    files = {name.as_posix(): path for path, name in package_notices.members(DESKTOP / "release_materials")}
    assert {"LICENSE", "LICENSING.md", "THIRD_PARTY_NOTICES.md", "ASSET_NOTICE.md", "INSTALL.md", "EXAM_PACKS.md"} <= set(files)
    assert not {"BUILDING.md", "PUBLISHING.md", "RELEASE_CHECKS.md", "RELEASE_NOTES.md", "RELEASE_PREPARATION.md"} & set(files)
    for name, path in files.items():
        if name.endswith(".md") and "/" not in name:
            for link in re.findall(r"\]\(([^)#:]+)\)", path.read_text("utf-8")):
                assert link in files or (link.endswith("/") and any(f.startswith(link) for f in files)), (name, link)


def test_the_license_indexes_point_at_what_comes_along():
    """The indexes in notices name files that come along, and the source indexes are of the inventory beside them."""
    folder = DESKTOP / "release_materials"
    inventory = folder / "dependency-inventory.json"
    for row in json.loads((folder / "supplemental-license-index.json").read_text("utf-8"))["records"]:
        assert (folder / row["path"]).is_file(), row["path"]
    for component in json.loads(inventory.read_text("utf-8"))["components"]:
        for row in component["license_files"]:
            assert not row["path"].endswith(".py") and (folder / row["path"]).is_file(), row["path"]
    digest = hashlib.sha256(inventory.read_bytes()).hexdigest()
    for name in ("source-evidence.json", "full-dependency-source-index.json"):
        assert json.loads((folder / name).read_text("utf-8"))["inventory_sha256"] == digest, name


def test_the_exam_packs_go_where_the_program_looks_for_them(tmp_path, monkeypatch):
    packs, stage = tmp_path / "packs", tmp_path / "stage"
    (packs / "assets/a/v1").mkdir(parents=True)
    (packs / "assets/a/v1/form.json").write_bytes(b"{}")
    row = {"path": "a/v1/form.json", "bytes": 2, "sha256": build_memorive.digest(packs / "assets/a/v1/form.json")}
    (packs / "exam-packs.json").write_text(json.dumps({"files": [row]}), encoding="utf-8")
    assert build_memorive.add_exam_packs(packs, stage)["files"] == 1

    from memorive.exams import resources
    monkeypatch.setattr(sys, "_MEIPASS", str(stage), raising=False)
    assert (resources.local_assets_root() / "a/v1/form.json").read_bytes() == b"{}"
    build_installer.safe("memorive_model_evaluation/assets/a/v1/form.json")

    (packs / "assets/a/v1/form.json").write_bytes(b"[]")
    with pytest.raises(ValueError, match="BUILD_INPUT_CHANGED"):
        build_memorive.add_exam_packs(packs, tmp_path / "changed")
    (packs / "assets/a/v1/more.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="EXAM_PACKS_DIFFER_FROM_THEIR_LIST"):
        build_memorive.add_exam_packs(packs, tmp_path / "more")

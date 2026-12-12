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


def test_the_help_goes_into_the_package_once():
    """At help/, where the packaged program reads it; the copy under product/desktop/help/ stays out (build_memorive)."""
    manifest = json.loads((DESKTOP / "SOURCE_MANIFEST.json").read_text(encoding="utf-8"))["files"]
    resources = json.loads((DESKTOP / "BUILD_RESOURCES.json").read_text(encoding="utf-8"))["files"]
    staged = build_memorive.staged_rows(manifest, resources)
    help_files = [row for row in manifest if row["path"].startswith("product/desktop/help/")]
    assert help_files and not any(row["path"].startswith("product/desktop/help/") for row in staged)
    aliases = build_memorive.ALIASES
    assert {row["path"] for row in staged}.isdisjoint(aliases)
    assert len(staged) == len(manifest) - len(help_files) - sum(
        row["path"] in build_memorive.EXCLUDE or row["path"] in aliases for row in manifest)
    packaged = [r["destination"] for r in resources if build_memorive.bundled_resource(r["destination"])]
    assert not any(name.endswith(".pdf") for name in packaged if name.startswith("help/"))
    assert all("help/" + lang + "/index.html" in packaged for lang in ("en-US", "zh-CN", "ja-JP"))
    for name in aliases.values():
        assert packaged.count(name) == 1
        with pytest.raises(ValueError, match="UI_NOT_IN_BUILD_RESOURCES"):
            build_memorive.staged_rows(manifest, [r for r in resources if r["destination"] != name])
    missing = [dict(row, destination="help/x/" + row["destination"]) if row["destination"] == "help/en-US/manual.md" else row
               for row in resources]
    with pytest.raises(ValueError, match="HELP_NOT_IN_BUILD_RESOURCES:product/desktop/help/en-US/manual.md"):
        build_memorive.staged_rows(manifest, missing)


def test_the_contract_documents_of_the_repository_stay_out_of_the_package():
    """contracts/Discovery_文献发现 is kept in the repository as published (historical_names.json); the packaged
    program reads none of it, and some of its texts name the drive folders of the time they were written."""
    resources = json.loads((DESKTOP / "BUILD_RESOURCES.json").read_text(encoding="utf-8"))["files"]
    assert not [row for row in resources if row["source"].startswith("contracts/") or row["destination"].startswith("source/contracts/")]
    assert any((DESKTOP.parent / "contracts").rglob("*.json"))


def test_the_update_engine_is_compiled_once_for_each_role_under_its_own_name(tmp_path, monkeypatch):
    """Windows shows a file's original name and description (task manager, its properties, the prompt before it
    runs); csc takes them from the output name and AssemblyTitle. Setup, the launcher and the updater were one file
    copied, so all three said Memorive.Update.exe."""
    import build_update_helper
    toolchain = tmp_path / "toolchain"
    toolchain.mkdir()
    (toolchain / "toolchain-source.json").write_text(json.dumps({"files": []}), encoding="utf-8")
    seen = []

    def csc(command, **kwargs):
        out = next(part[len("/out:"):] for part in command if part.startswith("/out:"))
        title = re.search(r'AssemblyTitle\("([^"]+)"\)', Path(command[-1]).read_text(encoding="utf-8")).group(1)
        assert command.index("/out:" + out) < command.index(command[-1]) and command[-1].endswith(".metadata.cs")
        Path(out).write_bytes(title.encode())
        seen.append((Path(out).name, title))
        return subprocess.CompletedProcess(command, 0, "", "")

    monkeypatch.setattr(build_update_helper.subprocess, "run", csc)
    receipt = build_update_helper.compile_engine(DESKTOP, toolchain, tmp_path / "native", setup_name="Memorive-Setup-2.00-x64.exe")
    assert seen == [("Memorive.Update.exe", "Memorive Update"), ("Memorive.Launcher.exe", "Memorive Launcher"),
                    ("Memorive-Setup-2.00-x64.exe", "Memorive Setup")]
    assert receipt["launcher_sha256"] != receipt["helper_sha256"]


def test_optional_vectors_require_the_matching_complete_companion(tmp_path):
    import vector_package
    from zipfile import ZipFile
    sys.path.insert(0, str(DESKTOP / "source"))
    try:
        from memorive.documents.processing.vector_component import matches
    finally:
        sys.path.pop(0)

    internal = tmp_path / "dist/Memorive/_internal"
    for name in (*vector_package.MODULES, "shared"):
        (internal / name).mkdir(parents=True)
        (internal / name / "__init__.py").write_text(name, encoding="utf8")
    receipt = vector_package.split_runtime(tmp_path, "test")
    manifest = internal / "vector-files.json"
    folder = internal.parent / "Memorive-vectors"
    assert not matches(folder, manifest)
    assert (internal / "shared").is_dir() and not (internal / "chromadb").exists()
    with ZipFile(tmp_path / receipt["archive"]) as package:
        package.extractall(internal.parent)
    assert matches(folder, manifest)
    client = folder / "chromadb/__init__.py"
    client.write_bytes(b"wrong")
    assert not matches(folder, manifest)
    client.unlink()
    assert not matches(folder, manifest)


@pytest.mark.parametrize("relative", ["Memorive.exe", "versions/current/app/Memorive.exe"])
def test_vector_companion_lives_next_to_the_visible_launcher(tmp_path, monkeypatch, relative):
    monkeypatch.syspath_prepend(str(DESKTOP / "source"))
    monkeypatch.syspath_prepend(str(DESKTOP / "product/desktop"))
    from memorive.documents.processing import vector_component
    component = tmp_path / "Memorive-vectors"
    component.mkdir()
    (component / "sample").write_bytes(b"data")
    internal = tmp_path / relative
    internal = internal.parent / "_internal"
    internal.mkdir(parents=True)
    (internal / "vector-files.json").write_text(json.dumps({"sample": hashlib.sha256(b"data").hexdigest()}))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / relative))
    monkeypatch.setattr(sys, "_MEIPASS", str(internal), raising=False)
    vector_component.available.cache_clear()
    try:
        assert vector_component.available()
        assert sys.path[-1] == str(component)
    finally:
        vector_component.available.cache_clear()

"""Build the files of a release of Memorive-PDF.

    python memorive_pdf/build_component.py --output <new folder> --upstream <folder with the archives of upstream.json>

  Memorive-PDF-<version>-x64.zip       the program, in a folder Memorive-PDF
  Memorive-PDF-<version>-source.zip    this folder with the tables of old fonts, and the sources of PyMuPDF,
                                       PyMuPDF4LLM, PyMuPDF-Layout and MuPDF: what the AGPL asks for
  SHA256SUMS.txt

Run it with a Python 3.13 whose packages are those of requirements.lock, no more. Nothing is downloaded.
"""
import argparse
import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
TABLES = ("old_font_tables.py", "old_type1_tables.py")
SPEC = '''
import os
from pathlib import Path
from PyInstaller.utils.hooks import collect_all, copy_metadata
datas, binaries, hidden = [], [], ["memorive_pdf.tables.old_font_tables", "memorive_pdf.tables.old_type1_tables"]
for package in ("pymupdf", "pymupdf4llm"):
    found = collect_all(package)
    datas += found[0]
    binaries += found[1]
    hidden += found[2]
for name in ("pymupdf", "pymupdf4llm", "pymupdf-layout"):
    datas += copy_metadata(name)
a = Analysis([{program!r}], pathex=[{stage!r}], datas=datas, binaries=binaries, hiddenimports=hidden,
             excludes=["tkinter", "pytest"])
# The Visual C++ runtime of Windows is a prerequisite of Memorive and not ours to pass on.
system = Path(os.environ["WINDIR"]) / "System32"
a.binaries = [item for item in a.binaries if not (Path(item[1]).parent.resolve() == system.resolve()
                                                  and Path(item[1]).name.lower().startswith("msvcp140"))]
a.datas = [item for item in a.datas if not item[0].endswith("direct_url.json")]   # a path of the build computer
exe = EXE(PYZ(a.pure), a.scripts, [], exclude_binaries=True, name="Memorive-PDF", console=False, upx=False, icon="NONE",
          version={version!r})
COLLECT(exe, a.binaries, a.datas, name="Memorive-PDF", upx=False)
'''
VERSION_FILE = '''VSVersionInfo(ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}), kids=[
    StringFileInfo([StringTable("040904B0", [StringStruct("FileDescription", "Memorive-PDF"),
        StringStruct("ProductName", "Memorive-PDF"), StringStruct("FileVersion", {version!r}),
        StringStruct("ProductVersion", {version!r}), StringStruct("LegalCopyright", "GNU AGPL 3.0"),
        StringStruct("OriginalFilename", "Memorive-PDF.exe")])]),
    VarFileInfo([VarStruct("Translation", [1033, 1200])])])'''


def normal(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def digest(path):
    with open(path, "rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def check_packages():
    """The packages of this Python are those of the lock."""
    lines = [line for line in (HERE / "requirements.lock").read_text(encoding="utf-8").splitlines() if "==" in line]
    wanted = {normal(line.split("==")[0]): line.split("==")[1] for line in lines}
    installed = {normal(found.metadata["Name"]): found.version for found in importlib.metadata.distributions()}
    installed.pop("pip", None)
    if installed != wanted:
        names = sorted(name for name in {*wanted, *installed} if wanted.get(name) != installed.get(name))
        raise SystemExit("The packages of this Python differ from requirements.lock: " + ", ".join(names))


def upstream_sources(folder):
    """The archives of upstream.json in a folder, by their hashes."""
    found = []
    for row in json.loads((HERE / "upstream.json").read_text(encoding="utf-8")):
        path = folder / row["file"]
        if not path.is_file() or digest(path) != row["sha256"]:
            raise SystemExit(f"Not the archive of upstream.json: {path} ({row['url']})")
        found.append(path)
    return found


def own_files():
    """This folder's files, and the tables of old fonts in the place they have outside a checkout. In a checkout only
    the files it lists: nothing else that lies here is published."""
    manifest = HERE.parent / "SOURCE_REVIEW_MANIFEST.json"
    if manifest.is_file():
        listed = [row["path"] for row in json.loads(manifest.read_text(encoding="utf-8"))["files"]]
        found = [HERE.parent / path for path in listed if path.startswith("memorive_pdf/")]
    else:
        found = [path for path in HERE.rglob("*") if path.is_file() and "__pycache__" not in path.parts]
    files = {path.relative_to(HERE).as_posix(): path for path in sorted(found)}
    for name in TABLES:
        inside = f"source/memorive_pdf/tables/{name}"
        files.setdefault(inside, HERE.parent / "memorive_desktop/source/memorive/platform/pdf" / name)
    return files


def build_program(files, version, output):
    """The folder Memorive-PDF with the program, its licences and what they say."""
    stage = output / "stage"
    for name, path in files.items():
        if name.startswith("source/"):
            target = stage / name.removeprefix("source/")
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
    numbers = tuple(int(part) for part in (*version.split("."), "0", "0"))[:4]
    (output / "version.txt").write_text(VERSION_FILE.format(numbers=numbers, version=version), encoding="utf-8")
    spec = output / "Memorive-PDF.spec"
    spec.write_text(SPEC.format(program=str(stage / "program.py"), stage=str(stage), version=str(output / "version.txt")),
                    encoding="utf-8")
    # Libraries are taken from the selected Python and Windows only.
    windows = Path(os.environ["WINDIR"])
    environment = {name: value for name, value in os.environ.items() if not name.startswith("PYTHON")}
    environment.update(PYTHONNOUSERSITE="1", PYTHONDONTWRITEBYTECODE="1", PYTHONHASHSEED="0", PATH=os.pathsep.join(map(str, (
        Path(sys.executable).parent, sys.base_prefix, Path(sys.base_prefix) / "DLLs", windows / "System32", windows))))
    with open(output / "build.log", "w", encoding="utf-8") as log:
        done = subprocess.run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", "--distpath",
                               str(output / "dist"), "--workpath", str(output / "work"), str(spec)],
                              env=environment, cwd=output, stdout=log, stderr=subprocess.STDOUT)
    if done.returncode:
        raise SystemExit(f"PyInstaller failed, see {output / 'build.log'}")
    program = output / "dist" / "Memorive-PDF"
    for name in ("LICENSE", "README.md"):
        shutil.copyfile(HERE / name, program / name)
    for found in importlib.metadata.distributions():
        for file in found.files or ():
            if re.match(r"(licen[sc]e|copying|notice)", file.name, re.I) and found.locate_file(file).is_file():
                target = program / "licenses" / f"{found.metadata['Name']}-{found.version}" / str(file)
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(found.locate_file(file), target)
    shutil.copyfile(Path(sys.base_prefix) / "LICENSE.txt", program / "licenses" / "Python-LICENSE.txt")
    return program


def main():
    arguments = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    arguments.add_argument("--output", type=Path, required=True)
    arguments.add_argument("--upstream", type=Path, required=True)
    given = arguments.parse_args()
    output = given.output.resolve()
    check_packages()
    archives = upstream_sources(given.upstream)
    output.mkdir(parents=True)
    sys.path.insert(0, str(HERE / "source"))
    sys.dont_write_bytecode = True
    from memorive_pdf import VERSION
    files = own_files()
    program = build_program(files, VERSION, output)
    made = [output / f"Memorive-PDF-{VERSION}-x64.zip", output / f"Memorive-PDF-{VERSION}-source.zip"]
    with zipfile.ZipFile(made[0], "w", zipfile.ZIP_DEFLATED, compresslevel=9) as package:
        for path in sorted(program.rglob("*")):
            if path.is_file():
                package.write(path, Path("Memorive-PDF") / path.relative_to(program))
    with zipfile.ZipFile(made[1], "w", zipfile.ZIP_DEFLATED) as package:
        for name, path in files.items():
            package.write(path, f"Memorive-PDF-{VERSION}-source/memorive_pdf/{name}")
        for path in archives:
            package.write(path, f"Memorive-PDF-{VERSION}-source/upstream/{path.name}", zipfile.ZIP_STORED)
    sums = "".join(f"{digest(path)}  {path.name}\n" for path in made)
    (output / "SHA256SUMS.txt").write_text(sums, encoding="ascii", newline="\n")
    print(sums, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Where the running program is, and where its data is: an installation, a portable copy, a private test copy.

Setup puts a version into <installation>/versions/<version>/app and current.json names the data folder; a
portable copy keeps its data beside the program, in sandbox_profile, and its update records in <folder>.managed.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

import product_identity
from active_place import active_place, portable_folder, webview_folder
from update_service import UpdateService

OWNER = product_identity.INSTALL_OWNER


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


@pytest.fixture
def short_folder():
    """WebView2 refuses storage paths over 96 characters, so the made-up installation needs a short place."""
    folder = Path(tempfile.mkdtemp()).resolve()
    if len(str(folder / "w" / ("0" * 16))) > 96:
        shutil.rmtree(folder)
        pytest.skip("the temporary folder is too long for a WebView2 profile")
    yield folder
    shutil.rmtree(folder, ignore_errors=True)


@pytest.fixture
def installed(short_folder):
    """A complete installation of one version, as Setup leaves it."""
    program, data = short_folder / "Memorive", short_folder / "Data"
    version = program / "versions" / "v1"
    exe = version / "app" / product_identity.BINDING["main_executable"]
    exe.parent.mkdir(parents=True)
    exe.write_bytes(b"program")
    webview = short_folder / "w" / hashlib.sha256(str(data).upper().encode("utf-8")).hexdigest()[:16].upper()
    webview.mkdir(parents=True)
    common = {"schema": 1, "owner": OWNER, "contract": product_identity.INSTALL_CONTRACT, "program_root": str(program),
              "version": str(version), "package_id": product_identity.BINDING["package_id"],
              "data_root": str(data), "webview_root": str(webview)}
    save(program / "install-owner.json", {"owner": OWNER, "root": str(program)})
    save(program / "current.json", common)
    save(version / "version-state.json", common)
    save(version / "manifest.json", {
        "schema": 1, "contract": product_identity.INSTALL_CONTRACT, "package_id": product_identity.BINDING["package_id"],
        "app_exe": exe.name, "members": [{"path": "app/" + exe.name, "size": 7,
                                          "sha256": hashlib.sha256(b"program").hexdigest()}]})
    save(data / "data-owner.json", {"owner": OWNER, "data_root": str(data)})
    return SimpleNamespace(program=program, data=data, exe=exe)


@pytest.fixture
def portable(tmp_path):
    folder = tmp_path / "Memorive"
    folder.mkdir()
    exe = folder / "Memorive.exe"
    exe.write_bytes(b"program")
    return SimpleNamespace(program=tmp_path / "Memorive.managed", data=folder / "sandbox_profile", exe=exe)


def environment(exe, tmp_path, namespace=None):
    values = {"TEMP": str(tmp_path / "temp")}
    return product_identity.sandbox_environment(exe, values, namespace), values


def test_the_browser_folder_is_named_as_setup_names_it():
    """By the path in capitals, as .NET makes them."""
    for path, capitals in (("C:/Users/x/Data", "C:/USERS/X/DATA"), ("D:/Straße", "D:/STRAßE"), ("D:/ışık", "D:/ıŞıK"),
                           ("D:/é ж 资料 ᾳ", "D:/É Ж 资料 ᾼ")):
        assert webview_folder(Path("W"), path) == Path("W", hashlib.sha256(capitals.encode("utf-8")).hexdigest()[:16].upper())


def test_a_portable_copy_is_found_from_its_records(portable):
    assert active_place(portable.exe).program == portable.program
    assert portable_folder(portable.program) == portable.exe.parent
    assert active_place(portable.exe).portable
    updated = active_place(portable.program / "versions/v1/app/Memorive.exe")
    assert updated.portable and updated.program == portable.program
    assert not active_place(portable.exe.parent / "versions/v1/app/Memorive.exe").portable


def test_an_installed_program_uses_the_data_folder_current_json_names(installed, tmp_path):
    data, values = environment(installed.exe, tmp_path)
    assert data == installed.data
    assert values["LOCALAPPDATA"] == str(data / "localappdata")
    assert values["MEMORIVE_WORKSPACE_ROOT"] == str(data / "workspace")


def test_a_portable_program_keeps_its_data_beside_it(portable, tmp_path):
    data, values = environment(portable.exe, tmp_path)
    assert data == portable.data and values["APPDATA"] == str(data / "appdata")
    private, _ = environment(portable.exe, tmp_path, "0123456789abcdef")
    assert private == portable.data.with_name("sandbox_profile_0123456789abcdef")
    with pytest.raises(ValueError, match="SANDBOX_PROFILE_NAMESPACE_INVALID"):
        environment(portable.exe, tmp_path, "not a namespace")


def test_a_private_test_profile_is_not_used_by_an_installation_of_another_package(installed, tmp_path):
    with pytest.raises(ValueError, match="PRIVATE_TEST_INSTALL_PROFILE_NAMESPACE_MISMATCH"):
        environment(installed.exe, tmp_path, "0123456789abcdef")


@pytest.fixture
def update_context(monkeypatch, tmp_path):
    """What the update service works with when this program runs."""
    bundle = tmp_path / "_internal"
    (bundle / "update").mkdir(parents=True)
    (bundle / "update" / "Memorive.Update.exe").write_bytes(b"helper")
    save(bundle / "update" / "helper-identity.json", {"helper_sha256": hashlib.sha256(b"helper").hexdigest()})

    def context(exe, state):
        monkeypatch.setattr(sys, "frozen", True, raising=False)
        monkeypatch.setattr(sys, "executable", str(exe))
        monkeypatch.setattr(sys, "_MEIPASS", str(bundle), raising=False)
        service = object.__new__(UpdateService)
        service.api = SimpleNamespace(_state_dir=state)
        _helper, program, data, source, is_portable = service._context()
        return program, data, source, is_portable
    return context


def test_the_update_service_finds_the_installation(installed, update_context):
    assert update_context(installed.exe, installed.data / "state") == (
        installed.program, installed.data, installed.exe.parent, False)


def test_the_update_service_finds_the_portable_copy(portable, update_context):
    assert update_context(portable.exe, portable.data / "state") == (
        portable.program, portable.data, portable.exe.parent, True)


def test_the_update_service_serves_only_data_of_this_program(portable, update_context, tmp_path):
    with pytest.raises(ValueError, match="UPDATE_EXPLICIT_INSTANCE_DATA_REQUIRED"):
        update_context(portable.exe, tmp_path / "elsewhere")


def test_a_portable_copy_may_lie_directly_on_a_drive():
    # Its folder has no name to put the update records beside; asking for them stopped the start.
    assert active_place("D:/Memorive.exe").program == Path("D:/.managed")


def test_only_active_place_knows_the_layout():
    layout = re.compile(r"""sandbox_profile|\.managed['"]|desktop-review['"/]""")
    desktop = Path(product_identity.__file__).parent
    assert [module.name for module in sorted(desktop.glob("*.py"))
            if layout.search(module.read_text(encoding="utf-8"))] == ["active_place.py"]

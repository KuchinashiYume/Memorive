"""How a packaged program starts in the folder layouts an installation can have.

Every start of Memorive.exe goes through `update_startup.acquire()`. It holds the update lock of the
user's data and stops a program that is not the active version. Each case builds a made-up program and
data folder and runs the real function in a process of its own.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

PRODUCT = Path(__file__).resolve().parents[1] / "product" / "desktop"
OWNER = "Memorive-INSTALLER-TRIAL-V1"
PACKAGE = json.loads((PRODUCT / "release_identity_binding.json").read_text(encoding="utf-8"))["package_id"]
CHILD = """
import json, sys
sys.path.insert(0, sys.argv[1])
sys.frozen = True
sys.executable = sys.argv[2]
sys.argv = sys.argv[2:]
import update_startup
try:
    value = update_startup.acquire()
    print(json.dumps({"active": value, "lock": update_startup._lease is not None}))
except Exception as error:
    print(json.dumps({"error": str(error)}))
"""


def start(executable, *arguments):
    """What happens when this program starts with these arguments."""
    done = subprocess.run([sys.executable, "-B", "-I", "-X", "utf8", "-c", CHILD, str(PRODUCT), str(executable),
                           *map(str, arguments)], capture_output=True, text=True, encoding="utf-8", timeout=60)
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


class Installation:
    """An installed program folder and its data folder. `active` names the version current.json points to."""

    def __init__(self, base: Path, *, versions, active):
        self.root, self.data = base / "Memorive", base / "Memorive-Data"
        self.state = self.data / "localappdata/Memorive/desktop-review/state"
        self.state.mkdir(parents=True)
        self.active = active
        for name in versions:
            self.program(name).parent.mkdir(parents=True)
            self.program(name).write_bytes(b"program")
        save(self.root / "install-owner.json", {"owner": OWNER, "root": str(self.root)})
        if active:
            save(self.root / "current.json", {"data_root": str(self.data), "package_id": PACKAGE,
                                              "version": str(self.root / "versions" / active)})

    def program(self, version):
        return self.root / "versions" / version / "app" / "Memorive.exe"

    def bind(self):
        """As the first update check leaves it."""
        save(self.root / "updates/binding.json", {
            "schema": "MemoriveUpdateBinding-v1", "program_root": str(self.root), "data_root": str(self.data),
            "state_root": str(self.state), "source_app": str(self.program(self.active).parent)})
        return self

    def update_once(self):
        """As one finished update leaves it."""
        self.bind()
        save(self.root / "updates/active-profile.json", {
            "schema": "MemoriveActiveUpdateProfile-v1", "program_root": str(self.root), "data_root": str(self.data),
            "state_root": str(self.state), "package_id": PACKAGE, "operation_id": "op-1",
            "version": str(self.root / "versions" / self.active)})
        save(self.root / "updates/op-1/transaction.json", {"stage": "COMPLETE", "target_package_id": PACKAGE})
        return self


def service(profile):
    return "--desktop-service-mode", "--profile-root", profile, "--parent-pid", "1"


def test_active_version_starts_in_every_layout(tmp_path):
    never_checked = Installation(tmp_path / "a", versions=["old"], active="old")
    assert start(never_checked.program("old")) == {"active": None, "lock": False}

    bound = Installation(tmp_path / "b", versions=["old"], active="old").bind()
    assert start(bound.program("old")) == {"active": None, "lock": True}

    updated = Installation(tmp_path / "c", versions=["old"], active="old").update_once()
    done = start(updated.program("old"))
    assert done["lock"] and done["active"]["state_root"] == str(updated.state)


@pytest.mark.parametrize("prepare, error", [
    (Installation.bind, "UPDATE_SOURCE_BINDING_MISMATCH"),
    (Installation.update_once, "UPDATE_ACTIVE_VERSION_MISMATCH"),
])
def test_other_version_may_not_open_the_users_data(tmp_path, prepare, error):
    installation = Installation(tmp_path, versions=["old", "new"], active="old")
    prepare(installation)
    new = installation.program("new")
    assert start(new) == {"error": error}
    assert start(new, *service(installation.state / "profile")) == {"error": error}


@pytest.mark.parametrize("prepare", [lambda installation: None, Installation.bind, Installation.update_once])
def test_setup_can_check_a_new_version_over_the_installed_one(tmp_path, prepare):
    """Setup starts the new version's background service on an empty profile in its own health folder
    before it activates the version. That service opens none of the user's data."""
    installation = Installation(tmp_path, versions=["old", "new"], active="old")
    prepare(installation)
    probe = installation.root / "health/probe/localappdata/Memorive/desktop-review/state/profile"
    assert start(installation.program("new"), *service(probe)) == {"active": None, "lock": False}


def test_service_of_the_users_profile_holds_the_update_lock(tmp_path):
    installation = Installation(tmp_path, versions=["old"], active="old").bind()
    done = start(installation.program("old"), *service(installation.state / "profile"))
    assert done == {"active": None, "lock": True}


def test_first_installation_has_nothing_to_check(tmp_path):
    installation = Installation(tmp_path, versions=["new"], active=None)
    probe = installation.root / "health/probe/state/profile"
    assert start(installation.program("new"), *service(probe)) == {"active": None, "lock": False}


class Portable:
    """A portable program folder with its data beside the program and its update records in .managed."""

    def __init__(self, folder: Path):
        self.folder, self.managed = folder, folder.with_name(folder.name + ".managed")
        self.data = folder / "sandbox_profile"
        self.program = folder / "Memorive.exe"
        folder.mkdir(parents=True)
        self.program.write_bytes(b"program")

    def bind(self):
        save(self.managed / "install-owner.json", {"owner": OWNER, "root": str(self.managed)})
        save(self.managed / "updates/binding.json", {
            "schema": "MemoriveUpdateBinding-v1", "program_root": str(self.managed), "data_root": str(self.data),
            "state_root": str(self.data / "state"), "source_app": str(self.folder)})
        self.data.mkdir(exist_ok=True)
        return self

    def move(self, folder: Path):
        folder.parent.mkdir(parents=True)
        self.folder.rename(folder)
        self.managed.rename(folder.with_name(folder.name + ".managed"))
        self.folder, self.managed = folder, folder.with_name(folder.name + ".managed")
        self.program = folder / "Memorive.exe"


def test_program_starts_when_its_first_binding_did_not_finish(tmp_path):
    """The binding creates updates/ first and writes binding.json last; a failure in between left every
    later start without a window."""
    installation = Installation(tmp_path / "installed", versions=["old"], active="old")
    (installation.root / "updates").mkdir()
    assert start(installation.program("old")) == {"active": None, "lock": False}

    portable = Portable(tmp_path / "portable/Memorive")
    (portable.managed / "updates").mkdir(parents=True)
    assert start(portable.program) == {"active": None, "lock": False}


def test_portable_copy_starts_after_its_folder_was_moved(tmp_path):
    portable = Portable(tmp_path / "before/Memorive").bind()
    assert start(portable.program) == {"active": None, "lock": True}
    portable.move(tmp_path / "after/Memorive")
    assert start(portable.program) == {"active": None, "lock": False}


@pytest.mark.parametrize("record", ["active-profile.json", "activation-gate.json"])
def test_an_activated_update_still_needs_its_own_binding(tmp_path, record):
    """After an activation the binding says which data the program opens, so it may not be missing or
    name another place."""
    portable = Portable(tmp_path / "before/Memorive").bind()
    save(portable.managed / "updates" / record, {})
    portable.move(tmp_path / "after/Memorive")
    assert start(portable.program) == {"error": "UPDATE_STARTUP_BINDING_INVALID"}
    (portable.managed / "updates/binding.json").unlink()
    assert start(portable.program) == {"error": "INSTALL_PROFILE_BINDING_FILE_REQUIRED"}

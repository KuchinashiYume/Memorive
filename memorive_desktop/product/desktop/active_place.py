"""Where the running program is, and where a portable copy and the desktop keep what they own.

Setup puts each version into <program>/versions/<version>/app; <program>/current.json names the data folder. A
portable copy is one folder with its data inside it; the records of its updates are beside it, in <folder>.managed,
which is laid out like an installation once the copy was updated. This module only computes the places (a test
checks that the others ask it): whoever uses one checks who owns it (product_identity.py, update_startup.py).
Setup and the update helper compute the same ones in installer/windows.
"""
from __future__ import annotations

from pathlib import Path
from typing import NamedTuple


_RECORDS = ".managed"  # after the name of a portable copy's folder: the folder of its records
DATA_MOVES = "data-moves.json"  # in the program folder: where the data was before (data_move/record.py)


class ActivePlace(NamedTuple):
    app: Path               # the folder of the program file
    version: Path | None    # the installed version; None for a portable copy
    program: Path           # the installation, or where a portable copy keeps the records of its updates

    @property
    def updates(self) -> Path:
        return self.program / "updates"

    @property
    def portable(self) -> bool:
        """Also after an update, when its versions are with its records."""
        return self.version is None or self.program.name.endswith(_RECORDS)


def active_place(executable) -> ActivePlace:
    app = Path(executable).parent
    version = app.parent
    if app.name.lower() == "app" and version.parent.name.lower() == "versions":
        return ActivePlace(app, version, version.parent.parent)
    return ActivePlace(app, None, app.parent / (app.name + _RECORDS))


def portable_folder(program: Path) -> Path:
    """The folder of the portable copy whose records are in this one."""
    return program.with_name(program.name.removesuffix(_RECORDS))


def portable_data(app: Path, namespace: str | None = None) -> Path:
    """The data of a portable copy; a private test build has a profile of its own."""
    return app / ("sandbox_profile" if namespace is None else "sandbox_profile_" + namespace)


def desktop_folder(local_app_data) -> Path:
    """What the desktop keeps below (a data folder's) localappdata: "state", and "evidence" with the start-up logs."""
    return Path(local_app_data) / "Memorive" / "desktop-review"

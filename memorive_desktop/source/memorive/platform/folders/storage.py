"""Storage locations: folders, as a rule on other drives, that hold the products of papers.

The program and its data are in one place, and so are the products of a paper at first. The user can add folders on
other drives, as a game platform has library folders there: then the products of a paper, those of all its jobs,
are in one of these locations or in the data (BUILT_IN). Everything else of a paper stays in the data: what its jobs
need to run, the vectors, and the copies the research workspace searches and cites.

The register is core_jobs/storage.sqlite3. The desktop service writes it, the window and the agents read it, and the
uninstall page (installer/windows/storage_places.cs). There is none until the user adds a location. A location is a
folder with a file that has the location's id: while there is no such folder, or it is another location's, the
location is offline. Nothing is written to the data instead.

The register is kept in a file too, library/locations.json (DATA_FILES.md): every write writes it whole before
the commit (write_listing), and the desktop service's start makes the database as the file says
(bring_up_to_file), so a lost or older storage.sqlite3 is made again from it.

MaterialPlaces (places.py) asks for the location of a job; documents/storage moves papers.
"""
from __future__ import annotations

from contextlib import closing, contextmanager
import json
import os
from pathlib import Path
import sqlite3
import time
from typing import Callable, Iterable, NamedTuple
import uuid

from memorive.platform.errors import ApplicationError
from memorive.platform.records.lines import undo_on_error, write_atomic
from memorive.platform.windows_paths import plain_path, windows_io_path

BUILT_IN = "built-in"  # the data itself, where products are that no row of the register names
MARKER = "memorive-storage.json"
FOLDER = "Memorive-Library"  # made in a folder the user chose that is not empty

_TABLES = """
CREATE TABLE IF NOT EXISTS locations(id TEXT PRIMARY KEY, name TEXT NOT NULL, path TEXT NOT NULL, removed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS choices(name TEXT PRIMARY KEY, location TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS papers(sha256 TEXT PRIMARY KEY, location TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS products(job_id TEXT PRIMARY KEY, sha256 TEXT NOT NULL, location TEXT NOT NULL, bytes INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS cleanups(job_id TEXT NOT NULL, location TEXT NOT NULL, PRIMARY KEY(job_id, location));
"""


class StorageError(ApplicationError, ValueError):
    """What the user asked of a location cannot be done; the code says why, also to the window."""

    category = "validation"

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


class StorageOffline(StorageError):
    """The products needed are in a location that cannot be reached now."""

    def __init__(self, location: "Location"):
        super().__init__("STORAGE_LOCATION_OFFLINE")
        self.location = location


class Location(NamedTuple):
    id: str
    name: str  # "" if the user gave none: the path is shown
    path: Path
    removed: bool = False  # taken off the list while papers are in it; added again, it is as before

    def products(self, job_id: str) -> Path:
        return windows_io_path(self.path) / job_id


class Register(NamedTuple):
    """The register as it was read."""

    locations: dict[str, Location] = {}
    default: str = BUILT_IN  # where new papers go
    import_to: str | None = None  # where the inbox offers to import to, if the user chose it there
    papers: dict[str, str] = {}  # sha256 of a paper that is to go to another location: that location
    products: dict[str, tuple[str, str, int]] = {}  # job id: the paper's sha256, the location, how many bytes
    cleanups: tuple[tuple[str, str], ...] = ()  # job id and location: where products were that are elsewhere now

    def of_paper(self, sha256: str) -> str:
        """The location a paper is in. A new job of it puts its products into the data first."""
        return next((location for paper, location, _bytes in self.products.values() if paper == sha256), BUILT_IN)


def identity(folder: Path) -> str | None:
    """The id of the location a folder is, None if it is none or cannot be read."""
    try:
        return str(json.loads((windows_io_path(folder) / MARKER).read_text(encoding="utf-8"))["id"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _newer_listing(listed) -> bool:
    """Whether library/locations.json (its bytes, or as read) was written by a later version of its format."""
    if isinstance(listed, (bytes, bytearray)):
        try:
            listed = json.loads(listed.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            return False
    schema = listed.get("schema") if isinstance(listed, dict) else None
    return isinstance(schema, int) and schema > 1


class StorageLocations:
    """database gives the place of the register; the file need not exist. listing: the place of the file that
    keeps it (library/locations.json); without it the register is in the database only."""

    def __init__(self, database: Callable[[], Path], listing: Callable[[], Path] | None = None):
        self._database = database
        self._listing = listing
        self._read: tuple[tuple, Register] | None = None
        self._online: dict[str, tuple[float, Path, bool]] = {}

    # ── reading ──

    def register(self) -> Register:
        database = self._database()
        try:
            found = os.stat(database)
        except OSError:
            return Register()
        # A commit changes the file: the journal is the rollback journal, not a WAL beside it.
        state = (str(database), found.st_mtime_ns, found.st_size)
        if self._read is None or self._read[0] != state:
            with closing(sqlite3.connect(database, timeout=15)) as db:
                locations = {i: Location(i, name, Path(path), bool(removed)) for i, name, path, removed in
                             db.execute("SELECT id, name, path, removed FROM locations ORDER BY rowid")}
                choices = dict(db.execute("SELECT name, location FROM choices").fetchall())
                self._read = (state, Register(
                    locations, choices.get("default", BUILT_IN), choices.get("import"),
                    dict(db.execute("SELECT sha256, location FROM papers").fetchall()),
                    {job: tuple(row) for job, *row in db.execute("SELECT job_id, sha256, location, bytes FROM products")},
                    tuple(db.execute("SELECT job_id, location FROM cleanups").fetchall())))
        return self._read[1]

    def of_job(self, job_id: str) -> Location | None:
        """The location of a job's products; None: they are in the data."""
        register = self.register()
        row = register.products.get(job_id)
        return None if row is None else register.locations[row[1]]

    def online(self, location: Location, *, now: bool = False) -> bool:
        """Whether the location can be reached. Asked for every paper of a list, so an answer holds for two seconds;
        now: look."""
        known = self._online.get(location.id)
        if now or known is None or known[1] != location.path or time.monotonic() - known[0] > 2:
            known = self._online[location.id] = (
                time.monotonic(), location.path, identity(location.path) == location.id)
        return known[2] and not location.removed

    # ── writing: the desktop service only ──

    @contextmanager
    def writing(self):
        """A transaction on the register, which is made if there is none."""
        database = self._database()
        database.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(database, timeout=15, isolation_level=None)) as db:
            db.executescript(_TABLES)
            db.execute("BEGIN IMMEDIATE")
            try:
                yield db
                # The file first: a crash before the commit leaves it ahead, and the next start brings the
                # database up to it. A commit that fails puts the file back.
                with undo_on_error():
                    self.write_listing(db)
                    db.execute("COMMIT")
            except BaseException as error:
                if db.in_transaction:  # a COMMIT that failed may have rolled back already
                    db.execute("ROLLBACK")
                if self._listing_ahead(db) and not self._listing_newer():
                    # The file could not be put back either (a full disk, a file held open): it says what the
                    # database does not, and the next start takes it. Whoever wrote must keep what it says.
                    # A file a later version wrote differs from the database too, but was never written here.
                    raise StorageError("STORAGE_LISTING_AHEAD") from error
                raise

    def _listing_newer(self) -> bool:
        """Whether library/locations.json was written by a later version (write_listing leaves it alone)."""
        try:
            return self._listing is not None and _newer_listing(windows_io_path(self._listing()).read_bytes())
        except OSError:
            return False

    def _listing_ahead(self, db) -> bool:
        """Whether library/locations.json says other than the database after a failed write (unreadable counts)."""
        if self._listing is None:
            return False
        try:
            return json.loads(windows_io_path(self._listing()).read_text(encoding="utf-8")) != self._listed(db)
        except FileNotFoundError:
            return False
        except (OSError, ValueError, sqlite3.Error):
            return True

    # ── the file that keeps the register ──

    _TABLE_COLUMNS = (("locations", "id, name, path, removed"), ("choices", "name, location"),
                      ("papers", "sha256, location"), ("products", "job_id, sha256, location, bytes"),
                      ("cleanups", "job_id, location"))

    @classmethod
    def _listed(cls, db) -> dict:
        """The register as the transaction db sees it, as library/locations.json holds it."""
        tables = {name: [list(row) for row in db.execute(f"SELECT {columns} FROM {name} ORDER BY rowid")]
                  for name, columns in cls._TABLE_COLUMNS}
        return {"schema": 1, "kind": "storage_locations",
                "locations": [{"id": i, "name": n, "path": p, "removed": bool(r)} for i, n, p, r in tables["locations"]],
                "choices": dict(tables["choices"]),
                "moving": dict(tables["papers"]),  # papers that are to go to another location
                "products": {job: {"sha256": s, "location": l, "bytes": b} for job, s, l, b in tables["products"]},
                "cleanups": tables["cleanups"]}  # job and location of products to remove where they were

    def write_listing(self, db) -> None:
        """Write the register of the transaction db to library/locations.json, whole."""
        if self._listing is None:
            return
        data = json.dumps(self._listed(db), ensure_ascii=False, indent=1, sort_keys=True).encode("utf-8") + b"\n"
        target = self._listing()
        try:
            current = windows_io_path(target).read_bytes()
        except OSError:
            current = None
        if current == data:
            return
        if _newer_listing(current):
            # Written by a later version: rewriting it as this version knows it would drop what that version keeps.
            # The register cannot be changed here (the transaction rolls back); the later version can.
            raise ValueError("STORAGE_LOCATIONS_FILE_NEWER")
        write_atomic(windows_io_path(target), data)

    def bring_up_to_file(self) -> str:
        """At the desktop service's start: the database as library/locations.json says, or the file written from
        a database an earlier version kept alone. 'restored', 'exported', 'same', 'unreadable' (the file is
        left as it is and the database is used), 'products_not_there' (the file names a folder of products that
        is not there: written ahead of a move that failed, see writing; the database is kept), or 'newer' (a later
        version wrote it: left as it is, the database is used, and this version cannot change the register)."""
        if self._listing is None:
            return "same"
        try:
            listed = json.loads(windows_io_path(self._listing()).read_text(encoding="utf-8"))
            if listed.get("kind") != "storage_locations":
                raise ValueError
        except FileNotFoundError:
            listed = None
        except (OSError, ValueError, AttributeError):
            return "unreadable"
        if listed is not None and _newer_listing(listed):
            return "newer"
        if listed is None and not os.path.exists(self._database()):
            return "same"  # no location was ever added
        try:
            with self.writing() as db:
                now = self._listed(db)
                if listed is None:
                    return "exported" if any(now[k] for k in ("locations", "choices", "products", "cleanups", "moving")) else "same"
                if listed == now:
                    return "same"
                if self._products_not_there(listed, now):
                    return "products_not_there"  # the database is kept, and the file written again from it
                for name, _columns in self._TABLE_COLUMNS:
                    db.execute(f"DELETE FROM {name}")
                db.executemany("INSERT INTO locations(id, name, path, removed) VALUES(?, ?, ?, ?)",
                               [(l["id"], l["name"], l["path"], int(l["removed"])) for l in listed["locations"]])
                db.executemany("INSERT INTO choices VALUES(?, ?)", sorted(listed["choices"].items()))
                db.executemany("INSERT INTO papers VALUES(?, ?)", sorted(listed["moving"].items()))
                db.executemany("INSERT INTO products VALUES(?, ?, ?, ?)",
                               [(job, p["sha256"], p["location"], p["bytes"]) for job, p in listed["products"].items()])
                db.executemany("INSERT INTO cleanups VALUES(?, ?)", [tuple(c) for c in listed["cleanups"]])
        except (KeyError, TypeError, ValueError, AttributeError, sqlite3.Error):
            # A file that reads but does not hold a register (a field missing, a wrong type, an id twice): the
            # register is rolled back as it was, the file left as it is.
            return "unreadable"
        return "restored"

    @staticmethod
    def _products_not_there(listed, now) -> bool:
        """Whether the file has products at a location other than the database's whose folder is not there,
        while that location's own folder is (a drive that is away says nothing): then the file is not taken."""
        paths = {l["id"]: Path(l["path"]) for l in listed["locations"]}
        for job, product in listed["products"].items():
            location = product["location"]
            if (now["products"].get(job) or {}).get("location") == location or location not in paths:
                continue
            if windows_io_path(paths[location]).is_dir() and not Location(location, "", paths[location]).products(job).is_dir():
                return True
        return False

    def add(self, folder: Path | str, keep_out: Iterable[Path] = ()) -> Location:
        """Add the folder the user chose. A folder that is a location already is taken as that one; in a folder with
        other files, or the top of a drive, one of its own is made. keep_out: the data and the program."""
        chosen = plain_path(folder)
        if not chosen.is_absolute() or not windows_io_path(chosen).is_dir():
            raise StorageError("STORAGE_FOLDER_NOT_FOUND")
        chosen = chosen.resolve(strict=False)
        if identity(chosen) is None and (chosen == chosen.parent or any(windows_io_path(chosen).iterdir())):
            chosen = chosen / FOLDER
        known = self.register().locations
        own = identity(chosen)
        for other in [*keep_out, *(location.path for location in known.values() if location.id != own)]:
            other = plain_path(other).resolve(strict=False)
            if chosen == other or chosen.is_relative_to(other) or other.is_relative_to(chosen):
                raise StorageError("STORAGE_FOLDER_IN_USE")
        if own is None:
            own = self._mark(chosen)
        self._refuse_copy(own, chosen)
        with self.writing() as db:
            db.execute("INSERT INTO locations(id, name, path) VALUES(?, '', ?) ON CONFLICT(id) DO UPDATE SET "
                       "path=excluded.path, removed=0", (own, str(chosen)))
        return self.register().locations[own]

    def _has_lost_its_mark(self, location_id: str, folder: Path) -> bool:
        """Whether a folder without a mark has the papers of a location: the mark was deleted, or not restored."""
        return not (windows_io_path(folder) / MARKER).exists() and any(
            (windows_io_path(folder) / job).is_dir()
            for job, (_paper, location, _bytes) in self.register().products.items() if location == location_id)

    @staticmethod
    def _mark(folder: Path, own: str | None = None) -> str:
        io_folder = windows_io_path(folder)
        try:
            io_folder.mkdir(exist_ok=True)
            if own is None and any(io_folder.iterdir()):
                raise StorageError("STORAGE_FOLDER_NOT_EMPTY")
            own = own or "loc-" + uuid.uuid4().hex[:20]
            with (io_folder / MARKER).open("x", encoding="utf-8") as stream:
                json.dump({"id": own, "note": "Papers of Memorive are kept in this folder. Memorive knows the folder by this file."},
                          stream, ensure_ascii=False, indent=1)
        except OSError as error:
            raise StorageError("STORAGE_FOLDER_NOT_WRITABLE") from error
        return own

    def _refuse_copy(self, location_id: str, folder: Path) -> None:
        """A folder copied to another drive has the id of the one it was copied from."""
        known = self.register().locations.get(location_id)
        if known is not None and known.path != folder and self.online(known, now=True):
            raise StorageError("STORAGE_FOLDER_IS_A_COPY")

    def point_to(self, location_id: str, folder: Path | str) -> Location:
        """The location is at another path now (the drive has another letter, the folder was moved)."""
        self._known(location_id)
        chosen = plain_path(folder).resolve(strict=False)
        marked = next((f for f in (chosen, chosen / FOLDER) if identity(f) == location_id), None)
        found = marked or next((f for f in (chosen, chosen / FOLDER) if self._has_lost_its_mark(location_id, f)), None)
        if found is None:
            raise StorageError("STORAGE_OTHER_LOCATION")
        self._refuse_copy(location_id, found)
        if marked is None:
            self._mark(found, location_id)
        with self.writing() as db:
            db.execute("UPDATE locations SET path=?, removed=0 WHERE id=?", (str(found), location_id))
        return self.register().locations[location_id]

    def rename(self, location_id: str, name: str) -> Location:
        self._known(location_id)
        with self.writing() as db:
            db.execute("UPDATE locations SET name=? WHERE id=?", (name.strip()[:80], location_id))
        return self.register().locations[location_id]

    def set_default(self, location_id: str) -> None:
        if location_id != BUILT_IN:
            self._known(location_id)
        with self.writing() as db:
            db.execute("INSERT OR REPLACE INTO choices VALUES('default', ?)", (location_id,))
            db.execute("DELETE FROM choices WHERE name='import'")  # the inbox offers the new default

    def set_import_to(self, location_id: str) -> None:
        """The user chose a location in the inbox: it is offered there until another one or another default is chosen."""
        if location_id != BUILT_IN and self._known(location_id).removed:
            raise StorageError("STORAGE_LOCATION_UNKNOWN")
        with self.writing() as db:
            db.execute("INSERT OR REPLACE INTO choices VALUES('import', ?)", (location_id,))

    def remove(self, location_id: str) -> None:
        """Take a location off the list. Its files stay; papers in it are offline until it is added again, papers
        that were to go there stay where they are."""
        self._known(location_id)
        with self.writing() as db:
            db.execute("DELETE FROM choices WHERE location=?", (location_id,))
            db.execute("DELETE FROM papers WHERE location=?", (location_id,))
            if db.execute("SELECT location FROM products WHERE location=? UNION SELECT location FROM cleanups "
                          "WHERE location=?", (location_id, location_id)).fetchone():
                db.execute("UPDATE locations SET removed=1 WHERE id=?", (location_id,))
            else:
                db.execute("DELETE FROM locations WHERE id=?", (location_id,))

    def _known(self, location_id: str) -> Location:
        location = self.register().locations.get(location_id)
        if location is None:
            raise StorageError("STORAGE_LOCATION_UNKNOWN")
        return location

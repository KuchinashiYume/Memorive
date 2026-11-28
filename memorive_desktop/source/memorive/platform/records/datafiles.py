"""The kinds of data kept in files in one data folder, and the catalog over them (DATA_FILES.md).

A kind (FileKind) knows how one record becomes files and how its files are read back; DataFiles knows nothing
of what records mean. The database that owns a kind (the research workspace's Store) hands DataFiles the
records a transaction changed just before it commits; DataFiles writes their files and the catalog. A record
read back is an Entry: the same kind, id, project, body, revision and time of change that the database row has,
so a rebuild gives the row back as it was.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any, Iterable, Mapping, Protocol

from memorive.platform.folders.policy import ProfileFolderManager
from memorive.platform.records.catalog import Catalog, replace_file
from memorive.platform.records.ids import parse_ref
from memorive.platform.records.lines import write_atomic

LAYOUT = 1


@dataclass(frozen=True)
class Entry:
    kind: str
    id: str
    project: str
    body: Mapping[str, Any] | None  # None: the record was deleted
    revision: int
    updated: str


class FileKind(Protocol):
    kind: str

    def write(self, files: "DataFiles", entry: Entry) -> Path:
        """Write the record's file(s); returns the file that holds it, for the catalog."""

    def remove(self, files: "DataFiles", entry: Entry) -> None:
        """The record was deleted (entry.body is None): take its file(s) away, so a rebuild does not bring it back."""

    def read(self, files: "DataFiles") -> Iterable[tuple[Entry, Path]]:
        """Every record of the kind with the file it was read from; files that cannot be read are reported
        with files.problem, never skipped silently. A kind whose files keep a deletion as a line (line records)
        yields the deleted record with body None."""

    # Optional: keeps(body) says whether a record with this body is kept in files at all (material of a
    # temporary conversation is not); without it every record of the kind is. files.transaction is the
    # transaction's connection while it runs, for a record whose body does not say it alone.
    # Optional: watches, {table: column}: a table of the workspace database that code writes with SQL of its own,
    # and the column that holds this kind's record id. When rows of it change in a transaction, Store.tx writes
    # those records again with the transaction (the excerpts of a material, the archive state of a conversation).
    # Optional: forget_older(files, entry) runs after write when the transaction forgets (Store.forgetting): a kind
    # of line records takes the earlier lines of the record out of its file, so no earlier text stays there.
    # Optional: scrub_copy(copy, kind, id, body) runs on each copy of the database kept aside after a forgetting
    # transaction, for tables of the kind beside the object rows (the search text of conversations); body is the
    # row as the transaction left it, None when deleted.
    # Optional: restored(files, entry, db) runs after Store.restore wrote the record's row, for rows of other
    # tables that the record brings with it (the artifact and chunk of a confirmed knowledge entry). It must
    # write them so that running it twice gives the same rows (INSERT ... ON CONFLICT / OR REPLACE).


def references(body: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    """The basis and replaces of a record body, as (relation, reference, id); a reference that does not parse
    is kept with itself as its id, so it still shows up."""
    found = []
    basis = body.get("basis")
    for item in basis if isinstance(basis, list) else ():
        text = item.get("ref") if isinstance(item, Mapping) else item
        if isinstance(text, str):
            found.append(("basis", text, _ref_id(text)))
    if isinstance(body.get("replaces"), str):
        found.append(("replaces", body["replaces"], _ref_id(body["replaces"])))
    return found


def _ref_id(text: str) -> str:
    try:
        return parse_ref(text).id
    except ValueError:
        return text


@dataclass
class Scan:
    entries: dict[tuple[str, str], tuple[Entry, Path]] = field(default_factory=dict)
    deleted: dict[tuple[str, str], int] = field(default_factory=dict)  # records the files say were deleted: revision
    duplicates: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)


class DataFiles:
    def __init__(self, root: Path | str, kinds: Iterable[FileKind] = ()):
        self.root = Path(root).resolve(strict=False)
        self.folders = ProfileFolderManager(self.root)
        self.kinds: dict[str, FileKind] = {}
        for kind in kinds:
            if kind.kind in self.kinds:
                raise ValueError("DATA_FILES_KIND_TWICE:" + kind.kind)
            self.kinds[kind.kind] = kind
        self.catalog = Catalog(self.folders.path_for("INDEX") / "catalog.sqlite3")
        self._problems: list[str] = []
        self.transaction = None  # while write_files runs: the database connection of the transaction it writes
        # evidence_state(project, evidence): '' while an excerpt a record rests on is the one it was written from,
        # else changed or gone. The research workspace sets it once its search is made, and a rebuild from the
        # command line sets it too (rebuild.py); pages made from records (STATE.md) use it when they are made again
        # after records came from the files, as after an update.
        self.evidence_state = None

    def keeps(self, kind: str, body: Mapping[str, Any] | None = None, db=None) -> bool:
        """Whether records of this kind are kept in files; with a body, whether this one is. db: the connection
        of the transaction, as files.transaction while the kind's keeps runs (a record of a conversation asks
        whether the conversation is a temporary one)."""
        if kind not in self.kinds:
            return False
        test = getattr(self.kinds[kind], "keeps", None)
        if body is None or test is None:
            return True
        outer, self.transaction = self.transaction, db if db is not None else self.transaction
        try:
            return bool(test(body))
        finally:
            self.transaction = outer

    def path_for(self, logical: str) -> Path:
        return self.folders.path_for(logical)

    def relative(self, path: Path) -> str:
        return Path(path).resolve(strict=False).relative_to(self.root).as_posix()

    def problem(self, text: str) -> None:
        self._problems.append(text)

    def problems_since(self, scan: "Scan") -> list[str]:
        """What kinds reported after this scan, while its records were taken into the database (restored)."""
        return self._problems[len(scan.problems):]

    # --- writing -------------------------------------------------------------------------------------

    def write(self, entries: Iterable[Entry]) -> None:
        """Write the files of these records (write_files), then note them in the catalog (update_catalog).
        Called by Store.tx before the database commits; an error in write_files stops the commit, so the
        database never holds what the files do not."""
        self.update_catalog(self.write_files(entries))

    def write_files(self, entries: Iterable[Entry], db=None, forget=False) -> list[tuple[Entry, Path | None]]:
        """Each record's files through its kind; a deleted record's files are taken away (path None). db: the
        connection of the transaction, for kinds whose files hold rows of other tables (files.transaction).
        forget: the transaction makes the user's text go; kinds take earlier lines out (forget_older)."""
        written = []
        self.transaction = db
        try:
            for entry in entries:
                if entry.body is None:
                    self.kinds[entry.kind].remove(self, entry)
                    written.append((entry, None))
                else:
                    written.append((entry, self.kinds[entry.kind].write(self, entry)))
                    older = getattr(self.kinds[entry.kind], "forget_older", None)
                    if forget and older is not None:
                        older(self, entry)
        finally:
            self.transaction = None
        return written

    def update_catalog(self, written: list[tuple[Entry, Path | None]]) -> None:
        """Note written records in index/catalog.sqlite3. A failure is only reported: the files are on disk, and
        the next start makes the catalog again from them."""
        if not written:
            return
        try:
            with self.catalog.tx() as db:
                for entry, path in written:
                    if path is None:
                        db.execute("DELETE FROM items WHERE kind=? AND id=?", (entry.kind, entry.id))
                        db.execute("DELETE FROM refs WHERE kind=? AND id=?", (entry.kind, entry.id))
                    else:
                        self._note(db, entry, path)
        except Exception as exc:
            # The catalog is rebuilt from the files; a failure here must not undo a write that is on disk.
            self.problem(f"CATALOG_NOT_UPDATED:{type(exc).__name__}")

    def _note(self, db, entry: Entry, path: Path) -> None:
        # A kind whose body names these fields otherwise says what its files show as status, basis and replaces.
        shown = getattr(self.kinds.get(entry.kind), "catalog_fields", None)
        fields = shown(entry) if shown is not None else entry.body
        status = fields.get("status")
        self.catalog.put(db, kind=entry.kind, identity=entry.id, project=entry.project, path=self.relative(path),
                         revision=entry.revision, status=status if isinstance(status, str) else None,
                         refs=references(fields))

    # --- reading -------------------------------------------------------------------------------------

    def scan(self) -> Scan:
        """Read every record of every kind from the files. The same record in two files is a duplicate:
        the higher revision is kept and both files are reported."""
        result = Scan()
        self._problems = []
        for kind in self.kinds.values():
            try:
                for entry, path in kind.read(self):
                    key = (entry.kind, entry.id)
                    if entry.body is None:
                        result.deleted[key] = entry.revision
                        continue
                    held = result.entries.get(key)
                    if held is not None:
                        result.duplicates.append(f"{entry.kind}:{entry.id}:{self.relative(held[1])}|{self.relative(path)}")
                        if held[0].revision >= entry.revision:
                            continue
                    result.entries[key] = (entry, path)
            except OSError as error:
                # A file another program holds shut: what was read of the kind stays, the rest waits for the next
                # start, and while a problem stands no row is deleted on the files' word (Store.bring_up_to_files).
                name = str(getattr(error, "filename", None) or "")
                name = name[4:] if name.startswith("\\\\?\\") else name  # the long-path form windows_io_path opens
                try:
                    where = self.relative(Path(name)) if name else ""
                except ValueError:
                    where = Path(name).name
                self.problem(f"FILE_NOT_READ:{getattr(kind, 'kind', '?')}:{where}:{type(error).__name__}")
        result.problems = list(self._problems)
        return result

    def rebuild_catalog(self, scan: Scan) -> None:
        """Build the catalog from a scan next to the one in use, then put it in its place, and note the rebuild
        in index/BUILD.json."""
        target = self.catalog.path
        fresh = target.with_name(target.name + ".new")
        if fresh.exists():
            fresh.unlink()
        with Catalog(fresh).tx() as db:
            for entry, path in scan.entries.values():
                self._note(db, entry, path)
        replace_file(fresh, target)

    def note_build(self, at: str, counts: Mapping[str, int]) -> None:
        payload = {"layout": LAYOUT, "rebuilt_at": at, "records": dict(sorted(counts.items()))}
        write_atomic(self.path_for("INDEX") / "BUILD.json",
                     json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8") + b"\n")

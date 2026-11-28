"""The catalog, index/catalog.sqlite3 (DATA_FILES.md, "Rebuilding"): for each record kept in files its kind, project,
file, revision and status, and its references in both directions. It is made from the files alone and may be
deleted at any time; DataFiles keeps it up to date as it writes and builds it again on a rebuild.
"""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3
from typing import Iterable, Iterator

SCHEMA = 1
_TABLES = """
CREATE TABLE IF NOT EXISTS items(kind TEXT NOT NULL, id TEXT NOT NULL, project TEXT NOT NULL, path TEXT NOT NULL,
  revision INTEGER NOT NULL, status TEXT, PRIMARY KEY(kind, id));
CREATE INDEX IF NOT EXISTS items_id ON items(id);
CREATE INDEX IF NOT EXISTS items_project ON items(project, kind);
CREATE TABLE IF NOT EXISTS refs(kind TEXT NOT NULL, id TEXT NOT NULL, relation TEXT NOT NULL, ref TEXT NOT NULL,
  ref_id TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS refs_from ON refs(kind, id);
CREATE INDEX IF NOT EXISTS refs_to ON refs(ref_id, relation);
"""


class Catalog:
    def __init__(self, path: Path | str):
        self.path = Path(path)

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.executescript(_TABLES)
            db.execute(f"PRAGMA user_version={SCHEMA}")
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def put(db: sqlite3.Connection, *, kind: str, identity: str, project: str, path: str, revision: int,
            status: str | None, refs: Iterable[tuple[str, str, str]]) -> None:
        """refs: (relation, the reference as written, the id it names)."""
        db.execute("INSERT INTO items VALUES(?,?,?,?,?,?) ON CONFLICT(kind, id) DO UPDATE SET project=excluded.project,"
                   " path=excluded.path, revision=excluded.revision, status=excluded.status",
                   (kind, identity, project, path, revision, status))
        db.execute("DELETE FROM refs WHERE kind=? AND id=?", (kind, identity))
        db.executemany("INSERT INTO refs VALUES(?,?,?,?,?)", [(kind, identity, *ref) for ref in refs])

    def revisions(self) -> dict[tuple[str, str], tuple[int, str]]:
        """Each record the catalog lists, with its revision and file; empty when there is no catalog or it cannot
        be read."""
        if not self.path.exists():
            return {}
        try:
            db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True, timeout=15)
            try:
                return {(kind, identity): (revision, path) for kind, identity, revision, path in
                        db.execute("SELECT kind, id, revision, path FROM items")}
            finally:
                db.close()
        except sqlite3.DatabaseError:
            return {}

    def find(self, identity: str) -> list[dict]:
        with self.tx() as db:
            return [dict(row) for row in db.execute("SELECT * FROM items WHERE id=? ORDER BY kind", (identity,))]

    def resting_on(self, identity: str) -> list[dict]:
        """The records whose basis names this id."""
        with self.tx() as db:
            return [dict(row) for row in db.execute(
                "SELECT kind, id, ref FROM refs WHERE ref_id=? AND relation='basis' ORDER BY kind, id", (identity,))]

    def conflicts(self) -> list[dict]:
        """Ids that two or more records say they replace: both stay, a person decides."""
        with self.tx() as db:
            rows = db.execute("SELECT ref_id, group_concat(kind || ':' || id, ' ') AS records FROM refs"
                              " WHERE relation='replaces' GROUP BY ref_id HAVING count(*) > 1 ORDER BY ref_id")
            return [{"replaced": row["ref_id"], "records": row["records"].split(" ")} for row in rows]


def replace_file(new: Path, target: Path) -> None:
    """Put a catalog built next to the one in use in its place."""
    os.replace(new, target)
    for suffix in ("-wal", "-shm"):
        leftover = Path(str(target) + suffix)
        if leftover.exists():
            leftover.unlink()

"""The vectors of a paper's chunks kept once more, for the search of research Q&A.

Step 02 (document_embed_embed.py) writes them here when it has written them to Chroma, and the window's process reads
them (research/ranking/piece_vectors.py makes the vectors of the research pieces from them). A question never asks
Chroma: that lives in the background service, where several papers are written at a time, and when its index breaks the
whole store is set aside.

One SQLite file next to Chroma's folder. A paper's rows are replaced together; a paper that has none here is searched
by its words. The texts are kept with the vectors, so that nobody has to open the paper's own files, which may lie on
another drive. The vectors are of length 1 and half precision.
"""
from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from memorive.documents.processing.config import COLLECTION, chroma_dir, now_iso
from memorive.platform.naming import paper_id_of_source

FILE = 'chunk_vectors.sqlite3'


def file_for(target: str = 'sandbox') -> Path:
    return chroma_dir(target).parent / FILE


def file_in(runtime_root: Path) -> Path:
    """The same file as another process finds it: CorePipelineExecutor keeps Chroma in this folder of its runtime root."""
    return runtime_root / 'vector-store' / FILE


@contextmanager
def _open(file: Path):
    with closing(sqlite3.connect(file, timeout=30, isolation_level=None)) as db:
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('CREATE TABLE IF NOT EXISTS papers(paper_id TEXT PRIMARY KEY,source_sha256 TEXT,model TEXT NOT NULL,kept_at TEXT NOT NULL)')
        db.execute('CREATE TABLE IF NOT EXISTS chunks(paper_id TEXT NOT NULL,n INTEGER NOT NULL,text TEXT NOT NULL,'
                   'vector BLOB NOT NULL,PRIMARY KEY(paper_id,n))')
        yield db


def keep(file: Path, paper_id: str, texts, vectors, *, model: str, source_sha256: str | None = None) -> None:
    """Keep a paper's chunk texts with their vectors, in place of what it had."""
    import numpy as np
    rows = np.asarray(vectors, dtype=np.float32)
    rows /= np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-12)
    file.parent.mkdir(parents=True, exist_ok=True)
    with _open(file) as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('DELETE FROM chunks WHERE paper_id=?', (paper_id,))
        db.executemany('INSERT INTO chunks VALUES(?,?,?,?)',
                       [(paper_id, n, text, row.astype(np.float16).tobytes()) for n, (text, row) in enumerate(zip(texts, rows))])
        db.execute('INSERT OR REPLACE INTO papers VALUES(?,?,?,?)', (paper_id, source_sha256, model, now_iso()))
        db.execute('COMMIT')


def forget(file: Path, paper_id: str) -> None:
    """Remove what is kept of a paper, before its vectors are made anew."""
    if file.is_file():
        with _open(file) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM chunks WHERE paper_id=?', (paper_id,))
            db.execute('DELETE FROM papers WHERE paper_id=?', (paper_id,))
            db.execute('COMMIT')


def papers(file: Path) -> dict[str, tuple[str | None, str]]:
    """{paper id: (the hash of its source file, when its vectors were kept)}; nothing when there is no file yet or it
    cannot be read."""
    if not file.is_file():
        return {}
    try:
        with _open(file) as db:
            return {paper: (source, at) for paper, source, at in db.execute('SELECT paper_id,source_sha256,kept_at FROM papers')}
    except sqlite3.Error:
        return {}


def papers_of_sources(file: Path, sources) -> dict[str, str]:
    """{hash of a source file: the paper made from it}, of those whose vectors are kept."""
    known = papers(file)
    by_source = {source.lower(): paper for paper, (source, _) in known.items() if source}
    of = {source: by_source.get(source.lower(), paper_id_of_source(source)) for source in sources}
    return {source: paper for source, paper in of.items() if paper in known}


def of_paper(file: Path, paper_id: str):
    """(the chunk texts of a paper, their vectors as rows), or None when nothing is kept of it."""
    import numpy as np
    if not file.is_file():
        return None
    with _open(file) as db:
        rows = db.execute('SELECT text,vector FROM chunks WHERE paper_id=? ORDER BY n', (paper_id,)).fetchall()
    if not rows:
        return None
    return [text for text, _ in rows], np.frombuffer(b''.join(v for _, v in rows), dtype=np.float16).reshape(len(rows), -1)


def copy_from_chroma(target: str = 'sandbox', *, stopped=lambda: False) -> int:
    """COMPATIBILITY (兼容): keep the vectors of the papers an earlier version processed; how many papers that were. No
    model is asked. Only the background service calls this, before it begins work: nothing else has Chroma open then."""
    database, file = chroma_dir(target) / 'chroma.sqlite3', file_for(target)
    file.parent.mkdir(parents=True, exist_ok=True)
    with _open(file):  # makes the file while nobody else needs it: papers embedded at the same time do not wait for that
        pass
    if not database.is_file():
        return 0
    with closing(sqlite3.connect(database)) as db:
        stored = {row[0] for row in db.execute(
            "SELECT DISTINCT m.string_value FROM collections AS c JOIN segments AS s ON s.collection = c.id "
            "JOIN embeddings AS e ON e.segment_id = s.id JOIN embedding_metadata AS m ON m.id = e.id "
            "WHERE c.name = ? AND s.type = 'urn:chroma:segment/metadata/sqlite' AND m.key = 'paper_id'", (COLLECTION[target],))}
    missing = sorted(p for p in stored - papers(file).keys() if p)
    if not missing:
        return 0
    import chromadb
    client = chromadb.PersistentClient(path=str(chroma_dir(target)))
    try:
        collection, copied = client.get_collection(COLLECTION[target]), 0
        for paper_id in missing:
            if stopped():
                break
            found = collection.get(where={'paper_id': paper_id}, include=['documents', 'metadatas', 'embeddings'])
            rows = sorted(zip(found['ids'], found['documents'], found['metadatas'], found['embeddings']), key=lambda r: r[0])
            if rows and all(isinstance(text, str) for _, text, _, _ in rows):
                keep(file, paper_id, [text for _, text, _, _ in rows], [vector for *_, vector in rows], model=rows[0][2]['embedding_model'])
                copied += 1
    finally:
        client.close()
    return copied

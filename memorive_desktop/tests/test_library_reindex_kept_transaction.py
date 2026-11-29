"""A concurrent reindex cannot attach one file's old excerpts to another file's hash."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import hashlib
from threading import Event, get_ident

from test_knowledge_files import data_root, workspace


def test_frozen_artifact_metadata_and_kept_chunks_commit_together(workspace, tmp_path, monkeypatch):
    root = tmp_path / "papers"
    root.mkdir()
    for name in ("first", "second"):
        (root / (name + ".md")).write_text(name + " synthetic content", encoding="utf8")
    def add(name):
        path = root / (name + ".md")
        return workspace.index.add_library_file("default", root=root, path=path, external_id="paper",
            expected_hash=hashlib.sha256(path.read_bytes()).hexdigest(), title=name, material_layer="cleaned")
    artifact = add("first")
    released, replaced = Event(), Event()
    original = workspace.store.tx
    reader = get_ident()
    @contextmanager
    def pause_after_reading_kept():
        looked = []
        with original() as db:
            if get_ident() == reader and not released.is_set():
                db.set_trace_callback(lambda sql: looked.append(sql) if "SELECT COUNT(*) FROM CHUNKS WHERE ARTIFACT_ID" in sql.upper() else None)
            yield db
        if looked:
            released.set()
            assert replaced.wait(10)

    monkeypatch.setattr(workspace.store, "tx", pause_after_reading_kept)
    def other_writer():
        assert released.wait(10)
        try:
            add("second")
        finally:
            replaced.set()
    with ThreadPoolExecutor(max_workers=1) as pool:
        other = pool.submit(other_writer)
        add("first")
        other.result(timeout=10)
    with original() as db:
        final = workspace.store.get("artifact", artifact["id"], db=db)
        chunks = [row["text"] for row in db.execute("SELECT text FROM chunks WHERE artifact_id=?", (artifact["id"],))]
    assert chunks == [final["title"] + " synthetic content"]
    assert final["content_hash"] == hashlib.sha256(chunks[0].encode()).hexdigest()

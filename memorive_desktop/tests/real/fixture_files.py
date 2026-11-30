"""Reuse a frozen product profile and verify every byte before opening it."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import stat


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def payload(root):
    for path in sorted(root.rglob("*"), key=lambda p:p.relative_to(root).as_posix().encode("utf-8")):
        if path.parent == root and path.name in ("manifest.jsonl", "manifest.sha256"):
            continue
        if path.is_symlink() or getattr(path, "is_junction", lambda:False)():
            raise ValueError("fixture contains an external link")
        if path.is_file():
            yield path


def manifest(root):
    rows = (dict(path=p.relative_to(root).as_posix(), bytes=p.stat().st_size, sha256=digest(p)) for p in payload(root))
    return b"".join((json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode() for row in rows)


def verify(root):
    expected = (root / "manifest.sha256").read_text(encoding="ascii").strip()
    contents = (root / "manifest.jsonl").read_bytes()
    if hashlib.sha256(contents).hexdigest() != expected or manifest(root) != contents:
        raise ValueError("fixture manifest or payload differs")
    return expected


def clone(root, destination):
    verify(root)
    if destination.exists() and any(p.is_file() or p.is_symlink() or getattr(p, "is_junction", lambda: False)()
                                    for p in destination.rglob("*")):
        raise ValueError("fixture copy requires a new or empty directory")
    shutil.copytree(root, destination, dirs_exist_ok=True)
    verify(destination)
    for path in payload(destination):
        path.chmod(path.stat().st_mode | stat.S_IWUSR)


def checkpoint_databases(root):
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() in (".db", ".sqlite", ".sqlite3"):
            with path.open("rb") as raw:
                if raw.read(16) != b"SQLite format 3\0":
                    continue
            db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)
            try:
                busy, pages, committed = db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
                if busy or pages != committed or db.execute("PRAGMA quick_check").fetchone() != ("ok",):
                    raise ValueError(f"database still has pending writes or failed validation: {path.name}")
            finally:
                db.close()


def stage(work, input_dir, dest, catalog):
    if dest.exists():
        raise FileExistsError(dest)
    dest.mkdir(parents=True)
    # Only persistent product data goes in the frozen fixture. The build profile uses
    # CLI-managed authentication. Account directories and the service endpoint live elsewhere.
    excluded = shutil.ignore_patterns("service-runtime", "prompt-cache-lanes", "memorive-structured-chat-*", "memorive-ocr-cli-*",
                                       "__pycache__", "*.lock", "*.lockfile", "*-shm", "*.tmp")
    for name in ("state", "vault", "ops", "docsandbox", "chroma", "session-sources"):
        src = work / name
        if src.exists():
            shutil.copytree(src, dest / name, ignore=excluded)
    papers = dest / "papers"
    papers.mkdir()
    for path in input_dir.iterdir():
        if path.is_file() and path.suffix.casefold() == ".pdf":
            shutil.copyfile(path, papers / path.name)
    anchors = input_dir / "anchors.json"
    if anchors.exists():
        shutil.copyfile(anchors, dest / "anchors.json")
    (dest / "catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    checkpoint_databases(dest)
    data = manifest(dest)
    (dest / "manifest.jsonl").write_bytes(data)
    (dest / "manifest.sha256").write_bytes(hashlib.sha256(data).hexdigest().encode("ascii") + b"\n")
    return verify(dest)


def make_read_only(root):
    for path in root.rglob("*"):
        if path.is_file():
            path.chmod(path.stat().st_mode & ~(stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH))

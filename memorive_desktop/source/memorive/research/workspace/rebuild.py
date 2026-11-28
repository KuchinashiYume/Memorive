"""Rebuild the index of a data folder from its files (DATA_FILES.md, "Rebuilding"), and compare a data folder's
structure before and after.

    python -m memorive.research.workspace.rebuild --data-root <folder> [--check]
    Memorive.exe --memo-rebuild-index --data-root <folder> [--check]

--check only reads, the database through a read-only connection: it says what the files hold, which rows are
ahead of their files and what is damaged; with no database it says so (WORKSPACE_DATABASE_MISSING) and makes none.
Without it the rows of every kind kept in files and index/catalog.sqlite3 are made again from the files; a
rebuild is refused while a row holds more than its files. A workspace database that cannot be read is moved
aside (research_workspace_v1.damaged-<n>.sqlite3, kept) and a new one is made from the files. Prints one JSON
object; exit 0 when done, 2 when refused or the folder is not a data folder.

From Python: run(data_root) rebuilds, run(data_root, check=True) reports, structure(data_root) gives what a
rebuild must keep, as plain data two calls can be compared by ==.
"""
import argparse
import json
import os
import sqlite3
import sys
from pathlib import Path

from memorive.platform.folders.policy import ProfileFolderManager
from memorive.research.workspace.file_kinds import data_files
from memorive.research.workspace.store import Store, rows_behind

DATABASE = 'research_workspace_v1.sqlite3'


def _workspace(data_root):
    folders = ProfileFolderManager(Path(data_root))
    root = folders.path_for('WORKSPACE') / 'research_workspace'
    if not root.is_dir() and not folders.path_for('PROJECTS').is_dir():
        raise ValueError('REBUILD_NOT_A_DATA_FOLDER')
    return root


def _read_only(path):
    return Path(path).resolve().as_uri() + '?mode=ro'


def _readable(path):
    if not path.exists():
        return True
    try:
        db = sqlite3.connect(_read_only(path), uri=True, timeout=15)
        try:
            return db.execute('PRAGMA quick_check').fetchone()[0] == 'ok'
        finally:
            db.close()
    except sqlite3.DatabaseError:
        return False


def _move_aside(root):
    number = 1
    while (root / f'research_workspace_v1.damaged-{number}.sqlite3').exists():
        number += 1
    target = root / f'research_workspace_v1.damaged-{number}.sqlite3'
    os.replace(root / DATABASE, target)
    for suffix in ('-wal', '-shm'):
        leftover = root / (DATABASE + suffix)
        if leftover.exists():
            os.replace(leftover, root / (target.name + suffix))
    return target.name


def _check_evidence_with(store):
    """Give the data files the check of excerpts the research workspace gives them (WorkMemory.evidence_state): a
    rebuild makes STATE.md again, and the page says which records rest on excerpts that changed or are gone."""
    from types import SimpleNamespace
    from memorive.research.workspace.evidence import EvidenceIndex
    from memorive.research.workspace.work_memory import WorkMemory
    store.files.evidence_state = WorkMemory(SimpleNamespace(store=store, index=EvidenceIndex(store))).evidence_state


def run(data_root, *, check=False):
    root = _workspace(data_root)
    if check:
        files = data_files(root)
        scan = files.scan()
        counts = {}
        for kind, _identity in scan.entries:
            counts[kind] = counts.get(kind, 0) + 1
        found = {'records': counts, 'files_behind': [], 'duplicates': scan.duplicates, 'problems': list(scan.problems),
                 'covers': sorted(files.kinds)}
        if not (root / DATABASE).exists():
            return dict(found, problems=found['problems'] + ['WORKSPACE_DATABASE_MISSING'])
        if not _readable(root / DATABASE):
            return dict(found, problems=found['problems'] + ['WORKSPACE_DATABASE_DAMAGED'])
        db = sqlite3.connect(_read_only(root / DATABASE), uri=True, timeout=15)
        db.row_factory = sqlite3.Row
        try:
            _revisions, found['files_behind'] = rows_behind(files, db, scan)
        finally:
            db.close()
        return found
    moved = None if _readable(root / DATABASE) else _move_aside(root)
    # A new database takes the records from the files as it is made (Store.__init__); a write a crash stopped in
    # its middle is settled first, as at a start.
    store = Store(root, files=data_files(root))
    _check_evidence_with(store)
    store.bring_up_to_files()
    result = store.rebuild_from_files()
    return dict(result, damaged_moved_aside=moved) if moved else result


def structure(data_root):
    """What a rebuild must keep, read without writing: every row of the workspace's object table (projects,
    material, conversations, answers and their versions, knowledge and its states, memory, working memory,
    agent clients and what they may reach), the chunks the research search cites, and the catalog. Lists are
    sorted, so two calls compare with ==; duplicates in the files are listed separately."""
    root = _workspace(data_root)
    result = {'objects': [], 'chunks': [], 'catalog': [], 'references': [], 'duplicates': []}
    database = root / DATABASE
    if database.exists():
        db = sqlite3.connect(_read_only(database), uri=True, timeout=15)
        try:
            result['objects'] = [list(r) for r in db.execute(
                'SELECT kind,id,project,revision,updated,body FROM objects ORDER BY kind,id')]
            result['chunks'] = [list(r) for r in db.execute(
                'SELECT id,artifact_id,project,text,line_start,line_end,page,hash FROM chunks ORDER BY id')]
        finally:
            db.close()
    files = data_files(root)
    if files is not None:
        result['duplicates'] = sorted(files.scan().duplicates)
        if files.catalog.path.exists():
            db = sqlite3.connect(_read_only(files.catalog.path), uri=True, timeout=15)
            try:
                result['catalog'] = [list(r) for r in db.execute(
                    'SELECT kind,id,project,path,revision,status FROM items ORDER BY kind,id')]
                result['references'] = [list(r) for r in db.execute(
                    'SELECT kind,id,relation,ref,ref_id FROM refs ORDER BY kind,id,relation,ref')]
            finally:
                db.close()
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(prog='memo-rebuild-index')
    parser.add_argument('--data-root', required=True, type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args(argv)
    try:
        result = dict(run(args.data_root, check=args.check), status='CHECKED' if args.check else 'REBUILT')
        code = 0
    except ValueError as error:
        result, code = {'status': 'REFUSED', 'reason': str(error)}, 2
    sys.stdout.write(json.dumps(result, ensure_ascii=False, sort_keys=True) + '\n')
    return code


if __name__ == '__main__':
    raise SystemExit(main())

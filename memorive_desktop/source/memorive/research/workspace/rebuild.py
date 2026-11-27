"""Rebuild the index of a data folder from its files (DATA_FILES.md, "Rebuilding").

    python -m memorive.research.workspace.rebuild --data-root <folder> [--check]
    Memorive.exe --memo-rebuild-index --data-root <folder> [--check]

--check only reads: it says what the files hold, which rows are ahead of their files and what is damaged.
Without it the rows of every kind kept in files and index/catalog.sqlite3 are made again from the files; a
rebuild is refused while a row holds more than its files. Prints one JSON object; exit 0 when done, 2 when
refused or the folder is not a data folder.
"""
import argparse
import json
import sys
from pathlib import Path

from memorive.platform.folders.policy import ProfileFolderManager
from memorive.research.workspace.file_kinds import data_files
from memorive.research.workspace.store import Store


def run(data_root, *, check=False):
    root = ProfileFolderManager(Path(data_root)).path_for('WORKSPACE') / 'research_workspace'
    if not (root / 'research_workspace_v1.sqlite3').is_file():
        raise ValueError('REBUILD_NOT_A_DATA_FOLDER')
    store = Store(root, files=data_files(root))
    if check:
        scan = store.files.scan()
        with store.read() as db:
            _revisions, behind = store._behind(db, scan)
        counts = {}
        for kind, _identity in scan.entries:
            counts[kind] = counts.get(kind, 0) + 1
        return {'records': counts, 'files_behind': behind, 'duplicates': scan.duplicates, 'problems': scan.problems}
    return store.rebuild_from_files()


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

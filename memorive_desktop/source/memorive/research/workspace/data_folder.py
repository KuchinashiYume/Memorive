"""The data folder on the settings page (memo.memory_folder, memo.memory_folder_open,
memo.rebuild_index). memo.memory_folder lists each project with its memory folder and the folders of the
user's own it is bound to (project_folders.py). The rebuild (rebuild.py) runs on the workspace's Store in its own thread; its
transaction holds the database, so other writes wait up to the busy timeout and can be retried, while
reads go on.
"""
import os
from pathlib import Path
import threading

from memorive.research.workspace.store import now

WAITING, RUNNING, DONE, REFUSED = 'WAITING', 'RUNNING', 'DONE', 'REFUSED'


class DataFolder:
    def __init__(self, workspace):
        self.workspace = workspace
        self.rebuild = None  # the last rebuild or check, as memo.memory_folder gives it
        self._lock = threading.Lock()

    @property
    def files(self):
        return self.workspace.store.files

    def _folders(self):
        return dict(self.files.kinds['project'].known(self.files))

    def state(self):
        with self._lock:
            rebuild = dict(self.rebuild) if self.rebuild else None
        if self.files is None:
            return {'path': None, 'projects': [], 'rebuild': rebuild, 'reason': 'NOT_A_DATA_FOLDER'}
        folders = self._folders()
        # bound: the folders of the user's own the project is bound to (project_folders.py), where the page unbinds them
        projects = [{'id': row['id'], 'name': row['name'], 'path': str(folders[row['id']]) if row['id'] in folders else None,
                     'bound': [f['path'] for f in row.get('folders', []) if isinstance(f, dict) and f.get('path')]}
                    for row in self.workspace.store.list('project')]
        return {'path': str(self.files.path_for('PROJECTS')), 'projects': sorted(projects, key=lambda p: p['name']),
                'rebuild': rebuild}

    def open(self, project=None):
        if self.files is None:
            return {'ok': False, 'reason': 'NOT_A_DATA_FOLDER'}
        if project is None:
            folder = self.files.path_for('PROJECTS')
            folder.mkdir(parents=True, exist_ok=True)
        else:
            folder = self._folders().get(project)
            if folder is None or not Path(folder).is_dir():
                return {'ok': False, 'reason': 'PROJECT_FOLDER_NOT_FOUND'}
        if not hasattr(os, 'startfile'):
            return {'ok': False, 'reason': 'OPEN_FOLDER_UNAVAILABLE', 'folder': str(folder)}
        self.open_folder(str(folder))
        return {'ok': True, 'folder': str(folder)}

    def open_folder(self, folder):
        """Explorer at the folder. The desktop puts its own here, which a test window keeps from opening
        anything (desktop/api/system_open.py)."""
        os.startfile(folder)

    def start(self, check=False):
        """memo.rebuild_index: rebuild from the files (or with check only report) in a thread; at once it says WAITING,
        or what is under way already."""
        if self.files is None:
            return {'state': REFUSED, 'reason': 'REBUILD_NOT_A_DATA_FOLDER'}
        with self._lock:
            if self.rebuild and self.rebuild['state'] in {WAITING, RUNNING}:
                return dict(self.rebuild)
            pending = {'state': WAITING, 'check': bool(check), 'started': now(), 'finished': None, 'records': {},
                       'duplicates': 0, 'problems': 0, 'files_behind': 0, 'damaged_moved_aside': None, 'reason': None}
            threading.Thread(target=self._run, args=(bool(check),), name='memo-rebuild-index', daemon=True).start()
            self.rebuild = pending
            return dict(pending)

    def _run(self, check):
        with self._lock:
            self.rebuild['state'] = RUNNING
        store = self.workspace.store
        try:
            if check:
                scan = store.files.scan()
                with store.read() as db:
                    _revisions, behind = store._behind(db, scan)
                counts = {}
                for kind, _identity in scan.entries:
                    counts[kind] = counts.get(kind, 0) + 1
                done = {'records': counts, 'duplicates': len(scan.duplicates), 'problems': len(scan.problems),
                        'files_behind': len(behind)}
            else:
                # A write a crash stopped in its middle is settled first, as at a start (rebuild.run does the same).
                store.bring_up_to_files()
                report = store.rebuild_from_files()
                done = {'records': report['records'], 'duplicates': len(report['duplicates']),
                        'problems': len(report['problems'])}
            outcome = dict(done, state=DONE)
        except ValueError as error:
            outcome = {'state': REFUSED, 'reason': str(error).split(':', 1)[0]}
        except BaseException as error:  # the database was busy past its timeout, a file could not be written
            outcome = {'state': REFUSED, 'reason': 'REBUILD_FAILED:' + type(error).__name__}
            if not isinstance(error, Exception):
                with self._lock:
                    self.rebuild.update(outcome, finished=now())
                raise
        with self._lock:
            self.rebuild.update(outcome, finished=now())

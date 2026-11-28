"""The data folder as the settings page shows it (memo.memory_folder, memo.memory_folder_open, memo.rebuild_index):
where the projects' memory folders are, opening them in Explorer, and rebuilding the index from the files.

The rebuild runs on the workspace's own Store in a thread of its own (rebuild.py describes it). Its transaction holds
the database: other writes wait for it (up to the store's busy timeout, then fail and can be tried again), reads go on.
memo.memory_folder reports how far it is, as storage.list reports a merge of originals.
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
        """{project id: folder} of the projects that have one, from their project.json files."""
        return dict(self.files.kinds['project'].known(self.files))

    def state(self):
        """memo.memory_folder: the projects folder, one line per project, and the last rebuild."""
        with self._lock:
            rebuild = dict(self.rebuild) if self.rebuild else None
        if self.files is None:
            return {'path': None, 'projects': [], 'rebuild': rebuild, 'reason': 'NOT_A_DATA_FOLDER'}
        folders = self._folders()
        projects = [{'id': row['id'], 'name': row['name'], 'path': str(folders[row['id']]) if row['id'] in folders else None}
                    for row in self.workspace.store.list('project')]
        return {'path': str(self.files.path_for('PROJECTS')), 'projects': sorted(projects, key=lambda p: p['name']),
                'rebuild': rebuild}

    def open(self, project=None):
        """memo.memory_folder_open: the projects folder, or one project's folder, in Explorer."""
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
        os.startfile(str(folder))
        return {'ok': True, 'folder': str(folder)}

    def start(self, check=False):
        """memo.rebuild_index: rebuild from the files (or with check only report) in a thread; at once it says WAITING,
        or what is under way already."""
        if self.files is None:
            return {'state': REFUSED, 'reason': 'REBUILD_NOT_A_DATA_FOLDER'}
        with self._lock:
            if self.rebuild and self.rebuild['state'] in {WAITING, RUNNING}:
                return dict(self.rebuild)
            self.rebuild = {'state': WAITING, 'check': bool(check), 'started': now(), 'finished': None, 'records': {},
                            'duplicates': 0, 'problems': 0, 'files_behind': 0, 'damaged_moved_aside': None, 'reason': None}
            result = dict(self.rebuild)
        threading.Thread(target=self._run, args=(bool(check),), name='memo-rebuild-index', daemon=True).start()
        return result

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

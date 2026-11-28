"""Research projects kept in files: projects/[P-xxxx] <name>/project.json (DATA_FILES.md).

project.json holds the project's row: its id, revision and time of change, and the fields of its body (name,
vault, index_epoch ...) as they are. The folder is named once, when the project is first written; renaming the
project changes project.json only. Registered in file_kinds.py.
"""
import json
from pathlib import Path
import re

from memorive.platform.naming import display_title
from memorive.platform.records.datafiles import Entry
from memorive.platform.records.ids import pick_label
from memorive.platform.records.lines import remove_file, write_atomic

SCHEMA = 1
_OWN = ('id', 'kind', 'schema', 'revision', 'updated')
_LABEL = re.compile(r'^\[(P-[0-9A-Z]{4,8})\] ')


class ProjectFiles:
    kind = 'project'

    def __init__(self):
        self._folders = None  # project id -> its folder, read from the project.json files once

    def known(self, files):
        """Each project id with its folder, read from the project.json files once."""
        if self._folders is None:
            self._folders = {}
            for entry, path in self.read(files):
                self._folders[entry.id] = path.parent
        return self._folders

    def folder(self, files, identity, name):
        known = self.known(files)
        if identity not in known:
            root = files.path_for('PROJECTS')
            taken = {m.group(1) for m in (_LABEL.match(p.name) for p in root.iterdir()) if m} if root.is_dir() else set()
            title = display_title(name) if isinstance(name, str) and name.strip() else ''
            known[identity] = root / f'[{pick_label("P", identity, taken)}] {title or identity}'.rstrip()
        return known[identity]

    def write(self, files, entry):
        body = dict(entry.body)
        if any(key in body for key in _OWN):
            raise ValueError('PROJECT_FILE_FIELD_TAKEN')
        payload = dict(body, id=entry.id, kind='project', schema=SCHEMA, revision=entry.revision, updated=entry.updated)
        path = self.folder(files, entry.id, body.get('name')) / 'project.json'
        write_atomic(path, json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode('utf-8') + b'\n')
        return path

    def remove(self, files, entry):
        """Projects are not deleted in v2.00; this undoes a new project whose write a crash stopped before its
        commit (Store._settle_unfinished). The folder stays, empty, for the user to clear."""
        folder = self.known(files).pop(entry.id, None)
        if folder is not None:
            remove_file(folder / 'project.json')

    def read(self, files):
        root = files.path_for('PROJECTS')
        if not root.is_dir():
            return
        for folder in sorted(root.iterdir()):
            path = folder / 'project.json'
            if not path.is_file():
                continue
            try:
                payload = json.loads(path.read_text(encoding='utf-8'))
                identity, revision, updated = payload['id'], payload['revision'], payload['updated']
                if payload.get('kind') != 'project' or not isinstance(identity, str) or not isinstance(revision, int) \
                        or not isinstance(updated, str):
                    raise ValueError
            except (OSError, ValueError, KeyError, TypeError):
                files.problem('PROJECT_FILE_INVALID:' + files.relative(path))
                continue
            body = {k: v for k, v in payload.items() if k not in _OWN}
            yield Entry('project', identity, identity, body, revision, updated), path

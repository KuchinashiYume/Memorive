"""A project's working memory kept in files (DATA_FILES.md), in projects/[P-xxxx] <name>/work/: works,
records, every saved version (never changed) and filed inbox.md notes (work_inbox, id the sha256 of
inbox.md then, written before it is emptied). Line records (platform/records/lines.py) of the rows
work_memory.py writes. The last line of an id is the record, also at a lower revision (undoing a
stopped write appends the database's version), and all lines of one record stay in the month file of
its first line. Deletion lines only undo a stopped write. STATE.md is made again after each commit
for agents and the user; nothing reads it back. Registered in file_kinds.py.
"""
from __future__ import annotations

import os
from pathlib import Path

from memorive.platform.records.lines import append, current, month_file, read_lines, write_atomic

SCHEMA = 1
_OWN = ('id', 'schema', 'revision', 'updated')
_DELETED = 'deleted'
STATE, CONVENTIONS, INBOX = 'STATE.md', 'conventions.md', 'inbox.md'
# The two files of the user and of agents; memo writes each once, when the project's first work is written.
CONVENTIONS_START = ('# Conventions\n\nHow you want agents to work in this project, in your own words. memo gives this file to '
                     'every agent that goes on with a work here (memo_work_resume) and never changes it.\n')
INBOX_LINE = '---'
INBOX_START = ('# Notes waiting for memo\n\nWhen memo is not running, an agent writes below the line what it would have '
               'recorded. The next agent that reaches memo writes them down with memo_work_update and the part below the '
               f'line is emptied.\n\n{INBOX_LINE}\n')


def _project_folder(files, project):
    return files.kinds['project'].folder(files, project, None)


class _WorkLines:
    kind = ''
    own_kind = True  # the line's kind is the file kind; False: the body brings its own (a record's kind)

    def _file(self, folder, entry) -> Path:
        raise NotImplementedError

    def _files(self, folder) -> list[Path]:
        raise NotImplementedError

    def write(self, files, entry):
        body = dict(entry.body)
        if any(key in body for key in _OWN + (_DELETED,) + (('kind',) if self.own_kind else ())):
            raise ValueError('WORK_FILE_FIELD_TAKEN')
        if body.get('project') != entry.project:
            raise ValueError('WORK_FILE_PROJECT_MISMATCH')
        line = dict(body, id=entry.id, schema=SCHEMA, revision=entry.revision, updated=entry.updated)
        if self.own_kind:
            line['kind'] = self.kind
        folder = _project_folder(files, entry.project)
        path = self._file(folder / 'work', entry)
        append(path, line)
        _write_once(folder)
        return path

    def remove(self, files, entry):
        """Writes a deletion line in the record's file, only to undo a work or record a stopped write had begun
        (Store._settle_unfinished); one no file holds needs none.
        """
        folder = _project_folder(files, entry.project) / 'work'
        held = [path for path in self._files(folder) if any(r.get('id') == entry.id for r in read_lines(path).records)]
        if held:
            append(held[-1], {'id': entry.id, 'kind': self.kind, 'schema': SCHEMA, 'revision': entry.revision,
                              'updated': entry.updated, 'project': entry.project, _DELETED: True})

    def read(self, files):
        """Each record's last line; a deletion has no body. Of an id in two files (written before all lines went
        to one), the later file counts.
        """
        from memorive.platform.records.datafiles import Entry
        root = files.path_for('PROJECTS')
        if not root.is_dir():
            return
        for folder in sorted(p for p in root.iterdir() if p.is_dir()):
            found = {}
            for path in self._files(folder / 'work'):
                for line in self._lines(files, path):
                    found[line['id']] = (line, path)
            for identity, (line, path) in found.items():
                if line.get(_DELETED):
                    yield Entry(self.kind, identity, line['project'], None, line['revision'], line['updated']), path
                    continue
                body = {k: v for k, v in line.items() if k not in _OWN + (_DELETED,) + (('kind',) if self.own_kind else ())}
                yield Entry(self.kind, identity, body['project'], body, line['revision'], line['updated']), path

    def _lines(self, files, path):
        """The lines of one file as they are now: the last line of each id."""
        lines = read_lines(path)
        for problem in lines.problems:
            files.problem(f'{problem}:{files.relative(path)}')
        last = {}
        for line in lines.records:
            if (self.own_kind and line.get('kind') != self.kind) or not isinstance(line.get('revision'), int) \
                    or not isinstance(line.get('updated'), str) or not isinstance(line.get('project'), str):
                files.problem(f'WORK_LINE_INVALID:{files.relative(path)}:{line.get("id")}')
                continue
            last.pop(line['id'], None)  # in the order of their last lines
            last[line['id']] = line
        return last.values()

    def now(self, folder) -> dict:
        """The rows of a project folder as they are now, by id, read from the files (deleted ones left out)."""
        rows = {}
        for path in self._files(Path(folder) / 'work'):
            rows.update(current(read_lines(path).records))
        return {identity: line for identity, line in rows.items() if not line.get(_DELETED)}

    def before(self, files, identity, project, revision):
        """The record before a stopped write: the id's last line before the first at that revision or later
        (Entry without a body for a deletion), or None if the write made it. Read from files only: the
        database may hold the stopped write already (a start that could not read the write's note, or a
        database made again from the files before the note was settled).
        """
        earlier = None
        for path in self._files(_project_folder(files, project) / 'work'):
            for line in read_lines(path).records:
                if line.get('id') != identity:
                    continue
                if not isinstance(line.get('revision'), int) or line['revision'] >= revision:
                    return self._entry(identity, earlier)
                earlier = line
        return self._entry(identity, earlier)

    def _entry(self, identity, line):
        from memorive.platform.records.datafiles import Entry
        if line is None:
            return None
        if line.get(_DELETED):
            return Entry(self.kind, identity, line['project'], None, line['revision'], line['updated'])
        body = {k: v for k, v in line.items() if k not in _OWN + (_DELETED,) + (('kind',) if self.own_kind else ())}
        return Entry(self.kind, identity, body['project'], body, line['revision'], line['updated'])


class WorkFiles(_WorkLines):
    kind = 'work'

    def _file(self, folder, entry):
        return folder / 'works.jsonl'

    def _files(self, folder):
        path = folder / 'works.jsonl'
        return [path] if path.is_file() else []

    def refresh(self, files, every):
        """Makes STATE.md again for projects with working memory after records came from files
        (Store._refresh_pages); every=False only makes missing pages.
        """
        for project, folder in files.kinds['project'].known(files).items():
            if not (folder / 'work').is_dir() or (not every and (folder / STATE).is_file()):
                continue
            try:
                write_state(folder, self, files.kinds['work_record'], files.evidence_state, project)
            except OSError as error:
                files.problem(f'WORK_STATE_NOT_WRITTEN:{type(error).__name__}')


class _ByMonth(_WorkLines):
    folder_name = ''

    def _file(self, folder, entry):
        # The month the record was first written: all its lines in one file, so the last one is the record now.
        return month_file(folder / self.folder_name, entry.body.get('first_at') or entry.body.get('at') or entry.updated)

    def _files(self, folder):
        below = folder / self.folder_name
        return sorted(below.glob('????-??.jsonl')) if below.is_dir() else []


class WorkRecordFiles(_ByMonth):
    kind = 'work_record'
    own_kind = False
    folder_name = 'records'

    @staticmethod
    def catalog_fields(entry):
        """The excerpts a record rests on (evidence) are its basis in the catalog."""
        return {'basis': [{'ref': e['id']} for e in entry.body.get('evidence') or () if isinstance(e, dict) and e.get('id')]}


class WorkVersionFiles(_ByMonth):
    kind = 'work_version'
    folder_name = 'versions'


class WorkInboxFiles(_ByMonth):
    kind = 'work_inbox'
    folder_name = 'inbox'


def _write_once(folder):
    for name, start in ((CONVENTIONS, CONVENTIONS_START), (INBOX, INBOX_START)):
        if not (folder / name).exists():
            write_atomic(folder / name, start.encode('utf-8'))


def start_files(files, project):
    """STATE.md, conventions.md and inbox.md of a project that has no work yet, for a folder bound to it
    (project_folders.py) to point to; files already there stay as they are."""
    folder = _project_folder(files, project)
    _write_once(folder)
    if not (folder / STATE).exists():
        write_state(folder, files.kinds['work'], files.kinds['work_record'])


# STATE.md -----------------------------------------------------------------------------------------------

def state_after_commit(files, project, evidence_state=None):
    """Makes STATE.md again after an update commits, not while lines are written: a crash between could
    leave a page saying more than the records, and an update of several lines would make it several times.
    A failure is noted; the next update makes it.
    """
    try:
        write_state(_project_folder(files, project), files.kinds['work'], files.kinds['work_record'], evidence_state, project)
    except OSError as error:
        files.problem(f'WORK_STATE_NOT_WRITTEN:{type(error).__name__}')


def write_state(folder, works, records, evidence_state=None, project=None):
    """Makes STATE.md from the work files. evidence_state(project, excerpt) gives '' or changed / gone; with
    it, an unfinished work says how many records rest on such excerpts.
    """
    from memorive.research.workspace.work_memory import STATUSES
    shown = [w for w in works.now(folder).values() if w.get('status') in STATUSES]
    shown.sort(key=lambda w: (STATUSES.index(w['status']), w.get('first_at', ''), w['id']))
    every = records.now(folder).values()
    conventions = sorted((r for r in every if r.get('kind') == 'convention'), key=lambda r: (r.get('first_at', ''), r['id']))
    not_now = {}  # work id -> {changed: records, gone: records}
    if evidence_state is not None:
        for record in every:
            states = {evidence_state(project, e) for e in record.get('evidence') or []} - {''}
            for state in states:
                counts = not_now.setdefault(record.get('work_id'), {})
                counts[state] = counts.get(state, 0) + 1
    lines = ['# Where this project stands', '',
             'Made by memo from work/ after each change; do not edit it, it is made again. The conventions you write '
             'yourself go in conventions.md.', '']
    for status, title in (('active', 'Being done'), ('paused', 'Put aside'), ('done', 'Done')):
        group = [w for w in shown if w['status'] == status]
        if not group:
            continue
        lines += [f'## {title}', '']
        for work in group:
            lines.append(f"- **{work.get('name', '')}** ({work['id']}, version {work.get('version')}, "
                         f"{(work.get('last_by') or work.get('by') or {}).get('name', '')} {work.get('last_at') or work.get('at', '')})")
            if status != 'done' and work.get('next_step'):
                lines.append(f"  Next: {work['next_step']}")
            counts = not_now.get(work['id']) if status != 'done' else None
            if counts:
                said = [f"{counts[s]} rest on excerpts that {word}" for s, word in (('changed', 'changed'), ('gone', 'are gone'))
                        if counts.get(s)]
                lines.append(f"  Records: {'; '.join(said)} (memo_work_resume shows which)")
        lines.append('')
    if conventions:
        lines += ['## Conventions recorded by agents', '']
        for record in conventions:
            when = record.get('action') if record.get('applies') == 'action' else record.get('applies', '')
            lines.append(f"- {record.get('text', '')} ({record['id']}; {when})")
        lines.append('')
    write_atomic(Path(folder) / STATE, '\n'.join(lines).encode('utf-8'))


# conventions.md and inbox.md -------------------------------------------------------------------------------

def user_conventions(folder) -> str:
    """What the user wrote in conventions.md; "" while it is as memo made it, or missing."""
    try:
        text = (Path(folder) / CONVENTIONS).read_text(encoding='utf-8-sig').replace('\r\n', '\n')
    except OSError:
        return ''
    return '' if text.strip() == CONVENTIONS_START.strip() else text.strip()


def inbox_notes(folder) -> tuple[str, str]:
    """The notes below the line of inbox.md, and the sha256 of the whole file to empty it with; ("", "") if none."""
    import hashlib
    try:
        data = (Path(folder) / INBOX).read_bytes()
    except OSError:
        return '', ''
    text = data.decode('utf-8-sig', errors='replace').replace('\r\n', '\n')
    _head, line, notes = text.partition('\n' + INBOX_LINE + '\n')
    notes = (notes if line else text).strip()
    return (notes, hashlib.sha256(data).hexdigest()) if notes else ('', '')


def empty_inbox(folder, sha256: str) -> bool:
    """Empties the part below the line if inbox.md still has sha256 (inbox_notes); the notes are already in
    work_inbox. The file is moved aside and checked there, so an editor saving meanwhile writes a new one
    that stays. One held open is not emptied, and the committed update succeeds with inbox_emptied false.
    """
    import hashlib
    path = Path(folder) / INBOX
    from uuid import uuid4
    aside = path.with_name(f'{INBOX}.filing-{sha256[:12]}-{uuid4().hex}')
    try:
        os.replace(path, aside)
    except OSError:
        return False
    try:
        same = hashlib.sha256(aside.read_bytes()).hexdigest() == sha256
    except OSError:
        same = False
    if not same:
        # Changed after it was read: it goes back, unless an editor has written a new one meanwhile (then both stay).
        try:
            if not path.exists():
                os.replace(aside, path)
        except OSError:
            pass
        return False
    try:
        with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_BINARY', 0)), 'wb') as stream:
            stream.write(INBOX_START.encode('utf-8'))
    except FileExistsError:
        pass  # an editor saved a new inbox.md meanwhile: it is kept
    except OSError:
        try:
            os.replace(aside, path)  # nothing written: the notes stay where they were (kept in work_inbox too)
        except OSError:
            pass
        return False
    try:
        os.remove(aside)
    except OSError:
        pass
    return True

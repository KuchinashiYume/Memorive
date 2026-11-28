"""The working memory of a project kept in files (DATA_FILES.md): projects/[P-xxxx] <name>/work/.

  work/works.jsonl            the works: one line each time one is saved
  work/records/2026-11.jsonl  their records, by the month the line was written
  work/versions/2026-11.jsonl each version of a work or a record as it was saved (work_version), never changed
  work/inbox/2026-11.jsonl    notes of inbox.md that were written down (work_inbox, id the sha256 of inbox.md then): the
                              notes as they were and the records they became, written before inbox.md is emptied

Line records (memorive/platform/records/lines.py): a line is the row's body as work_memory.py writes it, with id,
schema, revision and updated added, and kind for a work and a version (a record has its own kind: decision,
convention ...). The last line of an id is the record as it is now (DATA_FILES.md), also when its revision is
lower: undoing a write that a crash stopped appends the version the database has. Every line of one record is in
the month file of the month it was first written, so its last line is in one file. A deletion is a line with
deleted true; it is only written to undo a work or record that a stopped write had begun (v2.00 deletes none). Next to the folder, STATE.md is made again after each update has committed (state_after_commit): the
works and the conventions, for an agent to read first and for the user to look at; nothing reads it back.
Registered in file_kinds.py.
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
    """The project's folder; the project's own file kind names it (project_files.py)."""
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
        """A deletion line in the file that holds the record: only the start writes one, to undo a work or record
        that a stopped write had begun (Store._settle_unfinished). A record no file holds needs none."""
        folder = _project_folder(files, entry.project) / 'work'
        held = [path for path in self._files(folder) if any(r.get('id') == entry.id for r in read_lines(path).records)]
        if held:
            append(held[-1], {'id': entry.id, 'kind': self.kind, 'schema': SCHEMA, 'revision': entry.revision,
                              'updated': entry.updated, 'project': entry.project, _DELETED: True})

    def read(self, files):
        """Each record as its files have it now: its last line; a deletion gives an entry without a body. Of an id in
        two files (written before every line of a record went to one), the later file counts."""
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
        """The record as its files had it before a write that a crash stopped (Store._settle_unfinished): of the id's
        lines, the last one before the first at that revision or later, as an Entry (without a body when that line
        is a deletion); None when there is no earlier line (the write made the record). Read from the files only:
        the database may hold the stopped write already (a start that could not read the write's note, or a
        database made again from the files before the note was settled)."""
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
        """STATE.md of each project with working memory, made again once its records came from the files (a
        start that brought rows up or exported them, a rebuild; Store._refresh_pages); every=False makes only
        the pages that are missing."""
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
    """Make STATE.md of a project again, once an update has committed (work_memory.py). Not while the lines are
    written: a crash between them would leave a page that says more than the records hold, and one update of
    several lines would make it several times. A page that cannot be written is noted; the next update makes it."""
    try:
        write_state(_project_folder(files, project), files.kinds['work'], files.kinds['work_record'], evidence_state, project)
    except OSError as error:
        files.problem(f'WORK_STATE_NOT_WRITTEN:{type(error).__name__}')


def write_state(folder, works, records, evidence_state=None, project=None):
    """Make STATE.md of a project folder again from its work files. evidence_state(project, excerpt): '' while an
    excerpt a record rests on is the one it was written from, else changed or gone (work_memory.py); with it, a
    work not done says how many of its records rest on excerpts that are not."""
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
    """Empty the part below the line if inbox.md is still what was read (sha256 from inbox_notes); the notes are
    kept already (work_inbox). inbox.md is first moved aside and checked there: an editor that saves meanwhile
    writes a new inbox.md, which is left as it is. A file another program holds open cannot be moved: it is not
    emptied, and the update (committed already) still succeeds with inbox_emptied false."""
    import hashlib
    path = Path(folder) / INBOX
    aside = path.with_name(f'{INBOX}.filing-{sha256[:12]}')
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

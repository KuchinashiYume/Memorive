"""The working memory of a project kept in files (DATA_FILES.md): projects/[P-xxxx] <name>/work/.

  work/works.jsonl            the works: one line each time one is saved
  work/records/2026-11.jsonl  their records, by the month the line was written
  work/versions/2026-11.jsonl each version of a work or a record as it was saved (work_version), never changed

Line records (memorive/platform/records/lines.py): a line is the row's body as work_memory.py writes it, with id,
schema, revision and updated added, and kind for a work and a version (a record has its own kind: decision,
convention ...). The later line of an id is the record as it is now; of two lines of one id the higher revision
counts. Next to the folder, STATE.md is made again after each update has committed (state_after_commit): the
works and the conventions, for an agent to read first and for the user to look at; nothing reads it back.
Registered in file_kinds.py.
"""
from __future__ import annotations

from pathlib import Path

from memorive.platform.records.lines import append, current, month_file, read_lines, write_atomic

SCHEMA = 1
_OWN = ('id', 'schema', 'revision', 'updated')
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
        if any(key in body for key in _OWN + (('kind',) if self.own_kind else ())):
            raise ValueError('WORK_FILE_FIELD_TAKEN')
        if body.get('project') != entry.project:
            raise ValueError('WORK_FILE_PROJECT_MISMATCH')
        line = dict(body, id=entry.id, schema=SCHEMA, revision=entry.revision, updated=entry.updated)
        if self.own_kind:
            line['kind'] = self.kind
        folder = _project_folder(files, entry.project)
        path = self._file(folder / 'work', entry)
        append(path, line)
        for name, start in ((CONVENTIONS, CONVENTIONS_START), (INBOX, INBOX_START)):
            if not (folder / name).exists():
                write_atomic(folder / name, start.encode('utf-8'))
        return path

    def remove(self, files, entry):
        # Working memory is not deleted in v2.00.
        raise ValueError('WORK_DELETE_NOT_KEPT_IN_FILES')

    def read(self, files):
        from memorive.platform.records.datafiles import Entry
        root = files.path_for('PROJECTS')
        if not root.is_dir():
            return
        for folder in sorted(p for p in root.iterdir() if p.is_dir()):
            for path in self._files(folder / 'work'):
                for line in self._lines(files, path):
                    body = {k: v for k, v in line.items() if k not in _OWN + (('kind',) if self.own_kind else ())}
                    yield Entry(self.kind, line['id'], body['project'], body, line['revision'], line['updated']), path

    def _lines(self, files, path):
        """The lines of one file as they are now: the highest revision of each id."""
        lines = read_lines(path)
        for problem in lines.problems:
            files.problem(f'{problem}:{files.relative(path)}')
        best = {}
        for line in lines.records:
            if (self.own_kind and line.get('kind') != self.kind) or not isinstance(line.get('revision'), int) \
                    or not isinstance(line.get('updated'), str) or not isinstance(line.get('project'), str):
                files.problem(f'WORK_LINE_INVALID:{files.relative(path)}:{line.get("id")}')
                continue
            if line['id'] not in best or line['revision'] >= best[line['id']]['revision']:
                best[line['id']] = line
        return best.values()

    def now(self, folder) -> dict:
        """The rows of a project folder as they are now, by id, read from the files."""
        rows = {}
        for path in self._files(Path(folder) / 'work'):
            for line in current(read_lines(path).records).values():
                if line['id'] not in rows or line.get('revision', 0) >= rows[line['id']].get('revision', 0):
                    rows[line['id']] = line
        return rows


class WorkFiles(_WorkLines):
    kind = 'work'

    def _file(self, folder, entry):
        return folder / 'works.jsonl'

    def _files(self, folder):
        path = folder / 'works.jsonl'
        return [path] if path.is_file() else []


class _ByMonth(_WorkLines):
    folder_name = ''

    def _file(self, folder, entry):
        return month_file(folder / self.folder_name, entry.body.get('at') or entry.updated)

    def _files(self, folder):
        below = folder / self.folder_name
        return sorted(below.glob('????-??.jsonl')) if below.is_dir() else []

    def read(self, files):
        # A record changed in a later month has lines in two files: the higher revision counts here too.
        best = {}
        for entry, path in super().read(files):
            held = best.get(entry.id)
            if held is None or entry.revision >= held[0].revision:
                best[entry.id] = (entry, path)
        yield from best.values()


class WorkRecordFiles(_ByMonth):
    kind = 'work_record'
    own_kind = False
    folder_name = 'records'


class WorkVersionFiles(_ByMonth):
    kind = 'work_version'
    folder_name = 'versions'


# STATE.md -----------------------------------------------------------------------------------------------

def state_after_commit(files, project):
    """Make STATE.md of a project again, once an update has committed (work_memory.py). Not while the lines are
    written: a crash between them would leave a page that says more than the records hold, and one update of
    several lines would make it several times. A page that cannot be written is noted; the next update makes it."""
    try:
        write_state(_project_folder(files, project), files.kinds['work'], files.kinds['work_record'])
    except OSError as error:
        files.problem(f'WORK_STATE_NOT_WRITTEN:{type(error).__name__}')


def write_state(folder, works, records):
    """Make STATE.md of a project folder again from its work files."""
    from memorive.research.workspace.work_memory import STATUSES
    shown = [w for w in works.now(folder).values() if w.get('status') in STATUSES]
    shown.sort(key=lambda w: (STATUSES.index(w['status']), w.get('first_at', ''), w['id']))
    conventions = sorted((r for r in records.now(folder).values() if r.get('kind') == 'convention'),
                         key=lambda r: (r.get('first_at', ''), r['id']))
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
    """Empty the part below the line if inbox.md is still what was read (sha256 from inbox_notes)."""
    import hashlib
    path = Path(folder) / INBOX
    try:
        if hashlib.sha256(path.read_bytes()).hexdigest() != sha256:
            return False
        # The update has committed already: a file another program holds open (it cannot be replaced) is not
        # emptied, and the call still succeeds with inbox_emptied false.
        write_atomic(path, INBOX_START.encode('utf-8'), journal=False)
    except OSError:
        return False
    return True

"""A research project bound to a folder of the user's own: a code repository, the working folder of a paper.

Memo writes three things there (DATA_FILES.md, "Outside the data folder"):
  .memorive/project.json   the project's id and name, and where its memory folder is (STATE.md, conventions.md,
                           inbox.md)
  .memorive/.gitignore     "*": Git leaves .memorive/ out of every repository, also one made after the binding
  AGENTS.md                a short part between two marker lines that tells agents to read those two pages, to use
                           memo's working memory, and to write in inbox.md while memo is not running. The same part
                           goes into the folder's CLAUDE.md when it has one: Claude Code then reads CLAUDE.md and not
                           AGENTS.md. Memo makes a CLAUDE.md only where one above the folder keeps Claude Code from
                           reading AGENTS.md already (_claude_file).

The part names no path of this computer: an agent finds the memory folder in .memorive/project.json, which
.memorive/.gitignore keeps out of Git, so a public repository carries neither the user's paths nor anything of the
memory. What is outside the marker lines is the user's and is never changed.

Nothing is written before the user has seen it (yume 2026-11-27): preview() gives every change with the file as it
will be and a token; apply() writes only while the files are as they were when the token was made. Callers: the
settings page through memo_project_folder_preview and memo_project_folder_apply (desktop/api/research_memo.py).
The project's row lists its folders (body "folders"), so project.json in the memory folder names them too.

The one write nobody is shown: after the data folder moved (another drive, a portable copy, a new drive letter), the
next start of the desktop writes the link again, memo's own file, and carries notes left in the old inbox.md into the
project's (follow_moves; architecture 2026-11-29). inbox_moved.json in the memory folder remembers what was carried.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import threading

from memorive.platform.records.lines import remove_file, undo_on_error, write_atomic
from memorive.research.workspace.store import now
from memorive.research.workspace.work_files import CONVENTIONS, INBOX, STATE, inbox_notes, start_files

BEGIN = '<!-- memo:begin (kept by Memorive; what is between these two lines is written again) -->'
END = '<!-- memo:end -->'
LINK = Path('.memorive') / 'project.json'
IGNORE, IGNORED = Path('.memorive') / '.gitignore', b'*\n'
# The temporary file of write_atomic, left in .memorive/ when the program stopped inside the write of the link.
LEFTOVER = re.compile(r'\.[0-9a-f]{32}\.tmp')
# In the memory folder: the old inbox.md files of the project and the paragraphs of each carried or found here.
MOVED = 'inbox_moved.json'
# The line memo puts over the notes it carried; it is not a note (carried back, it would nest).
_MARK = re.compile(r'Notes from .+, the inbox\.md used before the data folder moved:')
AGENTS = 'AGENTS.md'
# The files of Claude Code that count instead of AGENTS.md, in the order it reads them.
CLAUDE = ('CLAUDE.md', '.claude/CLAUDE.md', 'CLAUDE.local.md')
ACTIONS = ('bind', 'unbind')


def part(import_from: str | None = None) -> str:
    """The part memo keeps in AGENTS.md; import_from: the relative path from CLAUDE.md to .memorive/project.json,
    which Claude Code then loads with the file (an import inside the folder asks no approval)."""
    lines = [BEGIN, '## Project memory (Memorive)', '',
             'This folder belongs to a Memorive project. `.memorive/project.json` gives the project id and the paths of '
             'its memory folder.', '',
             f'- Before you begin, read `{STATE}` (where the work stands) and `{CONVENTIONS}` (how the user wants it done) '
             'at those paths.',
             '- With memo\'s tools: go on with `memo_work_resume`, write down where the work stands with `memo_work_update`, '
             'and call `memo_work_search` with `before_action` before you merge, push, delete or publish.',
             f'- When memo is not running, write what you would have recorded below the line of `{INBOX}`; the next agent '
             'that reaches memo writes it down.']
    if import_from:
        lines += ['', '@' + import_from.replace(' ', '\\ ')]
    return '\n'.join(lines + [END])


def _line_end(text: str) -> str:
    """The line end memo's part is written with: the file's own (CRLF when it has one), LF for a new file."""
    return '\r\n' if '\r\n' in text else '\n'


def merged(text: str, new: str) -> str:
    """text with memo's part replaced by new, or new added at the end after a blank line. The user's text is left as
    it is, its line ends too; only the part is written with the file's line end."""
    nl = _line_end(text)
    new = new.replace('\n', nl)
    start, end = _span(text)
    if start is not None:
        return text[:start] + new + text[end:]
    if not text:
        return new + nl
    return text + ('' if text.endswith('\n') else nl) + nl + new + nl


def _blank_line_cut(text: str) -> str:
    """text without its last line end, if that line end only made an empty line."""
    for ending in ('\r\n', '\n'):
        if text.endswith(ending):
            rest = text[:-len(ending)]
            return rest if rest == '' or rest.endswith('\n') else text
    return text


def removed(text: str) -> str:
    """text without memo's part, its line end and the blank line merged() put before it: after a bind and an unbind
    the file is as it was, except that a file which had no final line end gets one."""
    start, end = _span(text)
    if start is None:
        return text
    after = text[end:]
    after = after[2:] if after.startswith('\r\n') else after[1:] if after.startswith('\n') else after
    return _blank_line_cut(text[:start]) + after


def _span(text):
    """Where memo's part is: (start, end) of the lines from BEGIN to END, or (None, None)."""
    begins, ends = text.count(BEGIN), text.count(END)
    if begins == ends == 0:
        return None, None
    start = text.find(BEGIN)
    end = text.find(END, start)
    if begins != 1 or ends != 1 or end < 0:
        raise ValueError('PROJECT_FOLDER_MARKERS_BROKEN')  # the user changed a marker line: not guessed
    start = text.rfind('\n', 0, start) + 1
    end = end + len(END)
    return start, end


def _read(path: Path) -> tuple[bytes | None, str | None]:
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None, None
    try:
        return data, data.decode('utf-8-sig')
    except UnicodeDecodeError:
        raise ValueError('PROJECT_FOLDER_FILE_NOT_TEXT:' + path.name) from None


def _encoded(text: str, like: bytes | None) -> bytes:
    """text with the byte order mark of the file it replaces; its line ends are already the file's."""
    return (b'\xef\xbb\xbf' if like is not None and like.startswith(b'\xef\xbb\xbf') else b'') + text.encode('utf-8')

def _sha(data):
    return hashlib.sha256(data).hexdigest() if data is not None else ''


def _paragraphs(notes: str) -> list[str]:
    """The notes as paragraphs (a blank line between two), without memo's own lines over carried notes."""
    found = (block.strip() for block in re.split(r'\n[ \t]*\n', notes.replace('\r\n', '\n')))
    return [block for block in found if block and not _MARK.fullmatch(block)]


def _key(paragraph: str) -> str:
    return hashlib.sha256(' '.join(paragraph.split()).encode('utf-8')).hexdigest()[:16]


def _moved(memory: Path) -> dict:
    """inbox_moved.json of a memory folder: {old inbox.md path: [keys of its paragraphs carried or found here]}."""
    try:
        inboxes = json.loads((memory / MOVED).read_text(encoding='utf-8')).get('inboxes')
    except (OSError, ValueError, AttributeError):
        return {}
    if not isinstance(inboxes, dict):
        return {}
    return {k: [x for x in v if isinstance(x, str)] for k, v in inboxes.items() if isinstance(k, str) and isinstance(v, list)}


def _carry_notes(old: Path, memory: Path, present) -> bool:
    """Add to the project's inbox.md the paragraphs below the line of an old inbox.md that it never had: not carried
    before (inbox_moved.json remembers them, also once memo has emptied the inbox for an agent that filed them), not
    in the inbox now, and not in it when the start began (present: the notes that came along with a copy of the data).
    They go in as they are, under a line naming the old file. True when any were added."""
    new = memory / INBOX
    if old.name != INBOX or not old.is_file() or os.path.samefile(old, new):
        return False
    record = _moved(memory)
    key = next((k for k in record if os.path.normcase(k) == os.path.normcase(str(old))), str(old))
    paragraphs = _paragraphs(inbox_notes(old.parent)[0])
    known = set(record.get(key, ())) | set(present) | {_key(p) for p in _paragraphs(inbox_notes(memory)[0])}
    carried = []
    for paragraph in paragraphs:
        if _key(paragraph) not in known:
            carried.append(paragraph)
            known.add(_key(paragraph))
    if carried:
        data = new.read_bytes()
        text = data.decode('utf-8-sig')
        nl = _line_end(text)
        mark = f'Notes from {old}, the inbox.md used before the data folder moved:'
        notes = (nl + nl).join(p.replace('\n', nl) for p in carried)
        # The inbox first: a stop before the record leaves them in the inbox, where the next start sees them.
        write_atomic(new, data + (('' if not text or text.endswith('\n') else nl) + nl + mark + nl + nl + notes + nl).encode('utf-8'))
    seen = sorted(set(record.get(key, ())) | {_key(p) for p in paragraphs})
    if key not in record or seen != sorted(record[key]):  # an old inbox met once is looked at at each start
        record[key] = seen
        write_atomic(memory / MOVED, (json.dumps({'schema': 1, 'kind': 'inbox_moved', 'inboxes': record},
                                                 ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
    return bool(carried)


def start_following(ws):
    """At the start of the desktop (research/workspace/desktop.py). The notes each project's inbox.md holds are read
    now, before an agent can reach memo and file them; the rest runs on a thread of its own, so that a bound folder or
    an old inbox on a network drive that does not answer cannot hold the start. What it did goes to the log, without
    paths or notes."""
    folders = ProjectFolders(ws)
    present = folders.inbox_present()

    def follow():
        from memorive.platform.logs import log
        done = folders.follow_moves(present)
        if done:
            log('ProjectFolders', 'bound folders followed the data folder', level='detail', context={
                'written': sum('problem' not in d and d.get('folder') is not None for d in done),
                'notes_carried': sum(bool(d.get('notes')) for d in done),
                'problems': [d['problem'].split(':', 1)[0] for d in done if 'problem' in d][:20]})

    thread = threading.Thread(target=follow, name='memo-bound-folders', daemon=True)
    ws.following = thread  # the workspace's close waits for it: a data move needs every file of the data closed
    thread.start()
    return thread


class ProjectFolders:
    def __init__(self, ws):
        self.ws, self.store = ws, ws.store

    def _project(self, project):
        row = self.store.get('project', project)
        if row is None:
            raise ValueError('PROJECT_NOT_FOUND')
        if self.store.files is None:
            raise ValueError('PROJECT_FILES_NOT_KEPT')  # a workspace outside a data folder has no memory folder
        return row

    def _memory_folder(self, row) -> Path:
        files = self.store.files
        return files.kinds['project'].folder(files, row['id'], row.get('name'))

    def _folder(self, folder, action) -> Path:
        try:
            path = Path(folder).resolve(strict=True)
        except (OSError, TypeError):
            if action == 'unbind' and isinstance(folder, str) and Path(folder).is_absolute():
                return Path(folder)  # moved or deleted: only the project's row lists it still
            raise ValueError('PROJECT_FOLDER_NOT_FOUND') from None
        if not path.is_dir() or path.parent == path:
            raise ValueError('PROJECT_FOLDER_INVALID')
        root = Path(self.store.files.root).resolve()
        if path == root or root in path.parents or path in root.parents:
            raise ValueError('PROJECT_FOLDER_IN_DATA')  # memo's own data folder, or a folder that holds it
        return path

    def plan(self, project, folder, action='bind'):
        """The changes binding (or unbinding) makes, in the order they are written: .memorive/.gitignore before the
        link (the link holds local paths), and after it when unbinding; then the instruction files. Each with its
        role, its bytes now and as they will be (None: there is none / it is removed), and the part memo keeps where
        it is an instruction file."""
        if action not in ACTIONS:
            raise ValueError('PROJECT_FOLDER_ACTION_INVALID')
        row, path = self._project(project), self._folder(folder, action)
        memory = self._memory_folder(row)
        changes = []
        if not path.exists():
            return row, path, memory, changes
        link = path / LINK
        before, text = _read(link)
        named = None
        if text is not None:
            try:
                named = json.loads(text).get('project')
            except (ValueError, AttributeError):
                named = None
            if named != row['id'] and action == 'bind':
                raise ValueError('PROJECT_FOLDER_BOUND_ELSEWHERE')  # unbind it from that project first
        if action == 'unbind' and text is not None and named != row['id']:
            # The folder is another project's now: its part and link are that project's; only this row lets it go.
            return row, path, memory, changes
        ignore = path / IGNORE
        ignored = ignore.read_bytes() if ignore.is_file() else None
        if action == 'bind' and ignored != IGNORED:
            changes.append(('git_ignore', ignore, ignored, IGNORED, None))
        if action == 'bind':
            after = self._link(row, memory, before)
            if after != before:
                changes.append(('link', link, before, after, None))
        elif named == row['id']:
            changes.append(('link', link, before, None, None))
        if action == 'unbind' and ignored is not None:
            # The .gitignore goes last, and only when nothing would be left under .memorive/ for Git to find: a
            # leftover copy of the link goes too, a file of anyone else's keeps the .gitignore.
            others = [p for p in ignore.parent.iterdir() if p.name not in (LINK.name, IGNORE.name)]
            leftovers = [p for p in others if p.is_file() and LEFTOVER.fullmatch(p.name)]
            changes.extend(('leftover', p, p.read_bytes(), None, None) for p in leftovers)
            if len(leftovers) == len(others):
                changes.append(('git_ignore', ignore, ignored, None, None))
        if action == 'bind':
            claude, make = self._claude_file(path)
            targets = [('agents', AGENTS, True)] + ([('claude', claude, make)] if claude else [])
        else:  # every instruction file that holds the part, whichever Claude Code would read now
            targets = [('agents', AGENTS, False)] + [('claude', name, False) for name in CLAUDE]
        for role, name, make in targets:
            target = path / name
            before, text = _read(target)
            if text is None and not make:
                continue
            current = text or ''
            if action == 'bind':
                new = part(os.path.relpath(link, target.parent).replace(os.sep, '/') if role == 'claude' else None)
                after = merged(current, new)
            else:
                new, after = None, removed(current)
            if after == current and text is not None:
                continue
            # A file that only held the part (memo made it) goes with it.
            changes.append((role, target, before, None if action == 'unbind' and not after.strip() else _encoded(after, before), new))
        return row, path, memory, changes

    @staticmethod
    def _link(row, memory, like):
        """The bytes of .memorive/project.json for the project's memory folder as it is now."""
        payload = {'schema': 1, 'kind': 'memorive_project', 'project': row['id'], 'name': row.get('name', ''),
                   'memory_folder': str(memory), 'state': str(memory / STATE), 'conventions': str(memory / CONVENTIONS),
                   'inbox': str(memory / INBOX)}
        return _encoded(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', like)

    def inbox_present(self):
        """The paragraphs (their keys) each project with bound folders has in its inbox.md now."""
        if self.store.files is None:
            return {}
        return {row['id']: {_key(p) for p in _paragraphs(inbox_notes(self._memory_folder(row))[0])}
                for row in self.store.list('project') if row.get('folders')}

    def follow_moves(self, present=None):
        """Every bound folder whose link names another memory folder than the project's now: the notes an agent left in
        the old inbox.md go into the project's (_carry_notes), then .memorive/.gitignore and the link are written again
        and the row lists the folder where it is. The old files stay, and an old inbox.md is looked at again at each
        start while it is there: an agent that read the old link before the move may still write in it. A folder that
        is not there (a drive not plugged in) is looked at the next time, and so is one that cannot be written. The
        part in AGENTS.md and CLAUDE.md names no path and stays. present: as inbox_present() gave it at the start.
        Returns for each folder or old inbox done or tried {folder, from, notes} or {folder, problem}."""
        if self.store.files is None:
            return []
        present = self.inbox_present() if present is None else present
        done = []
        stop = getattr(self.ws, 'connector_stop', None)
        for row in self.store.list('project'):
            if stop is not None and stop.is_set():  # the workspace is closing: the rest waits for the next start
                break
            if not row.get('folders'):
                continue
            memory, had = self._memory_folder(row), present.get(row['id'], set())
            for entry in row['folders']:
                if not isinstance(entry, dict) or not isinstance(entry.get('path'), str):
                    continue  # project.json edited by hand
                try:
                    moved = self._follow(row, entry, memory, had)
                except (OSError, ValueError) as error:
                    moved = {'folder': entry['path'], 'problem': f'{type(error).__name__}:{error}'[:160]}
                if moved:
                    done.append(moved)
            olds = _moved(memory)
            if olds:
                start_files(self.store.files, row['id'])  # the inbox the notes go into, if it went meanwhile
            for old in olds:
                try:
                    if _carry_notes(Path(old), memory, had):
                        done.append({'folder': None, 'from': old, 'notes': True})
                except (OSError, ValueError) as error:
                    done.append({'folder': None, 'problem': f'{type(error).__name__}:{error}'[:160]})
        return done

    def _where(self, entry):
        """Where a bound folder is now: as the row lists it, or, when the data folder's drive got another letter and
        the folder was on that drive (a portable copy and the repository on one USB stick), on the new letter."""
        path = Path(entry['path'])
        if (path / LINK).is_file():
            return path
        own, was, now_ = path.drive, Path(str(entry.get('data_root') or '')).drive, Path(self.store.files.root).drive
        if len(own) == len(now_) == 2 and own.lower() == was.lower() != now_.lower():
            moved = Path(now_ + str(path)[2:])
            if (moved / LINK).is_file():
                return moved
        return None

    def _follow(self, row, entry, memory, present):
        path = self._where(entry)
        if path is None:
            return None  # not there now, or its link taken away by hand
        link = path / LINK
        before, text = _read(link)
        try:
            named = json.loads(text)
        except ValueError:
            return None
        if not isinstance(named, dict) or named.get('project') != row['id'] or not isinstance(named.get('memory_folder'), str) \
                or os.path.normcase(named['memory_folder']) == os.path.normcase(str(memory)):
            return None  # another project's, not memo's, or as it should be
        old = Path(named['memory_folder'])
        start_files(self.store.files, row['id'])  # the pages the link names, where the move did not bring them
        inbox = named.get('inbox')
        notes = _carry_notes(Path(inbox) if isinstance(inbox, str) else old / INBOX, memory, present)
        # An unbind in the settings meanwhile wins: nothing is written back into a folder no longer bound.
        if _read(link)[0] != before or not self._listed(row['id'], entry['path']):
            return None
        ignore = path / IGNORE
        if not ignore.is_file() or ignore.read_bytes() != IGNORED:
            write_atomic(ignore, IGNORED)
        write_atomic(link, self._link(row, memory, before))
        self._relist(row['id'], entry['path'], path)
        return {'folder': str(path), 'from': str(old), 'notes': notes}

    def _listed(self, project, listed):
        row = self.store.get('project', project) or {}
        return any(isinstance(f, dict) and os.path.normcase(str(f.get('path'))) == os.path.normcase(listed)
                   for f in row.get('folders', []))

    def _relist(self, project, listed, path):
        """The row's entry names the folder where it is now and the data folder it follows."""
        root = str(self.store.files.root)
        with self.store.tx() as db:
            row = self.store.get('project', project, db=db)
            folders = row.get('folders', [])
            changed = [dict(f, path=str(path), data_root=root)
                       if isinstance(f, dict) and os.path.normcase(str(f.get('path'))) == os.path.normcase(listed) else f
                       for f in folders]
            if changed != folders:
                body = {k: v for k, v in row.items() if k not in ('id', 'revision')}
                body['folders'] = changed
                self.store.put('project', project, project, body, expected=row['revision'], db=db)

    def _claude_file(self, folder: Path):
        """(The CLAUDE.md file Claude Code reads for this folder, whether memo makes it), or (None, False).
        Claude Code reads AGENTS.md only where no CLAUDE.md, .claude/CLAUDE.md or CLAUDE.local.md is in the folder
        or above it (code.claude.com/docs/en/memory). So: the folder's own one, unless it already brings AGENTS.md
        in (an import, or the same file: a symlink, or the one-line file Git for Windows checks a symlink out as);
        none here but one above (a repository's CLAUDE.md over the bound subfolder): memo makes CLAUDE.md here,
        which takes nothing away, AGENTS.md being off already. The user's own ~/.claude/CLAUDE.md does not count."""
        agents = folder / AGENTS
        for name in CLAUDE:
            data, text = _read(folder / name)
            if text is None:
                continue
            lines = {line.strip() for line in text.splitlines() if line.strip()}
            same = agents.exists() and os.path.samefile(folder / name, agents)
            if same or lines & {'@AGENTS.md', '@./AGENTS.md'} or lines == {AGENTS}:
                return None, False
            return name, False
        home = Path.home().resolve()
        for top in folder.parents:
            for name in CLAUDE:
                if (top / name).is_file() and not (top == home and name == '.claude/CLAUDE.md'):
                    return CLAUDE[0], True
        return None, False

    @staticmethod
    def _token(project, path, action, changes):
        seen = [[role, str(target), _sha(before), _sha(after) if after is not None else 'removed']
                for role, target, before, after, _new in changes]
        return _sha(json.dumps([project, str(path), action, seen], ensure_ascii=False).encode('utf-8'))

    def preview(self, project, folder, action='bind'):
        """What apply() would write, for the user to see first."""
        row, path, memory, changes = self.plan(project, folder, action)
        shown = [{'role': role, 'path': str(target), 'exists': before is not None, 'removed': after is None,
                  'text': after.decode('utf-8-sig') if after is not None else None, 'part': new}
                 for role, target, before, after, new in changes]
        bound = any(os.path.normcase(f['path']) == os.path.normcase(str(path)) for f in row.get('folders', []))
        return {'project': row['id'], 'folder': str(path), 'action': action, 'bound': bound, 'memory_folder': str(memory),
                'changes': shown, 'token': self._token(row['id'], path, action, changes)}

    def apply(self, project, folder, action, token):
        """Write what preview() showed, if the files are still as they were; then the project's row."""
        row, path, memory, changes = self.plan(project, folder, action)
        if token != self._token(row['id'], path, action, changes):
            raise ValueError('PROJECT_FOLDER_CHANGED')  # a file changed since it was shown: show it again
        # A file that cannot be written, or a row changed meanwhile, puts every file back as it was.
        with undo_on_error():
            if action == 'bind':
                start_files(self.store.files, row['id'])  # STATE.md, conventions.md, inbox.md while the project has no work
            self.write_changes(changes)
            result = self.record_binding(row['id'], path, action)
        if action == 'unbind':
            try:
                (path / LINK).parent.rmdir()  # .memorive/ once empty
            except OSError:
                pass
        return dict(result, changes=len(changes))

    @staticmethod
    def write_changes(changes):
        """The files in the user's folder, each written whole (temporary file, then moved over)."""
        for _role, target, _before, after, _new in changes:
            if after is None:
                remove_file(target)
            else:
                write_atomic(target, after)

    def record_binding(self, project, path, action):
        """The project's row lists the folder (body "folders"), or no longer lists it."""
        with self.store.tx() as db:
            row = self.store.get('project', project, db=db)
            folders = [f for f in row.get('folders', []) if os.path.normcase(f['path']) != os.path.normcase(str(path))]
            if action == 'bind':
                # data_root: where the data folder was, for a drive letter that changes with it (_where)
                folders.append({'path': str(path), 'bound_at': now(), 'data_root': str(self.store.files.root)})
            body = {k: v for k, v in row.items() if k not in ('id', 'revision')}
            if folders:
                body['folders'] = folders
            else:
                body.pop('folders', None)
            result = self.store.put('project', project, project, body, expected=row['revision'], db=db)
        return {'status': 'BOUND' if action == 'bind' else 'UNBOUND', 'folder': str(path), 'revision': result['revision']}

"""A research project bound to a folder of the user's own: a code repository, the working folder of a paper.

Memo writes two things there (DATA_FILES.md, "Outside the data folder"):
  .memorive/project.json   the project's id and name, and where its memory folder is (STATE.md, conventions.md,
                           inbox.md)
  AGENTS.md                a short part between two marker lines that tells agents to read those two pages, to use
                           memo's working memory, and to write in inbox.md while memo is not running. The same part
                           goes into the folder's CLAUDE.md when it has one: Claude Code then reads CLAUDE.md and not
                           AGENTS.md. Memo never makes a CLAUDE.md, which would stop Claude Code reading AGENTS.md.

The part names no path of this computer: an agent finds the memory folder in .memorive/project.json, and in a Git
repository memo puts that folder in .git/info/exclude, so a public repository carries neither the user's paths nor
anything of the memory. What is outside the marker lines is the user's and is never changed.

Nothing is written before the user has seen it (yume 2026-11-27): preview() gives every change with the file as it
will be and a token; apply() writes only while the files are as they were when the token was made. Callers: the
settings page through memo_project_folder_preview and memo_project_folder_apply (desktop/api/research_memo.py).
The project's row lists its folders (body "folders"), so project.json in the memory folder names them too.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re

from memorive.platform.records.lines import remove_file, undo_on_error, write_atomic
from memorive.research.workspace.store import now
from memorive.research.workspace.work_files import CONVENTIONS, INBOX, STATE, start_files

BEGIN = '<!-- memo:begin (kept by Memorive; what is between these two lines is written again) -->'
END = '<!-- memo:end -->'
LINK = Path('.memorive') / 'project.json'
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


def _git_exclude(folder: Path):
    """(.git/info/exclude of the repository the folder is in, the line that keeps .memorive/ out), or None."""
    for top in (folder, *folder.parents):
        dot = top / '.git'
        if dot.is_dir():
            common = dot
        elif dot.is_file():  # a worktree: .git names its folder, whose commondir names the repository's
            try:
                head = dot.read_text(encoding='utf-8').strip()
            except OSError:
                return None
            if not head.startswith('gitdir:'):
                return None
            own = (top / head[len('gitdir:'):].strip()).resolve()
            common = own
            if (own / 'commondir').is_file():
                common = (own / (own / 'commondir').read_text(encoding='utf-8').strip()).resolve()
        else:
            continue
        # git reads [ ] * ? and \\ as patterns: a folder named "[P-4F2A] Thesis" must be matched as it is.
        inside = re.sub(r'([\\\[\]*?])', r'\\\1', folder.relative_to(top).as_posix())
        return common / 'info' / 'exclude', '/' + (inside + '/' if inside != '.' else '') + '.memorive/'
    return None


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
        """The changes binding (or unbinding) makes, in the order they are written: the git exclude first (the link
        holds local paths), then the link, then the instruction files. Each with its role, its bytes now and as
        they will be (None: there is none / it is removed), and the part memo keeps where it is an instruction file."""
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
        exclude = _git_exclude(path) if action == 'bind' else None
        if exclude is not None:
            target, line = exclude
            before_exclude, text_exclude = _read(target)
            current = text_exclude or ''
            if line not in current.replace('\r\n', '\n').split('\n'):
                nl = _line_end(current)
                after = current + ('' if not current or current.endswith('\n') else nl) + line + nl
                changes.append(('git_exclude', target, before_exclude, _encoded(after, before_exclude), None))
        if action == 'bind':
            payload = {'schema': 1, 'kind': 'memorive_project', 'project': row['id'], 'name': row.get('name', ''),
                       'memory_folder': str(memory), 'state': str(memory / STATE), 'conventions': str(memory / CONVENTIONS),
                       'inbox': str(memory / INBOX)}
            after = _encoded(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', before)
            if after != before:
                changes.append(('link', link, before, after, None))
        elif named == row['id']:
            changes.append(('link', link, before, None, None))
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
                folders.append({'path': str(path), 'bound_at': now()})
            body = {k: v for k, v in row.items() if k not in ('id', 'revision')}
            if folders:
                body['folders'] = folders
            else:
                body.pop('folders', None)
            result = self.store.put('project', project, project, body, expected=row['revision'], db=db)
        return {'status': 'BOUND' if action == 'bind' else 'UNBOUND', 'folder': str(path), 'revision': result['revision']}

"""Research conversations and their answers kept in files (DATA_FILES.md). Registered in file_kinds.py, so every
Store.put of these kinds writes their files before the commit and a rebuild makes the rows again from the files.

One folder per conversation: projects/[P-…]/chats/[C-…] <title>/

  messages.jsonl          ChatFiles, kind 'thread': a line 'chat' with the conversation's row without its messages
                          (and message_ids, their order), a line 'message' per message, a line 'chat_state' with the
                          conversation's archive state (the conversation_access row, written by SQL of its own: the
                          kind watches it). Only lines that changed are appended; the last line of an id counts.
  answers/[A-…] v<n>.md   AnswerVersionFiles, kind 'answer_save': one saved version of an answer, written once; the
                          header holds the row, the body the answer's text.
  <kind>.jsonl            RecordFiles: answer_history, answer_review, answer_feedback, one line per change.

A temporary conversation and its records are not kept: they end with the conversation. Forgetting a conversation
takes its files away and notes each forgotten record in ledger/redactions.jsonl (id, kind, revision, time, reason;
no text), so a start that finds neither the files nor the row knows it was deleted.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3

from memorive.platform.naming import display_title
from memorive.platform.records.authors import USER, program
from memorive.platform.records.datafiles import Entry
from memorive.platform.records.ids import pick_label
from memorive.platform.records.lines import append, current, read_lines, remove_file
from memorive.platform.records.notes import read_note, write_note
from memorive.platform.windows_paths import windows_io_path
from memorive.research.workspace.store import now

SCHEMA = 1
ACCESS_COLUMNS = ('id', 'eligible_at', 'last_opened_at', 'access_revision', 'origin', 'invalid', 'archive_source',
                  'archived_at', 'archived_override', 'restored_message_count', 'state_revision')
RECORD_KINDS = ('answer_history', 'answer_review', 'answer_feedback')
# The tables beside the conversation's row that hold its title or text (conversation_storage.py,
# conversation_backfill.py), and the column that names the conversation in each.
CONVERSATION_TABLES = (('conversation_catalog', 'id'), ('conversation_access', 'id'), ('conversation_search', 'id'),
                       ('conversation_build', 'id'), ('conversation_pieces', 'id'), ('conversation_views', 'thread_id'),
                       ('conversation_jobs', 'thread_id'))
REDACTIONS = 'redactions.jsonl'


def _fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode('utf-8')).hexdigest()


class Chats:
    """Where the conversation folders are: found by the id in their messages.jsonl, made once, named once."""

    def __init__(self, projects):
        self.projects = projects
        self._folders = None  # conversation id -> folder
        self.owner = {}  # (kind, id) of a record of a conversation -> the conversation's folder, as written or read

    def known(self, files):
        if self._folders is None:
            self._folders = {}
            for folder in sorted(set(self.projects.known(files).values())):
                for chat in sorted((folder / 'chats').glob('*/')) if (folder / 'chats').is_dir() else ():
                    identity = _chat_id(chat / 'messages.jsonl')
                    if identity:
                        self._folders[identity] = chat
        return self._folders

    def folder(self, files, project, thread_id, title=None):
        known = self.known(files)
        if thread_id not in known:
            root = self.projects.folder(files, project, None) / 'chats'
            taken = {p.name[1:p.name.index(']')] for p in root.iterdir() if p.name.startswith('[') and ']' in p.name} \
                if root.is_dir() else set()
            if title is None and files.transaction is not None:
                row = files.transaction.execute("SELECT body FROM objects WHERE kind='thread' AND id=?", (thread_id,)).fetchone()
                title = json.loads(row['body']).get('title') if row else None
            tag = pick_label('C', thread_id, frozenset(taken))
            shown = display_title(title) if isinstance(title, str) and title.strip() else ''
            known[thread_id] = root / (f'[{tag}] {shown}' if shown else f'[{tag}]')
        return known[thread_id]

    def forget(self, thread_id):
        if self._folders is not None:
            self._folders.pop(thread_id, None)


def _mark(line):
    """What decides whether a line must be written again: its body, and for the conversation's own line its
    revision, time of change and the order of its messages too."""
    if line.get('kind') == 'chat':
        return _fingerprint([line.get('body'), line.get('revision'), line.get('updated'), line.get('message_ids')])
    return _fingerprint(line.get('body'))


def _owner(chats, files, kind, identity):
    """The folder of the conversation a record belongs to, for a deletion (its entry has no body)."""
    if (kind, identity) not in chats.owner:
        for _entry in files.kinds[kind].read(files):  # reading notes the owner of each record it finds
            pass
    return chats.owner.get((kind, identity))


def _chat_id(path):
    for record in read_lines(path).records:
        if record.get('kind') == 'chat':
            return record['id']
    return None


def _temporary_thread(files, thread_id):
    """Whether the conversation a record belongs to is temporary. Store asks keeps inside a transaction
    (files.transaction); outside one nothing is written, and the record counts as kept."""
    if files is None or files.transaction is None:
        return False
    row = files.transaction.execute("SELECT body FROM objects WHERE kind='thread' AND id=?", (thread_id,)).fetchone()
    return bool(row) and bool(json.loads(row['body']).get('temporary'))


def note_deleted(files, entry):
    """A forgotten record in ledger/redactions.jsonl: what it was, never its text."""
    append(files.path_for('LEDGER') / REDACTIONS, {
        'id': entry.id, 'kind': 'redaction', 'schema': SCHEMA, 'of_kind': entry.kind, 'project': entry.project,
        'revision': entry.revision, 'at': now(), 'updated': entry.updated, 'reason': 'forgotten',
        'by': {'as': 'user', 'who': 'user'}})


def deleted_entries(files, kind, live):
    """Deletions of this kind noted in the ledger, for ids no file holds any more."""
    path = files.path_for('LEDGER') / REDACTIONS
    lines = read_lines(path)
    for record in current(r for r in lines.records if r.get('of_kind') == kind).values():
        if record['id'] not in live:
            yield Entry(kind, record['id'], record.get('project') or '', None, record['revision'],
                        record.get('updated') or record['at']), path


def _signature(path):
    try:
        found = windows_io_path(path).stat()
    except OSError:
        return None
    return found.st_size, found.st_mtime_ns


class ChatFiles:
    kind = 'thread'
    watches = {'conversation_access': 'id'}  # the archive state is written with SQL of its own

    def __init__(self, chats):
        self.chats = chats
        self._seen = {}  # thread id: (size and time of change of messages.jsonl, its archive state line) as read() found them
        self._written = {}  # (conversation id, line id) -> fingerprint of its last line
        self._loaded = set()  # conversations whose lines were read into _written

    def keeps(self, body):
        return not (body or {}).get('temporary')

    def _lines_of(self, files, entry):
        folder = self.chats.folder(files, entry.project, entry.id, entry.body.get('title'))
        path = folder / 'messages.jsonl'
        if entry.id not in self._loaded:
            self._loaded.add(entry.id)
            for line_id, line in current(read_lines(path).records).items():
                self._written[(entry.id, line_id)] = _mark(line)
        return path

    def write(self, files, entry):
        path = self._lines_of(files, entry)
        body = dict(entry.body)
        messages = body.pop('messages', [])
        lines = []
        for message in messages:
            lines.append({'id': message['id'], 'kind': 'message', 'schema': SCHEMA, 'chat': entry.id, 'body': message,
                          'at': message.get('created_at') or entry.updated,
                          'by': dict(USER) if message.get('role') == 'user' else program()})
        state = files.transaction.execute(
            f"SELECT {','.join(ACCESS_COLUMNS)} FROM conversation_access WHERE id=?", (entry.id,)).fetchone() \
            if files.transaction is not None else None
        if state is not None:
            lines.append({'id': entry.id + '.state', 'kind': 'chat_state', 'schema': SCHEMA, 'chat': entry.id,
                          'at': entry.updated, 'by': program(),
                          'body': dict(zip(ACCESS_COLUMNS, state))})
        # The conversation's own line last: a reader that finds it finds the messages it names.
        lines.append({'id': entry.id, 'kind': 'chat', 'schema': SCHEMA, 'at': entry.updated, 'by': program(),
                      'project': entry.project,
                      'revision': entry.revision, 'updated': entry.updated, 'message_ids': [m['id'] for m in messages],
                      'body': body})
        for line in lines:
            key = (entry.id, line['id'])
            mark = _mark(line)
            if self._written.get(key) != mark:
                append(path, line)
                self._written[key] = mark
        return path

    def remove(self, files, entry):
        folder = self.chats.known(files).get(entry.id)
        if folder is not None:
            for path in sorted(windows_io_path(folder).rglob('*'), reverse=True):
                if path.is_file():
                    remove_file(path)
            for path in sorted(windows_io_path(folder).rglob('*'), reverse=True) + [windows_io_path(folder)]:
                if path.is_dir() and not any(path.iterdir()):
                    path.rmdir()
        self.chats.forget(entry.id)
        self._written = {k: v for k, v in self._written.items() if k[0] != entry.id}
        self._loaded.discard(entry.id)
        note_deleted(files, entry)

    def read(self, files):
        live = set()
        for thread_id, folder in sorted(self.chats.known(files).items()):
            path = folder / 'messages.jsonl'
            lines = read_lines(path)
            for problem in lines.problems:
                files.problem(f'CHAT_LINE_DAMAGED:{files.relative(path)}:{problem}')
            latest = current(lines.records)
            self._seen[thread_id] = (_signature(path), latest.get(thread_id + '.state'))
            chat = latest.get(thread_id)
            try:
                messages = [latest[m]['body'] for m in chat['message_ids']]
                entry = Entry('thread', thread_id, chat['project'], dict(chat['body'], messages=messages),
                              chat['revision'], chat['updated'])
            except (KeyError, TypeError):
                files.problem(f'CHAT_INVALID:{files.relative(path)}')
                continue
            live.add(thread_id)
            yield entry, path
        yield from deleted_entries(files, 'thread', live)

    @staticmethod
    def scrub_copy(copy, kind, identity, body):
        """A forgotten conversation in a copy of the database kept aside (Store.forgetting): its rows beside the
        object row go too, title and search text among them. A copy of an older version may lack a table."""
        if body is not None:
            return
        for table, column in CONVERSATION_TABLES:
            try:
                copy.execute(f'DELETE FROM {table} WHERE {column}=?', (identity,))
            except sqlite3.OperationalError:
                continue

    def ahead(self, files, entry, db):
        """Whether the file holds a later archive state than the database: archiving alone leaves the conversation's
        revision as it is (Store.bring_up_to_files)."""
        state = self._state(files, entry.id)
        if state is None:
            return False
        have = db.execute('SELECT state_revision FROM conversation_access WHERE id=?', (entry.id,)).fetchone()
        return (state['body'].get('state_revision') or 0) > ((have['state_revision'] or 0) if have else 0)

    def _state(self, files, identity):
        """The conversation's archive state line; as read() found it while the file is unchanged, so a start reads
        each file once."""
        folder = self.chats.known(files).get(identity)
        if folder is None:
            return None
        path = folder / 'messages.jsonl'
        seen = self._seen.get(identity)
        if seen is not None and seen[0] == _signature(path):
            return seen[1]
        return current(read_lines(path).records).get(identity + '.state')

    def restored(self, files, entry, db):
        """The conversation's archive state as its file holds it, in the list of conversations too: that list was made
        from the conversation's row before its state was back."""
        from memorive.research.workspace.conversation_storage import overlay
        state = self._state(files, entry.id)
        if state is not None:
            row = state['body']
            db.execute(f"INSERT OR REPLACE INTO conversation_access({','.join(ACCESS_COLUMNS)}) VALUES({','.join('?' * len(ACCESS_COLUMNS))})",
                       tuple(row.get(c) for c in ACCESS_COLUMNS))
            shown = overlay(db, entry.id, {'archived': bool((entry.body or {}).get('archived')), 'revision': entry.revision})
            db.execute('UPDATE conversation_catalog SET archived=?,source_revision=max(source_revision,?) WHERE id=?',
                       (bool(shown['archived']), shown['revision'], entry.id))


class AnswerVersionFiles:
    kind = 'answer_save'

    def __init__(self, chats):
        self.chats = chats
        self._tags = {}  # answers folder -> {answer id: its label}

    _files = None  # the DataFiles this kind belongs to (bind): keeps asks its transaction

    def bind(self, files):
        self._files = files

    def keeps(self, body):
        return not _temporary_thread(self._files, (body or {}).get('thread_id'))

    def _path(self, files, entry):
        folder = self.chats.folder(files, entry.project, entry.body['thread_id'])
        self.chats.owner[(self.kind, entry.id)] = folder
        return folder / 'answers' / f"[{self._tag(folder / 'answers', entry.body['answer_id'])}] v{entry.body['number']}.md"

    def _tag(self, folder, answer_id):
        """The label of an answer in its conversation: the one its saved versions already have, else the shortest
        one no other answer there uses. All versions of one answer share it."""
        tags = self._tags.get(folder)
        if tags is None or not folder.is_dir():  # a folder made again after its conversation was forgotten starts empty
            tags = self._tags[folder] = {}
            for path in sorted(folder.glob('*.md')) if folder.is_dir() else ():
                try:
                    owner = read_note(path).header['record']['answer_id']
                except (OSError, UnicodeError, ValueError, KeyError, TypeError):
                    continue
                if path.name.startswith('[') and ']' in path.name:
                    tags.setdefault(owner, path.name[1:path.name.index(']')])
        if answer_id not in tags:
            taken = set(tags.values())
            if folder.is_dir():  # files the reading above could not name still hold their labels
                taken |= {p.name[1:p.name.index(']')] for p in folder.iterdir() if p.name.startswith('[') and ']' in p.name}
            tags[answer_id] = pick_label('A', answer_id, frozenset(taken))
        return tags[answer_id]

    def write(self, files, entry):
        path = self._path(files, entry)
        body = dict(entry.body)
        text = body.pop('text')
        header = {'id': entry.id, 'kind': 'answer_version', 'schema': SCHEMA, 'at': entry.updated, 'by': program(),
                  'project': entry.project,
                  'revision': entry.revision, 'updated': entry.updated, 'record': body}
        existing = None
        if windows_io_path(path).is_file():
            try:
                existing = read_note(path)
            except (OSError, UnicodeError, ValueError):
                existing = None
        if existing is None or existing.header != header or existing.body != _text_body(text):
            write_note(path, header, _text_body(text))
        return path

    def remove(self, files, entry):
        folder = _owner(self.chats, files, self.kind, entry.id)
        if folder is not None and (folder / 'answers').is_dir():
            for path in (folder / 'answers').glob('*.md'):
                try:
                    if read_note(path).header.get('id') == entry.id:
                        remove_file(path)
                except (OSError, UnicodeError, ValueError):
                    continue
        note_deleted(files, entry)

    def read(self, files):
        live = set()
        for thread_id, folder in sorted(self.chats.known(files).items()):
            for path in sorted((folder / 'answers').glob('*.md')) if (folder / 'answers').is_dir() else ():
                try:
                    note = read_note(path)
                    header = note.header
                    body = dict(header['record'], text=_text_of(note.body))
                    entry = Entry('answer_save', header['id'], header['project'], body, header['revision'], header['updated'])
                except (OSError, UnicodeError, ValueError, KeyError, TypeError) as error:
                    files.problem(f'ANSWER_VERSION_INVALID:{files.relative(path)}:{error}')
                    continue
                live.add(entry.id)
                self.chats.owner[(self.kind, entry.id)] = folder
                yield entry, path
        yield from deleted_entries(files, 'answer_save', live)


def _text_body(text):
    # The text exactly as saved: a body always ends with one line end, which reading takes away again.
    return text + '\n'


def _text_of(body):
    return body[:-1] if body.endswith('\n') else body


class RecordFiles:
    """The other records of a conversation, one file per kind in its folder."""

    def __init__(self, kind, chats):
        self.kind = kind
        self.chats = chats
        self._files = None  # the DataFiles this kind belongs to (bind): keeps asks its transaction

    def bind(self, files):
        self._files = files

    def keeps(self, body):
        return not _temporary_thread(self._files, (body or {}).get('thread_id'))

    def write(self, files, entry):
        folder = self.chats.folder(files, entry.project, entry.body['thread_id'])
        self.chats.owner[(self.kind, entry.id)] = folder
        path = folder / f'{self.kind}.jsonl'
        append(path, {'id': entry.id, 'kind': self.kind, 'schema': SCHEMA, 'at': entry.updated, 'by': program(),
                      'project': entry.project, 'revision': entry.revision, 'updated': entry.updated,
                      'body': dict(entry.body)})
        return path

    def remove(self, files, entry):
        # Records go only with their conversation (thread_forget), so the whole file goes; were one of them
        # left, the next start would write it again from its row.
        folder = _owner(self.chats, files, self.kind, entry.id)
        if folder is not None:
            remove_file(folder / f'{self.kind}.jsonl')
        note_deleted(files, entry)

    def read(self, files):
        live = set()
        for thread_id, folder in sorted(self.chats.known(files).items()):
            path = folder / f'{self.kind}.jsonl'
            lines = read_lines(path)
            for problem in lines.problems:
                files.problem(f'CHAT_RECORD_LINE_DAMAGED:{files.relative(path)}:{problem}')
            for identity, line in current(lines.records).items():
                try:
                    entry = Entry(self.kind, identity, line['project'], line['body'], line['revision'], line['updated'])
                except KeyError:
                    files.problem(f'CHAT_RECORD_INVALID:{files.relative(path)}:{identity}')
                    continue
                live.add(identity)
                self.chats.owner[(self.kind, identity)] = folder
                yield entry, path
        yield from deleted_entries(files, self.kind, live)


def kinds(projects):
    chats = Chats(projects)
    return [ChatFiles(chats), AnswerVersionFiles(chats)] + [RecordFiles(kind, chats) for kind in RECORD_KINDS]

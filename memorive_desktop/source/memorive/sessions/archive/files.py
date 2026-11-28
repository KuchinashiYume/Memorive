"""Imported AI conversations kept in files: library/sessions/ (DATA_FILES.md). The archive's database is the index.

  library/sessions/
    [S-4F2A] <title>/
      session.json      the conversation's row as the archive has it, the ids that are aliases of it, and the
                        number of its last version
      messages.jsonl    its messages as they are now, one per line, written whole after each change (an import
                        replaces them; what they were before is in revisions.jsonl)
      revisions.jsonl   each version an import brought, one per line; lines are only added
    runs/2026-11.jsonl  each import with what became of each conversation in it, by the month it ran

SessionArchive (store.py) writes them in each of its transactions, before the commit: triggers note which
conversations, versions and imports the transaction changed, and SessionFiles.write_changed writes their files. A
crash after the files and before the commit leaves the files ahead; at the next start bring_up_to_files() makes the
database as the files say, and exports what an earlier version wrote only to the database. Nothing here deletes:
imports never delete conversations.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import sqlite3

from memorive.platform.naming import display_title
from memorive.platform.records.authors import program
from memorive.platform.records.ids import pick_label
from memorive.platform.records.lines import append, encode_line, month_file, read_lines, write_atomic
from memorive.platform.windows_paths import windows_io_path

SCHEMA = 1
SESSION, MESSAGES, REVISIONS, RUNS = 'session.json', 'messages.jsonl', 'revisions.jsonl', 'runs'
# The write of one import under way: its conversations and runs, written before any of their files and removed after
# the commit. At start, one whose runs the database does not have is undone whole (bring_up).
UNFINISHED = 'import-unfinished.json'
# Every line has the fields of a line record (DATA_FILES.md): schema, at (when it was written), by. An import is
# the program's writing.
PROGRAM = program()
_LABEL = re.compile(r'^\[(S-[0-9A-Z]{4,8})\] ')
CONVERSATION_COLUMNS = ('provider', 'provider_conversation_id', 'title', 'created_at', 'updated_at', 'first_seen_at',
                        'last_seen_at', 'message_count', 'body_sha256', 'content_sha256', 'completeness', 'source_kind',
                        'source_locator', 'source_run_id', 'hidden')
MESSAGE_COLUMNS = ('message_index', 'message_id', 'role', 'content_kind', 'content', 'occurred_at')
REVISION_COLUMNS = ('revision_id', 'provider', 'provider_conversation_id', 'source_run_id', 'recorded_at', 'disposition',
                    'content_sha256')
RUN_COLUMNS = ('run_id', 'provider', 'source_kind', 'generated_at', 'imported_at', 'expected_count', 'captured_count',
               'failed_count', 'verification_status', 'source_sha256', 'source_snapshot_path',
               'retained_not_observed_count', 'retained_previous_verified_count', 'retained_newer_over_stale_count',
               'corruption_flags_json')

# Triggers on the archive's connection: what a transaction changed, for its files.
WATCH = '''
CREATE TEMP TABLE IF NOT EXISTS changed_sessions(provider TEXT NOT NULL, id TEXT NOT NULL, PRIMARY KEY(provider, id));
CREATE TEMP TABLE IF NOT EXISTS changed_revisions(revision_id INTEGER PRIMARY KEY);
CREATE TEMP TABLE IF NOT EXISTS changed_runs(run_id TEXT PRIMARY KEY);
CREATE TEMP TRIGGER IF NOT EXISTS session_put AFTER INSERT ON main.conversations
  BEGIN INSERT OR IGNORE INTO changed_sessions VALUES(new.provider, new.provider_conversation_id); END;
CREATE TEMP TRIGGER IF NOT EXISTS session_changed AFTER UPDATE ON main.conversations
  BEGIN INSERT OR IGNORE INTO changed_sessions VALUES(new.provider, new.provider_conversation_id); END;
CREATE TEMP TRIGGER IF NOT EXISTS message_put AFTER INSERT ON main.messages
  BEGIN INSERT OR IGNORE INTO changed_sessions VALUES(new.provider, new.provider_conversation_id); END;
CREATE TEMP TRIGGER IF NOT EXISTS message_removed AFTER DELETE ON main.messages
  BEGIN INSERT OR IGNORE INTO changed_sessions VALUES(old.provider, old.provider_conversation_id); END;
CREATE TEMP TRIGGER IF NOT EXISTS revision_put AFTER INSERT ON main.revisions
  BEGIN INSERT OR IGNORE INTO changed_sessions VALUES(new.provider, new.provider_conversation_id);
        INSERT OR IGNORE INTO changed_revisions VALUES(new.revision_id); END;
CREATE TEMP TRIGGER IF NOT EXISTS alias_put AFTER INSERT ON main.capture_aliases
  BEGIN INSERT OR IGNORE INTO changed_sessions VALUES(new.provider, new.canonical_id); END;
CREATE TEMP TRIGGER IF NOT EXISTS alias_removed AFTER DELETE ON main.capture_aliases
  BEGIN INSERT OR IGNORE INTO changed_sessions VALUES(old.provider, old.canonical_id); END;
CREATE TEMP TRIGGER IF NOT EXISTS run_put AFTER INSERT ON main.sync_runs
  BEGIN INSERT OR IGNORE INTO changed_runs VALUES(new.run_id); END;
'''


def _json(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + '\n').encode('utf-8')


def body_sha256(messages) -> str:
    """The body hash of a conversation's messages, as store.py computes it (role, content kind and content)."""
    payload = [{'role': m['role'], 'content_kind': m['content_kind'], 'content': m['content']} for m in messages]
    return hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()


def _folder_name(title) -> str:
    """The title part of a conversation's folder name: no control characters, and no dot or space at the end, which
    Windows drops when it opens the folder by its plain path."""
    name = display_title(title) if isinstance(title, str) and title.strip() else ''
    return re.sub(r'[\x00-\x1f\x7f]', '', name).rstrip(' .')


class SessionFiles:
    def __init__(self, root):
        self.root = Path(root)
        self._folders = None  # (provider, conversation id) -> its folder, read from the session.json files once
        self.problems: list[str] = []
        self.unreadable = False  # a session.json that exists but could not be read in this start

    # --- where -----------------------------------------------------------------------------------------

    def known(self):
        if self._folders is None:
            self._folders = {}
            for payload, folder in self.sessions():
                self._folders[(payload['provider'], payload['provider_conversation_id'])] = folder
        return self._folders

    def folder(self, provider, identity, title):
        known = self.known()
        key = (provider, identity)
        if key not in known:
            root = windows_io_path(self.root)
            taken = {m.group(1) for m in (_LABEL.match(p.name) for p in root.iterdir()) if m} if root.is_dir() else set()
            known[key] = self.root / f'[{pick_label("S", provider + ":" + identity, taken)}] {_folder_name(title) or provider}'.rstrip(' .')
        return known[key]

    # --- writing: in the archive's transaction, before its commit -------------------------------------------

    def write_changed(self, db, sessions, revisions, runs):
        """The files of what the transaction db changed. For each conversation its new versions first, then its
        messages, session.json last: a crash in between leaves a session.json that is still the committed one, and
        the start (bring_up) finds the half by the messages' body hash and the versions after last_revision."""
        note = {'kind': 'session_import_unfinished', 'sessions': sorted(map(list, set(sessions) | {
            tuple(db.execute('SELECT provider, provider_conversation_id FROM revisions WHERE revision_id=?', (r,)).fetchone())
            for r in revisions})), 'runs': sorted(runs), 'written': False}
        write_atomic(windows_io_path(self.root / UNFINISHED), _json(note), journal=False)
        new = {}
        for revision_id in sorted(revisions):
            row = db.execute('SELECT * FROM revisions WHERE revision_id=?', (revision_id,)).fetchone()
            new.setdefault((row['provider'], row['provider_conversation_id']), []).append(row)
        for key in sorted(set(sessions) | set(new)):
            title = (db.execute('SELECT title FROM conversations WHERE provider=? AND provider_conversation_id=?', key)
                     .fetchone() or [''])[0]
            for row in new.get(key, []):
                append(self.folder(*key, title) / REVISIONS, self._revision_line(row))
            self.write_session(db, *key)
        self.write_runs(db, sorted(runs))
        # Every file of the import is there: a crash before the commit now leaves an import the start takes whole.
        write_atomic(windows_io_path(self.root / UNFINISHED), _json(dict(note, written=True)), journal=False)

    def write_session(self, db, provider, identity):
        """messages.jsonl, then session.json (the file that says the conversation's files are complete)."""
        row = db.execute('SELECT * FROM conversations WHERE provider=? AND provider_conversation_id=?',
                         (provider, identity)).fetchone()
        if row is None:  # versions of a conversation that has no row (never written so; kept with its folder)
            return
        folder = self.folder(provider, identity, row['title'])
        aliases = [r[0] for r in db.execute('SELECT alias_id FROM capture_aliases WHERE provider=? AND canonical_id=? '
                                            'ORDER BY alias_id', (provider, identity))]
        last, count = db.execute('SELECT MAX(revision_id), COUNT(*) FROM revisions WHERE provider=? AND provider_conversation_id=?',
                                 (provider, identity)).fetchone()
        # revisions: how many versions revisions.jsonl holds, so that one missing below last_revision is seen.
        payload = dict({c: row[c] for c in CONVERSATION_COLUMNS}, schema=SCHEMA, kind='session', aliases=aliases,
                       last_revision=last, revisions=count)
        lines = b''.join(encode_line(dict({c: m[c] for c in MESSAGE_COLUMNS}, id=str(m['message_index']), kind='message',
                                          schema=SCHEMA, at=row['last_seen_at'], by=dict(PROGRAM)))
                         for m in db.execute('SELECT * FROM messages WHERE provider=? AND provider_conversation_id=? '
                                             'ORDER BY message_index', (provider, identity)))
        write_atomic(folder / MESSAGES, lines)
        write_atomic(folder / SESSION, _json(payload))

    @staticmethod
    def _revision_line(row):
        return dict({c: row[c] for c in REVISION_COLUMNS}, id=str(row['revision_id']), kind='session_revision',
                    schema=SCHEMA, at=row['recorded_at'], by=dict(PROGRAM), normalized=json.loads(row['normalized_json']))

    def _run_line(self, db, run_id):
        run = db.execute('SELECT * FROM sync_runs WHERE run_id=?', (run_id,)).fetchone()
        items = [dict(provider_conversation_id=i[0], item_status=i[1], detail_code=i[2]) for i in db.execute(
            'SELECT provider_conversation_id, item_status, detail_code FROM sync_run_items WHERE run_id=? '
            'ORDER BY provider_conversation_id, item_status', (run_id,))]
        return month_file(self.root / RUNS, run['imported_at']), dict(  # the month of at
            {c: run[c] for c in RUN_COLUMNS}, id=run_id, kind='session_run', schema=SCHEMA, at=run['imported_at'],
            by=dict(PROGRAM), items=items)

    def finished(self):
        """The import's write committed (or was put back whole): its note goes."""
        windows_io_path(self.root / UNFINISHED).unlink(missing_ok=True)

    def _undo_unfinished(self, db):
        """An import whose files were begun, not all written, and whose commit never came: each of its conversations gets its files
        again as the database has them, one the database does not have loses its folder, and its runs leave the
        runs files. Returns the conversations undone; None when there is no such import."""
        note = windows_io_path(self.root / UNFINISHED)
        try:
            written = json.loads(note.read_text(encoding='utf-8'))
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            self.problems.append('SESSION_IMPORT_NOTE_NOT_READ')
            return None
        runs = set(written.get('runs') or [])
        if written.get('written') is True or runs and all(
                db.execute('SELECT 1 FROM sync_runs WHERE run_id=?', (r,)).fetchone() for r in runs):
            self.finished()  # committed, or all its files written: the start takes them as they are
            return None
        import shutil
        undone = set()
        for provider, identity in written.get('sessions') or []:
            key = (provider, identity)
            folder = self.known().get(key)
            if db.execute('SELECT 1 FROM conversations WHERE provider=? AND provider_conversation_id=?', key).fetchone():
                last = db.execute('SELECT MAX(revision_id) FROM revisions WHERE provider=? AND provider_conversation_id=?',
                                  key).fetchone()[0]
                if folder is not None:
                    kept = [line for line in self.lines(folder / REVISIONS) if last is not None and line.get('revision_id', 0) <= last]
                    write_atomic(folder / REVISIONS, b''.join(encode_line(line) for line in kept))
                self.write_session(db, *key)
            elif folder is not None:
                shutil.rmtree(windows_io_path(folder))
                self.known().pop(key, None)
            undone.add(key)
        folder = windows_io_path(self.root / RUNS)
        for path in sorted(folder.glob('????-??.jsonl')) if folder.is_dir() and runs else ():
            lines = read_lines(path).records
            if any(line.get('id') in runs for line in lines):
                write_atomic(path, b''.join(encode_line(line) for line in lines if line.get('id') not in runs))
        self.finished()
        return undone

    def write_runs(self, db, run_ids):
        for run_id in run_ids:
            append(*self._run_line(db, run_id))

    # --- reading -------------------------------------------------------------------------------------------

    def sessions(self):
        """(payload of session.json, folder) of each conversation folder that can be read. Read in the long form of
        the path, as the files are written: a long path or a name Windows would change is found too."""
        root = windows_io_path(self.root)
        if not root.is_dir():
            return
        for folder in sorted(p for p in root.iterdir() if p.is_dir() and p.name != RUNS):
            path = folder / SESSION
            if not path.is_file():
                continue
            try:
                payload = json.loads(path.read_text(encoding='utf-8-sig'))
                if payload.get('kind') != 'session' or any(c not in payload for c in CONVERSATION_COLUMNS):
                    raise ValueError
            except (OSError, ValueError):
                self.problems.append('SESSION_FILE_INVALID:' + folder.name)
                self.unreadable = True
                continue
            yield payload, folder

    def lines(self, path):
        found = read_lines(path)
        self.problems += [f'{p}:{path.parent.name}/{path.name}' for p in found.problems]
        return found.records

    def runs(self):
        folder = windows_io_path(self.root / RUNS)
        for path in sorted(folder.glob('????-??.jsonl')) if folder.is_dir() else ():
            yield from self.lines(path)

    # --- the database as the files say ---------------------------------------------------------------------

    def _complete(self, payload, folder):
        """Whether a conversation's files are whole: the messages are those session.json was written with, and the
        versions go up to its last_revision and no further, as many as it says (a session.json of an earlier version
        does not say how many). (whole, the version lines)"""
        revisions = self.lines(folder / REVISIONS)
        last = payload.get('last_revision')
        ids = {line.get('revision_id') for line in revisions}
        versions = not ids if last is None else last in ids and all(isinstance(i, int) and i <= last for i in ids)
        if versions and isinstance(payload.get('revisions'), int):
            versions = len(ids) == payload['revisions']
        return body_sha256(self.lines(folder / MESSAGES)) == payload['body_sha256'] and versions, revisions

    def bring_up(self, db):
        """Make the archive's rows as the files say where they differ (a crash after a conversation's files and
        before the commit, a lost or restored database); a conversation whose files a crash left half written
        while session.json is still the committed one gets them again from the database; write the files of what
        the database holds and the files do not (an earlier version). One conversation or import whose content
        cannot be taken is reported and left; a session.json that cannot be read now stops only the export, so no
        second folder is made for it. Returns what was done; the caller commits."""
        rows = {(r['provider'], r['provider_conversation_id']): r for r in db.execute('SELECT * FROM conversations')}
        aliases = {}
        for provider, alias, canonical in db.execute('SELECT provider, alias_id, canonical_id FROM capture_aliases'):
            aliases.setdefault((provider, canonical), []).append(alias)
        last = {(r[0], r[1]): r[2] for r in db.execute(
            'SELECT provider, provider_conversation_id, MAX(revision_id) FROM revisions GROUP BY 1, 2')}
        restored, repaired, exported, seen = 0, 0, 0, set()
        undone = self._undo_unfinished(db) or set()
        repaired += len(undone & set(rows))  # given their files again as the database has them
        for payload, folder in self.sessions():
            key = (payload['provider'], payload['provider_conversation_id'])
            seen.add(key)
            if key in undone:
                continue
            try:
                now = dict({c: rows[key][c] for c in CONVERSATION_COLUMNS}, aliases=sorted(aliases.get(key, [])),
                           last_revision=last.get(key)) if key in rows else None
                wanted = dict({c: payload[c] for c in CONVERSATION_COLUMNS},
                              aliases=sorted(payload.get('aliases') or []), last_revision=payload.get('last_revision'))
                whole, revisions = self._complete(payload, folder)
                if now == wanted and whole:
                    continue
                if now is not None and (now == wanted or not whole):
                    # Not committed (or changed by hand): the database's version is the conversation's.
                    keep = last.get(key)
                    kept = [line for line in revisions if keep is not None and line.get('revision_id', 0) <= keep]
                    write_atomic(folder / REVISIONS, b''.join(encode_line(line) for line in kept))
                    self.write_session(db, *key)
                    repaired += 1
                    if now != wanted:
                        self.problems.append('SESSION_FILES_NOT_WHOLE:' + folder.name)
                    continue
                if not whole:  # no row to go back to: the files as they are, up to the last version session.json names
                    self.problems.append('SESSION_FILES_NOT_WHOLE:' + folder.name)
                top = payload.get('last_revision')
                revisions = [line for line in revisions if top is not None and line.get('revision_id', 0) <= top]
                db.execute('SAVEPOINT session_restore')
                try:
                    self._restore(db, payload, folder, revisions)
                    db.execute('RELEASE session_restore')
                    restored += 1
                except BaseException:
                    db.execute('ROLLBACK TO session_restore')
                    db.execute('RELEASE session_restore')
                    raise
            except (KeyError, TypeError, ValueError, AttributeError, sqlite3.Error) as error:
                self.problems.append(f'SESSION_NOT_TAKEN:{type(error).__name__}:{folder.name}')
        if not self.unreadable:
            for key in sorted(set(rows) - seen):
                folder = self.folder(*key, rows[key]['title'])
                lines = b''.join(encode_line(self._revision_line(row)) for row in db.execute(
                    'SELECT * FROM revisions WHERE provider=? AND provider_conversation_id=? ORDER BY revision_id', key))
                if lines:  # a new folder: the versions are written whole, not line by line
                    write_atomic(folder / REVISIONS, lines)
                self.write_session(db, *key)
                exported += 1
        filed = set()
        for run in self.runs():
            filed.add(run.get('id'))
            try:
                if db.execute('SELECT 1 FROM sync_runs WHERE run_id=?', (run['id'],)).fetchone() is not None:
                    continue
                db.execute('SAVEPOINT run_restore')
                try:
                    db.execute(f'INSERT INTO sync_runs({",".join(RUN_COLUMNS)}) VALUES({",".join("?" * len(RUN_COLUMNS))})',
                               [run[c] for c in RUN_COLUMNS])
                    db.executemany('INSERT OR IGNORE INTO sync_run_items VALUES(?,?,?,?)',
                                   [(run['id'], i['provider_conversation_id'], i['item_status'], i['detail_code'])
                                    for i in run.get('items') or []])
                    db.execute('RELEASE run_restore')
                except BaseException:
                    db.execute('ROLLBACK TO run_restore')
                    db.execute('RELEASE run_restore')
                    raise
                restored += 1
            except (KeyError, TypeError, ValueError, AttributeError, sqlite3.Error) as error:
                self.problems.append(f'SESSION_RUN_NOT_TAKEN:{type(error).__name__}:{run.get("id")}')
        missing = [r for (r,) in db.execute('SELECT run_id FROM sync_runs ORDER BY imported_at, run_id').fetchall()
                   if r not in filed]
        by_file = {}
        for run_id in missing:
            path, line = self._run_line(db, run_id)
            by_file.setdefault(path, []).append(line)
        for path, lines in by_file.items():  # each month file read once and written whole
            io_path = windows_io_path(path)
            held = io_path.read_bytes() if io_path.is_file() else b''
            if held and not held.endswith(b'\n'):
                held = held[:held.rfind(b'\n') + 1]  # a line a crash cut off is dropped, as append would
            write_atomic(path, held + b''.join(encode_line(line) for line in lines))
            exported += len(lines)
        return {'restored': restored, 'repaired': repaired, 'exported': exported, 'problems': list(self.problems)}

    def _restore(self, db, payload, folder, revisions):
        provider, identity = payload['provider'], payload['provider_conversation_id']
        db.execute(f'INSERT OR REPLACE INTO conversations({",".join(CONVERSATION_COLUMNS)}) '
                   f'VALUES({",".join("?" * len(CONVERSATION_COLUMNS))})', [payload[c] for c in CONVERSATION_COLUMNS])
        db.execute('DELETE FROM messages WHERE provider=? AND provider_conversation_id=?', (provider, identity))
        db.executemany('INSERT INTO messages VALUES(?,?,?,?,?,?,?,?)',
                       [(provider, identity, *(m[c] for c in MESSAGE_COLUMNS)) for m in self.lines(folder / MESSAGES)])
        db.execute('DELETE FROM capture_aliases WHERE provider=? AND canonical_id=?', (provider, identity))
        db.executemany('INSERT OR REPLACE INTO capture_aliases VALUES(?,?,?)',
                       [(provider, alias, identity) for alias in payload.get('aliases') or []])
        for line in revisions:
            db.execute(f'INSERT OR IGNORE INTO revisions({",".join(REVISION_COLUMNS)}, normalized_json) '
                       f'VALUES({",".join("?" * (len(REVISION_COLUMNS) + 1))})',
                       [line[c] for c in REVISION_COLUMNS] + [json.dumps(line['normalized'], ensure_ascii=False,
                                                                         sort_keys=True, separators=(',', ':'))])

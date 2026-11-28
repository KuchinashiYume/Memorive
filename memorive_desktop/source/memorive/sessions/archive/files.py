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

import json
from pathlib import Path
import re

from memorive.platform.naming import display_title
from memorive.platform.records.ids import pick_label
from memorive.platform.records.lines import append, encode_line, month_file, read_lines, write_atomic

SCHEMA = 1
SESSION, MESSAGES, REVISIONS, RUNS = 'session.json', 'messages.jsonl', 'revisions.jsonl', 'runs'
# Every line has the fields of a line record (DATA_FILES.md): schema, at (when it was written), by. An import is
# the program's writing.
PROGRAM = {'as': 'program', 'who': 'memo'}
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


class SessionFiles:
    def __init__(self, root):
        self.root = Path(root)
        self._folders = None  # (provider, conversation id) -> its folder, read from the session.json files once
        self.problems: list[str] = []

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
            taken = {m.group(1) for m in (_LABEL.match(p.name) for p in self.root.iterdir()) if m} if self.root.is_dir() else set()
            name = display_title(title) if isinstance(title, str) and title.strip() else ''
            known[key] = self.root / f'[{pick_label("S", provider + ":" + identity, taken)}] {name or provider}'.rstrip()
        return known[key]

    # --- writing: in the archive's transaction, before its commit -------------------------------------------

    def write_changed(self, db, sessions, revisions, runs):
        """The files of what the transaction db changed: conversations, their new versions, new imports."""
        for provider, identity in sorted(sessions):
            self.write_session(db, provider, identity)
        for (revision_id,) in sorted((r,) for r in revisions):
            row = db.execute('SELECT * FROM revisions WHERE revision_id=?', (revision_id,)).fetchone()
            folder = self.folder(row['provider'], row['provider_conversation_id'], '')
            append(folder / REVISIONS, self._revision_line(row))
        for run_id in sorted(runs):
            self.write_run(db, run_id)

    def write_session(self, db, provider, identity):
        row = db.execute('SELECT * FROM conversations WHERE provider=? AND provider_conversation_id=?',
                         (provider, identity)).fetchone()
        if row is None:  # versions of a conversation that has no row (never written so; kept with its folder)
            return
        folder = self.folder(provider, identity, row['title'])
        aliases = [r[0] for r in db.execute('SELECT alias_id FROM capture_aliases WHERE provider=? AND canonical_id=? '
                                            'ORDER BY alias_id', (provider, identity))]
        last = db.execute('SELECT MAX(revision_id) FROM revisions WHERE provider=? AND provider_conversation_id=?',
                          (provider, identity)).fetchone()[0]
        payload = dict({c: row[c] for c in CONVERSATION_COLUMNS}, schema=SCHEMA, kind='session', aliases=aliases,
                       last_revision=last)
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

    def write_run(self, db, run_id):
        run = db.execute('SELECT * FROM sync_runs WHERE run_id=?', (run_id,)).fetchone()
        items = [dict(provider_conversation_id=i[0], item_status=i[1], detail_code=i[2]) for i in db.execute(
            'SELECT provider_conversation_id, item_status, detail_code FROM sync_run_items WHERE run_id=? '
            'ORDER BY provider_conversation_id, item_status', (run_id,))]
        append(month_file(self.root / RUNS, run['imported_at']),  # the month of at
               dict({c: run[c] for c in RUN_COLUMNS}, id=run_id, kind='session_run', schema=SCHEMA,
                    at=run['imported_at'], by=dict(PROGRAM), items=items))

    # --- reading -------------------------------------------------------------------------------------------

    def sessions(self):
        """(payload of session.json, folder) of each conversation folder that can be read."""
        if not self.root.is_dir():
            return
        for folder in sorted(p for p in self.root.iterdir() if p.is_dir() and p.name != RUNS):
            path = folder / SESSION
            if not path.is_file():
                continue
            try:
                payload = json.loads(path.read_text(encoding='utf-8'))
                if payload.get('kind') != 'session' or any(c not in payload for c in CONVERSATION_COLUMNS):
                    raise ValueError
            except (OSError, ValueError):
                self.problems.append('SESSION_FILE_INVALID:' + folder.name)
                continue
            yield payload, folder

    def lines(self, path):
        found = read_lines(path)
        self.problems += [f'{p}:{path.parent.name}/{path.name}' for p in found.problems]
        return found.records

    def runs(self):
        folder = self.root / RUNS
        for path in sorted(folder.glob('????-??.jsonl')) if folder.is_dir() else ():
            yield from self.lines(path)

    # --- the database as the files say ---------------------------------------------------------------------

    def bring_up(self, db):
        """Make the archive's rows as the files say where they differ (a crash before the commit, a lost or
        restored database), and write the files of what the database holds and the files do not (an earlier
        version). Returns what was done; the caller commits."""
        rows = {(r['provider'], r['provider_conversation_id']): r for r in db.execute('SELECT * FROM conversations')}
        aliases = {}
        for provider, alias, canonical in db.execute('SELECT provider, alias_id, canonical_id FROM capture_aliases'):
            aliases.setdefault((provider, canonical), []).append(alias)
        last = {(r[0], r[1]): r[2] for r in db.execute(
            'SELECT provider, provider_conversation_id, MAX(revision_id) FROM revisions GROUP BY 1, 2')}
        restored, exported, seen = 0, 0, set()
        for payload, folder in self.sessions():
            key = (payload['provider'], payload['provider_conversation_id'])
            seen.add(key)
            now = dict({c: rows[key][c] for c in CONVERSATION_COLUMNS}, aliases=sorted(aliases.get(key, [])),
                       last_revision=last.get(key)) if key in rows else None
            wanted = dict({c: payload[c] for c in CONVERSATION_COLUMNS}, aliases=sorted(payload.get('aliases', [])),
                          last_revision=payload.get('last_revision'))
            if now != wanted:
                self._restore(db, payload, folder)
                restored += 1
        for key in sorted(set(rows) - seen):
            self.write_session(db, *key)
            for row in db.execute('SELECT * FROM revisions WHERE provider=? AND provider_conversation_id=? '
                                  'ORDER BY revision_id', key):
                append(self.folder(*key, '') / REVISIONS, self._revision_line(row))
            exported += 1
        filed = set()
        for run in self.runs():
            filed.add(run['id'])
            if db.execute('SELECT 1 FROM sync_runs WHERE run_id=?', (run['id'],)).fetchone() is None:
                db.execute(f'INSERT INTO sync_runs({",".join(RUN_COLUMNS)}) VALUES({",".join("?" * len(RUN_COLUMNS))})',
                           [run[c] for c in RUN_COLUMNS])
                db.executemany('INSERT OR IGNORE INTO sync_run_items VALUES(?,?,?,?)',
                               [(run['id'], i['provider_conversation_id'], i['item_status'], i['detail_code'])
                                for i in run.get('items', [])])
                restored += 1
        for (run_id,) in db.execute('SELECT run_id FROM sync_runs ORDER BY imported_at, run_id').fetchall():
            if run_id not in filed:
                self.write_run(db, run_id)
                exported += 1
        return {'restored': restored, 'exported': exported, 'problems': list(self.problems)}

    def _restore(self, db, payload, folder):
        provider, identity = payload['provider'], payload['provider_conversation_id']
        db.execute(f'INSERT OR REPLACE INTO conversations({",".join(CONVERSATION_COLUMNS)}) '
                   f'VALUES({",".join("?" * len(CONVERSATION_COLUMNS))})', [payload[c] for c in CONVERSATION_COLUMNS])
        db.execute('DELETE FROM messages WHERE provider=? AND provider_conversation_id=?', (provider, identity))
        db.executemany('INSERT INTO messages VALUES(?,?,?,?,?,?,?,?)',
                       [(provider, identity, *(m[c] for c in MESSAGE_COLUMNS)) for m in self.lines(folder / MESSAGES)])
        db.execute('DELETE FROM capture_aliases WHERE provider=? AND canonical_id=?', (provider, identity))
        db.executemany('INSERT OR REPLACE INTO capture_aliases VALUES(?,?,?)',
                       [(provider, alias, identity) for alias in payload.get('aliases', [])])
        for line in self.lines(folder / REVISIONS):
            db.execute(f'INSERT OR IGNORE INTO revisions({",".join(REVISION_COLUMNS)}, normalized_json) '
                       f'VALUES({",".join("?" * (len(REVISION_COLUMNS) + 1))})',
                       [line[c] for c in REVISION_COLUMNS] + [json.dumps(line['normalized'], ensure_ascii=False,
                                                                         sort_keys=True, separators=(',', ':'))])

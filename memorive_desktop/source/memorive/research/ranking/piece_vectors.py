"""The vectors of the excerpts' pieces, for users who chose a vector model in the research weights page.

Word search works without them (word_search.py); vectors only help it along. research_ranking.py asks scores() for the
question's closeness to the pieces that have a vector, and never makes missing ones: PieceVectors.run does that in the
background, so a question does not wait. service.py and desktop.py wire it.

When vectors are made: with a local model, by itself (after a question, after material was added, when the model is
chosen), unless the user stopped it. With a cloud model only when the user presses start, because the text of the
project is sent to that service. Material of a temporary conversation gets none.

They are kept in a file of their own next to the workspace's database (research_vectors.sqlite3), as half-precision
numbers of length 1. The file holds nothing that cannot be made again. A vector belongs to a space: the model's name
without its provider, and the way excerpts are cut. A renamed profile, another address of the same model or a new check
of the connection keep the space; another model, or another size of it (the tag after the colon), has another one.
"""
from __future__ import annotations

import sqlite3
import threading
import time
from contextlib import contextmanager

from memorive.research.ranking.word_search import PIECE_VERSION
from memorive.research.workspace.store import digest, now

FILE = 'research_vectors.sqlite3'
BATCH = 64


def space_of(model_name):
    return digest([PIECE_VERSION, model_name.split('/')[-1].lower().removesuffix(':latest')])[:24]


def key_of(text):
    return digest(text.encode('utf-8'))[:32]


class PieceVectors:
    """The vectors of one workspace. embed: the workspace's embedding function; model_of(profile_ref): the profile's
    row in the embedding catalog, or None when it cannot be used now."""

    def __init__(self, root, *, embed, model_of, pieces_of, profile_of, busy=lambda: False, on_stored=lambda project: None):
        self.path = root / FILE
        self.embed, self.model_of = embed, model_of
        self.pieces_of = pieces_of      # pieces_of(project): the texts of all pieces that should have a vector
        self.profile_of = profile_of    # profile_of(project): the vector model the user chose, or None
        self.busy = busy                # a question is being answered: its model calls go first
        self.on_stored = on_stored      # called once all vectors of a project are there
        self.kept = {}                  # (project, space): (stamp, keys of the rows, their vectors)
        self.lock = threading.Lock()
        self.progress = {}              # project: {'state','done','total','error'} of the run now or last
        self.stop_requested = set()
        self.thread = None
        self.waiting = {}               # project: (the vector model it was asked for with, whether the user asked)
        self.closed = False

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=15, isolation_level=None)
        try:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE IF NOT EXISTS vectors(project TEXT NOT NULL,space TEXT NOT NULL,key TEXT NOT NULL,'
                       'vector BLOB NOT NULL,PRIMARY KEY(project,space,key))')
            db.execute('CREATE TABLE IF NOT EXISTS stopped(project TEXT PRIMARY KEY,at TEXT NOT NULL)')
            yield db
        finally:
            db.close()

    # --- what a question uses ---------------------------------------------------------------------

    def scores(self, project, profile_ref, query, texts):
        """(closeness of each text to the query, how many texts have a vector, the receipt of the one call made).
        Only a text without a vector scores 0. texts: the pieces, as pieces_of gives them."""
        import numpy as np
        model = self._model(profile_ref)
        stored, matrix = self._matrix(project, space_of(model['model_name']))
        at = [stored.get(key_of(text), -1) for text in texts]
        have = sum(i >= 0 for i in at)
        if not have:
            return np.zeros(len(texts)), 0, None
        vectors, receipt = self._vectors(profile_ref, [query])
        question = np.asarray(vectors[0], dtype=np.float32)
        if question.shape[0] != matrix.shape[1]:
            raise ValueError('EMBEDDING_DIMENSION_MISMATCH')
        question /= np.linalg.norm(question) or 1
        close = np.concatenate([matrix[i:i + 8192].astype(np.float32) @ question for i in range(0, len(matrix), 8192)])
        return np.asarray([min(1., max(close[i], 1e-6)) if i >= 0 else 0. for i in at]), have, receipt

    def _model(self, profile_ref):
        model = self.model_of(profile_ref)
        if not model:
            raise ValueError('EMBEDDING_PROFILE_UNAVAILABLE')
        return model

    def _matrix(self, project, space):
        """({key: row}, the stored vectors of a project), read again when something was stored since."""
        import numpy as np
        if not self.path.exists():
            return {}, np.zeros((0, 0), np.float16)
        with self._db() as db:
            stamp = db.execute('SELECT COUNT(*),MAX(rowid) FROM vectors WHERE project=? AND space=?', (project, space)).fetchone()
            kept = self.kept.get((project, space))
            if kept and kept[0] == stamp:
                return kept[1], kept[2]
            rows = db.execute('SELECT key,vector FROM vectors WHERE project=? AND space=? ORDER BY rowid', (project, space)).fetchall()
        size = len(rows[-1][1]) if rows else 0
        rows = [r for r in rows if len(r[1]) == size]  # all of one length; others belong to no comparison
        matrix = np.frombuffer(b''.join(r[1] for r in rows), dtype=np.float16).reshape(len(rows), size // 2) if rows else np.zeros((0, 0), np.float16)
        keys = {r[0]: i for i, r in enumerate(rows)}
        self.kept = {(project, space): (stamp, keys, matrix)}
        return keys, matrix

    def _vectors(self, profile_ref, texts):
        import numpy as np
        result = self.embed(profile_ref=profile_ref, inputs=texts, job_id='research-' + digest([profile_ref, texts, now()])[:24])
        receipt = result.get('execution_receipt') or {}
        if result.get('status') != 'PASS' or receipt.get('status') != 'PASS' or not receipt.get('behavior_sha256'):
            raise ValueError('EMBEDDING_RECEIPT_REQUIRED')
        values = result.get('embeddings', result.get('vectors'))
        if not isinstance(values, list) or len(values) != len(texts):
            raise ValueError('EMBEDDING_RESULT_INVALID')
        for vector in values:
            if not isinstance(vector, list) or not vector or not np.isfinite(np.asarray(vector, dtype=np.float32)).all():
                raise ValueError('EMBEDDING_INVALID')
        return values, receipt

    # --- making them in the background ------------------------------------------------------------

    def request(self, project, *, by_user=False):
        """Make the missing vectors of a project soon. by_user: the user pressed start."""
        profile = self.profile_of(project)
        model = self.model_of(profile) if profile else None
        if self.closed or not model:
            return False
        with self._db() as db:
            if by_user:
                db.execute('DELETE FROM stopped WHERE project=?', (project,))
            elif model['profile_kind'] != 'LOCAL' or db.execute('SELECT 1 FROM stopped WHERE project=?', (project,)).fetchone():
                return False
        with self.lock:
            self.waiting[project] = (profile, by_user or self.waiting.get(project) == (profile, True))
            self.stop_requested.discard(project)
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._work, name='memo-piece-vectors', daemon=True)
                self.thread.start()
        return True

    def stop(self, project):
        """Stop, and stay stopped until the user starts it again."""
        with self._db() as db:
            db.execute('INSERT OR REPLACE INTO stopped VALUES(?,?)', (project, now()))
        with self.lock:
            self.stop_requested.add(project)
            self.waiting.pop(project, None)

    def close(self):
        self.closed = True

    def status(self, project):
        """For the settings page: the model, how many pieces have a vector, and whether a run is on."""
        profile = self.profile_of(project)
        if not profile:
            return {'state': 'OFF', 'done': 0, 'total': 0}
        model = self.model_of(profile)
        shown = {'profile_ref': profile, 'profile_kind': (model or {}).get('profile_kind'),
                 'model': (model or {}).get('display_name') or (model or {}).get('model_name')}
        if not model:
            return dict(shown, state='UNAVAILABLE', done=0, total=0)
        running = self.progress.get(project, {})
        with self.lock:
            waiting = project in self.waiting
        if running.get('state') == 'RUNNING' or waiting:
            return dict(shown, state='RUNNING', done=running.get('done', 0), total=running.get('total', 0))
        stored, _ = self._matrix(project, space_of(model['model_name']))
        keys = {key_of(t) for t in self.pieces_of(project)}
        with self._db() as db:
            stopped = bool(db.execute('SELECT 1 FROM stopped WHERE project=?', (project,)).fetchone())
        state = 'ERROR' if running.get('state') == 'ERROR' else 'STOPPED' if stopped else 'IDLE'
        return dict(shown, state=state, done=len(keys & stored.keys()), total=len(keys), error=running.get('error'))

    def _work(self):
        while not self.closed:
            with self.lock:
                if not self.waiting:
                    self.thread = None
                    return
                project = next(iter(self.waiting))
                profile, by_user = self.waiting.pop(project)
                self.progress[project] = {'state': 'RUNNING', 'done': 0, 'total': 0}
            try:
                state, error = self._run(project, profile, by_user), None
            except Exception as exc:  # noqa: BLE001 - shown on the page; the next request tries again
                state, error = 'ERROR', str(exc)[:120]
            self.progress[project] = dict(self.progress[project], state=state, error=error)

    def _run(self, project, profile, by_user):
        import numpy as np
        if self.profile_of(project) != profile:
            return 'IDLE'  # while this waited the user chose another model, which may be a cloud one not started yet
        model = self._model(profile)
        if model['profile_kind'] != 'LOCAL' and not by_user:
            return 'IDLE'
        space = space_of(model['model_name'])
        texts = {key_of(t): t for t in self.pieces_of(project)}
        with self._db() as db:
            there = {r[0] for r in db.execute('SELECT key FROM vectors WHERE project=? AND space=?', (project, space))}
        missing = [k for k in texts if k not in there]
        progress = self.progress[project]
        progress.update(total=len(texts), done=len(texts) - len(missing))
        for at in range(0, len(missing), BATCH):
            while self.busy() and not self.closed:
                time.sleep(.2)
            if self.closed or project in self.stop_requested:
                return 'STOPPED'
            if self.profile_of(project) != profile:
                return 'IDLE'  # the user chose another model meanwhile; that choice made its own request
            keys = missing[at:at + BATCH]
            vectors, _ = self._vectors(profile, [texts[k] for k in keys])
            rows = np.asarray(vectors, dtype=np.float32)
            rows /= np.maximum(np.linalg.norm(rows, axis=1, keepdims=True), 1e-12)
            with self._db() as db:
                db.execute('BEGIN IMMEDIATE')
                db.executemany('INSERT OR REPLACE INTO vectors VALUES(?,?,?,?)',
                               [(project, space, k, row.astype(np.float16).tobytes()) for k, row in zip(keys, rows)])
                db.execute('COMMIT')
            progress['done'] += len(keys)
        # What this project no longer needs: pieces that changed or went away, and the vectors of another model.
        with self._db() as db:
            gone = [(project, space, k) for k in there if k not in texts]
            db.execute('BEGIN IMMEDIATE')
            db.executemany('DELETE FROM vectors WHERE project=? AND space=? AND key=?', gone)
            db.execute('DELETE FROM vectors WHERE project=? AND space<>?', (project, space))
            db.execute('COMMIT')
        self.on_stored(project)
        return 'IDLE'

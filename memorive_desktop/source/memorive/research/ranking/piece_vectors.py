"""The vectors of the excerpts' pieces, for the search of research Q&A.

Word search works without them (word_search.py); vectors only help it along. research_ranking.py asks scores() for the
question's closeness to the pieces that have a vector, and never makes missing ones: PieceVectors does that in the
background, so a question does not wait. service.py and desktop.py wire it.

Where they come from is the research weights setting embedding_profile_ref:
  PROCESSING, the default   from the vectors step 02 made of the papers' chunks (processed_vectors.py). No model is asked
                            and no text sent; material that was not processed has none.
  a vector model            made of the pieces themselves. With a local model by itself (after a question, after material
                            was added, when the model is chosen), unless the user stopped it. With a cloud model only when
                            the user presses start, because the text of the project is sent to that service.
  None                      none are used.
The question itself is always sent to the vector model, of step 02 or the one chosen; to a service step 02 uses only when
the search says it may, and to none when the search is one on this computer. Material of a temporary conversation gets none.

They are kept in a file of their own next to the workspace's database (research_vectors.sqlite3), as half-precision
numbers of length 1. The file holds nothing that cannot be made again. A vector belongs to a space: the model's name
without its provider, and the way excerpts are cut. A renamed profile, another address of the same model or a new check
of the connection keep the space; another model, or another size of it (the tag after the colon), has another one.
"""
from __future__ import annotations

import collections
import sqlite3
import threading
import time
from contextlib import contextmanager

from memorive.research.ranking.processed_vectors import PROCESSING, averaged
from memorive.research.ranking.word_search import PIECE_VERSION
from memorive.research.workspace.store import digest, now

FILE = 'research_vectors.sqlite3'
BATCH = 64
# text: with the title, as a vector model is given it and as it is found again; plain: without; source: the hash of the
# file the paper was made from, or None.
Piece = collections.namedtuple('Piece', 'text plain source')


def space_of(model_name):
    return digest([PIECE_VERSION, model_name.split('/')[-1].lower().removesuffix(':latest')])[:24]


SPACE_OF_PROCESSING = digest([PIECE_VERSION, PROCESSING])[:24]  # step 02 has one model


def key_of(text):
    return digest(text.encode('utf-8'))[:32]


class PieceVectors:
    """The vectors of one workspace. embed: the workspace's embedding function; model_of(profile_ref): the profile's
    row in the embedding catalog (of PROCESSING: that of step 02), or None when it cannot be used now."""

    def __init__(self, root, *, embed, model_of, pieces_of, profile_of, busy=lambda: False, on_stored=lambda project: None,
                 papers_of=lambda sources: {}, chunks_of=lambda paper: None, state_of=lambda project: None):
        self.path = root / FILE
        self.embed, self.model_of = embed, model_of
        self.pieces_of = pieces_of      # pieces_of(project): all pieces that should have a vector
        self.profile_of = profile_of    # profile_of(project): where the vectors come from, as the user set it
        self.papers_of = papers_of      # papers_of(sources): {source: paper}, of those step 02 made vectors of
        self.chunks_of = chunks_of      # chunks_of(paper): (chunk texts, their vectors) of it, or None
        self.state_of = state_of        # state_of(project): changes when material is added or a paper processed
        self.taken_over = {}            # project: state_of it when step 02's vectors were last taken over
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

    def scores(self, project, profile_ref, query, texts, may_send=False, local=False):
        """(closeness of each text to the query, how many texts have a vector, the receipt of the one call made).
        Only a text without a vector scores 0. texts: the pieces, as pieces_of gives them. may_send: the query may be sent
        to a service that nobody chose for this search, only for step 02. local: it is sent to no service."""
        import numpy as np
        model = self.model_of(profile_ref) if profile_ref == PROCESSING else self._model(profile_ref)
        if not model or model['profile_kind'] != 'LOCAL' and (local or profile_ref == PROCESSING and not may_send):
            return np.zeros(len(texts)), 0, None  # searched by words
        stored, matrix = self._matrix(project, self._space(profile_ref, model))
        at = [stored.get(key_of(text), -1) for text in texts]
        have = sum(i >= 0 for i in at)
        if not have:
            return np.zeros(len(texts)), 0, None
        vectors, receipt = self._vectors(model['profile_ref'], [query])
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

    @staticmethod
    def _space(profile_ref, model):
        return SPACE_OF_PROCESSING if profile_ref == PROCESSING else space_of(model['model_name'])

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
            rows = db.execute("SELECT key,vector FROM vectors WHERE project=? AND space=? AND vector<>x'' ORDER BY rowid", (project, space)).fetchall()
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
        if self.closed or not profile:
            return False
        if profile == PROCESSING:
            if self.taken_over.get(project, ()) == self.state_of(project):
                return False  # nothing was added and no paper processed since
        else:
            model = self.model_of(profile)
            if not model:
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
        if profile == PROCESSING:
            return self._status_of_processing(project)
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
        keys = {key_of(p.text) for p in self.pieces_of(project)}
        with self._db() as db:
            stopped = bool(db.execute('SELECT 1 FROM stopped WHERE project=?', (project,)).fetchone())
        state = 'ERROR' if running.get('state') == 'ERROR' else 'STOPPED' if stopped else 'IDLE'
        return dict(shown, state=state, done=len(keys & stored.keys()), total=len(keys), error=running.get('error'))

    def _status_of_processing(self, project):
        """Of the pieces of processed papers, how many have a vector; the others of the project are searched by words."""
        model = self.model_of(PROCESSING) or {}
        shown = {'profile_ref': PROCESSING, 'profile_kind': model.get('profile_kind'),
                 'model': model.get('display_name') or model.get('model_name')}
        running = self.progress.get(project, {})
        with self.lock:
            waiting = project in self.waiting
        if running.get('state') == 'RUNNING' or waiting:
            return dict(shown, state='RUNNING', done=running.get('done', 0), total=running.get('total', 0))
        pieces = self.pieces_of(project)
        processed = self.papers_of({p.source for p in pieces if p.source})
        keys = {key_of(p.text) for p in pieces if p.source in processed}
        state = 'ERROR' if running.get('state') == 'ERROR' else 'IDLE' if model else 'UNAVAILABLE'
        return dict(shown, state=state, done=len(keys & self._there(project, SPACE_OF_PROCESSING)), total=len(keys),
                    without=len({key_of(p.text) for p in pieces} - keys), error=running.get('error'))

    def _there(self, project, space):
        with self._db() as db:
            return {r[0] for r in db.execute('SELECT key FROM vectors WHERE project=? AND space=?', (project, space))}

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
        if profile == PROCESSING:
            return self._take_over(project)
        model = self._model(profile)
        if model['profile_kind'] != 'LOCAL' and not by_user:
            return 'IDLE'
        space = space_of(model['model_name'])
        texts = {key_of(p.text): p.text for p in self.pieces_of(project)}
        there = self._there(project, space)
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
            self._store(project, space, {k: row.astype(np.float16).tobytes() for k, row in zip(keys, rows)})
            progress['done'] += len(keys)
        self._tidy(project, space, [k for k in there if k not in texts])
        return 'IDLE'

    def _take_over(self, project):
        """The vectors of the pieces of processed papers from those step 02 made of the papers' chunks. A piece none of
        them stands in is marked as looked at, by an empty vector."""
        import numpy as np
        state = self.state_of(project)
        pieces = {key_of(p.text): p for p in self.pieces_of(project)}
        there = self._there(project, SPACE_OF_PROCESSING)
        papers = self.papers_of({p.source for p in pieces.values() if p.source})
        missing = collections.defaultdict(list)
        for key, piece in pieces.items():
            if piece.source in papers and key not in there:
                missing[papers[piece.source]].append(key)
        progress = self.progress[project]
        total = sum(p.source in papers for p in pieces.values())
        progress.update(total=total, done=total - sum(map(len, missing.values())))
        for paper, keys in missing.items():
            while self.busy() and not self.closed:
                time.sleep(.2)
            if self.closed or self.profile_of(project) != PROCESSING:
                return 'IDLE'
            made = self.chunks_of(paper)
            if made is not None:
                rows, found = averaged([pieces[k].plain for k in keys], *made)
                self._store(project, SPACE_OF_PROCESSING, {k: row.astype(np.float16).tobytes() if ok else b''
                                                           for k, row, ok in zip(keys, rows, found)})
            progress['done'] += len(keys)
        self._tidy(project, SPACE_OF_PROCESSING, [k for k in there if k not in pieces])
        self.taken_over[project] = state
        return 'IDLE'

    def _store(self, project, space, vectors):
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.executemany('INSERT OR REPLACE INTO vectors VALUES(?,?,?,?)', [(project, space, k, v) for k, v in vectors.items()])
            db.execute('COMMIT')

    def _tidy(self, project, space, gone):
        """Remove what this project no longer needs: pieces that changed or went away, and the vectors of another model."""
        with self._db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.executemany('DELETE FROM vectors WHERE project=? AND space=? AND key=?', [(project, space, k) for k in gone])
            db.execute('DELETE FROM vectors WHERE project=? AND space<>?', (project, space))
            db.execute('COMMIT')
        if space != SPACE_OF_PROCESSING:
            self.taken_over.pop(project, None)
        self.on_stored(project)

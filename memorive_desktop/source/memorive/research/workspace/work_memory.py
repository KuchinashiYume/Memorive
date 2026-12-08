"""A project's working memory (beta): what one agent leaves so another can go on. Works and their
records, reached only by external agents through developer_api.py with the 'work' permission the user
ticked: memo.work_list, work_resume, work_update, work_search. Not used by the window or research
chat; no model. Object kinds work, work_record and work_version (each saved version, never changed),
each with schema_version. The writer is the calling client, and nothing says the user confirmed
anything. Order is always that of first writing: reading or rewording does not move a record, and
search goes by words alone.
"""
from datetime import datetime
from pathlib import Path

from memorive.research.workspace.private_notes import excerpt_refusal
from memorive.research.workspace.store import now, uid
from memorive.research.workspace.work_files import INBOX, empty_inbox, inbox_notes, state_after_commit, user_conventions

KINDS = ('progress', 'assessment', 'decision', 'discussion', 'convention', 'lesson')
STATUSES = ('active', 'paused', 'done')
APPLIES = ('conversation', 'action', 'always')
FORMATS = {'work': 'MemoWork-v1', 'work_record': 'MemoWorkRecord-v1', 'work_version': 'MemoWorkVersion-v1',
           'work_inbox': 'MemoWorkInbox-v1'}
# An excerpt a record rests on, read now: changed (依据已变), the material is another version now or a file under it
# changed; gone (依据不在了), the excerpt or its material is not there any more.
EVIDENCE_CHANGED, EVIDENCE_GONE = 'changed', 'gone'
PAGE_CHARS = 16000  # of records in one answer: an agent takes about 25,000 tokens, and a Chinese character is about one
BEFORE_YOU_ACT = 'This project has conventions for doing things. Before you merge, push, delete or publish, call memo_work_search with before_action.'


def _text(most, about=None):
    return dict({'type': 'string', 'minLength': 1, 'maxLength': most, 'pattern': r'\S'}, **({'description': about} if about else {}))


def _choice(values, about):
    return {'type': 'string', 'enum': list(values), 'description': about}


def _spec(properties, *required):
    return {'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}


_ID, _PROJECT = _text(200), _text(200, 'The id of the project: in .memorive/project.json of the folder you work in, or '
                                          'from memo_work_list or memo_projects.')
_VERSION = {'type': 'integer', 'minimum': 1}
_RECORD = _spec({
    'record_id': _text(200, 'To change a record that is there; leave it out for a new one.'),
    'version': dict(_VERSION, description='With record_id: the version of it that you read.'),
    'kind': _choice(KINDS, 'progress: what was done and what came of it. assessment: what its author thinks, a suspicion too. decision: what the '
                           'user decided. discussion: raised, not decided; a question of the user is one. convention: how the user wants things '
                           'done. lesson: what is worth knowing elsewhere.'),
    'text': _text(4000, 'In the words of its author; a suspicion stays a suspicion.'),
    'source': _text(2000, "Where it can be checked: the user's own words, quoted, for a decision, a discussion or a convention; a commit, a file "
                          'or a run for progress. Leave it out for what you found yourself.'),
    'applies': _choice(APPLIES, 'For a convention. conversation: while talking with the user, such as the language of answers. action: when the '
                                'thing named in action is done. always: only if the user asked to be reminded every time.'),
    'action': _text(500, 'With applies action: when, in a sentence, such as "before a page is merged into main".'),
    'evidence_ids': {'type': 'array', 'items': _ID, 'maxItems': 24, 'description': 'Excerpts of the local material it rests on: ids from memo_search.'},
})
SCHEMAS = {
    'memo.work_list': _spec({'project': _PROJECT, 'status': _choice(STATUSES, 'Only these. Without it: active and paused.')}),
    'memo.work_resume': _spec({
        'project': _PROJECT, 'work_id': _ID,
        'before': _text(200, 'A record_id: the records written before it, when there were too many for one answer.'),
        'versions_of': _text(200, 'The id of the work or of one of its records: all its versions instead, the oldest first.')}, 'project', 'work_id'),
    'memo.work_update': _spec({
        'project': _PROJECT,
        'work_id': _text(200, 'Leave it out to begin a new work, if none of memo_work_list is this one.'),
        'version': dict(_VERSION, description='The version of the work that you read; needed to change its name, status or next step.'),
        'name': _text(160, 'What the work is, as the user would call it.'),
        'status': _choice(STATUSES, 'active: being done. paused: put aside. done: finished.'),
        'next_step': {'type': 'string', 'maxLength': 1000, 'description': 'So that someone else can begin with it.'},
        'records': {'type': 'array', 'items': _RECORD, 'maxItems': 20},
        'inbox_filed': _text(64, 'The inbox sha256 from memo_work_resume, once its notes are written down as records of this call: the inbox is emptied. '
                              'Passing it again gives the records written the first time.')},
        'project'),
    'memo.work_report': _spec({'project': _PROJECT}),
    'memo.work_search': _spec({
        'project': _PROJECT, 'query': _text(1000, 'The question, or with before_action what you are about to do.'),
        'limit': {'type': 'integer', 'minimum': 1, 'maximum': 24},
        'before_action': {'type': 'boolean', 'description': 'Give the conventions for doing things, all of them, instead of what fits the question.'}},
        'project', 'query'),
}
INSTRUCTIONS = ('This is also where the working memory of the projects is (beta). When the user goes on with something from before ("continue", '
                '"yesterday"), begin with memo_work_list; write down with memo_work_update where a work stands. Before you merge, push, delete or '
                'publish, also when the user tells you to, call memo_work_search with before_action: it gives the conventions of the user for that.')
READ_ONLY = frozenset({'memo.work_list', 'memo.work_resume', 'memo.work_search', 'memo.work_report'})
DESCRIPTIONS = {
    'memo.work_list':
        'Working memory (beta). Call it first when the user wants to go on with something from before ("continue", "yesterday"), before looking '
        'through files: the works of the projects of this client that are active or paused, with their next step. If more than one fits what the '
        'user said, name them and let the user choose; the one written last is not for that reason the one that is meant.',
    'memo.work_resume':
        'Working memory (beta): what is known of one work, to go on with it. Its next step, its records in the order they were first written, and '
        'the conventions that apply to any work of the project. Begin with the next step; what was ruled out need not be tried again. A record is '
        'what the client named in by wrote, and the word of the user only where its source quotes them. When you find that one is wrong, change it '
        'with memo_work_update. versions_of shows what it said before. An excerpt a record rests on with state changed is another version now, with state gone it is not there any more: check what the record says before you go on from it. An excerpt of a knowledge entry names '
        'the version it is of and its state now (knowledge); why that version says what it says, and what replaced it, is in memo_judgment_history. conventions_file is what the user wrote in conventions.md of the project: '
        'follow it like the conventions. inbox holds notes an agent wrote while memo was not running: write them down with memo_work_update and '
        'pass its sha256 as inbox_filed.',
    'memo.work_update':
        'Working memory (beta): write down where a work stands, for whoever goes on with it. A new work (name), its status or next step, new '
        'records, or a change of a record that is there (record_id, and the version you read). Write when something was ruled out, found or '
        'decided, and before you stop. Change the record that already says it instead of adding one that says it again; the earlier version is '
        'kept. WORK_VERSION_CONFLICT or RECORD_VERSION_CONFLICT: it was changed since you read it, or the version is missing; read it again.',
    'memo.work_report':
        'Working memory (beta): numbers only, no names, texts or ids, for a report the user attaches to an issue about the working memory: how '
        'many works and records of each kind, how many records rest on excerpts that changed or are gone, and how many characters '
        'memo_work_resume gives for each work not done. Call it only when the user asks for this report, and give it to them as it is.',
    'memo.work_search':
        'Working memory (beta). Call it with before_action before you merge, push, delete or publish, also when the user tells you to, and say '
        'what you are about to do: it gives the conventions the user set for that. Otherwise it finds the records, of all works of a project, that '
        'share words with a question; ask in the language they are written in. For the local papers and notes there is memo_search.',
}


def _when(at):
    return datetime.fromisoformat(at).astimezone().isoformat(timespec='minutes')


def _shown_work(work):
    return {'work_id': work['id'], 'name': work['name'], 'status': work['status'], 'next_step': work['next_step'], 'version': work['version'],
            'last_by': work['last_by']['name'], 'last_at': _when(work['last_at'])}


def _shown_record(record):
    shown = {'record_id': record['id'], 'kind': record['kind'], 'text': record['text'],
             **{k: record[k] for k in ('source', 'applies', 'action', 'evidence') if record[k]},
             'version': record['version'], 'by': record['by']['name'], 'at': _when(record['at'])}
    if record['version'] > 1:
        shown.update(first_by=record['first_by']['name'], first_at=_when(record['first_at']))
    return shown


class WorkMemory:
    def __init__(self, workspace):
        self.store = workspace.store
        self.index = workspace.index

    def _folder(self, project):
        """The project's folder in the data folder (work_files.py), or None for a workspace kept outside one."""
        files = self.store.files
        if files is None or not files.keeps('project'):
            return None
        folder = files.kinds['project'].folder(files, project, None)
        return folder if folder.is_dir() else None

    # Reading -----------------------------------------------------------------------------------

    def _works(self, project, db):
        # A status edited by hand into a word memo does not know comes last; listing it must not fail.
        rank = {status: n for n, status in enumerate(STATUSES)}
        return sorted(self.store.list('work', project, db=db), key=lambda w: (rank.get(w['status'], len(STATUSES)), w['first_at'], w['id']))

    def _work(self, project, work_id, db):
        work = self.store.get('work', work_id, db=db)
        if not work or work['project'] != project:
            raise ValueError('WORK_NOT_FOUND')
        return work

    def _records(self, project, db):
        return sorted(self.store.list('work_record', project, db=db), key=lambda r: (r['first_at'], r['work_id'], r['number']))

    def works(self, projects, status=None):
        out = []
        with self.store.read() as db:
            for project in projects:
                works = self._works(project, db)
                out.append({'project': project, 'name': self.store.get('project', project, db=db)['name'],
                            'works': [_shown_work(w) for w in works if (w['status'] == status if status else w['status'] != 'done')],
                            'done': sum(w['status'] == 'done' for w in works)})
        return {'projects': out}

    def resume(self, project, work_id, before=None, versions_of=None):
        with self.store.read() as db:
            work = self._work(project, work_id, db)
            if versions_of:
                return self._versions(work, versions_of, db)
            records = self._records(project, db)
        told = sorted((r for r in records if r['work_id'] == work_id and r['kind'] != 'convention'), key=lambda r: r['number'])
        if before is not None:
            first = next((n for n, r in enumerate(told) if r['id'] == before), None)
            if first is None:
                raise ValueError('RECORD_NOT_FOUND')
            told = told[:first]
        page, size = [], 0
        for record in reversed(told):
            size += len(record['text']) + len(record['source'])
            if page and size > PAGE_CHARS:
                break
            page.insert(0, record)
        out = {'work': _shown_work(work), 'records': self._shown(project, page), 'earlier_records': len(told) - len(page)}
        if before is None:
            conventions = [r for r in records if r['kind'] == 'convention']
            shown = [r for r in conventions if r['applies'] != 'action']
            out['conventions'] = [dict(one, work_id=r['work_id']) for one, r in zip(self._shown(project, shown), shown)]
            if len(out['conventions']) < len(conventions):
                out['before_you_act'] = BEFORE_YOU_ACT
            folder = self._folder(project)
            if folder is not None:
                written = user_conventions(folder)
                notes, sha256 = inbox_notes(folder)
                if written:
                    out['conventions_file'] = written
                if notes:
                    out['inbox'] = {'notes': notes, 'sha256': sha256}
        return out

    def _versions(self, work, identity, db):
        row = work if identity == work['id'] else self.store.get('work_record', identity, db=db)
        if not row or row.get('work_id', row['id']) != work['id']:
            raise ValueError('RECORD_NOT_FOUND')
        saved = [self.store.get('work_version', f'{identity}-v{n}', db=db) for n in range(1, row['version'] + 1)]
        return {'work': _shown_work(work), 'versions_of': identity,
                'versions': [dict({k: v for k, v in one['content'].items() if v}, version=one['number'], by=one['by']['name'], at=_when(one['at']))
                             for one in saved]}

    def search(self, project, query, limit=8, before_action=False):
        from memorive.research.ranking.word_search import WordIndex, best_piece, words
        with self.store.read() as db:
            works = self._works(project, db)
            records = self._records(project, db)
        if before_action:
            entries = [(r, '', r['action'] + '\n' + r['text']) for r in records if r['applies'] == 'action']
        else:
            entries = ([(w, w['name'], w['next_step']) for w in works]
                       + [(r, '', '\n'.join((r['text'], r['action'], r['source']))) for r in records])
        wanted = set(words(query))
        index = WordIndex([(title, text) for _, title, text in entries])
        scores, _ = best_piece(index, index.scores(wanted))
        ranked = sorted(zip(entries, scores), key=lambda found: -found[1])  # equal ones stay in the order they were first written
        if not before_action:
            # One word that a long question happens to share with a record says nothing.
            ranked = [((row, title, text), score) for (row, title, text), score in ranked
                      if score > 0 and len(wanted & set(words(title + '\n' + text))) * 10 >= len(wanted)][:limit]
        names = {w['id']: w['name'] for w in works}
        found = [row for (row, _, _), _ in ranked]
        records = iter(self._shown(project, [row for row in found if 'work_id' in row]))
        return {'results': [dict(next(records), work_id=row['work_id'], work=names[row['work_id']]) if 'work_id' in row else _shown_work(row)
                            for row in found]}

    # Writing -----------------------------------------------------------------------------------

    def update(self, project, by, work_id=None, version=None, name=None, status=None, next_step=None, records=(), inbox_filed=None):
        """by: {'client_id', 'name'}. All of one call is written or nothing. inbox_filed: the sha256 of inbox.md
        whose notes this call files as records; it is then emptied if unchanged. The notes are kept with
        their records (work_inbox), so nothing is lost, and the same sha256 again (after a failed emptying or
        crash) returns those records instead of writing twice.
        """
        if inbox_filed is not None and not records:
            raise ValueError('INBOX_FILED_NEEDS_RECORDS')
        at = now()
        with self.store.tx() as db:
            filed = self.store.get('work_inbox', inbox_filed, db=db) if inbox_filed is not None else None
            if filed is not None and filed['project'] == project:
                work = self._work(project, filed['work_id'], db)
                out = {'work': _shown_work(work), 'records': filed['records'], 'inbox_filed_before': True}
                may_empty = True
            else:
                filed = None
                change = {k: v for k, v in (('name', name), ('status', status), ('next_step', next_step)) if v is not None}
                if work_id is None:
                    if name is None:
                        raise ValueError('WORK_NAME_REQUIRED')
                    work_id, work, content = uid('work_')[:17], None, {'status': 'active', 'next_step': '', **change}
                else:
                    work = self._work(project, work_id, db)
                    if change and version != work['version']:
                        raise ValueError('WORK_VERSION_CONFLICT')
                    content = {**{k: work[k] for k in ('name', 'status', 'next_step')}, **change}
                work, changed = self._save('work', work_id, project, work, content, by, at, db)
                mine = {r['id']: r for r in self._records(project, db) if r['work_id'] == work_id}
                written = []
                for given in records:
                    record, new = self._write_record(project, work_id, given, mine, by, at, db)
                    mine[record['id']] = record
                    written.append(record)
                    changed = changed or new
                if changed:
                    work = self.store.put('work', work_id, project, dict(work, last_by=by, last_at=at), db=db)
                if inbox_filed is not None:
                    may_empty = self._keep_inbox(project, inbox_filed, work_id, written, by, at, db)
        if filed is None:
            if self.store.files is not None and self.store.files.keeps('work'):
                state_after_commit(self.store.files, project, self.evidence_state)
            out = {'work': _shown_work(work), 'records': [{'record_id': r['id'], 'version': r['version']} for r in written]}
        if inbox_filed is not None:
            folder = self._folder(project) if may_empty else None
            out['inbox_emptied'] = folder is not None and empty_inbox(folder, inbox_filed)
        return out

    def _keep_inbox(self, project, sha256, work_id, written, by, at, db):
        """Keeps the filed inbox.md notes with their records before it is emptied, only while it still has that
        sha256.
        """
        folder = self._folder(project)
        if folder is None:
            return False
        notes, actual = inbox_notes(folder)
        if not actual or actual != sha256:
            return False
        self.store.put('work_inbox', sha256, project, {
            'schema_version': FORMATS['work_inbox'], 'project': project, 'work_id': work_id, 'notes': notes,
            'records': [{'record_id': r['id'], 'version': r['version']} for r in written], 'by': by, 'at': at}, db=db)
        return True

    def report(self, projects):
        """Numbers of these projects' working memory for a report attached to a public issue (H3): no text, name
        or id. Hand-edited unknown kinds or statuses count as other, so no file text can get out.
        """
        import json
        works, kinds, resting, changed, gone, sizes = {s: 0 for s in STATUSES}, {}, 0, 0, 0, []
        for project in projects:
            with self.store.read() as db:
                found, records = self._works(project, db), self._records(project, db)
            for work in found:
                status = work['status'] if work['status'] in STATUSES else 'other'
                works[status] = works.get(status, 0) + 1
            for record in records:
                kind = record['kind'] if record['kind'] in KINDS else 'other'
                kinds[kind] = kinds.get(kind, 0) + 1
            for shown in self._shown(project, [r for r in records if r['evidence']]):
                resting += 1
                changed += bool(shown.get('evidence_changed'))
                gone += bool(shown.get('evidence_gone'))
            sizes += [len(json.dumps(self.resume(project, w['id']), ensure_ascii=False)) for w in found if w['status'] != 'done']
        sizes.sort()
        return {'projects': len(projects), 'works': works, 'records': dict(sorted(kinds.items())),
                'records_resting_on_excerpts': resting, 'resting_on_changed_excerpts': changed, 'resting_on_excerpts_gone': gone,
                'resume_characters': {'works': len(sizes), 'smallest': sizes[0] if sizes else 0,
                                      'median': sizes[len(sizes) // 2] if sizes else 0, 'largest': sizes[-1] if sizes else 0}}

    def _write_record(self, project, work_id, given, mine, by, at, db):
        if 'record_id' in given:
            old = mine.get(given['record_id'])
            if old is None:
                raise ValueError('RECORD_NOT_FOUND')
            if given.get('version') != old['version']:
                raise ValueError('RECORD_VERSION_CONFLICT')
            identity, fixed = old['id'], {}
        else:
            if 'kind' not in given or 'text' not in given:
                raise ValueError('RECORD_KIND_AND_TEXT_REQUIRED')
            number = max((r['number'] for r in mine.values()), default=0) + 1
            old, identity, fixed = None, f'{work_id}-r{number}', {'work_id': work_id, 'number': number}
        content = {k: given.get(k, old[k] if old else '') for k in ('kind', 'text', 'source', 'applies', 'action')}
        content['evidence'] = ([self._evidence(project, i, db) for i in given['evidence_ids']] if 'evidence_ids' in given
                               else old['evidence'] if old else [])
        if content['kind'] != 'convention':
            content['applies'] = ''
        elif not content['applies'] or (content['applies'] == 'action' and not content['action']):
            raise ValueError('CONVENTION_APPLIES_REQUIRED')
        if content['applies'] != 'action':
            content['action'] = ''
        return self._save('work_record', identity, project, old, content, by, at, db, **fixed)

    def _shown(self, project, records):
        """Records as an agent is shown them, each excerpt they rest on read again: one that is not the excerpt the
        record was written from says so (state changed or gone), and the record counts them. Of an excerpt of the
        reader's own Zotero notes the agent may not see, it is not told the title (a note's is its first line)."""
        shown = [_shown_record(r) for r in records]
        if not any(one.get('evidence') for one in shown):
            return shown

        def read_again(e, db):
            refused = excerpt_refusal(self.store, project, e, db)
            known = None if refused else self._knowledge(e, db)
            e = dict(e, knowledge=known) if known else e
            if not (state := self.evidence_state(project, e, db)):
                return e
            return dict({k: v for k, v in e.items() if k != 'title'} if refused else e, state=state)
        with self.store.read() as db:
            for one in shown:
                marked = [read_again(e, db) for e in one.get('evidence', [])]
                if any('state' in e or 'knowledge' in e for e in marked):
                    one['evidence'] = marked
                    for state, key in ((EVIDENCE_CHANGED, 'evidence_changed'), (EVIDENCE_GONE, 'evidence_gone')):
                        if any(e.get('state') == state for e in marked):
                            one[key] = sum(e.get('state') == state for e in marked)
        return shown

    def _knowledge(self, evidence, db):
        """Of an excerpt of a knowledge entry: the version it is of and that version's state now. A record keeps only the
        excerpt; why the version says what it says is read in memo.judgment_history (judgment_history.py)."""
        row = db.execute('SELECT artifact_id FROM chunks WHERE id=?', (evidence['id'],)).fetchone()
        artifact = row and self.store.get('artifact', row['artifact_id'], db=db)
        version = artifact and artifact.get('feedback_id') and self.store.get('feedback', artifact['feedback_id'], db=db)
        if not version:
            return None
        return {'version_id': version['id'], 'state': version['state'],
                **({'superseded_by': version['superseded_by']} if version.get('superseded_by') else {})}

    def evidence_state(self, project, evidence, db=None):
        """'' while an excerpt a record rests on is the one it was written from, else changed or gone."""
        try:
            self.index.read(evidence['id'], project, expected_hash=evidence.get('content_hash'), db=db)
        except ValueError as error:
            return EVIDENCE_GONE if str(error) in ('EVIDENCE_NOT_FOUND', 'EVIDENCE_INACTIVE', 'PRIVATE_NOTES_REVOKED') else EVIDENCE_CHANGED
        except OSError:  # a file under it cannot be read now
            return EVIDENCE_GONE
        return ''

    def _evidence(self, project, evidence_id, db):
        """What finds an excerpt again: memo.read_evidence takes the id, and content_hash as expected_hash."""
        row = self.index.read(evidence_id, project, db=db)
        return {k: row[k] for k in ('id', 'title', 'page', 'line_start', 'line_end', 'content_hash')}

    def _save(self, kind, identity, project, old, content, by, at, db, **fixed):
        """(row, whether it changed): content as the next version of a work or a record."""
        if old and content == {k: old[k] for k in content}:
            return old, False
        number = old['version'] + 1 if old else 1
        row = old or {'schema_version': FORMATS[kind], 'project': project, 'first_by': by, 'first_at': at, **fixed}
        row = self.store.put(kind, identity, project, {**row, **content, 'version': number, 'by': by, 'at': at}, db=db)
        self.store.put('work_version', f'{identity}-v{number}', project, {
            'schema_version': FORMATS['work_version'], 'project': project, 'of': identity, 'number': number, 'content': content,
            'by': by, 'at': at}, expected=0, db=db)
        return row, True

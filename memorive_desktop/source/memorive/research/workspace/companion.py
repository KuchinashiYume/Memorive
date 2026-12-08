"""The connector.* methods of the companion in a connected app (Obsidian, Zotero). One connector.view
answers a whole panel without the long parts; a part the companion already has is answered by its
stamp. Whatever a call names must belong to its connection; temporary conversations and their
material are never given out. connector.cite tells which sentences of one version of an answer a
reader's selection is in and which sources they cite; a draft (connector.draft) taken from an answer
names that version and those sentences, and cites only its sources. connector.check_sentence checks those sentences
against the paper's text with the excerpts they cite (paper_reading.check_sentence). serve() answers calls line by line (starting the program is most of a
call's time) and ends soon after the last one and with the app, since moving the data folder and
updates need every process to end.
"""
import json
import queue
import re
import sqlite3
import threading

from memorive.research.workspace import answer_evidence, answer_versions
from memorive.research.workspace.answer_evidence import CITATION_MARK
from memorive.research.workspace.connected_notes import inert
from memorive.research.workspace.store import digest

METHODS = frozenset({
    'connector.connections', 'connector.view', 'connector.state', 'connector.preview', 'connector.commit', 'connector.retry',
    'connector.refresh', 'connector.search', 'connector.read', 'connector.outputs', 'connector.writeback_prepare',
    'connector.writeback_ack', 'connector.queue', 'connector.chat', 'connector.handoff', 'connector.draft',
    'connector.source_changed', 'connector.action_retry', 'connector.open', 'connector.answer', 'connector.update', 'connector.moved', 'connector.remove',
    'connector.annotations', 'connector.memory_folder', 'connector.cite', 'connector.check_sentence'})
THREADS, MESSAGES, JOBS, ACTIONS = 40, 30, 12, 20  # how many a panel is given
TEXT, QUOTE = 24000, 700  # characters of a message, of an excerpt it cites
IDLE_SECONDS, MOST = 20, 8 * 1024 * 1024  # serve() ends when no call came for so long; characters of one call
PARTS = ('documents', 'tasks', 'threads', 'thread')


def call(connections, method, params):
    if method not in METHODS:
        raise ValueError('CONNECTOR_METHOD_NOT_ALLOWED')
    p, store, ws = dict(params), connections.store, connections.ws
    if method == 'connector.connections':
        return {'connections': of_project(connections, p.get('project'))}
    connection = connections.connection(p.pop('connection_id'))
    if method in {'connector.view', 'connector.state', 'connector.chat', 'connector.annotations', 'connector.cite',
                  'connector.check_sentence'}:
        return {'connector.view': view, 'connector.state': state, 'connector.chat': chat, 'connector.annotations': annotations,
                'connector.cite': cite, 'connector.check_sentence': check_sentence}[method](connections, connection, **p)
    if method == 'connector.preview':
        return connections.preview(connection['id'], **p)
    if method == 'connector.commit':
        preview = store.get('connector_preview', p.get('preview_id', ''))
        if not preview or preview['connection_id'] != connection['id']:
            raise ValueError('PREVIEW_SCOPE_MISMATCH')
        return connections.commit(**p)
    if method in {'connector.retry', 'connector.action_retry'}:
        kind, key = ('connector_job', 'job_id') if method == 'connector.retry' else ('connector_action', 'action_id')
        row = store.get(kind, p.get(key, ''))
        if not row or row['connection_id'] != connection['id']:
            raise ValueError('JOB_SCOPE_MISMATCH')
        return connections.retry(**p) if method == 'connector.retry' else connections.action_retry(**p)
    # A draft that answers a hand-off is of what the user handed over.
    if method in {'connector.read', 'connector.open'} or method == 'connector.draft' and not p.get('handoff_id'):
        ws.developer.keep_temporary_material(p)
    if method == 'connector.read':
        return ws.index.read(project=connection['project'], **p)
    if method == 'connector.handoff':
        connections.shared_thread(connection, p['thread_id'])
        value = ws.handoff(**p)
        return dict(value, export=ws.export_handoff(value['id']))
    if method == 'connector.draft':
        if 'answer' in p:
            p['answer'] = answer_of(connections, connection, p['answer'], p.get('evidence_ids'))
        return ws.submit_draft(project=connection['project'], **p, proposer={'as': 'agent', 'name': connection['name']})
    own = {'connector.refresh': connections.refresh, 'connector.source_changed': connections.source_changed,
           'connector.outputs': connections.outputs, 'connector.writeback_prepare': connections.writeback_prepare,
           'connector.writeback_ack': connections.writeback_ack, 'connector.queue': connections.queue,
           'connector.search': connections.search, 'connector.open': connections.open, 'connector.answer': connections.answer,
           'connector.update': connections.update, 'connector.moved': connections.moved, 'connector.remove': connections.remove,
           'connector.memory_folder': connections.memory_folder}
    return own[method](connection['id'], **p)


def serve(connections, source, sink, error_code, idle=IDLE_SECONDS):
    """Answer {"id", "method", "params"} lines with {"id", "result"} or {"id", "error"} lines."""
    lines = queue.Queue()

    def read():
        while True:
            line = source.readline(MOST + 1)
            lines.put(line)
            if not line or len(line) > MOST:
                return

    threading.Thread(target=read, name='memo-companion-calls', daemon=True).start()
    while True:
        try:
            line = lines.get(timeout=idle)
        except queue.Empty:
            return
        if not line or len(line) > MOST:
            return
        asked = None
        try:
            asked = json.loads(line)
            answer = {'result': call(connections, asked['method'], asked.get('params') or {})}
        except (ValueError, KeyError, TypeError, OSError, RuntimeError, sqlite3.Error) as exc:  # of this call; the next is answered
            answer = {'error': error_code(exc)}
        sink.write(json.dumps({'id': asked.get('id') if isinstance(asked, dict) else None, **answer}, ensure_ascii=False) + '\n')
        sink.flush()


def of_project(connections, project=None):
    """The connections, with the names of their projects, so that nobody has to know an id."""
    names = {p['id']: p['name'] for p in connections.store.list('project')}
    return [dict(c, project_name=names.get(c['project'], c['project'])) for c in connections.store.list('connection', project)]


def view(connections, connection, parts=PARTS, thread_id=None, have=None):
    """What a panel shows, in one answer. have: {part: the stamp of what the companion has}."""
    made = {'connection': of_connection(connections, connection), 'desktop_online': connections.desktop_online()}
    for part in parts:
        if part == 'thread' and not thread_id:
            continue
        items = {'documents': documents, 'tasks': tasks, 'threads': threads, 'thread': lambda cs, c: thread(cs, c, thread_id)}[part](
            connections, connection)
        stamp = digest(items)[:16]
        made[part] = {'stamp': stamp} if (have or {}).get(part) == stamp else {'stamp': stamp, 'items': items}
    return made


def of_connection(connections, connection):
    project = connections.store.get('project', connection['project']) or {}
    return {**{k: connection.get(k) for k in ('id', 'name', 'provider', 'root', 'project', 'writeback', 'enabled')},
            'project_name': project.get('name')}


def documents(connections, connection):
    """The documents of a connection, without their abstracts, annotations and results."""
    return [{'id': d['id'], 'title': d['title'], 'state': d['state'], 'path': d.get('path'), 'source_key': d.get('source_key'),
             **{k: d[k] for k in ('item_key', 'attachment_key', 'library_id', 'needs_ocr') if d.get(k)},
             'processing': {k: v for k, v in (d.get('processing') or {}).items() if k in {'state', 'control_state', 'job_id', 'error'}} or None}
            for d in connections.store.list('connector_document', connection['project'])
            if d['connection_id'] == connection['id'] and d['state'] != 'removed']


def annotations(connections, connection):
    """{document id: the keys of the annotations it was read with}, by which the companion sees that one was deleted."""
    return {d['id']: [a['id'] for a in d['annotations']] for d in connections.store.list('connector_document', connection['project'])
            if d['connection_id'] == connection['id'] and d['state'] != 'removed' and d['annotations']}


def tasks(connections, connection):
    mine = lambda kind: [r for r in connections.store.list(kind, connection['project']) if r['connection_id'] == connection['id']]
    jobs = [{'id': j['id'], 'status': j['status'], 'elapsed_ms': j.get('elapsed_ms'), 'total': len(j['steps']),
             'done': sum(s['status'] == 'COMPLETE' for s in j['steps']),
             'errors': [{'source_id': s['source_id'], 'error': s['error']} for s in j['steps'] if s.get('error')][:20]}
            for j in mine('connector_job')[:JOBS]]
    actions = []
    for a in mine('connector_action')[:ACTIONS]:
        result = a.get('result') or {}
        job = connections.store.get('job', result['job_id']) if a['kind'] in {'ask', 'agent'} and result.get('job_id') else None
        actions.append({'id': a['id'], 'kind': a['kind'], 'status': a['status'], 'error': a.get('error'), 'source_id': a.get('source_id'),
                        'question': a.get('question', '')[:120], 'thread_id': result.get('thread_id') or a.get('thread_id'),
                        'answer': job and job['status'], 'answer_error': job and job.get('error')})
    return {'jobs': jobs, 'actions': actions}


def threads(connections, connection):
    rows = connections.ws.conversations.page(project=connection['project'], limit=THREADS)['threads']
    return [{k: t.get(k) for k in ('id', 'title', 'updated_at', 'question_count')} for t in rows if not t.get('temporary')]


def thread(connections, connection, thread_id):
    row = answer_versions.project(connections.shared_thread(connection, thread_id))
    messages = []
    for m in row['messages'][-MESSAGES:]:
        said = {'id': m['id'], 'role': m['role'], 'text': m['text'][:TEXT], 'created_at': m.get('created_at')}
        if m['role'] == 'assistant':
            said.update(text=inert(said['text']), citations=[citation(c) for c in m.get('citations') or []], elapsed_ms=m.get('elapsed_ms'),
                        engine=m.get('engine'), usage=bool(m.get('usage')), model_tries=m.get('model_tries'),
                        answer_version=m.get('answer_version', 1))
        messages.append(said)
    return {'id': row['id'], 'title': row['title'], 'project': row['project'], 'revision': row['revision'], 'messages': messages,
            'busy': bool(connections.store.active_jobs(thread_id, row['project']))}


def _version(connections, connection, thread_id, message_id, answer_version):
    """(One answer of a conversation the connection may use as it was at answer_version, whether that is its version now)."""
    row = connections.shared_thread(connection, thread_id)
    message = next((m for m in row['messages'] if m['id'] == message_id and m['role'] == 'assistant'), None)
    if message is None:
        raise ValueError('ANSWER_NOT_FOUND')
    if type(answer_version) is not int or answer_version < 1:
        raise ValueError('ANSWER_VERSION_NOT_FOUND')
    return connections.ws.saves.at(row, message, answer_version), message.get('answer_version', 1) == answer_version


def _seen(text):
    """The characters of an answer a reader sees in the panel, which shows it as markdown, each with its place in text:
    without citation marks, list markers, link targets, markdown's marks and spaces. A selection is read the same way."""
    hidden = set()
    for found in _HIDDEN.finditer(text):
        hidden.update(range(found.start(), found.end()))
    kept = [i for i, c in enumerate(text) if i not in hidden and not c.isspace() and c not in _MARKS]
    return ''.join(text[i] for i in kept), kept


_HIDDEN = re.compile(CITATION_MARK + r'|(?<![\w-])ev_[\w-]+|(?<=\])\([^)\s]*\)|^[ \t]*(?:[-+]|\d+[.)])(?=[ \t])', re.M)
_MARKS = frozenset('*_`~#>|\\[]')


def cite(connections, connection, thread_id, message_id, answer_version, text):
    """Where the words a reader chose in one version of an answer are, and what to hand over with them (connector.cite;
    the panel's draft, shared/panel.js). places: how often they are in it; sentences: the sentences they are in, when
    once (answer_evidence.claims_for); sources: all that version's citations; chosen: the ids those sentences cite, none
    when the words are not there once or the sentences cite nothing (an answer from before sentences had sources)."""
    if not _chosen(text):
        raise ValueError('CITE_TEXT_INVALID')
    answer, current = _version(connections, connection, thread_id, message_id, answer_version)
    places, sentences = _found(answer, text)
    cited = {e['id'] for c in sentences for e in c['evidence']}
    sources = answer.get('citations') or []
    return {'answer_version': answer_version, 'current': current, 'places': places, 'sentences': [inert(c['text']) for c in sentences],
            'sources': [citation(c) for c in sources], 'chosen': [c['id'] for c in sources if c['id'] in cited]}


def check_sentence(connections, connection, thread_id, message_id, answer_version, text):
    """The sentences of one version of an answer that the words a reader chose are in, checked against the paper's text
    with the excerpts those sentences cite (connector.check_sentence; paper_reading.check_sentence says what it gives).
    Words that are not in it once are checked themselves; with them, and with sentences that cite nothing (an answer from
    before sentences had sources), all that version's citations are read (cited_by: answer)."""
    if not _chosen(text):
        raise ValueError('CITE_TEXT_INVALID')
    answer, current = _version(connections, connection, thread_id, message_id, answer_version)
    places, sentences = _found(answer, text)
    cited = [e['id'] for c in sentences for e in c['evidence']]
    checked = connections.ws.paper_reading.check_sentence(
        connection['project'], ' '.join(c['text'] for c in sentences) if sentences else text,
        cited or [c['id'] for c in answer.get('citations') or []])
    return dict({k: v for k, v in checked.items() if k != 'open'}, answer_version=answer_version, current=current,
                places=places, cited_by='sentences' if cited else 'answer')


def _chosen(text):
    return isinstance(text, str) and bool(text.strip()) and len(text) <= TEXT


def _found(answer, text):
    """(How often the words a reader chose are in an answer, as the panel shows both; the sentences they are in when once)."""
    said, at = _seen(answer['text'])
    chosen, _ = _seen(text)
    places, start = [], said.find(chosen) if chosen else -1
    while start >= 0:
        places.append(start)
        start = said.find(chosen, start + 1)
    if len(places) != 1:
        return len(places), []
    first, last = at[places[0]], at[places[0] + len(chosen) - 1]
    try:
        return 1, [c for c in answer_evidence.claims_for(answer) if c['start'] <= last and c['end'] > first]
    except ValueError:  # an answer whose sentences cannot be told apart
        return 1, []


def answer_of(connections, connection, answer, evidence_ids):
    """The answer a draft is taken from ({thread_id, message_id, answer_version}, and text: the words the reader chose), as
    the draft keeps it: of a conversation the connection may use, that version there, and the draft citing only that
    version's sources. sentences: the sentences of that version the words are in, as connector.cite finds them; cited: the
    excerpts those cite, so that a client that may not see one of them is not given the sentences (connections.outputs)."""
    named = set(answer) if isinstance(answer, dict) else set()
    if not {'thread_id', 'message_id', 'answer_version'} <= named <= {'thread_id', 'message_id', 'answer_version', 'text'} or any(
            not isinstance(answer[k], str) for k in ('thread_id', 'message_id')) or 'text' in named and not _chosen(answer['text']):
        raise ValueError('DRAFT_ANSWER_INVALID')
    version, _ = _version(connections, connection, answer['thread_id'], answer['message_id'], answer['answer_version'])
    if not isinstance(evidence_ids, list) or not set(evidence_ids) <= {c['id'] for c in version.get('citations') or []}:
        raise ValueError('DRAFT_EVIDENCE_NOT_IN_ANSWER')
    sentences = _found(version, answer['text'])[1] if 'text' in answer else []
    cited = {e['id']: {k: e.get(k) for k in ('id', 'content_hash', 'page', 'line_start', 'line_end')} for c in sentences for e in c['evidence']}
    return {'thread_id': answer['thread_id'], 'answer_id': answer['message_id'], 'answer_version': answer['answer_version'],
            'sentences': [c['text'] for c in sentences], **({'cited': list(cited.values())} if cited else {})}


def citation(ref):
    return {'id': ref['id'], 'title': ref['title'], 'content_hash': ref['content_hash'], 'text': ref['text'][:QUOTE], **place(ref)}


def place(ref):
    """The page or the lines of an excerpt. The lines of a text Memorive made itself (a bibliography, annotations, a Zotero note)
    say nothing."""
    made = ref.get('material') in {'bibliography', 'annotation'} or (ref.get('source_binding') or {}).get('note_key')
    return {'page': ref.get('page'), **({} if made else {k: ref.get(k) for k in ('line_start', 'line_end')})}


def state(connections, connection):
    """COMPATIBILITY (兼容): version 1 of the companions asks for this and for chat, one after the other."""
    kept = connections.state(connection['project'], connection['id'])
    return dict(kept, documents=documents(connections, connection), writebacks=[])


def chat(connections, connection, thread_id=None):
    if thread_id:
        return thread(connections, connection, thread_id)
    return {'threads': threads(connections, connection)}

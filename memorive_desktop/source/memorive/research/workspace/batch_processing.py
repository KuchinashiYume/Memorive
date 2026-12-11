"""Papers chosen from a connection, each processed only when it needs to be (the window's
memo.connection_batch_preview and memo.connection_batch_commit, connections.py).

The preview reads; it runs and sends nothing. Each paper is one of:
  reuse    its card was made already, here or for the same file through the inbox: nothing runs. An analysis of it
           is asked of that card and its chunks (connections.queue kind analysis_for_card; card gives the references
           when this connection had it processed)
  running  its task, or the request for it, is under way
  missing  what keeps it from running: codes listed below, each with the step it concerns where there is one
  ready    it can run now
For the batch: the steps a task started now runs (the plan the settings give, the base card unless the analysis step
is on) and where each step's model is: this computer, an API service and its host, a command-line agent, another
company's model chosen when the step runs, or not set. For each paper that may run: the steps that send its text off
this computer (a scan's also the model that reads its pages).

The commit is the person's. Of the ready papers it queues those chosen as actions of the connection
(connections.queue kind process); the desktop's pump hands each to the inbox like a paper sent alone
(desktop_connections.submit), and the inbox freezes the settings' plan with its task. Steps or models changed since
the preview are refused (BATCH_PLAN_CHANGED): the person agreed to other models. A paper that is no longer
ready is left out and said so. The same commit given again queues nothing new: its requests are keyed by the batch and
the paper.

Records: connector_batch, one per preview. Batches kept before 3.00 also carry a cost estimate and, in their plan,
each API step's price and output limit: they are committed by their stored hash, and _agreed leaves those fields out. connections.processing_plan and connections.has_card are bound by
desktop_connections.py; outside the window there is no plan and a preview is refused.
"""
from urllib.parse import urlsplit

from memorive.platform.windows_paths import windows_io_path
from memorive.research.workspace.store import digest, now, uid

KIND = 'connector_batch'
MOST = 200  # papers in one batch, as in a question about some papers (connections._materials)
WHERE = {'LOCAL': 'this_computer', 'API': 'api', 'CLI': 'cli'}
AUTO = 'AUTO_HETEROGENEOUS'  # a check by another company's model than the card's, chosen when it runs (settings/contracts.py)
# Why a paper cannot run, a code the page says in its language:
#   DOCUMENT_SOURCE_CHANGED  the app changed it since it was brought in: bring it in again
#   ATTACHMENT_REQUIRED      a bibliography without its file
#   ORIGINAL_OFFLINE         its file cannot be read now (a drive or folder that is not reachable)
#   ORIGINAL_CHANGED         its file is no longer the one brought in: bring it in again
#   TASK_FAILED              its task or its import failed: it is retried from the task page or the inbox
#   TASK_CANCELLED           its task was cancelled: it starts again from the task page
#   OCR_MODEL_REQUIRED       pages without text and no model to read them (step 01)
#   MODEL_NOT_READY          a step of the plan has no usable model or no stored key (step: which)
INGEST = '01_DOCUMENT_INGEST'


def plan_of(snapshot):
    """What a task started now runs, from the job shape the inbox's dispatch freezes (build_core_execution_snapshot):
    the plan's kind; its steps in order, each with where its model is (None: not set); the model the first step reads
    pages without text with (None: there is none); the steps without a usable model."""
    from memorive.desktop.current_task.workflow_mapping import Core_NODES
    nodes = snapshot['workflow_config']['nodes']
    steps = [dict(step=row['node_id'], **_model(nodes[row['node_id']]))
             for row in snapshot['workflow_definition']['nodes'] if nodes[row['node_id']].get('enabled') is not False]
    ocr = nodes[INGEST].get('fallback_profile')
    runtime = {settings_id: runtime_id for settings_id, runtime_id, *_ in Core_NODES}
    blocked = [runtime[settings_id] for settings_id in snapshot['readiness_blockers']]
    steps = [{'step': s['step'], 'where': None, 'model': None} if s['step'] in blocked else s for s in steps]
    return {'kind': snapshot['workflow_definition']['processing_plan']['kind'], 'steps': steps,
            'ocr': dict(step=INGEST, **_model(ocr)) if ocr else None, 'blocked': blocked}


def _model(node):
    """Where a step's model is: this computer (a local model, or Memorive's own processing), an API service (its name,
    its host when one is set), a command-line agent (its name), or another company's model chosen when it runs (auto)."""
    if node.get('profile_ref') == AUTO:
        return {'where': 'auto', 'model': node.get('model')}
    kind = node.get('profile_kind')
    execution = node.get('execution_profile') or {}
    service = execution.get('service') or {}
    seen = {'where': WHERE.get(kind, 'this_computer'), 'model': node.get('model')}
    if kind in ('API', 'CLI'):
        seen['service'] = node.get('provider') or service.get('provider') or service.get('display_name')
    host = urlsplit(str(service.get('api_base_url') or '')).hostname if kind == 'API' else None
    if host:
        seen['host'] = host
    return seen


def preview(ws, connection_id, source_ids):
    """What processing these papers of the connection would do, kept as a batch for the commit."""
    connections = ws.connections
    connection = connections.connection(connection_id)
    if (not isinstance(source_ids, list) or not 1 <= len(source_ids) <= MOST or len(set(map(str, source_ids))) != len(source_ids)):
        raise ValueError('SOURCE_IDS_INVALID')
    documents = [connections.document(connection, s) for s in source_ids]
    at = now()
    plan = _plan(connections)
    asked = _asked(_process_actions(ws, connection))
    papers = [_paper(ws, d, plan, asked) for d in documents]
    counts = {status: sum(p['status'] == status for p in papers) for status in ('reuse', 'running', 'missing', 'ready')}
    batch = {'connection_id': connection['id'], 'project': connection['project'], 'created_at': at, 'plan': plan,
             'papers': papers, 'counts': counts, 'committed': None}
    batch['batch_hash'] = digest({'plan': _agreed(plan), 'papers': papers})
    return ws.store.put(KIND, uid('batch_'), connection['project'], batch)


def commit(ws, batch_id, batch_hash, source_ids=None):
    """Queue the chosen ready papers of a batch (all of them when none are named); the same commit again gives what it
    gave before."""
    batch = ws.store.get(KIND, batch_id)
    if not batch or batch_hash != batch['batch_hash']:
        raise ValueError('BATCH_CONFLICT')
    ready = [p['source_id'] for p in batch['papers'] if p['status'] == 'ready']
    chosen = ready if source_ids is None else source_ids
    if not isinstance(chosen, list) or not chosen or len(set(map(str, chosen))) != len(chosen) or set(chosen) - set(ready):
        raise ValueError('BATCH_SELECTION_INVALID')
    if batch['committed']:
        return _receipt(batch['committed'], chosen)
    connections = ws.connections
    connection = connections.connection(batch['connection_id'])
    plan = _plan(connections)
    if _agreed(plan) != _agreed(batch['plan']):
        raise ValueError('BATCH_PLAN_CHANGED')
    actions = _process_actions(ws, connection)
    asked = _asked(actions)
    requests = {s: 'batch_' + digest([batch_id, s])[:32] for s in ready}
    # Older commits wrote each action before the receipt. A retry owns those requests even if they have run already.
    queued = {}
    for source_id, request_id in requests.items():
        action_id = connections.action_id(connection['id'], request_id)
        if action_id in actions:
            queued[source_id] = action_id
    if queued.keys() - set(chosen):
        raise ValueError('BATCH_ALREADY_COMMITTED')
    papers = [_paper(ws, connections.document(connection, s), plan, asked) for s in chosen if s not in queued]
    skipped = [{k: p[k] for k in ('source_id', 'status', 'missing') if k in p} for p in papers if p['status'] != 'ready']
    with ws.store.tx() as db:
        fresh = ws.store.get(KIND, batch_id, db=db)
        if fresh['committed']:
            return _receipt(fresh['committed'], chosen)
        for paper in papers:
            if paper['status'] == 'ready':
                source_id = paper['source_id']
                action = connections.queue(connection['id'], 'process', source_id=source_id,
                                           request_id=requests[source_id], db=db)
                queued[source_id] = action['id']
        entries = [{'source_id': s, 'action_id': queued[s]} for s in chosen if s in queued]
        committed = {'batch_id': batch_id, 'source_ids': chosen, 'queued': entries, 'skipped': skipped, 'at': now()}
        ws.store.put(KIND, batch_id, fresh['project'], dict(fresh, committed=committed), db=db)
    return committed


def _receipt(committed, chosen):
    if set(committed['source_ids']) != set(chosen):
        raise ValueError('BATCH_ALREADY_COMMITTED')
    return committed


def _plan(connections):
    if not connections.processing_plan:
        raise ValueError('MEMO_DESKTOP_PROCESSOR_REQUIRED')
    return plan_of(connections.processing_plan())


def _agreed(plan):
    """What the person agrees to in a plan: its steps, their models and where they are. The price and output limit an
    API step had in a batch kept before 3.00 are not part of it."""
    def bare(step):
        return {k: v for k, v in step.items() if k not in ('price', 'output_tokens')} if step else None
    return {'kind': plan['kind'], 'steps': [bare(s) for s in plan['steps']], 'ocr': bare(plan['ocr']), 'blocked': plan['blocked']}


def _process_actions(ws, connection):
    return {a['id']: a for a in ws.store.list('connector_action', connection['project'])
            if a['connection_id'] == connection['id'] and a['kind'] in ('process', 'process_retry')}


def _asked(actions):
    """The papers whose processing is queued or under way."""
    return {a['source_id'] for a in actions.values() if a['status'] in ('QUEUED', 'RUNNING')}


def _paper(ws, document, plan, asked):
    row = {'source_id': document['id'], 'title': document['title']}
    processing = document.get('processing') or {}
    control = processing.get('control_state')
    if document['state'] != 'active':
        return dict(row, status='missing', missing=[{'code': 'DOCUMENT_SOURCE_CHANGED'}])
    if not document.get('path'):
        return dict(row, status='missing', missing=[{'code': 'ATTACHMENT_REQUIRED'}])
    if control == 'SUCCEEDED':
        return dict(row, status='reuse', **({'card': processing['card_analysis_refs']} if processing.get('card_analysis_refs') else {}))
    if document['id'] in asked or processing.get('item_id') and processing.get('state') != 'ERROR' and control not in ('FAILED', 'CANCELLED'):
        return dict(row, status='running')
    if ws.connections.has_card(document['file_hash']):
        return dict(row, status='reuse')
    if control == 'CANCELLED':
        return dict(row, status='missing', missing=[{'code': 'TASK_CANCELLED'}])
    if processing:  # failed, or its import did
        return dict(row, status='missing', missing=[{'code': 'TASK_FAILED'}])
    missing = []
    try:
        if digest(windows_io_path(document['path']).read_bytes()) != document['file_hash']:
            missing.append({'code': 'ORIGINAL_CHANGED'})
    except OSError:
        missing.append({'code': 'ORIGINAL_OFFLINE'})
    steps = plan['steps'] + ([plan['ocr']] if document.get('needs_ocr') and plan['ocr'] else [])
    if document.get('needs_ocr') and not plan['ocr']:
        missing.append({'code': 'OCR_MODEL_REQUIRED', 'step': INGEST})
    missing += [{'code': 'MODEL_NOT_READY', 'step': step} for step in plan['blocked']]
    # Where its text goes: the steps whose model is not on this computer.
    models = [{k: s[k] for k in ('step', 'where', 'service') if k in s} for s in steps if s['where'] != 'this_computer']
    row.update(status='missing' if missing else 'ready', models=models)
    return dict(row, missing=missing) if missing else row

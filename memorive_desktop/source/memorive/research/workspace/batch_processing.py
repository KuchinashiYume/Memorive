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
this computer (a scan's also the model that reads its pages) and what it may cost. That is at most about, over the
steps whose model is a priced API model, the paper's text read once (a character a token: high on purpose, as
context_pack.py estimates) plus the step's output limit. A part is unknown when a step's price is not known, when its
model is a command-line agent (its own plan bills it) or chosen when it runs, and when the paper's text is not known
yet (a scan). Models on this computer cost nothing here.

The commit is the person's. Of the ready papers it queues those chosen as actions of the connection
(connections.queue kind process); the desktop's pump hands each to the inbox like a paper sent alone
(desktop_connections.submit), and the inbox freezes the settings' plan with its task. Steps or models changed since
the preview are refused (BATCH_PLAN_CHANGED): the person agreed to other models and costs. A paper that is no longer
ready is left out and said so. The same commit given again queues nothing new: its requests are keyed by the batch and
the paper.

Records: connector_batch, one per preview. connections.processing_plan and connections.has_card are bound by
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


def plan_of(snapshot, at):
    """What a task started now runs, from the job shape the inbox's dispatch freezes (build_core_execution_snapshot):
    the plan's kind; its steps in order, each with where its model is (None: not set) and, for an API model, its price
    at `at` (None: not known) and output limit; the model the first step reads pages without text with (None: there is
    none); the steps without a usable model."""
    from memorive.desktop.current_task.workflow_mapping import Core_NODES
    nodes = snapshot['workflow_config']['nodes']
    steps = [dict(step=row['node_id'], **_model(nodes[row['node_id']], at))
             for row in snapshot['workflow_definition']['nodes'] if nodes[row['node_id']].get('enabled') is not False]
    ocr = nodes[INGEST].get('fallback_profile')
    runtime = {settings_id: runtime_id for settings_id, runtime_id, *_ in Core_NODES}
    blocked = [runtime[settings_id] for settings_id in snapshot['readiness_blockers']]
    steps = [{'step': s['step'], 'where': None, 'model': None} if s['step'] in blocked else s for s in steps]
    return {'kind': snapshot['workflow_definition']['processing_plan']['kind'], 'steps': steps,
            'ocr': dict(step=INGEST, **_model(ocr, at)) if ocr else None, 'blocked': blocked}


def _model(node, at):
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
    if kind == 'API':
        from memorive.models.pricing import snapshot as price_of
        host = urlsplit(str(service.get('api_base_url') or '')).hostname
        price = price_of(service, execution.get('model') or {}, at)
        seen.update(**({'host': host} if host else {}), output_tokens=(node.get('capacity') or {}).get('node_requested_output_tokens') or 0,
                    price={k: price[k] for k in ('currency', 'unit_tokens', 'input_cache_hit', 'input_cache_miss', 'output')} if price else None)
    return seen


def preview(ws, connection_id, source_ids):
    """What processing these papers of the connection would do, kept as a batch for the commit."""
    connections = ws.connections
    connection = connections.connection(connection_id)
    if (not isinstance(source_ids, list) or not 1 <= len(source_ids) <= MOST or len(set(map(str, source_ids))) != len(source_ids)):
        raise ValueError('SOURCE_IDS_INVALID')
    documents = [connections.document(connection, s) for s in source_ids]
    at = now()
    plan = _plan(connections, at)
    asked = _asked(ws, connection)
    papers = [_paper(ws, d, plan, asked) for d in documents]
    counts = {status: sum(p['status'] == status for p in papers) for status in ('reuse', 'running', 'missing', 'ready')}
    batch = {'connection_id': connection['id'], 'project': connection['project'], 'created_at': at, 'plan': plan,
             'papers': papers, 'counts': counts, 'cost': _total(p['cost'] for p in papers if p['status'] == 'ready'),
             'committed': None}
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
        if sorted(batch['committed']['source_ids']) != sorted(chosen):
            raise ValueError('BATCH_ALREADY_COMMITTED')
        return batch['committed']
    connections = ws.connections
    connection = connections.connection(batch['connection_id'])
    plan = _plan(connections, now())
    if _agreed(plan) != _agreed(batch['plan']):
        raise ValueError('BATCH_PLAN_CHANGED')
    asked = _asked(ws, connection)
    papers = [_paper(ws, connections.document(connection, source_id), plan, asked) for source_id in chosen]
    skipped = [{k: p[k] for k in ('source_id', 'status', 'missing') if k in p} for p in papers if p['status'] != 'ready']
    queued = [{'source_id': p['source_id'], 'action_id': connections.queue(
        connection['id'], 'process', source_id=p['source_id'], request_id='batch_' + digest([batch_id, p['source_id']])[:32])['id']}
        for p in papers if p['status'] == 'ready']
    committed = {'batch_id': batch_id, 'source_ids': chosen, 'queued': queued, 'skipped': skipped, 'at': now()}
    with ws.store.tx() as db:
        fresh = ws.store.get(KIND, batch_id, db=db)
        if fresh['committed']:  # another commit of the same papers, given meanwhile: its requests are these
            return fresh['committed']
        ws.store.put(KIND, batch_id, fresh['project'], dict(fresh, committed=committed), db=db)
    return committed


def _plan(connections, at):
    if not connections.processing_plan:
        raise ValueError('MEMO_DESKTOP_PROCESSOR_REQUIRED')
    return plan_of(connections.processing_plan(), at)


def _agreed(plan):
    """What the person agrees to in a plan: its steps, their models and where they are. Prices move with the hour of
    the day (pricing.py) and are not part of it."""
    def bare(step):
        return {k: v for k, v in step.items() if k not in ('price', 'output_tokens')} if step else None
    return {'kind': plan['kind'], 'steps': [bare(s) for s in plan['steps']], 'ocr': bare(plan['ocr']), 'blocked': plan['blocked']}


def _asked(ws, connection):
    """The papers of the connection whose processing has been asked and not taken by the desktop yet."""
    return {a['source_id'] for a in ws.store.list('connector_action', connection['project'])
            if a['connection_id'] == connection['id'] and a['kind'] in ('process', 'process_retry')
            and a['status'] in ('QUEUED', 'RUNNING')}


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
    row.update(status='missing' if missing else 'ready', models=models, cost=_cost(steps, _text_length(ws, document)))
    return dict(row, missing=missing) if missing else row


def _text_length(ws, document):
    """The characters of the paper's text as it was brought in; None when it has none yet (a scan)."""
    with ws.store.read() as db:
        for identity in document['artifact_ids']:
            material = ws.store.get('artifact', identity, db=db)
            if material and material['state'] == 'active' and material['content_hash'] == document['file_hash']:
                return db.execute('SELECT COALESCE(SUM(LENGTH(text)),0) FROM chunks WHERE artifact_id=?', (identity,)).fetchone()[0]
    return None


def _cost(steps, characters):
    """What one paper may cost at most, by currency, and the steps whose cost is not known."""
    from memorive.models.pricing import estimate
    amounts, unknown = {}, []
    for step in steps:
        if step['where'] == 'this_computer':
            continue
        if step['where'] != 'api' or step['price'] is None or characters is None:
            unknown.append(step['step'])
            continue
        value = estimate(step['price'], {'prompt_tokens': characters, 'completion_tokens': step['output_tokens']})
        amounts[step['price']['currency']] = amounts.get(step['price']['currency'], 0) + value
    return {'at_most': {currency: round(value, 4) for currency, value in amounts.items()}, 'unknown_steps': unknown}


def _total(costs):
    """The cost of the papers that are to run: amounts added by currency, and how many papers have a part not known."""
    amounts, unknown = {}, 0
    for cost in costs:
        for currency, value in cost['at_most'].items():
            amounts[currency] = round(amounts.get(currency, 0) + value, 4)
        unknown += bool(cost['unknown_steps'])
    return {'at_most': amounts, 'papers_unknown': unknown}

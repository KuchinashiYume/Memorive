"""Processes documents sent through a connection like files dropped into the inbox (only the desktop runs
model jobs): submit imports and starts the job, status follows it and reads the card and analysis
from the library (job_results), retry reruns the failed step. pump() runs on a background thread: it
tidies conversations and moves connection work each second, looks at documents being processed every
few seconds (a first result refreshes the library once) and at finished ones once a minute, and checks the
card drafts Agents handed back (card_drafts.py). Nothing is written while nothing changes; long results are kept
apart from the record (results_of).
"""
import json
import os
import sqlite3
import threading
import time
from pathlib import Path

from memorive.documents.card_distillation import reading
from memorive.documents.inbox.contracts import item_id_for, start_key
from memorive.documents.library.card_versions import card_version_id
from memorive.documents.library.product_controller import paper_row_id
from memorive.research.workspace.library_bridge import add_files
from memorive.research.workspace.library_intake import visible_item
from memorive.research.workspace.store import digest, now

# The products a connected device is shown when its document has been processed.
RESULT_KINDS = {'CORE_CARD', 'CORE_ANALYSIS'}
FOLLOW_SECONDS, FINISHED_SECONDS = 3, 60  # how often a document being processed, and a finished one, is looked at
FINISHED = {'SUCCEEDED', 'FAILED', 'CANCELLED'}


def job_results(library, job_id):
    results = []
    # Only this job's files are built and read; the library checks the bytes against the hash the job recorded.
    # Without the chunks the card's places are those the card wrote itself, as on the desktop.
    files = library.core_job_files(job_id, RESULT_KINDS, optional={'CORE_CHUNKS'})
    rows = []
    for *_, raw in (f for f in files if f[1]['artifact_kind'] == 'CORE_CHUNKS'):
        for line in raw.decode('utf-8-sig').splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    for artifact_id, record, path, raw in (f for f in files if f[1]['artifact_kind'] in RESULT_KINDS):
        text = raw.decode('utf-8-sig')
        if path.suffix.lower() == '.json':
            text = '```json\n' + json.dumps(json.loads(text), ensure_ascii=False, indent=2) + '\n```'
        result = {'id': artifact_id, 'title': record['row']['display_name'], 'kind': record['artifact_kind'],
                  'markdown': text, 'source_path': str(path), 'source_hash': digest(raw)}
        if record['artifact_kind'] == 'CORE_CARD':
            # Where the card's findings are in the paper, so its text names the pages the desktop's card view shows.
            result['places'] = reading.cited_places(raw, rows)
        results.append(result)
    return results


def held_elsewhere(workspace, document):
    """Where a connected app keeps a document's PDF, for the inbox (documents/storage/external.py): memo processes it
    and keeps no copy. From Zotero also the item, attachment and library keys and the DOI; author, year and short
    name are the library's bibliography (library/bibliography.jsonl, written from the same document)."""
    from memorive.documents.storage import external
    connection = workspace.store.get('connection', document['connection_id']) or {}
    provider = connection.get('provider')
    if provider not in external.HELD_BY or not document.get('path') or not document.get('file_hash'):
        return None
    try:
        size = os.stat(document['path']).st_size
    except OSError:
        return None
    record = {'held_by': provider, 'path': str(document['path']), 'sha256': str(document['file_hash']).upper(), 'bytes': size}
    if provider == 'zotero':
        record.update({k: str(document[v]) for k, v in (('item', 'item_key'), ('attachment', 'attachment_key'),
                                                         ('library', 'library_id')) if document.get(v)})
        if document.get('doi'):
            record['bibliographic'] = {'doi': str(document['doi'])}
    return record


def zotero_path(workspace, record):
    """Where Zotero keeps an attachment now (documents/storage/external.py where): renamed or moved in Zotero, it
    keeps its library and attachment keys, and the last sync gave its new path. The caller checks the sha256."""
    if record.get('held_by') != 'zotero' or not record.get('attachment'):
        return None
    with workspace.store.read() as db:
        return _zotero_path_in(db, record)


def zotero_path_in_file(database, record):
    """zotero_path for the service process, which has no workspace: the workspace's database read only. The window
    process writes it; a database that cannot be opened now finds nothing."""
    if record.get('held_by') != 'zotero' or not record.get('attachment') or not Path(database).is_file():
        return None
    db = sqlite3.connect(Path(database).as_uri() + '?mode=ro', uri=True, timeout=5)
    try:
        return _zotero_path_in(db, record)
    finally:
        db.close()


def _zotero_path_in(db, record):
    library_id = str(record.get('library') or '1')
    rows = db.execute("SELECT body FROM objects WHERE kind='connector_document' "
                      "AND json_extract(body,'$.attachment_key')=? ORDER BY updated DESC", (record['attachment'],)).fetchall()
    for (body,) in rows:
        document = json.loads(body)
        if str(document.get('library_id') or '1') == library_id and document.get('path'):
            return document['path']
    return None


def zotero_version_to_process(workspace, record):
    """For a changed original held by Zotero: the attachment's document as the last sync gave it, when its bytes are
    not those memo processed. memo.connection_queue (kind process, with these ids) processes that version as a paper
    of its own; the paper processed before stays. None while Zotero has not been synced to another version."""
    if record.get('held_by') != 'zotero' or not record.get('attachment'):
        return None
    library_id = str(record.get('library') or '1')
    with workspace.store.read() as db:
        rows = db.execute("SELECT body FROM objects WHERE kind='connector_document' "
                          "AND json_extract(body,'$.attachment_key')=? ORDER BY updated DESC", (record['attachment'],)).fetchall()
    for (body,) in rows:
        document = json.loads(body)
        if (str(document.get('library_id') or '1') == library_id and document.get('state') == 'active' and document.get('file_hash')
                and str(document['file_hash']).upper() != str(record.get('sha256') or '').upper()):
            return {'connection_id': document['connection_id'], 'source_id': document['source_id']}
    return None


def bind(workspace, *, library, service, desktop_call, stage_inbox_paths, local_models=None):
    """Connects the workspace's connections to the desktop: a connected app's document is staged, imported
    and dispatched through the inbox methods; job state comes from the service and results from the
    library. A batch's preview (batch_processing.py) reads the settings and local_models (the local model
    registry, or None) and the library's card lists.
    """
    from memorive.documents.library import LibraryProductError
    from memorive.documents.storage import external
    external.locate_with('zotero', lambda record: zotero_path(workspace, record))
    if hasattr(library, 'reprocess_for'):
        library.reprocess_for = lambda record: zotero_version_to_process(workspace, record)

    def clear_stage(staged):
        for path in staged['paths']:
            try:
                os.remove(path)
            except OSError:
                pass
        try:
            os.rmdir(Path(staged['paths'][0]).parent)  # stage_<id>/, made for this one document
        except (OSError, IndexError):
            pass

    def submit(document, request_id):
        existing = document.get('processing') or {}
        if existing.get('item_id'):
            return existing
        action = workspace.store.get('connector_action', request_id) or {}
        confirmed = action.get('confirmation')
        key = [document['document_id'], document['file_hash']]
        if confirmed:
            key.append(confirmed['batch_id'])  # a new preview can retry a refused import
        identity = 'stage_' + digest(key)[:28]
        staged = workspace.store.get('connector_stage', identity)
        # COMPATIBILITY (兼容): old batch actions carry no version. Recover only a start already made.
        if not confirmed and action.get('request_id', '').startswith('batch_') and not action.get('client_id'):
            if any('batch_' + digest([b['id'], document['id']])[:32] == action['request_id']
                   for b in workspace.store.list('connector_batch', document['project'])):
                item = staged and visible_item(desktop_call, item_id_for(identity, 0, Path(staged['paths'][0]).name))
                if not item or not item.get('review_choice_frozen'):
                    raise ValueError('BATCH_CONFLICT')
                return submitted(item)
        if not staged:
            result = stage_inbox_paths([document['path']])
            if confirmed and result['sha256s'][0].upper() != confirmed['file_hash'].upper():
                clear_stage(result)
                raise ValueError('DOCUMENT_SOURCE_CHANGED')
            staged = workspace.store.put('connector_stage', identity, document['project'], result)
        params = {'paths': staged['paths'], 'request_id': identity, 'source_kind': 'picker',
                  'held_elsewhere': [held_elsewhere(workspace, document)]}
        if confirmed:
            params.update(confirmed_plan_sha256=confirmed['plan_sha256'], expected_sha256=confirmed['file_hash'].upper())
        try:
            batch = desktop_call('inbox.import_paths', params)
        except RuntimeError as error:
            if str(error) == 'BATCH_PLAN_CHANGED':
                clear_stage(staged)
            raise
        item = batch['items'][0]['item']
        if item.get('state') != 'ERROR':
            bibliography(document)  # also when the same PDF was in the library before
            clear_stage(staged)
        if item['state'] == 'DEDUPLICATED':
            item = desktop_call('inbox.item_detail', {'item_id': item['duplicate_of']})
        if item.get('state') == 'ERROR':
            if confirmed and (item.get('error') or {}).get('code') == 'IMPORT_SOURCE_CHANGED_DURING_BIND':
                clear_stage(staged)
                raise ValueError('DOCUMENT_SOURCE_CHANGED')
            raise ValueError('INBOX_IMPORT_FAILED:' + str(item.get('error'))[:120])
        # A confirmed import starts in the service, even with automatic running off.
        if (not confirmed and not batch.get('auto_dispatch') and not item.get('review_choice_frozen')
                and not item.get('job_id') and item.get('state') == 'QUEUED'):
            desktop_call('inbox.dispatch', {'item_id': item['item_id'], 'idempotency_key': start_key(item['item_id'])})
        return submitted(item)

    def submitted(item):
        return {'item_id': item['item_id'], 'job_id': item.get('job_id'), 'state': item['state'], 'submitted_at': now(),
                'route': 'inbox', 'execution': 'existing_mainline_with_saved_settings'}

    def bibliography(document):
        """The paper's bibliography from the app, which its short name in the library is made from
        (documents/library/bibliography.py); a later change in the app updates it, the user's own short name stays."""
        library.remember_bibliography(str(document['file_hash']).upper(), document)

    def include_project_card(document, card):
        if document['state'] != 'active':
            return {'project_card_error': 'DOCUMENT_SOURCE_CHANGED'}
        # Read the version the worker actually registered. The inbox receipt can arrive later.
        version = card_version_id(card)
        if library.card_versions.read_version(card['source_sha256'], version) is None:
            return None
        files = library.core_job_files(card['job_id'], {'CORE_CARD', 'CORE_RAW_DOCUMENT'})
        selected = [(identity, record, path) for identity, record, path, _ in files]
        if not any(record['artifact_kind'] == 'CORE_CARD' for _, record, _ in selected):
            return {'project_card_error': 'CARD_VERSION_UNAVAILABLE'}
        added = add_files(workspace, document['project'], selected, selection='AGENT_PROCESS')
        if added['failures']:
            return {'project_card_error': added['failures'][0]['code']}
        return {'project_card': {'paper_id': paper_row_id(card['source_sha256']), 'card_version_id': version}}

    def status(document):
        previous = document.get('processing')
        if not previous:
            return None
        item = visible_item(desktop_call, previous['item_id'])
        if item is None:
            return None
        job_id = item.get('job_id')
        results, control_state, refs = [], None, None
        if job_id:
            job = service.call('get_job', {'job_id': job_id})
            control_state = job.get('control_state', job.get('job_control_state'))
            refs = card_refs(job) if control_state == 'SUCCEEDED' else None
            # A finished job's card and analysis do not change; the paper may be in a storage location that
            # cannot be reached now.
            known = workspace.connections.results_of(document)
            kept = known and control_state == previous.get('control_state') == 'SUCCEEDED' and job_id == previous.get('job_id')
            # COMPATIBILITY (兼容): results kept before a card carried its places are read again once; while their
            # files cannot be read (the paper's storage location is offline) they are given as they were kept.
            placed = all('places' in item for item in known if item.get('kind') == 'CORE_CARD')
            if kept and placed:
                results = known
            else:
                try:
                    results = job_results(library, job_id)
                except LibraryProductError:
                    if not kept:
                        raise
                    results = known
        processing = dict(previous, job_id=job_id, state=item['state'], control_state=control_state, error=item.get('error'))
        # Where the task failed, and whether its card is registered (documents/workflow/outcome.py), when it ended.
        outcome = item.get('outcome') or {}
        for key, value in (('failed_node_id', outcome.get('failed_node_id')), ('reason_code', outcome.get('reason_code')),
                           ('registration', (outcome.get('entry_registration') or {}).get('state'))):
            if value:
                processing[key] = value
            else:
                processing.pop(key, None)
        processing.pop('last_observed_at', None)  # COMPATIBILITY (兼容): it was written at every look before
        if refs:
            processing['card_analysis_refs'] = refs   # what memo.job_submit kind analysis_for_card takes
            if processing.get('include_card_in_project'):
                update = include_project_card(document, refs['card_ref'])
                if update:
                    processing.pop('include_card_in_project')
                    processing.update(update)
        return {'processing': processing, 'results': results}

    def analysis_submit(action):
        """An analysis an app asked of a card: the inbox's common request (documents/workflow/card_analysis.py), keyed
        by the action, so the action taken again after a restart reaches the same task."""
        receipt = desktop_call('inbox.request_card_analysis', {
            'request_id': action['id'], 'card_ref': action['card_ref'], 'source_ref': action['source_ref'],
            'user_question': action['question']})
        if receipt['status'] == 'NOT_READY':
            raise ValueError('CARD_ANALYSIS_NOT_READY:' + ','.join(
                blocker['node_id'] + ':' + blocker['reason_code'] for blocker in receipt['readiness']['blockers']))
        return {'item_id': receipt['item_id'], 'intent_id': receipt['intent_id'], 'job_id': receipt['job_id'],
                'state': 'QUEUED', 'route': 'inbox'}

    def analysis_status(action):
        """What became of an analysis an app asked: its task, and once it succeeded the analysis and its version record
        (read with the library's hash check; reading opens nothing for a person and confirms nothing)."""
        item = visible_item(desktop_call, action['result']['item_id'])
        if item is None:
            return None
        job_id, control_state, results, version = item.get('job_id'), None, [], None
        if job_id:
            job = service.call('get_job', {'job_id': job_id})
            control_state = job.get('control_state', job.get('job_control_state'))
            if control_state == 'SUCCEEDED':
                results = job_results(library, job_id)
                version = next((record['row'].get('card_analysis', {}).get('version')
                                for _id, record, _path, _raw in library.core_job_files(job_id, {'CORE_ANALYSIS'})), None)
        return {'item_id': item['item_id'], 'job_id': job_id, 'state': item['state'], 'control_state': control_state,
                'error': item.get('error'), 'results': results, 'version': version}

    def card_refs(job):
        """The card and chunks of a delivered task, as an app passes them back to ask a question of the card."""
        bindings = {row.get('artifact_id'): row for row in job.get('artifact_bindings') or []}
        source = str((job.get('request', {}).get('input_hashes') or {}).get('input') or '').upper()
        if 'core-card' not in bindings or 'core-chunks' not in bindings or not source:
            return None
        return {'card_ref': {'source_sha256': source, 'job_id': job['job_id'], 'artifact_id': 'core-card',
                             'sha256': str(bindings['core-card']['sha256']).upper()},
                'source_ref': {'job_id': job['job_id'], 'source_sha256': source,
                               'chunks_ref': {'artifact_id': 'core-chunks', 'sha256': str(bindings['core-chunks']['sha256']).upper()}}}

    def retry(document, request_id):
        previous = (status(document) or {}).get('processing') or {}
        if not previous.get('job_id'):
            raise ValueError('CURRENT_TASK_REQUIRED')
        desktop_call('current_task.retry', {'job_id': previous['job_id'], 'request_id': request_id})
        return dict(previous, state='RETRY_REQUESTED', retry_scope='failed_node', retry_requested_at=now())

    workspace.connections.processing_submit = submit
    workspace.connections.processing_status = status
    workspace.connections.processing_retry = retry
    workspace.connections.analysis_submit = analysis_submit
    workspace.connections.processing_bibliography = bibliography

    def plan():
        """The job shape a task started now freezes, as the service makes it for the inbox (service_main.py
        workflow_snapshot): configuration only, nothing is read of credentials or sent."""
        from memorive.desktop.current_task.workflow_mapping import build_core_execution_snapshot
        state = service.call('settings.get_state', {})
        recognized = local_models.call('local_models.list', {}).get('recognized_models', []) if local_models else []
        return build_core_execution_snapshot(state['settings'], settings_revision=state['revision'],
                                             local_model_profiles=recognized)

    def has_card(sha256):
        """The library lists a card of this file. A list it cannot read was written for one: the library shows it."""
        from memorive.documents.library.card_versions import CardVersionDamaged
        try:
            return library.card_versions.list_versions(str(sha256)) is not None
        except (CardVersionDamaged, OSError):
            return True

    workspace.connections.processing_plan = plan
    workspace.connections.has_card = has_card

    # Actions still running when the desktop stopped did not finish. A paper's processing is taken again: its submit
    # reads back what was done (the inbox takes the same import and dispatch keys once), so nothing runs twice. A
    # question or a retry of a failed step may have reached a model: the user checks before retrying.
    with workspace.store.tx() as db:
        for action in workspace.store.list('connector_action', db=db):
            if action['status'] == 'RUNNING' and action.get('kind') == 'process':
                again = dict(action, status='QUEUED', resumed_at=now())
                workspace.store.put('connector_action', action['id'], action['project'], again, db=db)
            elif action['status'] == 'RUNNING':
                interrupted = dict(action, status='INTERRUPTED', error='Desktop restarted; review current task before retry')
                workspace.store.put('connector_action', action['id'], action['project'], interrupted, db=db)

    looked = {}  # document id -> when it was last looked at; None: all of them
    registered = set()  # tasks whose card the desktop registered again since it started

    def follow():
        at = time.monotonic()
        if at - looked.get(None, -FOLLOW_SECONDS) < FOLLOW_SECONDS:
            return
        looked[None] = at
        for document in workspace.connections.in_processing():
            processing = document['processing']
            finished = processing.get('control_state') in FINISHED
            including = processing.get('include_card_in_project') and processing.get('card_analysis_refs')
            every = FINISHED_SECONDS if finished and not including else FOLLOW_SECONDS
            if at - looked.get(document['id'], -every) < every:
                continue
            looked[document['id']] = at
            seen = status(document)
            if workspace.connections.observed(document, seen):
                # Its first results: refresh the library once, so the home page shows them.
                # The document is stored first: a refresh refused by another job's data
                # leaves only the home page behind (kept as the last error below).
                library.refresh_core_products()
            # A card saved whose registration did not get through (documents/workflow/worker.py): it is registered,
            # once for each task while the desktop runs, as a refresh of the library does; no model is called.
            job = (seen or {}).get('processing', {})
            if job.get('registration') == 'PENDING_RECOVERY' and job['job_id'] not in registered:
                registered.add(job['job_id'])
                library.register_card_versions()
        # Analyses apps asked of cards, until their tasks end (memo.job_status reads what is kept).
        for action in workspace.connections.asked_analyses():
            seen = analysis_status(action)
            if seen is not None:
                workspace.connections.observe_action(action['id'], seen)

    def pump():
        parted = False
        while not workspace.connector_stop.is_set():
            try:
                workspace.conversations.maintain()
                if not parted:
                    workspace.connections.part_shared()
                    parted = True
                workspace.connections.pump()
                follow()
                workspace.card_drafts.pump(library)
            except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
                # Kept as the desktop's last error; the loop goes on.
                try:
                    workspace.store.put('connector_host', 'desktop', '', {'heartbeat': 0, 'error': str(exc)[:160]})
                except sqlite3.Error:  # the database cannot be reached just now
                    pass
            workspace.connector_stop.wait(1)

    workspace.connector_thread = threading.Thread(target=pump, name='memo-companion-pump', daemon=True)
    workspace.connector_thread.start()

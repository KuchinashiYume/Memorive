"""Processing documents sent from a connected device, and the desktop's background loop.

A document that arrives through a connection (connections.py) is processed like a file dropped
into the inbox; only the desktop runs model jobs:
  submit(document)   import the file into the inbox and start its processing job, once per document
  status(document)   follow the job; when it has produced a card and an analysis, read them from
                     the library (job_results)
  retry(document)    run the failed step of the job again
pump() runs on a background thread: every second it keeps conversations tidy and moves connection work along, every few
seconds it looks at the documents being processed (when a document's results first appear, the library is refreshed once),
and once a minute at those that are finished. Nothing is written while nothing changes; a document's results, which are
long, are kept apart from its record (connections.py, results_of).
"""
import json
import os
import sqlite3
import threading
import time
from pathlib import Path

from memorive.research.workspace.store import digest, now

# The products a connected device is shown when its document has been processed.
RESULT_KINDS = {'CORE_CARD', 'CORE_ANALYSIS'}
FOLLOW_SECONDS, FINISHED_SECONDS = 3, 60  # how often a document being processed, and a finished one, is looked at
FINISHED = {'SUCCEEDED', 'FAILED', 'CANCELLED'}


def job_results(library, job_id):
    """The card and analysis a processing job produced, as markdown for the connected device."""
    results = []
    # Only this job's files are built and read; the library checks the bytes against the hash the job recorded.
    for artifact_id, record, path, raw in library.core_job_files(job_id, RESULT_KINDS):
        text = raw.decode('utf-8-sig')
        if path.suffix.lower() == '.json':
            text = '```json\n' + json.dumps(json.loads(text), ensure_ascii=False, indent=2) + '\n```'
        results.append({'id': artifact_id, 'title': record['row']['display_name'], 'kind': record['artifact_kind'],
                        'markdown': text, 'source_path': str(path), 'source_hash': digest(raw)})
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


def bind(workspace, *, library, service, desktop_call, stage_inbox_paths):
    """Give the workspace's connections the desktop's inbox: a connected app's document is staged
    (stage_inbox_paths), imported and dispatched through the inbox methods (desktop_call), and its
    results are read from the library and the job's state from the service."""
    from memorive.documents.storage import external
    external.locate_with('zotero', lambda record: zotero_path(workspace, record))
    if hasattr(library, 'reprocess_for'):
        library.reprocess_for = lambda record: zotero_version_to_process(workspace, record)

    def submit(document, request_id):
        existing = document.get('processing') or {}
        if existing.get('item_id'):
            return existing
        identity = 'stage_' + digest([document['document_id'], document['file_hash']])[:28]
        staged = workspace.store.get('connector_stage', identity)
        if not staged:
            result = stage_inbox_paths([document['path']])
            staged = workspace.store.put('connector_stage', identity, document['project'], result)
        held = held_elsewhere(workspace, document)
        batch = desktop_call('inbox.import_paths', {'paths': staged['paths'], 'request_id': identity, 'source_kind': 'picker',
                                                   'held_elsewhere': [held]})
        item = batch['items'][0]['item']
        if item.get('state') != 'ERROR':
            bibliography(document)  # also when the same PDF was in the library before
            for path in staged['paths']:  # the inbox has its copy now; the one staged for it is not kept
                try:
                    os.remove(path)
                except OSError:
                    pass
            try:
                os.rmdir(Path(staged['paths'][0]).parent)  # stage_<id>/, made for this one document
            except (OSError, IndexError):
                pass
        if item['state'] == 'DEDUPLICATED':
            # The same file is already in the inbox: follow that item.
            item = desktop_call('inbox.item_detail', {'item_id': item['duplicate_of']})
        if item.get('state') == 'ERROR':
            raise ValueError('INBOX_IMPORT_FAILED:' + str(item.get('error'))[:120])
        if not item.get('job_id') and item.get('state') == 'QUEUED':
            desktop_call('inbox.dispatch', {'item_id': item['item_id'], 'idempotency_key': identity})
        return {'item_id': item['item_id'], 'job_id': item.get('job_id'), 'state': item['state'], 'submitted_at': now(),
                'route': 'inbox', 'execution': 'existing_mainline_with_saved_settings'}

    def bibliography(document):
        """The paper's bibliography from the app, which its short name in the library is made from
        (documents/library/bibliography.py); a later change in the app updates it, the user's own short name stays."""
        library.remember_bibliography(str(document['file_hash']).upper(), document)

    def status(document):
        previous = document.get('processing')
        if not previous:
            return None
        item = desktop_call('inbox.item_detail', {'item_id': previous['item_id']})
        job_id = item.get('job_id')
        results, control_state = [], None
        if job_id:
            job = service.call('get_job', {'job_id': job_id})
            control_state = job.get('control_state', job.get('job_control_state'))
            # A finished job's card and analysis do not change; the paper may be in a storage location that
            # cannot be reached now.
            known = workspace.connections.results_of(document)
            if known and control_state == previous.get('control_state') == 'SUCCEEDED' and job_id == previous.get('job_id'):
                results = known
            else:
                results = job_results(library, job_id)
        processing = dict(previous, job_id=job_id, state=item['state'], control_state=control_state, error=item.get('error'))
        processing.pop('last_observed_at', None)  # COMPATIBILITY (兼容): it was written at every look before
        return {'processing': processing, 'results': results}

    def retry(document, request_id):
        previous = (status(document) or {}).get('processing') or {}
        if not previous.get('job_id'):
            raise ValueError('CURRENT_TASK_REQUIRED')
        desktop_call('current_task.retry', {'job_id': previous['job_id'], 'request_id': request_id})
        return dict(previous, state='RETRY_REQUESTED', retry_scope='failed_node', retry_requested_at=now())

    workspace.connections.processing_submit = submit
    workspace.connections.processing_status = status
    workspace.connections.processing_retry = retry
    workspace.connections.processing_bibliography = bibliography

    # Actions still running when the desktop stopped did not finish; the user checks before retrying.
    with workspace.store.tx() as db:
        for action in workspace.store.list('connector_action', db=db):
            if action['status'] == 'RUNNING':
                interrupted = dict(action, status='INTERRUPTED', error='Desktop restarted; review current task before retry')
                workspace.store.put('connector_action', action['id'], action['project'], interrupted, db=db)

    looked = {}  # document id -> when it was last looked at; None: all of them

    def follow():
        """Look again at the documents that are due; only what changed is written."""
        at = time.monotonic()
        if at - looked.get(None, -FOLLOW_SECONDS) < FOLLOW_SECONDS:
            return
        looked[None] = at
        for document in workspace.connections.in_processing():
            every = FINISHED_SECONDS if document['processing'].get('control_state') in FINISHED else FOLLOW_SECONDS
            if at - looked.get(document['id'], -every) < every:
                continue
            looked[document['id']] = at
            if workspace.connections.observed(document, status(document)):
                # Its first results: refresh the library once, so the home page shows them.
                # The document is stored first: a refresh refused by another job's data
                # leaves only the home page behind (kept as the last error below).
                library.refresh_core_products()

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
            except (ValueError, OSError, RuntimeError, sqlite3.Error) as exc:
                # Kept as the desktop's last error; the loop goes on.
                try:
                    workspace.store.put('connector_host', 'desktop', '', {'heartbeat': 0, 'error': str(exc)[:160]})
                except sqlite3.Error:  # the database cannot be reached just now
                    pass
            workspace.connector_stop.wait(1)

    workspace.connector_thread = threading.Thread(target=pump, name='memo-companion-pump', daemon=True)
    workspace.connector_thread.start()

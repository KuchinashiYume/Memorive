"""A file added to a research conversation taken into the library (memo.attachment_promote; what became of it:
memo.attachment_promotion). Files added to a conversation are temporary material; taken in, one becomes a paper of
the library, processed like a file chosen in the inbox, without the user looking for it again. The conversation's
copy is staged under the name it was added with and goes through the inbox's import (the app's own copy, the same
file found again: documents/inbox/controller.py) and its dispatch, which freezes the processing plan of the
settings: the card is made, the analysis too when the settings say so. The inbox item and the paper's task keep
where it came from (promoted_from: the attachment, its project and the sha256 of its bytes).

The attachment stays as it was, in its conversation and with its reach. Another attachment of the same file is
not taken in with it; taking that one in finds the same paper. Taking one in again finds the paper it became, or
makes a new one when that paper was taken out of the inbox since.

Records: library_intake, one per attachment taken in, under the attachment's id. Only the window binds this
(desktop.py, with ProductApi.call and stage_inbox_paths); elsewhere the workspace has none and the methods are
refused.
"""
import os
import threading
from pathlib import Path

from memorive.documents.inbox.contracts import IMPORTABLE_EXTENSIONS, start_key
from memorive.documents.library.product_controller import paper_row_id
from memorive.platform.windows_paths import windows_io_path
from memorive.research.workspace.store import digest, now

KIND = 'library_intake'
# What became of an attachment, a code the page says in its language:
#   NOT_TAKEN_IN    not taken into the library
#   CARD_NOT_MADE   in the library, its card not made yet: the text can be read (text_ready), the original opened;
#                   reason: why it did not start when last taken in, INBOX_WORKFLOW_NOT_READY when a step of the
#                   plan had no usable model. Taking it in again starts it; reading the status starts nothing.
#   PROCESSING      its task is queued or running
#   CARD_READY      its task finished; library_locator opens the paper in the library (None in every other state)
#   CANCELLED       its task was cancelled; it starts again from the task page, taking it in again finds it
#   FAILED          the import or the task failed (reason: the import's error code)
#   REMOVED         taken out of the inbox since; it can be taken in again
GONE = {'INBOX_ITEM_NOT_VISIBLE', 'INBOX_ITEM_NOT_FOUND'}  # a trashed or deleted inbox item


def _code(error):
    """The code of an error from the window's call (RemoteCallError) or from the inbox itself (tests)."""
    return getattr(error, 'remote_code', None) or getattr(error, 'code', None) or str(error)


def visible_item(call, item_id):
    """The inbox item, or None once it was taken out of the inbox."""
    try:
        return call('inbox.item_detail', {'item_id': item_id})
    except Exception as error:  # noqa: BLE001 - any other error reaches the page
        if _code(error) in GONE:
            return None
        raise

class LibraryIntake:
    def __init__(self, workspace, *, desktop_call, stage_inbox_paths, job_state):
        """desktop_call: ProductApi.call (inbox.*); stage_inbox_paths: ProductApi.stage_inbox_paths; job_state:
        a task's control state by its job id."""
        self.store = workspace.store
        self.files = workspace.attachments.files
        self.call = desktop_call
        self.stage = stage_inbox_paths
        self.job_state = job_state
        self._lock = threading.Lock()  # one taking in at a time: a second click waits and finds the first's paper

    def promote(self, artifact):
        """Take the attachment into the library, or find the paper it became; start its card when it waits."""
        with self._lock:
            record = self.store.get(KIND, artifact['id'])
            item = visible_item(self.call, record['item_id']) if record and record.get('item_id') else None
            if item is None:
                record = self._take_in(artifact, record)
                item = visible_item(self.call, record['item_id'])
            reason = None
            if item is not None:
                reason = self._start(item)
                item = visible_item(self.call, item['item_id'])  # as the dispatch left it
            record = self.store.put(KIND, artifact['id'], artifact['project'], dict(record, reason=reason))
        return self._status(artifact, record, item)

    def status(self, artifact):
        record = self.store.get(KIND, artifact['id'])
        item = visible_item(self.call, record['item_id']) if record and record.get('item_id') else None
        return self._status(artifact, record, item)

    def _take_in(self, artifact, record):
        """Stage the conversation's copy and import it. The request id is fixed for the attachment's version and
        attempt, and the staged copy is noted before the import: after a crash the same import is found again."""
        if not record or record.get('item_id'):
            source, sha256, name = self._source(artifact)
            attempt = record['attempt'] + 1 if record else 0  # a paper taken out of the inbox since: a new one
            staged = self.stage([str(source)], names=[name])
            # The inbox imports the staged copy, so that copy is what must hold the attachment's bytes: the file in
            # the conversation can change between being found and being copied. The record is written only after
            # this, so a staged copy found again after a crash holds the same bytes.
            if staged['sha256s'] != [sha256.upper()]:
                self._clear(artifact, staged['paths'])
                raise ValueError('ATTACHMENT_SNAPSHOT_CONFLICT')
            record = self.store.put(KIND, artifact['id'], artifact['project'], {
                'attachment_id': artifact['id'], 'sha256': sha256.upper(), 'attempt': attempt,
                'request_id': 'intake_' + digest([artifact['project'], artifact['id'], sha256, attempt])[:32],
                'staged_paths': staged['paths'], 'item_id': None, 'taken_in_at': now()})
        batch = self.call('inbox.import_paths', {
            'paths': record['staged_paths'], 'request_id': record['request_id'], 'source_kind': 'picker',
            'promoted_from': [{'kind': 'research_attachment', 'attachment_id': artifact['id'], 'project': artifact['project']}]})
        item = batch['items'][0]['item']
        if item['state'] != 'ERROR':
            self._clear(artifact, record['staged_paths'])  # the inbox has its own copy now
        # The same file in the library before (from the inbox, or another attachment taken in): that paper.
        item_id = item['duplicate_of'] if item['state'] == 'DEDUPLICATED' else item['item_id']
        return self.store.put(KIND, artifact['id'], artifact['project'], dict(record, item_id=item_id))

    def _source(self, artifact):
        """The file that goes to the library, its sha256 and its name: the conversation's copy of the file added,
        or for a source package an agent converted (skill_bridge.py) the file it was made from."""
        original = self.files.original(artifact)
        source = original or self.files.path(artifact)
        sha256 = (artifact['source_content_hash'] if original else artifact['content_hash']).lower()
        name = Path(artifact.get('original_name') or artifact.get('title') or source.name).name
        if source.suffix.lower() not in IMPORTABLE_EXTENSIONS:
            raise ValueError('IMPORT_FORMAT_UNSUPPORTED')
        if Path(name).suffix.lower() != source.suffix.lower():
            name = source.name  # a title without the file's extension
        return source, sha256, name

    def _clear(self, artifact, paths):
        """Take away the copy staged for the inbox and its folder, after the import or when the copy was refused.
        One gone already (a taking in done again after a crash) is done. Any other failure changes nothing of the
        result; it is one entry in the runtime log for this taking in, with the step, the attachment (after an import
        its record keeps where the copy is) and the kinds of error, no file name or path."""
        failed = []
        steps = [(os.remove, Path(path)) for path in paths] + [(os.rmdir, Path(paths[0]).parent)]  # copy, then folder
        for take_away, path in steps:
            try:
                take_away(windows_io_path(path))
            except FileNotFoundError:
                pass
            except OSError as error:
                failed.append(type(error).__name__)
        if failed:
            try:
                from memorive.platform.logs import log_error
                log_error('LibraryIntake', '未能清理暂存副本(副本留在暂存区,入库结果不变)', context={
                    'step': 'clear_staged', 'error': ', '.join(sorted(set(failed))), 'attachment_id': artifact['id']})
            except Exception:  # a log that cannot be written changes nothing of the taking in
                pass

    def _start(self, item):
        """Start a paper that waits in the inbox, with the key the inbox's automatic run uses (it starts once).
        Returns why it cannot start yet, or None."""
        if item['state'] != 'QUEUED' or item.get('job_id') or item.get('review_choice_frozen'):
            return None  # started already (review_choice_frozen: a dispatch is pending), failed, or done
        try:
            self.call('inbox.dispatch', {'item_id': item['item_id'], 'idempotency_key': start_key(item['item_id'])})
        except Exception as error:  # noqa: BLE001
            if _code(error) != 'INBOX_WORKFLOW_NOT_READY':
                raise
            return 'INBOX_WORKFLOW_NOT_READY'  # it stays queued in the inbox and starts once the models are set
        return None

    def _status(self, artifact, record, item):
        result = {'attachment_id': artifact['id'], 'text_ready': artifact['state'] == 'active', 'reason': None,
                  'item_id': (record or {}).get('item_id'), 'job_id': None, 'library_locator': None}
        if not record or not record.get('item_id'):
            return dict(result, status='NOT_TAKEN_IN')
        if item is None:
            return dict(result, status='REMOVED')
        job_id = item.get('job_id') or None
        if item['state'] == 'ERROR':
            status, reason = 'FAILED', (item.get('error') or {}).get('code')
        elif item['state'] == 'HANDED_OFF':  # the task ended: finished, cancelled on the task page, or failed
            status, reason = {'SUCCEEDED': 'CARD_READY', 'CANCELLED': 'CANCELLED'}.get(self.job_state(job_id), 'FAILED'), None
        elif item['state'] == 'PROCESSING' or item.get('review_choice_frozen') or job_id:
            status, reason = 'PROCESSING', None
        else:
            status, reason = 'CARD_NOT_MADE', record.get('reason')
        # The library's row of the paper stands for all its tasks, by the sha256 of its file (as the inbox opens it).
        locator = 'memorive://artifact/' + paper_row_id(item['content_sha256']) if status == 'CARD_READY' else None
        return dict(result, status=status, reason=reason, item_id=item['item_id'], job_id=job_id, library_locator=locator)

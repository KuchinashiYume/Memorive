"""Where an action queued for the desktop is now and what may be done next, and what became of a request whose answer
was lost. developer_api.py adds a stage to memo.job_status and answers memo.job_lookup from here; the actions are the
connections' (connections.py queue), the refusals are kept here (kind connector_request), both in the workspace store.

A request is accepted (an action was queued for it: its job as memo.job_status gives it), refused (the code it was
refused with) or unknown: nothing of it was kept, so it did not arrive or it stopped before it was taken. The same
request again is taken once (connections.py queue). Nothing here sends a request again or starts a model.

Stages of an action:
  waiting_for_desktop  no desktop is open to take it or run its task; it goes on when the desktop opens
  queued, starting     waiting for the desktop, or being handed to the main line now
  refused_at_start     a permission was withdrawn before the desktop took it
  not_started          the desktop could not hand it on (the reason is its error), or the main line would not start
                       its task (its preflight found what blocks it)
  interrupted          the desktop stopped while handing on a question or a retry, or while it ran; the person
                       looks at it there (a task the main line has to recover, a question to ask again)
  running, paused, cancelling, cancelled
  failed               the step it failed at and why
  card_saved_registration_pending  the card is saved; the desktop registers it, without a model
  done
"""
from memorive.research.workspace.store import digest, now

KIND = 'connector_request'
PERMISSION = ('CLIENT_', 'AUTOMATION_')  # the codes of a client's permissions (developer_api.py authorize_action)
# The stage of a question's research job by its status (service.py), and of a task the main line took by its control
# state (platform/jobs/contracts.py JobControlState). A word of a newer version is given as it is.
STAGE = {'CREATED': 'queued', 'PREFLIGHT': 'queued', 'QUEUED': 'queued',
         'RUNNING': 'running', 'RESUME_REQUESTED': 'running', 'RECOVERING': 'running',
         'PAUSE_REQUESTED': 'paused', 'PAUSED': 'paused', 'CANCEL_REQUESTED': 'cancelling', 'CANCELLED': 'cancelled',
         'INTERRUPTED': 'interrupted', 'RECOVERY_REQUIRED': 'interrupted', 'BLOCKED_BEFORE_START': 'not_started',
         'ERROR': 'failed', 'FAILED': 'failed', 'COMPLETE': 'done', 'UNAVAILABLE': 'done', 'SUCCEEDED': 'done'}


def refused(ws, client_id, request_id, project, code):
    """Keep that a client's request was refused, and why, for memo.job_lookup."""
    identity = 'request_' + digest([client_id, request_id])[:28]
    ws.store.put(KIND, identity, project or '', {'client_id': client_id, 'request_id': request_id, 'code': code[:200],
                                                 'at': now()})


def lookup(ws, c, request_id, project_of):
    """What became of a request of client c (memo.job_lookup). project_of(action) is its job as memo.job_status gives it,
    with the same refusal when the client may no longer reach its connection or project."""
    with ws.store.read() as db:
        found = [r['id'] for r in db.execute(
            "SELECT id FROM objects WHERE kind='connector_action' AND json_extract(body,'$.client_id')=? AND "
            "json_extract(body,'$.request_id')=? ORDER BY updated DESC", (c['id'], request_id))]
    # COMPATIBILITY (兼容): an action queued before it kept its request id is found by the id it was given.
    if not found:
        connections = c['connection_ids']
        if connections == ['*']:
            connections = [r['id'] for r in ws.store.list('connection')]
        found = ['action_' + digest([connection_id, request_id, c['id']])[:28] for connection_id in connections]
    action = next((a for a in (ws.store.get('connector_action', i) for i in found) if a and a.get('client_id') == c['id']), None)
    if action:
        return {'request_id': request_id, 'outcome': 'accepted', 'job': project_of(action)}
    refusal = ws.store.get(KIND, 'request_' + digest([c['id'], request_id])[:28])
    if refusal:
        return {'request_id': request_id, 'outcome': 'refused', 'code': refusal['code'], 'at': refusal['at']}
    return {'request_id': request_id, 'outcome': 'unknown',
            'next': [{'method': 'memo.job_submit', 'why': 'Nothing of this request was kept. Send it again with the same '
                                                          'request_id: it is taken once.'}]}


def place(ws, action, value):
    """value (memo.job_status of the action) with its stage, what it waits for and the calls that may come next."""
    online = ws.connections.desktop_online()
    job = {'job_id': action['id']}
    cancel = {'method': 'memo.job_cancel', 'arguments': job}
    status, error = action['status'], str(action.get('error') or '')
    seen = value.get('processing') or value.get('analysis') or {}
    waits, after = None, []
    if status in {'QUEUED', 'RUNNING'}:
        # memo.job_cancel takes a queued action; one being started is handed on or refused in a moment.
        stage = ('queued' if status == 'QUEUED' else 'starting') if online else 'waiting_for_desktop'
        after = [cancel] if status == 'QUEUED' else []
    elif status == 'ERROR':
        stage = 'refused_at_start' if error.startswith(PERMISSION) else 'not_started'
        waits = 'person' if stage == 'refused_at_start' else None
        after = [{'method': 'memo.job_submit', 'why': 'Send it again with a new request_id once the reason is gone.'}]
    elif status in {'INTERRUPTED', 'CANCELLED'}:
        stage, waits = status.lower(), 'person' if status == 'INTERRUPTED' else None
    elif action['kind'] in {'ask', 'agent'}:
        stage = STAGE.get(value['status'], value['status'].lower())
        # memo.job_cancel cancels a question queued or running (service.py cancel).
        after = [cancel] if stage in {'queued', 'running'} else []
        waits = 'person' if stage == 'interrupted' else None
    else:  # handed to the main line: its task
        control = seen.get('control_state')
        if control:
            stage = STAGE.get(control, control.lower())
        else:  # not taken by the main line yet
            stage = 'failed' if seen.get('state') == 'ERROR' else 'queued'
        if stage == 'done':
            pending = seen.get('registration') == 'PENDING_RECOVERY'
            stage = 'card_saved_registration_pending' if pending else 'done'
            waits = 'desktop' if pending else None
            if action.get('source_id'):
                after = [{'method': 'memo.outputs', 'arguments': {'connection_id': action['connection_id'],
                                                                   'source_id': action['source_id']}}]
                if seen.get('project_card_error'):
                    stage = 'failed'
                    value.update(status='ERROR', step='project_card', reason=seen['project_card_error'])
                elif seen.get('include_card_in_project') and seen.get('card_analysis_refs'):
                    stage, waits = 'card_saved_registration_pending', 'desktop'
                    value['status'] = 'RUNNING'
                    after.append({'method': 'memo.job_status', 'arguments': job})
                elif seen.get('project_card'):
                    after.append({'method': 'memo.card_entries',
                                  'arguments': {'project': action['project'], **seen['project_card']}})
        elif stage in {'paused', 'interrupted'}:
            waits = 'person'
        elif stage in {'failed', 'not_started'}:
            value.update(step=seen.get('failed_node_id'), reason=seen.get('reason_code') or seen.get('error'))
            if stage == 'not_started':
                waits = 'person'
                after = [{'method': 'memo.job_submit', 'why': 'Send it again with a new request_id once the reason is gone.'}]
            elif action['kind'] in {'process', 'process_retry'}:
                after = [{'method': 'memo.job_submit', 'arguments': {
                    'connection_id': action['connection_id'], 'kind': 'process_retry', 'source_id': action['source_id']},
                    'why': 'Runs the failed step again, with a new request_id; it may call a model.'}]
    if stage in {'queued', 'running'} and not online:
        stage = 'waiting_for_desktop'
    if stage == 'waiting_for_desktop':
        waits = 'desktop'
    return dict(value, stage=stage, waits_for=waits, next=after)

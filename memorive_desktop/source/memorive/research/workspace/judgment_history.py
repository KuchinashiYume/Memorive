"""Why a project's knowledge entries say what they say, as another agent or the knowledge panel reads it back
(memo.judgment_history: developer_api.py with the 'read' permission, and the window; memo.check_sentence names the
entries that cite what it read, citing()). An entry is a first version and
the revisions made from it (predecessor); each version is a knowledge draft as research_ingest.py keeps it in the store
('feedback'), read here and never copied. For each version: what it said, the reason given for it or None when none was
recorded, the version it was made from, who proposed it, the person's decisions on it with their reasons, and the excerpts
it cited, read again now. Open items: versions waiting for the person, and the version in force when what it cited has
changed. Only the person on this computer accepts, rejects or retracts a version (research_ingest.review, retract).
"""
from datetime import datetime

from memorive.research.knowledge_feedback.research_ingest import proposer_of

LIMIT, MOST = 20, 50  # entries in one answer
USER = {'as': 'user'}
FIELDS = ('title', 'claim', 'scope', 'limitations')
SCHEMA = {'type': 'object', 'additionalProperties': False, 'required': ['project'], 'properties': {
    'project': {'type': 'string', 'minLength': 1, 'maxLength': 200},
    'entry_id': {'type': 'string', 'minLength': 1, 'maxLength': 200,
                 'description': 'One entry: the id of any of its versions, such as a version_id here or the feedback_id of a knowledge excerpt.'},
    'cursor': {'type': 'integer', 'minimum': 0, 'description': 'next_cursor of the answer before.'},
    'limit': {'type': 'integer', 'minimum': 1, 'maximum': MOST}}}
ABOUT = ('Why the knowledge entries of a project say what they say: every version of an entry with the reason given for it, the version it '
         'was made from (made_from), who proposed it (proposed_by) and the decisions of the person on this computer (accept, reject, '
         'retract, supersede) with theirs; the excerpts each version cited, with state changed or gone where they are not what it cited '
         'any more; and the open items. reason null means none was recorded: say so, never supply one. When you pass a reason on, say '
         'whose it is (proposed_by for a version, by for a decision) and which version_id. Only the person on this computer accepts a '
         'version; to propose one, use memo_submit_draft with its reason. Newest entries first.')


def history(ws, project, entry_id=None, cursor=0, limit=LIMIT, hidden=None):
    """The entries of a project (or the one entry_id is a version of), newest change first. hidden(parent, db): whether the one
    being answered may not see what a version cited (developer_api.py); such a version is left out, and an entry with nothing
    left is not there."""
    with ws.store.read() as db:
        versions = {v['id']: v for v in ws.store.list('feedback', project, db=db)}
        shown = {i for i, v in versions.items() if not (hidden and any(hidden(p, db) for p in v.get('parents', [])))}
        entries = {}
        for identity in sorted(versions, key=lambda i: (versions[i]['created_at'], i)):
            entries.setdefault(_first(versions, identity), []).append(versions[identity])
        if entry_id is not None:
            if entry_id not in shown:
                raise ValueError('KNOWLEDGE_ENTRY_NOT_FOUND')
            entries = {_first(versions, entry_id): entries[_first(versions, entry_id)]}
        found = [[v for v in chain if v['id'] in shown] for chain in entries.values()]
        found = sorted((chain for chain in found if chain), key=_last_change, reverse=True)
        page = found[cursor:cursor + limit]
        return {'project': project, 'entries': [_entry(ws, project, chain, db) for chain in page],
                'next_cursor': cursor + limit if cursor + limit < len(found) else None}


def citing(ws, project, evidence_ids, hidden=None):
    """The entries of a project with a version that cites one of the excerpts (what memo.check_sentence read), each by
    the id of its newest version that does, oldest entry first: history(entry_id=...) reads an entry by any version shown,
    and its first version may be one hidden(parent, db) leaves out, which is none of these."""
    wanted = set(evidence_ids)
    with ws.store.read() as db:
        versions = {v['id']: v for v in ws.store.list('feedback', project, db=db)}
        found = {}
        for i in sorted(versions, key=lambda i: (versions[i]['created_at'], i)):
            parents = versions[i].get('parents', [])
            if wanted & {p['id'] for p in parents} and not (hidden and any(hidden(p, db) for p in parents)):
                found[_first(versions, i)] = i
        return list(found.values())


def _first(versions, identity):
    """The first version of the entry a version belongs to."""
    seen = {identity}
    while versions[identity].get('predecessor') in versions and versions[identity]['predecessor'] not in seen:
        identity = versions[identity]['predecessor']
        seen.add(identity)
    return identity


def _last_change(chain):
    return max(max([v['created_at'], v.get('reviewed_at') or ''] + [d.get('at') or '' for d in decisions_of(v)]) for v in chain)


def _entry(ws, project, chain, db):
    shown = [_version(ws, project, v, db) for v in chain]
    in_force = next((v['version_id'] for v in shown if v['state'] == 'active'), None)
    open_items = [{'version_id': v['version_id'], 'item': 'awaiting_review'} for v in shown if v['state'] == 'review_pending']
    open_items += [{'version_id': v['version_id'], 'item': 'evidence_' + state} for v in shown if v['version_id'] == in_force
                   for state in ('changed', 'gone') if any(e.get('state') == state for e in v['evidence'])]
    return {'entry_id': chain[0]['id'], 'in_force': in_force, 'versions': shown, 'open': open_items}


def _version(ws, project, v, db):
    basis = v.get('basis_version') or ({'id': v['predecessor']} if v.get('predecessor') else None)
    shown = {'version_id': v['id'], 'state': v['state'], **{k: v.get(k, '') for k in FIELDS}, 'reason': v.get('reason'),
             'proposed_by': _who(proposer_of(v)), 'proposed_at': _when(v['created_at']),
             **({'made_from': basis['id']} if basis else {}),
             'decisions': [dict({'decision': d['decision'], 'by': _who(d.get('by') or USER), 'at': _when(d.get('at')), 'reason': d.get('reason')},
                                **({'successor': d['successor']} if d.get('successor') else {})) for d in decisions_of(v)],
             'evidence': [_read_again(ws, project, p, db) for p in v.get('parents', [])]}
    if v['state'] == 'active' and v.get('evidence_id'):
        shown['excerpt_id'] = v['evidence_id']  # cited like any material, by memo_read_evidence
    return shown


def decisions_of(v):
    """The person's decisions on a version, oldest first."""
    made = list(v.get('judgments') or [])
    decided = {d['decision'] for d in made}
    # COMPATIBILITY (兼容): a version decided before decisions were recorded (research_ingest.review) says only its state, when
    # it was reviewed and what replaced it; those decisions are given without a reason, a retraction without its time.
    if v.get('artifact_id') and 'accept' not in decided:
        made.insert(0, {'decision': 'accept', 'by': USER, 'at': v.get('reviewed_at'), 'reason': None})
    elif v['state'] == 'rejected' and not decided and not v.get('superseded_by'):
        made.insert(0, {'decision': 'reject', 'by': USER, 'at': v.get('reviewed_at'), 'reason': None})
    if v.get('superseded_by') and 'supersede' not in decided:
        made.append({'decision': 'supersede', 'by': USER, 'at': None, 'reason': None, 'successor': v['superseded_by']})
    elif v['state'] == 'retracted' and not v.get('superseded_by') and 'retract' not in decided:
        made.append({'decision': 'retract', 'by': USER, 'at': None, 'reason': None})
    return made


def _read_again(ws, project, parent, db):
    """An excerpt a version cited, as it cited it, with state changed or gone where it is not that any more."""
    shown = {'id': parent['id'], 'content_hash': parent['content_hash']}
    try:
        now = ws.index.read(parent['id'], project, expected_hash=parent['content_hash'], db=db)
    except ValueError as error:
        return dict(shown, state='gone' if str(error) in ('EVIDENCE_NOT_FOUND', 'EVIDENCE_INACTIVE') else 'changed')
    except OSError:  # a file under it cannot be read now
        return dict(shown, state='gone')
    return dict(shown, title=now['title'])


def _who(person):
    return {'as': person['as'], **({'name': person['name']} if person.get('name') else {})}


def _when(at):
    return datetime.fromisoformat(at).astimezone().isoformat(timespec='minutes') if at else None

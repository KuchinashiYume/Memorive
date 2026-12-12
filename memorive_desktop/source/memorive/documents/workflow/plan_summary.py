"""The steps, models and service locations a person approves for a batch of papers.
The connection preview and the inbox compare this same view of a workflow snapshot.
"""
from urllib.parse import urlsplit

WHERE = {'LOCAL': 'this_computer', 'API': 'api', 'CLI': 'cli'}
AUTO = 'AUTO_HETEROGENEOUS'  # a check by another company's model than the card's, chosen when it runs (settings/contracts.py)
INGEST = '01_DOCUMENT_INGEST'


def plan_summary(snapshot, blocked=()):
    """What a task started now runs, from the job shape the inbox's dispatch freezes (build_core_execution_snapshot):
    the plan's kind; its steps in order, each with where its model is (None: not set); the model the first step reads
    pages without text with (None: there is none); the steps without a usable model."""
    nodes = snapshot['workflow_config']['nodes']
    steps = [dict(step=row['node_id'], **_model(nodes[row['node_id']]))
             for row in snapshot['workflow_definition']['nodes'] if nodes[row['node_id']].get('enabled') is not False]
    ocr = nodes[INGEST].get('fallback_profile')
    steps = [{'step': s['step'], 'where': None, 'model': None} if s['step'] in blocked else s for s in steps]
    return {'kind': snapshot['workflow_definition']['processing_plan']['kind'], 'steps': steps,
            'ocr': dict(step=INGEST, **_model(ocr)) if ocr else None, 'blocked': list(blocked)}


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

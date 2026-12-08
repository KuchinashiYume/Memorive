"""The ledger of research opportunities found before 3.00 (research/opportunities.json, each by fingerprint
with the user's status) and the tensions the periodic reports list from it (reports/periodic.py).
Finding new opportunities was taken out in 3.00; a run of an earlier version still shows in the research
runtime's task list (research/runtime.py).
"""
from memorive.research.common import read

TENSION_KINDS = ('divergence', 'condition_difference')


def ledger_path(root):
    return root / 'opportunities.json'


def read_ledger(root):
    path = ledger_path(root)
    return read(path) if path.exists() else {'revision': 0, 'items': {}}


def report_rows(root):
    """Divergences and condition differences the user has not dismissed, as material progress of
    the periodic reports (reports/periodic.py): the weekly report lists them as tensions between sources."""
    rows = []
    for item in read_ledger(root)['items'].values():
        if item['kind'] in TENSION_KINDS and item['status'] != 'dismissed':
            rows.append({'material_kind': 'OPPORTUNITY', 'task_id': item['fingerprint'], 'opportunity_kind': item['kind'],
                         'display_name': item['title'], 'paper_titles': [p['title'] for p in item['papers']],
                         'stable_locator': 'memorive://artifact/' + item['first_run_id'] + '/result',
                         'updated_at': item['first_found_at']})
    return rows

"""A project's search preferences (research/workspace/search_preferences.py), as Agents and the desktop change them:
「这次五篇」 keeps nothing, 「以后本课题五篇」 changes that one field and another host can undo it back to what the project
inherits; a change of one field leaves clients, the project's folder and the ranking weights alone; a preview made
while the project inherits fixes nothing of what it inherits; only a change the preview depended on asks for a new
one; the project's weights changed on the settings page, its own or the global ones again, take a preset's place; and
whether a project's questions are recorded as interests is the project's own switch. The papers are the card-entry samples (test_card_entry_access.py);
the question is the stand-in model's of examples/research_qa.py. No real model is asked.
"""
from __future__ import annotations

import hashlib
import importlib.util
from pathlib import Path

import pytest

from memorive.research.ranking.research_policy import WEIGHTS
from memorive.research.workspace.search_preferences import preset_weights
from memorive.research.workspace.service import ResearchWorkspace
from tests.test_card_entry_access import Desk, unpack

QUERY = 'residual networks top-1 err'
EXAMPLE_FILE = Path(__file__).resolve().parents[1] / 'examples' / 'research_qa.py'


@pytest.fixture
def desk(tmp_path):
    made = Desk(tmp_path)
    yield made
    made.ws.close()


def agent(desk, *scopes):
    return unpack(desk.agent(*scopes, projects=['default']))


def desktop(desk, method, **p):
    return desk.ws.call(method, p, desktop=True)


def change(call, **changes):
    """A previewed change applied as an Agent applies it."""
    seen = call('memo.search_preferences_preview', project='default', changes=changes)
    return call('memo.search_preferences_apply', project='default', changes=changes, basis=seen['basis'])


def values(call):
    return {field: (shown['value'], shown['source'])
            for field, shown in call('memo.search_preferences', project='default')['values'].items()}


def kept(desk):
    return (desk.ws.store.get('paper_search_preference', 'default') or {}).get('fields')


def save_weights(desk, project=None, inherit=False, **config):
    now = desk.ws.weights.settings(project)
    return desk.ws.weight_save(dict(now['config'], **config), now['revision'], project, inherit)


# -- 「这次」 and 「以后本课题」 --

def test_five_for_this_search_keeps_nothing_and_five_from_now_on_changes_only_that_field(desk):
    reader, writer = agent(desk, 'read'), agent(desk, 'read', 'preferences')
    inherited = values(reader)
    assert inherited['paper_limit'] == (8, 'default') and inherited['preset'] == ('balanced', 'ranking_weights')
    found = reader('memo.paper_search', project='default', query=QUERY, paper_limit=5)
    assert found['request']['paper_limit'] == 5 and found['preferences']['from']['paper_limit'] == 'request'
    assert kept(desk) is None and values(reader) == inherited

    done = change(writer, paper_limit=5)
    assert done['status'] == 'APPLIED' and kept(desk) == {'paper_limit': 5}
    assert values(reader) == dict(inherited, paper_limit=(5, 'project'))
    found = reader('memo.paper_search', project='default', query=QUERY)
    assert found['request'] == {'paper_limit': 5, 'excerpts_per_paper': 2}
    assert found['preferences']['from'] == {'paper_limit': 'project', 'excerpts_per_paper': 'default',
                                            'preset': 'ranking_weights', 'use_recent_interests': 'settings'}

    # Another host, given the same permission, undoes it: the project inherits again.
    other = agent(desk, 'read', 'preferences')
    undone = other('memo.search_preferences_undo', project='default', change_id=done['change_id'])
    assert undone['status'] == 'UNDONE' and kept(desk) == {} and values(reader) == inherited
    listed = reader('memo.search_preferences', project='default')['changes']
    assert [c['undoes'] for c in listed] == [done['change_id'], None]
    assert listed[0]['by']['client_id'] != listed[1]['by']['client_id']


def test_without_the_permission_an_agent_previews_but_saves_nothing(desk):
    reader = agent(desk, 'read')
    seen = reader('memo.search_preferences_preview', project='default', changes={'paper_limit': 5}, query=QUERY)
    assert seen['changes']['paper_limit']['after'] == {'value': 5, 'source': 'project', 'inherited': 8}
    assert seen['search']['before'] and seen['search']['after'] and seen['saved'] is False
    with pytest.raises(ValueError, match='CLIENT_SCOPE_DENIED:preferences'):
        reader('memo.search_preferences_apply', project='default', changes={'paper_limit': 5}, basis=seen['basis'])
    unavailable = {u['method'] for u in reader('memo.capabilities')['unavailable']}
    assert {'memo.search_preferences_apply', 'memo.search_preferences_undo'} <= unavailable
    assert 'memo.search_preferences_preview' not in unavailable and kept(desk) is None


# -- the three counterexamples --

def test_a_change_of_one_field_leaves_clients_the_project_and_the_weights_alone(desk):
    store = desk.ws.store
    seen = lambda: (store.list('developer_client'), store.list('project'), store.get('settings', 'default'),  # noqa: E731
                    store.list('weight_policy'), desk.ws.developer.automation())
    writer = agent(desk, 'read', 'preferences')
    before = seen()
    change(writer, paper_limit=5)
    assert seen() == before


def test_a_preview_made_while_inheriting_fixes_nothing_of_what_the_project_inherits(desk):
    writer = agent(desk, 'read', 'preferences')
    preview = writer('memo.search_preferences_preview', project='default', changes={'paper_limit': 5})
    compare = preset_weights('compare')
    save_weights(desk, review_days=90, weights=compare)
    assert writer('memo.search_preferences_apply', project='default', changes={'paper_limit': 5},
                  basis=preview['basis'])['status'] == 'APPLIED'
    change(writer, preset='locate')
    inherited = desk.ws.weights.settings('default')
    assert inherited['inherited'] and inherited['revision'] == 0 and inherited['config']['review_days'] == 90
    assert desk.ws.store.get('weight_policy', 'default') is None
    # The global weights go on counting for the project: the preset is set apart from them.
    assert values(writer)['preset'] == ('locate', 'project')
    shown = writer('memo.search_preferences', project='default')
    assert shown['values']['preset']['inherited'] == 'compare' and shown['weights']['value'] == preset_weights('locate')


def test_only_a_change_the_preview_depended_on_asks_for_a_new_one(desk):
    writer, other = agent(desk, 'read', 'preferences'), agent(desk, 'read', 'preferences')
    preview = lambda **changes: writer('memo.search_preferences_preview', project='default', changes=changes)  # noqa: E731
    apply = lambda seen, **changes: writer('memo.search_preferences_apply', project='default',  # noqa: E731
                                           changes=changes, basis=seen['basis'])
    limit, preset, excerpts = preview(paper_limit=5), preview(preset='locate'), preview(excerpts_per_paper=3)
    # Unrelated: another field set by another host, the global review days.
    change(other, use_recent_interests=True)
    save_weights(desk, review_days=90)
    assert apply(limit, paper_limit=5)['status'] == 'APPLIED'
    assert apply(preset, preset='locate')['status'] == 'APPLIED'
    # What it depended on: the same field set since, the weights a preset is set against.
    change(other, excerpts_per_paper=4)
    with pytest.raises(ValueError, match='PREVIEW_STALE:excerpts_per_paper'):
        apply(excerpts, excerpts_per_paper=3)
    unset = preview(preset=None)
    save_weights(desk, weights=preset_weights('compare'))
    with pytest.raises(ValueError, match='PREVIEW_STALE:preset'):
        apply(unset, preset=None)
    assert kept(desk) == {'paper_limit': 5, 'preset': 'locate', 'use_recent_interests': True, 'excerpts_per_paper': 4}


# -- undo, the settings page --

def test_an_undo_of_a_field_changed_since_writes_nothing_and_shows_both(desk):
    writer = agent(desk, 'read', 'preferences')
    first = change(writer, paper_limit=5)
    seen = desktop(desk, 'memo.search_preferences_preview', project='default', changes={'paper_limit': 6})
    desktop(desk, 'memo.search_preferences_apply', project='default', changes={'paper_limit': 6}, basis=seen['basis'])
    found = writer('memo.search_preferences_undo', project='default', change_id=first['change_id'])
    assert found['status'] == 'CONFLICT' and found['fields'] == [{'field': 'paper_limit', 'now': 6, 'undo_to': None}]
    assert kept(desk) == {'paper_limit': 6}
    assert writer('memo.search_preferences', project='default')['changes'][0]['by'] == {'desktop': True}


def test_weights_changed_on_the_settings_page_take_the_presets_place(desk):
    writer = agent(desk, 'read', 'preferences')
    change(writer, preset='locate', paper_limit=5)
    assert desk.ws.paper_reading.paper_search('default', QUERY)['preferences']['preset'] == 'locate'
    # The preset weighs paper searches only: research Q&A keeps the project's weights.
    assert desk.ws.weights.settings('default')['config']['weights'] == WEIGHTS
    save_weights(desk, 'default', review_days=90)  # not the weights: the preset stays
    assert kept(desk) == {'preset': 'locate', 'paper_limit': 5}
    save_weights(desk, 'default', weights=preset_weights('compare'))
    assert kept(desk) == {'paper_limit': 5} and values(writer)['preset'] == ('compare', 'ranking_weights')
    assert writer('memo.search_preferences', project='default')['changes'][0]['reason'] == 'weights_edited'
    # Given back to the global ones, the weights change as well: the preset gives way again.
    change(writer, preset='locate')
    save_weights(desk, 'default', inherit=True)
    assert kept(desk) == {'paper_limit': 5} and values(writer)['preset'] == ('balanced', 'ranking_weights')


# -- recent interests, the project's own switch --

@pytest.fixture
def asking(tmp_path):
    spec = importlib.util.spec_from_file_location('research_qa_example_for_preferences', EXAMPLE_FILE)
    example = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(example)
    library = tmp_path / 'library'
    library.mkdir()
    paper = library / 'k12.md'
    paper.write_text(example.PAPER, encoding='utf-8')
    ws = ResearchWorkspace(tmp_path / 'workspace', catalog=lambda: [dict(example.PROFILE)], model=example.ExampleModel(),
                           interest_get=lambda: False)

    def ask(project, request_id):
        thread = ws.thread_create(project)
        material = ws.index.add_library_file(project, path=paper, root=library, external_id='k12-' + project,
                                             expected_hash=hashlib.sha256(paper.read_bytes()).hexdigest(), title='K12',
                                             material_layer='cleaned')
        ws.attachments.configure(thread['id'], thread['revision'],
                                 {'artifact_ids': [material['id']], 'profile_ref': example.PROFILE['profile_ref']})
        ws.ask(thread['id'], example.QUESTION, request_id, artifact_ids=[material['id']])
        for future in list(ws.futures.values()):
            future.result(timeout=120)
    yield ws, ask
    ws.close()


def test_whether_questions_are_recorded_as_interests_is_each_projects_switch(asking):
    ws, ask = asking
    other = ws.project_save('Other')['id']
    seen = ws.call('memo.search_preferences_preview', {'project': 'default', 'changes': {'use_recent_interests': True}}, desktop=True)
    ws.call('memo.search_preferences_apply', {'project': 'default', 'changes': {'use_recent_interests': True},
                                              'basis': seen['basis']}, desktop=True)
    ask('default', 'question-0001')
    ask(other, 'question-0002')
    recorded = ws.interests('default')
    assert recorded['enabled'] and [i['label'] for i in recorded['items']] == ['How did temperature change the growth of strain K12?']
    assert ws.interests(other) == {'items': [], 'enabled': False}
    weighed = ws.index.search('temperature growth K12', 'default', record=False)['results'][0]['ranking']
    assert weighed['interest_bonus'] > 0
    shown = ws.call('memo.search_preferences', {'project': 'default'}, desktop=True)
    assert [i['label'] for i in shown['interests']['items']] == [i['label'] for i in recorded['items']]
    assert shown['values']['use_recent_interests']['source'] == 'project'
    # Switched off again: the questions recorded no longer weigh.
    seen = ws.call('memo.search_preferences_preview', {'project': 'default', 'changes': {'use_recent_interests': None}}, desktop=True)
    ws.call('memo.search_preferences_apply', {'project': 'default', 'changes': {'use_recent_interests': None},
                                              'basis': seen['basis']}, desktop=True)
    assert not ws.interests('default')['enabled']
    assert ws.index.search('temperature growth K12', 'default', record=False)['results'][0]['ranking']['interest_bonus'] == 0

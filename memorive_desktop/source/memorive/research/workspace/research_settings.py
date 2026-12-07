"""The "Research Chat & Connections" settings as one document (developer mode) and the normal mode's
presets, window only: memo.research_settings and memo.research_settings_save (all changes, or none).
Saved by the same code as the rest of the page (ResearchWorkspace.settings_save, DeveloperAPI): a
client without an id is made, one left out is deleted. Connections are changed in their own place.
"""
from memorive.research.workspace.developer_api import ACCESS_PRESETS, CLIENT_FIELDS

SCHEMA = 'MemoResearchSettings-v1'
CONVERSATION = ('profile_ref', 'context_chars', 'recent_messages', 'memory_enabled', 'use_recent_interests', 'default_project')
AGENT = ('agent', 'agent_profile_ref', 'custom_agents', 'desktop_agents')
UNSET = {'agent_profile_ref': None, 'custom_agents': [], 'desktop_agents': {}}  # kept only once they were set
ANSWER_PRESETS = ({'id': 'saving', 'context_chars': 16000, 'recent_messages': 4},
                  {'id': 'balanced', 'context_chars': 40000, 'recent_messages': 8},
                  {'id': 'thorough', 'context_chars': 64000, 'recent_messages': 16})


class ResearchSettings:
    def __init__(self, workspace):
        self.ws = workspace
        self.store = workspace.store
        self.developer = workspace.developer

    def _document(self):
        from copy import deepcopy
        settings, automation, clients = self.ws.settings(), self.developer.automation(), self.store.list('developer_client')
        return {
            'conversation': {k: settings[k] for k in CONVERSATION},
            'agent': {k: settings[k] if k in settings else deepcopy(UNSET.get(k)) for k in AGENT},
            'clients': [dict({k: c.get(k, '') for k in CLIENT_FIELDS}, id=c['id']) for c in clients],
            'automation': {k: automation[k] for k in ('enabled', 'max_queued')},
        }, {'settings': settings['revision'], 'interests': settings['use_recent_interests'], 'automation': automation['revision'], 'clients': {c['id']: c['revision'] for c in clients}}

    def read(self):
        from copy import deepcopy
        config, revision = self._document()
        return {'schema_version': SCHEMA, 'config': config, 'revision': revision,
                'presets': deepcopy({'answers': list(ANSWER_PRESETS), 'access': list(ACCESS_PRESETS)}),
                'names': {'projects': {p['id']: p['name'] for p in self.store.list('project')},
                          'connections': {c['id']: c['name'] for c in self.store.list('connection')}}}

    def save(self, config, revision):
        now, _ = self._document()
        if isinstance(config, dict) and 'agent' not in config:
            # COMPATIBILITY (兼容): the agent of earlier versions' settings is kept as it is; the page leaves it out.
            config = dict(config, agent=now['agent'])
        if not isinstance(config, dict) or set(config) != set(now) or not isinstance(config['clients'], list):
            raise ValueError('RESEARCH_SETTINGS_INVALID')
        for part in ('conversation', 'agent', 'automation'):
            if not isinstance(config[part], dict) or set(config[part]) != set(now[part]):
                raise ValueError('RESEARCH_SETTINGS_INVALID')
        for client in config['clients']:
            if not isinstance(client, dict) or set(client) | {'id', 'agent'} != {'id', *CLIENT_FIELDS} or not isinstance(client.get('id', ''), str):
                raise ValueError('RESEARCH_SETTINGS_INVALID')
        if config['conversation']['default_project'] not in [p['id'] for p in self.store.list('project')]:
            raise ValueError('PROJECT_NOT_FOUND')
        if not isinstance(config['agent']['agent'], str):
            raise ValueError('AGENT_INVALID')
        # Recent interests are kept in the settings service: a change of it elsewhere does not raise the revision of the rest.
        if now['conversation']['use_recent_interests'] != revision['interests']:
            raise ValueError('REVISION_CONFLICT')
        before = {c['id']: {k: c[k] for k in CLIENT_FIELDS} for c in now['clients']}
        kept = [c['id'] for c in config['clients'] if 'id' in c]
        if len(set(kept)) != len(kept):
            raise ValueError('RESEARCH_SETTINGS_INVALID')
        settings = {**config['conversation'], **config['agent']}
        checked = self.ws.checked_settings(settings) if settings != {**now['conversation'], **now['agent']} else None
        with self.store.tx() as db:
            for client in config['clients']:
                value, identity = {k: client[k] for k in CLIENT_FIELDS if k in client}, client.get('id')
                if identity is None or dict(before.get(identity, {}), **value) != before.get(identity):
                    self.developer.save(value, identity, revision['clients'].get(identity, 0), db=db)
            for identity, seen in revision['clients'].items():
                if identity not in kept:
                    self.developer.delete(identity, seen, db=db)
            if config['automation'] != now['automation']:
                self.developer.save_automation(config['automation'], revision['automation'], db=db)
            # Last: it also tells the settings service, which no rollback here would take back.
            if checked:
                self.ws.settings_save(settings, revision['settings'], db=db, checked=checked)
        return self.read()

    def call(self, method, params):
        return {'memo.research_settings': self.read, 'memo.research_settings_save': self.save}[method](**params)

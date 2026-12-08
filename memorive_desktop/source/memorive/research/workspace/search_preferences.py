"""A project's paper-search preferences (memo.search_preferences*): how many papers a paper search gives
(paper_limit) and how many excerpts of each (excerpts_per_paper), which ranking preset weighs them (preset, one of
research_policy.PRESETS), and whether the project's questions are kept as recent interests that weigh in its
searches (use_recent_interests, research_interests.py).

A project keeps only the fields set for it ('paper_search_preference', id the project; kept in files, file_kinds.py).
A field it does not keep is inherited, as it is when asked: paper_limit and excerpts_per_paper from DEFAULTS, the
preset from the project's ranking weights (ResearchPolicy, its own or the global ones it inherits; a preset when they
are one, else none), use_recent_interests from the workspace setting. A paper search's own paper_limit and
excerpts_per_paper come before all of these and are kept nowhere. effective() gives the values the desktop, Agents and
plugins show and search with. A preset here weighs paper searches only; research Q&A goes on by the project's ranking
weights. The interest switch holds for all of the project: what its questions record and what its searches weigh.

A change is previewed first: the values before and after and, for a query, what a paper search gives each way (by
words only; nothing is kept). It is applied with the basis the preview gave for each field: a field whose own or
inherited value changed since is not written (PREVIEW_STALE), one the preview did not depend on does not stop it.
Only the fields named are written; clients, folders, the ranking weights and the workspace settings are not touched.
Each change is kept ('paper_search_preference_change') and can be undone by the desktop or any client allowed to
change preferences: an undo of a field changed again since writes nothing and says what is there now (CONFLICT).
When the project's ranking weights change on the settings page, set as its own or given back to the global ones, the
preset is taken away in the same transaction (weights_saved).
"""
# As a module: research_policy imports the workspace package, which imports this module.
from memorive.research.ranking import research_policy as policy
from memorive.research.workspace.store import digest, now

METHODS = frozenset({'memo.search_preferences', 'memo.search_preferences_preview', 'memo.search_preferences_apply',
                     'memo.search_preferences_undo'})
KIND = 'paper_search_preference'
CHANGES = 'paper_search_preference_change'
FIELDS = ('paper_limit', 'excerpts_per_paper', 'preset', 'use_recent_interests')
DEFAULTS = {'paper_limit': 8, 'excerpts_per_paper': 2}
LIMITS = {'paper_limit': (1, 24), 'excerpts_per_paper': (1, 5)}
# Where an inherited field comes from.
INHERITED = {'paper_limit': 'default', 'excerpts_per_paper': 'default', 'preset': 'ranking_weights',
             'use_recent_interests': 'settings'}
RECENT = 10  # changes effective() lists


def preset_weights(preset_id):
    preset = next(p for p in policy.PRESETS if p['id'] == preset_id)
    return {key: share / 100 for key, share in zip(policy.WEIGHTS, preset['weights'])}


def preset_of(weights):
    """The preset these ranking weights are, or None."""
    return next((p['id'] for p in policy.PRESETS
                 if all(round(weights.get(key, 0) * 100) == share for key, share in zip(policy.WEIGHTS, p['weights']))), None)


def interests_on(store, project, otherwise, db=None):
    """Whether a project's questions are kept as interests and weigh in its searches: its own choice, or otherwise."""
    kept = (store.get(KIND, project, db=db) or {}).get('fields', {}) if project else {}
    return kept.get('use_recent_interests', otherwise)


def checked(changes):
    """The changes asked for, each field's new value or None (inherit again). A count may come as 5.0 (JSON)."""
    if not isinstance(changes, dict) or not changes or set(changes) - set(FIELDS):
        raise ValueError('PREFERENCE_CHANGES_INVALID')
    changes = {field: int(value) if field in LIMITS and type(value) is float and value.is_integer() else value
               for field, value in changes.items()}
    for field, value in changes.items():
        if value is None:
            continue
        if field in LIMITS and not (type(value) is int and LIMITS[field][0] <= value <= LIMITS[field][1]):
            raise ValueError('PREFERENCE_CHANGES_INVALID')
        if field == 'preset' and value not in {p['id'] for p in policy.PRESETS}:
            raise ValueError('PREFERENCE_CHANGES_INVALID')
        if field == 'use_recent_interests' and type(value) is not bool:
            raise ValueError('PREFERENCE_CHANGES_INVALID')
    return changes


class SearchPreferences:
    def __init__(self, workspace):
        self.ws = workspace
        self.store = workspace.store

    def call(self, method, p, *, by):
        """by: who changes them, {'client_id', 'name'} of an Agent or {'desktop': True}."""
        if method == 'memo.search_preferences':
            return self.read(**p)
        if method == 'memo.search_preferences_preview':
            return self.preview(**p)
        return {'memo.search_preferences_apply': self.apply, 'memo.search_preferences_undo': self.undo}[method](**p, by=by)

    # -- values --

    def _kept(self, project, db):
        return dict((self.store.get(KIND, project, db=db) or {}).get('fields', {}))

    def _inherited(self, project, db):
        weights = policy.ResearchPolicy(self.store).settings(project, db=db)['config']['weights']
        return {**DEFAULTS, 'preset': preset_of(weights), 'use_recent_interests': self.ws.settings()['use_recent_interests'],
                'weights': weights}

    def _values(self, kept, inherited):
        values = {field: {'value': kept[field], 'source': 'project', 'inherited': inherited[field]} if field in kept
                  else {'value': inherited[field], 'source': INHERITED[field], 'inherited': inherited[field]}
                  for field in FIELDS}
        weights = preset_weights(kept['preset']) if 'preset' in kept else inherited['weights']
        return values, {'value': weights, 'source': 'preset' if 'preset' in kept else 'ranking_weights'}

    def _basis(self, field, kept, inherited):
        """What a change of a field was previewed on: its own value and the one it inherits."""
        return digest([field, kept.get(field), inherited['weights'] if field == 'preset' else inherited[field]])

    def effective(self, project, db=None):
        """{revision, values: {field: {value, source, inherited}}, weights: {value, source}}: what a paper search of
        the project goes by, and where each value comes from (project, or what it inherits from)."""
        if db is None:
            with self.store.tx() as db:
                return self.effective(project, db)
        if not self.store.get('project', project, db=db):
            raise ValueError('PROJECT_NOT_FOUND')
        values, weights = self._values(self._kept(project, db), self._inherited(project, db))
        return {'project': project, 'revision': (self.store.get(KIND, project, db=db) or {}).get('revision', 0),
                'values': values, 'weights': weights}

    def ranking_config(self, project, values):
        """The ranking configuration of a paper search: the project's, weighed by the preset it chose."""
        config = policy.ResearchPolicy(self.store).settings(project)['config']
        if values['preset']['source'] == 'project':
            config = dict(config, weights=preset_weights(values['preset']['value']))
        return config

    # -- methods --

    def read(self, project):
        """The values now with where they come from, the presets, the project's recent interests and its last changes:
        where an Agent starts from to propose a change."""
        found = self.effective(project)
        found['presets'] = [{'id': p['id'], 'weights': preset_weights(p['id'])} for p in policy.PRESETS]
        found['interests'] = self.ws.interests(project)
        changes = sorted(self.store.list(CHANGES, project), key=lambda c: -c['preference_revision'])
        found['changes'] = [self._shown(c) for c in changes[:RECENT]]
        return found

    def preview(self, project, changes, query=None, artifact_ids=None):
        """The values before and after the changes and, for a query, the papers a paper search gives each way; the
        basis of each field to apply them with. Nothing is kept."""
        changes = checked(changes)
        with self.store.tx() as db:
            if not self.store.get('project', project, db=db):
                raise ValueError('PROJECT_NOT_FOUND')
            kept, inherited = self._kept(project, db), self._inherited(project, db)
        before, _ = self._values(kept, inherited)
        after, weights = self._values(_changed(kept, changes), inherited)
        found = {'project': project, 'saved': False,
                 'changes': {field: {'now': before[field], 'after': after[field]} for field in changes},
                 'weights_after': weights, 'basis': {field: self._basis(field, kept, inherited) for field in changes}}
        if query is not None:
            reading = self.ws.paper_reading
            found['search'] = {side: [{'paper_id': paper['paper_id'], 'title': paper['title'], 'excerpts': len(paper['excerpts'])}
                                      for paper in reading.paper_search(project, query, artifact_ids, values=values)['papers']]
                               for side, values in (('before', before), ('after', after))}
        return found

    def apply(self, project, changes, basis, *, by):
        """Writes the fields named, each as previewed (basis), and keeps the change."""
        changes = checked(changes)
        if not isinstance(basis, dict):
            raise ValueError('PREFERENCE_CHANGES_INVALID')
        with self.store.tx() as db:
            if not self.store.get('project', project, db=db):
                raise ValueError('PROJECT_NOT_FOUND')
            kept, inherited = self._kept(project, db), self._inherited(project, db)
            stale = sorted(field for field in changes if basis.get(field) != self._basis(field, kept, inherited))
            if stale:
                raise ValueError('PREVIEW_STALE:' + ','.join(stale))
            change = self._write(project, kept, _changed(kept, changes), by, db)
        return {'status': 'APPLIED' if change else 'UNCHANGED', 'change_id': change and change['id'],
                'preferences': self.effective(project)}

    def undo(self, project, change_id, *, by):
        """Sets back the fields of a change, each to what it was before it (a value or inheriting), unless it was
        changed again since: then nothing is written and the fields say what each is now and what it would go back to."""
        with self.store.tx() as db:
            change = self.store.get(CHANGES, change_id, db=db)
            if not change or change['of'] != project:
                raise ValueError('PREFERENCE_CHANGE_NOT_FOUND')
            kept = self._kept(project, db)
            moved = [{'field': field, 'now': kept.get(field), 'undo_to': step['before']}
                     for field, step in change['fields'].items() if kept.get(field) != step['after']]
            if moved:
                return {'status': 'CONFLICT', 'fields': moved, 'preferences': self.effective(project, db)}
            done = self._write(project, kept, _changed(kept, {f: s['before'] for f, s in change['fields'].items()}), by, db,
                               undoes=change_id)
        return {'status': 'UNDONE', 'change_id': done['id'], 'preferences': self.effective(project)}

    def weights_saved(self, project, weights_before, db):
        """The project's ranking weights were saved on the settings page, as its own or given back to the global ones:
        a preset it chose for paper searches gives way to them, when they changed."""
        kept = self._kept(project, db)
        weights = policy.ResearchPolicy(self.store).settings(project, db=db)['config']['weights']
        if 'preset' in kept and weights != weights_before:
            self._write(project, kept, _changed(kept, {'preset': None}), {'desktop': True}, db, reason='weights_edited')

    def _write(self, project, kept, fields, by, db, undoes=None, reason=None):
        steps = {field: {'before': kept.get(field), 'after': fields.get(field)}
                 for field in FIELDS if kept.get(field) != fields.get(field)}
        if not steps:
            return None
        row = self.store.put(KIND, project, project, {'fields': fields, 'changed_at': now(), 'by': by}, db=db)
        change = self.store.put(CHANGES, f"{project}:{row['revision']}", project,
                                {'of': project, 'fields': steps, 'by': by, 'at': now(), 'preference_revision': row['revision'],
                                 'undoes': undoes, 'reason': reason}, expected=0, db=db)
        self.store.event('PAPER_SEARCH_PREFERENCE_CHANGED', project,
                         {'revision': row['revision'], 'fields': sorted(steps), 'undoes': undoes}, db)
        return change

    @staticmethod
    def _shown(change):
        return {key: change[key] for key in ('id', 'fields', 'by', 'at', 'undoes', 'reason')}


def _changed(kept, changes):
    fields = dict(kept)
    for field, value in changes.items():
        if value is None:
            fields.pop(field, None)
        else:
            fields[field] = value
    return fields

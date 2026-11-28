"""Knowledge and background memory kept in files (DATA_FILES.md). Registered in file_kinds.py, so every Store.put of
these kinds writes the file before the commit and a rebuild makes the rows again from the files.

  KnowledgeFiles  kind 'feedback': projects/[P-…]/knowledge/[K-…] <title>.md, one file per entry, drafts, rejected
                  and retracted entries too (status says which). An entry a newer version replaced moves, unchanged,
                  to knowledge/history/. The header holds the row: id, revision, time of change and every field of its
                  body; the body under it is the entry written out for people, made again from the header on each
                  write (changes to it are not read back). The text of an accepted entry stays in
                  workspace/research_workspace/feedback_artifacts/, which the header names under 'note'.
  MemoryFiles     kind 'memory': projects/[P-…]/memory.jsonl (scope 'project') and global/memory.jsonl (scope 'user'),
                  one line per change. A forgotten memory (put with active False and no text) first has its text
                  emptied in every earlier line of every memory file, then gets its line; ledger/redactions.jsonl
                  notes the id, the time and the reason, never the text.

The note row an accepted entry made ('artifact', kind 'derived') and its excerpt are kept with the project's other
material (artifact_files.py) and come back with it.
"""
from __future__ import annotations

from pathlib import Path

from memorive.platform.language.text import choose
from memorive.platform.naming import display_title
from memorive.platform.records.datafiles import Entry
from memorive.platform.records.ids import label, pick_label
from memorive.platform.records.lines import append, current, erase, newer, read_lines, remove_file
from memorive.platform.records.notes import move_to_history, read_note, write_note
from memorive.research.workspace.store import now

SCHEMA = 1
USER = {'as': 'user', 'who': 'user'}


def _projects(files):
    """The project kind of the data folder: it names and finds the project folders."""
    return files.kinds['project']


def _project_folder(files, project):
    return _projects(files).folder(files, project, None)


def _project_of_folders(files):
    """{folder: project id} of the project folders there are."""
    return {folder: identity for identity, folder in _projects(files).known(files).items()}


# ---------------------------------------------------------------- knowledge

_HEADER_OWN = ('id', 'kind', 'schema', 'status', 'revision', 'updated', 'by', 'at', 'basis', 'replaces', 'note')


class KnowledgeFiles:
    @staticmethod
    def catalog_fields(entry):
        """Status, basis and replaces as the file's header shows them; the body calls them state, parents and
        predecessor."""
        body = entry.body
        return {'status': body.get('state'), 'basis': [{'ref': p['id']} for p in body.get('parents', [])],
                'replaces': body.get('predecessor')}

    kind = 'feedback'

    def write(self, files, entry):
        body = dict(entry.body)
        taken = set(body) & set(_HEADER_OWN)
        if taken:
            raise ValueError('KNOWLEDGE_FILE_FIELD_TAKEN:' + ','.join(sorted(taken)))
        folder = _project_folder(files, entry.project) / 'knowledge'
        path = _entry_file(folder, entry.id) or _new_entry_file(folder, entry.id, body.get('title'))
        shown = self.catalog_fields(entry)
        header = {'id': entry.id, 'kind': 'knowledge', 'schema': SCHEMA, 'status': shown['status'],
                  'revision': entry.revision, 'updated': entry.updated, 'by': _author(body), 'at': entry.updated,
                  'basis': shown['basis'], 'replaces': shown['replaces']}
        if body.get('artifact_id'):
            header['note'] = files.relative(_note_path(files, body['artifact_id']))
        header.update(sorted((k, v) for k, v in body.items() if k != 'state'))
        write_note(path, header, _readable(body))
        if body.get('superseded_by') and path.parent.name != 'history':
            path = move_to_history(path)  # the newer version's file was written first (research_ingest.review)
        return path

    def remove(self, files, entry):
        path = _entry_file(_project_folder(files, entry.project) / 'knowledge', entry.id)
        if path is not None:
            remove_file(path)

    def read(self, files):
        for folder, project in sorted(_project_of_folders(files).items()):
            for place in (folder / 'knowledge', folder / 'knowledge' / 'history'):
                if not place.is_dir():
                    continue
                for path in sorted(place.glob('*.md')):
                    try:
                        header = read_note(path).header
                        if header.get('kind') != 'knowledge' or not isinstance(header.get('revision'), int) \
                                or not isinstance(header.get('updated'), str) or not isinstance(header.get('status'), str):
                            raise ValueError('KNOWLEDGE_FILE_INVALID')
                    except (OSError, UnicodeError, ValueError) as error:
                        files.problem(f'{error}:{files.relative(path)}')
                        continue
                    if newer(header):  # shown as it is; this version does not write over it (write_note)
                        files.problem(f'KNOWLEDGE_SCHEMA_NEWER:{files.relative(path)}')
                    body = {k: v for k, v in header.items() if k not in _HEADER_OWN}
                    body['state'] = header['status']
                    yield Entry('feedback', header['id'], project, body, header['revision'], header['updated']), path


def _note_path(files, artifact_id):
    return files.path_for('WORKSPACE') / 'research_workspace' / 'feedback_artifacts' / (artifact_id + '.md')


def _author(body):
    return {'as': 'agent', 'who': 'agent'} if body.get('origin') == 'external_agent' else dict(USER)


def _readable(body):
    language = body.get('language_context') or 'en-US'

    def part(zh, en, ja, text):
        return '## ' + choose(language, zh, en, ja) + '\n\n' + (text or '') + '\n\n'

    return ('# ' + (body.get('title') or '') + '\n\n' + (body.get('claim') or '') + '\n\n'
            + part('适用范围', 'Scope', '適用範囲', body.get('scope'))
            + part('局限', 'Limitations', '限界', body.get('limitations')))


def _entry_file(folder, identity):
    """The file of an entry in knowledge/ or knowledge/history/, by the labels its id can have."""
    tags = tuple('[' + label('K', identity, n) + '] ' for n in (4, 6, 8)) + tuple('[' + label('K', identity, n) + '].md' for n in (4, 6, 8))
    for place in (folder, folder / 'history'):
        if not place.is_dir():
            continue
        for path in place.iterdir():
            if path.suffix == '.md' and path.name.startswith(tags):
                try:
                    if read_note(path).header.get('id') == identity:
                        return path
                except (OSError, UnicodeError, ValueError):
                    continue
    return None


def _new_entry_file(folder, identity, title):
    taken = set()
    for place in (folder, folder / 'history'):
        if place.is_dir():
            taken |= {p.name[1:p.name.index(']')] for p in place.iterdir() if p.name.startswith('[') and ']' in p.name}
    tag = pick_label('K', identity, frozenset(taken))
    shown = display_title(title) if isinstance(title, str) and title.strip() else ''
    return folder / (f'[{tag}] {shown}.md' if shown else f'[{tag}].md')


# ---------------------------------------------------------------- memory

_LINE_OWN = ('id', 'kind', 'schema', 'revision', 'updated', 'by', 'at', 'basis', 'replaces', 'memory_kind', 'deleted')


class MemoryFiles:
    kind = 'memory'

    def write(self, files, entry):
        body = dict(entry.body)
        taken = (set(body) - {'kind'}) & set(_LINE_OWN)
        if taken:
            raise ValueError('MEMORY_FILE_FIELD_TAKEN:' + ','.join(sorted(taken)))
        path = self._file(files, body.get('scope'), entry.project)
        line = {k: v for k, v in body.items() if k != 'kind'}
        line.update(id=entry.id, kind='memory', schema=SCHEMA, revision=entry.revision, updated=entry.updated,
                    at=entry.updated, by=dict(USER), basis=[], replaces=None, memory_kind=body.get('kind'))
        if body.get('active') or body.get('text'):
            append(path, line)
        # Forgotten: the text leaves every earlier line, and in this memory's own file in the same rewrite that adds
        # the forgetting, so a stop in between never leaves an active memory without its text.
        elif _erase(files, entry.id, then=line, then_in=path):
            append(files.path_for('LEDGER') / 'redactions.jsonl', {
                'id': entry.id, 'kind': 'redaction', 'schema': SCHEMA, 'at': now(), 'by': dict(USER),
                'record_kind': 'memory', 'reason': 'forgotten'})
        return path

    def remove(self, files, entry):
        _erase(files, entry.id)
        held = self._file(files, (entry.body or {}).get('scope'), entry.project) if entry.body else None
        for path in [held] if held else _memory_paths(files):
            if any(r['id'] == entry.id for r in read_lines(path).records):
                append(path, {'id': entry.id, 'kind': 'memory', 'schema': SCHEMA, 'revision': entry.revision,
                              'updated': entry.updated, 'at': entry.updated, 'project': entry.project, 'deleted': True})

    def read(self, files):
        found = {}
        projects = _project_of_folders(files)
        for path in _memory_paths(files):
            lines = read_lines(path)
            for problem in lines.problems:
                files.problem(f'{problem}:{files.relative(path)}')
            for identity, line in current(lines.records).items():
                if line.get('kind') != 'memory' or not isinstance(line.get('revision'), int) \
                        or not isinstance(line.get('updated'), str):
                    files.problem(f'MEMORY_LINE_INVALID:{identity}:{files.relative(path)}')
                    continue
                held = found.get(identity)
                if held is None or held[0]['revision'] <= line['revision']:
                    found[identity] = (line, path)
        for identity, (line, path) in found.items():
            if line.get('deleted'):  # a deletion the files state: the start deletes the row too
                yield Entry('memory', identity, line.get('project') or projects.get(path.parent) or '', None,
                            line['revision'], line['updated']), path
                continue
            body = {k: v for k, v in line.items() if k not in _LINE_OWN}
            if line.get('memory_kind') is not None:
                body['kind'] = line['memory_kind']
            project = body.get('project') or projects.get(path.parent) or ''
            yield Entry('memory', identity, project, body, line['revision'], line['updated']), path

    def _file(self, files, scope, project):
        if scope == 'user':
            return files.path_for('GLOBAL') / 'memory.jsonl'
        return _project_folder(files, project) / 'memory.jsonl'


def _memory_paths(files):
    paths = [files.path_for('GLOBAL') / 'memory.jsonl']
    paths += [folder / 'memory.jsonl' for folder in sorted(_project_of_folders(files))]
    return [p for p in paths if p.is_file()]


def _erase(files, identity, *, then=None, then_in=None):
    """Empty the text of a memory in every line of every memory file; how many lines changed. then: a line added
    to the file then_in, which comes last, in the same rewrite that empties its earlier lines (appended when it
    has none with text)."""
    def same(path):
        return then_in is not None and path.resolve(strict=False) == then_in.resolve(strict=False)
    changed = 0
    for path in [p for p in _memory_paths(files) if not same(p)] + ([then_in] if then_in is not None else []):
        last = same(path)
        if any(r['id'] == identity and r.get('text') for r in read_lines(path).records):
            changed += erase(path, identity, ['text'], then=then if last else None)
        elif last:
            append(path, then)
    return changed

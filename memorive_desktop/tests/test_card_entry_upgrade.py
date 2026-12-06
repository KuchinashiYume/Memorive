"""A data folder of v2.10 opened by v3.00: two cards of the sample paper made by jobs before card versions were kept, a
project holding the older card and the paper's text as v2.10 added them (the material keeps no job), and an Agent
registered for the project. The first start registers the cards from the jobs' products (product_controller.py); the
Agent reads the project's card by its entries and still searches and reads evidence as before; two rebuilds from the
files (rebuild.py) give the same index; a second start registers nothing again and the Agent reads what it read after
the first. Card versions are written in the data folder; the note that the registration ran is in the desktop's state
folder (DATA_FILES.md). No model is asked.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

from memorive.desktop.service.control_store import ControlStore
from memorive.documents.library import LibraryProductController
from memorive.documents.library.card_versions import FOLDER, CardVersions
from memorive.platform.folders.policy import ProfileFolderManager
from memorive.research.workspace.card_entry_index import NAMES
from memorive.research.workspace.rebuild import run, structure
from memorive.research.workspace.service import ResearchWorkspace
from tests.card_entries_samples import FIRST_AGENT_TASK as TASK, SAMPLES, SOURCE_SHA256 as SOURCE
from tests.test_card_entry_versions import CHUNKS_BYTES, CONTRACTS, sha

LAYERS = {'card': 'cards/a.md', 'cleaned': 'paper.md', 'original': 'paper.raw.md'}  # the older card: job-a's


class Data:
    """The desktop's state folder; its profile folder is the data root."""

    def __init__(self, state: Path):
        self.state, self.data, self.rows = state, state / 'profile', []
        self.folders = ProfileFolderManager(self.data)
        self.versions = CardVersions(self.folders.path_for('LIBRARY') / FOLDER)

    def job(self, job: str, card: str, *, day: int) -> None:
        """A card job of v2.10: its card and chunks among its products, as the library's provider lists them."""
        folder = self.data / 'core_jobs' / job / 'artifacts'
        folder.mkdir(parents=True)
        for kind, (name, data) in {'CORE_CARD': ('Card.md', (SAMPLES / card).read_bytes()),
                                   'CORE_CHUNKS': ('Chunks.jsonl', CHUNKS_BYTES)}.items():
            (folder / name).write_bytes(data)
            self.rows.append({
                'artifact_id': 'core-product-' + hashlib.sha256(f'{job}{kind}'.encode()).hexdigest()[:24],
                'job_id': job, 'artifact_kind': kind, 'kind': kind, 'display_name': f'paper · {name}',
                'content_sha256': sha(data), 'private_path': str(folder / name), 'artifact_root': str(folder),
                'source_private_path': str(folder / 'paper.pdf'), 'source_root': str(folder),
                'source_content_sha256': SOURCE, 'source_file_name': 'paper.pdf',
                'updated_at': f'2026-12-{day:02d}T00:00:00Z'})

    def workspace(self) -> ResearchWorkspace:
        return ResearchWorkspace(self.folders.path_for('WORKSPACE') / 'research_workspace', catalog=lambda: [])

    def project_and_agent(self) -> tuple[str, str]:
        """A project with the older card and the paper's text, added as v2.10 added library files, and its Agent."""
        ws = self.workspace()
        try:
            project = ws.project_save('Upgraded')['id']
            for layer, name in LAYERS.items():
                path = SAMPLES / name
                ws.index.add_library_file(
                    project, path=path, root=SAMPLES, external_id=f'{layer}:{name}', material_layer=layer,
                    expected_hash=hashlib.sha256(path.read_bytes()).hexdigest(), title=f'paper · {layer}',
                    document_id='doc_' + SOURCE.lower(), source_content_hash=SOURCE)
            client = ws.developer.save({'name': 'Agent', 'enabled': True, 'projects': [project],
                                        'connection_ids': [], 'scopes': ['read']})['id']
        finally:
            ws.close()
        return project, client

    def start(self):
        """A start of the program: the library as product_api.py builds it, and its first-start registration."""
        library = LibraryProductController(
            service=None, control_store=ControlStore(self.state / 'ui'), contract_root=CONTRACTS,
            fixture_root=self.state / 'unused', state_root=self.state / 'library', include_synthetic_projection=False,
            core_artifact_provider=lambda: self.rows, card_versions=self.versions,
            job_folder=lambda job: self.data / 'core_jobs' / job)
        registering = library.start_card_version_registration()
        if registering is not None:
            registering.join()
        return registering

    def files(self) -> dict:
        return {p.relative_to(self.state).as_posix(): p.read_bytes() for p in sorted(self.state.rglob('*')) if p.is_file()}

    def index(self) -> dict:
        """The card entry index, every row in order, and what structure() says a rebuild keeps."""
        database = self.folders.path_for('WORKSPACE') / 'research_workspace' / 'research_workspace_v1.sqlite3'
        db = sqlite3.connect(database.resolve().as_uri() + '?mode=ro', uri=True)
        try:
            tables = {name: db.execute(f'SELECT * FROM {name} ORDER BY 1, 2, 3').fetchall() for name in NAMES}
        finally:
            db.close()
        return {'tables': tables, 'structure': structure(self.data)}


def reads(data: Data, project: str, client: str) -> list:
    """What the Agent reads: a search and its first evidence, as v2.10 served them, then the paper by its card: every
    entry the project's version holds and every place each entry's anchors name in the paper."""
    ws = data.workspace()
    try:
        answers = []

        def call(method, **params):
            answers.append([method, params, ws.developer.call(client, method, params)])
            return answers[-1][2]

        found = call('memo.search', project=project, query=TASK['entry']['value'])
        call('memo.read_evidence', project=project, evidence_id=found['results'][0]['id'])
        paper = next(p for p in call('memo.paper_search', project=project, query=TASK['entry']['value'])['papers']
                     if p['source_sha256'] == SOURCE)
        listed = call('memo.card_entries', project=project, paper_id=paper['paper_id'])
        for entry in listed['entries']:
            ref = dict(project=project, paper_id=paper['paper_id'], card_version_id=listed['card_version_id'],
                       entry_id=entry['entry_id'])
            for anchor in call('memo.read_card_entry', **ref)['anchors']:
                call('memo.read_entry_evidence', **ref, anchor_id=anchor['anchor_id'])
        return answers
    finally:
        ws.close()


def test_v2_10_data_is_upgraded_rebuilt_twice_and_started_again(tmp_path):
    data = Data(tmp_path / 'state')
    data.job('job-a', 'cards/a.md', day=1)
    data.job('job-b', 'cards/b.md', day=3)
    project, client = data.project_and_agent()
    before = data.files()

    # The first start registers both cards, oldest first; the paper's current card is the later one.
    assert data.start() is not None
    listed = data.versions.list_versions(SOURCE)
    first, second = listed['versions']
    assert [(v['revision'], v['job_id']) for v in (first, second)] == [(1, 'job-a'), (2, 'job-b')]
    assert listed['current']['card_version_id'] == second['card_version_id']
    # The project holds the older card: the Agent reads that version, by its card's hash, and every entry of it.
    after_start = reads(data, project, client)
    entries = next(answer for method, _, answer in after_start if method == 'memo.card_entries')
    assert (entries['card_version_id'], entries['current_state']) == (first['card_version_id'], 'available')
    assert entries['entries'] and [e['entry_id'] for e in entries['entries']] == [
        e['entry_id'] for e in data.versions.read_version(SOURCE, first['card_version_id'])['entries']]
    evidence = [answer for method, _, answer in after_start if method == 'memo.read_entry_evidence']
    assert evidence and any(answer['locations'] for answer in evidence)
    versions = {k: v for k, v in data.files().items() if f'/{FOLDER}/' in f'/{k}'}

    # Rebuilt twice from the files, the index is the same row for row, and the Agent reads the same.
    rebuilt = []
    for _ in range(2):
        assert run(data.data)['card_entries'] == {'unavailable': {}}
        rebuilt.append(data.index())
    assert rebuilt[0] == rebuilt[1] and all(rebuilt[0]['tables'].values())
    assert reads(data, project, client) == after_start

    # A second start registers nothing again: the card versions are as the first start wrote them.
    assert data.start() is None
    assert {k: v for k, v in data.files().items() if f'/{FOLDER}/' in f'/{k}'} == versions
    assert data.index() == rebuilt[1]
    assert reads(data, project, client) == after_start

    # The card versions are in the data folder. Outside it only the desktop's own state changed (library/ and ui/,
    # which v2.10 writes too), and of that only the note that the registration ran is about card versions.
    assert all(k.startswith(f'profile/library/{FOLDER}/') for k in versions)
    outside = {k for k, v in data.files().items() if before.get(k) != v and not k.startswith('profile/')}
    assert {k.split('/')[0] for k in outside} <= {'library', 'ui'}
    assert {k for k in outside if FOLDER in k} == {'library/card_versions_registered_v1.json'}
    assert json.loads((tmp_path / 'state/library/card_versions_registered_v1.json').read_text(encoding='utf-8'))[
        'registered'] == 2

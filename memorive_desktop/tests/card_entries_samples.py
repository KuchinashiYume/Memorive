"""The sample paper, cards and card versions of tests/samples/card_entries (its README says what each is for), for
the tests of card entries, card versions, locating entries in a paper and the field index.

FIRST_AGENT_TASK is first_agent_task.json: the first task an Agent does on the sample paper, with what it should find
and where it should stop, with the card and the paper granted and with only the card.

card_versions(root) lays the two sample versions out as the library keeps them: root/<source hash>/paper.json and,
under v/, <card_version_id>.json with the card's bytes as <card_version_id>.card.md. The repository keeps them
under short names (card_versions/paper.json, version-1.json, version-2.json): with two hashes in it, the library's
path is too long for Git on Windows in a deep checkout.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

SAMPLES = Path(__file__).resolve().parent / 'samples' / 'card_entries'
EXPECTED = json.loads((SAMPLES / 'expected.json').read_text(encoding='utf-8'))
# As a job records it: upper case. Only the folder name is in lower case.
SOURCE_SHA256 = hashlib.sha256((SAMPLES / EXPECTED['paper']['source_file']).read_bytes()).hexdigest().upper()
FIRST_AGENT_TASK = json.loads((SAMPLES / 'first_agent_task.json').read_text(encoding='utf-8'))


def chunk_rows():
    """The sample paper's passages, in file order."""
    return [json.loads(line) for line in
            (SAMPLES / EXPECTED['paper']['chunks_file']).read_text(encoding='utf-8').splitlines() if line.strip()]


def card_versions(root):
    """Writes the sample versions under root as the library's card_versions folder and returns root."""
    root = Path(root)
    folder = root / SOURCE_SHA256.lower()
    (folder / 'v').mkdir(parents=True, exist_ok=True)
    (folder / 'paper.json').write_bytes((SAMPLES / 'card_versions' / 'paper.json').read_bytes())
    for card_name, revision, _job in EXPECTED['versions']['revisions']:
        raw = (SAMPLES / 'card_versions' / f'version-{revision}.json').read_bytes()
        version_id = json.loads(raw)['card_version_id']
        (folder / 'v' / f'{version_id}.json').write_bytes(raw)
        (folder / 'v' / f'{version_id}.card.md').write_bytes((SAMPLES / card_name).read_bytes())
    return root

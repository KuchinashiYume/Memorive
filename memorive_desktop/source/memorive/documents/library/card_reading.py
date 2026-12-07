"""The card of a paper for the library's card view (library.card_view), the paper's PDF for showing one of its
pages there (library.card_source), and one entry of an older card version of the paper with its passages
(library.card_version_entry): what a note kept beside an entry that the card made again no longer has opens
(research/workspace/entry_notes.py). The card and the chunks are the files of the job that made the card, read
through the library controller, which checks each against the hash the job recorded; the view is
documents/card_distillation/reading.card_view, the same an Agent's card text is made from. The view names the card
version the card is (card_versions.py), None while it is no version yet, and the paper's source hash, so the page can
keep a note beside an entry. Nothing is written.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

from memorive.documents.card_distillation.reading import card_view, entry_sources, places
from memorive.documents.library.card_versions import card_version_id as version_id_of
from memorive.documents.library.product_controller import LibraryProductError

# What the view can show of a paper's own file: a PDF's pages; another kind of file only its passages.
PAGE_SUFFIXES = {'.pdf'}


def view(library, artifact_id):
    """artifact_id: the paper's row in the library or one of its files."""
    entry = library._reachable_core_entry(artifact_id)
    # Without the chunks the card still shows, its places as the card wrote them (the view says so: chunks_known).
    files = library.core_job_files(entry['job_id'], {'CORE_CARD'}, optional={'CORE_CHUNKS'})
    cards = [f for f in files if f[1]['artifact_kind'] == 'CORE_CARD']
    receipt = {'schema_version': 'LibraryCardView-v1', 'artifact_id': str(artifact_id),
               'pages': Path(str(entry['row'].get('source_file_name') or '')).suffix.casefold() in PAGE_SUFFIXES}
    # A version a person made the paper's current card (an Agent's card adopted, one restored) shows in its place.
    from memorive.documents.library.card_current import shown_instead
    chosen = shown_instead(library, entry, bool(cards))
    if chosen is not None:
        return {**receipt, **chosen}
    if not cards:
        return {**receipt, 'status': 'NO_CARD'}
    card_id, record, _path, card = cards[0]
    shown = card_view(card, places(_rows(f for f in files if f[1]['artifact_kind'] == 'CORE_CHUNKS'), with_text=True))
    if shown is None:
        return {**receipt, 'status': 'CARD_UNREADABLE', 'card_artifact_id': card_id}
    return {**receipt, 'status': 'PASS', 'card_artifact_id': card_id, 'source_sha256': record['source_content_sha256'],
            'card_version_id': _version_of(library, record), 'view': shown}


def source(library, artifact_id):
    """The paper's own PDF, checked against its recorded hash, for drawing one page beside a passage."""
    path, data = library.read_core_entry_file(library._reachable_core_entry(artifact_id), root_field='source_root',
                                              path_field='source_private_path', sha256_field='source_content_sha256',
                                              error_scope='SOURCE')
    if path.suffix.casefold() not in PAGE_SUFFIXES:
        raise LibraryProductError('LIBRARY_CARD_SOURCE_NOT_PAGED')
    return {'schema_version': 'LibraryCardSource-v1', 'artifact_id': str(artifact_id), 'status': 'PASS',
            'mime_type': 'application/pdf', 'data_base64': base64.b64encode(data).decode('ascii')}


def version_entry(library, artifact_id, card_version_id, entry_id):
    """One entry of a card version of the paper artifact_id is of, as that version kept it, with the places of its
    anchors in the passages the version was made from: the chunks of the job that made it, checked against the hash
    the version recorded. When they cannot be read (the job was removed), the places are the card's own words and
    chunks_known says so. CARD_VERSION_NOT_FOUND for a version the paper does not list, CARD_ENTRY_NOT_FOUND for an
    entry the version does not have."""
    entry = library._reachable_core_entry(artifact_id)
    record = library.read_card_version(entry['source_content_sha256'], card_version_id)
    found = next((e for e in record['entries'] if e['entry_id'] == entry_id), None)
    if found is None:
        raise LibraryProductError('CARD_ENTRY_NOT_FOUND')
    chunks = record.get('chunks_ref')
    kept = [f for f in library.core_job_files(str(chunks['job_id']), (), optional={'CORE_CHUNKS'})
            if f[1]['content_sha256'].upper() == str(chunks['sha256']).upper()] if chunks else []
    known = places(_rows(kept), with_text=True)
    sources, passages = entry_sources(found['anchors'], known)
    return {'schema_version': 'LibraryCardVersionEntry-v1', 'status': 'PASS', 'artifact_id': str(artifact_id),
            'card_version_id': record['card_version_id'], 'entry_id': entry_id, 'field_path': found['field_path'],
            'kind': found['kind'], 'raw_value': found['raw_value'], 'sources': sources, 'passages': passages,
            'chunks_known': bool(known),
            'pages': Path(str(entry['row'].get('source_file_name') or '')).suffix.casefold() in PAGE_SUFFIXES}


def _rows(files):
    """The rows of chunk files (Chunks.jsonl), a line that is no JSON left out."""
    rows = []
    for _id, _record, _path, raw in files:
        for line in raw.decode('utf-8-sig', errors='replace').splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    return rows


def _version_of(library, record):
    """The card version the card of a job's record is (card_versions.py: its id is of the card reference the job's
    delivery wrote), or None while it is not registered or cannot be read as registered."""
    version_id = version_id_of({'source_sha256': record['source_content_sha256'], 'job_id': record['job_id'],
                                  'artifact_id': 'core-card', 'sha256': record['content_sha256']})
    try:
        library.read_card_version(record['source_content_sha256'], version_id)
    except LibraryProductError:
        return None
    return version_id

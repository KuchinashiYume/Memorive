"""The card of a paper for the library's card view (library.card_view) and the paper's PDF for showing one of its
pages there (library.card_source). The card and the chunks are the files of the job that made the card, read
through the library controller, which checks each against the hash the job recorded; the view is
documents/card_distillation/reading.card_view, the same an Agent's card text is made from. Nothing is written.
"""
from __future__ import annotations

import base64
import json
from pathlib import Path

from memorive.documents.card_distillation.reading import card_view, places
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
    if not cards:
        return {**receipt, 'status': 'NO_CARD'}
    card_id, _record, _path, card = cards[0]
    rows = []
    for _id, _record, _path, raw in (f for f in files if f[1]['artifact_kind'] == 'CORE_CHUNKS'):
        for line in raw.decode('utf-8-sig', errors='replace').splitlines():
            try:
                rows.append(json.loads(line))
            except ValueError:
                continue
    shown = card_view(card, places(rows, with_text=True))
    if shown is None:
        return {**receipt, 'status': 'CARD_UNREADABLE', 'card_artifact_id': card_id}
    return {**receipt, 'status': 'PASS', 'card_artifact_id': card_id, 'view': shown}


def source(library, artifact_id):
    """The paper's own PDF, checked against its recorded hash, for drawing one page beside a passage."""
    path, data = library.read_core_entry_file(library._reachable_core_entry(artifact_id), root_field='source_root',
                                              path_field='source_private_path', sha256_field='source_content_sha256',
                                              error_scope='SOURCE')
    if path.suffix.casefold() not in PAGE_SUFFIXES:
        raise LibraryProductError('LIBRARY_CARD_SOURCE_NOT_PAGED')
    return {'schema_version': 'LibraryCardSource-v1', 'artifact_id': str(artifact_id), 'status': 'PASS',
            'mime_type': 'application/pdf', 'data_base64': base64.b64encode(data).decode('ascii')}

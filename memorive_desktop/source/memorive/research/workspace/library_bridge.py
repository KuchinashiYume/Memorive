"""Adds a processed paper's library files (card, analysis, original, cleaned text) to a project's search
index, and builds the project's card entry index again (card_entry_index.py; a build that fails is logged and the
files stay added). The files come from the library
controller (documents/library/product_controller.py: core_artifacts, resolve_core_private_artifact); no folder is
scanned. An Agent's card a person adopts in the library goes into the project of its draft (card_drafts.py adopted).
"""
from pathlib import Path

# The products offered as research material, and what each is called in the index.
MATERIAL_LAYERS = {'CORE_CARD': 'card', 'CORE_ANALYSIS': 'analysis', 'CORE_RAW_DOCUMENT': 'original',
                   'CORE_CLEAN_DOCUMENT': 'cleaned'}
READABLE_SUFFIXES = {'.md', '.txt', '.pdf', '.json'}
MAX_FILES_PER_ADD = 32


def bind(workspace, library):
    def offered_files():
        return {artifact_id: record for artifact_id, record in library.core_artifacts().items()
                if record['artifact_kind'] in MATERIAL_LAYERS
                and Path(record['private_path']).suffix.lower() in READABLE_SUFFIXES}

    def library_list():
        items = [{'id': artifact_id, 'title': record['row']['display_name'], 'kind': record['artifact_kind'],
                  'content_hash': record['content_sha256'], 'state': record['row']['status'],
                  'document_id': 'doc_' + document_hash(record)}
                 for artifact_id, record in offered_files().items()]
        return {'items': items, 'source': 'EXISTING_Core_BOUND_ARTIFACTS'}

    def library_add(project, artifacts):
        """Add the chosen files. Each choice names a file id and the content hash shown in the list."""
        if not isinstance(artifacts, list) or not 1 <= len(artifacts) <= MAX_FILES_PER_ADD:
            raise ValueError('LIBRARY_SELECTION_REQUIRED')
        offered = offered_files()
        selected = []
        for choice in artifacts:
            artifact_id = choice['id']
            record = offered.get(artifact_id)
            # The file changed or went away after the list was shown: the user chooses again.
            if record is None or choice.get('content_hash') != record['content_sha256']:
                raise ValueError('LIBRARY_SELECTION_STALE')
            selected.append((artifact_id, record, library.resolve_core_private_artifact(artifact_id)))

        return add_files(workspace, project, selected, selection='EXPLICIT_DESKTOP_USER')

    workspace.library_list = library_list
    workspace.library_add = library_add
    library.card_adopted = lambda record: workspace.card_drafts.adopted(record, library.card_versions)


def add_files(workspace, project, selected, *, selection):
    """Index the selected library products and build the project's card entry index."""
    added, failures = [], []
    for artifact_id, record, path in selected:
        try:
            source_hash = document_hash(record)
            row = workspace.index.add_library_file(
                project, path=path, root=record['artifact_root'], external_id=artifact_id,
                expected_hash=record['content_sha256'], title=record['row']['display_name'],
                document_id='doc_' + source_hash, source_content_hash=source_hash,
                material_layer=MATERIAL_LAYERS[record['artifact_kind']],
                structure_bundle=page_layout(record, path), job_id=record['job_id'], selection=selection)
        except (ValueError, OSError) as exc:
            failures.append({'id': artifact_id, 'code': str(exc)[:120]})
            continue
        added.append({'id': row['id'], 'title': row['title']})
    if added:  # the project's card entries and where they stand in its text (card_entry_index.py)
        from memorive.research.workspace.card_entry_index import CardEntryIndex, built
        built(CardEntryIndex(workspace), project, 'library_add')
    return {'status': 'PARTIAL' if failures else 'PASS', 'indexed': len(added), 'items': added,
            'failures': failures}


def document_hash(record):
    """The hash of the paper a file was made from; it groups a paper's files into one document."""
    return record.get('source_content_sha256', record['content_sha256'])


def page_layout(record, path):
    """The page layout saved next to an original document; the index uses it to cite pages."""
    folder = Path(path).parent / 'structure'
    if record['artifact_kind'] == 'CORE_RAW_DOCUMENT' and (folder / 'bundle.json').is_file():
        return folder
    return None

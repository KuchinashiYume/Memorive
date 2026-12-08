"""A person's read confirmation, bound to every file of a paper's current run. Receipts never admit a
card or enter the artifact registry; earlier versions and the source language are left as they are.

What has to be opened before the run can be confirmed follows the plan the run's task was frozen with
(documents/workflow/contracts.py REVIEW_ARTIFACTS): the card for a basic card, the card and the analysis for the
full plan and for every task from before plans existed. A plan this version cannot read is never confirmed, nor
is a task none of whose products can be shown. Before a confirmation the files are looked for again: the library
list keeps what it saw of a job until the job changes.

An analysis asked of a card later (documents/workflow/card_analysis.py) is reviewed on its own: opening and
confirming that version (its task and its hash) is kept apart from the paper's receipt, under "subjects" in the same
state file. It never confirms the card, the card's confirmation never covers it, and two analyses with the same text
are two versions. Earlier programs read the file as before and leave "subjects" alone.

A card an Agent handed back (agent_cards.py) is a card version of its own, admitted with nothing recorded here; a
person adopts it by opening and confirming that version (its paper, its id and its card's hash), also under
"subjects", and confirming makes it the paper's current card (card_versions.py set_current; card_current.py takes it
into its project). Only versions registered from an Agent's draft are reviewed this way.
"""
from copy import deepcopy
import hashlib
import json
import os
import threading
import uuid

from memorive.documents.workflow.contracts import REVIEW_ARTIFACTS

# The library kind of each file a person reads to review a run.
_KINDS = {'core-card': 'CORE_CARD', 'core-analysis': 'CORE_ANALYSIS'}


def _review_kinds(entry):
    """The kinds of the files to open before a run is confirmed, from the plan its task ran (the library row's
    processing.plan, documents/workflow/outcome.py). A row without that record (its task from before plans, or
    a projection that does not carry it) needs the card and the analysis, as always; a plan this version cannot
    read gives None."""
    processing = (entry.get('row') or {}).get('processing')
    if not isinstance(processing, dict):
        return {'CORE_CARD', 'CORE_ANALYSIS'}
    plan = processing.get('plan')
    if not isinstance(plan, dict) or plan.get('kind') not in REVIEW_ARTIFACTS:
        return None
    return {_KINDS[artifact_id] for artifact_id in REVIEW_ARTIFACTS[plan['kind']]}


def _held_and_gone(entry):
    """An original kept in Zotero or Obsidian that is not there as processed (storage/external.py): the card
    and analysis can still be opened and confirmed; only going back to the original is not possible.
    """
    return bool(entry.get('source_held_by')) and not entry.get('source_file_exists', True)


class PaperReview:
    def __init__(self, library):
        self.library = library
        self.path = library.state_root / 'paper_review_state.json'
        self.lock = threading.RLock()
        self._compared = {}  # paper and version: when its files had been written when they were last compared

    def _load(self):
        if not self.path.exists():
            return {'schema_version':'DesktopPaperReviewState-v1','versions':{}}
        value = json.loads(self.path.read_text(encoding='utf-8'))
        if (value.get('schema_version') != 'DesktopPaperReviewState-v1' or not isinstance(value.get('versions'), dict)
                or not isinstance(value.get('subjects', {}), dict)):
            raise ValueError('PAPER_REVIEW_STATE_INVALID')
        return value

    def _write(self, state):
        temporary = self.path.with_suffix('.' + uuid.uuid4().hex + '.tmp')
        with temporary.open('x', encoding='utf-8') as stream:
            json.dump(state, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, self.path)

    def _children(self, logical):
        """The files of the run a paper row shows (its job's products of the same source)."""
        entries = self.library.core_entries_by_artifact_id
        entry = entries[logical]
        return {key:value for key,value in entries.items()
                if value['job_id'] == entry['job_id'] and key != logical
                and value['source_content_sha256'] == entry['source_content_sha256']}

    def snapshot(self, artifact_id, verify=False):
        lib = self.library
        logical = lib.core_row_aliases.get(artifact_id, artifact_id)
        entry = lib.core_entries_by_artifact_id[logical]
        children = self._children(logical)
        wanted = _review_kinds(entry)
        required = {key for key,value in children.items()
                    if value['artifact_kind'] in (wanted or ())}
        kinds = {children[key]['artifact_kind'] for key in required}
        files = {key:value['content_sha256'] for key,value in children.items()}
        manifest = {'source_sha256':entry['source_content_sha256'], 'job_id':entry['job_id'], 'files':files}
        digest = hashlib.sha256(json.dumps(manifest,sort_keys=True).encode()).hexdigest()
        if verify:
            if not _held_and_gone(entry):
                lib.read_core_entry_file(entry,root_field='source_root',path_field='source_private_path',
                    sha256_field='source_content_sha256',error_scope='SOURCE')
            for child in children.values():
                lib.read_core_entry_file(child,root_field='artifact_root',path_field='private_path',
                    sha256_field='content_sha256',error_scope='ARTIFACT')
        return logical, digest, manifest, required, wanted is not None and kinds == wanted

    def _wanted(self, logical, *, look=False):
        """The files a person opens for this run (core-card, core-analysis), those of them that are missing (never
        delivered, or gone from disk; with look, as the disk is now rather than as the list last saw it), and a
        refusal code when nothing can be said: a task none of whose products can be shown is one unavailable row
        (core_products.unavailable_row) without a plan record, PAPER_REVIEW_FILES_UNAVAILABLE; a plan this version
        cannot read, PAPER_REVIEW_PLAN_UNSUPPORTED. The run cannot be confirmed while a file is missing."""
        children = self._children(logical)
        if any(child['artifact_kind'] == 'Core_UNAVAILABLE' for child in children.values()):
            return None, None, 'PAPER_REVIEW_FILES_UNAVAILABLE'
        wanted = _review_kinds(self.library.core_entries_by_artifact_id[logical])
        if wanted is None:
            return None, None, 'PAPER_REVIEW_PLAN_UNSUPPORTED'
        present = {child['artifact_kind'] for child in children.values()
                   if not look or os.path.isfile(child['private_path'])}
        names = [artifact_id for artifact_id,kind in _KINDS.items() if kind in wanted]
        return names, [artifact_id for artifact_id in names if _KINDS[artifact_id] not in present], None

    def _written(self, logical):
        entries = self.library.core_entries_by_artifact_id
        paths = {*([] if _held_and_gone(entries[logical]) else [entries[logical]['source_private_path']]), *(
            value['private_path'] for key,value in entries.items()
            if value['job_id'] == entries[logical]['job_id'] and key != logical)}
        return {path:(found.st_mtime_ns, found.st_size) for path in paths for found in [os.stat(path)]}

    def metadata(self, artifact_id):
        with self.lock:
            logical,digest,manifest,required,complete = self.snapshot(artifact_id)
            row = self._load()['versions'].get(logical + ':' + digest, {})
            valid = True
            storage = self.library.core_entries_by_artifact_id[logical].get('row', {}).get('storage')
            if row and (storage is None or storage['online']):
                try:
                    # Asked for every paper of the list, so files are read again only after one was written.
                    written = self._written(logical)
                    if self._compared.get(logical + ':' + digest) != written:
                        self.snapshot(artifact_id, verify=True)
                        self._compared[logical + ':' + digest] = written
                except (OSError, ValueError):
                    valid = False
            opened = valid and complete and required.issubset(set(row.get('opened_files',{})))
            confirmed = opened and bool(row.get('confirmed_at'))
            names, missing, _refusal = self._wanted(logical)
            return {'review_opened':opened, 'review_confirmed':confirmed,
                    # What has to be opened, and what of it is missing (the run cannot be confirmed then); None
                    # for both when that is not known (a plan this version cannot read, no product to show).
                    'review_required':names, 'review_missing':missing,
                    'review_opened_at':row.get('opened_at') if opened else None,
                    'review_confirmed_at':row.get('confirmed_at') if confirmed else None,
                    'review_files_valid':valid, 'review_manifest_sha256':digest,
                    'file_review_states':{key:('复核通过' if confirmed else '待人工复核') for key in manifest['files']}}

    def asked_analysis(self, artifact_id):
        """The library entry of the analysis file of an analysis asked of a card, or None for any other file."""
        entry = self.library.core_entries_by_artifact_id.get(artifact_id)
        if entry and entry['artifact_kind'] == 'CORE_ANALYSIS' and (entry.get('row') or {}).get('card_analysis'):
            return entry
        return None

    @staticmethod
    def _subject_key(entry):
        """One analysis version: its task and its hash."""
        return 'analysis:' + entry['job_id'] + ':' + entry['content_sha256']

    def analysis_metadata(self, artifact_id):
        """The review of one analysis asked of a card, by its file's id: opened and confirmed on its own. Its file is
        compared with its hash again once it was written since the last look."""
        with self.lock:
            entry = self.asked_analysis(artifact_id) if artifact_id else None
            if entry is None:
                # Its analysis file is gone (artifact_id None in asked_analyses): nothing to open or confirm.
                return {'review_opened':False, 'review_confirmed':False, 'review_opened_at':None,
                        'review_confirmed_at':None, 'review_files_valid':True, 'review_required':['core-analysis'],
                        'review_missing':['core-analysis'], 'review_version_sha256':None}
            subject = self._load().get('subjects', {}).get(self._subject_key(entry), {})
            present, valid = os.path.isfile(entry['private_path']), True
            if subject and present:
                try:
                    found = os.stat(entry['private_path'])
                    written = (found.st_mtime_ns, found.st_size)
                    if self._compared.get(self._subject_key(entry)) != written:
                        self.library.read_core_entry_file(entry, root_field='artifact_root', path_field='private_path',
                                                          sha256_field='content_sha256', error_scope='ARTIFACT')
                        self._compared[self._subject_key(entry)] = written
                except (OSError, ValueError):
                    valid = False
            opened = present and valid and artifact_id in subject.get('opened_files', {})
            confirmed = opened and bool(subject.get('confirmed_at'))
            return {'review_opened':opened, 'review_confirmed':confirmed,
                    'review_opened_at':subject.get('opened_at') if opened else None,
                    'review_confirmed_at':subject.get('confirmed_at') if confirmed else None,
                    'review_files_valid':valid, 'review_required':['core-analysis'],
                    'review_missing':[] if present else ['core-analysis'],
                    'review_version_sha256':entry['content_sha256']}

    def _open_analysis(self, artifact_id, entry):
        self.library.read_core_entry_file(entry, root_field='artifact_root', path_field='private_path',
                                          sha256_field='content_sha256', error_scope='ARTIFACT')
        state = self._load()
        subject = state.setdefault('subjects', {}).setdefault(self._subject_key(entry), {
            'subject_kind':'analysis', 'job_id':entry['job_id'], 'artifact_id':artifact_id,
            'sha256':entry['content_sha256'],
            'based_on_card':deepcopy(entry['row']['card_analysis']['based_on_card']), 'opened_files':{}})
        subject['opened_files'][artifact_id] = entry['content_sha256']
        subject['opened_at'] = self.library.utc_now()
        self._write(state)
        return self.analysis_metadata(artifact_id)

    def _confirm_analysis(self, artifact_id, entry, expected_sha256):
        if expected_sha256 is not None and str(expected_sha256).upper() != entry['content_sha256']:
            raise ValueError('PAPER_REVIEW_VERSION_CHANGED')
        if not os.path.isfile(entry['private_path']):
            raise ValueError('PAPER_REVIEW_REQUIRED_FILE_MISSING:core-analysis')
        self.library.read_core_entry_file(entry, root_field='artifact_root', path_field='private_path',
                                          sha256_field='content_sha256', error_scope='ARTIFACT')
        state = self._load()
        subject = state.get('subjects', {}).get(self._subject_key(entry))
        if not subject or artifact_id not in subject.get('opened_files', {}):
            raise ValueError('PAPER_REVIEW_OPEN_ANALYSIS_REQUIRED')
        subject.setdefault('confirmed_at', self.library.utc_now())
        self._write(state)
        return {'status':'PASS', 'artifact_id':artifact_id, 'review':self.analysis_metadata(artifact_id),
                'source_file_mutations':0, 'canonical_registry_mutations':0}

    @staticmethod
    def _version_key(source_sha256, card_version_id):
        """One card version an Agent handed back: its paper and its id."""
        return 'card_version:' + str(source_sha256).upper() + ':' + str(card_version_id).lower()

    def _agent_version(self, source_sha256, card_version_id):
        """The version's record, its card read and checked against its hash."""
        record = self.library.read_card_version(source_sha256, card_version_id)
        if record.get('registered_by') != 'agent_draft':
            raise ValueError('PAPER_REVIEW_NOT_AN_AGENT_CARD')
        return record

    def card_version_metadata(self, source_sha256, card_version_id):
        """The person's review of a card version an Agent handed back: opened and confirmed, for the card hash
        review_version_sha256."""
        with self.lock:
            record = self._agent_version(source_sha256, card_version_id)
            subject = self._load().get('subjects', {}).get(self._version_key(source_sha256, card_version_id), {})
            sha256 = str(record['card_ref']['sha256']).upper()
            opened = subject.get('sha256') == sha256 and bool(subject.get('opened_at'))
            confirmed = opened and bool(subject.get('confirmed_at'))
            return {'review_opened':opened, 'review_confirmed':confirmed,
                    'review_opened_at':subject.get('opened_at') if opened else None,
                    'review_confirmed_at':subject.get('confirmed_at') if confirmed else None,
                    'review_version_sha256':sha256}

    def open_card_version(self, source_sha256, card_version_id):
        with self.lock:
            record = self._agent_version(source_sha256, card_version_id)
            state = self._load()
            subject = state.setdefault('subjects', {}).setdefault(self._version_key(source_sha256, card_version_id), {
                'subject_kind':'card_version', 'source_sha256':str(source_sha256).upper(),
                'card_version_id':record['card_version_id'], 'sha256':str(record['card_ref']['sha256']).upper()})
            subject['opened_at'] = self.library.utc_now()
            self._write(state)
            return self.card_version_metadata(source_sha256, card_version_id)

    def confirm_card_version(self, source_sha256, card_version_id, expected_current, expected_sha256=None):
        """Adopts the version: it becomes the paper's current card, and is recorded as confirmed. expected_current:
        the paper's current version the person saw (CARD_VERSION_CONFLICT when another one is current now);
        expected_sha256: the card hash the person saw; another one now is refused (PAPER_REVIEW_VERSION_CHANGED).
        Confirming again makes it current again; the first confirmation's time is kept."""
        with self.lock:
            record = self._agent_version(source_sha256, card_version_id)
            sha256 = str(record['card_ref']['sha256']).upper()
            if expected_sha256 is not None and str(expected_sha256).upper() != sha256:
                raise ValueError('PAPER_REVIEW_VERSION_CHANGED')
            state = self._load()
            subject = state.get('subjects', {}).get(self._version_key(source_sha256, card_version_id))
            if not subject or subject.get('sha256') != sha256 or not subject.get('opened_at'):
                raise ValueError('PAPER_REVIEW_OPEN_CARD_VERSION_REQUIRED')
            moved = self.library.card_versions.set_current(source_sha256, card_version_id, expected=expected_current,
                                                           chosen='adopted')
            subject.setdefault('confirmed_at', self.library.utc_now())
            self._write(state)
            return {'status':'PASS', 'card_version_id':record['card_version_id'], 'current_changed':moved['changed'],
                    'review':self.card_version_metadata(source_sha256, card_version_id),
                    'source_file_mutations':0, 'canonical_registry_mutations':0}

    def open(self, artifact_id):
        # Native caller invokes only after a successful external file open.
        with self.lock:
            asked = self.asked_analysis(artifact_id)
            if asked is not None:
                return self._open_analysis(artifact_id, asked)
            logical,digest,manifest,required,complete = self.snapshot(artifact_id, verify=True)
            state = self._load()
            key = logical + ':' + digest
            row = state['versions'].setdefault(key, {'artifact_id':logical,'manifest':manifest,'opened_files':{}})
            if artifact_id in manifest['files']:
                row['opened_files'][artifact_id] = manifest['files'][artifact_id]
            row['opened_at'] = self.library.utc_now()
            self._write(state)
            return self.metadata(logical)

    def confirm(self, artifact_id, expected_sha256=None):
        """Confirm a paper's run (by its row or any of its run's files), or one analysis asked of its card (by that
        analysis file). expected_sha256: the version the person saw (review_manifest_sha256 of the run,
        review_version_sha256 of an analysis); another one now is refused (PAPER_REVIEW_VERSION_CHANGED), so a
        version that changed meanwhile is opened again first."""
        with self.lock:
            asked = self.asked_analysis(artifact_id)
            if asked is not None:
                return self._confirm_analysis(artifact_id, asked, expected_sha256)
            names, missing, refusal = self._wanted(self.library.core_row_aliases.get(artifact_id, artifact_id), look=True)
            if refusal:
                raise ValueError(refusal)
            if missing:
                raise ValueError('PAPER_REVIEW_REQUIRED_FILE_MISSING:' + ','.join(missing))
            logical,digest,manifest,required,complete = self.snapshot(artifact_id, verify=True)
            if expected_sha256 is not None and str(expected_sha256) != digest:
                raise ValueError('PAPER_REVIEW_VERSION_CHANGED')
            state = self._load()
            row = state['versions'].get(logical + ':' + digest)
            if not complete or not row or not required.issubset(set(row['opened_files'])):
                raise ValueError('PAPER_REVIEW_OPEN_CURRENT_CARD_AND_ANALYSIS_REQUIRED' if 'core-analysis' in names
                                 else 'PAPER_REVIEW_OPEN_CURRENT_CARD_REQUIRED')
            row.setdefault('confirmed_at', self.library.utc_now())
            self._write(state)
            return {'status':'PASS','artifact_id':logical,'review':self.metadata(logical),
                    'source_file_mutations':0,'canonical_registry_mutations':0}

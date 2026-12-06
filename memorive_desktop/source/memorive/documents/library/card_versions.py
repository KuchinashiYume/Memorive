"""The card versions of a paper: each card delivered for one source file, and the entries of each card with ids that
last, so a reference to an entry keeps opening the same version and the same entry after the paper is carded again.

The files are in the library folder of the data root, under card_versions/, one folder per source file named by
the file's SHA-256 in lower case:
  paper.json                   the versions published for the paper, oldest first: revision (the number shown,
                               "version 2"), the job, the card's hash, the parent version; and the current version
                               with its card reference. It changes only when a version is registered, so whether
                               the current card can be read now is worked out when asked, not kept here;
  v/<card_version_id>.json     one version: the exact card (card_ref, as the job's delivery record has it), its
                               parent, the chunks it was made from, the card's schema version, language, title and
                               own state, and its entries (documents/card_distillation/entries.py), each with its
                               entry_id, its lineage and its evidence in the chunks (the places it stands on, with
                               page, table, row, column and condition where known and code-point ranges in the
                               passage text), and the parent's entries this version does not keep;
  v/<card_version_id>.card.md  the card's bytes as they were delivered; their SHA-256 is card_ref's.
A version is read only when paper.json lists it: its own file is written before the list names it. Source hashes
are kept as the job recorded them (upper case) and paper_id is the library row of that hash; only the folder name and
the input of card_version_id use lower case.

card_version_id is the SHA-256 of the card reference (card_version_id below), so one job delivering one card twice
is one version and two jobs are two versions even when their cards read the same. An entry gets its entry_id in
the version it first appears in (new_entry_id); a later version that keeps the entry keeps that id, and only the
stored id is read after that. lineage says where a kept entry came from and which earlier entries a new one may
correspond to; not_extracted lists the parent's entries no entry of this version keeps.

CardVersions reads these files for the library, the research workspace's index and locating, the desktop and an
Agent. Nothing here writes them.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from pathlib import Path

from memorive.platform.windows_paths import windows_io_path

RECORD_SCHEMA_VERSION = 1
FOLDER = 'card_versions'
# The namespace of entry ids (uuid5 of the URL https://memorive.local/ns/card-entry/v1); it never changes.
ENTRY_NAMESPACE = uuid.UUID('21502380-0226-5c76-9af4-d86ad1e65ab4')
CARD_REF_KEYS = ('source_sha256', 'job_id', 'artifact_id', 'sha256')
_SHA256 = re.compile(r'^[0-9A-Fa-f]{64}$')


class CardVersionDamaged(Exception):
    """A paper's list or one of its version files on disk that cannot be read as written. code: PAPER_LIST_UNREADABLE,
    VERSION_RECORD_UNREADABLE, VERSION_RECORD_MISMATCH (the file is not the version it is named for),
    CARD_SNAPSHOT_MISSING or CARD_SNAPSHOT_MISMATCH. The other versions of the paper still read."""

    def __init__(self, code, source_sha256, card_version_id=None):
        super().__init__(code)
        self.code = code
        self.source_sha256 = source_sha256
        self.card_version_id = card_version_id


def card_version_id(card_ref):
    """The id of the card version a card reference names: the SHA-256, in lower-case hex, of the reference's four
    keys as canonical JSON, the two hashes in lower case and the job and artifact as written."""
    key = {'source_sha256': str(card_ref['source_sha256']).lower(), 'job_id': card_ref['job_id'],
           'artifact_id': card_ref['artifact_id'], 'sha256': str(card_ref['sha256']).lower()}
    canonical = json.dumps(key, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def new_entry_id(version_id, field_path):
    """The id of an entry that first appears in version version_id at field_path (entries.py)."""
    return str(uuid.uuid5(ENTRY_NAMESPACE, json.dumps([version_id, field_path], ensure_ascii=False,
                                                       separators=(',', ':'))))


class CardVersions:
    """The card versions under root, the card_versions folder. A hash or id that is not one (a caller outside the
    app may send anything) reads as a paper or version that is not registered."""

    def __init__(self, root):
        self.root = Path(root)

    def list_versions(self, source_sha256):
        """paper.json of the paper with this source hash, as written; None when none of its cards is registered."""
        folder = self._folder(source_sha256)
        if folder is None or not windows_io_path(folder / 'paper.json').is_file():
            return None
        paper = self._read_json(folder / 'paper.json', 'PAPER_LIST_UNREADABLE', source_sha256)
        versions = paper.get('versions')
        if (str(paper.get('source_sha256') or '').lower() != folder.name or not isinstance(versions, list)
                or not all(isinstance(v, dict) and _is_sha256(v.get('card_version_id')) for v in versions)):
            raise CardVersionDamaged('PAPER_LIST_UNREADABLE', source_sha256)
        return paper

    def read_version(self, source_sha256, version_id):
        """The version record of version_id; None when the paper's list does not name it."""
        folder = self._listed(source_sha256, version_id)
        if folder is None:
            return None
        version_id = version_id.lower()
        record = self._read_json(folder / 'v' / f'{version_id}.json', 'VERSION_RECORD_UNREADABLE', source_sha256,
                                 version_id)
        card_ref = record.get('card_ref')
        try:
            named = card_version_id(card_ref)
        except (KeyError, TypeError):
            named = None
        if (named != version_id or str(record.get('card_version_id') or '').lower() != version_id
                or str(record.get('source_sha256') or '').lower() != folder.name
                or str(card_ref['source_sha256']).lower() != folder.name
                or not isinstance(record.get('entries'), list)):
            raise CardVersionDamaged('VERSION_RECORD_MISMATCH', source_sha256, version_id)
        return record

    def card_snapshot(self, source_sha256, version_id):
        """The card's bytes as the version was delivered, checked against its card reference; None when the
        paper's list does not name the version."""
        record = self.read_version(source_sha256, version_id)
        if record is None:
            return None
        version_id = version_id.lower()
        path = windows_io_path(self._folder(source_sha256) / 'v' / f'{version_id}.card.md')
        try:
            data = path.read_bytes()
        except OSError:
            raise CardVersionDamaged('CARD_SNAPSHOT_MISSING', source_sha256, version_id) from None
        if hashlib.sha256(data).hexdigest().upper() != str(record['card_ref']['sha256']).upper():
            raise CardVersionDamaged('CARD_SNAPSHOT_MISMATCH', source_sha256, version_id)
        return data

    def _folder(self, source_sha256):
        return self.root / source_sha256.lower() if _is_sha256(source_sha256) else None

    def _listed(self, source_sha256, version_id):
        if not _is_sha256(version_id):
            return None
        paper = self.list_versions(source_sha256)
        if paper is None or version_id.lower() not in {v['card_version_id'].lower() for v in paper['versions']}:
            return None
        return self._folder(source_sha256)

    @staticmethod
    def _read_json(path, code, source_sha256, version_id=None):
        try:
            value = json.loads(windows_io_path(path).read_bytes().decode('utf-8'))
        except (OSError, ValueError):
            raise CardVersionDamaged(code, source_sha256, version_id) from None
        if not isinstance(value, dict):
            raise CardVersionDamaged(code, source_sha256, version_id)
        return value


def _is_sha256(value):
    return isinstance(value, str) and bool(_SHA256.fullmatch(value))

"""Which folder a paper id is bound to (memorive/documents/processing/registration.py)."""
import shutil

import pytest

from memorive.documents.processing.errors import DocumentProcessingError
from memorive.documents.processing.registration import PaperIdRegistry


def library(root):
    return PaperIdRegistry(path=root / "paper_id_registry.yaml"), root / "library"


def test_a_paper_id_belongs_to_one_folder(tmp_path):
    registry, folders = library(tmp_path)
    registry.commit("DOC_1", folders / "[DOC_1] Growth")
    registry.ensure("DOC_1", folders / "[DOC_1] Growth")
    registry.ensure("DOC_2", folders / "[DOC_2] Growth")
    with pytest.raises(DocumentProcessingError, match="DOC_1"):
        registry.ensure("DOC_1", folders / "[DOC_1] Another title")


def test_a_paper_stays_bound_after_the_data_folder_moved(tmp_path):
    """The registry lies beside the library. It kept absolute paths, so a paper whose processing had stopped
    part-way could not be taken up again in the moved folder."""
    registry, folders = library(tmp_path / "before")
    registry.commit("DOC_1", folders / "[DOC_1] Growth")
    shutil.move(str(tmp_path / "before"), str(tmp_path / "after"))
    registry, folders = library(tmp_path / "after")
    registry.ensure("DOC_1", folders / "[DOC_1] Growth")
    with pytest.raises(DocumentProcessingError):
        registry.ensure("DOC_1", folders / "[DOC_1] Another title")

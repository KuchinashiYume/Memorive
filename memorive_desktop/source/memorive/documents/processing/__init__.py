"""The document pipeline: a source file becomes RawMD, CleanMD, chunks and vectors. pipeline.py
(run_document_processing, embed_from_chunks) chains convert (engines/), clean, chunk, embed and
ingest for the workflow; research recommendations also call the steps directly. chunk_vectors.py
keeps the vectors for research Q&A's search, registration.py the paper id registry,
document_structure/ reads sections (structure.* methods), and table_words.py reads the words that name a
table, its rows and columns, for the card review and the research workspace's check of a sentence.
The app's own code does not reach python -m memorive.documents.processing.document_conversion.cli
(probe, verify-structure, convert); tests call ocr_qualification/, vector_generation.py (a separate
Chroma collection) and evidence_package.py.
"""
from memorive.documents.processing.document_ingest_ingest import ingest
from memorive.documents.processing.document_convert_convert import convert
from memorive.documents.processing.document_clean_clean import clean
from memorive.documents.processing.document_chunk_chunk import chunk
from memorive.documents.processing.document_embed_embed import embed
from memorive.documents.processing.pipeline import (
    PipelineResult,
    embed_from_chunks,
    run_document_processing,
)

__all__ = [
    "ingest",
    "convert",
    "clean",
    "chunk",
    "embed",
    "run_document_processing",
    "embed_from_chunks",
    "PipelineResult",
]

# COMPATIBILITY (兼容): names this package offered before, kept for code that imports them here.
from memorive.documents.processing.pipeline import re_embed_from_rawmd
from memorive.documents.processing.pipeline import resume_after_note_review
from memorive.documents.processing.pipeline import run_pipeline
__all__ = [*__all__, 'run_pipeline', 'resume_after_note_review', 're_embed_from_rawmd']

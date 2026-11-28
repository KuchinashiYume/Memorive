"""The data files as DATA_FILES.md describes them: ids and references, line records and file records.
Every kind of data kept in files writes and reads them through this package, which knows the formats
only, not what a record means.

ids.py        new_id, label (the short name in a folder or file name), parse_ref
lines.py      one JSON object per line, appended; erase is the one rewrite; month_file
notes.py      one record per file: a header of one-line JSON values, then Markdown
datafiles.py  DataFiles: the kinds (FileKind) in one data folder, their writes, a scan of them
catalog.py    index/catalog.sqlite3: each record's file, revision, status, references, conflicts
"""

from memorive.platform.records.ids import Ref, label, new_id, parse_ref, pick_label
from memorive.platform.records.lines import Lines, append, current, encode_line, erase, month_file, read_lines
from memorive.platform.records.notes import Note, encode_note, move_to_history, read_note, write_note

__all__ = [
    "Lines",
    "Note",
    "Ref",
    "append",
    "current",
    "encode_line",
    "encode_note",
    "erase",
    "label",
    "month_file",
    "move_to_history",
    "new_id",
    "parse_ref",
    "pick_label",
    "read_lines",
    "read_note",
    "write_note",
]

"""The data files: ids and references, line records and file records, as DATA_FILES.md describes them.

Every kind of data that is kept in files (project working memory, knowledge, memory, chats, imported sessions,
checks and the user's notes, storage locations) writes and reads its files through this package; the package
knows the formats only, not what a record means.

  ids.py     new_id, label (the short name shown in a folder or file name), parse_ref
  lines.py   one JSON object per line, appended; read back with a cut-off last line skipped and reported;
             erase, the one rewrite (forgotten text); month_file
  notes.py   one record per file: a header of one-line JSON values, then Markdown
  datafiles.py  DataFiles: the kinds kept in files in one data folder (FileKind), their writes, a scan of them
  catalog.py    index/catalog.sqlite3: each record's file, revision and status, references both ways, conflicts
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

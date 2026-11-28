"""Who wrote a record: the by of a line or a file record (DATA_FILES.md, "Line records").

  USER       the user, through the window
  program()  memo itself, with its version: a record memo's service wrote for its own part (a material indexed,
             an import, the conversation it keeps)
Agents name themselves in the records they write (work memory: client id and name).
"""

VERSION = "2.00"  # Memorive's version, as SOURCE_VERSION.json at the repository root has it (a test compares them)
USER = {"as": "user", "who": "user"}


def program() -> dict:
    return {"as": "program", "who": "memo", "version": VERSION}

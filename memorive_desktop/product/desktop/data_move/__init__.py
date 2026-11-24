"""Moving the data folder of an installation to another place ("change location" in the settings).

check.py    whether a folder can take the data, and what stands in the way
copying.py  the copy: every file the same at the new place before anything refers to it
switch.py   the records of the installation that say where its data is; a switch that was interrupted is finished at
            the next start (update_startup.acquire). A portable copy's, after it was moved as a whole
record.py   <program>/data-moves.json: the move that is under way and where the data was before
run.py      the move itself, a start of the program of its own (Memorive.exe --memo-move-data) while the rest is closed
window.py   its page, in a window in the main window's place
former.py   deleting the old folder, when the user asks for it

The program stays where it is, and so do the other storage locations (memorive/platform/folders/storage.py). The old
folder is kept until the user deletes it.
"""

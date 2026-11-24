"""Storage locations of papers: the desktop service moves papers between them.

memorive/platform/folders/storage.py says what a location is and keeps the register. service.py is what the window
asks (storage.*), mover.py moves the papers that are to be elsewhere, copies.py clears and fetches the copies that a
paper elsewhere has in the data, papers.py knows the jobs of each paper, files.py copies and clears folders.
service_main.py builds them.
"""

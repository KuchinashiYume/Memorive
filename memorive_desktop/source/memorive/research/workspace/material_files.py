"""Where the files of research material are now, and which files may be read at all.

A saved artifact (one document of a research project) records the absolute paths of its files: the document
or the workspace's copy of it, the original it was made from, the text taken out of it, its page layout in
the library. MaterialFiles says where they are now, also after the data folder moved, and checks that they
lie where files of that kind may lie. Whoever reads a file afterwards compares its hash. Where new copies
go (library_snapshots, attachments) is decided here too.

safe_path() decides which files may be read at all: only below the given root, not through links,
not inside private folders (.git, .obsidian, node_modules ...).
"""
import stat
from pathlib import Path

from memorive.platform.folders import MaterialPlaces
from memorive.platform.windows_paths import plain_path, windows_io_path

DENY_DIRS = {'.git', '.obsidian', '.codex', '.claude', 'node_modules', '__pycache__', '.venv', 'venv'}


def safe_path(root, path):
    chosen = Path(root).absolute()
    root = chosen.resolve(strict=False)
    path = Path(path)
    if not windows_io_path(root).is_dir():
        raise ValueError('SOURCE_ROOT_UNAVAILABLE')
    # A root the user chose through a folder link (a junction such as X:\Library -> Y:\Papers) is
    # compared as resolved; a file named through the same link is placed by its parts below it.
    try:
        rel = path.absolute().relative_to(root)
    except ValueError:
        try:
            rel = path.absolute().relative_to(chosen)
        except ValueError:
            raise ValueError('SOURCE_OUTSIDE_VAULT') from None
    cur = root
    for part in rel.parts:
        if part.startswith('.') or part in DENY_DIRS:
            raise ValueError('SOURCE_PRIVATE_DIRECTORY')
        # The member itself, not where it points: only the levels above it, already checked, are resolved.
        cur_io = windows_io_path(cur) / part
        cur /= part
        info = cur_io.lstat()
        if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400):
            raise ValueError('SOURCE_LINK_REJECTED')
    resolved = path.resolve(strict=False)
    if not resolved.is_relative_to(root) or not windows_io_path(resolved).is_file():
        raise ValueError('SOURCE_OUTSIDE_VAULT')
    return resolved


def connected_path(connection, path):
    """A file an app keeps its papers in (connections.py): below the connection's folder, as the user chose it or where
    that leads, or below one of the folders the user added for attachments kept elsewhere (Zotero's linked files)."""
    reason = None
    for root in dict.fromkeys((connection.get('root_as_chosen') or connection['root'], connection['root'], *connection.get('attachment_roots', []))):
        try:
            return safe_path(root, path)
        except ValueError as error:
            if str(error) != 'SOURCE_OUTSIDE_VAULT' and str(error) != 'SOURCE_ROOT_UNAVAILABLE':
                raise
            reason = reason or error
    raise reason


class MaterialFiles:
    """The files of the artifacts in one research workspace (its Store)."""

    def __init__(self, store):
        self.workspace = store.root
        self._places = None

    @property
    def places(self):
        """Where the library's files are; None for a workspace that is not part of a profile."""
        if self._places is None:
            self._places = (MaterialPlaces.of_workspace(self.workspace),)
        return self._places[0]

    # ── where they are, not checked ──

    def path(self, artifact) -> Path:
        """The artifact's document. A file of the project's own folder (kind 'source') stays where it was;
        everything else is inside the workspace, which may have moved with the data folder."""
        return self._now(artifact, artifact['path'])

    def folder(self, artifact) -> Path:
        """The folder the artifact's files must lie in."""
        return self.workspace if artifact['kind'] == 'derived' else self._now(artifact, artifact['root'])

    # ── checked to lie where they may ──

    def document(self, artifact) -> Path:
        if artifact['kind'] in {'source', 'library'}:
            return safe_path(self.folder(artifact), self.path(artifact))
        # Made inside the workspace: a derived note, an attachment ...
        path = self.path(artifact).resolve(strict=False)
        if not path.is_relative_to(self.workspace) or not windows_io_path(path).is_file():
            raise ValueError('EVIDENCE_OUTSIDE_WORKSPACE')
        return path

    def original(self, artifact) -> Path | None:
        """The document the artifact was made from, if it has one."""
        recorded = artifact.get('source_original_path')
        return safe_path(self._now(artifact, artifact['root']), self._now(artifact, recorded)) if recorded else None

    def extraction(self, artifact) -> Path | None:
        """The text taken out of the document, if it was kept."""
        if not artifact.get('extraction_path'):
            return None
        path = self._now(artifact, artifact['extraction_path']).resolve(strict=False)
        if not path.is_relative_to(self.workspace) or not windows_io_path(path).is_file():
            raise ValueError('EVIDENCE_STALE')
        return path

    def page_layout(self, artifact) -> Path | None:
        """The folder of the artifact's page layout, which is in the library, with the paper's other products.
        None: the paper is in a storage location that cannot be reached now."""
        link = artifact['structure_binding']
        # COMPATIBILITY (兼容): bindings saved before there were storage locations do not name the job.
        job = self.places and (link.get('job_id') or self.places.job_of(link['path']))
        if job:
            if self.places.offline(job):
                return None
            folder = self.places.product_now(job, link['path'])
            return safe_path(self.places.products(job), folder / 'bundle.json').parent
        # The library moved with the data folder; artifact['root'] is inside the workspace and shows where that was.
        moved = lambda recorded: self._moved_with(recorded, artifact['root'])
        return safe_path(moved(link['root']), moved(Path(link['path']) / 'bundle.json')).parent

    # ── where new copies go ──

    def snapshot(self, content_hash, suffix) -> Path:
        """The workspace's copy of a library file, named by its content."""
        return self.workspace / 'library_snapshots' / (content_hash + suffix)

    @property
    def attachments(self) -> Path:
        return self.workspace / 'attachments'

    # ── records of a data folder that moved ──

    def _now(self, artifact, recorded) -> Path:
        return Path(recorded) if artifact['kind'] == 'source' else self._here(recorded)

    def _here(self, recorded):
        """A path recorded inside this workspace, below the workspace's folder as it is now.
        COMPATIBILITY (兼容): records keep absolute
        paths; when the data folder was moved as a whole (a restored backup, another drive) each file is at the same
        place below this folder. A path that is below this folder already, or has no folder of this folder's name,
        is returned as recorded. Callers still compare the file's hash."""
        path = Path(recorded)
        if path.is_relative_to(self.workspace):
            return path
        old = self._old_workspace(path)
        return path if old is None else self.workspace.joinpath(*path.parts[len(old.parts):])

    def _old_workspace(self, recorded):
        """Where this workspace's folder was when the path was recorded: the folder of this name in the path below
        which the same place exists now (the first such folder when none does), or None."""
        parts = Path(recorded).parts
        roots = [Path(*parts[:i + 1]) for i, part in enumerate(parts) if part == self.workspace.name]
        return next((root for root in roots if self.workspace.joinpath(*parts[len(root.parts):]).exists()),
                    roots[0] if roots else None)

    def _moved_with(self, recorded, inside):
        """A path recorded outside this workspace but in the data folder that moved with it (a page layout in the
        library); COMPATIBILITY (兼容), see _here().
        inside: a path the same record keeps inside the workspace, which shows where the workspace was.
        The part the path shares with the old workspace folder is replaced by the matching part of the workspace's
        folder now. A path that still exists, or with nothing to go by, is returned as recorded."""
        path = plain_path(recorded)  # the library gives its folders in the long Windows form
        old = self._old_workspace(inside)
        if windows_io_path(path).exists() or old is None or old == self.workspace:
            return path
        shared = 0
        while shared < min(len(old.parts), len(path.parts)) and old.parts[shared] == path.parts[shared]:
            shared += 1
        up = len(old.parts) - shared
        if not shared or up >= len(self.workspace.parts):
            return path
        return (self.workspace.parents[up - 1] if up else self.workspace).joinpath(*path.parts[shared:])

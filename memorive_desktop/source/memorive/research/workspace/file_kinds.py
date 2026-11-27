"""Which kinds of the research workspace are kept in files (DATA_FILES.md), and the data folder of a workspace.

A kind that moves to files adds its FileKind (memorive/platform/records/datafiles.py) to KINDS: then every
Store.put of it writes its file before the commit, Store.delete takes the file away, and a rebuild makes its rows
again from the files. Nothing else needs to change where the kind is written.
"""
from pathlib import Path

from memorive.platform.folders.policy import ProfileFolderManager
from memorive.platform.records.datafiles import DataFiles


def kinds():
    from memorive.research.workspace.artifact_files import ArtifactFiles
    from memorive.research.workspace.knowledge_files import KnowledgeFiles, MemoryFiles
    from memorive.research.workspace.project_files import ProjectFiles
    projects = ProjectFiles()
    return [projects, ArtifactFiles(projects), KnowledgeFiles(), MemoryFiles()]


def data_files(workspace_root):
    """The DataFiles of the data folder a workspace lies in (<data root>/workspace/research_workspace), or None
    for a workspace anywhere else."""
    root = Path(workspace_root).resolve(strict=False)
    data_root = root.parent.parent
    if ProfileFolderManager(data_root).path_for('WORKSPACE') / 'research_workspace' != root:
        return None
    return DataFiles(data_root, kinds())

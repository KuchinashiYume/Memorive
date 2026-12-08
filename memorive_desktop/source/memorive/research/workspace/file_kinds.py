"""Which kinds of the research workspace are kept in files (DATA_FILES.md), and the data folder of a workspace.

A kind that moves to files adds its FileKind (memorive/platform/records/datafiles.py) to KINDS: then every
Store.put of it writes its file before the commit, Store.delete takes the file away, and a rebuild makes its rows
again from the files. Nothing else needs to change where the kind is written.
"""
from pathlib import Path

from memorive.platform.folders.policy import ProfileFolderManager
from memorive.platform.records.datafiles import DataFiles


# Rows of the workspace kept in files as they are, one file per kind (row_files.py). Kinds not in files on purpose:
# settings and agent clients (settings, developer_*), jobs and the state of running work (job, attachment_job,
# connector_* other than connection, handoff_removal), what is fetched or computed again (research_rule*,
# research_field*, semantic_ranking, coverage_probe), markers of earlier upgrades (research_format), interests
# drawn from the event log (interest_exclusion), and what a temporary conversation leaves. DATA_FILES.md lists them.
# entry_note: the person's notes beside card entries (entry_notes.py). paper_search_preference and its changes: a
# project's search preferences (search_preferences.py).
ROW_KINDS = ('research_topic', 'topic_history', 'research_metadata', 'research_metadata_history', 'weight_policy',
             'weight_policy_history', 'connection', 'entry_note', 'card_draft', 'paper_search_preference',
             'paper_search_preference_change')


def kinds():
    from memorive.research.workspace.artifact_files import ArtifactFiles
    from memorive.research.workspace.knowledge_files import KnowledgeFiles, MemoryFiles
    from memorive.research.workspace.project_files import ProjectFiles
    from memorive.research.workspace.row_files import RowFiles
    from memorive.research.workspace.work_files import WorkFiles, WorkInboxFiles, WorkRecordFiles, WorkVersionFiles
    from memorive.research.workspace import chat_files
    projects = ProjectFiles()
    return ([projects, ArtifactFiles(projects), KnowledgeFiles(), MemoryFiles()]
            + [RowFiles(kind, projects) for kind in ROW_KINDS] + chat_files.kinds(projects)
            + [WorkFiles(), WorkRecordFiles(), WorkVersionFiles(), WorkInboxFiles()])


def data_files(workspace_root):
    """The DataFiles of the data folder a workspace lies in (<data root>/workspace/research_workspace), or None
    for a workspace anywhere else."""
    root = Path(workspace_root).resolve(strict=False)
    data_root = root.parent.parent
    if ProfileFolderManager(data_root).path_for('WORKSPACE') / 'research_workspace' != root:
        return None
    files = DataFiles(data_root, kinds())
    for kind in files.kinds.values():
        if hasattr(kind, 'bind'):  # a kind whose keeps asks the transaction (files.transaction)
            kind.bind(files)
    return files

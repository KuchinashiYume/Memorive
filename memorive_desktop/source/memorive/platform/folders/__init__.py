"""The folders of a user profile and how they are named on disk.

policy.py maps a logical folder (INBOX, SETTINGS, MODEL_VALIDATION ...) to its path in the profile
(long Windows paths go through memorive/platform/windows_paths.py); places.py knows where the files of a
document job lie and how its products are named; migration.py copies files of older folder layouts into
the current one. Almost every desktop package uses it. roles.py describes the roles of product folders (program, config, user data, cache, log ...) for the document registry's
data lifecycle and the capability adapters.
"""

from memorive.platform.folders.policy import (
    FolderManagementPolicy,
    ProfileFolderManager,
    document_artifact_path,
    document_folder,
    load_folder_management_policy,
)
from memorive.platform.folders.migration import ensure_legacy_core_projection
from memorive.platform.folders.places import MaterialPlaces, product_locator, product_relative

__all__ = [
    "FolderManagementPolicy",
    "MaterialPlaces",
    "ProfileFolderManager",
    "document_artifact_path",
    "document_folder",
    "ensure_legacy_core_projection",
    "load_folder_management_policy",
    "product_locator",
    "product_relative",
]

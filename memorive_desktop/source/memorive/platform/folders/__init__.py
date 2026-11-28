"""The folders of a user profile and their names on disk, used by almost every desktop package.

policy.py     logical folder (INBOX, SETTINGS ...) -> path in the profile
places.py     where a document job's files lie and how its products are named
storage.py    folders on other drives that can hold the products
migration.py  copies files of older folder layouts into the current one
roles.py      roles of product folders, for the registry's data lifecycle and capability adapters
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
from memorive.platform.folders.storage import BUILT_IN, Location, StorageError, StorageLocations, StorageOffline

__all__ = [
    "BUILT_IN",
    "FolderManagementPolicy",
    "Location",
    "MaterialPlaces",
    "ProfileFolderManager",
    "StorageError",
    "StorageLocations",
    "StorageOffline",
    "document_artifact_path",
    "document_folder",
    "ensure_legacy_core_projection",
    "load_folder_management_policy",
    "product_locator",
    "product_relative",
]

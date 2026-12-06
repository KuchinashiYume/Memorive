"""The project page, the developer SDK folder, local help and locators: LinksMixin.
"""
from __future__ import annotations

from typing import Any

from memorive.desktop.api.system_open import SystemOpenMixin


class LinksMixin(SystemOpenMixin):
    def open_project_page(self) -> dict[str, Any]:
        from memorive.desktop.release_links import PROJECT_URL
        opened = self._open_web_page(PROJECT_URL)
        return {
            "schema_version": "DesktopAssistantProjectPageOpenReceipt-v1",
            "opened": bool(opened),
            "url": PROJECT_URL,
            "status": "OPENED" if opened else "BLOCKED",
        }

    def resolve_locator(self, locator: str) -> dict[str, Any]:
        if not isinstance(locator, str):
            raise ValueError("locator must be a string")
        return self._service.call("service.resolve_locator", {"locator": locator})

    def open_developer_sdk(self) -> dict[str, Any]:
        from memorive.research.workspace.developer_api import VERSION, developer_folder
        root=developer_folder()
        if not (root/'api-v1.schema.json').is_file():
            raise ValueError('DEVELOPER_SDK_MISSING')
        self._open_externally(root)
        return {'status':'OPENED','api_version':VERSION}

    def open_local_help(self, kind: str, language: str = 'zh-CN') -> dict[str, Any]:
        from offline_help import open_help_asset
        return open_help_asset(kind, language, self._open_externally)

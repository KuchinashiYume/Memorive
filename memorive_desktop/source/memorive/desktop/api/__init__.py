"""ProductApi: every call from the window goes through it to its owner; it starts and watches the
background service and builds the page controllers. product/desktop/app.py creates it.

  common.py             window method sets, service IPC names, shared helpers
  service_process.py    starts, calls and stops the background service
  page_events.py        pushes changes to the page
  assistant.py          desk assistant calls
  notifications.py      Windows notifications, bringing the window forward
  window.py             main window and app lifetime, window state, panel layout
  inbox_files.py        picked or dropped files, inbox item preview and open
  research_memo.py      the research workspace's desktop actions
  artifacts.py          opening and locating library and work-log files
  settings_page.py      the settings page's desktop actions
  browser_companion.py  browser companion calls
  links.py              project page, SDK folder, local help, locators
  expression_packs.py   expression packs for the window's faces and the desk assistant
  system_open.py        opening files, folders, Explorer and web pages; a test window opens nothing
  product_api.py        ProductApi itself; the rest comes from the mixins

ProductApi, ServiceProcessManager and the method sets stay importable from this package.
"""
from __future__ import annotations

from memorive.desktop.api.common import (
    ALLOWED_EVENTS,
    QUERY_METHODS,
    SETTINGS_METHODS,
    ACCOUNTING_METHODS,
    REVIEW_METHODS,
    STORAGE_METHODS,
    INBOX_METHODS,
    CURRENT_TASK_METHODS,
    MESSAGES_METHODS,
    SESSIONS_METHODS,
    LOCAL_MODEL_METHODS,
    ASSISTANT_PREFERENCE_METHODS,
    LIBRARY_METHODS,
    WORK_LOG_METHODS,
    SECRET_ENV_NAME,
    SERVICE_REVISION,
    core_terminal_transition_presentations,
    process_shutdown_level,
)
from memorive.desktop.api.service_process import (
    ServiceProcessManager,
)
from memorive.desktop.api.product_api import (
    ProductApi,
)

__all__ = [
    "ALLOWED_EVENTS",
    "QUERY_METHODS",
    "SETTINGS_METHODS",
    "ACCOUNTING_METHODS",
    "REVIEW_METHODS",
    "STORAGE_METHODS",
    "INBOX_METHODS",
    "CURRENT_TASK_METHODS",
    "MESSAGES_METHODS",
    "SESSIONS_METHODS",
    "LOCAL_MODEL_METHODS",
    "ASSISTANT_PREFERENCE_METHODS",
    "LIBRARY_METHODS",
    "WORK_LOG_METHODS",
    "SECRET_ENV_NAME",
    "SERVICE_REVISION",
    "core_terminal_transition_presentations",
    "process_shutdown_level",
    "ServiceProcessManager",
    "ProductApi",
]

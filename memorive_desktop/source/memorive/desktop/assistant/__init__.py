"""The desk assistant window (desk pet): placement.py, shortcuts.py, projection.py (what it shows),
delivery.py (notifications) and desktop.py (AssistantDesktop, built by ProductApi, which forwards
assistant_* calls to it).
"""

from memorive.desktop.assistant.controller import DesktopAssistantController
from memorive.desktop.assistant.models import AssistantPresentation, AssistantWindowPlacement
from memorive.desktop.assistant.projection import project_assistant_state
from memorive.desktop.assistant.shortcuts import SafeShortcutRegistry

__all__ = [
    "AssistantPresentation",
    "AssistantWindowPlacement",
    "DesktopAssistantController",
    "SafeShortcutRegistry",
    "project_assistant_state",
]

"""Names Memorive gives are in the settings' language: the first research project, the desk assistant's shortcuts, a
custom command-line model, the copy of one and the copy of a conversation. They are saved and the person's own words
from then on; a change of language leaves them."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from memorive.desktop.assistant.desktop import AssistantDesktop
from memorive.desktop.settings.cli_template_management import prepare
from memorive.desktop.settings.contracts import default_settings
from memorive.research.workspace.service import ResearchWorkspace


def settings(language):
    return lambda: {"revision": 1, "settings": {"preferences": {"language": language}}}


@pytest.mark.parametrize("language, name", [("zh-CN", "默认研究项目"), ("en-US", "Default research project"),
                                            ("ja-JP", "既定の研究プロジェクト")])
def test_the_first_project(tmp_path: Path, language, name):
    for now in (language, "ja-JP", "en-US"):
        workspace = ResearchWorkspace(tmp_path / "workspace", language_settings_get=settings(now))
        try:
            assert [row["name"] for row in workspace.store.list("project")] == [name]
        finally:
            workspace.close()


@pytest.mark.parametrize("language, names", [("zh-CN", ["Memorive 文件夹", "", "GPT网站"]),
                                             ("en-US", ["Memorive folder", "", "ChatGPT website"]),
                                             ("ja-JP", ["Memorive フォルダー", "", "ChatGPT のサイト"])])
def test_the_shortcuts(tmp_path: Path, language, names):
    entries = AssistantDesktop.default_shortcut_entries(language, home=tmp_path, workspace_candidates=(tmp_path,))
    assert [entry["name"] for entry in entries] == names


@pytest.mark.parametrize("language, new, copied", [("zh-CN", "自定义 CLI", "自定义 CLI 副本"),
                                                   ("en-US", "Custom CLI", "Custom CLI copy"),
                                                   ("ja-JP", "カスタム CLI", "カスタム CLI コピー")])
def test_a_command_line_model_and_its_copy(tmp_path: Path, language, new, copied):
    saved = default_settings(workspace_root=str(tmp_path), artifact_root=str(tmp_path))
    saved["preferences"]["language"] = language
    controller = SimpleNamespace(store=SimpleNamespace(load=lambda recover_corruption: {"settings": deepcopy(saved)}))
    service = prepare(controller, action="new")["service"]
    assert service["display_name"] == new
    service["executable"] = "tool.exe"
    assert prepare(controller, action="copy", payload=service)["service"]["display_name"] == copied


@pytest.mark.parametrize("language, title", [("zh-CN", "新对话 · 副本"), ("en-US", "New conversation · copy"),
                                             ("ja-JP", "新しい会話 · コピー")])
def test_the_copy_of_a_conversation(tmp_path: Path, language, title):
    workspace = ResearchWorkspace(tmp_path / "workspace", language_settings_get=settings(language))
    try:
        thread = workspace.thread_create(project="default", title="")
        assert workspace.conversations.duplicate(thread["id"], thread["revision"])["title"] == title
    finally:
        workspace.close()

"""Installs the shipped memo-research Skill into agents' own skills folders.

COMPATIBILITY (兼容): Claude Code, Codex, Grok Build (formerly Cursor), Antigravity, GitHub Copilot, OpenCode,
DeepSeek Harness and CodeBuddy each read Skills from their own folders. Callers: the settings page
(memo_skill_targets, _install, _pick_folder, _forget in desktop/api/research_memo.py), an Agent's switch
(agent_connect.py installs on and removes off) and desktop_handoff (agents.py, SKILL_FOLDERS).
tests/test_skill_install.py installs into each. Keep an agent even if nothing here names its folder: the agent does.

An agent is present when its home folder (or one of ALSO_HOMES) exists. A copy already there, or one taken out, is
moved to the backups first; nothing is installed, updated or taken out without a click.
"""
import hashlib
import json
import shutil
import time
from pathlib import Path

SKILL = 'memo-research'
IGNORED = shutil.ignore_patterns('__pycache__', '*.pyc')

# Where each agent keeps Skills: 'skills' under the user's home (installed by the settings page),
# 'project' inside a project folder (desktop_handoff copies the Skill there). Checked 2026-11-21:
# agentskills.io and the skills CLI agent table (unpkg.com/skills@1.5.9/README.md); DeepSeek Harness
# from its dsh setup notes, CodeBuddy from Tencent Cloud's CodeBuddy Skills documentation. Antigravity
# (in place of Gemini CLI, which personal subscriptions no longer get), checked 2026-12-07 at antigravity.google/docs/skills
# and /docs/mcp: the App, the IDE and the CLI read global Skills from ~/.gemini/config/skills, a project's from
# .agents/skills; their own folders are ~/.gemini/antigravity (App and IDE) and ~/.gemini/antigravity-cli (CLI).
# Cursor is Grok Build since 2026-11-30 (thenewstack.io/spacex-cursor-grok-build); its id stays 'cursor', so accesses
# and settings that name it still find it. Its documentation (docs.grok.com/build, agents window > customization > MCP,
# 2026-11-28) still keeps the user's MCP servers in ~/.cursor; a folder of Grok Build's own is not given there, and none
# was on the computer this was checked on (2026-12-07), so only .cursor finds it.
AGENTS = (
    {'id': 'claude-code', 'name': 'Claude Code', 'home': '.claude', 'skills': '.claude/skills', 'project': '.claude/skills'},
    {'id': 'codex', 'name': 'Codex', 'home': '.codex', 'skills': '.codex/skills', 'project': '.agents/skills'},
    {'id': 'cursor', 'name': 'Grok Build', 'home': '.cursor', 'skills': '.cursor/skills', 'project': '.agents/skills'},
    {'id': 'antigravity', 'name': 'Antigravity', 'home': '.gemini/antigravity', 'skills': '.gemini/config/skills', 'project': '.agents/skills'},
    {'id': 'github-copilot', 'name': 'GitHub Copilot', 'home': '.copilot', 'skills': '.copilot/skills', 'project': '.agents/skills'},
    {'id': 'opencode', 'name': 'OpenCode', 'home': '.config/opencode', 'skills': '.config/opencode/skills', 'project': '.agents/skills'},
    {'id': 'deepseek-harness', 'name': 'DeepSeek Harness', 'home': '.dsh', 'skills': '.dsh/skills', 'project': '.dsh/skills'},
    {'id': 'codebuddy', 'name': 'CodeBuddy', 'home': '.codebuddy', 'skills': '.codebuddy/skills', 'project': '.codebuddy/skills'},
)
# Agents with no Skills folder of their own, listed with the others on Settings › Agent Access (agent_connect.py) and
# named by accesses: the Claude app's chat and Cowork, which take Skills from the user's account and, in Cowork, from
# ~/.claude/skills, Claude Code's folder (checked 2026-12-08 in the app's code).
APPS = ({'id': 'claude-desktop', 'name': 'Claude Desktop'},)
# The project folders, in the table's order: a hand-off folder carries one copy of the Skill in each.
PROJECT_FOLDERS = tuple(dict.fromkeys(a['project'] for a in AGENTS))
# Other home folders an agent may have alone: the Antigravity CLI without the App or the IDE.
ALSO_HOMES = {'antigravity': ('.gemini/antigravity-cli',)}


def present(home, agent):
    """Whether one of the agent's home folders is in this home."""
    return any((Path(home) / folder).is_dir() for folder in (agent['home'], *ALSO_HOMES.get(agent['id'], ())))


def backup_folder(root, label):
    """A new folder root/<time>-<label>/ for what is about to be replaced or taken out (a suffix when two come
    within a second)."""
    base = Path(root) / (time.strftime('%Y%m%d-%H%M%S') + '-' + label)
    folder, n = base, 1
    while folder.exists():
        folder, n = base.with_name(f'{base.name}-{n}'), n + 1
    folder.mkdir(parents=True)
    return folder


def tree_hash(folder):
    """One hash of a Skill folder's files (paths and bytes), compiled Python left out."""
    digest = hashlib.sha256()
    for path in sorted(p for p in Path(folder).rglob('*') if p.is_file()
                       and '__pycache__' not in p.parts and p.suffix != '.pyc'):
        digest.update(path.relative_to(folder).as_posix().encode() + b'\0' + path.read_bytes() + b'\0')
    return digest.hexdigest()


def state(target, shipped_hash):
    """'missing', 'current' (the same files as the shipped Skill) or 'different'."""
    if not (Path(target) / 'SKILL.md').is_file():
        return 'missing'
    return 'current' if tree_hash(target) == shipped_hash else 'different'


class SkillTargets:
    """The agents and chosen folders the Skill can be installed into. shipped: the Skill folder that
    comes with Memorive; data: Memorive's folder for the chosen folders (skill_targets.json) and the
    backups; home: the user's home folder."""

    def __init__(self, shipped, data, home):
        self.shipped, self.data, self.home = Path(shipped), Path(data), Path(home)

    def _folders(self):
        path = self.data / 'skill_targets.json'
        return json.loads(path.read_text(encoding='utf-8'))['folders'] if path.is_file() else []

    def _save_folders(self, folders):
        self.data.mkdir(parents=True, exist_ok=True)
        (self.data / 'skill_targets.json').write_text(json.dumps({'folders': folders}, ensure_ascii=False, indent=1),
                                                       encoding='utf-8')

    def targets(self):
        """The agents present on this computer (or with the Skill already installed) and the chosen
        folders, each with where the Skill goes and its state."""
        shipped = tree_hash(self.shipped)
        agents = []
        for agent in AGENTS:
            target = self.home / agent['skills'] / SKILL
            if present(self.home, agent) or target.is_dir():
                agents.append({'id': agent['id'], 'name': agent['name'], 'path': str(target), 'state': state(target, shipped)})
        folders = [{'path': str(Path(f) / SKILL), 'folder': f, 'state': state(Path(f) / SKILL, shipped)}
                   for f in self._folders()]
        return {'skill': SKILL, 'agents': agents, 'folders': folders}

    def choose(self, folder):
        """A skills folder the person picked in the folder window: remembered, then installed into. This is
        the only way a new folder is added; the page itself can name only folders already remembered."""
        skills = Path(folder)
        if skills.name == SKILL:   # the person chose the Skill's own folder, not the folder of Skills
            skills = skills.parent
        folders = self._folders()
        if str(skills) not in folders:
            self._save_folders(folders + [str(skills)])
        return self.install(folder=str(skills))

    def install(self, agent=None, folder=None):
        """Install the shipped Skill for one agent (its id) or into one remembered folder (see choose). A copy
        already there is moved to backups/<time>-<name>/ first."""
        if agent is not None:
            skills, label = self._skills(agent), agent
        else:
            # A script in the page could otherwise copy the Skill into, and move a folder out of, any path.
            if folder not in self._folders():
                raise ValueError('SKILL_FOLDER_NOT_CHOSEN')
            skills = Path(folder)
            label = 'folder-' + hashlib.sha256(str(skills).encode()).hexdigest()[:8]
        target = skills / SKILL
        from tempfile import TemporaryDirectory

        skills.mkdir(parents=True, exist_ok=True)
        with TemporaryDirectory(dir=skills) as staging:
            replacement = Path(staging) / SKILL
            shutil.copytree(self.shipped, replacement, ignore=IGNORED)
            backup = None
            if target.exists():
                backup = backup_folder(self.data / 'skill_backups', label)
                shutil.move(str(target), str(backup / SKILL))
            try:
                replacement.rename(target)
            except OSError:
                if backup is not None and not target.exists():
                    shutil.move(str(backup / SKILL), str(target))
                    backup.rmdir()
                raise
        return self.targets()

    def remove(self, agent):
        """Take the Skill out of one agent's skills folder (its id): moved to backups/<time>-<id>/, as install moves
        a copy it replaces."""
        target = self._skills(agent) / SKILL
        if target.exists():
            shutil.move(str(target), str(backup_folder(self.data / 'skill_backups', agent) / SKILL))

    def _skills(self, agent):
        entry = next((a for a in AGENTS if a['id'] == agent), None)
        if entry is None:
            raise ValueError('SKILL_AGENT_UNKNOWN')
        return self.home / entry['skills']

    def forget(self, folder):
        """Stop listing a chosen folder (the Skill stays in it)."""
        self._save_folders([f for f in self._folders() if f != folder])
        return self.targets()

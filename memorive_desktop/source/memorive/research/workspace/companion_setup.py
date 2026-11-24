"""What the window does so that a companion is quickly in place (settings, Connections and sync): the folders Obsidian and Zotero
use on this computer, to choose from; the companion put into a vault; and whether there is a connection that a companion may call.

Read only, and only when the user opens that form: the list of vaults Obsidian keeps, and Zotero's own note of where its data
and linked files are. Written: the companion's folder of the vault the user named, nothing else in it.
"""
import configparser
import json
import os
import re
import sqlite3
from pathlib import Path

from memorive.platform.windows_paths import windows_io_path

COMPANION = 'memorive-companion'
OBSIDIAN_FILES = ('main.js', 'manifest.json', 'styles.css')


def places():
    """{provider: [{name, path, attachments}]}, the likely one first."""
    roaming = Path(os.environ.get('APPDATA') or Path.home() / 'AppData/Roaming')
    return {'obsidian': vaults(roaming / 'obsidian/obsidian.json'), 'zotero': libraries(roaming / 'Zotero/Zotero', Path.home() / 'Zotero')}


def vaults(register):
    """The vaults Obsidian knows, the one opened last first."""
    try:
        known = json.loads(register.read_text('utf-8'))['vaults'].values()
        rows = sorted((v for v in known if isinstance(v.get('path'), str)), key=lambda v: -(v.get('ts') or 0))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return []
    return [{'name': Path(v['path']).name, 'path': v['path'], 'attachments': []} for v in rows if (Path(v['path']) / '.obsidian').is_dir()]


def libraries(program, usual):
    """The data folders of Zotero's profiles, the default profile's first, each with its folder of linked files."""
    profiles = configparser.ConfigParser(interpolation=None)
    try:
        profiles.read(program / 'profiles.ini', 'utf-8')
    except (OSError, configparser.Error, UnicodeDecodeError):
        return []
    found = []
    for name in sorted(profiles.sections(), key=lambda s: profiles[s].get('Default') != '1'):
        row = profiles[name]
        if not name.startswith('Profile') or not row.get('Path'):
            continue
        folder = program / row['Path'] if row.get('IsRelative') == '1' else Path(row['Path'])
        chosen = preferences(folder / 'prefs.js')
        data = Path(chosen['dataDir']) if chosen.get('useDataDir') == 'true' and chosen.get('dataDir') else usual
        linked = chosen.get('baseAttachmentPath')
        if (data / 'zotero.sqlite').is_file() and str(data) not in {f['path'] for f in found}:
            found.append({'name': data.name, 'path': str(data), 'attachments': [linked] if linked and Path(linked).is_dir() else []})
    return found


def preferences(file):
    """Zotero's own note of where its data and its linked files are."""
    try:
        text = file.read_text('utf-8')
    except (OSError, UnicodeDecodeError):
        return {}
    made = {}
    for name, value in re.findall(r'^user_pref\("extensions\.zotero\.(dataDir|useDataDir|baseAttachmentPath)", (.+)\);\r?$', text, re.M):
        try:
            said = json.loads(value)
        except ValueError:
            continue
        made[name] = said if isinstance(said, str) else json.dumps(said)
    return made


def install_obsidian(shipped, vault):
    """Put the companion's files into a vault, over an earlier version; its settings (data.json) stay."""
    settings = Path(vault) / '.obsidian'
    if not windows_io_path(settings).is_dir():
        raise ValueError('VAULT_NOT_OPENED')
    folder, before = settings / 'plugins' / COMPANION, installed(vault)
    windows_io_path(folder).mkdir(parents=True, exist_ok=True)
    for name in OBSIDIAN_FILES:
        target = windows_io_path(folder / name)
        fresh = target.with_name(name + '.new')
        fresh.write_bytes((Path(shipped) / name).read_bytes())
        os.replace(fresh, target)
    return {'status': 'INSTALLED', 'path': str(folder), 'version': installed(vault), 'before': before}


def installed(vault):
    """The version of the companion in a vault, or None."""
    try:
        return json.loads(windows_io_path(Path(vault) / '.obsidian/plugins' / COMPANION / 'manifest.json').read_text('utf-8'))['version']
    except (OSError, ValueError, KeyError):
        return None


def connected(workspace):
    """Whether a research workspace has a connection a companion may call; it is not opened for that."""
    file = Path(workspace) / 'research_workspace_v1.sqlite3'
    if not file.is_file():
        return False
    try:
        db = sqlite3.connect(file.as_uri() + '?mode=ro', uri=True, timeout=2)
        try:
            return db.execute("SELECT 1 FROM objects WHERE kind='connection' AND json_extract(body,'$.enabled') AND "
                              "json_extract(body,'$.provider') IN ('obsidian','zotero') LIMIT 1").fetchone() is not None
        finally:
            db.close()
    except sqlite3.Error:
        return False

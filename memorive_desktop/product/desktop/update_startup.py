"""Hold the update lock of the data a process opens, and bind an activated update to its profile, before any
user writes."""
from __future__ import annotations
import atexit
import ctypes
from ctypes import wintypes
import functools
import json
import os
from pathlib import Path
import re
import sys

_lease = None
_active = None


def _bound(place):
    """Whether the update records say which data this program opens. Until an update was activated they
    do not: a first binding may have stopped before binding.json was written, and a portable copy moved
    together with its records still has the binding of its old place. Such a program starts on its own
    data, as if it had never looked for updates."""
    from product_identity import _binding_json, _same_path
    if any((place.updates/name).exists() for name in ('active-profile.json', 'activation-gate.json')):
        return True
    binding = place.updates/'binding.json'
    return binding.exists() and _same_path(_binding_json(binding).get('program_root'), place.program)


def _bound_data(place, binding):
    """The data an update binding names and the profile in it."""
    from product_identity import _owned_path, _same_path
    data = _owned_path(binding.get('data_root'))
    profile = _owned_path(binding.get('state_root'))
    if binding.get('schema') != 'MemoriveUpdateBinding-v1' or not _same_path(binding.get('program_root'), place.program) or not profile.is_relative_to(data):
        raise ValueError('UPDATE_STARTUP_BINDING_INVALID')
    return data, profile


def _own_data(place):
    """The data of a program without update records; None while Setup checks a first version, which has none."""
    from product_identity import data_root, profile_namespace
    if place.version is not None and not (place.program/'current.json').exists():
        return None
    return data_root(place, profile_namespace())


def _opens_other_data(data):
    """Whether this process opens other data than the program's own: a console session's, or the made-up data
    with which Setup checks a new version before activating it. It opens none of the user's data, so it needs
    neither the update lock nor to be the active version."""
    if os.environ.get('MEMORIVE_TEST_CONSOLE_DATA_ROOT'):
        return True
    if '--desktop-service-mode' in sys.argv:
        opened = sys.argv[sys.argv.index('--profile-root') + 1]
    elif '--desktop-test-mode' in sys.argv:
        opened = os.environ['LOCALAPPDATA']
    else:
        return False
    return not Path(opened).resolve().is_relative_to(data.resolve())


def _share_lock(data):
    """Open the lock file; returns what closes it again. Shared read handles coexist: the window, the background
    service and agents hold one each. The update helper, Setup and a move of the data need the file for themselves."""
    return lock_file(data/'.memorive-update.lock', share=True)


def lock_file(path, *, share):
    """Open a lock file, which is made if there is none; returns what closes it again. share: with others that share
    it; otherwise alone."""
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    path = os.path.abspath(path)
    lock = kernel.CreateFileW('\\\\?\\' + path, 0x80000000, 1 if share else 0, None, 4, 0x80, None)
    if lock == wintypes.HANDLE(-1).value:
        error = ctypes.get_last_error()
        if error == 32:  # open in a process that does not share it
            raise RuntimeError('UPDATE_MAINTENANCE_IN_PROGRESS')
        raise OSError(None, ctypes.FormatError(error).strip(), path, error)
    return functools.partial(kernel.CloseHandle, lock)


def acquire():
    """Hold the lock of the data this process opens for as long as it runs. Returns the profile an activated
    update selected, None for the program's own; a program that is not the active version stops here."""
    global _lease, _active
    if _lease is not None or not getattr(sys, 'frozen', False):
        return _active
    from active_place import DATA_MOVES, active_place
    from product_identity import _owned_path, _binding_json
    place = active_place(_owned_path(sys.executable))
    if (place.program/DATA_MOVES).exists():
        from data_move.switch import finish_interrupted
        finish_interrupted(place.program)
    binding = profile = None
    if place.updates.exists() and _bound(place):
        binding = _binding_json(place.updates/'binding.json')
        data, profile = _bound_data(place, binding)
    else:
        data = _own_data(place)
    if data is None or _opens_other_data(data):
        return None
    if place.version is None:
        data.mkdir(parents=True, exist_ok=True)  # a portable copy's first start, or one whose data was removed
    release = _share_lock(data)
    try:
        active = None if binding is None else _activated(place, binding, data, profile)
    except BaseException:
        release()
        raise
    _lease, _active = release, active
    atexit.register(release)
    return active


def release():
    """Give up the lock of the data before this process ends: a move of the data needs it for itself."""
    global _lease
    if _lease is not None:
        atexit.unregister(_lease)
        _lease()
        _lease = None


def _activated(place, binding, data, profile):
    """The profile an activated update selected, None if there was no update yet; stops a program that is not
    the active version."""
    from product_identity import _owned_path, _binding_json, _same_path, BINDING, INSTALL_OWNER
    version, program, home = place.version, place.program, place.updates
    if (home/'activation-gate.json').exists():
        raise RuntimeError('UPDATE_RECOVERY_REQUIRED')
    owner = _binding_json(program/'install-owner.json')
    if owner.get('owner') != INSTALL_OWNER or not _same_path(owner.get('root'), program):
        raise ValueError('UPDATE_INSTALL_OWNER_INVALID')
    if not (home/'active-profile.json').exists():
        # Binding/checking an existing installation does not activate a new
        # profile. Keep the shared lease but preserve its original selector.
        if not _same_path(binding.get('source_app'), place.app):
            raise ValueError('UPDATE_SOURCE_BINDING_MISMATCH')
        return None
    active = _binding_json(home/'active-profile.json')
    current = _binding_json(program/'current.json')
    if active.get('schema') != 'MemoriveActiveUpdateProfile-v1':
        raise ValueError('UPDATE_ACTIVE_PROFILE_INVALID')
    for record in (current, active):
        if record.get('package_id') != BINDING['package_id'] or not _same_path(record.get('version'), version) or not _same_path(record.get('data_root'), data):
            raise ValueError('UPDATE_ACTIVE_VERSION_MISMATCH')
    if not _same_path(active.get('state_root'), profile):
        raise ValueError('UPDATE_ACTIVE_PROFILE_MISMATCH')
    operation_id = active.get('operation_id', '')
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]{0,63}', operation_id):
        raise ValueError('UPDATE_OPERATION_INVALID')
    operation = _owned_path(home/operation_id)
    plan = _binding_json(operation/'transaction.json')
    if plan.get('stage') != 'COMPLETE' or plan.get('target_package_id') != BINDING['package_id']:
        raise RuntimeError('UPDATE_RECOVERY_REQUIRED')
    # O_EXCL makes this a monotonic latch. Never rewrite it on later starts.
    try:
        with (operation/'writes-opened.json').open('x', encoding='utf8') as stream:
            json.dump(dict(schema='MemoriveUpdateWrites-v1', package_id=BINDING['package_id'], pid=os.getpid()), stream)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        pass
    return dict(status='READY', selection_mode='VERIFIED_UPDATE_CONTINUATION',
                package_id=BINDING['package_id'], state_root=str(profile), program_root=str(program), data_root=str(data))


def profile_selection():
    active = acquire()
    return (Path(active['state_root']), dict(active)) if active else (None, None)


def own_state():
    """The state of this program's own data, wherever that is now: the profile an activated update selected, or the
    one this build starts with."""
    selected, _ = profile_selection()
    if selected is not None:
        return selected
    from active_place import active_place, desktop_folder
    from product_identity import BINDING, _owned_path, private_state
    data = _own_data(active_place(_owned_path(sys.executable)))
    if data is None:
        raise ValueError('MEMO_WORKSPACE_NOT_INITIALIZED')
    desktop = desktop_folder(data/'localappdata')
    if BINDING['channel'] == 'SANDBOX_TEST_ONLY_UNSIGNED':
        return private_state(desktop, BINDING['package_id'])
    return desktop/'state'


def initialize_expressions(state: Path, data: Path | None, source_root: Path):
    """Setup leaves the file when its check box for the expression pack was cleared."""
    if data is None or not (data/'installer-default-expressions.json').exists():
        return
    from memorive.desktop.settings.expression_packs import ExpressionPacks
    from memorive.platform.folders import ProfileFolderManager
    ExpressionPacks.of_profile(source_root, ProfileFolderManager(state/'profile').path_for).not_unless_chosen()


def initialize_language(state: Path, data: Path | None):
    """Apply an installer default only when no settings have ever been created."""
    if data is None or (state/'profile/settings/settings.json').exists():
        return
    from product_identity import _binding_json, _same_path, INSTALL_OWNER
    marker = data/'installer-default-language.json'
    if not marker.exists():
        return
    value = _binding_json(marker)
    if value.get('owner') != INSTALL_OWNER or not _same_path(value.get('data_root'), data) or value.get('language') not in ('zh-CN','en-US','ja-JP'):
        raise ValueError('INSTALLER_DEFAULT_LANGUAGE_INVALID')
    from memorive.desktop.settings.store import SettingsStore
    from memorive.desktop.settings.contracts import default_settings
    from memorive.platform.folders import ProfileFolderManager
    folders = ProfileFolderManager(state/'profile')
    def defaults():
        settings = default_settings(workspace_root=str(folders.path_for('WORKSPACE')),
                                    artifact_root=str(folders.path_for('ARTIFACTS')))
        settings['preferences']['language'] = value['language']
        return settings
    SettingsStore(folders.path_for('SETTINGS'), default_factory=defaults).load(recover_corruption=False)

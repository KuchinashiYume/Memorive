"""The local window address attached to a successful Agent evidence read."""
from hashlib import sha256
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlencode


PORT_FILE = 'desktop-evidence.port'


WINDOW_PORT = 'desktop-window.port'


def event_prefix(workspace):
    # Both sides use the names the desktop gives to this particular data folder.
    key = sha256(str(workspace.resolve()).casefold().encode('utf8')).hexdigest()[:24]
    return 'Local\\Memorive.Citations.' + key


def start_packaged_listener(workspace):
    """The shipped launcher receives local clicks even after the desktop exits."""
    import _winapi
    from memorive.platform.program_entry import program_file

    prefix = event_prefix(workspace)
    ready = _winapi.CreateEventW(None, True, False, prefix + '.listening')
    try:
        if _winapi.WaitForSingleObject(ready, 0) == _winapi.WAIT_OBJECT_0:
            return
        helper = Path(sys._MEIPASS) / 'update' / 'Memorive.Launcher.exe'
        subprocess.Popen([str(helper), '--memo-evidence-links', str(workspace),
                          str(program_file()), prefix], close_fds=True)
        if _winapi.WaitForSingleObject(ready, 10000) != _winapi.WAIT_OBJECT_0:
            raise RuntimeError('EVIDENCE_LISTENER_UNAVAILABLE')
    finally:
        _winapi.CloseHandle(ready)


def desktop_link(workspace, arguments):
    try:
        port = int((workspace / PORT_FILE).read_text('ascii'))
    except FileNotFoundError:  # a standalone workspace has no desktop window
        return {}
    return {'desktop_url': f'http://127.0.0.1:{port}/evidence?{urlencode(arguments)}'}

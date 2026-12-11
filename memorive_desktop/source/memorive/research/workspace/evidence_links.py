"""The local window address attached to a successful Agent evidence read."""
from urllib.parse import urlencode


PORT_FILE = 'desktop-evidence.port'


def desktop_link(workspace, arguments):
    try:
        port = int((workspace / PORT_FILE).read_text('ascii'))
    except FileNotFoundError:  # a standalone workspace has no desktop window
        return {}
    return {'desktop_url': f'http://127.0.0.1:{port}/evidence?{urlencode(arguments)}'}

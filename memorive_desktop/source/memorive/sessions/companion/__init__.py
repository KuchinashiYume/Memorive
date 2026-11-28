"""The browser extension that records web AI conversations (extension/) and its desktop side:
browsers.py, site_profiles.py (official chat sites, also used by the session controller and archive)
and desktop.py (BrowserCompanionDesktop, built by ProductApi).
"""

from pathlib import Path


def extension_root() -> Path:
    return (Path(__file__).resolve().parent / "extension").resolve()


__all__ = []

# COMPATIBILITY (兼容): names this package offered before, kept for code that imports them here.
__all__ = [*__all__, 'extension_root']

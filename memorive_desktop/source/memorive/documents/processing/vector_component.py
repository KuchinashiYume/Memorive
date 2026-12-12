"""The optional local index runtime of the Windows distribution."""
from functools import cache
from hashlib import file_digest
import json
from pathlib import Path
import sys


def matches(folder, manifest):
    """Only accept the complete companion of this build, including its native libraries."""
    if not folder.is_dir():
        return False
    try:
        expected = json.loads(manifest.read_text("utf8"))
        files = {p.relative_to(folder).as_posix(): p for p in folder.rglob("*") if p.is_file()}
        if not isinstance(expected, dict) or not expected or files.keys() != expected.keys():
            return False
        for name, path in files.items():
            with path.open("rb") as stream:
                if file_digest(stream, "sha256").hexdigest() != expected[name]:
                    return False
    except (OSError, ValueError):
        return False
    return True


@cache
def available():
    """Source installations manage dependencies with Python. Frozen builds load the companion once."""
    if not getattr(sys, "frozen", False):
        return True
    # Setup starts versions/<id>/app/Memorive.exe through the stable launcher.
    # A version directory belongs exclusively to its installation manifest.
    from active_place import active_place, portable_folder
    place = active_place(sys.executable)
    home = portable_folder(place.program) if place.portable else place.program
    folder = home / "Memorive-vectors"
    if not matches(folder, Path(sys._MEIPASS) / "vector-files.json"):
        return False
    sys.path.append(str(folder))
    return True

"""The command with which other programs (agents, plugins, a Skill's scripts) start Memorive."""
import sys
from pathlib import Path


def program_file() -> Path:
    """Memorive.exe as other programs should name it. Setup puts an entry into the program folder that starts
    the version in use and passes arguments, input, output and exit code (StableLaunch in
    installer/windows/update_entry.cs); the file of one version no longer starts once another is in use. A
    portable copy is named by its own file: updating it puts the same entry in that place."""
    from active_place import active_place  # product/desktop, part of the packaged program
    place = active_place(sys.executable)
    entry = place.program / Path(sys.executable).name
    if place.version is not None and entry.is_file() and (place.program / 'memorive-launch.json').is_file():
        return entry
    return Path(sys.executable)


def program_command(option, script) -> list[str]:
    """The command that runs Memorive.exe with this option; run from source, the script that does the same."""
    if getattr(sys, 'frozen', False):
        return [str(program_file()), option]
    return [sys.executable, str(script)]

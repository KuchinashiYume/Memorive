"""Runs the memo-research Skill's scripts with the Python inside Memorive.exe.

COMPATIBILITY (兼容): an agent without Python runs "Memorive.exe --memo-bridge ..." or
"--memo-sources ..." instead of python <skill>/scripts/...; product/desktop/app.py hands these to
run(), and the callers are agents following SKILL.md and START_HERE.md (transport.json "bridge").
tests/test_skill_runners.py runs it; the other way without Python is the Skill's bin/memo_bridge.exe
(its c/ folder). Memorive.exe is a window program, so START_HERE.md gives a command form that waits
for it and shows output (platform/language/handoff.py). PDFs are read by skill_pdf.py.
"""
import runpy
import sys
from pathlib import Path

SCRIPTS = {'--memo-bridge': 'memo_bridge.py', '--memo-sources': 'sources.py'}


def integrations_root():
    """The integrations shipped with the app: beside Memorive.exe when packaged,
    memorive_desktop/integrations when run from source."""
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).parent / 'integrations'
    return Path(__file__).resolve().parents[4] / 'integrations'


def run(option, args):
    scripts = integrations_root() / 'skills' / 'memo-research' / 'scripts'
    script = scripts / SCRIPTS[option]
    sys.path.insert(0, str(scripts))   # the scripts import each other (drafts.py)
    import memorive.research.workspace.skill_pdf  # noqa: F401 (sources.py looks for it)
    sys.argv = [str(script), *args]
    try:
        runpy.run_path(str(script), run_name='__main__')
    except SystemExit as exit:
        return exit.code if isinstance(exit.code, int) else (0 if exit.code is None else 1)
    return 0

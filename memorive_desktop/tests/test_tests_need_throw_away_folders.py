"""A script outside pytest that imports a test module, whose helpers write Memorive's logs when run, is stopped
unless MEMORIVE_OPS_ROOT names a throw-away folder (tests/__init__.py). Without the stop such a script once wrote
into the real runtime and admission logs."""
import os
import subprocess
import sys
from pathlib import Path

DESKTOP = Path(__file__).resolve().parents[1]
# What such a script does: put the program and the tests on the path, then import a module with a helper (Desk).
SCRIPT = (f"import sys; sys.path[:0] = [{str(DESKTOP)!r}, {str(DESKTOP / 'source')!r}]; "
          "import tests.test_card_entry_access")


def run_script(**variables):
    """The script in a new Python with this session's environment, less pytest's mark and the ops folder."""
    env = {k: v for k, v in os.environ.items() if k not in ('PYTEST_VERSION', 'MEMORIVE_OPS_ROOT')}
    env.update(variables)
    return subprocess.run([sys.executable, '-c', SCRIPT], env=env, capture_output=True, text=True, timeout=120)


def test_a_script_without_a_throw_away_ops_folder_cannot_import_the_tests():
    done = run_script()
    assert done.returncode != 0
    assert 'ImportError' in done.stderr and 'MEMORIVE_OPS_ROOT is not set' in done.stderr


def test_a_script_with_its_ops_folder_in_a_throw_away_folder_imports_them(tmp_path):
    done = run_script(MEMORIVE_OPS_ROOT=str(tmp_path / 'ops'))
    assert done.returncode == 0, done.stderr

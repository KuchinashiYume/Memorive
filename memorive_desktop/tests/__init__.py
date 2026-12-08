"""The tests and their helpers (Desk, Bench and the like), which build real workspaces.

Memorive writes its runtime log, admission log and review reports under %LOCALAPPDATA%\\Memorive\\runtime\\ops
unless MEMORIVE_OPS_ROOT names another folder (platform/data_folders.py). conftest.py stops a pytest session whose
data folders are real, but a script that imports a test module and runs its helpers with plain python never reaches
conftest.py; one such script wrote into the real logs. So outside pytest this package imports only with
MEMORIVE_OPS_ROOT set: tests run through tools/run_isolated.sh or tests/run_tests.py, which set it, and a one-off
script points every data folder at a throw-away folder before it imports a test module.
"""
import os

# pytest sets PYTEST_VERSION for the length of a session (pytest 8.2 and later); there conftest.py checks every data
# folder, with its own message.
if 'PYTEST_VERSION' not in os.environ and not os.environ.get('MEMORIVE_OPS_ROOT'):
    raise ImportError('the tests need throw-away data folders and MEMORIVE_OPS_ROOT is not set: run them with '
                      'tools/run_isolated.sh, and point every data folder at a throw-away folder before a script '
                      'imports a test module')

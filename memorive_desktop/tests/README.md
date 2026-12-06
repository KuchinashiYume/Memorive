# Tests

Automated tests for the Memorive desktop application. They are not part of the release
packages, and `.gitattributes` keeps them out of GitHub's source archives.

## Running them

Use Git Bash on Windows, or Bash and Git on your platform. Select a Python with the application
dependencies, pytest and pytest-timeout using `MEMORIVE_TEST_PYTHON`. Choose a new output directory
outside the checkout for each run.

```bash
bash memorive_desktop/tools/run_isolated.sh quick --ref HEAD --out ../quick-results
bash memorive_desktop/tools/run_isolated.sh full --ref HEAD --out ../full-results
MEMORIVE_TEST_DATA_DIR="$fixture" bash memorive_desktop/tools/run_isolated.sh real --ref HEAD --out ../real-results
```

The runner exports the revision and restores its tracked tests from Git. Quick covers document
processing, evidence, context, jobs, the service and research questions. Full also runs the PDF and
console suites. Each suite records JUnit, the test digest, counts and skips. Full and quick use
offline settings. Real-file cases skip when the data directory is unset. Real-file reuse requires
a frozen fixture. A caller can supply additional site-local test files using
`MEMORIVE_TEST_SUPPLEMENT` and additional protected data roots using
`MEMORIVE_TEST_PROTECTED_ROOTS` (the system path separator). The legacy invocation accepts
`COMMIT TEST_DIRECTORY OUTPUT_DIRECTORY [pytest arguments...]` for reproducing an existing snapshot.

## Layout

| Folder | Contents |
| --- | --- |
| `tests/` | desktop application: settings, sessions, browser companion, inbox, updates, window |
| `tests/modules/` | the packages under `source/`, one folder per package |
| `tests/characterize/` | recorded behaviour; the expected results are in `golden/` |
| `tests/samples/` | made-up papers, cards and records that several tests read; each folder's README says what is in it |

Some tests skip on purpose: the directory-junction tests outside Windows, and the browser
companion smoke tests when Node.js with Playwright is not installed.

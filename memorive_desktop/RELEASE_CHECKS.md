# v3.01 validation scope

v3.01 differs from v3.00 in the Inbox page, the documents that described it, and the version. The tests of the Inbox, Current Tasks, the Library, the page texts, the help, the release files and the version passed in an isolated environment, and so did those of Memorive-PDF; the full automated test suite was run for v3.00. The installer built from the v3.01 source was run in a sandbox: a new install, and an install over v3.00 whose data held finished, failed and queued papers. After the upgrade the files already in the data folder were unchanged and v3.01 went on with the data of v3.00: the Inbox showed the queued and the failed papers and no Processed list, Current Tasks the finished and the failed task, and Task history a task finished an hour before. The vector component was checked file by file against the program; its files are those of v3.00. The upgrade from v2.01 was tested for v3.00 and not again for v3.01. Going back to v3.00 after v3.01 has written new data was not tested; v3.01 publishes no update index, so users upgrade by installing the new package. Scientific acceptance remains unassessed.

## Checks to run before a release

Run these from the repository root. Each one prints what is wrong and how to fix it.

```powershell
python .\memorive_desktop\tools\build_pages.py --check
python .\memorive_desktop\tools\sync_manifests.py --check
python .\memorive_desktop\tools\check_internal_codes.py
python -m pytest .\memorive_pdf\tests
```

The last runs the tests of Memorive-PDF, which are not among those of the program; it needs the packages of `memorive_pdf/requirements.lock` and pytest. The first two confirm that the UI pages are what their sources under `ui/` generate, script hashes included, and that the file hashes in the manifests match the files. The build stops when they do not.

The third enforces a rule: a release carries no internal development codes. Phase, task and module numbers, build, candidate and run ids, feature codenames and the working name of the project mean nothing to a reader and get in the way of anyone who continues the work. The check reads the name and the text of every published file.

Some names of this kind are saved in users' data or checked by copies that are already installed. They cannot change without a data upgrade, so they are listed in `memorive_desktop/tools/historical_names.json`, each with the reason it stays. The check accepts only what that list covers. A new hit is either renamed or added to the list with its reason; the list should get shorter with each data upgrade.

Codenames that no general pattern can recognise go in a word list of your own, passed with `--words`. Keep that list outside the repository.

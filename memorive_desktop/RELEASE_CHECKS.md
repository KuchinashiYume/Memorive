# v3.00 validation scope

〔待定：最终安装包验收后写。要写：源码测试跑了什么；新装、覆盖 v2.01、便携版、向量组件、卸载和重装各测到哪一步；哪些没有测〕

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

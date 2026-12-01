# v2.00 validation scope

The v2.00 source passed the full automated test suite in an isolated environment. Installers built from the same code were installed in a sandbox (pages, offline exam packs, Skill, portable build, uninstall keeping data, reinstall) and on a clean Windows virtual machine (new install, uninstall keeping data, reinstall with the data unchanged). Upgrades from v1.03 and other earlier versions, and in-app updates and rollbacks, were not tested; v2.00 publishes no update index, so users upgrade by installing the new package. Scientific acceptance remains unassessed.

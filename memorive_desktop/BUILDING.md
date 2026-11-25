# v1.03 release preparation

See PUBLIC_RELEASE.md and RELEASE_NOTES.md for current identity, assets and validation. Publication is pending.

# Build Memorive from source

This repository contains the declared Windows application source, runtime contracts and build tools. Local builds are unsigned review candidates. Published artifacts are identified by their GitHub Release and SHA256 checksums.

## Application

Use Windows x64 and CPython **3.13.14** in a separate virtual environment. Install the exact versions from `requirements-build.lock`; the build refuses unexpected dependency versions or extra packages other than pip. `requirements-build-baseline.lock` is the lock of an earlier build, kept for reference; it is not a current build input. PyMuPDF is not among the packages, and the build stops if any of it is in the package: it belongs to Memorive-PDF, which is built on its own (see below).

Prepare the verified WebView2 SDK directory described below at `G:\Memorive-verified-sdk` (or substitute your own path). Run from the repository root, selecting an output directory outside this checkout that does not already exist:

```powershell
py -3.13 -m venv G:\Memorive-build-env
G:\Memorive-build-env\Scripts\python.exe -m pip install -r .\memorive_desktop\requirements-build.lock
G:\Memorive-build-env\Scripts\python.exe -m pip check
$candidateId = (Get-Content .\memorive_desktop\product\desktop\update_release.json -Raw | ConvertFrom-Json).package_id
G:\Memorive-build-env\Scripts\python.exe -X utf8 .\memorive_desktop\tools\build_memorive.py --output G:\Memorive-build-output --candidate-id $candidateId --installer-toolchain G:\Memorive-verified-sdk
```

`py -3.13` must resolve to the required patch version. `SOURCE_MANIFEST.json` binds source and resource bytes; `BUILD_RESOURCES.json` maps repository-relative inputs into the package. Keep the `contracts/` directory. `--stage-only` validates and stages inputs without compiling an EXE.

The output is `dist/Memorive/Memorive.exe` together with its required `_internal/` directory. The receipt records input hashes, dependency versions and the EXE hash. The build reads no user profile and includes no private test capsule. The released packages also contain exam packs, which are not in the repository (`release_materials/EXAM_PACKS.md`); `--exam-packs <folder>` adds them, and a package without them has no model exams. It uses only the selected Python and Windows directories for native dependency lookup. Windows Visual C++ runtime libraries are prerequisites; unrelated DLLs from developer tools are not build inputs.

## After changing files

The build copies only the files that the manifests list, and stops with `BUILD_INPUT_CHANGED` when a file differs from its recorded sha256. After you change, add or delete files, update the manifests with one command and build again:

```powershell
python .\memorive_desktop\tools\sync_manifests.py
```

It refreshes the hashes of changed files, drops deleted files, and adds new files under `source/`, `product/`, `integrations/`, `memorive_console/` and `memorive_pdf/` to the manifests. It also refreshes the hash list that the installer builder checks its own sources against. The window's page, `product/desktop/bundle_integrated.html`, is generated from the files under `ui/` (see `ui/README.md`). Edit those files, not the page, and run `python .\memorive_desktop\tools\build_pages.py` before `sync_manifests.py`: it rebuilds the page, including the list of script hashes in its Content-Security-Policy. The build stops with `UI_PAGE_NOT_GENERATED` when the page differs from its sources. `--check` reports what is out of date without changing anything. The app loads images, web pages and other resources from the destination that `BUILD_RESOURCES.json` gives, so add an entry there for a new non-Python file under `product/desktop/`; the tool lists such files.

## Memorive-PDF

Memorive-PDF, the program that converts with PyMuPDF what PDFium cannot read, is built on its own from `memorive_pdf/`, in an environment with exactly the packages of its lock:

```powershell
py -3.13 -m venv G:\Memorive-PDF-build-env
G:\Memorive-PDF-build-env\Scripts\python.exe -m pip install -r .\memorive_pdf\requirements.lock
G:\Memorive-PDF-build-env\Scripts\python.exe .\memorive_pdf\build_component.py --output G:\Memorive-PDF-output --upstream G:\Memorive-PDF-upstream
```

The folder given with `--upstream` holds the four source archives named in `memorive_pdf/upstream.json`. The command makes the program and the source package of a release, both for the release page, and downloads nothing. Its version follows `product/desktop/update_release.json` (a test compares them).

## Inventory and installer

Run `memorive_desktop/tools/collect_build_inventory.py --build <build directory> --wheelhouse <wheel directory> --output <new inventory directory>` with the same interpreter. It records dependency metadata, licenses, installed artifacts and hashes. Third-party source archives and license notices must accompany the selected distribution as required by their licenses.

The installer is built from `memorive_desktop/installer/windows/` using the Windows .NET Framework compiler and WebView2 SDK **1.0.3856.49**. Toolchain member sources and hashes are in `release_materials/webview2-toolchain-source.json`. Supply the declared SDK DLLs, loader and `toolchain-source.json` explicitly:

```text
python memorive_desktop/installer/windows/build_installer.py
  --app <build output>/dist/Memorive
  --artifact-manifest <inventory>/artifact-manifest.json
  --toolchain <verified SDK directory>
  --notices memorive_desktop/release_materials
  --output <new installer output directory>
```

The installer checks missing Microsoft prerequisites in System Check, including Visual C++ **x64**. It does not bundle a WebView2 Runtime installer. SDK and Runtime terms are documented separately. Installing the application and deleting user data are separate operations; uninstall retains data by default.

## Revision and verification

This source targets **v1.02**. Build receipts identify the exact source, resources and output bytes under review. Earlier binaries do not represent changed inputs. Historical execution evidence remains tied to its original candidate; a static review or successful build does not establish new runtime acceptance, acceptance on every Windows machine or byte-for-byte reproducibility.

Public names use functional responsibilities, grouped by area under `source/memorive/`, such as `memorive.documents.processing`, `memorive.models.gateway`, `memorive.research.retrieval`, `memorive.documents.card_review` and `memorive.research.workspace`. Original third-party implementation bytes and licenses are preserved. Configurations store opaque credential references; new bindings use the Memorive namespace.

`tools/import_local_settings.py --source-profile <existing profile> --new-profile <new empty profile>` copies only the documented settings files. It validates configuration checksums, refuses an existing destination, and does not read the credential vault or copy documents and conversations. Credential references remain usable only where the original local credential store is available. This is not an automatic migration of a research library.

## Review and export

`tools/export_source_candidate.py --output <new directory outside the repository>` produces a source review candidate from the declared inputs. Review the exact file set before upload. `SOURCE_REVIEW_MANIFEST.json` describes the current reviewed checkout; a Git commit and source archive identify a particular source version.

This revision is prepared for local delivery and has not been authorized for public upload. Local build records retain their candidate status. Follow PUBLISHING.md and RELEASE_CHECKS.md before publication; do not treat historical publication authorization or installation results as acceptance of this revision. The current final review is limited to code and static identity checks, with necessary builds and packaging. Retain recorded failures and unverified runtime items. Production update-key binding and the online distribution chain remain pending. Do not substitute test trust for production trust, alter the existing installation or library, or remove retained test files as part of a build.

## Companion packages

The application build also creates `dist/Memorive/integrations/`, including the Obsidian plugin, Zotero XPI, SDKs and skills. Package them separately with `python memorive_desktop/tools/package_companions.py --output <new directory>`. The source manifest binds these inputs; no host profile or user data is read.

## Offline fixture vector compatibility

The deterministic, model-free fixture embedder now identifies itself as `fixture-hash-vector-v2` after removing an internal label from its domain separator. Older offline fixture vectors must be regenerated with the new profile; the validator rejects the older model identifier instead of silently mixing vector spaces. This does not change provider-backed embeddings or migrate a user's library automatically.

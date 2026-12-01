"""Export one revision and run the quick, full or real-file suites in a private profile."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time

from isolated_results import save, snapshot, suite_result, tree_digest

REPO = Path(__file__).absolute().parents[2]
PREFIX = "memorive_desktop/tests/"
QUICK = ("document_processing_example", "document_cli_formats", "evidence_index", "context_pack_limits", "jobs",
         "invoke_facade", "research_qa_example")
FOLDERS = {
    "LOCALAPPDATA": "localappdata", "APPDATA": "appdata", "HOME": "home", "USERPROFILE": "home",
    "MEMORIVE_VAULT_ROOT": "vault", "MEMORIVE_OPS_ROOT": "ops",
    "MEMORIVE_DOCUMENT_PROCESSING_SANDBOX_ROOT": "docsandbox",
    "MEMORIVE_DOCUMENT_PROCESSING_CHROMA_ROOT": "chroma", "MEMORIVE_RUNTIME_LOG_LOG_DIR": "logs",
}


def arguments(argv):
    if argv and argv[0] not in ("quick", "full", "real", "-h", "--help") and len(argv) >= 3:
        return argparse.Namespace(tier="legacy", ref=argv[0], tests=Path(argv[1]).absolute(),
                                  out=Path(argv[2]), pytest=argv[3:] or ["tests"], prepare=False, fixture_out=None)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tier", choices=("quick", "full", "real"))
    parser.add_argument("--ref", default="HEAD")
    parser.add_argument("--out", type=Path, required=True, help="new or empty directory outside the checkout")
    parser.add_argument("--prepare", action="store_true", help="build a fixture from the supplied real PDFs")
    parser.add_argument("--fixture-out", type=Path)
    args = parser.parse_args(argv)
    if args.prepare != bool(args.fixture_out) or (args.prepare and args.tier != "real"):
        parser.error("--prepare and --fixture-out are used together in the real tier")
    args.tests = None
    return args


def directory_outside(path, roots):
    if any(path.resolve().is_relative_to(root.resolve()) for root in roots):
        raise ValueError(f"output overlaps a protected location: {path}")


def export_tree(repo, commit, target, tests):
    target.mkdir()
    with subprocess.Popen(["git", "-C", str(repo), "archive", commit], stdout=subprocess.PIPE) as git:
        with tarfile.open(fileobj=git.stdout, mode="r|") as archive:
            archive.extractall(target, filter="data")
        # tarfile stops at the end-of-archive blocks; git may still be writing the record padding after them
        # and would block on a full pipe while wait() waits for it.
        git.stdout.read()
        if git.wait():
            raise ValueError("git archive failed")
    destination = target / PREFIX
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    if tests:
        shutil.copytree(tests, destination, ignore=ignore)
        return
    supplement = os.environ.get("MEMORIVE_TEST_SUPPLEMENT")
    if supplement:
        shutil.copytree(supplement, destination, ignore=ignore)
    listing = subprocess.check_output(["git", "-C", str(repo), "ls-tree", "-rz", commit, "--", PREFIX])
    rows = [item.split(b"\t", 1) for item in listing.split(b"\0") if item]
    # export-ignore omits the tests. Git objects win over optional site-local test helpers.
    with subprocess.Popen(["git", "-C", str(repo), "cat-file", "--batch"],
                          stdin=subprocess.PIPE, stdout=subprocess.PIPE) as blobs:
        for metadata, name in rows:
            blob = metadata.split()[-1]
            blobs.stdin.write(blob + b"\n")
            blobs.stdin.flush()
            oid, kind, length = blobs.stdout.readline().split()
            if oid != blob or kind != b"blob":
                raise ValueError("could not read tracked test")
            path = target / name.decode()
            path.parent.mkdir(parents=True, exist_ok=True)
            data = blobs.stdout.read(int(length))
            if len(data) != int(length) or blobs.stdout.read(1) != b"\n":
                raise ValueError("incomplete tracked test")
            path.write_bytes(data)
        blobs.stdin.close()
        if blobs.wait():
            raise ValueError("git cat-file failed")


def sandbox_environment(sandbox, temp, protected, args):
    env = dict(os.environ)
    for name in list(env):
        if (name.endswith(("_API_KEY", "_AUTH_TOKEN", "_ACCESS_TOKEN", "_CUSTOM_HEADERS"))
                or name in ("PYTEST_ADDOPTS", "CODEX_HOME", "CLAUDE_CONFIG_DIR",
                            "ANTHROPIC_BASE_URL", "OPENAI_BASE_URL", "MEMORIVE_TEST_PREPARE",
                            "MEMORIVE_TEST_FIXTURE_OUT", "MEMORIVE_TEST_RUN_DIR",
                            "MEMORIVE_TEST_CODEX_HOME", "MEMORIVE_TEST_CLAUDE_CONFIG_DIR")):
            env.pop(name)
    for name, folder in FOLDERS.items():
        path = sandbox / folder
        path.mkdir(exist_ok=True)
        env[name] = str(path)
    env.update(TEMP=str(temp), TMP=str(temp), TMPDIR=str(temp), PYTHONDONTWRITEBYTECODE="1",
               MEMORIVE_TEST_PROTECTED_ROOTS=os.pathsep.join(map(str, protected)),
               MEMORIVE_TEST_TIER=args.tier, MEMORIVE_TEST_RUN_DIR=str(args.out.absolute()))
    if args.tier == "quick":
        env.pop("MEMORIVE_TEST_DATA_DIR", None)
    offline_proxy = "http://127.0.0.1:9"
    if not args.prepare:
        env.update(HTTP_PROXY=offline_proxy, HTTPS_PROXY=offline_proxy, ALL_PROXY=offline_proxy,
                   NO_PROXY="127.0.0.1,localhost,::1", HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")
    else:
        env.update(MEMORIVE_TEST_PREPARE="1", MEMORIVE_TEST_FIXTURE_OUT=str(args.fixture_out.absolute()))
        for key in ("CODEX_HOME", "CLAUDE_CONFIG_DIR"):
            # Use only the CLI profiles explicitly selected for this preparation.
            if os.environ.get("MEMORIVE_TEST_" + key):
                env[key] = os.environ["MEMORIVE_TEST_" + key]
    return env


def run_suite(name, paths, desktop, out, env, digest, commit):
    out.mkdir(exist_ok=True)
    options = ["-q", "-p", "no:cacheprovider", "--continue-on-collection-errors", "--tb=short", "--timeout=120"]
    if name in ("pdf", "console"):
        options += ["-p", "tests.conftest"]
    command = [sys.executable, "-m", "pytest", *options, *paths, f"--junitxml={out / 'junit.xml'}"]
    start = time.monotonic()
    with (out / "pytest.log").open("wb") as log:
        code = subprocess.call(command, cwd=desktop, env=env, stdout=log, stderr=subprocess.STDOUT)
    result = suite_result(out, code)
    result.update(source_commit=commit, tests_sha256=digest, seconds=round(time.monotonic()-start, 2))
    (out / "tests_sha256.txt").write_text(digest + "\n", encoding="ascii")
    (out / "source_commit.txt").write_text(commit + "\n", encoding="ascii")
    save(out / "summary.json", result)
    print(name, code, result["counts"], flush=True)
    return result


def main(argv):
    args = arguments(argv)
    # Git Bash may drop an empty GIT_CONFIG_VALUE while forwarding its count to native tools.
    # The checkout and temporary repositories must use their own configuration.
    for name in list(os.environ):
        if name.startswith("GIT_CONFIG_"):
            os.environ.pop(name)
    os.environ.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, GIT_TERMINAL_PROMPT="0")
    out = args.out.absolute()
    repo = Path(os.environ.get("MEMORIVE_TEST_REPOSITORY", REPO)).absolute()
    protected = [Path(s).absolute() for s in os.environ.get("MEMORIVE_TEST_PROTECTED_ROOTS", "").split(os.pathsep) if s]
    if os.environ.get("LOCALAPPDATA"):
        protected.append(Path(os.environ["LOCALAPPDATA"]) / "Memorive")
    protected.append(Path.home() / ".memorive")
    sources = [repo, REPO, *protected]
    data = os.environ.get("MEMORIVE_TEST_DATA_DIR", "").strip()
    if args.prepare and not data:
        raise ValueError("real --prepare requires MEMORIVE_TEST_DATA_DIR with source PDFs")
    if data:
        sources.append(Path(data))
        if args.tier in ("full", "real") and not Path(data).is_dir():
            raise ValueError("MEMORIVE_TEST_DATA_DIR does not name a directory")
        if args.tier in ("full", "real") and not args.prepare and not (Path(data) / "manifest.sha256").is_file():
            raise ValueError("expected a frozen fixture; use real --prepare to build one from PDFs")
    directory_outside(out, sources)
    if args.prepare:
        directory_outside(args.fixture_out, [*sources, out])
        directory_outside(out, [args.fixture_out])
        checkpoint = os.environ.get("MEMORIVE_FIXTURE_CHECKPOINT")
        if checkpoint:
            checkpoint = Path(checkpoint)
            directory_outside(checkpoint, [*sources, out, args.fixture_out])
            for source in [*sources, out, args.fixture_out]:
                directory_outside(source, [checkpoint])
    if out.exists() and any(out.iterdir()):
        raise ValueError("output directory must be new or empty")
    out.mkdir(parents=True, exist_ok=True)
    ref = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "--verify", "--end-of-options",
                                   args.ref + "^{commit}"], text=True).strip()
    tree = out / "tree"
    export_tree(repo, ref, tree, args.tests)
    desktop = tree / "memorive_desktop"
    exam_assets = os.environ.get("MEMO_EXAM_ASSETS")
    if exam_assets:
        shutil.copytree(exam_assets, desktop / "source/memorive_model_evaluation/assets")
        (out / "exam_assets.txt").write_text(str(exam_assets) + "\n", encoding="utf-8")
    digest = tree_digest(desktop / "tests")
    if args.tier == "legacy":
        selection = args.pytest
    elif args.tier == "quick":
        selection = [f"tests/test_{key}.py" for key in QUICK
                     if key != "document_cli_formats" or (desktop / "tests/test_document_cli_formats.py").is_file()]
    elif args.tier == "real":
        selection = ["tests/real"]
    else:
        selection = ["tests"]
    groups = [("desktop", selection, digest)]
    if args.tier == "full":
        groups.extend([("pdf", ["../memorive_pdf/tests"], tree_digest(tree / "memorive_pdf/tests")),
                       ("console", ["../memorive_console/source"], tree_digest(tree / "memorive_console/source", "test_*.py"))])
    base = os.environ.get("MEMORIVE_TEST_SANDBOX_PARENT")
    if base:
        directory_outside(Path(base), sources)
        Path(base).mkdir(parents=True, exist_ok=True)
    results = {}
    before = snapshot(protected)
    save(out / "real_before.json", before)
    with tempfile.TemporaryDirectory(prefix="mi_", dir=base, ignore_cleanup_errors=True,
                                     delete=os.environ.get("KEEP_SANDBOX") != "1") as sb, \
         tempfile.TemporaryDirectory(prefix="mt_", ignore_cleanup_errors=True,
                                     delete=os.environ.get("KEEP_SANDBOX") != "1") as tmp:
        sandbox = Path(sb)
        temp = sandbox / "tmp" if os.environ.get("MEMO_TEST_TMP") == "sandbox" else Path(tmp)
        temp.mkdir(exist_ok=True)
        (out / "sandbox.txt").write_text(f"sandbox {sandbox}, temp {temp}\n", encoding="utf-8")
        env = sandbox_environment(sandbox, temp, protected, args)
        for name, paths, test_digest in groups:
            dest = out / name if len(groups) > 1 else out
            results[name] = run_suite(name, paths, desktop, dest, env, test_digest, ref)
    after = snapshot(protected)
    for path, item in after.items():
        item["changed"] = item != before.get(path)
    save(out / "real_after.json", after)
    changed = any(item["changed"] for item in after.values())
    code = next((item["pytest_exit_code"] for item in results.values() if item["pytest_exit_code"]), 0)
    result = dict(results["desktop"], tier=args.tier, suites=results,
                  real_data_folders_changed=changed, exit_code=10 if changed else code)
    if args.prepare and code == 0 and not (args.fixture_out / "manifest.sha256").is_file():
        code = 3
        result["exit_code"] = 10 if changed else code
        result["setup_error"] = "fixture preparation returned without a sealed manifest"
    if args.tier == "real":
        result["real_data_status"] = ("not_run_missing_data" if not data else
                                      "failed" if code else "executed")
    (out / "source_commit.txt").write_text(ref + "\n", encoding="ascii")
    (out / "tests_sha256.txt").write_text(digest + "\n", encoding="ascii")
    save(out / "summary.json", result)
    return result["exit_code"]


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (OSError, ValueError, subprocess.CalledProcessError, tarfile.TarError) as exc:
        print(f"isolated test setup failed: {exc}", file=sys.stderr)
        sys.exit(3)

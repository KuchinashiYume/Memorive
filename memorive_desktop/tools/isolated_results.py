"""Identities and result receipts for isolated test runs."""
from __future__ import annotations

from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import xml.etree.ElementTree as ET


def save(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def tree_digest(root: Path, pattern: str = "*") -> str:
    digest = hashlib.sha256()
    for path in sorted(root.rglob(pattern)):
        if path.is_file() and "__pycache__" not in path.parts:
            digest.update(path.relative_to(root).as_posix().encode() + b"\0")
            digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def snapshot(roots: list[Path]) -> dict:
    """Keep the original entry count and newest mtime. Read metadata only."""
    result = {}
    for root in roots:
        count = newest = 0
        for parent, folders, files in os.walk(root):
            for name in [*folders, *files]:
                try:
                    modified = (Path(parent) / name).stat().st_mtime_ns
                except FileNotFoundError:
                    continue
                count += 1
                newest = max(newest, modified)
        result[str(root)] = dict(exists=root.is_dir(), entries=count, newest_ns=newest)
    return result


def suite_result(out: Path, code: int) -> dict:
    counts = dict(passed=0, failed=0, errors=0, skipped=0)
    skips = Counter()
    problems = []
    junit = out / "junit.xml"
    if junit.is_file():
        for case in ET.parse(junit).getroot().iter("testcase"):
            kind = "passed"
            for tag, key in (("failure", "failed"), ("error", "errors"), ("skipped", "skipped")):
                detail = case.find(tag)
                if detail is not None:
                    kind = key
                    if key == "skipped":
                        skips[detail.get("message", "")] += 1
                    else:
                        problems.append(f"{case.get('classname')}::{case.get('name')}")
                    break
            counts[kind] += 1
    log = (out / "pytest.log").read_text(encoding="utf-8", errors="replace")
    stale = re.search(r"known stale, not collected: (\d+) files", log)
    counts["stale_files_not_collected"] = int(stale[1]) if stale else 0
    return dict(pytest_exit_code=code, counts=counts, skipped_reasons=dict(skips),
                failed_or_error=problems, collection_errors=re.findall(r"^_{2,} ERROR collecting (.*?) _+$", log, re.M))

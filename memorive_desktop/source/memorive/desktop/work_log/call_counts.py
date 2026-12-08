"""How many model calls each document task made, for the work log (page_events.py adds them to its task rows).

Read from the call records the model calls leave behind: the call ledger's executions and each document task's own
call files (model_calls, logic_calls), plus the settings' model checks and the model exams. One call recorded in
several places (the ledger and the task's file, by its execution id) counts once. A call counts as external when its
model is an API or command-line model. Records that cannot be read, name no model profile, or name one that is neither
configured nor described by the record itself are left out, and every task's counts are then marked incomplete: the
work log says the number may be short rather than show it as exact. Read only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

KINDS = ("API", "CLI", "LOCAL")


def _clean(value: Any, limit: int = 192) -> str:
    return " ".join(str(value or "").replace("\x00", " ").split())[:limit]


def _integer(value: Any) -> int:
    if isinstance(value, bool):
        return 0
    try:
        return max(0, int(value or 0))
    except (TypeError, ValueError):
        return 0


class JobCallCounts:
    def __init__(self, *, settings_provider: Callable[[], Mapping[str, Any]], local_model_registry: Any,
                 exam_root: Path, core_root: Path, settings_root: Path | None = None) -> None:
        self.settings_provider = settings_provider
        self.local_model_registry = local_model_registry
        self.exam_root = Path(exam_root).resolve(strict=False)
        self.core_root = Path(core_root).resolve(strict=False)
        self.settings_root = Path(settings_root or self.exam_root.parent / "settings").resolve(strict=False)

    def _profile_kinds(self) -> dict[str, str]:
        """The configured model profiles by reference: API services, command-line models and local models."""
        settings = dict(self.settings_provider()).get("settings") or {}
        local = dict(self.local_model_registry.call("local_models.bootstrap", {}))
        kinds: dict[str, str] = {}
        for item in settings.get("model_services") or []:
            if isinstance(item, Mapping) and _clean(item.get("config_id")) and _clean(item.get("model_name")) \
                    and _clean(item.get("provider")):
                kinds[_clean(item.get("config_id"))] = "API"
        for service in settings.get("cli_services") or []:
            for item in (service.get("models") or []) if isinstance(service, Mapping) else []:
                if isinstance(item, Mapping) and _clean(item.get("profile_ref")) and _clean(item.get("model_name")):
                    kinds[_clean(item.get("profile_ref"))] = "CLI"
        for item in local.get("recognized_models") or []:
            if isinstance(item, Mapping) and _clean(item.get("profile_ref")) and _clean(item.get("model_name")):
                kinds[_clean(item.get("profile_ref"))] = "LOCAL"
        return kinds

    @staticmethod
    def _read(path: Path, root: Path) -> dict[str, Any]:
        resolved = path.resolve(strict=True)
        if not resolved.is_relative_to(root) or resolved.stat().st_size > 5_000_000:
            raise ValueError("CALL_RECORD_OUTSIDE_ALLOWLIST")
        value = json.loads(resolved.read_text(encoding="utf-8"))
        if not isinstance(value, dict):
            raise ValueError("CALL_RECORD_INVALID")
        return value

    def _candidate_files(self) -> Iterable[tuple[int, Path, Path, str | None]]:
        """Each call record with its priority (the lowest is read first), its root and the task its folder names."""
        for path in (self.exam_root / "model_call_ledger" / "executions").glob("*.post.json"):
            yield -1, path, self.exam_root, None
        for folder in ("report_profiles", "research_chat_profiles", "research_embedding_profiles"):
            for path in (self.settings_root / folder).glob("*.result.json"):
                yield 1, path, self.settings_root, None
        exam_base = self.exam_root / "workflow_exams"
        if exam_base.is_dir():
            for path in exam_base.glob("*/round-*.result.json"):
                yield 0, path, self.exam_root, path.parent.name
            for folder, priority in (("attempts", 0), ("receipts", 1)):
                for path in exam_base.glob(f"**/{folder}/*.json"):
                    if not path.name.startswith("logical_"):
                        yield priority, path, self.exam_root, None
        if self.core_root.is_dir():
            for path in self.core_root.glob("*/model_calls/call-*.post.json"):
                yield 0, path, self.core_root, path.parent.parent.name
            for path in self.core_root.glob("*/logic_calls/call-*.post.json"):
                yield 0, path, self.core_root, path.parent.parent.name

    def _receipt(self, path: Path, root: Path) -> tuple[dict, dict, dict]:
        wrapper = self._read(path, root)
        pre_path = path.with_name(path.name.replace(".post.json", ".pre.json") if path.name.endswith(".post.json")
                                  else path.name.replace(".result.json", ".json"))
        pre = self._read(pre_path, root) if pre_path != path and pre_path.is_file() else {}
        nested = wrapper.get("execution_receipt")
        return wrapper, pre, dict(nested) if isinstance(nested, Mapping) else wrapper

    def counts(self) -> dict[str, dict[str, Any]]:
        """{job_id: {model_calls, external_model_calls, model_call_counts_complete}} for the tasks with calls."""
        kinds = self._profile_kinds()
        records, left_out = [], False
        for _priority, path, root, inferred_job in sorted(self._candidate_files(), key=lambda row: (row[0], str(row[1]))):
            try:
                records.append((path, inferred_job, *self._receipt(path, root)))
            except (OSError, ValueError, TypeError, KeyError):
                left_out = True
        for _path, _job, wrapper, pre, receipt in records:
            # A profile removed since: the record's own kind and model still say what it was.
            try:
                ref = _clean(wrapper.get("profile_ref") or receipt.get("profile_ref") or pre.get("profile_ref"))
                own = wrapper.get("profile_kind") or receipt.get("profile_kind") or pre.get("profile_kind")
                model = (receipt.get("requested_model") or wrapper.get("requested_model")
                         or pre.get("requested_model") or (pre.get("model") or {}).get("model_name"))
            except (TypeError, AttributeError):
                continue
            if ref and ref not in kinds and own in KINDS and _clean(model):
                kinds[ref] = own
        seen: set[tuple[str, str]] = set()
        calls: list[tuple[str, str]] = []
        for path, inferred_job, wrapper, pre, receipt in records:
            try:
                kind = kinds.get(_clean(wrapper.get("profile_ref") or receipt.get("profile_ref") or pre.get("profile_ref")))
                if kind is None:  # no profile named, or one neither configured nor described
                    left_out = True
                    continue
                physical = _clean(wrapper.get("physical_call_id") or wrapper.get("call_id") or wrapper.get("physical_index")
                                  or wrapper.get("sequence") or pre.get("sequence") or path.stem)
                if path.parent.name == "logic_calls":
                    physical = "logic:" + physical
                execution_id = receipt.get("execution_id") or wrapper.get("execution_id")
                identity = ("native", str(execution_id)) if execution_id else (str(path.parents[1].resolve(strict=False)), physical)
                if identity in seen:
                    continue
                usage = receipt.get("token_usage") or receipt.get("usage") or {}
                usage = usage if isinstance(usage, Mapping) else {}
                output = _integer(usage.get("completion_tokens", usage.get("output_tokens")))
                if _integer(usage.get("reasoning_tokens", usage.get("reasoning_token_count"))) > output:
                    left_out = True  # a record that does not add up
                    continue
                seen.add(identity)
                job_id = _clean(wrapper.get("job_id") or receipt.get("job_id") or pre.get("job_id") or pre.get("run_id")
                                or inferred_job)
                if job_id:
                    calls.append((job_id, kind))
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                left_out = True
        result: dict[str, dict[str, Any]] = {}
        for job_id, kind in calls:
            row = result.setdefault(job_id, {"model_calls": 0, "external_model_calls": 0,
                                             "model_call_counts_complete": not left_out})
            row["model_calls"] += 1
            row["external_model_calls"] += int(kind in ("API", "CLI"))
        return result


__all__ = ["JobCallCounts"]

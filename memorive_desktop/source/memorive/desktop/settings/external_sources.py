"""The external data source settings: the four model-reference slots (LMArena, Epoch AI, OpenRouter, the ECB
reference rates) and the literature sources (literature_sources.py), which research discovery reads through
settings.external_sources_get. Settings keep environment names, not keys.

None of the four slots is fetched any more: the last, the ECB rates, went with the usage panel in 3.00.
COMPATIBILITY (兼容): their settings are still read, validated, exported and imported, and data saved for them is
still listed, so older profiles and settings bundles keep working.
"""
from __future__ import annotations

from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
from threading import RLock
from typing import Any, Mapping
from urllib.parse import urlsplit

from memorive.desktop.settings.contracts import immutable
from memorive.platform.json_files import canonical_sha256
from memorive.platform.sensitive import scan_sensitive
from memorive.models.endpoints import normalize_external_api_base_url
from memorive.desktop.settings.store import SettingsStore

SCHEMA = "ExternalModelReference-v1"
# COMPATIBILITY (兼容): the endpoints older profiles saved for the slot now named LMArena.
LMARENA_ENDPOINT = 'https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset'
LIVEBENCH_ENDPOINT = 'https://raw.githubusercontent.com/LiveBench/livebench.github.io/main/src/App.js'
_REMOVED_LIVEBENCH_ENDPOINT = 'https://raw.githubusercontent.com/LiveBench/new-livebench/main/src/lib/constants.js'
# The only endpoint the exchange-rate slot accepts.
ECB_ENDPOINT = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"

PUBLIC_PRESET_VERSION = "Memorive-PublicModelReferences-v1"
FORMATS = {"ECB_FX_XML", "ARTIFICIAL_ANALYSIS", "EPOCH_CSV_ZIP", "OPENROUTER", "REFERENCE_JSON_V1", "LIVEBENCH_RELEASE",
           "LMARENA_LEADERBOARD"}


def default_sources() -> list[dict[str, Any]]:
    rows = [
        # The slot id stays for existing source bindings; it held Artificial Analysis, then LiveBench (no
        # release after 2026-06-25), now LMArena's text board (CC BY 4.0).
        ("artificial-analysis", "LMArena", "LMARENA_LEADERBOARD", LMARENA_ENDPOINT, "", "ATTRIBUTION_AND_UPSTREAM_LICENSES"),
        ("epoch-ai", "Epoch AI", "EPOCH_CSV_ZIP", "https://epoch.ai/data/benchmark_data.zip", "", "ATTRIBUTION_AND_UPSTREAM_LICENSES"),
        ("openrouter", "OpenRouter", "OPENROUTER", "https://openrouter.ai/api/v1/models", "", "PER_DATASET_LICENSE_REVIEW"),
    ]
    result = [dict(source_id=i, display_name=n, format=f, endpoint=u,
                 credential_env=e, credential_origin=_origin(u) if e else "",
                 enabled=True, refresh_mode="WEEKLY", ttl_days=30,
                 redistribution=l) for i, n, f, u, e, l in rows]
    result.append(dict(source_id="exchange-rates", display_name="ECB 参考汇率", format="ECB_FX_XML",
                       endpoint=ECB_ENDPOINT, credential_env="", credential_origin="",
                       enabled=True, refresh_mode="WEEKLY", ttl_days=7,
                       redistribution="ATTRIBUTION_AND_UPSTREAM_LICENSES"))
    return result


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}".lower()


def public_preset() -> dict[str, Any]:
    return {"version": PUBLIC_PRESET_VERSION, "sha256": canonical_sha256(default_sources()),
            "credential_required": False}


def validate_source(value: Mapping[str, Any]) -> dict[str, Any]:
    if not isinstance(value, Mapping) or set(value) != set(default_sources()[0]):
        raise ValueError("EXTERNAL_SOURCE_FIELDS_INVALID")
    row = immutable(value)
    scan_sensitive(row)
    if row["source_id"] not in {x["source_id"] for x in default_sources()}:
        raise ValueError("EXTERNAL_SOURCE_SLOT_INVALID")
    if not isinstance(row["display_name"], str) or not 1 <= len(row["display_name"].strip()) <= 80:
        raise ValueError("EXTERNAL_SOURCE_NAME_INVALID")
    if row["format"] not in FORMATS or row["refresh_mode"] not in {"MANUAL", "WEEKLY", "DAILY"}:
        raise ValueError("EXTERNAL_SOURCE_FORMAT_INVALID")
    row["endpoint"] = normalize_external_api_base_url(row["endpoint"])
    if row["source_id"] == "exchange-rates":
        if row["format"] != "ECB_FX_XML" or row["endpoint"] != ECB_ENDPOINT or row["credential_env"] or row["credential_origin"]:
            raise ValueError("FX_SOURCE_BINDING_INVALID")
    elif row["format"] == "ECB_FX_XML":
        raise ValueError("FX_SOURCE_SLOT_INVALID")
    if not isinstance(row["enabled"], bool):
        raise ValueError("EXTERNAL_SOURCE_ENABLED_INVALID")
    if type(row["ttl_days"]) is not int or not 1 <= row["ttl_days"] <= 365:
        raise ValueError("EXTERNAL_SOURCE_TTL_INVALID")
    env = row["credential_env"]
    if not isinstance(env, str) or (env and not re.fullmatch(r"[A-Z][A-Z0-9_]{0,95}", env)):
        raise ValueError("EXTERNAL_SOURCE_ENV_NAME_INVALID")
    if (env and row["credential_origin"] != _origin(row["endpoint"])) or (not env and row["credential_origin"]):
        raise ValueError("EXTERNAL_SOURCE_CREDENTIAL_ORIGIN_MISMATCH")
    if row["redistribution"] not in {"LICENSE_REVIEW_REQUIRED", "ATTRIBUTION_AND_UPSTREAM_LICENSES", "PER_DATASET_LICENSE_REVIEW", "USER_LICENSE_REVIEW_REQUIRED"}:
        raise ValueError("EXTERNAL_SOURCE_LICENSE_INVALID")
    return row


class ExternalDataSources:
    def __init__(self, root: Path | str, *, environment: Mapping[str, str] | None = None):
        self.root = Path(root)
        self.writer = SettingsStore(self.root)
        self.path = self.root / "external_sources.json"
        self.environment = os.environ if environment is None else environment
        self.lock = RLock()

    @contextmanager
    def _write_lock(self, filename="external_sources.lock"):
        # OS locks release on process exit, unlike stale create-only lock files.
        if not self.lock.acquire():
            raise ValueError("EXTERNAL_SOURCE_WRITE_IN_PROGRESS")
        try:
            with self._file_lock(filename):
                yield
        finally:
            self.lock.release()

    @contextmanager
    def _file_lock(self, filename):
        with (self.root / filename).open("a+b") as stream:
            stream.seek(0, 2)
            if stream.tell() == 0:
                stream.write(b"0")
                stream.flush()
            stream.seek(0)
            try:
                if os.name == "nt":
                    import msvcrt
                    msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as exc:
                raise ValueError("EXTERNAL_SOURCE_WRITE_IN_PROGRESS") from exc
            try:
                yield
            finally:
                stream.seek(0)
                if os.name == "nt":
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def _load(self) -> dict[str, Any]:
        if not self.path.exists():
            return dict(schema_version="ExternalDataSourceSettings-v2", revision=0, sources=default_sources())
        value = json.loads(self.path.read_text(encoding="utf-8"))
        digest = value.pop("sha256", None)
        if canonical_sha256(value) != digest or value.get("schema_version") not in {"ExternalDataSourceSettings-v1", "ExternalDataSourceSettings-v2"}:
            raise ValueError("EXTERNAL_SOURCE_SETTINGS_HASH_INVALID")
        defaults = {row["source_id"]:row for row in default_sources()}
        accepted, seen = [], set()
        for row in value["sources"]:
            if not isinstance(row, dict) or row.get("source_id") not in defaults or row["source_id"] in seen:
                raise ValueError("EXTERNAL_SOURCE_SLOT_INVALID")
            seen.add(row["source_id"])
            if row.get("endpoint") == _REMOVED_LIVEBENCH_ENDPOINT:   # saved before LiveBench moved
                row = {**row, "endpoint": LIVEBENCH_ENDPOINT}
            if (row["source_id"] == "artificial-analysis" and row.get("format") == "LIVEBENCH_RELEASE"
                    and row.get("endpoint") == LIVEBENCH_ENDPOINT and row.get("display_name") == "LiveBench"):
                # The former built-in LiveBench slot becomes LMArena, keeping the person's schedule.
                row = {**defaults["artificial-analysis"],
                       **{k: row[k] for k in ("enabled", "refresh_mode", "ttl_days") if k in row}}
            # Only absent fields are filled. Invalid values, unknown fields and
            # missing credential-origin bindings still fail validation.
            accepted.append(validate_source({**defaults[row["source_id"]], **row}))
        accepted.extend(deepcopy(row) for key,row in defaults.items() if key not in seen)
        value["sources"] = accepted
        return value

    @staticmethod
    def _source_identity(config):
        return canonical_sha256({k:v for k,v in config.items() if k not in {"refresh_mode", "ttl_days"}})

    # COMPATIBILITY (兼容): earlier versions filed a source's data under these identities.
    def _legacy_identities(self, config):
        return {canonical_sha256(config), canonical_sha256({**config, "refresh_mode":"MANUAL"})}

    def save(self, source: Mapping[str, Any], *, expected_revision: int) -> dict[str, Any]:
        from memorive.desktop.settings import literature_sources
        if source.get("source_id") in {row[0] for row in literature_sources.CATALOG} or "slot_id" in source:
            return literature_sources.save(self, source, expected_revision)
        accepted = validate_source(source)
        with self._write_lock():
            state = self._load()
            if type(expected_revision) is not int or expected_revision != state["revision"]:
                raise ValueError("EXTERNAL_SOURCE_REVISION_CONFLICT")
            before = next(x for x in state["sources"] if x["source_id"] == accepted["source_id"])
            if _origin(before["endpoint"]) != _origin(accepted["endpoint"]) and accepted["credential_env"]:
                # First save the replacement with no credential. A later explicit
                # save binds a key to the newly visible origin.
                raise ValueError("EXTERNAL_SOURCE_CREDENTIAL_ORIGIN_REBIND_REQUIRED")
            state["sources"] = [accepted if x["source_id"] == accepted["source_id"] else x for x in state["sources"]]
            state["revision"] += 1
            state["sha256"] = canonical_sha256(state)
            self.writer.write_json(self.path, state)
        return self.get_state()

    def _latest(self, config: Mapping[str, Any]) -> dict[str, Any] | None:
        directory = self.root / "snapshots" / config["source_id"]
        # A disabled/replaced endpoint cannot keep contributing old scores.
        if not config["enabled"] or not directory.is_dir():
            return None
        identity = self._source_identity(config)
        for path in sorted(directory.glob("*.json"), reverse=True):
            value = json.loads(path.read_text(encoding="utf-8"))
            digest = value.pop("sha256", None)
            if canonical_sha256(value) != digest:
                raise ValueError("EXTERNAL_REFERENCE_CACHE_HASH_INVALID")
            if (value.get("source_identity_sha256") != identity
                    and value.get("config_sha256") not in self._legacy_identities(config)):
                continue
            value["sha256"] = digest
            return value
        return None

    def _last_refresh(self, config):
        index = self.root / "receipts" / "latest" / (config["source_id"] + ".json")
        try:
            row = json.loads(index.read_text(encoding="utf-8"))
            digest = row.pop("sha256")
            if (row.get("schema_version") == "ExternalMetadataLatestRefresh-v1"
                    and canonical_sha256(row) == digest
                    and row.get("source_id") == config["source_id"]
                    and row.get("config_sha256") in self._legacy_identities(config)):
                return {k:row.get(k) for k in (
                    "status", "reason", "requested_at", "record_count",
                    "retry_after", "external_network_calls")}
        except (ValueError, OSError, KeyError, TypeError):
            pass
        for path in sorted((self.root / "receipts").glob("*.result.json"), reverse=True):
            try:
                row = json.loads(path.read_text(encoding="utf-8"))
                digest = row.pop("receipt_sha256")
                if (row.get("schema_version") == "ExternalMetadataFetchReceipt-v1"
                        and canonical_sha256(row) == digest and row.get("source_id") == config["source_id"]
                        and row.get("config_sha256") in self._legacy_identities(config)):
                    try:
                        self._store_last_refresh(config, row)
                    except OSError:
                        pass
                    return {k:row.get(k) for k in (
                        "status", "reason", "requested_at", "record_count",
                        "retry_after", "external_network_calls")}
            except (ValueError, OSError, KeyError, TypeError):
                continue
        return None

    def _store_last_refresh(self, config, row):
        value = {k:row.get(k) for k in (
            "source_id", "config_sha256", "status", "reason", "requested_at",
            "record_count", "retry_after", "external_network_calls")}
        value["schema_version"] = "ExternalMetadataLatestRefresh-v1"
        value["sha256"] = canonical_sha256(value)
        directory = self.root / "receipts" / "latest"
        directory.mkdir(parents=True, exist_ok=True)
        self.writer.write_json(directory / (config["source_id"] + ".json"), value)

    def get_state(self) -> dict[str, Any]:
        from memorive.desktop.settings.literature_sources import projection as literature_projection
        state = self._load()
        sources = []
        for config in state["sources"]:
            cache_error = False
            try:
                cached = self._latest(config)
            except (ValueError, OSError, TypeError, KeyError):
                cached, cache_error = None, True
            date = datetime.fromisoformat(cached["retrieved_at"].replace("Z", "+00:00")) if cached else None
            stale = bool(date and (datetime.now(timezone.utc) - date).total_seconds() > config["ttl_days"] * 86400)
            sources.append(dict(config=config, cached_model_count=len({x["model_id"] for x in cached["records"]}) if cached and config["format"] != "ECB_FX_XML" else 0,
                                cached_currency_count=3 if cached and config["format"] == "ECB_FX_XML" else 0,
                                status="CACHE_INVALID" if cache_error else "STALE" if stale else "CACHED" if cached else "NOT_FETCHED",
                                retrieved_at=cached["retrieved_at"] if cached else None,
                                credential_configured=bool(config["credential_env"] and self.environment.get(config["credential_env"])),
                                last_refresh=self._last_refresh(config)))
        return dict(schema_version=state["schema_version"], revision=state["revision"], sources=sources,
                    literature=literature_projection(self.root),
                    public_preset=public_preset(), external_model_calls=0)

"""The external data source settings and the weekly ECB reference-rate refresh. The usage panel
(desktop/accounting) converts US-dollar prices to RMB and JPY with the saved rates
(leaderboard.exchange_rates). Only public metadata is requested, never documents, prompts or inference;
settings keep environment names, not keys.

The other three slots (LMArena, Epoch AI, OpenRouter) are no longer fetched. COMPATIBILITY (兼容): their
settings are still read, validated, exported and imported, so older profiles and settings bundles keep working.
"""
from __future__ import annotations

from copy import deepcopy
from contextlib import contextmanager
from datetime import datetime, timezone
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import socket
from threading import RLock
import time
from typing import Any, Mapping
from urllib.parse import urlsplit
import uuid

from memorive.desktop.settings.contracts import immutable, utc_now
from memorive.platform.json_files import canonical_sha256
from memorive.platform.sensitive import scan_sensitive
from memorive.models.endpoints import normalize_external_api_base_url
from memorive.models.validation.transport import UrllibHttpTransport
from memorive.desktop.settings.store import SettingsStore
from memorive.desktop.settings.metadata_transport import PublicMetadataHttpTransport, metadata_rate_limit
from memorive.platform.public_http import MetadataRateLimitError, metadata_error_code, transient_metadata_error

SCHEMA = "ExternalModelReference-v1"
# COMPATIBILITY (兼容): the endpoints older profiles saved for the slot now named LMArena.
LMARENA_ENDPOINT = 'https://huggingface.co/datasets/lmarena-ai/leaderboard-dataset'
LIVEBENCH_ENDPOINT = 'https://raw.githubusercontent.com/LiveBench/livebench.github.io/main/src/App.js'
_REMOVED_LIVEBENCH_ENDPOINT = 'https://raw.githubusercontent.com/LiveBench/new-livebench/main/src/lib/constants.js'

PUBLIC_PRESET_VERSION = "Memorive-PublicModelReferences-v1"
FORMATS = {"ECB_FX_XML", "ARTIFICIAL_ANALYSIS", "EPOCH_CSV_ZIP", "OPENROUTER", "REFERENCE_JSON_V1", "LIVEBENCH_RELEASE",
           "LMARENA_LEADERBOARD"}
AUTO_REFRESH_INTERVAL_DAYS = 7
EXCHANGE_RATES = "exchange-rates"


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
    from memorive.desktop.settings.ecb_rates import ECB_ENDPOINT
    result.append(dict(source_id="exchange-rates", display_name="ECB 参考汇率", format="ECB_FX_XML",
                       endpoint=ECB_ENDPOINT, credential_env="", credential_origin="",
                       enabled=True, refresh_mode="WEEKLY", ttl_days=7,
                       redistribution="ATTRIBUTION_AND_UPSTREAM_LICENSES"))
    return result


def _origin(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}".lower()


def automatic_metadata_enabled() -> bool:
    # Same boundary as the desktop service: reading a test profile never
    # grants network access or enables model execution.
    return (os.environ.get("MEMORIVE_Desktop_TEST_FIXTURE_MODE") != "1"
            and os.environ.get("MEMORIVE_TEST_CONSOLE_AUTO_EXECUTION") != "DISABLED")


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
        from memorive.desktop.settings.ecb_rates import ECB_ENDPOINT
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


def normalize_payload(source: Mapping[str, Any], payload: Any) -> list[dict[str, Any]]:
    source = validate_source(source)
    if source["format"] != "ECB_FX_XML":
        raise ValueError("EXTERNAL_SOURCE_NOT_REFRESHED")
    from memorive.desktop.settings.ecb_rates import parse_ecb
    return [dict(schema_version="ExchangeRateReference-v1", source_id=source["source_id"],
                 model_id="USD", model_name="USD/CNY/JPY", metrics={}, reference_only=True,
                 qualification_eligible=False, fx=parse_ecb(payload))]


class ExternalDataSources:
    def __init__(self, root: Path | str, *, transport: Any = None, environment: Mapping[str, str] | None = None):
        self.root = Path(root)
        self.writer = SettingsStore(self.root)
        self.path = self.root / "external_sources.json"
        self.transport = transport or PublicMetadataHttpTransport()
        self.environment = os.environ if environment is None else environment
        self.lock = RLock()
        self.activity_lock = RLock()
        self.active_sources = set()
        # A failed background fetch waits for an explicit retry or the next
        # persisted weekly window. Reopening the application is not a retry.
        self.failed_automatic_sources = set()

    @contextmanager
    def _write_lock(self, filename="external_sources.lock", *, blocking=True):
        # OS locks release on process exit, unlike stale create-only lock files.
        if not self.lock.acquire(blocking=blocking):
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

    def enable_weekly_updates(self):
        """COMPATIBILITY (兼容): one-time migration of the former manual-only product default."""
        with self._write_lock():
            state = self._load()
            legacy_aa=next((row for row in state['sources'] if row['source_id']=='artificial-analysis'
                and row['format']=='ARTIFICIAL_ANALYSIS' and row['display_name']=='Artificial Analysis'
                and row['endpoint'] in {'https://artificialanalysis.ai/api/v2/language/models/free','https://artificialanalysis.ai/api/v2/data/llms/models'}
                and row['credential_env'] in ('','ARTIFICIAL_ANALYSIS_API_KEY')),None)
            legacy_daily_fx=next((row for row in state['sources'] if row['source_id']=='exchange-rates'
                and row['format']=='ECB_FX_XML' and row['endpoint']==default_sources()[-1]['endpoint']
                and row['credential_env']=='' and row['refresh_mode']=='DAILY'),None)
            if state["schema_version"] == "ExternalDataSourceSettings-v2" and legacy_aa is None and legacy_daily_fx is None:
                return {"status":"UNCHANGED"}
            before = deepcopy(state)
            if legacy_aa is not None:
                replacement=default_sources()[0]
                for field in ("enabled", "refresh_mode", "ttl_days"):
                    replacement[field]=legacy_aa[field]
                state['sources']=[replacement if row is legacy_aa else row for row in state['sources']]
            if legacy_daily_fx is not None:
                legacy_daily_fx['refresh_mode']='WEEKLY'
            # _load filled a missing refresh_mode; explicit manual or disabled sources stay, and the former
            # built-in daily ECB default becomes weekly like the rest.
            state.update(schema_version="ExternalDataSourceSettings-v2", revision=state["revision"]+1)
            state["sha256"] = canonical_sha256(state)
            directory = self.root / "policy_migrations"
            directory.mkdir(exist_ok=True)
            # The prior record contains env names only, never credential values.
            self.writer.write_json(directory / (canonical_sha256(before) + ".json"), before)
            self.writer.write_json(self.path, state)
            return {"status":"MIGRATED", "revision":state["revision"]}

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

    def _schedule(self):
        path = self.root / "refresh_schedule.json"
        if not path.exists():
            return {"schema_version":"ExternalWeeklyRefresh-v1", "sources":{}}
        value = json.loads(path.read_text(encoding="utf-8"))
        digest = value.pop("sha256", None)
        if canonical_sha256(value) != digest:
            raise ValueError("EXTERNAL_REFRESH_SCHEDULE_INVALID")
        return value

    def _is_due(self, config, now):
        identity = self._source_identity(config)
        with self.activity_lock:
            failed_here = identity in self.failed_automatic_sources
        times = []
        schedule = self._schedule()["sources"].get(config["source_id"], {})
        if schedule.get("identity") == identity:
            if (schedule.get("status") == "ERROR" or (failed_here and "status" not in schedule)) and schedule.get("attempted_at"):
                attempted = datetime.fromisoformat(schedule["attempted_at"].replace("Z", "+00:00"))
                return (now - attempted).total_seconds() >= AUTO_REFRESH_INTERVAL_DAYS * 86400
            if schedule.get("status") == "RATE_LIMITED":
                try:
                    retry_at = datetime.fromisoformat(schedule["retry_after"].replace("Z", "+00:00"))
                except (KeyError, TypeError, ValueError):
                    return False
                return now >= retry_at
            if schedule.get("attempted_at"):
                # Both PASS and ERROR attempts consume the automatic weekly
                # slot. The manual refresh action remains immediately available.
                times.append(schedule["attempted_at"])
            if schedule.get("succeeded_at"):
                times.append(schedule["succeeded_at"])
            elif "status" not in schedule and (self._last_refresh(config) or {}).get("status") == "PASS":
                # COMPATIBILITY (兼容): schedules saved before they had a status, but never treat ERROR as PASS.
                times.append(schedule["attempted_at"])
        cached = self._latest(config)
        if cached:
            times.append(cached["retrieved_at"])
        return not times or all((now-datetime.fromisoformat(t.replace("Z", "+00:00"))).total_seconds() >= AUTO_REFRESH_INTERVAL_DAYS*86400 for t in times)

    def _mark_attempt(self, config, now):
        with self._write_lock():
            schedule = self._schedule()
            schedule["sources"][config["source_id"]] = {"identity":self._source_identity(config), "attempted_at":now.isoformat()}
            schedule["sha256"] = canonical_sha256(schedule)
            self.writer.write_json(self.root / "refresh_schedule.json", schedule)

    def _mark_outcome(self, config, now, result):
        identity = self._source_identity(config)
        with self.activity_lock:
            if result["status"] == "PASS":
                self.failed_automatic_sources.discard(identity)
            elif result["status"] == "ERROR":
                self.failed_automatic_sources.add(identity)
        with self._write_lock():
            schedule = self._schedule()
            entry = schedule["sources"].get(config["source_id"], {})
            if entry.get("identity") != identity:
                return
            entry["status"] = result["status"]
            if result["status"] == "PASS":
                entry["succeeded_at"] = now.isoformat()
                entry.pop("retry_after", None)
                entry.pop("reason", None)
            elif result["status"] == "RATE_LIMITED":
                entry["retry_after"] = result["retry_after"]
                entry["reason"] = result.get("reason", "EXTERNAL_METADATA_RATE_LIMITED")
            schedule["sha256"] = canonical_sha256(schedule)
            self.writer.write_json(self.root / "refresh_schedule.json", schedule)

    def refresh_activity(self):
        with self.activity_lock:
            return set(self.active_sources)

    def refresh_due(self, *, now=None, preferences=None, should_stop=None):
        """The weekly automatic refresh: the ECB reference rates only, when they are due."""
        now = now or datetime.now(timezone.utc)
        if not automatic_metadata_enabled() or (should_stop and should_stop()):
            return {"updated":[], "failed":[], "results":[], "external_model_calls":0}
        state = self._load()
        config = next(row for row in state["sources"] if row["source_id"] == EXCHANGE_RATES)
        results = []
        if config["enabled"] and config["refresh_mode"] in {"WEEKLY", "DAILY"}:
            results.append(self.refresh(EXCHANGE_RATES, expected_revision=state["revision"],
                                        preferences=preferences, _automatic=True, _now=now))
        return {"updated":[r["source_id"] for r in results if r["status"] == "PASS"],
                "failed":[r["source_id"] for r in results if r["status"] in {"ERROR", "RATE_LIMITED"}],
                "results":results, "external_model_calls":0}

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
                    public_preset=public_preset(), external_model_calls=0,
                    auto_refresh=automatic_metadata_enabled(), auto_refresh_interval_days=AUTO_REFRESH_INTERVAL_DAYS)

    def refresh(self, source_id: str, *, expected_revision: int, preferences: Mapping[str, Any] | None = None,
                _automatic=False, _now=None) -> dict[str, Any]:
        if source_id != EXCHANGE_RATES:
            raise ValueError("EXTERNAL_SOURCE_NOT_REFRESHED")
        try:
            with self._write_lock(f"refresh_{source_id}.lock", blocking=False):
                state = self._load()
                config = next(r for r in state["sources"] if r["source_id"] == source_id)
                now = _now or datetime.now(timezone.utc)
                schedule = self._schedule()["sources"].get(source_id, {})
                if (schedule.get("identity") == self._source_identity(config)
                        and schedule.get("status") == "RATE_LIMITED"):
                    try:
                        retry_at = datetime.fromisoformat(schedule["retry_after"].replace("Z", "+00:00"))
                    except (KeyError, TypeError, ValueError):
                        retry_at = now
                    if now < retry_at:
                        return {"status":"RATE_LIMITED", "source_id":source_id,
                            "reason":"EXTERNAL_METADATA_RATE_LIMITED",
                            "retry_after":schedule["retry_after"], "external_network_calls":0,
                            "previous_snapshot_preserved":self._latest(config) is not None}
                if _automatic and not self._is_due(config, now):
                    return {"status":"NOT_DUE", "source_id":source_id, "external_network_calls":0}
                if config["enabled"] and state["revision"] == expected_revision:
                    self._mark_attempt(config, now)
                with self.activity_lock:
                    self.active_sources.add(source_id)
                try:
                    result = self._refresh_once(source_id, expected_revision=expected_revision, preferences=preferences)
                    self._mark_outcome(config, now, result)
                    return result
                finally:
                    with self.activity_lock:
                        self.active_sources.discard(source_id)
        except ValueError as error:
            if str(error) != "EXTERNAL_SOURCE_WRITE_IN_PROGRESS":
                raise
            return {"status":"BUSY", "source_id":source_id, "external_network_calls":0}

    def _refresh_once(self, source_id: str, *, expected_revision: int, preferences: Mapping[str, Any] | None = None) -> dict[str, Any]:
        state = self._load()
        if type(expected_revision) is not int or state["revision"] != expected_revision:
            raise ValueError("EXTERNAL_SOURCE_REVISION_CONFLICT")
        source = next((r for r in state["sources"] if r["source_id"] == source_id), None)
        if source is None or not source["enabled"]:
            raise ValueError("EXTERNAL_SOURCE_DISABLED_OR_MISSING")
        source = validate_source(source)
        pref = preferences or {}
        try:
            previous_snapshot_available = self._latest(source) is not None
        except (ValueError, OSError, TypeError, KeyError):
            previous_snapshot_available = False
        call_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ") + "-" + uuid.uuid4().hex[:8]
        receipt_dir = self.root / "receipts"
        receipt_dir.mkdir(parents=True, exist_ok=True)
        receipt = dict(schema_version="ExternalMetadataFetchReceipt-v1", request_id=call_id,
                       source_id=source_id, endpoint=source["endpoint"], config_sha256=canonical_sha256(source),
                       requested_at=utc_now(), method="GET", request_payload=None,
                       external_model_calls=0, external_network_calls=0, tokens=None, cost=None,
                       cost_semantics="METADATA_NOT_MODEL_INFERENCE", provider_received_gold=False,
                       status="PRE_SEND", settings_revision=state["revision"])
        self.writer.write_json(receipt_dir / f"{call_id}.presend.json", receipt)
        started = time.monotonic()
        try:
            headers = {"Accept": "application/xml, text/xml", "User-Agent": "Memorive-QualityNew-References/1"}
            url = source["endpoint"]
            route_owned = isinstance(self.transport, PublicMetadataHttpTransport) and self.transport.owns_public_route(url)
            if isinstance(self.transport, UrllibHttpTransport) and not route_owned:
                addresses = socket.getaddrinfo(urlsplit(url).hostname, 443, type=socket.SOCK_STREAM)
                if not addresses or any(not ipaddress.ip_address(x[4][0]).is_global for x in addresses):
                    raise ValueError("EXTERNAL_SOURCE_NONPUBLIC_ADDRESS")
            # Each physical GET has its own pre-send receipt; transient failures are tried three times.
            for attempt in range(1, 4):
                physical = dict(schema_version='ExternalMetadataPhysicalRequest-v1', request_id=f'{call_id}.page0001.a{attempt}',
                    source_id=source_id, endpoint=url, config_sha256=receipt['config_sha256'],
                    requested_at=utc_now(), method='GET', page=1, attempt=attempt, external_model_calls=0,
                    credential_env='', status='PRE_SEND')
                self.writer.write_json(receipt_dir / f'{call_id}.page0001.a{attempt}.presend.json', physical)
                receipt['external_network_calls'] += 1
                attempt_started = time.monotonic()
                try:
                    response = self.transport.request(method='GET', url=url, headers=headers, body=None,
                        timeout_seconds=int(pref.get('request_timeout_seconds',60)), proxy_mode=pref.get('proxy_mode','SYSTEM'),
                        proxy_address=pref.get('proxy_address',''), max_response_bytes=32*1024*1024)
                    physical.update(http_status=response.status_code, status='RECEIVED',
                        body_sha256=hashlib.sha256(response.body).hexdigest().upper())
                    if hasattr(response, "transport_evidence"):
                        physical["transport"] = response.transport_evidence
                    limited = metadata_rate_limit(response)
                    if limited:
                        physical.update(limited)
                        raise MetadataRateLimitError(limited["retry_after"])
                    if response.status_code in (408,425,429) or 500 <= response.status_code < 600:
                        raise ValueError(f'EXTERNAL_METADATA_HTTP_{response.status_code}')
                except Exception as error:
                    physical.update(status='ERROR', reason=metadata_error_code(error))
                    if isinstance(error, MetadataRateLimitError):
                        physical.update(status='RATE_LIMITED', retry_after=error.retry_after)
                    if attempt == 3 or not transient_metadata_error(physical['reason']):
                        raise
                finally:
                    physical['duration_ms'] = round((time.monotonic()-attempt_started)*1000)
                    physical['receipt_sha256'] = canonical_sha256(physical)
                    self.writer.write_json(receipt_dir / f'{call_id}.page0001.a{attempt}.result.json', physical)
                if physical['status'] != 'ERROR':
                    break
                time.sleep(0.5 * (2 ** (attempt-1)))
            receipt['http_status'] = response.status_code
            if response.status_code != 200:
                raise ValueError(f'EXTERNAL_METADATA_HTTP_{response.status_code}')
            records = normalize_payload(source, response.body)
            with self._write_lock():
                if self._load()["revision"] != state["revision"]:
                    raise ValueError("EXTERNAL_SOURCE_CHANGED_DURING_REFRESH")
                snapshot = dict(schema_version=SCHEMA, config_sha256=receipt["config_sha256"],
                                source_identity_sha256=self._source_identity(source), retrieved_at=utc_now(),
                                body_sha256=physical['body_sha256'], page_body_sha256s=[physical['body_sha256']],
                                records=records, attribution=source["display_name"] + " | " + source["endpoint"],
                                redistributed_snapshot_approved=False)
                snapshot["sha256"] = canonical_sha256(snapshot)
                directory = self.root / "snapshots" / source_id
                directory.mkdir(parents=True, exist_ok=True)
                self.writer.write_json(directory / f"{call_id}.json", snapshot)
            receipt.update(status="PASS", record_count=len(records), snapshot_sha256=snapshot["sha256"])
        except Exception as error:
            # Do not reflect server bodies, headers, key values, or arbitrary exceptions.
            code = metadata_error_code(error)
            receipt.update(status="RATE_LIMITED" if isinstance(error, MetadataRateLimitError) else "ERROR",
                           reason=code, previous_snapshot_preserved=previous_snapshot_available)
            if isinstance(error, MetadataRateLimitError):
                receipt["retry_after"] = error.retry_after
        finally:
            receipt["duration_ms"] = round((time.monotonic() - started) * 1000)
            receipt["receipt_sha256"] = canonical_sha256(receipt)
            self.writer.write_json(receipt_dir / f"{call_id}.result.json", receipt)
            try:
                self._store_last_refresh(source, receipt)
            except OSError:
                pass
        return receipt

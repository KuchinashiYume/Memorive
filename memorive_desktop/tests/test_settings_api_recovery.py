from __future__ import annotations

import json
import pytest
from page_sources import settings_scripts
from pathlib import Path
import sys


ATTEMPT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = ATTEMPT_ROOT / "source"
if str(SOURCE_ROOT) not in sys.path:
    sys.path.insert(0, str(SOURCE_ROOT))

from memorive.desktop.settings.controller import SettingsController  # noqa: E402
from memorive.models.validation.transport import HttpResponse  # noqa: E402
from memorive.models.validation.runner import LiveModelValidationRunner  # noqa: E402


class CatalogTransport:
    def __init__(self, model_ids: list[str]) -> None:
        self.model_ids = model_ids
        self.calls: list[dict[str, object]] = []

    def request(self, **kwargs: object) -> HttpResponse:
        self.calls.append(dict(kwargs))
        return HttpResponse(
            status_code=200,
            body=json.dumps(
                {"data": [{"id": model_id} for model_id in self.model_ids]}
            ).encode("utf-8"),
        )


def _runner(tmp_path: Path, catalog: CatalogTransport) -> LiveModelValidationRunner:
    return LiveModelValidationRunner(
        credential_resolver=lambda _reference: b"fixture-credential",
        preferences_loader=lambda: {
            "proxy_mode": "NONE",
            "proxy_address": "",
            "request_timeout_seconds": 7,
        },
        scratch_root=tmp_path / "validation",
        http_transport=catalog,
    )


def _service(
    model_name: str,
    *,
    provider: str = "DEEPSEEK_API_KEY",
    api_protocol: str | None = None,
    api_base_url: str | None = None,
) -> dict[str, object]:
    service: dict[str, object] = {
        "config_id": "deepseek-primary",
        "provider": provider,
        "credential_ref": "REF:windows:Memorive/deepseek/primary",
        "plan": "MAXIMUM",
        "thinking": False,
        "model_name": model_name,
        "tier": "maximum",
        "thinking_mode": "",
        "connection_status": "UNVERIFIED",
    }
    if api_protocol is not None:
        service["api_protocol"] = api_protocol
    if api_base_url is not None:
        service["api_base_url"] = api_base_url
    return service


def test_live_catalog_failure_returns_exact_choices_and_safe_prefix_suggestion(
    tmp_path: Path,
) -> None:
    for configured, expected in (
        ("DeepSeek-V4-Flash-0731-maximum", "deepseek-v4-flash"),
        ("DeepSeek-V4-Pro-0813-high-quality", "deepseek-v4-pro"),
    ):
        catalog = CatalogTransport(["deepseek-v4-flash", "deepseek-v4-pro"])

        result = _runner(tmp_path, catalog).verify_api_model(_service(configured))

        assert result["status"] == "INVALID"
        assert result["reason"] == "API_MODEL_NOT_LISTED"
        assert result["returned_model"] is None
        assert result["available_models"] == [
            "deepseek-v4-flash",
            "deepseek-v4-pro",
        ]
        assert result["suggested_model"] == expected
        assert result["external_model_calls"] == 0
        assert len(catalog.calls) == 1


def test_live_catalog_never_guesses_an_unrelated_custom_provider_model(
    tmp_path: Path,
) -> None:
    model_ids = [f"relay-model-{index:02d}" for index in range(60)]
    catalog = CatalogTransport(model_ids)

    result = _runner(tmp_path, catalog).verify_api_model(
        _service(
            "different-user-model",
            provider="Private Relay",
            api_protocol="OPENAI_COMPATIBLE",
            api_base_url="https://relay.example.com/v1",
        )
    )

    assert result["status"] == "INVALID"
    assert result["suggested_model"] is None
    assert result["available_models"] == model_ids[:50]


def test_validation_receipt_keeps_bounded_catalog_recovery_metadata() -> None:
    controller = object.__new__(SettingsController)
    result = {
        "status": "INVALID",
        "reason": "API_MODEL_NOT_LISTED",
        "requested_model": "DeepSeek-V4-Pro-0813-high-quality",
        "returned_model": None,
        "available_models": ["deepseek-v4-flash", "deepseek-v4-pro"],
        "suggested_model": "deepseek-v4-pro",
        "duration_ms": 2,
        "external_network_calls": 1,
        "provider_calls": 1,
        "external_model_calls": 0,
        "external_process_launches": 0,
    }

    receipt = controller._validation_receipt(
        kind="API",
        target_ref="deepseek-primary",
        result=result,
        envelope={"revision": 3, "settings_sha256": "a" * 64},
        connection_status="INVALID",
        persistent_mutation=True,
    )

    assert receipt["available_models"] == [
        "deepseek-v4-flash",
        "deepseek-v4-pro",
    ]
    assert receipt["suggested_model"] == "deepseek-v4-pro"


def test_api_validation_ui_offers_the_live_catalog_model_without_guessing_pass() -> None:
    bridge = settings_scripts()

    assert "renderApiValidationReceipt" in bridge
    assert "receipt.available_models" in bridge
    assert "receipt.suggested_model" in bridge
    assert ".dataset.useCatalogModel" in bridge
    assert "applyCatalogModel" in bridge


@pytest.mark.parametrize("provider,model,url,on,off", [
    ("Qwen","qwen-flash","",{"enable_thinking":True},{"enable_thinking":False}),
    ("Qwen","kimi-k2.6","",{"enable_thinking":True},{"enable_thinking":False}),
    ("Kimi","kimi-k2.6","https://api.moonshot.cn/v1",{"thinking":{"type":"enabled"}},{"thinking":{"type":"disabled"}}),
])
def test_preview_maps_only_explicit_controls_to_the_actual_endpoint(provider, model, url, on, off):
    from memorive.desktop.settings.service_adapter import SettingsServiceAdapter
    adapter = SettingsServiceAdapter(object.__new__(SettingsController))
    draft = {"provider":provider, "model_name":model}
    if url:
        draft.update(api_protocol="OPENAI_COMPATIBLE", api_base_url=url)
    for mode, expected in (("default", {}), ("on", on), ("off", off)):
        result = adapter.call("settings.preview_api_request", {"service":{**draft,"api_reasoning":{"mode":mode}}})
        assert result["external_network_calls"] == 0
        assert {k:v for k,v in result["body"].items() if k in ("thinking","enable_thinking","reasoning_effort")} == expected


def test_catalog_distinguishes_a_reachable_relay_from_a_missing_model(tmp_path):
    result = _runner(tmp_path, CatalogTransport(["other"])).verify_api_model(_service(
        "gpt-6.1-sol", provider="Relay", api_protocol="ANTHROPIC", api_base_url="https://relay.example/v1"))
    assert result["catalog_reachable"] and result["status"] == "INVALID"
    assert result["reason"] == "API_MODEL_NOT_LISTED" and result["external_model_calls"] == 0


def test_catalog_capabilities_use_values_and_origin():
    from memorive.models.endpoints import _api_profile
    from memorive.models.validation.catalog import catalog_reasoning
    doc = {"data":[{"id":"future", "capabilities":{"effort":{"supported":True, "low":{"supported":False},
                                                             "future-level":{"supported":True}}}}]}
    assert catalog_reasoning(_api_profile({"provider":"Claude"}), doc, "future")["effort_values"] == ["future-level"]
    relay = _api_profile({"provider":"Claude","api_protocol":"ANTHROPIC","api_base_url":"https://other.example/v1"})
    assert catalog_reasoning(relay, doc, "future") is None


def test_list_models_before_choosing_one_reads_all_pages_and_preserves_settings(tmp_path):
    from memorive.desktop.settings.service_adapter import SettingsServiceAdapter
    from copy import deepcopy
    from types import SimpleNamespace
    class Pages(CatalogTransport):
        def request(self, **kwargs):
            self.calls.append(kwargs)
            first = len(self.calls) == 1
            ids = [f"test-{i}" for i in range(59)] if first else ["test-0", "last"]
            return HttpResponse(200, json.dumps({"data":[{"id":m} for m in ids],
                                                 "has_more":first, "last_id":ids[-1]}).encode())
    catalog = Pages([])
    controller = object.__new__(SettingsController)
    service = _service("", provider="Claude")
    state = {"settings":{"model_services":[service], "credential_references":[], "preferences":{}}}
    before = deepcopy(state)
    controller.store = SimpleNamespace(load=lambda **kwargs:state)
    controller.model_validation_runner = _runner(tmp_path, catalog)
    controller._record_validation_effects = lambda result:None
    result = SettingsServiceAdapter(controller).call("settings.list_api_models", {"config_id":service["config_id"]})
    assert state == before and result["status"] == "AVAILABLE" and result["external_model_calls"] == 0
    assert len(result["available_models"]) == 60 and result["available_models"][-1] == "last"
    assert [call["method"] for call in catalog.calls] == ["GET", "GET"]


def test_official_capacity_follows_verified_model_and_endpoint_only(tmp_path):
    from copy import deepcopy
    from types import SimpleNamespace
    from memorive.desktop.settings.verification_state import invalidate_changed_targets
    class Official(CatalogTransport):
        def request(self, **kwargs):
            return HttpResponse(200, b'{"data":[{"id":"future","max_tokens":25000}]}')
    row = _service("future",provider="Claude")
    row["api_reasoning"] = {"mode":"default"}
    envelope = {"revision":1,"settings_sha256":"a"*64, "settings":{"model_services":[row], "cli_services":[],
                                                                      "credential_references":[], "preferences":{}}}
    controller = object.__new__(SettingsController)
    def save(value, **kwargs):
        envelope.update(settings=value, revision=envelope["revision"]+1)
        return deepcopy(envelope)
    controller.store = SimpleNamespace(load=lambda **kwargs:deepcopy(envelope),save=save)
    controller.model_validation_runner = _runner(tmp_path, Official([]))
    controller._record_validation_effects = lambda result:None
    receipt = controller.verify_api_model(config_id=row["config_id"])
    stored = envelope["settings"]["model_services"][0]
    assert receipt["api_catalog_capacity"]["max_tokens"] == 25000
    assert controller.preview_api_request(service=stored)["body"]["max_tokens"] == 25000
    assert controller.preview_api_request(service=stored,max_output_tokens=80)["body"]["max_tokens"] == 80
    changed = {**stored,"api_base_url":"https://example.org/v1","api_protocol":"ANTHROPIC"}
    for draft in [changed, {**stored,"model_name":"another"}]:
        with pytest.raises(ValueError,match="API_OUTPUT_CAPACITY_REQUIRED"):
            controller.preview_api_request(service=draft)
    proposed = deepcopy(envelope["settings"])
    proposed["model_services"] = [changed]
    assert "api_catalog_capacity" not in invalidate_changed_targets(envelope["settings"],proposed)["model_services"][0]
    proposed["model_services"] = [{**stored, "api_reasoning":{"mode":"effort","value":"high"}}]
    edited = invalidate_changed_targets(envelope["settings"], proposed)["model_services"][0]
    assert edited["connection_status"] == "UNVERIFIED" and edited["api_catalog_capacity"] == stored["api_catalog_capacity"]


def test_settings_store_round_trip_preserves_execution_options_and_old_rows(tmp_path):
    from memorive.desktop.settings.store import SettingsStore
    from memorive.desktop.current_task.workflow_mapping import _api_services_and_models
    store = SettingsStore(tmp_path/"profile")
    initial = store.load()
    config = initial["settings"]
    row = _service("qwen-flash", provider="Qwen")
    ref = row["credential_ref"]
    config["credential_references"] = [{"credential_ref":ref,"provider":"Qwen","logical_key":"primary",
        "status":"STORED_UNVERIFIED","created_at":"2026-11-26T00:00:00Z","updated_at":"2026-11-26T00:00:00Z"}]
    config["model_services"] = [row]
    old = store.save(config, expected_revision=initial["revision"])
    assert "api_reasoning" not in old["settings"]["model_services"][0]
    row.update(api_reasoning={"mode":"off"},api_auth_mode="BEARER",user_max_output_tokens=48,
               api_header_refs={"X-Provider-Tenant":ref})
    store.save(config, expected_revision=old["revision"])
    loaded = store.load()["settings"]
    services, _ = _api_services_and_models(loaded)
    entry = services[row["config_id"]]
    assert entry["_execution_model"]["api_reasoning"] == {"mode":"off"}
    assert entry["_execution_model"]["user_max_output_tokens"] == 48
    assert entry["_execution_service"]["api_header_refs"] == {"x-provider-tenant":ref}


def test_secondary_header_credential_can_be_rotated_shared_and_deleted(tmp_path):
    from types import SimpleNamespace
    from memorive.desktop.settings.store import SettingsStore
    store = SettingsStore(tmp_path/"profile")
    initial = store.load()
    settings = initial["settings"]
    primary = "REF:windows:Memorive/relay/primary"
    secondary = "REF:windows:Memorive/relay/tenant"
    def metadata(ref):
        return {"credential_ref":ref, "provider":"Relay", "logical_key":ref.split("/")[-1],
                "status":"STORED_UNVERIFIED","created_at":"2026-11-25T00:00:00Z","updated_at":"2026-11-25T00:00:00Z"}
    settings["credential_references"] = [metadata(primary), metadata(secondary)]
    row = {**_service("selected",provider="Relay"), "credential_ref":primary,
           "api_header_refs":{"x-tenant":secondary},"connection_status":"AVAILABLE"}
    settings["model_services"] = [row, {**row, "config_id":"other", "model_name":"other", "credential_ref":secondary,
                                       "api_header_refs":{}}]
    saved = store.save(settings,expected_revision=initial["revision"])
    controller = object.__new__(SettingsController)
    controller.store = store
    removed = []
    controller.credentials = SimpleNamespace(bind=lambda **kwargs:{**metadata(secondary),"updated_at":"2026-11-26T00:00:00Z"},
                                            delete=lambda ref:removed.append(ref) or {})
    rotated = controller.credential_replace(credential_ref=secondary, secret_input="fixture",expected_revision=saved["revision"])
    assert rotated["invalidated_model_service_count"] == 2
    result = controller.model_service_remove(config_id="other",expected_revision=rotated["settings_revision"])
    assert not result["credential_deleted"] and not removed
    controller.credential_delete(credential_ref=secondary,expected_revision=result["settings_revision"])
    survivor, = store.load()["settings"]["model_services"]
    assert survivor["credential_ref"] == primary and survivor["api_header_refs"] == {}
    assert removed == [secondary] and survivor["connection_status"] == "UNVERIFIED"


def test_model_ids_are_case_sensitive_for_distinct_saved_routes():
    from memorive.desktop.settings.contracts import _validate_model_services
    row = _service("Vendor/model", provider="Relay", api_protocol="OPENAI_COMPATIBLE", api_base_url="https://example.org/v1")
    other = {**row, "config_id":"second", "model_name":"vendor/model"}
    assert {r["model_name"] for r in _validate_model_services([row, other])} == {"Vendor/model","vendor/model"}
    with pytest.raises(ValueError,match="MODEL_SERVICE_PROFILE_DUPLICATE"):
        _validate_model_services([row, {**other,"model_name":row["model_name"]}])

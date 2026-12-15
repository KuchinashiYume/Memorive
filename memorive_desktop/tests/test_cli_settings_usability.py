from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import sys


ATTEMPT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = ATTEMPT_ROOT / "source"
DESKTOP_ROOT = ATTEMPT_ROOT / "product" / "desktop"
for candidate in (SOURCE_ROOT, DESKTOP_ROOT):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))

from memorive.desktop.settings.capability import CapabilityProjection  # noqa: E402
from memorive.desktop.settings.contracts import default_settings  # noqa: E402
from memorive.desktop.settings.controller import SettingsController  # noqa: E402
from memorive.desktop.messages import projection  # noqa: E402
from memorive.desktop.service import service_main  # noqa: E402
from memorive.desktop.settings import first_card  # noqa: E402
from memorive.desktop.messages.store import MessageStore  # noqa: E402
from memorive.desktop.settings.first_card import MODEL, announce, card_node, has_writer, setup  # noqa: E402
from memorive.desktop.settings.credentials import CredentialReferenceManager  # noqa: E402
from memorive.desktop.settings.directory_policy import DirectoryPolicy  # noqa: E402
from memorive.desktop.settings.service_adapter import SETTINGS_METHODS, SettingsServiceAdapter  # noqa: E402
from memorive.desktop.settings.store import SettingsStore  # noqa: E402
from memorive.desktop.api import ProductApi  # noqa: E402
from memorive.platform.language.messages import project  # noqa: E402
from memorive.research.workspace import agent_entry  # noqa: E402


def _controller(tmp_path: Path) -> SettingsController:
    workspace = tmp_path / "workspace"
    artifacts = tmp_path / "artifacts"
    profile = tmp_path / "profile"
    workspace.mkdir()
    artifacts.mkdir()
    store = SettingsStore(
        profile,
        default_factory=lambda: default_settings(
            workspace_root=str(workspace),
            artifact_root=str(artifacts),
        ),
    )
    store.load()
    return SettingsController(
        store=store,
        credentials=CredentialReferenceManager(),
        capabilities=CapabilityProjection([], revision="sample"),
        directory_policy=DirectoryPolicy([tmp_path]),
    )


def _configured_cli_services(controller: SettingsController) -> list[dict[str, object]]:
    services = deepcopy(controller.get_state()["settings"]["cli_services"])
    codex = services[0]
    codex["enabled"] = True
    codex["connection_status"] = "UNVERIFIED"
    codex["models"] = [
        {
            "profile_ref": "cli:codex-cli:GPT-5.6-sol",
            "display_name": "GPT-5.6-sol",
            "model_name": "GPT-5.6-sol-xhigh",
            "thinking_mode": "thinking",
            "connection_status": "UNVERIFIED",
        }
    ]
    return services


def test_cli_category_save_accepts_reported_model_and_preserves_other_settings(
    tmp_path: Path,
) -> None:
    controller = _controller(tmp_path)
    before = controller.get_state()
    protected = {
        key: deepcopy(before["settings"][key])
        for key in (
            "model_services",
            "credential_references",
            "directories",
            "workflow",
            "preferences",
        )
    }

    receipt = controller.save_cli_services(
        cli_services=_configured_cli_services(controller),
        mode="ADVANCED",
        expected_revision=before["revision"],
    )

    assert receipt["status"] == "PASS"
    assert receipt["action"] == "SAVE_CLI_SERVICES"
    assert receipt["mutation_kind"] == "SAVE_CLI_SERVICES"
    assert receipt["cli_only"] is True
    assert receipt["global_settings_preserved"] is True
    saved = controller.get_state()["settings"]
    assert saved["mode"] == "ADVANCED"
    assert saved["cli_services"][0]["models"][0] == {
        "profile_ref": "cli:codex-cli:GPT-5.6-sol",
        "display_name": "GPT-5.6-sol",
        "model_name": "GPT-5.6-sol-xhigh",
        "thinking_mode": "thinking",
        "connection_status": "UNVERIFIED",
    }
    for key, value in protected.items():
        assert saved[key] == value


def test_first_card_retries_and_keeps_the_selected_reviewer(tmp_path, monkeypatch):
    controller = _controller(tmp_path)
    services = _configured_cli_services(controller)
    controller.save_cli_services(services, mode='DEVELOPER', expected_revision=controller.revert()['revision'])
    state = controller.revert()
    settings = state['settings']
    reviewer = next(n for n in settings['workflow']['nodes'] if n['node_id'] == 'transport_review')
    reviewer['profile_ref'] = services[0]['models'][0]['profile_ref']
    controller.store.save(settings, expected_revision=state['revision'])
    attempts = []

    def verify(service, model):
        attempts.append(model['model_name'])
        if len(attempts) == 1:
            return {'status': 'INVALID', 'reason': 'CLI_LOGIN_REQUIRED'}
        return {'status': 'AVAILABLE', 'reason': 'CLI_MINIMAL_REQUEST_COMPLETED',
                'requested_model': MODEL, 'returned_model': MODEL}

    monkeypatch.setattr(controller.model_validation_runner, 'verify_cli_model', verify)
    assert setup(controller) == {'status': 'unavailable', 'model': MODEL, 'reason': 'CLI_LOGIN_REQUIRED'}
    assert not has_writer(controller.revert()['settings'])
    configured = setup(controller)
    assert configured['card_cross_check']
    state = controller.revert()
    settings = state['settings']
    assert settings['mode'] == 'DEVELOPER'
    assert next(n for n in settings['workflow']['nodes'] if n['node_id'] == 'transport_review') == reviewer
    # The user later chooses another writer. Even a repeated setup must respect that choice.
    card_node(settings)['profile_ref'] = reviewer['profile_ref']
    controller.store.save(settings, expected_revision=state['revision'])
    revision = controller.revert()['revision']
    assert setup(controller) == {'status': 'already_configured', 'profile_ref': reviewer['profile_ref']}
    assert controller.revert()['revision'] == revision
    assert attempts == [MODEL, MODEL]


def _node(settings, node_id):
    return next(n for n in settings['workflow']['nodes'] if n['node_id'] == node_id)


def test_the_first_card_setup_keeps_the_mode_and_tells_the_user_what_it_changed(tmp_path, monkeypatch):
    controller = _controller(tmp_path)
    monkeypatch.setattr(controller.model_validation_runner, 'verify_cli_model', lambda service, model: {
        'status': 'AVAILABLE', 'reason': 'CLI_MINIMAL_REQUEST_COMPLETED', 'requested_model': MODEL, 'returned_model': MODEL})
    before = controller.revert()['settings']
    assert before['mode'] == 'NORMAL' and _node(before, 'transport_review')['enabled']
    configured = setup(controller)
    after = controller.revert()['settings']
    assert configured['status'] == 'configured' and has_writer(after)
    assert after['mode'] == 'NORMAL'
    assert configured['card_cross_check_turned_off'] and not _node(after, 'transport_review')['enabled']
    # Nothing but the Codex connection, the writer and the check it turned off is different.
    for settings in (before, after):
        _node(settings, 'transport_review').pop('enabled')
        settings['workflow']['nodes'].remove(card_node(settings))
        settings.pop('cli_services')
    assert after == before

    # The open window may write a message of its own in between: the setup's is written after it.
    ingest, refused = projection.MessageProjectionEngine.ingest, []

    def taken_once(self, events):
        if not refused:
            refused.append(True)
            raise projection.ProjectionIntegrityError('MESSAGE_CURSOR_REVISION_CONFLICT')
        return ingest(self, events)

    monkeypatch.setattr(projection.MessageProjectionEngine, 'ingest', taken_once)
    announce(tmp_path, configured)
    store = MessageStore(tmp_path / 'messages' / 'message_projection')
    [message] = [record.to_dict() for record in store.records()]
    assert message['read_state'] == 'UNREAD'
    for language, check in (('zh-CN', '核对卡片'), ('en-US', 'Review cards'), ('ja-JP', 'カード確認')):
        shown = project(message, language)
        assert MODEL in shown['summary'] and check in shown['summary']
    # A check that was off already, or has the user's reviewer, is not said to be turned off.
    announce(tmp_path, {**configured, 'card_cross_check_turned_off': False})
    said = [project(record.to_dict(), 'zh-CN')['summary'] for record in store.records()]
    assert sorted('核对卡片' in text for text in said) == [False, True]


def test_the_agent_has_the_setup_s_answer_when_the_message_cannot_be_written(tmp_path, monkeypatch, capsys):
    answer = {'status': 'configured', 'model': MODEL, 'card_cross_check_turned_off': True}

    def refuse(state_root, configured):
        raise ValueError('MESSAGE_NOT_POSTED')

    monkeypatch.setattr(service_main, 'build_settings_controller', lambda profile: None)
    monkeypatch.setattr(first_card, 'setup', lambda controller: answer)
    monkeypatch.setattr(first_card, 'announce', refuse)
    monkeypatch.setattr(sys, 'argv', ['memo', '--workspace', str(tmp_path), '--setup-card-cli'])
    assert agent_entry.entrypoint(lambda: agent_entry.main(own_profile=lambda: tmp_path / 'profile')) == 2
    said = capsys.readouterr()
    assert json.loads(said.out) == answer and said.err.strip() == 'MESSAGE_NOT_POSTED'


def test_cli_category_save_returns_precise_blocked_receipt_without_mutation(
    tmp_path: Path,
) -> None:
    controller = _controller(tmp_path)
    before = controller.get_state()
    services = _configured_cli_services(controller)
    services[0]["models"][0]["model_name"] = "invalid model name"

    receipt = controller.save_cli_services(
        cli_services=services,
        mode="ADVANCED",
        expected_revision=before["revision"],
    )

    assert receipt == {
        "schema_version": "SettingsCliServicesSaveReceipt-v1",
        "status": "BLOCKED",
        "error_code": "CLI_MODEL_NAME_INVALID",
        "persistent_mutation": False,
        "cli_only": True,
        "global_settings_preserved": True,
    }
    after = controller.get_state()
    assert after["revision"] == before["revision"]
    assert after["settings"] == before["settings"]


def test_cli_category_save_forbids_normal_mode_and_adapter_exposes_method(
    tmp_path: Path,
) -> None:
    controller = _controller(tmp_path)
    before = controller.get_state()

    receipt = controller.save_cli_services(
        cli_services=_configured_cli_services(controller),
        mode="NORMAL",
        expected_revision=before["revision"],
    )

    assert receipt["status"] == "BLOCKED"
    assert receipt["error_code"] == "CLI_MODE_NORMAL_FORBIDDEN"
    assert controller.get_state()["revision"] == before["revision"]
    assert "settings.save_cli_services" in SETTINGS_METHODS
    adapter = SettingsServiceAdapter(controller)
    saved = adapter.call(
        "settings.save_cli_services",
        {
            "cli_services": _configured_cli_services(controller),
            "mode": "DEVELOPER",
            "expected_revision": before["revision"],
        },
    )
    assert saved["status"] == "PASS"
    assert controller.get_state()["settings"]["mode"] == "DEVELOPER"


def test_cli_product_save_does_not_report_persistence_failure_when_runtime_refresh_defers(
    tmp_path: Path,
    monkeypatch,
) -> None:
    api = ProductApi(
        tmp_path / "product-state",
        SOURCE_ROOT,
        SOURCE_ROOT / "facade_method_binding.json",
    )
    try:
        before = api.call("settings.get_state", {})
        services = deepcopy(before["settings"]["cli_services"])
        services[0]["enabled"] = True
        services[0]["models"] = [
            {
                "profile_ref": "cli:codex-cli:gpt-5.6-sol",
                "display_name": "GPT 5.6 Sol",
                "model_name": "gpt-5.6-sol",
                "thinking_mode": "xhigh",
                "connection_status": "UNVERIFIED",
            }
        ]

        def fail_runtime_refresh(_state):
            raise RuntimeError("FIXTURE_RUNTIME_REFRESH_FAILURE")

        monkeypatch.setattr(
            api._current_task,
            "update_workflow_settings",
            fail_runtime_refresh,
        )
        receipt = api.call(
            "settings.save_cli_services",
            {
                "cli_services": services,
                "mode": "ADVANCED",
                "expected_revision": before["revision"],
            },
        )

        assert receipt["status"] == "PASS"
        assert receipt["settings_persisted"] is True
        assert receipt["runtime_effects_status"] == "WARNING"
        assert receipt["runtime_effect_error_code"] == "CLI_RUNTIME_REFRESH_DEFERRED"
        after = api.call("settings.get_state", {})
        assert after["revision"] == before["revision"] + 1
        assert after["settings"]["cli_services"][0]["models"][0]["model_name"] == "gpt-5.6-sol"
    finally:
        api.close()



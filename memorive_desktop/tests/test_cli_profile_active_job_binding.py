"""A real settings save must retain the binding for a pending verification."""
from copy import deepcopy
from threading import Event
from types import SimpleNamespace

import pytest

from tests.test_cli_requests_and_paper_review import configured, finished


def replacement(controller):
    current = controller.store.load()
    services = deepcopy(current["settings"]["cli_services"])
    model = services[0]["models"][0]
    model.update(profile_ref="cli:codex-cli:alternate", display_name="alternate", model_name="alternate")
    return services, current["revision"]


@pytest.mark.parametrize("stopping", [False, True])
def test_profile_deletion_waits_for_the_actual_verification_worker(tmp_path, stopping):
    controller, params = configured(tmp_path)
    entered, release = Event(), Event()
    calls = []
    def execute(service, model):
        calls.append(model["profile_ref"])
        entered.set()
        assert release.wait(10)
        return {"status": "AVAILABLE", "reason": "CLI_MINIMAL_REQUEST_COMPLETED",
                "requested_model": model["model_name"], "returned_model": model["model_name"]}
    controller.model_validation_runner = SimpleNamespace(verify_cli_model=execute)
    job = controller.start_cli_verification(**params, idempotency_key="retained-verification-binding")
    try:
        assert entered.wait(10)
        if stopping:
            controller.cli_verification_jobs.cancel(job_id=job["job_id"])
        services, revision = replacement(controller)
        rejected = controller.save_cli_services(services, mode="ADVANCED", expected_revision=revision)
        assert rejected["status"] == "BLOCKED"
        assert rejected["persistent_mutation"] is False
        assert rejected["error_code"] == "CLI_PROFILE_QUEUED_OR_ACTIVE:cli_verification_jobs"
        unchanged = controller.store.load()
        assert unchanged["revision"] == revision
        assert unchanged["settings"]["cli_services"][0]["models"][0]["profile_ref"] == params["profile_ref"]
    finally:
        release.set()
        ended = finished(controller, job)
    assert ended["state"] in {"COMPLETE", "CANCELLED"}
    assert calls == [params["profile_ref"]]
    services, revision = replacement(controller)
    assert controller.save_cli_services(services, mode="ADVANCED", expected_revision=revision)["status"] == "PASS"


@pytest.mark.parametrize(("field", "value", "blocked"), [
    ("status", "RUNNING", True), ("status", "COMPLETE", False), ("state", "INTERRUPTED", False),
])
def test_older_rows_and_recovered_workers_keep_their_deletion_rules(tmp_path, field, value, blocked):
    controller, params = configured(tmp_path)
    job_dir = controller.store.profile_root / "cli_verification_jobs"
    job_dir.mkdir(exist_ok=True)
    controller.store.write_json(job_dir / ("b" * 32 + ".json"), {field: value, **params})
    services, revision = replacement(controller)
    receipt = controller.save_cli_services(services, mode="ADVANCED", expected_revision=revision)
    assert (receipt["status"] == "BLOCKED") == blocked
    assert receipt["persistent_mutation"] is not blocked

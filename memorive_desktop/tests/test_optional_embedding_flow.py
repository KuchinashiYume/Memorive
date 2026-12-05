"""A PDF through the actual inbox, worker, card and analysis checks and library, offline.
A subprocess owns the document engine's process-wide roots. Only the model runner is replaced.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

DESKTOP = Path(__file__).resolve().parents[1]


class Models:
    def __init__(self, mode):
        self.mode = mode
        self.calls = []
        self.embedded = []
        self.result_id = None

    def execute_embeddings(self, *, inputs, **args):
        self.embedded.append(len(inputs))
        if self.mode in ("off", "retry-off"):
            raise AssertionError("Unexpected embedding")
        if self.mode == "fail02" or (self.mode == "fail06" and "Summarize" in inputs[0]):
            return {"status": "FAILED", "reason": "TEST_EMBEDDING_UNAVAILABLE"}
        # A deterministic, test-only word-count representation, stored only in this isolated Chroma.
        return {"status": "PASS", "returned_model": "bge-m3",
                "vectors": [[1., float(t.count("minutes")), float(t.count("clock"))] for t in inputs],
                "execution_receipt": {"status": "PASS", "behavior_sha256": "F" * 64}}

    def execute_structured_chat(self, *, prompt, response_schema, model, **args):
        from memorive.documents.card_distillation.card import LIST_FIELDS, CONTENT_FIELDS
        props = response_schema.get("properties", {})
        if "agrees" in props:
            kind, reply = "judgment", {"agrees": True, "disputes": []}
        elif "literature_support" in props:
            kind = "analysis"
            assert self.result_id in prompt
            if self.mode == "retry-off" and "analysis" not in self.calls:
                self.calls.append(kind)
                return {"status": "FAILED", "reason": "TEST_CHAT_UNAVAILABLE"}
            reply = {"literature_support": [{"text": "The clock gained 2 minutes.", "source_chunk_id": self.result_id}],
                     "possibly_irrelevant": [], "ai_general_knowledge": [], "risks_and_uncertainties": [],
                     "recheck_locations": []}
        elif "checked_items" in props:
            kind = "review"
            coverage = json.JSONDecoder().raw_decode(prompt[prompt.rindex('{"checked_locations":'):])[0]
            reply = dict(coverage, violations=[], item_reviews=[
                dict(location=r["location"], item_index=i, status="supported")
                for r in coverage["checked_items"] for i in r["item_indexes"]])
        elif "violations" in props:
            kind, reply = "review", {"violations": []}
        elif "terms" in props:
            kind = "aux"
            reply = dict(comparison_context=[], terms=[], citations=[],
                         author_limitations_outlook={"limitations": [], "outlook": []})
        elif "stat_type" in prompt:
            kind, reply = "data", {"key_data": []}
        else:
            kind = "card"
            path, = self.runtime.sandbox_root.rglob("[[]Chunks[]]*.jsonl")
            rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]
            by = {row["chunk_id"]: row["text"] for row in rows if row["chunk_id"] in prompt}
            self.result_id = next(cid for cid, text in by.items() if "gained 2 minutes" in text)
            reply = {}
            for field in CONTENT_FIELDS:
                word = {"research_question": "asked", "research_object": "station",
                        "method": "compared", "boundary_conditions": "Only"}.get(field, "gained")
                cid = next((cid for cid, text in by.items() if word in text), self.result_id)
                value = by[cid]
                reply[field] = {"value": [value] if field in LIST_FIELDS else value,
                                "anchors": [{"chunk_id": cid, "quote": value}]}
        self.calls.append(kind)
        return dict(status="PASS", response=reply, returned_model=model["model_name"],
                    execution_receipt=dict(status="PASS", behavior_sha256="A" * 64,
                                           token_usage={"prompt_tokens": 10, "completion_tokens": 10,
                                                        "total_tokens": 20}))


def run(root, mode):
    sys.path[:0] = [str(DESKTOP / folder) for folder in ("source", "tests", "examples", "product/desktop", ".")]
    import document_processing as pdf
    from test_workflow_embedding_split import _add_api_model, _node
    from memorive.desktop.current_task.workflow_mapping import build_core_execution_snapshot
    from memorive.desktop.settings.contracts import default_settings
    from memorive.desktop.service.facade import ApplicationFacade
    from memorive.documents.data_review.service import ReviewService
    from memorive.documents.inbox import InboxController
    from memorive.documents.workflow.executor import CorePipelineExecutor
    from memorive.documents.workflow.worker import CoreVerticalWorker
    from memorive.documents.workflow.task_controls import TaskControlStore
    from memorive.platform.jobs.sandbox_store import SandboxJobStore

    root.mkdir(exist_ok=True, parents=True)
    source = root / "source"
    source.mkdir()
    pdf.PARAGRAPHS = ["Accuracy of a station clock", "Introduction. We asked how the station clock changed over a week.",
                      "Methods. We compared the clock to a time signal every afternoon for one week.",
                      "Results. The clock gained 2 minutes.", "Conclusion. The clock ran fast during the observation.",
                      "Limitations. Only one clock was tested and the study lasted one week."]
    paper = source / "Clock.pdf"
    pdf.write_pdf(paper)
    settings = default_settings()
    _add_api_model(settings, config_id="deepseek", model_name="deepseek-v4-pro")
    _add_api_model(settings, config_id="openai", model_name="gpt-5.4")
    for key in ("card_distill", "analysis"):
        _node(settings, key)["profile_ref"] = "deepseek"
    _node(settings, "analysis")["enabled"] = True  # the whole chain; new settings make the base card
    for key in ("transport_review", "judgment_review"):
        _node(settings, key)["profile_ref"] = "openai"
    _node(settings, "ingest")["fallback_profile_ref"] = "openai"
    if mode in ("on", "fail02", "fail06"):
        _add_api_model(settings, config_id="embed", model_name="bge-m3")
        _node(settings, "chunk_embedding").update(enabled=True, profile_ref="embed")
    models = Models(mode)
    facade = ApplicationFacade(SandboxJobStore(root / "jobs", owner_id="optional-test"))
    inbox = InboxController(source_roots=[source], data_root=root / "inbox", include_sample_projection=False)
    controls = TaskControlStore(root / "task")
    executor = CorePipelineExecutor(validation_runner=models, runtime_root=root / "runtime", task_control_store=controls)
    models.runtime = executor
    def snapshot():
        return build_core_execution_snapshot(settings, settings_revision=1,
                                             document_structure_config=worker.review_service.structure.snapshot())
    inbox.workflow_snapshot_provider = snapshot
    worker = CoreVerticalWorker(facade=facade, inbox=inbox, profile_root=root / "profile",
                                workflow_snapshot_provider=snapshot, executor=executor, task_control_store=controls)
    worker.review_service = executor.review_service = ReviewService(worker, models)
    inbox.set_auto_run(True)
    imported = inbox.import_paths([paper], request_id="paper")
    assert imported["auto_dispatch"], (imported, snapshot()["configuration_ready"])
    receipt = worker.run_pending_once()
    from memorive.desktop.current_task import CurrentTaskProductController
    from memorive.desktop.service.adapters import RealFacadeAdapter
    from memorive.desktop.service.composite_adapter import CompositeServiceAdapter
    from memorive.desktop.service.control_store import ControlStore
    from memorive.documents.inbox.service_adapter import InboxServiceAdapter
    service = CompositeServiceAdapter(RealFacadeAdapter(facade), None, InboxServiceAdapter(inbox))
    store = ControlStore(root / "control")
    tasks = CurrentTaskProductController(service, store, DESKTOP / "contracts/verification",
                                         core_task_control_root=root / "task", job_places=worker.places,
                                         task_lifecycle_root=root / "tasks")
    if mode in ("fail02", "fail06", "retry-off"):
        failed = {"fail02": "02_CHUNK_EMBEDDING", "fail06": "06_CONTEXT_PACK", "retry-off": "07_ANALYSIS"}[mode]
        assert receipt["status"] == "FAILED" and receipt["error_node_id"] == failed, receipt
        before = len(models.embedded)
        with pytest.raises(ValueError, match="CURRENT_TASK_SOURCE_RETRY_INVALID"):
            tasks.call("current_task.retry", {"job_id": receipt["job_id"], "use_source_chunks": "true"})
        retry = tasks.call("current_task.retry", {"job_id": receipt["job_id"], "use_source_chunks": mode != "retry-off"})
        assert retry["resume_from_node_id"] == failed
        receipt = worker.run_pending_once()
        assert len(models.embedded) == before
        assert models.calls.count("card") == 1 and models.calls.count("review") == 1, models.calls
    print(root, mode, models.calls, models.embedded, receipt.get("status"), receipt.get("reason_code"), flush=True)
    assert receipt["status"] == "SUCCEEDED", receipt
    assert "judgment" in models.calls
    job_id = receipt["job_id"]
    stage = worker.places.job(job_id) / "core_stages"
    def read(name):
        return json.loads((stage / (name + ".json")).read_text(encoding="utf-8"))
    assert read("06_context_pack")["summary"]["retrieval"] == ("VECTOR" if mode == "on" else "SOURCE_CHUNKS")
    assert tasks._core_context_pack_summary(job_id)["retrieval"] == read("06_context_pack")["summary"]["retrieval"]
    assert read("08_judgment")["trace_total"] == read("08_judgment")["trace_resolved"] == 1
    assert read("08_judgment")["ownership_propagation_receipt"]["result"] == "PASS"
    assert "gained 2 minutes" in (stage / "09_human_review.md").read_text(encoding="utf-8")
    nodes = {n["node_id"]: n for n in tasks.projector.project(job_id)["graph"]["workflow_nodes"]}
    if mode in ("off", "retry-off", "fail02"):
        assert nodes["02_CHUNK_EMBEDDING"]["skipped"] and not nodes["02_CHUNK_EMBEDDING"]["enable_toggle_eligible"]
    if mode == "off":
        assert not models.embedded and "chromadb" not in sys.modules and not executor.chroma_dir.exists()
        assert read("02_chunk_embedding")["status"] == "SKIPPED"
        assert not (stage / "02_embedding_query_readiness.json").exists()
        assert receipt["metrics"]["model_accounting"]["model_calls"] == len(models.calls)
    if mode == "on":
        assert len(models.embedded) >= 2 and read("04_05_review_admission")["outcome"] == "active"
        assert receipt["metrics"]["model_accounting"]["model_calls"] == len(models.calls) + len(models.embedded)
    from memorive.documents.library.core_products import CoreProducts
    from memorive.documents.library.product_controller import LibraryProductController
    from memorive.desktop.api.inbox_files import InboxFilesMixin
    from memorive.platform.folders.policy import ProfileFolderManager
    from memorive.platform.json_files import write_json_atomic
    profile = ProfileFolderManager(root / "profile")
    products = CoreProducts(service=service, profile_path=profile.path_for, state_dir=root / "state",
                            write_json_file=write_json_atomic, is_reparse_point=InboxFilesMixin._is_reparse_point)
    library = LibraryProductController(service, store, DESKTOP / "contracts/integration", DESKTOP / "fixtures_integration",
                                       root / "state/library", include_synthetic_projection=False,
                                       core_artifact_provider=products.rows)
    files = {entry["artifact_kind"]: library.read_core_artifact(key) for key, entry in library.core_artifacts().items()}
    assert {"CORE_CARD", "CORE_HUMAN_REVIEW", "CORE_CONTEXT_PACK", "CORE_ANALYSIS", "CORE_CHUNKS"} <= files.keys()
    assert b"gained 2 minutes" in files["CORE_ANALYSIS"][1]
    assert b"review_status: active" in files["CORE_CARD"][1]
    if mode == "off":
        research(root, profile, library, files["CORE_CLEAN_DOCUMENT"])


def research(root, profile, library, cleaned):
    from types import SimpleNamespace
    from memorive.desktop.service.service_main import build_settings_controller
    from memorive.desktop.settings.service_adapter import SettingsServiceAdapter
    from memorive.research.workspace import desktop, headless_models
    from memorive.research.workspace.service import ResearchWorkspace
    from tests.test_developer_access import Agent, client
    from tests.test_connected_questions import decode_research_prompt
    from research_qa import PROFILE

    def answer(*, prompt, response_schema, **kwargs):
        if "words" in response_schema["properties"]:
            result = {"words": ["clock", "minutes"]}
        else:
            evidence = decode_research_prompt(prompt)["evidence"]
            excerpt = next(e for e in evidence if "gained 2 minutes" in e["text"])
            result = {"answer": "The clock gained 2 minutes.", "citations": [excerpt["id"]], "needs_agent": False}
        return {"model_name": PROFILE["model_name"], "response": result,
                "execution_receipt": {"status": "PASS", "token_usage": {"input_tokens": 1}}}

    location = profile.path_for("WORKSPACE") / "research_workspace"
    service = SettingsServiceAdapter(build_settings_controller(root / "profile"))
    ws = desktop.create(service=service, library=library, local_models=None, profile_root=root / "profile",
                        workspace_root=location, desktop_call=None, stage_inbox_paths=None)
    ws.model = ws.words_model = answer
    ws.catalog = lambda: [dict(PROFILE)]
    thread = ws.thread_create()
    path, content = cleaned
    material = ws.index.add_library_file("default", path=path, root=path.parent, external_id="clock", title="Clock",
                                         material_layer="cleaned", expected_hash=hashlib.sha256(content).hexdigest())
    ws.attachments.configure(thread["id"], thread["revision"],
                             {"profile_ref": PROFILE["profile_ref"], "artifact_ids": [material["id"]]})
    job = ws.ask(thread["id"], "How much did the station clock gain?", "ask-clock", artifact_ids=[material["id"]])
    for future in list(ws.futures.values()):
        future.result(timeout=30)
    assert ws.job_status(job["id"])["status"] == "COMPLETE", ws.job_status(job["id"])
    assert ws.vector_control("default", "status")["state"] == "OFF"
    assert not ws.vectors.path.exists()
    grant = client(SimpleNamespace(ws=ws), "read", "model")
    ws.close()

    reopened = ResearchWorkspace(location, recover=False)
    headless_models.bind(reopened)
    try:
        assert reopened.vector_control("default", "status")["state"] == "OFF"
        assert reopened.thread_get(thread["id"])["messages"][-1]["citations"][0]["artifact_id"] == material["id"]
        agent = Agent(SimpleNamespace(ws=reopened), grant)
        failed, text = agent.call("memo_search", query="clock minutes", project="default")
        assert not failed and json.loads(text)["engine"].startswith("lexical_fallback"), text
        row = next(r for r in json.loads(text)["results"] if "gained 2 minutes" in r["text"])
        failed, text = agent.call("memo_read_evidence", evidence_id=row["id"], project="default",
                                  expected_hash=row["content_hash"])
        assert not failed and json.loads(text)["text"] == row["text"]
        assert not reopened.vectors.path.exists()
    finally:
        reopened.close()


@pytest.mark.parametrize("mode", ["off", "on", "fail02", "fail06", "retry-off"])
def test_pdf_flow(tmp_path, mode):
    env = dict(os.environ, HF_HUB_OFFLINE="1", ANONYMIZED_TELEMETRY="False")
    done = subprocess.run([sys.executable, "-B", str(Path(__file__).resolve()), str(tmp_path), mode],
                          capture_output=True, env=env, timeout=100)
    assert done.returncode == 0, (done.stdout + done.stderr).decode("utf-8", "replace")


if __name__ == "__main__":
    run(Path(sys.argv[1]).resolve(), sys.argv[2])

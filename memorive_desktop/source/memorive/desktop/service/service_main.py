"""Starts the background service: builds the settings controller, the inbox controller, the
review service and the application facade for one profile, writes the endpoint file the window
reads, and serves until the window asks it to stop or the parent process ends.
"""
from __future__ import annotations

import argparse
import asyncio
import ctypes
import hashlib
import hmac
import json
import logging
import os
from pathlib import Path
import re
import signal
import threading
from typing import Mapping
import uuid

from memorive.platform.jobs.durable_store import DurableJobStore
from memorive.desktop.service.facade import ApplicationFacade
from memorive.platform.folders import MaterialPlaces, ProfileFolderManager
from memorive.platform.windows_paths import windows_io_path
from memorive.exams.resources import exam_package

from memorive.desktop.service.adapters import RealFacadeAdapter
from memorive.desktop.service.composite_adapter import CompositeServiceAdapter
from memorive.documents.inbox import InboxController, InboxServiceAdapter
from memorive.models.local import LocalModelProductController
from memorive.desktop.current_task import build_core_execution_snapshot
from memorive.documents.workflow import (
    CorePipelineExecutor,
    CoreVerticalWorker,
    TaskControlStore,
)
from memorive.desktop.settings import (
    CapabilityProjection, CredentialReferenceManager, DirectoryPolicy,
    LiveModelValidationRunner, SettingsController, SettingsServiceAdapter,
    SettingsStore, QualityAnalysisExamExecutor, QualityCardDistillerExamExecutor,
    QualityAnalysisReviewerExamSuccessorExecutor,
    QualityNewEmbeddingExamExecutor,
    QualityNewCardDistillerLanguageBankExamExecutor,
    QualityOcrPageExamExecutor,
    QualityNewRerankerTextLanguageBankExamExecutor,
    QualityCardDistillerDirectExamExecutor,
    QualityCardReviewerExamSuccessorExecutor,
)
from memorive.desktop.settings.contracts import default_settings
from memorive.desktop.service.protocol import canonical_json_bytes
from memorive.desktop.service.service import ApplicationServiceHost


SECRET_ENV_NAME = "MEMORIVE_ServiceContracts_IPC_SECRET_HEX"


def _configure_shutdown_order(raw_parent_level, *, kernel=None):
    """Ends after the GUI at Windows session end, keeping existing flags. Windows ends higher levels first
    and 0x100..0x3ff are the application's; no guessed timeout, SHUTDOWN_NORETRY or forced kill.
    """
    result = {'status': 'UNBOUND', 'parent_level': None, 'level': None}
    if not isinstance(raw_parent_level, str) or not raw_parent_level.isdecimal():
        return result
    parent_level = int(raw_parent_level)
    result['parent_level'] = parent_level
    if not 0x100 < parent_level <= 0x3ff:
        return result
    if kernel is None:
        if os.name != 'nt':
            return result
        kernel = ctypes.windll.kernel32
    level, flags = ctypes.c_uint(), ctypes.c_uint()
    result['status'] = 'UNAVAILABLE'
    if not kernel.GetProcessShutdownParameters(ctypes.byref(level), ctypes.byref(flags)):
        return result
    result.update(previous_level=level.value, flags=flags.value)
    if not kernel.SetProcessShutdownParameters(parent_level - 1, flags.value):
        return result
    if not kernel.GetProcessShutdownParameters(ctypes.byref(level), ctypes.byref(flags)):
        return result
    result.update(level=level.value, flags=flags.value)
    if level.value == parent_level - 1:
        result['status'] = 'APPLIED'
    return result


def _stop_requested(endpoint_file, secret, parent_pid, pid):
    path=endpoint_file.with_name(endpoint_file.name.replace('.endpoint.json','.stop.json'))
    try:
        item=json.loads(path.read_text(encoding='utf8'))
        if set(item)!={'parent_pid','pid','action','hmac_sha256'}:
            return False
        payload={k:item[k] for k in ('parent_pid','pid','action')}
        if payload!={'parent_pid':parent_pid,'pid':pid,'action':'STOP'}:
            return False
        expected=hmac.new(secret,json.dumps(payload,sort_keys=True,separators=(',',':')).encode(),hashlib.sha256).hexdigest()
        return isinstance(item['hmac_sha256'],str) and hmac.compare_digest(item['hmac_sha256'],expected)
    except (OSError,ValueError,TypeError):
        return False


def _atomic_write(path: Path, value: dict[str, object]) -> None:
    target = windows_io_path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.parent / f".aw.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp"
    try:
        with temporary.open("xb") as stream:
            stream.write(canonical_json_bytes(value) + b"\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
    finally:
        if temporary.exists():
            temporary.unlink()


def build_settings_controller(profile_root: Path) -> SettingsController:
    from memorive.models.scheduling import TASK_CATEGORIES
    TASK_CATEGORIES.bind(profile_root)
    folders = ProfileFolderManager(profile_root)
    settings_root = folders.path_for("SETTINGS")
    workspace = folders.path_for("WORKSPACE")
    artifacts = folders.path_for("ARTIFACTS")
    workspace.mkdir(parents=True, exist_ok=True)
    artifacts.mkdir(parents=True, exist_ok=True)
    from memorive.desktop.settings.public_defaults import capabilities
    fixture = capabilities()
    store = SettingsStore(
        settings_root,
        default_factory=lambda: default_settings(
            workspace_root=str(workspace), artifact_root=str(artifacts)
        ),
    )
    from memorive.desktop.settings.store import follow_moved_data_folder
    follow_moved_data_folder(store, profile_root, {"workspace_root": workspace, "artifact_root": artifacts})
    current = store.load()["settings"]
    allowed_roots = [profile_root]
    for value in (
        current["directories"]["workspace_root"],
        current["directories"]["artifact_root"],
        current["directories"]["external_library"].get("root"),
    ):
        if value and Path(value).exists() and Path(value).is_dir():
            allowed_roots.append(Path(value))
    credentials = CredentialReferenceManager(use_windows_backend=True)
    workflow_exam_catalog = None  # New installations have no inherited exam results.
    exam_scratch = folders.path_for("MODEL_VALIDATION")
    exam_executors: tuple[object, ...] = ()
    # The scoring code and the folder of the exam packs (memorive/exams/resources.py).
    quality_package, quality_assets = exam_package()
    distiller_executor = QualityCardDistillerExamExecutor(
        scratch_root=exam_scratch,
        quality_package=quality_package,
        reference_pack_root=(
            quality_assets
            / "card_distiller_exam"
            / "v1"
            / "reference_pack"
        ),
        pricing_profile_path=(
            quality_assets
            / "card_distiller_exam"
            / "v1"
            / "deepseek_flash_to_pro_profile.public.json"
        ),
    )
    reviewer_executor = QualityCardReviewerExamSuccessorExecutor(
        scratch_root=exam_scratch,
        quality_package=quality_package,
        reference_pack_root=(
            quality_assets
            / "card_reviewer_exam"
            / "v2"
            / "reference_pack"
        ),
        pricing_profile_path=(
            quality_assets
            / "card_distiller_exam"
            / "v1"
            / "deepseek_flash_to_pro_profile.public.json"
        ),
    )
    direct_distiller_executor = QualityNewCardDistillerLanguageBankExamExecutor(
        scratch_root=exam_scratch,
        quality_package=quality_package,
        reference_pack_root=(
            quality_assets
            / "card_distiller_exam"
            / "v2"
            / "reference_pack"
        ),
        pricing_profile_path=(
            quality_assets
            / "card_distiller_exam"
            / "v1"
            / "deepseek_flash_to_pro_profile.public.json"
        ),
    )
    analysis_executor = QualityAnalysisExamExecutor(
        scratch_root=exam_scratch,
        quality_package=quality_package,
        reference_pack_root=(
            quality_assets
            / "analysis_exam"
            / "v1"
            / "reference_pack"
        ),
        pricing_profile_path=(
            quality_assets
            / "card_distiller_exam"
            / "v1"
            / "deepseek_flash_to_pro_profile.public.json"
        ),
    )
    embedding_executor = QualityNewEmbeddingExamExecutor(
        scratch_root=exam_scratch,
        quality_package=quality_package,
        reference_pack_root=(
            quality_assets
            / "embedding_text_exam"
            / "v3"
            / "reference_pack"
        ),
    )
    ocr_executor = QualityOcrPageExamExecutor(
        scratch_root=exam_scratch,
        quality_package=quality_package,
        reference_pack_root=(
            quality_assets
            / "ocr_page_exam"
            / "v3"
            / "reference_pack"
        ),
    )
    reranker_executor = QualityNewRerankerTextLanguageBankExamExecutor(
        scratch_root=exam_scratch,
        quality_package=quality_package,
        reference_pack_root=(
            quality_assets
            / "reranker_text_exam"
            / "v2"
            / "reference_pack"
        ),
    )
    analysis_reviewer_pack_root_text = os.environ.get(
        "MEMORIVE_ANALYSIS_REVIEWER_PACK_ROOT"
    )
    analysis_reviewer_pack_root = (
        Path(analysis_reviewer_pack_root_text).resolve()
        if analysis_reviewer_pack_root_text
        else (
            profile_root.parent
            / "formal_local_reference_packs"
            / "analysis_reviewer_a4"
        ).resolve()
    )
    analysis_reviewer_executor = (
        QualityAnalysisReviewerExamSuccessorExecutor(
            scratch_root=exam_scratch,
            quality_package=quality_package,
            reference_pack_root=analysis_reviewer_pack_root,
            pricing_profile_path=(
                quality_assets
                / "card_distiller_exam"
                / "v1"
                / "deepseek_flash_to_pro_profile.public.json"
            ),
        )
    )
    exam_executors = (
        direct_distiller_executor,
        distiller_executor,
        reviewer_executor,
        analysis_executor,
        analysis_reviewer_executor,
        embedding_executor,
        ocr_executor,
        reranker_executor,
    )

    def resolve_local_profile(profile_ref: str) -> Mapping[str, object] | None:
        try:
            registry = LocalModelProductController(
                profile_root.parent / "local_models"
            )
            projection = registry.call("local_models.list", {})
        except (OSError, ValueError):
            return None
        recognized = projection.get("recognized_models")
        if not isinstance(recognized, list):
            return None
        return next(
            (
                row
                for row in recognized
                if isinstance(row, dict) and row.get("profile_ref") == profile_ref
            ),
            None,
        )
    from memorive.exams.data_anomaly import DataAnomalyExamExecutor
    exam_executors=(*exam_executors,DataAnomalyExamExecutor(exam_scratch))
    validation_runner = LiveModelValidationRunner(
        credential_resolver=credentials.resolve_for_validation,
        preferences_loader=lambda: store.load(recover_corruption=False)["settings"][
            "preferences"
        ],
        scratch_root=folders.path_for("MODEL_VALIDATION"),
    )
    from memorive.exams.runner import WorkflowExams
    workflow_exams = WorkflowExams(
        runner=validation_runner,
        local_profile_resolver=resolve_local_profile,
        catalog=workflow_exam_catalog,
        executors=exam_executors,
    )
    controller = SettingsController(
        store=store,
        credentials=credentials,
        capabilities=CapabilityProjection(
            fixture["capabilities"], revision=fixture["revision"]
        ),
        directory_policy=DirectoryPolicy(allowed_roots),
        model_validation_runner=validation_runner,
        workflow_exams=workflow_exams,
        local_profile_resolver=resolve_local_profile,
    )
    controller.import_cached_exam_scores()
    return controller


def build_inbox_controller(
    profile_root: Path, *, include_sample_track: bool = False
) -> InboxController:
    folders = ProfileFolderManager(profile_root)
    # The sample track (sample mode) imports the made-up files in memorive_desktop/fixtures/source; see fixtures/README.md.
    fixture_root = Path(__file__).resolve().parents[4] / "fixtures" / "source"
    user_source_root = folders.path_for("INBOX_SOURCE")
    user_source_root.mkdir(parents=True, exist_ok=True)
    controller = InboxController(
        source_roots=(
            [fixture_root, user_source_root]
            if include_sample_track
            else [user_source_root]
        ),
        data_root=folders.path_for("INBOX"),
        maximum_bytes=64 * 1024 * 1024,
        minimum_free_bytes=256,
        include_sample_projection=include_sample_track,
    )
    from memorive.research.discovery.work_index import WorkIndex
    controller.work_index = WorkIndex(folders.path_for("WORKSPACE") / "research")
    if not include_sample_track:
        return controller
    fixture_paths = [
        fixture_root / "sample.pdf",
        fixture_root / "unicode" / "研究_合成样例.md",
        fixture_root / "unsupported.exe",
        fixture_root / "sample.xlsx",
        fixture_root / "sample.pptx",
        fixture_root / "basic.txt",
    ]
    expected_names = {path.name for path in fixture_paths}
    existing_by_name = {}
    for item in controller.store.list_items():
        if item.get("source_kind") not in {"fixture", "sample"}:
            continue
        if item.get("source_name") not in expected_names:
            continue
        if item.get("source_kind") == "fixture":
            item = controller.store.update_item(
                item["item_id"],
                "SAMPLE_TRACK_METADATA_MIGRATED",
                lambda row: row.update({"source_kind": "sample"}),
            )
        existing_by_name.setdefault(item["source_name"], item)

    missing_paths = [path for path in fixture_paths if path.name not in existing_by_name]
    new_item_ids = set()
    if missing_paths:
        manifest = []
        for path in missing_paths:
            digest = hashlib.sha256(path.read_bytes()).hexdigest().upper()
            manifest.append(f"{path.name}:{path.stat().st_size}:{digest}")
        request_fingerprint = hashlib.sha256("\n".join(manifest).encode("utf-8")).hexdigest()[:16]
        receipt = controller.import_paths(
            missing_paths,
            request_id=f"inbox-inbox-bootstrap-sample-{request_fingerprint}",
            source_kind="sample",
        )
        for row in receipt["items"]:
            item = row["item"]
            existing_by_name[item["source_name"]] = item
            new_item_ids.add(item["item_id"])

    items = [existing_by_name[path.name] for path in fixture_paths if path.name in existing_by_name]
    if items and items[0]["state"] in {"QUEUED", "ERROR", "PROCESSING"}:
        dispatch_key = (
            f"sample-bootstrap-processing-{items[0]['item_id']}"
            if items[0]["item_id"] in new_item_ids
            else "inbox-inbox-bootstrap-processing-v1"
        )
        controller.dispatch(items[0]["item_id"], idempotency_key=dispatch_key)
    for item in items[1:3]:
        current = controller.store.read_item(item["item_id"])
        if current["state"] in {"QUEUED", "ERROR"} and not current.get("starred"):
            controller.set_starred(item["item_id"], True)
    return controller


def _parent_process_alive(parent_pid: int) -> bool:
    if isinstance(parent_pid, bool) or not isinstance(parent_pid, int) or parent_pid <= 0:
        return False
    if os.name == "nt":
        import ctypes

        process_query_limited_information = 0x1000
        still_active = 259
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(
            process_query_limited_information, False, parent_pid
        )
        if not handle:
            return False
        try:
            exit_code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(exit_code)):
                return False
            return exit_code.value == still_active
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(parent_pid, 0)
    except (OSError, ProcessLookupError):
        return False
    return True


async def weekly_external_refresh(controller, stop) -> None:
    """Application-owned catch-up loop; no standalone scheduler or inference."""
    while not stop.is_set():
        try:
            def update():
                controller.external_data_sources.enable_weekly_updates()
                return controller._leaderboard_service().refresh(automatic=True, should_stop=stop.is_set)
            await asyncio.to_thread(update)
        except (ValueError, OSError, TypeError, KeyError):
            # Source failures show in metadata receipts and UI state; they never take down the app or exam service.
            pass
        try:
            await asyncio.wait_for(stop.wait(), timeout=60)
        except asyncio.TimeoutError:
            continue


async def run(
    profile_root: Path,
    endpoint_file: Path,
    *,
    parent_pid: int,
    service_revision: int,
    startup_log_folder: Path | None = None,
) -> int:
    if not _parent_process_alive(parent_pid):
        raise RuntimeError("APPLICATION_SERVICE_PARENT_NOT_LIVE")
    if isinstance(service_revision, bool) or not isinstance(service_revision, int) or service_revision <= 0:
        raise RuntimeError("APPLICATION_SERVICE_REVISION_INVALID")
    rendered_secret = os.environ.get(SECRET_ENV_NAME, "")
    if not re.fullmatch(r"[0-9A-Fa-f]{64}", rendered_secret):
        raise RuntimeError(f"{SECRET_ENV_NAME}_MISSING_OR_INVALID")
    secret = bytes.fromhex(rendered_secret)
    del rendered_secret
    shutdown_order = _configure_shutdown_order(os.environ.get('MEMORIVE_DESKTOP_PARENT_SHUTDOWN_LEVEL', ''))
    shutdown_order.update(schema_version='ApplicationServiceShutdownOrder-v1', pid=os.getpid(), parent_pid=parent_pid)
    _atomic_write(endpoint_file.with_name(endpoint_file.name.replace('.endpoint.json', '.shutdown_order.json')), shutdown_order)
    folders = ProfileFolderManager(profile_root)
    service_root = folders.path_for("SERVICE")
    store = DurableJobStore(service_root / "business.sqlite3", owner_id="inbox-application-service")
    # DiagnosticCore's frozen contract wants a root locator even for the SQLite store; metadata only, never
    # sent over IPC or into support projections.
    store.root = service_root
    facade = ApplicationFacade(store)
    settings_controller = build_settings_controller(profile_root)
    startup_settings = settings_controller.get_state()["settings"]
    # Settings > log level: what this process writes to its log, the stderr file of this start.
    # Normal keeps warnings and errors; detailed adds one line per request. Read once, at start.
    logging.basicConfig(
        level=(
            logging.INFO
            if startup_settings["preferences"]["log_level"] == "DETAILED"
            else logging.WARNING
        ),
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    inbox_controller = build_inbox_controller(
        profile_root,
        include_sample_track=os.environ.get("MEMORIVE_Desktop_TEST_FIXTURE_MODE") == "1",
    )
    inbox_controller.job_state_provider = facade.get_job
    inbox_controller.recover()

    from memorive.documents.processing.document_structure.desktop import StructureDesktop
    structure_controller=StructureDesktop(MaterialPlaces(folders.path_for).jobs,MaterialPlaces(folders.path_for))

    def workflow_snapshot(plan: str | None = None) -> Mapping[str, object]:
        """The job shape of a task: by default the plan the settings give; plan analysis_for_card for a question asked
        of a delivered card (documents/workflow/card_analysis.py), an action of its own."""
        state = settings_controller.get_state()
        settings = state.get("settings") if isinstance(state, Mapping) else None
        revision = state.get("revision") if isinstance(state, Mapping) else None
        if not isinstance(settings, Mapping) or not isinstance(revision, int):
            raise RuntimeError("Core_SETTINGS_STATE_UNAVAILABLE")
        local_projection = LocalModelProductController(
            profile_root.parent / "local_models"
        ).call("local_models.list", {})
        local_profiles = local_projection.get("recognized_models")
        if not isinstance(local_profiles, list):
            local_profiles = []
        return build_core_execution_snapshot(
            settings,
            settings_revision=revision,
            local_model_profiles=local_profiles,
            document_structure_config=structure_controller.snapshot(),
            plan=plan,
        )

    def core_workflow_snapshot() -> Mapping[str, object]:
        """The job shape for a new task; its processing plan follows the analysis step's switch in the settings."""
        return workflow_snapshot()

    inbox_controller.workflow_snapshot_provider = core_workflow_snapshot
    core_task_controls = TaskControlStore(folders.path_for("Core_TASK_CONTROLS"))
    inbox_controller.job_state_provider = lambda job_id: {
        **facade.get_job(job_id), "pause_node_id":core_task_controls.pause_point(job_id)}
    from memorive.research.recommendations.interactions import record_analysis
    # A paper processed again whose original stays in Zotero: renamed or moved there, it is found by its keys in
    # what the window's last Zotero sync wrote (documents/storage/external.py where).
    from memorive.documents.storage import external
    from memorive.research.workspace.desktop_connections import zotero_path_in_file
    research_database = folders.path_for("WORKSPACE") / "research_workspace" / "research_workspace_v1.sqlite3"
    external.locate_with("zotero", lambda record: zotero_path_in_file(research_database, record))
    core_worker = CoreVerticalWorker(
        facade=facade,
        inbox=inbox_controller,
        profile_root=profile_root,
        workflow_snapshot_provider=core_workflow_snapshot,
        executor=CorePipelineExecutor(
            validation_runner=settings_controller.model_validation_runner,
            runtime_root=folders.path_for("Core_RUNTIME"),
            task_control_store=core_task_controls,
            interaction_sink=lambda context,result:record_analysis(
                folders.path_for("WORKSPACE")/"research",settings_controller.research_get()["config"],context,result),
        ),
        task_control_store=core_task_controls,
    )
    from memorive.documents.data_review.service import ReviewService
    reviews=ReviewService(core_worker,settings_controller.model_validation_runner)
    reviews.structure=structure_controller
    core_worker.review_service=reviews
    # What became of a document task, for the inbox's processed list (look_for_files False) and details.
    from memorive.documents.workflow.outcome import job_outcome
    inbox_controller.task_outcome_provider = lambda job_id, *, look_for_files=False: job_outcome(
        facade.get_job(job_id), core_worker.places, overrides=core_task_controls.overrides(job_id),
        look_for_files=look_for_files)
    core_worker.executor.review_service=reviews
    # A question asked of a delivered card (documents/workflow/card_analysis.py): its task's input is frozen against
    # the card task's record and products, and the workflow of plan analysis_for_card.
    from memorive.documents.workflow import card_analysis
    inbox_controller.card_analysis_requester = lambda **request: card_analysis.request(
        inbox_controller, facade, core_worker.places, workflow_snapshot, **request)
    inbox_controller.card_analysis_readiness_provider = lambda: card_analysis.readiness(workflow_snapshot)
    from memorive.documents.storage.copies import PaperCopies
    from memorive.documents.storage.mover import PaperMover
    from memorive.documents.storage.papers import PaperJobs
    from memorive.documents.storage.service import StorageService
    papers = PaperJobs(facade, core_worker.places)
    copies = PaperCopies(core_worker.places, papers, inbox_controller, core_worker.executor.sandbox_root)
    mover = PaperMover(core_worker.places, papers, copies, core_worker)
    core_worker.mover = inbox_controller.mover = mover
    product_adapter = CompositeServiceAdapter(
            RealFacadeAdapter(facade),
            SettingsServiceAdapter(settings_controller),
            InboxServiceAdapter(inbox_controller),
            reviews=reviews,
            storage=StorageService(core_worker.places, profile_root, mover),
        )
    if os.environ.get("MEMORIVE_TEST_CONSOLE_AUTO_EXECUTION") == "DISABLED":
        from memorive.desktop.test_console.service_adapter import ConsoleServiceAdapter
        product_adapter = ConsoleServiceAdapter(product_adapter, core_worker, os.environ["MEMORIVE_TEST_CONSOLE_SESSION_ID"])
    host = ApplicationServiceHost(product_adapter, secret=secret, host="127.0.0.1", port=0)
    await host.start()
    descriptor = {
        "schema_version": "ApplicationServiceEndpoint-v1",
        "protocol_version": "1.0",
        "host": "127.0.0.1",
        "port": host.bound_port,
        "pid": os.getpid(),
        "parent_pid": parent_pid,
        "service_revision": service_revision,
        "profile_root": str(profile_root),
        "secret_env_name": SECRET_ENV_NAME,
        "secret_value_recorded": False,
        "external_network_calls": 0,
        "external_model_calls": 0,
        "credential_value_reads": 0,
        "status": "READY",
    }
    _atomic_write(endpoint_file, descriptor)
    print(json.dumps({key: descriptor[key] for key in ("schema_version", "protocol_version", "host", "port", "pid", "status")}, sort_keys=True), flush=True)
    stop = asyncio.Event()

    async def monitor_parent() -> None:
        while _parent_process_alive(parent_pid):
            if _stop_requested(endpoint_file,secret,parent_pid,os.getpid()):
                break
            await asyncio.sleep(0.25)
        stop.set()

    parent_monitor = asyncio.create_task(monitor_parent())
    core_worker_task = (
        None
        if os.environ.get("MEMORIVE_Desktop_TEST_FIXTURE_MODE") == "1" or os.environ.get("MEMORIVE_TEST_CONSOLE_AUTO_EXECUTION") == "DISABLED"
        else asyncio.create_task(core_worker.run_forever(
            stop, copy_saved_vectors=next(node["enabled"] for node in startup_settings["workflow"]["nodes"]
                                          if node["node_id"] == "chunk_embedding"),
        ))
    )
    moving_stopped = threading.Event()
    if core_worker_task is not None:
        threading.Thread(target=mover.run, args=(moving_stopped,), name="MemoStorage", daemon=True).start()
    reference_worker_task = (
        None if os.environ.get("MEMORIVE_Desktop_TEST_FIXTURE_MODE") == "1" or os.environ.get("MEMORIVE_TEST_CONSOLE_AUTO_EXECUTION") == "DISABLED"
        else asyncio.create_task(weekly_external_refresh(settings_controller, stop))
    )

    async def keep_logs_and_cache_within_settings() -> None:
        """Apply the log retention and the maximum cache chosen in Settings, at start and once a day."""
        from memorive.platform.logs.retention import apply as apply_log_retention
        from memorive.desktop.service.temporary_cache import limit as limit_temporary_cache

        while not stop.is_set():
            try:
                preferences = settings_controller.get_state()["settings"]["preferences"]
                await asyncio.to_thread(
                    limit_temporary_cache, folders.path_for("INBOX_SOURCE"), preferences["cache_limit_mb"]
                )
                await asyncio.to_thread(
                    apply_log_retention,
                    preferences["retention_days"],
                    log_path=core_worker.executor.ops_root / "runtime_log" / "log.txt",
                    launch_folder=endpoint_file.parent,
                    running_launch=endpoint_file.name.removesuffix(".endpoint.json"),
                    startup_log_folder=startup_log_folder,
                )
            except (OSError, KeyError, TypeError, ValueError):
                pass  # housekeeping only; the next pass tries again
            try:
                await asyncio.wait_for(stop.wait(), timeout=24 * 60 * 60)
            except asyncio.TimeoutError:
                pass

    retention_task = asyncio.create_task(keep_logs_and_cache_within_settings())

    def request_stop() -> None:
        stop.set()

    loop = asyncio.get_running_loop()
    for event in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(event, request_stop)
        except (NotImplementedError, RuntimeError):
            signal.signal(event, lambda *_: loop.call_soon_threadsafe(request_stop))
    try:
        await stop.wait()
    finally:
        moving_stopped.set()
        parent_monitor.cancel()
        retention_task.cancel()
        await asyncio.gather(retention_task, return_exceptions=True)
        if core_worker_task is not None:
            core_worker_task.cancel()
        if reference_worker_task is not None:
            reference_worker_task.cancel()
            await asyncio.gather(reference_worker_task, return_exceptions=True)
        await asyncio.gather(
            *(
                [parent_monitor, core_worker_task]
                if core_worker_task is not None
                else [parent_monitor]
            ),
            return_exceptions=True,
        )
        await host.close()
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Memorive local loopback application service")
    parser.add_argument("--profile-root", type=Path, required=True)
    parser.add_argument("--endpoint-file", type=Path, required=True)
    parser.add_argument("--parent-pid", type=int, required=True)
    parser.add_argument("--service-revision", type=int, required=True)
    parser.add_argument("--startup-log-folder", type=Path, help="where the window writes its start-up logs; they are kept as long as the settings say")
    arguments = parser.parse_args(argv)
    return asyncio.run(
        run(
            arguments.profile_root.resolve(),
            arguments.endpoint_file.resolve(),
            parent_pid=arguments.parent_pid,
            service_revision=arguments.service_revision,
            startup_log_folder=arguments.startup_log_folder,
        )
    )


if __name__ == "__main__":
    raise SystemExit(main())

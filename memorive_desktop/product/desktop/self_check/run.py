"""The self-check's order of steps, its receipt, and what happens when a step fails."""
from __future__ import annotations

import sys
import traceback
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app_files import sha256_file, write_json_exclusive
from self_check import steps_desk_assistant, steps_inbox, steps_pages, steps_work_log
from self_check.checks import all_checks
from self_check.window_probes import browser_version

if TYPE_CHECKING:
    import webview
    from memorive.desktop.api import ProductApi


class Requests:
    """What the pages ask the network for, from the moment the windows exist."""

    def __init__(self, *windows: webview.Window) -> None:
        self.remote: list[dict[str, str]] = []
        self.loopback: list[dict[str, str]] = []
        for window in windows:
            window.events.request_sent += self._sent

    def _sent(self, request) -> None:
        parsed = urllib.parse.urlparse(request.url)
        if parsed.scheme.lower() in {"http", "https", "ws", "wss"}:
            local = (parsed.hostname or "").lower() in {"127.0.0.1", "localhost", "::1"}
            (self.loopback if local else self.remote).append({"url": request.url, "method": request.method})


@dataclass
class Run:
    """One run: what it was started with. A step adds what later steps, the checks and the receipt use."""
    window: webview.Window
    assistant_window: webview.Window
    api: ProductApi
    evidence_dir: Path
    bundle: Path
    assistant_bundle: Path
    test_pdf: Path
    phase: str
    remote_requests: list[dict[str, str]]
    loopback_requests: list[dict[str, str]]
    drop_runtime: dict[str, Any]
    startup_diagnostics: dict[str, Any]


STEPS = (
    steps_pages.windows_are_loaded,
    steps_desk_assistant.desk_assistant_appears,
    steps_desk_assistant.desk_assistant_motions,
    steps_desk_assistant.desk_assistant_blinks,
    steps_desk_assistant.desk_assistant_menu,
    steps_inbox.import_a_pdf,
    steps_pages.pages_bootstrap,
    steps_inbox.drop_a_file,
    steps_pages.pages_are_used,
    steps_desk_assistant.drag_across_the_desktop,
    steps_desk_assistant.drag_under_many_deliveries,
    steps_desk_assistant.click_keeps_the_page,
    steps_inbox.delete_the_selected_item,
    steps_work_log.work_log,
    steps_pages.routes_and_bridges,
    steps_desk_assistant.desk_assistant_hides_and_returns,
    steps_pages.pictures_and_dashboard,
)


def run_test(window: webview.Window, assistant_window: webview.Window, api: ProductApi,
             evidence_dir: Path, bundle: Path, assistant_bundle: Path,
             test_pdf: Path, phase: str, result: dict[str, Any],
             requests: Requests,
             drop_runtime: dict[str, Any],
             startup_diagnostics: dict[str, Any]) -> None:
    receipt_path = evidence_dir / f"pywebview_product_{phase}.json"
    run = Run(window, assistant_window, api, evidence_dir, bundle, assistant_bundle, test_pdf, phase,
              requests.remote, requests.loopback, drop_runtime, startup_diagnostics)
    try:
        for step in STEPS:
            step(run)
        receipt = receipt_of(run)
        write_json_exclusive(receipt_path, receipt)
        if receipt["status"] != "PASS":
            raise RuntimeError(f"product checks failed: {receipt['checks']}")
        result.update({
            "status": "PASS",
            "phase": phase,
            "webview_startup": startup_diagnostics,
        })
    except Exception:
        failure_traceback = traceback.format_exc()
        failure = {
            "schema_version": "DesktopAssistant-IntegratedStandaloneProductFailure-v1",
            "status": "ERROR",
            "traceback": failure_traceback,
            "webview_startup": startup_diagnostics,
        }
        diagnostic_log = Path(str(startup_diagnostics.get("log_path", "")))
        if diagnostic_log.is_file():
            failure["webview_startup_log"] = {
                "path": str(diagnostic_log),
                "bytes": diagnostic_log.stat().st_size,
                "sha256": sha256_file(diagnostic_log),
            }
        result.update({
            "status": "ERROR",
            "traceback": failure_traceback,
            "webview_startup": startup_diagnostics,
        })
        if not receipt_path.exists():
            write_json_exclusive(receipt_path, failure)
    finally:
        try:
            assistant_window.destroy()
        except Exception:
            result.setdefault("assistant_destroy_error", traceback.format_exc())
        try:
            window.destroy()
        except Exception:
            result.setdefault("destroy_error", traceback.format_exc())


def receipt_of(run: Run) -> dict[str, Any]:
    checks = all_checks(run)
    return {
        "schema_version": "DesktopAssistant-IntegratedStandaloneProductReceipt-v1",
        "phase": run.phase,
        "webview_startup": run.startup_diagnostics,
        "versions": {"python": sys.version, "pywebview": "6.2.1", "webview2": browser_version(run.window)},
        "bundle": {"path": str(run.bundle), "bytes": run.bundle.stat().st_size, "sha256": sha256_file(run.bundle)},
        "assistant_bundle": {
            "path": str(run.assistant_bundle),
            "bytes": run.assistant_bundle.stat().st_size,
            "sha256": sha256_file(run.assistant_bundle),
        },
        "assistant": {
            "projection": run.assistant_projection,
            "restore": run.assistant_restore,
            "placement": run.assistant_placement,
            "inspect": run.assistant_inspect,
            "native_window": run.assistant_native,
            "initial_pointer_activation": run.assistant_initial_physical_click,
            "native_animation_matrix": run.assistant_native_animation_matrix,
            "native_after_animation_matrix": run.assistant_native_after_matrix,
            "native_blink_refresh_preservation": run.assistant_blink_refresh_preservation,
            "native_auto_blink": run.assistant_native_blink,
            "after_blink_pointer_activation": run.assistant_after_blink_physical_click,
            "desktop_transparency": run.assistant_desktop_transparency,
            "context_menu": run.assistant_context_menu,
            "after_menu_pointer_activation": run.assistant_after_menu_physical_click,
            "menu_screenshot": run.assistant_menu_screenshot,
            "test_move": run.assistant_test_move,
            "physical_drag": run.native_pet_drag,
            "physical_drag_desktop_span": run.native_pet_desktop_span,
            "completion_drag_over_main_stress": run.native_completion_drag_stress,
            "restore_after_transparency": run.assistant_restore_after_transparency,
            "hide_before_logo_reopen": run.assistant_hide,
            "hidden_native_window": run.assistant_hidden_native,
            "logo_toggle": run.assistant_logo_toggle,
            "reopened_native_window": run.assistant_reopened_native,
            "reopened_inspect": run.assistant_reopened_inspect,
            "pointer_activation": run.pet_focus,
            "screenshot": run.assistant_screenshot,
        },
        "ui_regression": run.ui_regression,
        "packaged_visual_qa": run.packaged_visual_qa,
        "settings_runtime": run.directory_runtime_evidence,
        "native_real_pdf": {
            "source": {
                "path": str(run.native_pdf_source),
                "bytes": run.native_pdf_source.stat().st_size,
                "sha256": run.native_pdf_source_sha256,
            },
            "stage": run.native_pdf_stage,
            "import": run.native_pdf_import,
            "sample_used": False,
        },
        "native_real_drop": {
            "source": {
                "path": str(run.native_drop_source),
                "bytes": run.native_drop_source.stat().st_size,
                "sha256": run.native_drop_source_sha256,
            },
            "handler": {
                "attached": run.drop_runtime.get("attached"),
                "attempt_count": run.drop_runtime.get("attempt_count"),
                "success_count": run.drop_runtime.get("success_count"),
                "failure_count": run.drop_runtime.get("failure_count"),
                "attach_error": run.drop_runtime.get("attach_error"),
                "last_error": run.drop_runtime.get("last_error"),
            },
            "receipt": run.native_drop_receipt,
            "detail": run.native_drop_detail,
            "sample_used": False,
        },
        "deleted_selected_inbox_detail": run.deleted_selected_detail,
        "inspect": run.inspect,
        "integrated_route_sweep": run.route_sweep,
        "integrated_bridge_inspect": run.bridge_inspect,
        "integrated_bridge_bootstrap_keys": sorted(run.bridge_bootstraps),
        "runtime_status": run.status,
        "bootstrap": run.bootstrap,
        "contract": run.contract,
        "projection": {"all": run.all_rows, "branch": run.branch, "central": run.central},
        "locators": {"job": run.job, "evidence": run.evidence},
        "export": {"preview": run.preview, "receipt": run.exported, "verification": run.verified},
        "faults": run.faults,
        "restore": run.restored,
        "effects": run.effects,
        "remote_requests": run.remote_requests,
        "loopback_resource_requests": run.loopback_requests,
        "screenshot": run.screenshot,
        "checks": checks,
        "acceptance_verdict": "NOT_ASSESSED",
        "status": "PASS" if all(checks.values()) else "FAIL",
    }

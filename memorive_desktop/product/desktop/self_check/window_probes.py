"""How the self-check looks at the main window and photographs its pages."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import TYPE_CHECKING, Any

from app_files import sha256_file
from page_calls import evaluate_promise

if TYPE_CHECKING:
    import webview


def browser_version(window: webview.Window) -> str:
    import clr
    clr.AddReference("System.Windows.Forms")
    from System import Action
    holder: dict[str, str] = {}
    form = window.native
    def read() -> None:
        holder["value"] = str(form.webview.CoreWebView2.Environment.BrowserVersionString)
    form.Invoke(Action(read))
    return holder.get("value", "")


def capture_window(window: webview.Window, destination: Path) -> dict[str, Any]:
    import clr
    clr.AddReference("System.Windows.Forms")
    clr.AddReference("System.IO")
    from Microsoft.Web.WebView2.Core import CoreWebView2CapturePreviewImageFormat
    from System import Action
    from System.IO import MemoryStream

    form = window.native
    holder: dict[str, Any] = {}

    def start() -> None:
        stream = MemoryStream()
        holder["stream"] = stream
        holder["task"] = form.webview.CoreWebView2.CapturePreviewAsync(
            CoreWebView2CapturePreviewImageFormat.Png, stream
        )

    form.Invoke(Action(start))
    task = holder["task"]
    if not task.Wait(15000):
        raise TimeoutError("WebView2 CapturePreviewAsync timed out")
    data = bytes(holder["stream"].ToArray())
    with destination.open("xb") as handle:
        handle.write(data)
    return {"path": str(destination), "bytes": destination.stat().st_size, "sha256": sha256_file(destination)}


def packaged_provider_visual_checks(inspection: dict[str, Any]) -> dict[str, bool]:
    card_count = int(inspection["card_count"])
    turn_count = int(inspection["turn_count"])
    return {
        "route_exact": inspection["route"] == "sessions",
        "provider_conversation_count_bounded": 1 <= card_count <= 20,
        "provider_filter_exact": inspection["all_cards_match_provider"] is True,
        "provider_mark_exact": inspection["source_marks_exact"] is True,
        "stable_titles_visible": (
            len(inspection["card_title_lengths"]) == card_count
            and all(int(value) > 0 for value in inspection["card_title_lengths"])
        ),
        "provider_times_visible": (
            int(inspection["card_time_nonempty_count"]) == card_count
        ),
        "complete_user_and_assistant_body": (
            turn_count >= 2
            and int(inspection["user_turn_count"]) >= 1
            and int(inspection["assistant_turn_count"]) >= 1
            and len(inspection["turn_roles"]) == turn_count
            and len(inspection["turn_text_lengths"]) == turn_count
            and all(int(value) > 0 for value in inspection["turn_text_lengths"])
        ),
        "detail_title_visible": int(inspection["detail_title_chars"]) > 0,
        "detail_source_visible": inspection["detail_source_present"] is True,
        "detail_time_visible": inspection["detail_time_present"] is True,
        "list_detail_ratio_40_60": 0.38 <= inspection["list_ratio"] <= 0.42,
        "no_page_horizontal_overflow": inspection["horizontal_overflow"] is False,
    }


def capture_packaged_visual_qa(
    window: webview.Window,
    evidence_dir: Path,
    phase: str,
    evidence_prefix: str = "packaged_visual",
) -> dict[str, Any]:
    """Capture provider and settings layouts from the actual packaged WebView.

    This test-only path is enabled by an explicit isolated import directory. It
    reads only synthetic/offline bundle files already placed in that directory.
    """
    import_root = os.environ.get("MEMORIVE_BROWSER_SESSION_IMPORT_DIR")
    if not import_root:
        return {
            "enabled": False,
            "provider_results": {},
            "settings": None,
            "status": "NOT_RUN_NO_ISOLATED_IMPORT_DIR",
        }

    provider_results: dict[str, Any] = {}
    expected_marks = {"deepseek": "DS", "gemini": "GM", "kimi": "KM"}
    for provider in ("deepseek", "gemini", "kimi"):
        provider_json = json.dumps(provider)
        expected_mark_json = json.dumps(expected_marks[provider])
        inspection = evaluate_promise(
            window,
            f"""
            (async () => {{
              const provider = {provider_json};
              const expectedMark = {expected_mark_json};
              const app = window.Memorive?.app;
              const bridge = window.Memorive?.sessionsBridge;
              app.activate('sessions');
              await bridge.query({{source:provider, search:'', limit_per_source:20}});
              const root = document.querySelector('[data-desktop-route="sessions"] #desktop-sessions-preview');
              const started = Date.now();
              const waitUntil = async (predicate, code) => {{
                while (!predicate()) {{
                  if (Date.now() - started > 12000) throw new Error(code);
                  await new Promise((resolve) => setTimeout(resolve, 80));
                }}
              }};
              await waitUntil(() => root && root.querySelectorAll('.desktop-sessions-card').length > 0, 'VISUAL_PROVIDER_LIST_TIMEOUT');
              const cards = [...root.querySelectorAll('.desktop-sessions-card')];
              const exactCards = cards.filter((card) => card.dataset.source === provider);
              if (!exactCards.length) throw new Error('VISUAL_PROVIDER_CARD_MISSING:' + provider);
              exactCards[0].click();
              await waitUntil(
                () => root.querySelectorAll('#sessions-turns .desktop-sessions-turn').length >= 2,
                'VISUAL_PROVIDER_DETAIL_TIMEOUT:' + provider
              );
              await new Promise((resolve) => setTimeout(resolve, 220));
              const turns = [...root.querySelectorAll('#sessions-turns .desktop-sessions-turn')];
              const stage = root.querySelector('#sessions-stage').getBoundingClientRect();
              const list = root.querySelector('#sessions-listpane').getBoundingClientRect();
              const detail = root.querySelector('#sessions-detail').getBoundingClientRect();
              return {{
                provider,
                route: document.body.dataset.desktopActiveRoute,
                card_count: exactCards.length,
                all_cards_match_provider: exactCards.length === cards.length,
                card_title_lengths: exactCards.map((card) => (card.dataset.title || '').trim().length),
                card_time_nonempty_count: exactCards.filter((card) => (card.querySelector('time')?.textContent || '').trim().length > 0).length,
                source_marks_exact: exactCards.every((card) => (card.querySelector('.desktop-sessions-source')?.textContent || '').trim() === expectedMark),
                detail_title_chars: (root.querySelector('#sessions-detail-title')?.textContent || '').trim().length,
                detail_source_present: (root.querySelector('#sessions-detail-source')?.textContent || '').trim().length > 0,
                detail_time_present: (root.querySelector('#sessions-detail-time')?.textContent || '').trim().length > 0,
                turn_count: turns.length,
                user_turn_count: turns.filter((turn) => turn.classList.contains('user')).length,
                assistant_turn_count: turns.filter((turn) => turn.classList.contains('assistant')).length,
                turn_roles: turns.map((turn) => turn.classList.contains('user') ? 'user' : (turn.classList.contains('assistant') ? 'assistant' : 'unknown')),
                turn_text_lengths: turns.map((turn) => (turn.querySelector('p')?.textContent || '').trim().length),
                list_ratio: list.width / (list.width + detail.width),
                left_gutter: list.left - stage.left,
                horizontal_overflow: root.scrollWidth > root.clientWidth + 1,
              }};
            }})()
            """,
            timeout=20.0,
        )
        screenshot_path = evidence_dir / f"{evidence_prefix}_{provider}_{phase}.png"
        screenshot = capture_window(window, screenshot_path)
        checks = packaged_provider_visual_checks(inspection)
        provider_results[provider] = {
            "inspection": inspection,
            "screenshot": screenshot,
            "checks": checks,
            "status": "PASS" if all(checks.values()) else "FAIL",
        }

    settings_inspection = evaluate_promise(
        window,
        r"""
        (async () => {
          const app = window.Memorive?.app;
          app.activate('settings');
          const root = document.querySelector('[data-desktop-route="settings"] #desktop-settings-preview');
          const category = root.querySelector('.desktop-settings-category[data-category="local-models"]');
          const title = category.querySelector('strong');
          const before = title.getBoundingClientRect();
          category.focus({preventScroll:true});
          await new Promise((resolve) => setTimeout(resolve, 180));
          const after = title.getBoundingClientRect();
          category.click();
          const started = Date.now();
          while (root.querySelector('[data-panel="local-models"]').hidden) {
            if (Date.now() - started > 8000) throw new Error('VISUAL_LOCAL_MODEL_PANEL_TIMEOUT');
            await new Promise((resolve) => setTimeout(resolve, 80));
          }
          const disclosure = root.querySelector('.desktop-settings-local-model-advanced');
          if (!disclosure.open) disclosure.querySelector('summary').click();
          await new Promise((resolve) => setTimeout(resolve, 220));
          const name = root.querySelector('#settings-local-model-name').getBoundingClientRect();
          const nativeSelect = root.querySelector('#settings-local-model-kind');
          const selectShell = nativeSelect.parentElement.querySelector('.desktop-settings-select-shell');
          const selectRect = (selectShell || nativeSelect).getBoundingClientRect();
          const endpoint = root.querySelector('#settings-local-model-endpoint').getBoundingClientRect();
          return {
            route: document.body.dataset.desktopActiveRoute,
            title_delta_x: after.left - before.left,
            title_delta_y: after.top - before.top,
            category_height: category.getBoundingClientRect().height,
            category_tooltip: category.dataset.desktopTip || '',
            category_tooltip_count: root.querySelectorAll('.desktop-settings-category[data-desktop-tip]').length,
            helper_copy: root.querySelector('[data-panel="local-models"] .desktop-settings-helper')?.textContent?.trim() || '',
            protocol_tip: root.querySelector('#settings-local-model-protocol-tip')?.textContent?.trim() || '',
            name_height: name.height,
            select_height: selectRect.height,
            endpoint_height: endpoint.height,
            panel_horizontal_overflow: root.querySelector('[data-panel="local-models"]').scrollWidth > root.querySelector('[data-panel="local-models"]').clientWidth + 1,
          };
        })()
        """,
        timeout=15.0,
    )
    settings_screenshot_path = evidence_dir / f"{evidence_prefix}_local_models_{phase}.png"
    settings_screenshot = capture_window(window, settings_screenshot_path)
    settings_checks = {
        "route_exact": settings_inspection["route"] == "settings",
        "hover_title_fixed": (
            abs(float(settings_inspection["title_delta_x"])) < 0.1
            and abs(float(settings_inspection["title_delta_y"])) < 0.1
        ),
        "category_height_readable": float(settings_inspection["category_height"]) >= 56.0,
        "category_black_tooltips_removed": (
            settings_inspection["category_tooltip_count"] == 0
            and not settings_inspection["category_tooltip"]
        ),
        "two_protocol_families_explained": "两类模型列表协议" in settings_inspection["protocol_tip"],
        "three_fields_aligned": (
            max(
                float(settings_inspection["name_height"]),
                float(settings_inspection["select_height"]),
                float(settings_inspection["endpoint_height"]),
            )
            - min(
                float(settings_inspection["name_height"]),
                float(settings_inspection["select_height"]),
                float(settings_inspection["endpoint_height"]),
            )
            <= 1.0
        ),
        "no_panel_horizontal_overflow": settings_inspection["panel_horizontal_overflow"] is False,
    }
    settings_result = {
        "inspection": settings_inspection,
        "screenshot": settings_screenshot,
        "checks": settings_checks,
        "status": "PASS" if all(settings_checks.values()) else "FAIL",
    }
    statuses = [row["status"] for row in provider_results.values()] + [settings_result["status"]]
    return {
        "enabled": True,
        "import_root_name": Path(import_root).name,
        "provider_results": provider_results,
        "settings": settings_result,
        "status": "PASS" if all(value == "PASS" for value in statuses) else "FAIL",
    }


def capture_visual_qa_compatibility(
    window: webview.Window, evidence_dir: Path, phase: str
) -> dict[str, Any]:
    """Compatibility wrapper for frozen visual-check test callers."""
    return capture_packaged_visual_qa(
        window,
        evidence_dir,
        phase,
        evidence_prefix="visual-check_visual",
    )

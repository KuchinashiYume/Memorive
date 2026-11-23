"""The steps of the self-check that are about the desk assistant."""
from __future__ import annotations

import ctypes
import json
import threading
import time
from typing import TYPE_CHECKING, Any

from desk_assistant.window import apply_assistant_native_presentation, configure_assistant_native
from page_calls import evaluate_promise
from self_check.assistant_probes import (
    capture_screen_rectangle,
    close_assistant_native_menu,
    inspect_assistant_desktop_transparency,
    inspect_assistant_native,
    inspect_assistant_native_interaction,
    inspect_assistant_visibility,
    invoke_assistant_native_auto_blink,
    invoke_assistant_physical_drag,
    invoke_assistant_physical_primary_click,
    open_assistant_native_menu,
)

if TYPE_CHECKING:
    from self_check.run import Run


def desk_assistant_appears(run: Run) -> None:
    """The desk assistant is set up and answers a click."""
    configure_assistant_native(
        run.assistant_window,
        run.api,
        reveal=True,
    )
    time.sleep(0.25)
    run.assistant_projection = evaluate_promise(
        run.window,
        "window.pywebview.api.assistant_bootstrap({reduced_motion:false})",
    )
    run.assistant_restore = evaluate_promise(
        run.window,
        "window.pywebview.api.assistant_shortcut({action_id:'RESTORE_DEFAULT_PLACEMENT'})",
    )
    run.assistant_placement = run.api.assistant_initial_placement()
    run.assistant_inspect = run.assistant_window.evaluate_js(
        "window.__Desktop_ASSISTANT_RUNTIME__.inspect()"
    )
    run.assistant_native = inspect_assistant_native(run.assistant_window, run.assistant_inspect)
    try:
        run.assistant_initial_physical_click = invoke_assistant_physical_primary_click(
            run.assistant_window
        )
    except Exception as error:
        raise RuntimeError(
            "ASSISTANT_INITIAL_POINTER_PROBE_FAILED:"
            + json.dumps(run.assistant_native, ensure_ascii=False, default=str)
        ) from error
    run.assistant_window.evaluate_js(
        "window.__Desktop_ASSISTANT_RUNTIME__.setAutoRefreshEnabled(false)"
    )


def desk_assistant_motions(run: Run) -> None:
    """Each motion plays once and ends."""
    run.assistant_native_animation_matrix: dict[str, Any] = {}
    for animation, attention, reason in (
        ("WORKING", "INFO", "JOB_RUNNING"),
        ("ATTENTION", "WARNING", "MESSAGE_WAITING_ACTION"),
        ("SUCCESS", "SUCCESS", "JOB_TERMINAL_SUCCESS"),
        ("ERROR", "ERROR", "MESSAGE_NEEDS_ATTENTION"),
    ):
        motion_before = inspect_assistant_native_interaction(run.assistant_window)
        motion_receipt = apply_assistant_native_presentation(
            run.assistant_window,
            {
                "animation_state": animation,
                "attention_state": attention,
                "reason_code": reason,
                "reduced_motion": False,
            },
        )
        motion_started = inspect_assistant_native_interaction(run.assistant_window)
        motion_deadline = time.monotonic() + 3.5
        motion_settled = motion_started
        while motion_settled["animation_locked"] and time.monotonic() < motion_deadline:
            time.sleep(0.05)
            motion_settled = inspect_assistant_native_interaction(run.assistant_window)
        if motion_settled["animation_locked"]:
            raise RuntimeError(f"ASSISTANT_NATIVE_{animation}_DID_NOT_SETTLE")
        run.assistant_native_animation_matrix[animation] = {
            "receipt": motion_receipt,
            "before": motion_before,
            "started": motion_started,
            "settled": motion_settled,
        }
    run.assistant_window.evaluate_js(
        "window.__Desktop_ASSISTANT_RUNTIME__.setAutoRefreshEnabled(true)"
    )
    run.assistant_projection = evaluate_promise(
        run.window,
        "window.pywebview.api.assistant_bootstrap({reduced_motion:false})",
    )
    assistant_bootstrap_deadline = time.monotonic() + 4.0
    run.assistant_native_after_matrix = inspect_assistant_native_interaction(run.assistant_window)
    while (
        run.assistant_native_after_matrix["animation_locked"]
        and time.monotonic() < assistant_bootstrap_deadline
    ):
        time.sleep(0.05)
        run.assistant_native_after_matrix = inspect_assistant_native_interaction(run.assistant_window)
    if run.assistant_native_after_matrix["animation_locked"]:
        raise RuntimeError("ASSISTANT_NATIVE_BOOTSTRAP_DID_NOT_SETTLE")


def desk_assistant_blinks(run: Run) -> None:
    """The blink, what keeps its time, and what does not wait behind it."""
    assistant_blink_refresh_before = inspect_assistant_native_interaction(run.assistant_window)
    assistant_blink_refresh_receipts = [
        apply_assistant_native_presentation(
            run.assistant_window, run.assistant_projection["presentation"]
        )
        for _ in range(2)
    ]
    assistant_blink_refresh_after = inspect_assistant_native_interaction(run.assistant_window)
    run.assistant_blink_refresh_preservation = {
        "before": assistant_blink_refresh_before,
        "receipts": assistant_blink_refresh_receipts,
        "after": assistant_blink_refresh_after,
    }
    assistant_blink_scheduled = inspect_assistant_native_interaction(run.assistant_window)
    assistant_blink_trigger = invoke_assistant_native_auto_blink(run.assistant_window)
    assistant_blink_working_receipt = apply_assistant_native_presentation(
        run.assistant_window,
        {
            "animation_state": "WORKING",
            "attention_state": "INFO",
            "reason_code": "JOB_RUNNING",
            "reduced_motion": False,
        },
    )
    assistant_blink_after_working_projection = inspect_assistant_native_interaction(
        run.assistant_window
    )
    # assistant_pets.html keeps the first closed-eye frame from 1200 to
    # 1650 ms. Sample the middle of that interval so the evidence proves
    # an actually rendered closed frame instead of only a state label.
    time.sleep(1.38)
    assistant_blink_closed = inspect_assistant_native_interaction(run.assistant_window)
    assistant_blink_closed_screenshot = capture_screen_rectangle(
        inspect_assistant_visibility(run.assistant_window),
        run.evidence_dir / f"pywebview_assistant_blink_closed_{run.phase}.png",
    )
    assistant_blink_deadline = time.monotonic() + 3.0
    assistant_blink_settled = assistant_blink_closed
    while (
        assistant_blink_settled["animation_locked"]
        and time.monotonic() < assistant_blink_deadline
    ):
        time.sleep(0.05)
        assistant_blink_settled = inspect_assistant_native_interaction(run.assistant_window)
    if assistant_blink_settled["animation_locked"]:
        raise RuntimeError("ASSISTANT_NATIVE_AUTO_BLINK_DID_NOT_SETTLE")
    time.sleep(1.0)
    assistant_blink_post_settle = inspect_assistant_native_interaction(
        run.assistant_window
    )
    run.assistant_native_blink = {
        "scheduled": assistant_blink_scheduled,
        "trigger": assistant_blink_trigger,
        "working_projection_during_blink": assistant_blink_working_receipt,
        "after_working_projection": assistant_blink_after_working_projection,
        "closed": assistant_blink_closed,
        "settled": assistant_blink_settled,
        "post_settle": assistant_blink_post_settle,
        "closed_screenshot": assistant_blink_closed_screenshot,
    }
    run.assistant_after_blink_physical_click = invoke_assistant_physical_primary_click(
        run.assistant_window
    )


def desk_assistant_menu(run: Run) -> None:
    """The menu opens and is dismissed by a click outside and by Escape."""
    # The WebView is now a hidden bootstrap carrier and deliberately has no
    # visual or pointer authority. Exercising its requestAnimationFrame
    # menu path would wait on a throttled hidden renderer and would test a
    # surface the user cannot reach. The native ContextMenuStrip below is
    # the sole product menu and receives the full interaction test.
    assistant_html_context_menu = {
        "disabled": True,
        "reason": "HIDDEN_BOOTSTRAP_WEBVIEW_NO_VISUAL_AUTHORITY",
    }
    assistant_native_menu_open = open_assistant_native_menu(run.assistant_window)
    run.assistant_menu_screenshot = capture_screen_rectangle(
        assistant_native_menu_open["bounds"],
        run.evidence_dir / f"native_assistant_menu_{run.phase}.png",
    )
    assistant_native_menu_outside = close_assistant_native_menu(
        run.assistant_window, "outside-pointer"
    )
    assistant_native_menu_reopen = open_assistant_native_menu(run.assistant_window)
    assistant_native_menu_escape = close_assistant_native_menu(
        run.assistant_window, "escape"
    )
    run.assistant_context_menu = {
        "native": {
            **assistant_native_menu_open,
            "outside_dismiss": assistant_native_menu_outside,
            "reopen": assistant_native_menu_reopen,
            "escape_dismiss": assistant_native_menu_escape,
        },
        "html_fallback": assistant_html_context_menu,
    }
    run.assistant_after_menu_physical_click = invoke_assistant_physical_primary_click(
        run.assistant_window
    )


def drag_across_the_desktop(run: Run) -> None:
    """The desk assistant is dragged from one corner of the desktop to the other."""
    # Exercise both opposite pet-window edges through the real pointer
    # path. Work-area coordinates are physical pixels while the 90x90
    # pywebview size is logical, so each monitor's own DPI participates.
    run.primary_assistant_area = next(
        (area for area in run.api._desk_assistant.areas if area.primary),
        run.api._desk_assistant.areas[0],
    )
    visible_left, visible_top, run.visible_width, run.visible_height = run.api._desk_assistant.visible_bounds(
        run.api._desk_assistant.placement_class(
            monitor_id=run.primary_assistant_area.monitor_id,
            x=0,
            y=0,
            width=90,
            height=90,
            dpi_percent=int(run.primary_assistant_area.dpi_percent),
        )
    )
    run.center_form_x = (
        run.primary_assistant_area.left
        + (run.primary_assistant_area.right - run.primary_assistant_area.left - run.visible_width) // 2
        - visible_left
    )
    run.center_form_y = (
        run.primary_assistant_area.top
        + (run.primary_assistant_area.bottom - run.primary_assistant_area.top - run.visible_height) // 2
        - visible_top
    )
    run.assistant_test_move = run.api.assistant_move_window({
        "x": run.center_form_x,
        "y": run.center_form_y,
        "persist": False,
    })
    time.sleep(0.2)
    top_left_form_x = run.primary_assistant_area.left - visible_left
    top_left_form_y = run.primary_assistant_area.top - visible_top
    run.native_pet_drag_top_left = invoke_assistant_physical_drag(
        run.assistant_window,
        dx=top_left_form_x - run.center_form_x,
        dy=top_left_form_y - run.center_form_y,
    )
    bottom_right_form_x = run.primary_assistant_area.right - visible_left - run.visible_width
    bottom_right_form_y = run.primary_assistant_area.bottom - visible_top - run.visible_height
    run.native_pet_drag = invoke_assistant_physical_drag(
        run.assistant_window,
        dx=bottom_right_form_x - top_left_form_x,
        dy=bottom_right_form_y - top_left_form_y,
    )
    run.native_pet_desktop_span = {
        "work_area": {
            "monitor_id": run.primary_assistant_area.monitor_id,
            "left": run.primary_assistant_area.left,
            "top": run.primary_assistant_area.top,
            "right": run.primary_assistant_area.right,
            "bottom": run.primary_assistant_area.bottom,
        },
        "top_left": run.native_pet_drag_top_left,
        "bottom_right": run.native_pet_drag,
        "enumerated_monitor_count": len(run.api._desk_assistant.areas),
    }


def drag_under_many_deliveries(run: Run) -> None:
    """A hundred completions arrive while the desk assistant is dragged over the main window."""
    # Reproduce the reported failure surface: one terminal animation starts,
    # ninety-nine more completion deliveries arrive while the user drags
    # the pet from a desktop edge onto the live Memorive window. The drag must
    # own the pet immediately, duplicate completion motions must not start,
    # and both the main HWND and the transparent corners must stay healthy.
    completion_stress_before = inspect_assistant_native_interaction(
        run.assistant_window
    )
    completion_stress_receipts = [apply_assistant_native_presentation(
        run.assistant_window,
        {
            "animation_state": "SUCCESS",
            "attention_state": "SUCCESS",
            "reason_code": "JOB_TERMINAL_SUCCESS",
            "locator": "memorive://job/presentation-stress-native-stress-000",
            "delivery_id": "presentation-stress-native-stress-000",
            "reduced_motion": False,
        },
    )]
    completion_stress_errors: list[str] = []

    def flood_terminal_presentations() -> None:
        for index in range(1, 100):
            delivery_id = f"presentation-stress-native-stress-{index:03d}"
            try:
                completion_stress_receipts.append(
                    apply_assistant_native_presentation(
                        run.assistant_window,
                        {
                            "animation_state": "SUCCESS",
                            "attention_state": "SUCCESS",
                            "reason_code": "JOB_TERMINAL_SUCCESS",
                            "locator": f"memorive://job/{delivery_id}",
                            "delivery_id": delivery_id,
                            "reduced_motion": False,
                        },
                    )
                )
            except Exception as error:
                completion_stress_errors.append(
                    f"{type(error).__name__}:{error}"
                )

    terminal_flood = threading.Thread(
        target=flood_terminal_presentations,
        name="memorive-presentation-stress-terminal-presentation-stress",
        daemon=True,
    )
    terminal_flood.start()
    main_form = run.window.native
    pet_before_main_drag = inspect_assistant_native_interaction(
        run.assistant_window
    )
    target_pet_left = int(main_form.Left) + min(220, max(40, int(main_form.Width) // 5))
    target_pet_top = int(main_form.Top) + min(180, max(40, int(main_form.Height) // 5))
    completion_stress_drag = invoke_assistant_physical_drag(
        run.assistant_window,
        dx=target_pet_left - int(pet_before_main_drag["form_left"]),
        dy=target_pet_top - int(pet_before_main_drag["form_top"]),
    )
    terminal_flood.join(timeout=15.0)
    if terminal_flood.is_alive():
        raise RuntimeError("ASSISTANT_TERMINAL_STRESS_THREAD_DID_NOT_SETTLE")
    time.sleep(0.3)
    completion_stress_after = inspect_assistant_native_interaction(
        run.assistant_window
    )
    response_value = ctypes.c_size_t()
    main_hwnd = int(main_form.Handle.ToInt64())
    main_window_responding = bool(ctypes.windll.user32.SendMessageTimeoutW(
        main_hwnd,
        0x0000,
        0,
        0,
        0x0002,
        1000,
        ctypes.byref(response_value),
    ))
    main_webview_probe = run.window.evaluate_js(r"""
          (() => ({
            alive: true,
            active_route: window.Memorive?.app?.inspect?.().active_route || null,
            surface_count: document.querySelectorAll('.desktop-route-surface').length,
          }))()
        """)
    completion_stress_main_screenshot = capture_screen_rectangle(
        {
            "left": int(main_form.Left),
            "top": int(main_form.Top),
            "width": int(main_form.Width),
            "height": int(main_form.Height),
        },
        run.evidence_dir / f"presentation-stress_pet_over_main_stress_{run.phase}.png",
    )
    completion_stress_transparency = inspect_assistant_desktop_transparency(
        run.assistant_window,
        run.evidence_dir,
        f"{run.phase}-presentation-stress-stress",
    )
    run.native_completion_drag_stress = {
        "delivery_count": len(completion_stress_receipts),
        "errors": completion_stress_errors,
        "before": completion_stress_before,
        "receipts": completion_stress_receipts,
        "drag": completion_stress_drag,
        "after": completion_stress_after,
        "main_window_responding": main_window_responding,
        "main_webview_probe": main_webview_probe,
        "main_screenshot": completion_stress_main_screenshot,
        "transparency": completion_stress_transparency,
    }
    # Return to the centre before the click test so a lower-right Windows
    # notification cannot become the physical pointer target.
    run.api.assistant_move_window({"x": run.center_form_x, "y": run.center_form_y, "persist": False})
    time.sleep(0.2)


def click_keeps_the_page(run: Run) -> None:
    """A click on the desk assistant leaves the page as it was."""
    pet_state_before = run.window.evaluate_js(r"""
          (() => {
            const root = document.querySelector('[data-desktop-route="inbox"] #desktop-inbox-preview');
            const selected = root.querySelector('[data-item-id][aria-selected="true"]');
            return {
              route: document.body.dataset.desktopActiveRoute,
              detail_aria_hidden: root.querySelector('#desktop-right-panel').getAttribute('aria-hidden'),
              selected_item_id: selected?.dataset.itemId || null,
            };
          })()
        """)
    native_pet_click = invoke_assistant_physical_primary_click(run.assistant_window)
    pet_state_after = run.window.evaluate_js(r"""
          (() => {
            const root = document.querySelector('[data-desktop-route="inbox"] #desktop-inbox-preview');
            const selected = root.querySelector('[data-item-id][aria-selected="true"]');
            return {
              route: document.body.dataset.desktopActiveRoute,
              detail_aria_hidden: root.querySelector('#desktop-right-panel').getAttribute('aria-hidden'),
              selected_item_id: selected?.dataset.itemId || null,
            };
          })()
        """)
    run.pet_focus = {
        "state_before": pet_state_before,
        "state_after": pet_state_after,
        "activation_count_before": native_pet_click["before"]["primary_activation_count"],
        "activation_count_after": native_pet_click["after"]["primary_activation_count"],
        "receipt": native_pet_click["after"]["last_primary_receipt"],
        "native_event": native_pet_click,
    }


def desk_assistant_hides_and_returns(run: Run) -> None:
    """The desk assistant is hidden and shown again from the logo."""
    run.assistant_desktop_transparency = inspect_assistant_desktop_transparency(
        run.assistant_window, run.evidence_dir, run.phase
    )
    run.assistant_restore_after_transparency = evaluate_promise(
        run.window,
        "window.pywebview.api.assistant_shortcut({action_id:'RESTORE_DEFAULT_PLACEMENT'})",
    )
    run.assistant_hide = evaluate_promise(
        run.window,
        "window.pywebview.api.assistant_shortcut({action_id:'HIDE_DESKTOP_ASSISTANT'})",
    )
    time.sleep(0.2)
    run.assistant_hidden_native = inspect_assistant_visibility(run.assistant_window)
    run.assistant_logo_toggle = evaluate_promise(run.window, r"""
          (async () => {
            const app = window.Memorive?.app;
            app.activate('work-log');
            const logo = document.getElementById('desktop-logo');
            if (!logo) throw new Error('ACTIVE_NAVIGATION_LOGO_MISSING');
            const activate = async (eventName, expectedAction, expectedVisible, expectedRoute) => {
              const before = app.inspect();
              const event = eventName === 'contextmenu'
                ? new MouseEvent('contextmenu', { bubbles: true, cancelable: true, button: 2, clientX: 48, clientY: 90 })
                : new MouseEvent('click', { bubbles: true, cancelable: true, button: 0, clientX: 48, clientY: 90 });
              const dispatchResult = logo.dispatchEvent(event);
              const started = Date.now();
              while (true) {
                const current = app.inspect();
                if (current.assistant_show_request_count > before.assistant_show_request_count
                    && current.assistant_show_last_action === expectedAction
                    && current.assistant_show_last_status === 'ACKNOWLEDGED'
                    && (expectedVisible === null || current.assistant_show_last_window_visible === expectedVisible)
                    && (expectedRoute === null || current.active_route === expectedRoute)) {
                  return {
                    event_name: eventName,
                    default_prevented: dispatchResult === false,
                    request_count_before: before.assistant_show_request_count,
                    request_count_after: current.assistant_show_request_count,
                    action_id: current.assistant_show_last_action,
                    shortcut_status: current.assistant_show_last_status,
                    receipt_window_visible: current.assistant_show_last_window_visible,
                    route_after: current.active_route,
                    error: current.assistant_show_last_error,
                  };
                }
                if (Date.now() - started > 5000) {
                  throw new Error(`ASSISTANT_LOGO_ACTION_TIMEOUT:${eventName}:${expectedAction}`);
                }
                await new Promise((resolve) => setTimeout(resolve, 50));
              }
            };
            const routeBefore = app.inspect().active_route;
            const hiddenByContextMenu = await activate(
              'contextmenu', 'HIDE_DESKTOP_ASSISTANT', false, 'work-log'
            );
            const openedByLeftClick = await activate(
              'click', 'SHOW_DESKTOP_ASSISTANT', true, 'work-log'
            );
            const shownAgainByLeftClick = await activate(
              'click', 'SHOW_DESKTOP_ASSISTANT', true, 'work-log'
            );
            return {
              route_before: routeBefore,
              route_after: app.inspect().active_route,
              active_logo_count: document.querySelectorAll('#desktop-shell .desktop-logo').length,
              contextmenu: hiddenByContextMenu,
              opened_by_left_click: openedByLeftClick,
              shown_again_by_left_click: shownAgainByLeftClick,
            };
          })()
        """)
    time.sleep(0.2)
    run.assistant_reopened_native = inspect_assistant_visibility(run.assistant_window)
    run.assistant_reopened_inspect = run.assistant_window.evaluate_js(
        "window.__Desktop_ASSISTANT_RUNTIME__.inspect()"
    )
    run.inspect = run.window.evaluate_js("(() => { const root=document.querySelector('#desktop-worklog-preview'); return {root:Boolean(root),pageRootCount:document.querySelectorAll('.desktop-route-surface > .desktop-page-root').length,productWindow:Boolean(document.getElementById('desktop-window')),navCount:document.querySelectorAll('#desktop-shell .desktop-nav-item').length,workLogCardCount:root?root.querySelectorAll('.desktop-worklog-card').length:0,iframeCount:document.querySelectorAll('iframe').length,previewControlCount:document.querySelectorAll('.viz-controls,.desktop-preview-controls').length,bridge:window.Memorive?.productBridge.inspect(),workLogBridge:window.Memorive?.workLogBridge.inspect(),integrated:window.Memorive?.app.inspect()}; })()")
    assistant_screenshot_path = run.evidence_dir / f"pywebview_assistant_{run.phase}.png"
    # The WebView child is intentionally disabled after native bootstrap.
    # Capture the actual shaped WinForms host instead of waiting on the
    # hidden WebView2 CapturePreviewAsync pipeline.
    run.assistant_screenshot = capture_screen_rectangle(
        {
            "left": run.assistant_reopened_native["left"],
            "top": run.assistant_reopened_native["top"],
            "width": run.assistant_reopened_native["width"],
            "height": run.assistant_reopened_native["height"],
        },
        assistant_screenshot_path,
    )
    run.assistant_window.hide()

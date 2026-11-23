"""What must hold at the end of the self-check: one function for each part of the program, each check by its name."""
from __future__ import annotations

from typing import TYPE_CHECKING

import webview
from app_files import sha256_file
from assistant_native_motion import ASSISTANT_PETS_FINAL_SHA256, AUTO_BLINK_MAX_MS, AUTO_BLINK_MIN_MS

if TYPE_CHECKING:
    from self_check.run import Run

EXPECTED_DESKTOP_ROUTES = (
    "settings", "inbox", "current-task", "messages", "sessions",
    "library", "work-log", "leaderboard", "chat",
)


def all_checks(run: Run) -> dict[str, bool]:
    return {
        **dashboard_and_renderer(run),
        **dropped_files(run),
        **routes(run),
        **desk_assistant(run),
        **pages(run),
        **desk_assistant_over_the_page(run),
        **inbox(run),
        **main_window(run),
        **work_log(run),
        **service(run),
    }


def dashboard_and_renderer(run: Run) -> dict[str, bool]:
    """The model dashboard, the renderer and the pictures."""
    return {
        "model_dashboard_native_ranking_bridge": run.dashboard_native.get("ranking_status") == "PASS" and run.dashboard_native.get("ranked_rows", 0) >= 19,
        "model_dashboard_native_billing_bridge": run.dashboard_native.get("billing_status") == "PASS" and run.dashboard_native.get("account_invoice") is False,
        "model_dashboard_all_routes_read_only": run.dashboard_native.get("installed_tabs") == 14 and run.dashboard_native.get("ranking_calls") == 0 and run.dashboard_native.get("billing_calls") == 0,
        "renderer_edgechromium": webview.renderer == "edgechromium",
        "packaged_visual_qa_pass_or_not_requested": run.packaged_visual_qa["status"] in {
            "PASS", "NOT_RUN_NO_ISOLATED_IMPORT_DIR"
        },
    }


def dropped_files(run: Run) -> dict[str, bool]:
    """Files dropped on the inbox."""
    return {
        "native_drop_handler_attached": (
            run.drop_runtime.get("attached") is True
            and run.drop_runtime.get("attempt_count") == 1
            and run.drop_runtime.get("success_count") == 1
            and run.drop_runtime.get("failure_count") == 0
        ),
        "native_drop_real_file_import_exact": (
            run.native_drop_receipt["status"] == "PASS"
            and run.native_drop_receipt["source_file_count"] == 1
            and run.native_drop_receipt["staged_file_count"] == 1
            and run.native_drop_receipt["imported_item_count"] == 1
            and run.native_drop_receipt["source_kind"] == "drop"
            and run.native_drop_receipt["source_files_moved_or_deleted"] == 0
            and run.native_drop_detail["item_id"] == run.native_drop_item_id
            and run.native_drop_detail["name"] == run.native_drop_source.name
            and run.native_drop_detail["source_kind"] == "drop"
            and run.native_drop_detail["sample"] is False
            and sha256_file(run.native_drop_source) == run.native_drop_source_sha256
        ),
    }


def routes(run: Run) -> dict[str, bool]:
    """The routes and their bridges."""
    return {
        "integrated_route_count_exact": run.inspect["integrated"]["route_count"] == len(EXPECTED_DESKTOP_ROUTES) and run.inspect["integrated"]["surface_count"] == len(EXPECTED_DESKTOP_ROUTES),
        "integrated_one_surface_active": run.inspect["integrated"]["active_surface_count"] == 1,
        "integrated_all_routes_real": len(run.route_sweep) == len(EXPECTED_DESKTOP_ROUTES) and all(
            row["root_present"] is True
            and row["page_view_visible"] is True
            and row["content_shell_present"] is True
            and row["placeholder_visible"] is False
            and row["active_surface_count"] == 1
            and row["selected_nav_count"] == 1
            for row in run.route_sweep
        ),
        "integrated_all_bridges_live": len(run.bridge_inspect) == 7 and all(
            row["present"] is True and row["method_count"] > 0 and row["native_transport"] is True
            for row in run.bridge_inspect
        ),
    }


def desk_assistant(run: Run) -> dict[str, bool]:
    """The desk assistant."""
    return {
        "assistant_window_attached": run.status["assistant_window_attached"] is True,
        "assistant_runtime_ready": run.assistant_inspect["ready"] is True,
        "assistant_real_track_idle": (
            run.assistant_projection["source_track"] == "REAL_LOCAL_SERVICE"
            and run.assistant_projection["presentation"]["reason_code"] == "NO_ACTIVE_REAL_JOB"
        ),
        "assistant_sample_not_consumed": (
            run.assistant_projection["sample_job_consumed"] is False
            and run.assistant_projection["sample_success_used_as_real_success"] is False
            and run.assistant_inspect["sample_job_consumed"] is False
        ),
        "assistant_native_job_and_message_animations": (
            set(run.assistant_native_animation_matrix) == {"WORKING", "ATTENTION", "SUCCESS", "ERROR"}
            and all(
                row["receipt"]["status"] == "PASS"
                and row["receipt"]["timer_enabled"] is True
                and row["receipt"]["single_shot_started"] is True
                and len(row["receipt"]["sequence"]) >= 2
                and row["receipt"]["motion_contract"]["source_sha256"]
                == ASSISTANT_PETS_FINAL_SHA256
                and row["receipt"]["motion_contract"]["single_shot"] is True
                and row["started"]["animation_state"] == animation
                and row["settled"]["animation_locked"] is False
                and row["settled"]["current_frame"] == row["settled"]["base_frame"]
                and row["settled"]["animation_completed_count"]
                == row["before"]["animation_completed_count"] + 1
                for animation, row in run.assistant_native_animation_matrix.items()
            )
            # Recording a native receipt immediately refreshes the real
            # service projection.  This isolated run has no active job,
            # so the service is allowed to restore IDLE after the injected
            # WORKING motion completes.  Verify the motion's own target
            # base frame and the visible start instead of requiring the
            # synthetic probe to override the real idle authority.
            and run.assistant_native_animation_matrix["WORKING"]["receipt"]["base_frame"] == "working"
            and run.assistant_native_animation_matrix["WORKING"]["settled"]["base_frame"]
            in {"working", "idle"}
            and all(
                run.assistant_native_animation_matrix[name]["settled"]["base_frame"] == "idle"
                for name in ("ATTENTION", "SUCCESS", "ERROR")
            )
            and run.assistant_native_after_matrix["presentation_apply_count"] >= 5
        ),
        "assistant_native_auto_blink_visible_and_scheduled": (
            AUTO_BLINK_MIN_MS
            <= int(run.assistant_native_blink["scheduled"]["auto_blink_due_ms"] or 0)
            <= AUTO_BLINK_MAX_MS
            and run.assistant_native_blink["trigger"]["status"] == "PASS"
            and run.assistant_native_blink["trigger"]["animation_state"] == "BLINK"
            and run.assistant_native_blink["trigger"]["animation_locked"] is True
            and run.assistant_native_blink["trigger"]["auto_blink_count_after"]
            == run.assistant_native_blink["trigger"]["auto_blink_count_before"] + 1
            and run.assistant_native_blink["closed"]["current_frame"] == "blink-closed"
            and run.assistant_native_blink["closed"]["current_frame_sha256"]
            == run.assistant_native_blink["closed"]["frame_sha256s"]["blink-closed"]
            and len({
                run.assistant_native_blink["closed"]["frame_sha256s"]["idle"],
                run.assistant_native_blink["closed"]["frame_sha256s"]["blink-open"],
                run.assistant_native_blink["closed"]["frame_sha256s"]["blink-closed"],
            }) == 3
            and run.assistant_native_blink["settled"]["animation_locked"] is False
            and run.assistant_native_blink["settled"]["current_frame"] == "idle"
            and run.assistant_native_blink["settled"]["current_frame_sha256"]
            == run.assistant_native_blink["settled"]["frame_sha256s"]["idle"]
            and run.assistant_native_blink["working_projection_during_blink"]["blink_queue_suppressed"] is True
            and run.assistant_native_blink["working_projection_during_blink"]["queued"] is False
            and run.assistant_native_blink["working_projection_during_blink"]["queue_depth"] == 0
            and run.assistant_native_blink["after_working_projection"]["animation_state"] == "BLINK"
            and run.assistant_native_blink["after_working_projection"]["animation_locked"] is True
            and run.assistant_native_blink["post_settle"]["animation_locked"] is False
            and run.assistant_native_blink["post_settle"]["current_frame"] == "idle"
            and run.assistant_native_blink["post_settle"]["current_frame_sha256"]
            == run.assistant_native_blink["post_settle"]["frame_sha256s"]["idle"]
            and AUTO_BLINK_MIN_MS
            <= int(run.assistant_native_blink["settled"]["auto_blink_due_ms"] or 0)
            <= AUTO_BLINK_MAX_MS
            and run.assistant_native_blink["closed_screenshot"]["bytes"] > 2000
        ),
        "assistant_native_blink_deadline_survives_refresh": (
            run.assistant_blink_refresh_preservation["before"]["auto_blink_timer_enabled"] is True
            and run.assistant_blink_refresh_preservation["after"]["auto_blink_timer_enabled"] is True
            and run.assistant_blink_refresh_preservation["before"]["auto_blink_due_ms"]
            == run.assistant_blink_refresh_preservation["after"]["auto_blink_due_ms"]
            and all(
                row["status"] == "PASS" and row["deduplicated"] is True
                for row in run.assistant_blink_refresh_preservation["receipts"]
            )
            and run.assistant_blink_refresh_preservation["after"]["auto_blink_preserved_count"]
            >= run.assistant_blink_refresh_preservation["before"]["auto_blink_preserved_count"] + 2
        ),
        "assistant_safe_shortcut_restore": (
            run.assistant_restore["status"] == "ACKNOWLEDGED"
            and run.assistant_restore["system_autostart_writes"] == 0
            and run.assistant_restore["shell_command_calls"] == 0
        ),
        "assistant_pet_only_transparent_surface": (
            run.assistant_placement["width"] == 90
            and run.assistant_placement["height"] == 90
            and run.assistant_inspect["visible_debug_chrome_count"] == 0
            and run.assistant_inspect["pet_only_default"] is True
            and run.assistant_inspect["transparent_surface_exact"] is True
            and 0.95 <= run.assistant_inspect["pet_sprite_opacity"] <= 0.97
            and run.assistant_native["transparent_requested"] is True
            and run.assistant_native["form_border_style"] == "None"
            and run.assistant_native["show_in_taskbar"] is False
            and run.assistant_native["topmost"] is True
            and run.assistant_native["allow_transparency"] is True
            and run.assistant_native["opacity"] == 1.0
            and run.assistant_native["visible"] is True
            and run.assistant_native["back_color_argb"] == -986896
            and run.assistant_native["transparency_key_is_empty"] is True
            and run.assistant_native["per_pixel_alpha"] is True
            and run.assistant_native["webview_background_alpha"] == 0
            and run.assistant_native["webview_child_visible"] is False
            and run.assistant_native["webview_child_enabled"] is False
            and run.assistant_native["layered_window"] is True
            and run.assistant_native["no_activate_window"] is False
            and run.assistant_native["native_pet_overlay_ready"] is True
            and run.assistant_native["pet_hit_window_is_native_overlay"] is True
            and run.assistant_native["pet_hit_test_targets_assistant"] is True
            and run.assistant_native["host_matches_pet_surface"] is True
            and run.assistant_native["window_region_complex"] is True
            and run.assistant_native["transparent_corner_not_assistant"] is True
            and run.assistant_test_move["status"] == "PASS"
            and run.assistant_desktop_transparency["native_background_transparent"] is True
            and run.assistant_desktop_transparency["status"] == "PASS"
            and run.assistant_screenshot["bytes"] > 2000
        ),
        "assistant_native_host_has_no_selectable_invisible_frame": (
            run.assistant_placement["width"] == 90
            and run.assistant_placement["height"] == 90
            and run.assistant_native["host_matches_pet_surface"] is True
            and run.assistant_native["window_region_complex"] is True
            and run.assistant_native["transparent_corner_not_assistant"] is True
            and run.assistant_native["window_region_bounds"]["right"]
                <= run.assistant_native["form_client_size"]["width"]
            and run.assistant_native["window_region_bounds"]["bottom"]
                <= run.assistant_native["form_client_size"]["height"]
        ),
        "assistant_context_menu_complete_and_dismissible": (
            run.assistant_context_menu["native"]["opened"] is True
            and run.assistant_context_menu["native"]["auto_close"] is True
            and run.assistant_context_menu["native"]["context_menu_attached"] is True
            and run.assistant_context_menu["native"]["fully_within_working_area"] is True
            and run.assistant_context_menu["native"]["content_fully_visible"] is True
            and 3 <= run.assistant_context_menu["native"]["visible_action_count"] <= 6
            and run.assistant_context_menu["native"]["visible_actions"][0] == "OPEN_Desktop_MAIN"
            and run.assistant_context_menu["native"]["visible_actions"][-2:] == [
                "OPEN_DESKTOP_ASSISTANT_SETTINGS",
                "HIDE_DESKTOP_ASSISTANT",
            ]
            and run.assistant_context_menu["native"]["visible_labels"][0] == "打开 Memorive"
            and run.assistant_context_menu["native"]["visible_labels"][-2:] == [
                "桌面助手设置", "暂时隐藏",
            ]
            and run.assistant_context_menu["native"]["outside_dismiss"]["closed"] is True
            and run.assistant_context_menu["native"]["escape_dismiss"]["closed"] is True
            and "AppClicked" in run.assistant_context_menu["native"]["outside_dismiss"]["menu_close_reasons"]
            and "Keyboard" in run.assistant_context_menu["native"]["escape_dismiss"]["menu_close_reasons"]
            and run.assistant_context_menu["html_fallback"]["disabled"] is True
            and run.assistant_context_menu["html_fallback"]["reason"]
                == "HIDDEN_BOOTSTRAP_WEBVIEW_NO_VISUAL_AUTHORITY"
            and run.assistant_menu_screenshot["bytes"] > 2000
        ),
        "assistant_navigation_logo_left_show_right_hide_contract": (
            run.assistant_restore_after_transparency["status"] == "ACKNOWLEDGED"
            and run.assistant_hide["assistant_window_visibility"]["visible"] is False
            and run.assistant_hide["presentation"]["presentation"]["display_state"] == "HIDDEN"
            and run.assistant_hidden_native["visible"] is False
            and run.assistant_logo_toggle["route_before"] == "work-log"
            and run.assistant_logo_toggle["route_after"] == "work-log"
            and run.assistant_logo_toggle["active_logo_count"] == 1
            and run.assistant_logo_toggle["contextmenu"]["default_prevented"] is True
            and run.assistant_logo_toggle["contextmenu"]["request_count_after"]
                == run.assistant_logo_toggle["contextmenu"]["request_count_before"] + 1
            and run.assistant_logo_toggle["contextmenu"]["action_id"] == "HIDE_DESKTOP_ASSISTANT"
            and run.assistant_logo_toggle["contextmenu"]["shortcut_status"] == "ACKNOWLEDGED"
            and run.assistant_logo_toggle["contextmenu"]["receipt_window_visible"] is False
            and run.assistant_logo_toggle["contextmenu"]["error"] is None
            and run.assistant_logo_toggle["contextmenu"]["route_after"] == "work-log"
            and run.assistant_logo_toggle["opened_by_left_click"]["receipt_window_visible"] is True
            and run.assistant_logo_toggle["shown_again_by_left_click"]["receipt_window_visible"] is True
            and all(
                row["request_count_after"] == row["request_count_before"] + 1
                and row["action_id"] == "SHOW_DESKTOP_ASSISTANT"
                and row["shortcut_status"] == "ACKNOWLEDGED"
                and row["error"] is None
                for row in (
                    run.assistant_logo_toggle["opened_by_left_click"],
                    run.assistant_logo_toggle["shown_again_by_left_click"],
                )
            )
            and run.assistant_reopened_native["visible"] is True
            and run.assistant_reopened_inspect["visible"] is True
        ),
    }


def pages(run: Run) -> dict[str, bool]:
    """What the page script found on the pages."""
    return {
        "ui_default_home_exact": (
            run.ui_regression["home"]["title"] == "Memorive"
            and run.ui_regression["home"]["prompt"] == "想构建什么呢？"
            and run.ui_regression["home"]["selected_nav_count"] == 0
            and run.ui_regression["home"]["back_hidden"] is True
        ),
        "ui_all_routes_real": len(run.ui_regression["routeRows"]) == 7 and all(
            row["active_surface_count"] == 1
            and row["selected_nav_count"] == 1
            and row["content_shell_present"] is True
            and row["placeholder_visible"] is False
            for row in run.ui_regression["routeRows"]
        ),
        "ui_settings_widths_and_mapping_exact": (
            run.ui_regression["settings"]["category_count"] == 13
            and run.ui_regression["settings"]["primary_initially_hidden"] is True
            and run.ui_regression["settings"]["tertiary_size_css"] == "480px"
            and 259 <= run.ui_regression["settings"]["api_two_pane"]["category_width"] <= 261
            and 259 <= run.ui_regression["settings"]["workflow_two_pane"]["category_width"] <= 261
            and 63 <= run.ui_regression["settings"]["node_layout"]["category_width"] <= 65
            and 51 <= run.ui_regression["settings"]["node_layout"]["category_inner_width"] <= 53
            and abs(
                run.ui_regression["settings"]["node_layout"]["category_left_gutter"]
                - run.ui_regression["settings"]["node_layout"]["category_right_gutter"]
            ) <= 1
            and 5 <= run.ui_regression["settings"]["node_layout"]["category_left_gutter"] <= 7
            and all(
                abs(run.ui_regression["settings"]["node_layout"]["geometry_matches_initial"][field] - 6) <= 0.5
                for field in ("container_padding_left", "container_padding_right")
            )
            and abs(run.ui_regression["settings"]["node_layout"]["geometry_matches_initial"]["initial"]["row_height"] - 60) <= 0.5
            and len(run.ui_regression["settings"]["node_layout"]["category_rows"]) == 13
            and all(
                abs(row["height"] - 60) <= 0.5
                and row["icon_center_x_delta"] <= 0.5
                and row["icon_center_y_delta"] <= 0.5
                for row in run.ui_regression["settings"]["node_layout"]["category_rows"]
            )
            and abs(
                run.ui_regression["settings"]["node_layout"]["geometry_matches_initial"]["icon_width"]
                - run.ui_regression["settings"]["node_layout"]["geometry_matches_initial"]["initial"]["icon_width"]
            ) <= 0.5
            and abs(
                run.ui_regression["settings"]["node_layout"]["geometry_matches_initial"]["icon_height"]
                - run.ui_regression["settings"]["node_layout"]["geometry_matches_initial"]["initial"]["icon_height"]
            ) <= 0.5
            and run.ui_regression["settings"]["node_layout"]["primary_width"] >= 540
            and 479 <= run.ui_regression["settings"]["node_layout"]["tertiary_width"] <= 481
            and run.ui_regression["settings"]["node_layout"]["primary_resizer_hidden"] is True
            and run.ui_regression["settings"]["node_layout"]["flow_center_delta"] <= 1.5
            and run.ui_regression["settings"]["node_layout"]["node_open"] is True
            and abs(
                run.ui_regression["settings"]["after_node_category_layout"]["category_width"]
                - run.ui_regression["settings"]["api_two_pane"]["category_width"]
            ) <= 1
            and run.ui_regression["settings"]["after_node_category_layout"]["node_open"] is False
            and run.ui_regression["settings"]["after_node_category_layout"]["tertiary_hidden"] is True
            and run.ui_regression["settings"]["after_node_category_layout"]["primary_resizer_visible"] is True
            and 1 <= run.ui_regression["settings"]["flow_stage_width"] <= 660.5
            and 1 <= run.ui_regression["settings"]["flow_list_width"] <= 560.5
            and run.ui_regression["settings"]["preference_count"] == 29
        ),
        "ui_settings_node_model_layout_and_selection_exact": (
            run.ui_regression["settings"]["node_layout"]["model_layout"]["description_hidden"] is True
            and run.ui_regression["settings"]["node_layout"]["model_layout"]["description_empty"] is True
            and run.ui_regression["settings"]["node_layout"]["model_layout"]["heading_before_choice"] is True
            and run.ui_regression["settings"]["node_layout"]["model_layout"]["name_inside_choice"] is True
            and run.ui_regression["settings"]["node_layout"]["model_layout"]["full_name"]
            == "GPT5.6Luna-standard-with-complete-model-name"
            and run.ui_regression["settings"]["node_layout"]["model_layout"]["full_name_visible"] is True
            and run.ui_regression["settings"]["node_layout"]["model_layout"]["model_white_space"] == "normal"
            and run.ui_regression["settings"]["node_layout"]["model_layout"]["model_overflow_wrap"] == "anywhere"
            and run.ui_regression["settings"]["node_layout"]["model_layout"]["adjust_width"] >= 57
            and run.ui_regression["settings"]["node_layout"]["model_layout"]["adjust_text"] == "调整"
            and run.ui_regression["settings"]["node_layout"]["model_layout"]["adjust_white_space"] == "nowrap"
            and run.ui_regression["settings"]["node_layout"]["selected_treatment"]["background_matches_nav"] is True
            and run.ui_regression["settings"]["node_layout"]["selected_treatment"]["text_matches_nav"] is True
            and run.ui_regression["settings"]["node_layout"]["selected_treatment"]["category_font_weight"] == "500"
            and run.ui_regression["settings"]["node_layout"]["selected_treatment"]["nav_font_weight"] == "500"
        ),
        "ui_settings_custom_provider_and_save_exact": (
            run.ui_regression["settings"]["provider_control_tag"] == "INPUT"
            and run.ui_regression["settings"]["provider_control_type"] == "text"
            and run.ui_regression["settings"]["custom_provider"] == run.native_provider
            and run.ui_regression["settings"]["second_provider"] == run.native_provider_2
            and run.ui_regression["settings"]["custom_provider_persisted"] is True
            and run.ui_regression["settings"]["second_provider_persisted"] is True
            and run.ui_regression["settings"]["custom_credential_ref"].startswith("REF:windows:Memorive/custom-v1-")
            and run.ui_regression["settings"]["second_credential_ref"].startswith("REF:windows:Memorive/custom-v1-")
            and run.ui_regression["settings"]["credential_cleaned"] is True
            and run.ui_regression["settings"]["model_service_cleaned"] is True
            and run.ui_regression["settings"]["empty_layout"]["visible"] is True
            and run.ui_regression["settings"]["empty_layout"]["heading_width"] > 90
            and run.ui_regression["settings"]["empty_layout"]["copy_width"] > 180
            and run.ui_regression["settings"]["empty_layout"]["non_overlapping"] is True
            and run.ui_regression["settings"]["empty_visible_after_cleanup"] is True
            and run.ui_regression["settings"]["save_action"] == "SAVE"
            and run.ui_regression["settings"]["saved_font_scale"] == 110
            and run.ui_regression["settings"]["saved_full_tooltips"] is False
        ),
        "ui_settings_orphan_credential_reference_reused_exact": (
            run.ui_regression["settings"]["orphan_reference"]["reused"] is True
            and run.ui_regression["settings"]["orphan_reference"]["created_ref"]
            == run.ui_regression["settings"]["orphan_reference"]["reused_ref"]
            and run.ui_regression["settings"]["orphan_reference"]["service_count_before"] == 0
            and run.ui_regression["settings"]["orphan_reference"]["provider_reference_count_before"] == 1
            and run.ui_regression["settings"]["orphan_reference"]["provider_reference_count_after"] == 1
            and run.ui_regression["settings"]["orphan_reference"]["provider_service_count_after"] == 1
        ),
        "ui_settings_long_error_toast_wraps_exact": (
            run.ui_regression["settings"]["long_toast"]["within_window"] is True
            and run.ui_regression["settings"]["long_toast"]["text_fits_width"] is True
            and run.ui_regression["settings"]["long_toast"]["wraps_to_multiple_lines"] is True
            and run.ui_regression["settings"]["long_toast"]["overflow_wrap"] == "anywhere"
        ),
        "ui_settings_duplicate_provider_rejected_exact": (
            run.ui_regression["settings"]["duplicate_provider"]["result_is_null"] is True
            and run.ui_regression["settings"]["duplicate_provider"]["revision_unchanged"] is True
            and run.ui_regression["settings"]["duplicate_provider"]["service_count_unchanged"] is True
            and run.ui_regression["settings"]["duplicate_provider"]["invalid_class"] is True
            and run.ui_regression["settings"]["duplicate_provider"]["aria_invalid"] == "true"
            and run.ui_regression["settings"]["duplicate_provider"]["status_copy"] == "保存失败-该模型配置已存在"
            and run.ui_regression["settings"]["duplicate_provider"]["red_background"] == "rgb(251, 239, 236)"
        ),
        "ui_settings_mode_scope_and_advanced_profile_exact": (
            run.ui_regression["settings"]["mode_scope"] == {
                "hidden_in_directory": True,
                "visible_in_api": True,
                "hidden_in_viewer": True,
                "visible_in_workflow": True,
                "workflow_visible_modes": ["normal", "developer"],
            }
            and run.ui_regression["settings"]["normal_model_form"]["model_name_visible"] is True
            and run.ui_regression["settings"]["normal_model_form"]["plan_values"]
            == ["ECONOMY", "STANDARD", "HIGH_QUALITY", "MAXIMUM"]
            and run.ui_regression["settings"]["normal_model_form"]["plan_labels"]
            == ["经济", "标准", "高质量", "最高"]
            and run.ui_regression["settings"]["normal_model_form"]["selected_plan"] == "STANDARD"
            and run.ui_regression["settings"]["normal_model_form"]["thinking_is_switch"] is True
            and run.ui_regression["settings"]["normal_model_form"]["tier_input_hidden"] is True
            and run.ui_regression["settings"]["normal_model_form"]["thinking_hidden"] is True
            and run.ui_regression["settings"]["normal_model_form"]["text_thinking_absent"] is True
            and [
                row["requested"]
                for row in run.ui_regression["settings"]["normal_model_form"]["tier_interaction"]
            ] == ["ECONOMY", "STANDARD", "HIGH_QUALITY", "MAXIMUM"]
            and all(
                row["selected"] == row["requested"]
                and row["selected_aria_checked"] == "true"
                and row["visual_difference"] is True
                and row["page_save_enabled"] is True
                and row["selected_box_shadow"] != "none"
                for row in run.ui_regression["settings"]["normal_model_form"]["tier_interaction"]
            )
            and run.ui_regression["settings"]["advanced_model_form"]["tier_visible"] is True
            and run.ui_regression["settings"]["advanced_model_form"]["plan_hidden"] is True
            and run.ui_regression["settings"]["advanced_model_form"]["thinking_is_same_switch"] is True
            and run.ui_regression["settings"]["advanced_model_form"]["tier_label_width"] > 180
            and run.ui_regression["settings"]["advanced_model_form"]["tier_label_height"] < 100
            and run.ui_regression["settings"]["advanced_model_form"]["tier_label_white_space"] == "nowrap"
            and run.ui_regression["settings"]["advanced_model_form"]["tier_label_writing_mode"] == "horizontal-tb"
            and run.ui_regression["settings"]["persisted_model_profile"]["model_name"] == "sonnet5"
            and run.ui_regression["settings"]["persisted_model_profile"]["tier"] == "high-quality"
            and run.ui_regression["settings"]["persisted_model_profile"]["plan"] == "HIGH_QUALITY"
            and run.ui_regression["settings"]["persisted_model_profile"]["thinking_mode"] == "thinking"
            and run.ui_regression["settings"]["persisted_second_model_profile"]["model_name"] == "GPT5.6Luna"
            and run.ui_regression["settings"]["persisted_second_model_profile"]["tier"] == "standard"
            and run.ui_regression["settings"]["persisted_second_model_profile"]["plan"] == "STANDARD"
            and run.ui_regression["settings"]["persisted_second_model_profile"]["thinking_mode"] == ""
            and run.ui_regression["settings"]["draft_after_save"] == {
                "provider": "",
                "api_key": "",
                "model_name": "",
                "tier": "",
                "thinking_enabled": False,
                "closed": True,
            }
            and run.ui_regression["settings"]["local_reference"]["card_present"] is True
            and run.ui_regression["settings"]["local_reference"]["model_card_heading"] == "sonnet5"
            and run.ui_regression["settings"]["local_reference"]["heading"] == "本地引用存在"
            and run.ui_regression["settings"]["local_reference"]["button_text"] == "再次检查"
            and run.ui_regression["settings"]["local_reference"]["neutral_class"] is True
            and run.ui_regression["settings"]["local_reference"]["yellow_class"] is False
            and run.ui_regression["settings"]["local_reference"]["background_color"] == "rgb(255, 255, 255)"
        ),
        "ui_settings_developer_code_editors_write_only_coloured_diff_and_persistent": (
            run.ui_regression["settings"]["developer_modes"]["api"]["workbench_visible_before_save"] is True
            and run.ui_regression["settings"]["developer_modes"]["api"]["normal_list_hidden_before_save"] is True
            and run.ui_regression["settings"]["developer_modes"]["api"]["workbench_visible"] is True
            and run.ui_regression["settings"]["developer_modes"]["api"]["normal_list_hidden"] is True
            and run.ui_regression["settings"]["developer_modes"]["api"]["schema_version"] == "DesktopDeveloperApi-v2"
            and run.ui_regression["settings"]["developer_modes"]["api"]["secret_field_block"]
            == "DEVELOPER_SECRET_FIELD_FORBIDDEN"
            and run.ui_regression["settings"]["developer_modes"]["api"]["unknown_field_block"]
            == "DEVELOPER_UNKNOWN_FIELD"
            and run.ui_regression["settings"]["developer_modes"]["api"]["credential_values_absent"] is True
            and run.ui_regression["settings"]["developer_modes"]["api"]["api_key_fields_present"] is True
            and run.ui_regression["settings"]["developer_modes"]["api"]["api_key_fields_empty_after_save"] is True
            and run.ui_regression["settings"]["developer_modes"]["api"]["credential_refs_only"] is True
            and run.ui_regression["settings"]["developer_modes"]["api"]["line_number_count"]
            == run.ui_regression["settings"]["developer_modes"]["api"]["editor_line_count"]
            and run.ui_regression["settings"]["developer_modes"]["api"]["save_action"] == "SAVE"
            and run.ui_regression["settings"]["developer_modes"]["api"]["revision_increased"] is True
            and run.ui_regression["settings"]["developer_modes"]["api"]["persisted_service_count"] == 3
            and run.ui_regression["settings"]["developer_modes"]["api"]["developer_created_service_present"] is True
            and run.ui_regression["settings"]["developer_modes"]["api"]["developer_created_credential_ref"].startswith("REF:windows:Memorive/custom-v1-")
            and run.ui_regression["settings"]["developer_modes"]["api"]["developer_created_service_removed_after_probe"] is True
            and run.ui_regression["settings"]["developer_modes"]["api"]["status_copy"] == "配置与只写凭据已持久化；API Key 已从编辑器清空。"
            and run.ui_regression["settings"]["developer_modes"]["api"]["credential_write_count"] >= 2
            and run.ui_regression["settings"]["developer_modes"]["api"]["api_key_scrub_count"] >= 2
            and run.ui_regression["settings"]["developer_modes"]["api"]["visual_before_save"]["syntax_token_count"] >= 20
            and run.ui_regression["settings"]["developer_modes"]["api"]["visual_before_save"]["syntax_colour_count"] >= 3
            and run.ui_regression["settings"]["developer_modes"]["api"]["visual_before_save"]["diff_added_count"] >= 1
            and run.ui_regression["settings"]["developer_modes"]["api"]["visual_before_save"]["diff_removed_count"] >= 1
            and run.ui_regression["settings"]["developer_modes"]["api"]["visual_before_save"]["backgrounds_differ"] is True
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["workbench_visible_before_save"] is True
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["flow_hidden_before_save"] is True
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["tertiary_open_before_switch"] is True
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["tertiary_closed_before_developer"] is True
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["workbench_visible"] is True
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["flow_hidden"] is True
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["schema_version"] == "DesktopDeveloperWorkflow-v1"
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["unknown_field_block"]
            == "DEVELOPER_UNKNOWN_FIELD"
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["node_set_preserved"] is True
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["line_number_count"]
            == run.ui_regression["settings"]["developer_modes"]["workflow"]["editor_line_count"]
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["save_action"] == "SAVE"
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["revision_increased"] is True
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["status_copy"] == "本地校验与持久化均已完成。"
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["visual_before_save"]["syntax_token_count"] >= 20
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["visual_before_save"]["syntax_colour_count"] >= 4
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["visual_before_save"]["diff_added_count"] >= 1
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["visual_before_save"]["diff_removed_count"] >= 1
            and run.ui_regression["settings"]["developer_modes"]["workflow"]["visual_before_save"]["backgrounds_differ"] is True
        ),
        "ui_settings_network_location_uses_real_flag_graphic": (
            run.ui_regression["settings"]["network_flag"]["country_code"] == "JP"
            and run.ui_regression["settings"]["network_flag"]["colo"] == "NRT"
            and run.ui_regression["settings"]["network_flag"]["flag_present"] is True
            and run.ui_regression["settings"]["network_flag"]["svg_present"] is True
            and run.ui_regression["settings"]["network_flag"]["role"] == "img"
            and run.ui_regression["settings"]["network_flag"]["graphic_child_count"] >= 2
            and "JP" in run.ui_regression["settings"]["network_flag"]["country_text"]
            and "NRT" in run.ui_regression["settings"]["network_flag"]["country_text"]
        ),
        "ui_settings_configured_api_mapping_and_cleanup_exact": (
            run.ui_regression["settings"]["mapping"]["option_count"] == 2
            and run.ui_regression["settings"]["mapping"]["enabled_count"] == 2
            and run.ui_regression["settings"]["mapping"]["configured_profile_present"] is True
            and run.ui_regression["settings"]["mapping"]["configured_option_label"] == "sonnet5-high-quality-thinking"
            and run.ui_regression["settings"]["mapping"]["sample_option_count"] == 0
            and run.ui_regression["settings"]["mapping"]["every_option_is_configured"] is True
            and run.ui_regression["settings"]["mapping"]["mapped_profile_refs"] == {
                "card_distill": run.ui_regression["settings"]["persisted_model_profile"]["config_id"],
                "transport_review": run.ui_regression["settings"]["persisted_second_model_profile"]["config_id"],
                "analysis": run.ui_regression["settings"]["persisted_model_profile"]["config_id"],
                "judgment_review": run.ui_regression["settings"]["persisted_second_model_profile"]["config_id"],
            }
            and all(
                next(
                    option for option in run.ui_regression["settings"]["mapping"]["nodes"][reviewer]["options"]
                    if option["profile_ref"] == run.ui_regression["settings"]["persisted_model_profile"]["config_id"]
                )["disabled"] is True
                and next(
                    option for option in run.ui_regression["settings"]["mapping"]["nodes"][reviewer]["options"]
                    if option["profile_ref"] == run.ui_regression["settings"]["persisted_second_model_profile"]["config_id"]
                )["disabled"] is False
                for reviewer in ("card_review", "judgment_review")
            )
            and run.ui_regression["settings"]["mapping"]["cleanup_profile_ref"] == "ANALYSIS_PROFILE"
            and run.ui_regression["settings"]["mapping"]["cleanup_profile_refs"] == {
                "card_distill": "DISTILLATION_PROFILE",
                "transport_review": "AUTO_HETEROGENEOUS",
                "analysis": "ANALYSIS_PROFILE",
                "judgment_review": "AUTO_HETEROGENEOUS",
            }
        ),
        "ui_current_task_uses_saved_model_catalog_for_unstarted_nodes": (
            run.ui_regression["settings"]["current_task_models"]["tasks"]["configured_model_count"] == 2
            and run.ui_regression["settings"]["current_task_models"]["card"]["selected_profile_ref"]
            == run.ui_regression["settings"]["persisted_second_model_profile"]["config_id"]
            and run.ui_regression["settings"]["current_task_models"]["card"]["selected_model"] == "GPT5.6Luna-standard"
            and len(run.ui_regression["settings"]["current_task_models"]["card"]["options"]) == 2
            and all(
                option["disabled"] is False
                for option in run.ui_regression["settings"]["current_task_models"]["card"]["options"]
            )
            and run.ui_regression["settings"]["current_task_models"]["analysis"]["selected_profile_ref"]
            == run.ui_regression["settings"]["persisted_model_profile"]["config_id"]
            and run.ui_regression["settings"]["current_task_models"]["analysis"]["selected_model"] == "sonnet5-high-quality-thinking"
            and len(run.ui_regression["settings"]["current_task_models"]["analysis"]["options"]) == 2
            and all(
                option["disabled"] is False
                for option in run.ui_regression["settings"]["current_task_models"]["analysis"]["options"]
            )
        ),
        "ui_settings_directories_and_obsidian_live": (
            run.ui_regression["settings"]["external_library"]["provider_kind"] == "OBSIDIAN"
            and run.ui_regression["settings"]["external_library"]["enabled"] is True
            and run.ui_regression["settings"]["external_library"]["display_name"] == "研究资料库"
            and run.ui_regression["settings"]["external_library"]["root"] == str(run.native_obsidian_root)
            and run.ui_regression["settings"]["external_library"]["workspace_root"] == str(run.native_workspace_root)
            and run.ui_regression["settings"]["external_library"]["artifact_root"] == str(run.native_artifact_root)
            and run.ui_regression["settings"]["external_library"]["external_refresh"] is True
            and run.ui_regression["settings"]["external_library"]["status_copy"] == "本地可用"
            and run.ui_regression["settings"]["external_library"]["display_name_help_absent"] is True
            and run.ui_regression["settings"]["external_library"]["display_name_placeholder"] == "研究资料库"
            and ".obsidian" in run.ui_regression["settings"]["external_library"]["root_help"]
            and run.ui_regression["settings"]["external_library"]["alignment"]["input_top_delta"] <= 1
            and run.ui_regression["settings"]["external_library"]["alignment"]["input_height_delta"] <= 1
            and run.ui_regression["settings"]["external_library"]["alignment"]["root_help_below_input"] is True
            and run.directory_runtime_evidence["workspace_effective"] == str(run.native_workspace_root.resolve())
            and run.directory_runtime_evidence["artifact_effective"] == str(run.native_artifact_root.resolve())
            and run.directory_runtime_evidence["external_library_effective"] == str(run.native_obsidian_root.resolve())
            and run.directory_runtime_evidence["external_library_test"]["status"] == "PASS"
            and run.directory_runtime_evidence["external_library_test"]["marker"] == ".obsidian"
            and run.directory_runtime_evidence["external_library_test"]["external_network_calls"] == 0
            and run.directory_runtime_evidence["external_library_test"]["external_process_launches"] == 0
        ),
        "ui_windows_notification_settings_and_native_presenter_live": (
            run.ui_regression["settings"]["notification"]["error_toggle_cycle"]
            == {"before": "true", "off": "false", "on_again": "true"}
            and all(
                run.ui_regression["settings"]["notification"]["persisted"][key] is True
                for key in (
                    "notifications_enabled",
                    "task_complete_notification",
                    "task_error_notification",
                    "approval_notification",
                    "weekly_report_notification",
                    "notification_sound",
                    "notification_open_task",
                )
            )
            and run.ui_regression["settings"]["notification"]["persisted"]["do_not_disturb_start"] == "00:00"
            and run.ui_regression["settings"]["notification"]["persisted"]["do_not_disturb_end"] == "00:00"
            and run.ui_regression["settings"]["notification"]["receipt"]["status"] == "DELIVERED"
            and run.ui_regression["settings"]["notification"]["receipt"]["windows_presenter_called"] is True
            and run.ui_regression["settings"]["notification"]["receipt"]["private_body_included"] is False
            and run.ui_regression["settings"]["notification"]["receipt"]["presenter_result"]["status"] == "PASS"
            and run.ui_regression["settings"]["notification"]["receipt"]["presenter_result"]["native_notify_icon_api_called"] is True
            and run.ui_regression["settings"]["notification"]["receipt"]["presenter_result"]["sound_played"] is True
            and run.ui_regression["settings"]["notification"]["receipt"]["presenter_result"]["sound_count"] >= 1
        ),
        "ui_three_languages_font_and_tooltips_live": (
            run.ui_regression["appearance"]["english"]["view_name"] == "Inbox"
            and run.ui_regression["appearance"]["english"]["settings_nav"] is True
            and run.ui_regression["appearance"]["english"]["file_title_unchanged"] is True
            and run.ui_regression["appearance"]["english"]["native_title_removed"] is True
            and run.ui_regression["appearance"]["english"]["no_tooltip_marker"] is True
            and run.ui_regression["appearance"]["english"]["tooltips_dataset"] == "false"
            and run.ui_regression["appearance"]["english"]["language_labels"] == {
                "native": ["简体中文", "English", "日本語"],
                "enhanced": ["简体中文", "English", "日本語"],
            }
            and run.ui_regression["appearance"]["english"]["basic_tooltip_visible"] is True
            and run.ui_regression["appearance"]["japanese"]["view_name"] == "受信箱"
            and run.ui_regression["appearance"]["japanese"]["settings_nav"] is True
            and run.ui_regression["appearance"]["japanese"]["file_title_unchanged"] is True
            and run.ui_regression["appearance"]["japanese"]["native_title_removed"] is True
            and run.ui_regression["appearance"]["japanese"]["no_tooltip_marker"] is True
            and run.ui_regression["appearance"]["japanese"]["tooltips_dataset"] == "true"
            and run.ui_regression["appearance"]["japanese"]["language_labels"] == {
                "native": ["简体中文", "English", "日本語"],
                "enhanced": ["简体中文", "English", "日本語"],
            }
            and run.ui_regression["appearance"]["japanese"]["enabled_tooltip_visible"] is True
            and run.ui_regression["appearance"]["tooltip_repeat_cycle"] == {
                "first_disabled_hidden": False,
                "first_basic_visible": True,
                "first_enabled_visible": True,
                "second_disabled_hidden": False,
                "second_basic_visible": True,
                "second_enabled_visible": True,
            }
            and run.ui_regression["appearance"]["font_scale_changes_geometry"] is True
            and run.ui_regression["appearance"]["restored_document_setting_absent"] is True
        ),
        "ui_workspace_responsive_headers_and_shared_typography": (
            len(run.ui_regression["appearance"]["headers"]["chinese"]) == 7
            and len(run.ui_regression["appearance"]["headers"]["english"]) == 7
            and run.ui_regression["appearance"]["headers"]["responsive_headers_fit"] is True
            and all(
                abs(row["title_font_size"] - 24) <= 0.1
                for row in run.ui_regression["appearance"]["headers"]["chinese"]
            )
        ),
        "ui_startup_restore_last_page_live": (
            run.ui_regression["startup"] == {
                "restored_route": "messages",
                "restored_enabled": True,
                "disabled_route": "home",
                "disabled_enabled": False,
            }
        ),
        "ui_business_back_exact": (
            run.ui_regression["settings"]["back_control"] is True
            and run.ui_regression["settings"]["back_gap"] == "4px"
            and run.ui_regression["settings"]["back_transform"] in {
                "matrix(1, 0, 0, 1, 0, 4)",
                "matrix(1, 0, 0, 1, 0, 4.0000)",
            }
        ),
        "ui_messages_projection_and_detail_exact": (
            run.ui_regression["messages"]["detail_open"] is True
            and run.ui_regression["messages"]["empty_visible"] is False
            and run.ui_regression["messages"]["card_count"]
            == run.bridge_bootstraps["messages"]["record_count"]
            and run.ui_regression["messages"]["close_control"] is True
            and run.ui_regression["messages"]["close_is_left_of_title"] is True
            and run.ui_regression["messages"]["duplicate_close_count"] == 1
        ),
        "ui_sessions_search_and_ratio_exact": (
            run.bridge_bootstraps["sessions"]["status"] == "PASS"
            and run.bridge_bootstraps["sessions"]["synthetic_only"] is False
            and run.bridge_bootstraps["sessions"]["record_count"] >= 2
            and run.bridge_bootstraps["sessions"]["dom_binding_count"] >= 2
            and run.ui_regression["sessions"]["search_closed"]["hidden"] is True
            and run.ui_regression["sessions"]["search_closed"]["value"] == ""
            and run.ui_regression["sessions"]["search_closed"]["aria_expanded"] == "false"
            and run.ui_regression["sessions"]["search_closed"]["focus_returned"] is True
            and run.ui_regression["sessions"]["close_control"] is True
            and run.ui_regression["sessions"]["duplicate_close_count"] == 1
            # Visible-UI providers may contribute additional read-only rows.
            # Keep the deterministic local baseline as a lower bound instead
            # of rejecting a successful live Kimi/DeepSeek projection.
            and run.ui_regression["sessions"]["real_card_count"] >= 2
            and run.ui_regression["sessions"]["rendered_turn_count"] >= 2
            and run.ui_regression["sessions"]["sample_badge_count"] == 0
            and 0.38 <= run.ui_regression["sessions"]["list_ratio"] <= 0.42
            and 11.5 <= run.ui_regression["sessions"]["left_gutter"] <= 12.5
            and abs(
                run.ui_regression["sessions"]["bottom_gutter"]
                - run.ui_regression["sessions"]["left_gutter"]
            ) <= 0.5
        ),
        "ui_library_projection_and_log_ratio_exact": (
            run.ui_regression["library"]["detail_open"] is True
            and run.ui_regression["library"]["empty_visible"] is False
            and run.ui_regression["library"]["card_count"]
            == run.bridge_bootstraps["library"]["record_count"]
            and run.ui_regression["library"]["close_control"] is True
            and run.ui_regression["library"]["duplicate_close_count"] == 1
            and run.ui_regression["workLog"]["close_control"] is True
            and run.ui_regression["workLog"]["duplicate_close_count"] == 1
            and 0.58 <= run.ui_regression["workLog"]["central_ratio"] <= 0.62
        ),
        "ui_real_pdf_preview_exact": (
            run.ui_regression["pdf"]["card_present"] is True
            and run.ui_regression["pdf"]["selected"] is True
            and run.ui_regression["pdf"]["title"] == run.native_pdf_item["source_name"]
            and run.ui_regression["pdf"]["detail_open"] is True
            and 0.58 <= run.ui_regression["pdf"]["primary_ratio"] <= 0.62
            and run.ui_regression["pdf"]["pdf_canvas_present"] is True
            and run.ui_regression["pdf"]["pdf_canvas_rendered"] is True
            and run.ui_regression["pdf"]["pdf_canvas_width"] > 100
            and run.ui_regression["pdf"]["pdf_canvas_height"] > 100
            and run.ui_regression["pdf"]["pdf_page_status"].startswith("第 1 / ")
            and run.ui_regression["pdf"]["pdf_embed_absent"] is True
            and run.ui_regression["pdf"]["sample_label_absent"] is True
            and sha256_file(run.native_pdf_source) == run.native_pdf_source_sha256
        ),
    }


def desk_assistant_over_the_page(run: Run) -> dict[str, bool]:
    """The desk assistant clicked and dragged over the main window."""
    return {
        "assistant_left_click_focus_preserves_main_state": (
            run.pet_focus["native_event"]["status"] == "PASS"
            and run.pet_focus["native_event"]["before"]["picture_visible"] is True
            and run.pet_focus["native_event"]["before"]["picture_enabled"] is True
            and run.pet_focus["activation_count_after"] == run.pet_focus["activation_count_before"] + 1
            and run.pet_focus["native_event"]["after"]["interaction_animation_count"]
            == run.pet_focus["native_event"]["before"]["interaction_animation_count"] + 1
            and run.pet_focus["native_event"]["after"]["animation_state"] == "INTERACTION"
            and run.pet_focus["native_event"]["settled"]["animation_locked"] is False
            and run.pet_focus["native_event"]["settled"]["current_frame"]
            == run.pet_focus["native_event"]["settled"]["base_frame"]
            and run.pet_focus["native_event"]["settled"]["animation_completed_count"]
            == run.pet_focus["native_event"]["before"]["animation_completed_count"] + 1
            and run.pet_focus["state_before"] == run.pet_focus["state_after"]
            and run.pet_focus["state_after"]["route"] == "inbox"
            and run.pet_focus["state_after"]["detail_aria_hidden"] == "false"
            and run.pet_focus["state_after"]["selected_item_id"] == run.native_pdf_item["item_id"]
            and run.pet_focus["receipt"]["route_preserved"] is True
            and run.pet_focus["receipt"]["navigation_invoked"] is False
            and run.pet_focus["receipt"]["status"] == "PASS"
        ),
        "assistant_physical_drag_spans_full_desktop_visible_bounds": (
            run.native_pet_drag_top_left["status"] == "PASS"
            and run.native_pet_drag_top_left["follows_pointer"] is True
            and run.native_pet_drag["status"] == "PASS"
            and run.native_pet_drag["follows_pointer"] is True
            and run.native_pet_drag["after"]["drag_active"] is False
            and run.native_pet_drag["after"]["drag_timer_enabled"] is False
            and run.native_pet_drag["after"]["drag_move_count"]
            > run.native_pet_drag["before"]["drag_move_count"]
            and run.native_pet_drag["after"]["primary_activation_count"]
            == run.native_pet_drag["before"]["primary_activation_count"]
            and abs(
                run.native_pet_drag_top_left["after"]["visible_screen_bounds"]["left"]
                - run.primary_assistant_area.left
            ) <= 2
            and abs(
                run.native_pet_drag_top_left["after"]["visible_screen_bounds"]["top"]
                - run.primary_assistant_area.top
            ) <= 2
            and abs(
                run.native_pet_drag["after"]["visible_screen_bounds"]["right"]
                - run.primary_assistant_area.right
            ) <= 2
            and abs(
                run.native_pet_drag["after"]["visible_screen_bounds"]["bottom"]
                - run.primary_assistant_area.bottom
            ) <= 2
            and abs(run.native_pet_drag["actual_delta"]["x"])
                >= (run.primary_assistant_area.right - run.primary_assistant_area.left) - run.visible_width - 4
            and abs(run.native_pet_drag["actual_delta"]["y"])
                >= (run.primary_assistant_area.bottom - run.primary_assistant_area.top) - run.visible_height - 4
            and run.native_pet_desktop_span["enumerated_monitor_count"] >= 1
        ),
        "assistant_completion_flood_drag_over_main_stays_single_and_responsive": (
            run.native_completion_drag_stress["delivery_count"] == 100
            and run.native_completion_drag_stress["errors"] == []
            and run.native_completion_drag_stress["receipts"][0]["single_shot_started"] is True
            and run.native_completion_drag_stress["after"]["terminal_animation_started_count"]
                == run.native_completion_drag_stress["before"]["terminal_animation_started_count"] + 1
            and (
                run.native_completion_drag_stress["after"]["coalesced_terminal_count"]
                - run.native_completion_drag_stress["before"]["coalesced_terminal_count"]
                + run.native_completion_drag_stress["after"]["interrupted_presentation_count"]
                - run.native_completion_drag_stress["before"]["interrupted_presentation_count"]
            ) >= 99
            and run.native_completion_drag_stress["drag"]["status"] == "PASS"
            and run.native_completion_drag_stress["drag"]["follows_pointer"] is True
            and run.native_completion_drag_stress["after"]["animation_locked"] is False
            and run.native_completion_drag_stress["after"]["drag_active"] is False
            and run.native_completion_drag_stress["after"]["drag_timer_enabled"] is False
            and run.native_completion_drag_stress["after"]["render_cache_count"]
                <= run.native_completion_drag_stress["after"]["render_cache_limit"]
            and run.native_completion_drag_stress["after"]["receipt_record_error_count"] == 0
            and all(
                receipt["durable_receipt_status"] == "PASS"
                for receipt in run.native_completion_drag_stress["receipts"]
            )
            and run.native_completion_drag_stress["main_window_responding"] is True
            and run.native_completion_drag_stress["main_webview_probe"]["alive"] is True
            and run.native_completion_drag_stress["main_webview_probe"]["surface_count"] == len(EXPECTED_DESKTOP_ROUTES)
            and run.native_completion_drag_stress["main_screenshot"]["bytes"] > 10000
            and run.native_completion_drag_stress["transparency"]["native_background_transparent"] is True
            and run.native_completion_drag_stress["transparency"]["status"] == "PASS"
        ),
    }


def inbox(run: Run) -> dict[str, bool]:
    """The inbox after a deletion."""
    return {
        "ui_delete_selected_card_closes_detail": (
            run.deleted_selected_detail["deleted_item_id"] == run.native_pdf_item["item_id"]
            and run.deleted_selected_detail["card_absent"] is True
            and run.deleted_selected_detail["detail_aria_hidden"] == "true"
            and run.deleted_selected_detail["selected_card_count"] == 0
            and run.deleted_selected_detail["preview_child_count"] == 0
            and run.deleted_selected_detail["bridge_selected_item_id"] is None
            and run.deleted_selected_detail["bridge_inspector_open"] is False
        ),
        "ui_remaining_test_tracks_visible": run.ui_regression["sampleBadges"] >= 1,
    }


def main_window(run: Run) -> dict[str, bool]:
    """The main window as a whole."""
    return {
        "integrated_default_activation": run.integrated_activation["route"] == "work-log",
        "worklog_root_present": run.inspect["root"] is True,
        "all_page_roots_present": run.inspect["pageRootCount"] == len(EXPECTED_DESKTOP_ROUTES),
        "product_window_present": run.inspect["productWindow"] is True,
        "navigation_exact_count": run.inspect["navCount"] == len(EXPECTED_DESKTOP_ROUTES),
        "work_log_cards_exact_count": run.inspect["workLogCardCount"] == 7,
        "work_log_dom_bindings_exact": run.bootstrap["record_count"] == 7 and run.bootstrap["dom_binding_count"] == 7 and run.inspect["workLogBridge"]["binding_count"] == 7,
        "iframe_zero": run.inspect["iframeCount"] == 0,
        "visible_placeholder_zero": run.inspect["integrated"]["visible_placeholder_count"] == 0,
        "preview_controls_zero": run.inspect["previewControlCount"] == 0,
    }


def work_log(run: Run) -> dict[str, bool]:
    """The work log."""
    return {
        "typed_navigation": run.typed["transport_status"] == "LOCAL_PYWEBVIEW_DISPATCHED",
        "contract_exact": run.contract["actions"] == ['filter','export_redacted_view'] and run.contract["queries"] == ['list_log_entries','resolve_job_locator'],
        "synthetic_stream_exact": run.all_rows["row_count"] == 7 and run.branch["row_count"] == 4 and run.central["row_count"] == 3,
        "search_exact": run.searched["row_count"] == 1 and run.searched["rows"][0]["parse_status"] == "partial",
        "detail_public_safe": run.detail["entry"]["public_safe_projection"] is True and run.detail["entry"]["absolute_path_included"] is False,
        "milestones_public_safe": run.milestones["milestone_count"] == 2 and run.milestones["raw_private_content_included"] is False,
        "selection_identities": run.selected["job_id"] == "MODEL-CONFIGURATION/CROSS" and isinstance(run.selected["event_sequence"], int),
        "filter_state": run.filtered["row_count"] == 1,
        "job_locator_exact": run.job["status"] == "PASS" and run.job["fuzzy_match_attempted"] is False,
        "evidence_locator_exact": run.evidence["match_count"] == 1 and run.evidence["absolute_path_included"] is False,
        "source_hash_metadata_only": run.sources["source_count"] == 3 and run.sources["raw_authority_content_read"] is False and run.sources["source_mutations"] == 0,
        "refresh_selection_preserved": run.refreshed["event_type"] == "log_projection_refreshed" and run.refreshed["selection_preserved"] is True,
        "export_preview_redacted": run.preview["redacted_field_count"] >= 9 and run.preview["canary_value_hits"] == 0 and run.preview["files_written"] == 0,
        "atomic_export": run.exported["atomic_write"] is True and run.exported["partial_final_output"] is False and run.exported["manifest"]["source_authority_mutations"] == 0,
        "export_verified": run.verified["verification_result"] == "PASS" and all(run.verified["checks"].values()),
        "fault_matrix_eight": len(run.faults) == 8 and all(row["status"] == "PASS" and row["restricted_effects"] == 0 for row in run.faults),
        "restart_recovery": run.restored["status"] == "PASS" and run.restored["stable_locator_replay"] is True,
        "work_log_method_count": run.status["work_log_method_count"] == 17 and run.inspect["workLogBridge"]["method_count"] == 17,
        "work_log_route_persisted": run.control["state"]["route"] == "work-log" and run.status["restored_route"] == "work-log",
    }


def service(run: Run) -> dict[str, bool]:
    """The background service, and that nothing went to the network."""
    return {
        "service_process_live": run.status["service"]["status"] == "READY",
        "single_instance_primary": run.status["single_instance_primary"] is True,
        "missing_required_methods_zero": run.status["missing_required_methods"] == [],
        "runtime_remote_network_zero": len(run.remote_requests) == 0,
        "screenshot_nonempty": run.screenshot["bytes"] > 10000,
    }

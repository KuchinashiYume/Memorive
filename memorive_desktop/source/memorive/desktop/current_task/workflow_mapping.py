"""Turns the saved settings into the job shape the workflow runs (build_core_execution_snapshot): the steps of
the processing plan, which model each step uses, with its descriptor, and whether the plan can start.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any, Mapping, Sequence

from memorive.desktop.settings.contracts import validate_settings
from memorive.platform.json_files import canonical_sha256
from memorive.models.capabilities import EMBEDDING, infer_api_model_capability
from memorive.documents.workflow.capacity import describe_capacity
from memorive.documents.workflow.contracts import (
    ANALYSIS_FOR_CARD, BASE_CARD, CARD_WITH_ANALYSIS, DATA_NODE, bind_context_profile, plan_definition,
)


Core_NODES = (
    ("ingest", "01_DOCUMENT_INGEST", "文档处理", "转换、切块、识别"),
    ("data_review", "E2_DATA_REVIEW", "数据分析", "提取并核查数值"),
    ("chunk_embedding", "02_CHUNK_EMBEDDING", "向量化", "生成检索向量"),
    ("card_distill", "03_CARD_DISTILL", "生成卡片", "抽取成卡片"),
    ("transport_review", "04_CARD_CROSS_CHECK", "核对卡片", "对照原文核对"),
    ("card_admission", "05_CARD_ADMISSION", "卡片准入", "按规则准入"),
    ("context_pack", "06_CONTEXT_PACK", "整理分析材料", "重排并选材料"),
    ("analysis", "07_ANALYSIS", "分析", "生成分析建议"),
    ("judgment_review", "08_JUDGMENT_CROSS_CHECK", "核对分析", "核对结论和证据"),
    ("human_judgment", "09_HUMAN_FINAL", "人工判断", "最终判断与写作"),
    ("logic_review", "E2_LOGIC_REVIEW", "逻辑分析", "按文献单独核查"),
)

BUILTIN_MODELS = {
    "PARSER_PROFILE": ("[默认] 本地解析", "Memorive 内置"),
    "AUTO_HETEROGENEOUS": ("自动选另一家的模型核对", "Memorive 选择器"),
}

_NODE_REQUESTED_OUTPUT_TOKENS = {
    "card_distill": 8_192,
    "transport_review": 8_192,
    "analysis": 65_536,
    "judgment_review": 8_192,
}


def _model_descriptor(service: Mapping[str, Any]) -> str:
    parts = [
        str(service.get("model_name") or "").strip(),
        str(service.get("tier") or "").strip(),
        str(service.get("thinking_mode") or "").strip(),
    ]
    rendered = "-".join(part for part in parts if part)
    return rendered or str(service.get("provider") or "未命名模型服务")


def _api_services_and_models(accepted):
    """The saved API services by settings id, and the models they offer the workflow."""
    services = {
        row["config_id"]: {
            **row,
            "_profile_kind": "API",
            "_execution_service": dict(row),
            "_execution_model": {
                "model_name": row["model_name"],
                "tier": row.get("tier", ""),
                "thinking_mode": row.get("thinking_mode", ""),
                "thinking": row.get("thinking", False),
                **{k:row[k] for k in ("api_reasoning", "api_request_template", "user_max_output_tokens") if k in row},
            },
        }
        for row in accepted["model_services"]
    }
    stored_refs = {
        ref["credential_ref"] for ref in accepted["credential_references"]
        if ref["status"] == "STORED_UNVERIFIED"
    }
    configured_models = []
    for row in accepted["model_services"]:
        capability = infer_api_model_capability(row["provider"], row.get("model_name", ""))
        stored = row["credential_ref"] in stored_refs
        configured_models.append({
            "profile_ref": row["config_id"],
            "provider": row["provider"],
            "model": _model_descriptor(row),
            "connection_status": row["connection_status"],
            "credential_reference_stored": stored,
            "capability": capability,
            "embedding_eligible": (
                capability == EMBEDDING and row["connection_status"] == "AVAILABLE" and stored
            ),
        })
    return services, configured_models


def _add_cli_services(accepted, services, cli_service_enabled, configured_models):
    for cli_service in accepted["cli_services"]:
        for model in cli_service["models"]:
            services[model["profile_ref"]] = {
                "provider": cli_service["display_name"],
                "model_name": model["display_name"] or model["model_name"],
                "tier": cli_service["adapter_id"],
                "thinking_mode": model["thinking_mode"],
                "connection_status": model["connection_status"],
                "cli_model": True,
                "_profile_kind": "CLI",
                "_execution_service": dict(cli_service),
                "_execution_model": dict(model),
            }
            cli_service_enabled[model["profile_ref"]] = cli_service["enabled"]
            if cli_service["enabled"]:
                configured_models.append(
                    {
                        "profile_ref": model["profile_ref"],
                        "provider": cli_service["display_name"],
                        "model": model["display_name"] or model["model_name"],
                        "connection_status": model["connection_status"],
                        "credential_reference_stored": True,
                        "capability": ("CHAT" if cli_service.get("template",{}).get("capabilities",{}).get("structured_output") else "OCR" if cli_service.get("template",{}).get("capabilities",{}).get("images") else "CLI_TEXT_ONLY") if cli_service.get("adapter_id")=="command_template" else "CHAT",
                        "embedding_eligible": False,
                    }
                )


def _add_local_profiles(local_model_profiles, services, configured_models):
    for local_profile in local_model_profiles or ():
        profile_ref = str(local_profile.get("profile_ref") or "")
        model_name = str(local_profile.get("model_name") or "")
        display_name = str(local_profile.get("display_name") or "")
        provider = str(local_profile.get("provider") or "")
        if not profile_ref.startswith("local:") or not model_name or not provider:
            continue
        services[profile_ref] = {
            "provider": provider,
            "model_name": display_name or f"[本地] {model_name}",
            "connection_status": str(local_profile.get("connection_status") or "AVAILABLE"),
            "local_model": True,
            "capability": str(local_profile.get("capability") or "CHAT"),
            "endpoint_kind": local_profile.get("endpoint_kind"),
            "exact_identity_available": local_profile.get("exact_identity_available"),
            "execution_eligible": local_profile.get("execution_eligible"),
            "_profile_kind": "LOCAL",
            "_execution_service": dict(local_profile),
            "_execution_model": {
                "model_name": model_name,
                "display_name": display_name,
                "model_digest": local_profile.get("model_digest"),
            },
        }
        configured_models.append(
            {
                "profile_ref": profile_ref,
                "provider": provider,
                "model": display_name or f"[本地] {model_name}",
                "connection_status": str(local_profile.get("connection_status") or "AVAILABLE"),
                "credential_reference_stored": True,
                "capability": str(local_profile.get("capability") or "CHAT"),
                "embedding_eligible": (
                    local_profile.get("capability") == EMBEDDING
                    and local_profile.get("connection_status", "AVAILABLE") == "AVAILABLE"
                    and local_profile.get("endpoint_kind") == "ollama"
                    and local_profile.get("exact_identity_available") is True
                    and local_profile.get("execution_eligible") is True
                ),
            }
        )


def _core_node_definitions(accepted, services, cli_service_enabled):
    """Each Core node's definition and its execution binding (service, model and options) from the
    saved workflow; the steps that need a model and have none usable (ingest with its fallback, card_distill,
    analysis)."""
    settings_nodes = {row["node_id"]: row for row in accepted["workflow"]["nodes"]}
    definitions = []
    execution_nodes: dict[str, dict[str, Any]] = {}
    unbound: set[str] = set()
    for settings_id, runtime_id, name, purpose in Core_NODES:
        row = settings_nodes[settings_id]
        profile_ref = None if settings_id == "context_pack" else row["profile_ref"]
        service = services.get(profile_ref)
        if service is not None:
            model = (
                str(service["model_name"])
                if service.get("cli_model") or service.get("local_model")
                else _model_descriptor(service)
            )
            provider = service["provider"]
        elif profile_ref in BUILTIN_MODELS:
            model, provider = BUILTIN_MODELS[profile_ref]
        elif profile_ref is None:
            model = "用户 / 不调用模型" if settings_id == "human_judgment" else "确定性状态机 / 不调用模型"
            provider = "Memorive 确定性执行"
        else:
            model = "尚未映射已配置模型"
            provider = "未配置"
        if settings_id in {"ingest", "card_distill", "analysis"} and (
            (service is None and not (
                settings_id == "ingest" and profile_ref == "PARSER_PROFILE"
            ))
            or (profile_ref in cli_service_enabled and not cli_service_enabled[profile_ref])
        ):
            unbound.add(settings_id)
        definitions.append(
            {
                "node_id": runtime_id,
                "name": name,
                "purpose": purpose,
                "model": model,
            }
        )
        execution_nodes[runtime_id] = {
            "enabled": row["enabled"],
            "retry_count": row["retry_count"],
            "profile_ref": profile_ref,
            "model": model,
            "provider": provider,
        }
        if service is not None:
            execution_profile = {
                "service": dict(service.get("_execution_service") or {}),
                "model": dict(service.get("_execution_model") or {}),
            }
            execution_nodes[runtime_id].update(
                {
                    "profile_kind": service.get("_profile_kind"),
                    "execution_profile": execution_profile,
                    "capacity": describe_capacity(
                        profile_kind=service.get("_profile_kind"),
                        execution_profile=execution_profile,
                        node_requested_output_tokens=_NODE_REQUESTED_OUTPUT_TOKENS.get(
                            settings_id
                        ),
                    ),
                }
            )
        if settings_id == "ingest":
            fallback_ref = row.get("fallback_profile_ref")
            execution_nodes[runtime_id]["retry_scope"] = "PAGE"
            execution_nodes[runtime_id]["fallback_profile_ref"] = fallback_ref
            fallback = services.get(fallback_ref)
            if fallback_ref and (fallback is None or
                    (fallback_ref in cli_service_enabled and not cli_service_enabled[fallback_ref])):
                unbound.add(settings_id)
            if fallback is not None:
                execution_nodes[runtime_id]["fallback_profile"] = {
                    "profile_ref": fallback_ref,
                    "profile_kind": fallback.get("_profile_kind"),
                    "provider": fallback["provider"],
                    "model": str(fallback["model_name"]),
                    "execution_profile": {
                        "service": dict(fallback.get("_execution_service") or {}),
                        "model": dict(fallback.get("_execution_model") or {}),
                    },
                }
        if settings_id == "chunk_embedding" and row["enabled"]:
            # The installed companion can change independently of the saved model and switch.
            from memorive.documents.processing import vector_component
            execution_nodes[runtime_id]["enabled"] = vector_component.available()
        if settings_id == "context_pack":
            bind_context_profile(execution_nodes[runtime_id], execution_nodes["02_CHUNK_EMBEDDING"])
            definitions[-1]["model"] = execution_nodes[runtime_id]["model"]
    return definitions, execution_nodes, unbound


def _plan_blockers(kind, settings_nodes, unbound, embedding_status, configured_models):
    """The steps that keep a task of this plan from starting: a step the plan runs without a usable model, a
    model it uses whose key is not stored, an enabled embedding that is unavailable. Models the plan does not
    use (an analysis API for a base card) do not count. Each blocker comes with its reason: MODEL_NOT_CONFIGURED
    (no usable model chosen) or MODEL_CREDENTIAL_MISSING (the model's key is not stored)."""
    if kind == ANALYSIS_FOR_CARD:
        # An analysis asked of a delivered card runs 06 to 08 only. Its material falls back to the card's chunks
        # when the embedding cannot be used (documents/workflow/card_analysis.py): the embedding never holds it up.
        used = ["analysis"]
    else:
        used = ["ingest", "card_distill"]
        if settings_nodes["transport_review"]["enabled"]:
            used.append("transport_review")
        if kind == CARD_WITH_ANALYSIS:
            used.append("analysis")
    if kind != BASE_CARD and settings_nodes["judgment_review"]["enabled"]:
        used.append("judgment_review")
    refs = {node_id: {settings_nodes[node_id]["profile_ref"]} for node_id in used}
    if "ingest" in refs:
        refs["ingest"].add(settings_nodes["ingest"].get("fallback_profile_ref"))
    keyless = {row["profile_ref"] for row in configured_models
               if row["capability"] != EMBEDDING and not row["credential_reference_stored"]}
    blockers = {node_id: "MODEL_NOT_CONFIGURED" if node_id in unbound else "MODEL_CREDENTIAL_MISSING"
                for node_id in used if node_id in unbound or refs[node_id] & keyless}
    if embedding_status == "UNAVAILABLE" and kind != ANALYSIS_FOR_CARD:
        blockers["chunk_embedding"] = "EMBEDDING_UNAVAILABLE"
    return blockers


def _profile_catalog(configured_models, services):
    profile_catalog = []
    for option in configured_models:
        service = services.get(option["profile_ref"])
        if service is None:
            continue
        profile_catalog.append(
            {
                **deepcopy(option),
                "profile_kind": service.get("_profile_kind"),
                "execution_profile": {
                    "service": deepcopy(dict(service.get("_execution_service") or {})),
                    "model": deepcopy(dict(service.get("_execution_model") or {})),
                },
                "capacity": describe_capacity(
                    profile_kind=service.get("_profile_kind"),
                    execution_profile={
                        "service": deepcopy(
                            dict(service.get("_execution_service") or {})
                        ),
                        "model": deepcopy(
                            dict(service.get("_execution_model") or {})
                        ),
                    },
                ),
            }
        )
    return profile_catalog


def build_core_execution_snapshot(
    settings: Mapping[str, Any], *, settings_revision: int,
    local_model_profiles: Sequence[Mapping[str, Any]] | None = None,
    document_structure_config: Mapping[str, Any] | None = None,
    plan: str | None = None,
) -> dict[str, Any]:
    """Saved settings as the immutable Core job shape of one processing plan: base_card or card_with_analysis,
    by default the analysis switch of the settings, or analysis_for_card (06 to 08, for a question asked of a
    delivered card; documents/workflow/card_analysis.py binds it to that card). Binds configuration only: it reads no credentials, enables
    no route and sends nothing. The model catalog stays complete (settings page, task model choice, research
    reports); readiness counts only the models this plan uses.
    """

    if isinstance(settings_revision, bool) or not isinstance(settings_revision, int) or settings_revision < 0:
        raise ValueError("SETTINGS_REVISION_INVALID")
    accepted = validate_settings(settings)
    services, configured_models = _api_services_and_models(accepted)
    cli_service_enabled: dict[str, bool] = {}
    from memorive.desktop.settings.cli_template_management import projection
    accepted=projection(accepted)
    _add_cli_services(accepted, services, cli_service_enabled, configured_models)
    _add_local_profiles(local_model_profiles, services, configured_models)
    settings_nodes = {row["node_id"]: row for row in accepted["workflow"]["nodes"]}
    if plan is None:
        plan = CARD_WITH_ANALYSIS if settings_nodes["analysis"]["enabled"] else BASE_CARD
    elif plan not in (BASE_CARD, CARD_WITH_ANALYSIS, ANALYSIS_FOR_CARD):
        raise ValueError("CORE_PROCESSING_PLAN_KIND_INVALID")
    definitions, execution_nodes, unbound = _core_node_definitions(accepted, services, cli_service_enabled)
    # The plan decides whether 07 runs: the full plan, and an analysis asked of a card, which runs it with analysis
    # off in the settings.
    execution_nodes["07_ANALYSIS"]["enabled"] = plan in (CARD_WITH_ANALYSIS, ANALYSIS_FOR_CARD)
    # Node 06 depends on two nodes: vector retrieval stays in node 02's embedding space, while how much
    # material it may assemble is planned against node 07's analysis capacity. Both stay explicit so the UI
    # and the frozen job never mix them up.
    if (
        isinstance(execution_nodes.get("06_CONTEXT_PACK"), dict)
        and isinstance(execution_nodes.get("07_ANALYSIS"), dict)
        and isinstance(execution_nodes["07_ANALYSIS"].get("capacity"), Mapping)
    ):
        execution_nodes["06_CONTEXT_PACK"]["capacity"] = deepcopy(
            execution_nodes["07_ANALYSIS"]["capacity"]
        )
        execution_nodes["06_CONTEXT_PACK"][
            "capacity_planning_source_node_id"
        ] = "07_ANALYSIS"
    definitions = [row for row in definitions if row["node_id"] != "E2_LOGIC_REVIEW"]
    configured_models.sort(key=lambda row: row["profile_ref"])
    profile_catalog = _profile_catalog(configured_models, services)
    embedding = execution_nodes["02_CHUNK_EMBEDDING"]
    embedding_status = "OFF"
    if embedding["enabled"]:
        eligible = any(row["profile_ref"] == embedding["profile_ref"] and row["embedding_eligible"]
                       for row in configured_models)
        embedding_status = "READY" if eligible else "UNAVAILABLE"
    # An unused embedding service may have lost its key. Only the selected, enabled one is required.
    blockers = _plan_blockers(plan, settings_nodes, unbound, embedding_status, configured_models)
    payload = {
        "schema_version": "MemoriveCoreExecutionSnapshot-v2",
        "settings_revision": settings_revision,
        "settings_sha256": canonical_sha256(accepted),
        "workflow_definition": plan_definition({
            "schema_version": "MemoriveCoreWorkflowDefinition-v2",
            "workflow_id": "memorive-core-e2",
            "nodes": definitions,
        }, plan),
        "workflow_config": {
            "schema_version": "MemoriveCoreWorkflowConfig-v2",
            "nodes": execution_nodes,
        },
        "configured_models": configured_models,
        # Only for the native current-task controller to resolve a task-scoped choice; product views drop it
        # before the web view. It holds no credential values.
        "profile_catalog": profile_catalog,
        "configuration_ready": not blockers,
        "readiness_blockers": list(blockers),
        "embedding_status": embedding_status,
        "external_route_activated": False,
        "credential_values_read": 0,
        "external_model_calls": 0,
    }
    if plan == ANALYSIS_FOR_CARD:
        # Why each blocked step cannot run, for the request's answer (documents/workflow/card_analysis.py).
        runtime_ids = {settings_id: runtime_id for settings_id, runtime_id, *_ in Core_NODES}
        payload["readiness_reasons"] = [{"node_id": runtime_ids[node_id], "reason_code": reason}
                                        for node_id, reason in blockers.items()]
    if any(node["node_id"] == DATA_NODE for node in payload["workflow_definition"]["nodes"]):
        # The data review's automatic checks as the settings choose them now; the task keeps them (policy.py).
        from memorive.documents.data_review.policy import frozen
        payload["workflow_config"]["numeric_review_policy"] = frozen(accepted["workflow"]["numeric_review"])
    if document_structure_config is not None:
        from memorive.documents.processing.document_structure.bundle import normalize_config
        payload["workflow_config"]["document_structure"] = normalize_config(deepcopy(dict(document_structure_config)))
    payload["snapshot_sha256"] = canonical_sha256(payload)
    return payload


__all__ = ["Core_NODES", "build_core_execution_snapshot"]

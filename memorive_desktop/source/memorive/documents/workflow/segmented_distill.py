"""CoreSegmentedDistiller: card distillation of a long paper in segments, chosen by the model's
capacity, and the merge of the segments' facts.

legacy_distill is the distiller of one piece (card_distillation.distill), in use in spite of the name:
for a paper that fits in one piece, and for each segment.
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import asdict, dataclass
from inspect import signature
import hashlib
import json
import math
import os
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence
import uuid

import yaml

from memorive.documents.front_matter import split_front_matter
from memorive.platform.naming import display_title, file_name
from memorive.documents.card_distillation.card import (CONTENT_FIELDS, LIST_FIELDS, anchor_items, build_card, detect_card_lang,
                                                       merge_item_anchors, with_items, write_card)
from memorive.documents.card_distillation.config import CARD_SCHEMA_VERSION, INPUT_MAX_CHARS, now_minute
from memorive.documents.card_distillation.distill import (
    DistillResult,
    _locate,
    _ownership_gate,
    _read_chunks,
    _read_frontmatter,
    _render_chunks,
    _self_check,
)
from memorive.documents.card_distillation.segmented_distill import (
    CapacityProfile,
    CapacityRoute,
    SegmentCompletionLedger,
    SegmentShardValidator,
    build_source_manifest,
    build_topology,
    route_document,
)


ESTIMATOR_REVISION = "desktop-workflow-unicode-codepoint-upper-bound-v1"
ADAPTER_PROFILE_REVISION = "Desktop_LONG_DOCUMENT_ADAPTER_V1"
PROMPT_RESERVE_TOKENS = 0  # measured per profile below
REASONING_RESERVE_TOKENS = 0  # already included in output allowance
SAFETY_MARGIN = 1.0


def _canonical_bytes(value: Any) -> bytes:
    return json.dumps(
        value,
        ensure_ascii=False,
        allow_nan=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    ).encode("utf-8")


def _sha256(value: Any) -> str:
    return hashlib.sha256(_canonical_bytes(value)).hexdigest().upper()


def _file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest().upper()


def _atomic_json(path: Path, value: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    with temporary.open("xb") as stream:
        stream.write(_canonical_bytes(dict(value)) + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _atomic_text(path: Path, value: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = value.encode("utf-8")
    if path.is_file() and path.read_bytes() == encoded:
        return
    temporary = path.parent / f".{path.name}.{os.getpid()}.{uuid.uuid4().hex}.tmp"
    with temporary.open("xb") as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(temporary, path)


def _frontmatter(path: Path) -> dict[str, Any]:
    parts = split_front_matter(path.read_text(encoding="utf-8"))
    if parts is None:
        raise RuntimeError(f"Capabilities_SEGMENT_CARD_FRONTMATTER_INVALID:{path}")
    value = yaml.safe_load(parts[1])
    if not isinstance(value, dict):
        raise RuntimeError(f"Capabilities_SEGMENT_CARD_FRONTMATTER_INVALID:{path}")
    return value


def _validate_replay_card(
    path: Path,
    *,
    source_frontmatter: Mapping[str, Any],
    expected_model: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Validate an already-written Card before treating it as crash recovery."""

    card = _frontmatter(path)
    source_anchor = card.get("source_anchor")
    by_field = source_anchor.get("by_field") if isinstance(source_anchor, Mapping) else None
    if (
        not isinstance(source_anchor, Mapping)
        or source_anchor.get("paper_id") != source_frontmatter.get("paper_id")
        or card.get("title") != source_frontmatter.get("title")
        or card.get("data_ownership") != source_frontmatter.get("data_ownership")
        or card.get("schema_version") != CARD_SCHEMA_VERSION
        or card.get("distill_model") != expected_model
        or not isinstance(by_field, Mapping)
    ):
        raise RuntimeError("Capabilities_SEGMENT_FINAL_REPLAY_IDENTITY_CONFLICT")
    for field in CONTENT_FIELDS:
        value = card.get(field)
        anchors = by_field.get(field)
        valid_value = (
            isinstance(value, list)
            and bool(value)
            and all(isinstance(item, str) and item.strip() for item in value)
            if field in LIST_FIELDS
            else isinstance(value, str) and bool(value.strip())
        )
        if not valid_value or not isinstance(anchors, list) or not anchors:
            raise RuntimeError(f"Capabilities_SEGMENT_FINAL_REPLAY_FIELD_INVALID:{field}")
    card_lang = detect_card_lang([card.get(field) for field in CONTENT_FIELDS])
    return card, _self_check(card, card_lang)


def _semantic_card_projection(card: Mapping[str, Any]) -> dict[str, Any]:
    """Exclude only run-time stamps/hashes when comparing a rebuilt Card."""

    auxiliary = (
        "comparison_context",
        "author_limitations_outlook",
        "terms",
        "citations",
    )
    source_anchor = card.get("source_anchor")
    return {
        "schema_version": card.get("schema_version"),
        "title": card.get("title"),
        "data_ownership": card.get("data_ownership"),
        "distill_model": card.get("distill_model"),
        **{field: deepcopy(card.get(field)) for field in CONTENT_FIELDS},
        "key_data": deepcopy(card.get("key_data") or []),
        **{field: deepcopy(card.get(field)) for field in auxiliary if field in card},
        "source_anchor": {
            "paper_id": source_anchor.get("paper_id") if isinstance(source_anchor, Mapping) else None,
            "by_field": deepcopy(source_anchor.get("by_field")) if isinstance(source_anchor, Mapping) else None,
        },
    }


def _one(folder: Path, prefix: str, suffix: str) -> Path:
    matches = sorted(
        path
        for path in folder.iterdir()
        if path.is_file() and path.name.startswith(prefix) and path.name.endswith(suffix)
    )
    if len(matches) != 1:
        raise RuntimeError(f"Capabilities_SEGMENT_ARTIFACT_CARDINALITY:{prefix}:{len(matches)}")
    return matches[0]


def _first_positive_integer(values: Sequence[Any]) -> int | None:
    for value in values:
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value
    return None


def _capacity_from_registry(model_name: str) -> tuple[int | None, int | None, str | None]:
    try:
        import memorive.models.gateway.capabilities as capability_module

        path = Path(capability_module.DEFAULT_REGISTRY_PATH)
        raw = json.loads(path.read_text(encoding="utf-8"))
        providers = raw.get("providers") if isinstance(raw, Mapping) else None
        if not isinstance(providers, Mapping):
            return None, None, None
        matches = []
        for provider, models in providers.items():
            if isinstance(models, Mapping) and isinstance(models.get(model_name), Mapping):
                value = models[model_name].get("max_input_tokens")
                if isinstance(value, int) and not isinstance(value, bool) and value > 0:
                    output = models[model_name].get("max_output_tokens")
                    if not isinstance(output, int) or isinstance(output, bool) or output <= 0:
                        return None, None, None
                    matches.append((provider, value, output))
        if len(matches) != 1:
            return None, None, None
        provider, value, output = matches[0]
        return value, output, f"model_gateway.model_capabilities:{provider}:{_file_sha256(path)}"
    except Exception:
        return None, None, None


def _resolve_capacity_profile(
    workflow_config: Mapping[str, Any],
) -> tuple[CapacityProfile | None, dict[str, Any]]:
    nodes = workflow_config.get("nodes")
    node = nodes.get("03_CARD_DISTILL") if isinstance(nodes, Mapping) else None
    if not isinstance(node, Mapping):
        raise RuntimeError("Capabilities_SEGMENT_CAPACITY_NODE03_MISSING")
    execution = node.get("execution_profile")
    model = execution.get("model") if isinstance(execution, Mapping) else None
    service = execution.get("service") if isinstance(execution, Mapping) else None
    if not isinstance(model, Mapping) or not isinstance(service, Mapping):
        raise RuntimeError("Capabilities_SEGMENT_CAPACITY_EXECUTION_PROFILE_MISSING")
    model_name = model.get("model_name")
    if not isinstance(model_name, str) or not model_name.strip():
        raise RuntimeError("Capabilities_SEGMENT_CAPACITY_MODEL_NAME_MISSING")

    from memorive.models.gateway.resource_limits import describe_capacity
    from memorive.documents.card_distillation.distill import PromptRegistry, _PROMPTS_ROOT, DISTILL_TASK

    capacity = describe_capacity(profile_kind=node.get('profile_kind'),
        execution_profile=execution)
    context_window = capacity['effective_capacity']['input_tokens']
    if node.get('profile_kind') == 'LOCAL' and capacity['machine_safe_input_tokens'] is None:
        context_window = None  # model maximum is not proof of loaded machine capacity
    output_capacity = capacity['effective_capacity']['output_tokens']
    source = capacity['capacity_source']
    # Same estimator as this adapter; source text is measured separately.
    template = PromptRegistry(_PROMPTS_ROOT).get(DISTILL_TASK)
    prompt_reserve = len(template.body.replace('{input}', ''))
    profile_identity = {
        "adapter_revision": ADAPTER_PROFILE_REVISION,
        "profile_ref": node.get("profile_ref"),
        "profile_kind": node.get("profile_kind"),
        "model_name": model_name,
        "context_window_tokens": context_window,
        "provider_output_capacity_tokens": output_capacity,
        "capacity_source": source,
        "prompt_measurement_source": "CURRENT_DISTILL_PROMPT_CODEPOINT_ESTIMATE",
        "capacity": capacity,
    }
    if (context_window is None or output_capacity is None or source is None
            or context_window - output_capacity - prompt_reserve <= 0):
        return None, {
            **profile_identity,
            "capacity_source": (
                "CLI_PROVIDER_MANAGED_NO_PRODUCT_HARD_LIMIT"
                if node.get("profile_kind") == "CLI"
                else (
                    "LOCAL_RUNTIME_MANAGED_NO_PRODUCT_HARD_LIMIT"
                    if node.get("profile_kind") == "LOCAL"
                    else "API_PROVIDER_MANAGED_NO_PRODUCT_HARD_LIMIT"
                )
            ),
            "numeric_capacity_resolved": False,
            "product_hard_limit_added": False,
        }
    profile = CapacityProfile(
        profile_id=f"desktop-workflow-capabilities-{_sha256(profile_identity)[:16].lower()}",
        context_window_tokens=context_window,
        max_output_tokens=min(output_capacity, context_window),
        prompt_reserve_tokens=prompt_reserve,
        reasoning_reserve_tokens=0,
        safety_margin=1.0,
        segment_core_token_limit=context_window - min(output_capacity, context_window) - prompt_reserve,
        estimator_revision=ESTIMATOR_REVISION,
    )
    profile.validate()
    return profile, {
        **profile_identity,
        **asdict(profile),
        "numeric_capacity_resolved": True,
        "product_hard_limit_added": False,
    }


def _manifest_chunks(records: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "chunk_id": str(row["chunk_id"]),
            "source_id": str(row.get("source_id") or row["chunk_id"]),
            "page_id": row.get("page_start"),
            "section_id": row.get("section_path"),
            "text": str(row["text"]),
            # This intentionally overestimates most Latin-script inputs and is
            # deterministic across API, CLI and local execution channels.
            "estimated_tokens": max(1, len(str(row["text"]))),
        }
        for row in records
    ]


def _segment_records(
    records: Sequence[Mapping[str, Any]],
    manifest: Mapping[str, Any],
    segment: Mapping[str, Any],
) -> list[dict[str, Any]]:
    original = {str(row["chunk_id"]): dict(row) for row in records}
    source_chunks = {str(row["chunk_id"]): row for row in manifest["chunks"]}
    grouped: dict[str, list[Mapping[str, Any]]] = {}
    for span in segment["core_source_spans"]:
        grouped.setdefault(str(span["chunk_id"]), []).append(span)
    output = []
    for chunk_id, spans in grouped.items():
        ordered = sorted(spans, key=lambda item: (item["start_offset"], item["end_offset"]))
        start = ordered[0]["start_offset"]
        end = ordered[-1]["end_offset"]
        if any(left["end_offset"] != right["start_offset"] for left, right in zip(ordered, ordered[1:])):
            raise RuntimeError(f"Capabilities_SEGMENT_NON_CONTIGUOUS_SOURCE_SPAN:{chunk_id}")
        text = str(source_chunks[chunk_id]["text"])[start:end]
        if not text.strip():
            raise RuntimeError(f"Capabilities_SEGMENT_EMPTY_SOURCE_SPAN:{chunk_id}")
        output.append({**deepcopy(original[chunk_id]), "text": text})
    if not output:
        raise RuntimeError("Capabilities_SEGMENT_EMPTY_CORE_SET")
    return output


def _dedupe(values: Sequence[Any]) -> list[Any]:
    output = []
    seen = set()
    for value in values:
        identity = _sha256(value)
        if identity not in seen:
            output.append(deepcopy(value))
            seen.add(identity)
    return output


def _renumbered(anchor: dict[str, Any], items: Sequence[Any], merged: Sequence[str]) -> dict[str, Any] | None:
    """A segment card's list anchor naming the same items by their place in the merged list; None when every item
    it named is gone (a blank one). An anchor that names no item stays as it is."""
    named = anchor_items(anchor)
    if named is None:
        return anchor
    places = [merged.index(items[i]) for i in named if i < len(items) and items[i] in merged]
    return with_items(anchor, places) if places else None


def _merged_comparisons(items: Sequence[Any]) -> list[Any]:
    """Comparisons that segments gave with the same parts become one, with the anchors of all of them."""
    merged: dict[str, Any] = {}
    for item in items:
        parts = {k: v for k, v in item.items() if k != "anchors"} if isinstance(item, Mapping) else item
        key = _sha256(parts)
        if key not in merged:
            merged[key] = deepcopy(item)
        elif isinstance(item, Mapping) and isinstance(item.get("anchors"), list):
            merged[key]["anchors"] = _dedupe([*(merged[key].get("anchors") or []), *item["anchors"]])
    return list(merged.values())


def _executable_topology(records, manifest, core_limit, serialized_limit):
    """Budgets the real input, with ids, headings and page labels. The size threshold only splits long
    documents into smaller calls, never rejects them; each refinement shrinks the core budget, and the
    original chunks stay.
    """
    while True:
        topology = build_topology(
            manifest, core_token_limit=core_limit, overlap_unit_count=1,
            max_leaf_segments=64, max_split_depth=2,
        )
        largest = max(len(_render_chunks(_segment_records(records, manifest, part)))
                      for part in topology['segments'])
        if largest <= serialized_limit:
            return topology
        if core_limit <= 1:
            raise RuntimeError('Capabilities_SEGMENT_CAPACITY_UNRESOLVED:SOURCE_LABELS_EXCEED_INPUT_BUDGET')
        core_limit = max(1, min(core_limit - 1, math.floor(core_limit * serialized_limit / largest)))


def _is_output_truncation(result: DistillResult) -> bool:
    error = str(result.error_message or '').lower()
    return result.status == 'failed' and str(result.error_type or '').lower() == 'cardparseerror' and (
        'finish_reason=length' in error or 'finish_reason_length' in error)


def _aggregate_cards(cards: Sequence[Mapping[str, Any]]) -> tuple[dict[str, Any], dict[str, Any]]:
    if not cards:
        raise RuntimeError("Capabilities_SEGMENT_CARD_SET_EMPTY")
    paper_ids = {card.get("source_anchor", {}).get("paper_id") for card in cards}
    titles = {card.get("title") for card in cards}
    ownership = {card.get("data_ownership") for card in cards}
    models = {card.get("distill_model") for card in cards}
    if len(paper_ids) != 1 or len(titles) != 1 or len(ownership) != 1 or len(models) != 1:
        raise RuntimeError("Capabilities_SEGMENT_CARD_IDENTITY_CONFLICT")

    fields: dict[str, Any] = {}
    by_field: dict[str, list[dict[str, Any]]] = {}
    for field in CONTENT_FIELDS:
        values = []
        for card in cards:
            value = card.get(field)
            values.extend(value if isinstance(value, list) else [value])
        clean = _dedupe([value for value in values if isinstance(value, str) and value.strip()])
        fields[field] = clean if field in LIST_FIELDS else "\n\n".join(clean)
        anchors = []
        for card in cards:
            source = card.get("source_anchor")
            field_map = source.get("by_field") if isinstance(source, Mapping) else None
            if isinstance(field_map, Mapping) and isinstance(field_map.get(field), list):
                own = card.get(field) if isinstance(card.get(field), list) else []
                anchors.extend(_renumbered(dict(item), own, clean) for item in field_map[field] if isinstance(item, Mapping))
        anchors = [item for item in anchors if item is not None]
        by_field[field] = merge_item_anchors(anchors) if field in LIST_FIELDS else _dedupe(anchors)
        if not fields[field] or not by_field[field]:
            raise RuntimeError(f"Capabilities_SEGMENT_REQUIRED_FIELD_NOT_CLOSED:{field}")

    key_data = _dedupe(
        [item for card in cards for item in (card.get("key_data") or []) if isinstance(item, Mapping)]
    )
    aux_complete = all(
        all(key in card for key in ("comparison_context", "author_limitations_outlook", "terms", "citations"))
        for card in cards
    )
    aux = None
    if aux_complete:
        limitations = []
        outlook = []
        for card in cards:
            block = card.get("author_limitations_outlook") or {}
            if isinstance(block, Mapping):
                limitations.extend(block.get("limitations") or [])
                outlook.extend(block.get("outlook") or [])
        aux = {
            "comparison_context": _merged_comparisons(
                [item for card in cards for item in (card.get("comparison_context") or [])]
            ),
            "author_limitations_outlook": {
                "limitations": _dedupe(limitations),
                "outlook": _dedupe(outlook),
            },
            "terms": _dedupe([item for card in cards for item in (card.get("terms") or [])]),
            "citations": _dedupe([item for card in cards for item in (card.get("citations") or [])]),
        }
    card = build_card(
        paper_id=next(iter(paper_ids)),
        title=next(iter(titles)),
        data_ownership=next(iter(ownership)),
        fields=fields,
        by_field=by_field,
        distill_model=next(iter(models)),
        distilled_at=now_minute(),
        schema_version=CARD_SCHEMA_VERSION,
        key_data=key_data,
        aux=aux,
    )
    return card, {
        "composition_mode": "SOURCE_ORDER_CONCAT_NO_NEW_SUMMARIZATION",
        "segment_card_count": len(cards),
        "aux_complete": aux_complete,
        "field_value_counts": {
            field: len(fields[field]) if isinstance(fields[field], list) else len(fields[field].split("\n\n"))
            for field in CONTENT_FIELDS
        },
        "field_anchor_counts": {field: len(by_field[field]) for field in CONTENT_FIELDS},
        "key_data_count": len(key_data),
    }


@dataclass(frozen=True)
class _SourcePaper:
    """One paper's processed files, read once by CoreSegmentedDistiller.distill: the paper folder, its
    CleanMD and chunks, the CleanMD front matter, the chunk rows and their source manifest."""
    folder: Path
    cleanmd: Path
    chunks_path: Path
    frontmatter: dict[str, Any]
    records: list[dict[str, Any]]
    manifest: dict[str, Any]

    def card_path(self) -> Path:
        return self.folder / file_name(
            "Card", self.frontmatter["paper_id"], display_title(self.frontmatter["title"]), "md"
        )


def _read_source_paper(source: Path | str) -> _SourcePaper:
    folder, cleanmd, chunks_path = _locate(source)
    frontmatter = _read_frontmatter(cleanmd)
    records, ownership = _read_chunks(
        chunks_path, frontmatter["paper_id"], frontmatter["data_ownership"]
    )
    _ownership_gate(ownership, frontmatter["paper_id"])
    manifest = build_source_manifest(
        paper_id=frontmatter["paper_id"],
        chunks=_manifest_chunks(records),
        estimator_revision=ESTIMATOR_REVISION,
    )
    return _SourcePaper(folder, cleanmd, chunks_path, frontmatter, records, manifest)


@dataclass(frozen=True)
class _ChosenRoute:
    """How distill handles the paper: the model's capacity profile (None when the provider manages
    capacity) and its evidence, the router's decision, whether the rendered source is over the size
    signal, its length, and the evidence written to capacity_route.json."""
    profile: CapacityProfile | None
    profile_evidence: dict[str, Any]
    decision: CapacityRoute
    by_size: bool
    rendered_characters: int
    evidence: dict[str, Any]


def _legacy_kwargs(legacy_distill: Callable[..., DistillResult], profile: CapacityProfile | None, *,
                   target: str, overwrite: bool) -> dict[str, Any]:
    parameters = signature(legacy_distill).parameters
    kwargs: dict[str, Any] = {"target": target, "overwrite": overwrite}
    if "max_tokens" in parameters and profile is not None:
        kwargs["max_tokens"] = profile.max_output_tokens
    if "segment_handoff_on_length" in parameters:
        kwargs["segment_handoff_on_length"] = True
    if "route_large_input" in parameters:
        kwargs["route_large_input"] = True
    return kwargs


def _admit_segment(validator: SegmentShardValidator, ledger: SegmentCompletionLedger,
                   manifest: Mapping[str, Any], topology: Mapping[str, Any],
                   segment: Mapping[str, Any], receipt: Mapping[str, Any]) -> None:
    """Record a finished segment in the completion ledger as a validated shard bound to its card."""
    sequence = int(segment["sequence_index"])
    raw_shard = {
        "schema_version": "long_document-segment-fact-shard-v1",
        "artifact_kind": "segment_fact_shard",
        "paper_id": manifest["paper_id"],
        "segment_id": segment["segment_id"],
        "attempt_id": f"core-card-{sequence:03d}",
        "source_manifest_hash": manifest["source_manifest_hash"],
        "topology_hash": topology["topology_hash"],
        "expected_core_chunk_ids": segment["core_chunk_ids"],
        "observed_source_ids": [],
        "terminal_marker": "LONG_DOCUMENT_SEGMENT_COMPLETE",
        "facts": [],
        "slot_observations": [],
        "high_risk_tokens": [],
        "local_conflicts": [],
        "capacity_state": "complete",
        "producer_receipt_ref": f"sha256:{receipt['card_sha256']}",
    }
    shard = validator.validate(raw_shard, provider_receipt={"finish_reason": "stop"})
    ledger.record_attempt(
        segment_id=segment["segment_id"],
        attempt_id=raw_shard["attempt_id"],
        state="terminal",
        receipt_ref=raw_shard["producer_receipt_ref"],
    )
    ledger.admit(shard)


class CoreSegmentedDistiller:
    def __init__(self, *, workflow_config: Mapping[str, Any], evidence_root: Path | str, _split_depth: int = 0):
        self.workflow_config = deepcopy(dict(workflow_config))
        self.evidence_root = Path(evidence_root).resolve(strict=False)
        self.evidence_root.mkdir(parents=True, exist_ok=True)
        self.last_metrics: dict[str, Any] = {}
        self._split_depth = _split_depth

    def distill(
        self,
        source: Path | str,
        *,
        target: str = "sandbox",
        overwrite: bool = False,
        legacy_distill: Callable[..., DistillResult] | None = None,
        comparison_mode: bool = False,
        force_segment: bool = False,
        _prior_truncation: DistillResult | None = None,
    ) -> DistillResult:
        """Distill one paper's card (node 03), in one pass when it fits, else segment by segment.

        Reads the paper, chooses the route by the model's capacity and the size of the source, then:
        one pass with the card distiller (or the card already written for this input); when that pass
        is cut off by the output limit, or the source is too long, or an earlier run handed over to
        segments, the paper is split into segments, each segment is distilled (or read back from its
        saved receipt) and the segment cards are merged into the paper's card. Every decision and
        result is written to the evidence folder.
        """
        if force_segment and not comparison_mode:
            raise RuntimeError("Capabilities_FORCE_SEGMENT_PRODUCTION_FORBIDDEN")
        if target != "sandbox":
            raise RuntimeError("Capabilities_SEGMENT_TARGET_MUST_BE_SANDBOX")
        if legacy_distill is None:
            from memorive.documents.card_distillation import distill as legacy_distill

        paper = _read_source_paper(source)
        route = self._choose_route(paper, force_segment=force_segment, comparison_mode=comparison_mode)
        fallback_identity = {'source_manifest_hash': paper.manifest['source_manifest_hash'],
            'clean_sha256': _file_sha256(paper.cleanmd), 'chunks_sha256': _file_sha256(paper.chunks_path),
            'profile_hash': _sha256(route.profile_evidence)}
        adaptive_fallback = self._recorded_fallback(fallback_identity, _prior_truncation)
        if route.decision is CapacityRoute.LEGACY_SINGLE_PASS and not route.by_size and adaptive_fallback is None:
            result, adaptive_fallback = self._single_pass(
                paper, route, fallback_identity, legacy_distill, target=target, overwrite=overwrite
            )
            if result is not None:
                return result

        topology = self._segment_topology(
            paper, route, adaptive_fallback, comparison_mode=comparison_mode, force_segment=force_segment
        )
        cards, segment_receipts, completion = self._distill_segments(
            paper, route.profile, topology, legacy_distill, target=target
        )
        return self._assemble_card(
            paper, route, topology, cards, segment_receipts, completion, adaptive_fallback, overwrite=overwrite
        )

    def _choose_route(self, paper: _SourcePaper, *, force_segment: bool, comparison_mode: bool) -> _ChosenRoute:
        """Resolve the model's capacity, decide the route and write capacity_route.json and
        source_manifest.json; a route the router cannot decide stops the run."""
        manifest = paper.manifest
        profile, profile_evidence = _resolve_capacity_profile(self.workflow_config)
        rendered_source_character_estimate = len(_render_chunks(paper.records))
        character_route_triggered = (
            rendered_source_character_estimate > INPUT_MAX_CHARS
        )
        if profile is not None:
            decision = route_document(
                manifest,
                profile,
                force_segment=force_segment,
                comparison_mode=comparison_mode,
            )
            decision_route = decision.route
            decision_evidence = decision.as_dict()
        else:
            decision_route = (
                CapacityRoute.SEGMENTED_LONG_DOCUMENT
                if character_route_triggered or force_segment
                else CapacityRoute.LEGACY_SINGLE_PASS
            )
            decision_evidence = {
                "route": decision_route.value,
                "profile_id": None,
                "estimated_input_tokens": sum(
                    int(row["estimated_tokens"]) for row in manifest["chunks"]
                ),
                "safe_context_tokens": None,
                "reserved_tokens": None,
                "available_input_tokens": None,
                "reasons": [
                    (
                        "DOCUMENT_SIZE_ROUTE_SIGNAL"
                        if character_route_triggered
                        else (
                            "EXPLICIT_A_COMPARISON_FORCE_SEGMENT"
                            if force_segment
                            else "PROVIDER_MANAGED_SINGLE_PASS_WITH_LENGTH_HANDOFF"
                        )
                    )
                ],
                "force_segment_comparison": force_segment and comparison_mode,
                "product_hard_limit_added": False,
            }
        route_evidence = {
            "schema_version": "DesktopLongDocumentCapacityRoute-v1",
            "adapter_profile_revision": ADAPTER_PROFILE_REVISION,
            "profile": profile_evidence,
            "decision": decision_evidence,
            "source_manifest_hash": manifest["source_manifest_hash"],
            "source_chunk_count": len(paper.records),
            "legacy_input_character_limit": INPUT_MAX_CHARS,
            "legacy_input_limit_role": "SEGMENTATION_ROUTE_SIGNAL_NOT_TERMINAL_LIMIT",
            "rendered_source_character_estimate": rendered_source_character_estimate,
            "comparison_mode": comparison_mode,
            "force_segment": force_segment,
        }
        _atomic_json(self.evidence_root / "capacity_route.json", route_evidence)
        _atomic_json(self.evidence_root / "source_manifest.json", manifest)
        if decision_route is CapacityRoute.BLOCKED_ROUTE_UNCERTAIN:
            raise RuntimeError(
                "Capabilities_SEGMENT_CAPACITY_BLOCKED:"
                + ",".join(str(value) for value in decision_evidence["reasons"])
            )
        return _ChosenRoute(profile, profile_evidence, decision_route, character_route_triggered,
                            rendered_source_character_estimate, route_evidence)

    def _recorded_fallback(self, fallback_identity: dict[str, Any],
                           prior_truncation: DistillResult | None) -> dict[str, Any] | None:
        """The hand-over to segments, if there is one: read back from an earlier run of this input, or
        recorded now when the caller passes the truncated result of its own pass."""
        adaptive_fallback: dict[str, Any] | None = None
        fallback_path = self.evidence_root / 'adaptive_segment_fallback.json'
        if fallback_path.is_file():
            saved = json.loads(fallback_path.read_text('utf8'))
            if saved.get('input_identity') != fallback_identity:
                raise RuntimeError('Capabilities_SEGMENT_FALLBACK_REPLAY_IDENTITY_CONFLICT')
            adaptive_fallback = saved
        if prior_truncation is not None:
            if not _is_output_truncation(prior_truncation):
                raise ValueError('Capabilities_SEGMENT_TRUNCATION_HANDOFF_INVALID')
            adaptive_fallback = {'schema_version': 'DesktopAdaptiveSegmentFallback-v1',
                'trigger':'SEGMENT_OUTPUT_TRUNCATION', 'input_identity':fallback_identity,
                'additional_single_pass_retry_performed':False}
            _atomic_json(fallback_path, adaptive_fallback)
        return adaptive_fallback

    def _single_pass(
        self,
        paper: _SourcePaper,
        route: _ChosenRoute,
        fallback_identity: dict[str, Any],
        legacy_distill: Callable[..., DistillResult],
        *,
        target: str,
        overwrite: bool,
    ) -> tuple[DistillResult | None, dict[str, Any] | None]:
        """The paper in one pass: the card already written for this input and model, or one call of the
        card distiller. Returns (result, None), or (None, the recorded hand-over) when the output limit
        cut the pass off."""
        frontmatter = paper.frontmatter
        card_path = paper.card_path()
        summary_path = self.evidence_root / "segmented_distill_summary.json"
        final_binding = {
            "source_manifest_hash": paper.manifest["source_manifest_hash"],
            "clean_sha256": _file_sha256(paper.cleanmd),
            "profile_hash": _sha256(route.profile_evidence),
        }
        if card_path.is_file() and not overwrite:
            expected_model = route.profile_evidence["model_name"]
            if summary_path.is_file():
                prior_summary = json.loads(summary_path.read_text(encoding="utf-8"))
                if "final_binding" in prior_summary:
                    if (prior_summary["final_binding"] != final_binding
                            or prior_summary.get("final_card_sha256") != _file_sha256(card_path)
                            or not prior_summary.get("final_card_model")):
                        raise RuntimeError("Capabilities_SEGMENT_FINAL_REPLAY_IDENTITY_CONFLICT")
                    # A provider may echo an alias. Accept only the exact
                    # previously completed output bound to this input/profile.
                    expected_model = prior_summary["final_card_model"]
            replay_card, self_check = _validate_replay_card(
                card_path,
                source_frontmatter=frontmatter,
                expected_model=expected_model,
            )
            self.last_metrics = {
                **route.evidence,
                "route": route.decision.value,
                "segment_count": 1,
                "core_short_path_unchanged": True,
                "recovered_existing_final_card": True,
                "final_card_sha256": _file_sha256(card_path),
                "final_card_model": replay_card["distill_model"],
                "final_binding": final_binding,
            }
            _atomic_json(
                self.evidence_root / "segmented_distill_summary.json",
                self.last_metrics,
            )
            return DistillResult(
                status="completed",
                paper_id=frontmatter["paper_id"],
                card_path=str(card_path),
                distill_model=str(replay_card["distill_model"]),
                distilled_at=str(replay_card["distilled_at"]),
                chunk_count=len(paper.records),
                self_check=self_check,
            ), None
        result = legacy_distill(
            paper.folder, **_legacy_kwargs(legacy_distill, route.profile, target=target, overwrite=overwrite)
        )
        error_text = f"{result.error_type or ''} {result.error_message or ''}"
        direct_segment_handoff = "segment_handoff" in error_text.lower()
        length_retry_exhausted = _is_output_truncation(result)
        if not length_retry_exhausted:
            self.last_metrics = {
                **route.evidence,
                "route": route.decision.value,
                "segment_count": 1,
                "core_short_path_unchanged": True,
                "recovered_existing_final_card": False,
            }
            if result.status == "completed" and result.card_path:
                self.last_metrics.update(
                    final_card_sha256=_file_sha256(Path(result.card_path)),
                    final_card_model=result.distill_model,
                    final_binding=final_binding,
                )
            _atomic_json(
                self.evidence_root / "segmented_distill_summary.json",
                self.last_metrics,
            )
            return result, None
        adaptive_fallback = {
            "schema_version": "DesktopAdaptiveSegmentFallback-v1",
            "input_identity": fallback_identity,
            "trigger": (
                "OUTPUT_TRUNCATION_DIRECT_SEGMENT_HANDOFF"
                if direct_segment_handoff
                else "OUTPUT_TRUNCATION_RETRY_EXHAUSTED"
            ),
            "legacy_result_status": result.status,
            "legacy_error_type": result.error_type,
            "original_capacity_route": route.decision.value,
            "effective_route": "SEGMENTED_AFTER_OUTPUT_TRUNCATION",
            "token_limits_changed": False,
            "additional_single_pass_retry_performed": False,
            "raw_error_message_persisted": False,
        }
        _atomic_json(
            self.evidence_root / "adaptive_segment_fallback.json",
            adaptive_fallback,
        )
        return None, adaptive_fallback

    def _segment_topology(
        self,
        paper: _SourcePaper,
        route: _ChosenRoute,
        adaptive_fallback: dict[str, Any] | None,
        *,
        comparison_mode: bool,
        force_segment: bool,
    ) -> dict[str, Any]:
        manifest = paper.manifest
        profile = route.profile
        topology_core_limit = (
            profile.segment_core_token_limit
            if profile is not None
            else (
                INPUT_MAX_CHARS
                if route.by_size
                else max(
                    1,
                    math.ceil(
                        sum(
                            int(chunk["estimated_tokens"])
                            for chunk in manifest["chunks"]
                        )
                        / 2
                    ),
                )
            )
        )
        if comparison_mode and force_segment and len(manifest["chunks"]) > 1:
            # A forced comparison must really split even when the model could take the whole document; product
            # runs never take this branch, so it sets no limit there.
            topology_core_limit = min(
                topology_core_limit,
                max(int(chunk["estimated_tokens"]) for chunk in manifest["chunks"]),
            )
        serialized_limit = min(INPUT_MAX_CHARS, topology_core_limit)
        if adaptive_fallback is not None:
            # A truncation handoff must reduce real input, even for models whose
            # advertised context could hold the entire document in one call.
            serialized_limit = min(serialized_limit, max(1, route.rendered_characters // 2))
        topology = _executable_topology(paper.records, manifest,
            min(topology_core_limit, serialized_limit), serialized_limit)
        _atomic_json(self.evidence_root / "topology.json", topology)
        return topology

    def _distill_segments(
        self,
        paper: _SourcePaper,
        profile: CapacityProfile | None,
        topology: dict[str, Any],
        legacy_distill: Callable[..., DistillResult],
        *,
        target: str,
    ) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
        """Distill every segment in order and admit each one to the completion ledger; the segment
        cards, their receipts and the ledger's final state (written to segment_completion_ledger.json).
        A segment still missing at the end stops the run."""
        validator = SegmentShardValidator(paper.manifest, topology)
        ledger = SegmentCompletionLedger(
            topology,
            max_attempts_per_segment=2,
            max_total_calls=max(1, len(topology["segments"]) * 2),
        )
        cards = []
        segment_receipts = []
        from memorive.platform.progress import scope
        with scope('CARD_SEGMENTS', [v['segment_id'] for v in topology['segments']] if self._split_depth == 0 and len(topology['segments']) > 1 else []) as node_units:
            for segment in topology["segments"]:
                card_path, receipt = self._distill_segment(
                    paper, profile, topology, segment, legacy_distill, target=target
                )
                card_bytes = card_path.read_bytes()
                if hashlib.sha256(card_bytes).hexdigest().upper() != receipt.get("card_sha256"):
                    raise RuntimeError(f"Capabilities_SEGMENT_REPLAY_CONFLICT:{segment['segment_id']}")
                card_text = card_bytes.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
                parts = split_front_matter(card_text)
                card = yaml.safe_load(parts[1]) if parts is not None else None
                if not isinstance(card, dict):
                    raise RuntimeError(f"Capabilities_SEGMENT_CARD_FRONTMATTER_INVALID:{card_path}")
                _admit_segment(validator, ledger, paper.manifest, topology, segment, receipt)
                cards.append(card)
                segment_receipts.append(receipt)
                node_units.complete(segment["segment_id"])

        completion = ledger.snapshot()
        _atomic_json(self.evidence_root / "segment_completion_ledger.json", completion)
        if completion["recovery_state"] != "completed" or completion["missing_segment_ids"]:
            raise RuntimeError("Capabilities_SEGMENT_COMPLETION_BARRIER_NOT_CLOSED")
        return cards, segment_receipts, completion

    def _distill_segment(
        self,
        paper: _SourcePaper,
        profile: CapacityProfile | None,
        topology: dict[str, Any],
        segment: Mapping[str, Any],
        legacy_distill: Callable[..., DistillResult],
        *,
        target: str,
    ) -> tuple[Path, dict[str, Any]]:
        """One segment: write its CleanMD and chunks into its own folder, then read back the card its
        receipt binds, or distill it (splitting it further when the output limit cuts it off) and
        write the receipt. Returns the card's path and the receipt."""
        manifest = paper.manifest
        sequence = int(segment["sequence_index"])
        segment_root = self.evidence_root / "segments" / f"{sequence:03d}_{segment['segment_id']}"
        paper_root = segment_root / "paper"
        paper_root.mkdir(parents=True, exist_ok=True)
        segment_rows = _segment_records(paper.records, manifest, segment)
        segment_clean = paper_root / paper.cleanmd.name
        segment_chunks = paper_root / paper.chunks_path.name
        _atomic_text(segment_clean, paper.cleanmd.read_text(encoding="utf-8"))
        _atomic_text(
            segment_chunks,
            "".join(
                json.dumps(row, ensure_ascii=False, allow_nan=False, sort_keys=True) + "\n"
                for row in segment_rows
            ),
        )
        input_identity = {
            "source_manifest_hash": manifest["source_manifest_hash"],
            "topology_hash": topology["topology_hash"],
            "segment_id": segment["segment_id"],
            "execution_profile_hash": _sha256(self.workflow_config["nodes"]["03_CARD_DISTILL"]),
            "clean_sha256": _file_sha256(segment_clean),
            "chunks_sha256": _file_sha256(segment_chunks),
        }
        receipt_path = segment_root / "segment_receipt.json"
        existing_cards = sorted(paper_root.glob("[[]Card[]]*.md"))
        if receipt_path.is_file() and len(existing_cards) == 1:
            receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
            if receipt.get("input_identity") != input_identity:
                raise RuntimeError(f"Capabilities_SEGMENT_REPLAY_CONFLICT:{segment['segment_id']}")
            return existing_cards[0], receipt
        if existing_cards or receipt_path.exists():
            raise RuntimeError(f"Capabilities_SEGMENT_PARTIAL_REPLAY_STATE:{segment['segment_id']}")
        segment_kwargs = _legacy_kwargs(legacy_distill, profile, target=target, overwrite=False)
        child_root = segment_root/'subsegments'
        if (child_root/'adaptive_segment_fallback.json').is_file():
            result = CoreSegmentedDistiller(workflow_config=self.workflow_config,
                evidence_root=child_root, _split_depth=self._split_depth+1).distill(
                    paper_root, target=target, legacy_distill=legacy_distill)
        else:
            result = legacy_distill(paper_root, **segment_kwargs)
        if _is_output_truncation(result):
            if self._split_depth >= topology['max_split_depth']:
                raise RuntimeError('Capabilities_SEGMENT_CAPACITY_UNRESOLVED:MAX_SPLIT_DEPTH')
            # Reuse this adapter on the failed segment only. The prior
            # response becomes its persisted handoff; never send that
            # unchanged segment again before dividing it.
            child = CoreSegmentedDistiller(workflow_config=self.workflow_config,
                evidence_root=child_root, _split_depth=self._split_depth+1)
            result = child.distill(paper_root, target=target,
                legacy_distill=legacy_distill, _prior_truncation=result)
        if result.status != "completed" or not result.card_path:
            raise RuntimeError(
                f"Capabilities_SEGMENT_Core_DISTILL_FAILED:{segment['segment_id']}:{result.error_type}:{result.error_message}"
            )
        card_path = Path(result.card_path)
        receipt = {
            "schema_version": "DesktopLongDocumentSegmentReceipt-v1",
            "input_identity": input_identity,
            "card_sha256": _file_sha256(card_path),
            "distill_model": result.distill_model,
            "chunk_ids": [row["chunk_id"] for row in segment_rows],
            "producer": "Core_EVIDENCE_EXTRACTION_DISTILL_REUSED",
        }
        _atomic_json(receipt_path, receipt)
        return card_path, receipt

    def _assemble_card(
        self,
        paper: _SourcePaper,
        route: _ChosenRoute,
        topology: dict[str, Any],
        cards: list[dict[str, Any]],
        segment_receipts: list[dict[str, Any]],
        completion: dict[str, Any],
        adaptive_fallback: dict[str, Any] | None,
        *,
        overwrite: bool,
    ) -> DistillResult:
        """Merge the segment cards into the paper's card (or check the one already written against
        them), write card_assembly.json and the run summary, and return the result."""
        frontmatter = paper.frontmatter
        final_card, aggregation = _aggregate_cards(cards)
        card_path = paper.card_path()
        recovered_existing_final_card = False
        if card_path.is_file() and not overwrite:
            replay_card, self_check = _validate_replay_card(
                card_path,
                source_frontmatter=frontmatter,
                # Reconstructed from exact, profile-bound segment receipts.
                # Provider echoes may differ from the requested model ID.
                expected_model=str(final_card["distill_model"]),
            )
            if _semantic_card_projection(replay_card) != _semantic_card_projection(final_card):
                raise RuntimeError("Capabilities_SEGMENT_FINAL_REPLAY_CONTENT_CONFLICT")
            final_card = replay_card
            recovered_existing_final_card = True
        else:
            write_card(card_path, final_card, overwrite=overwrite)
            card_lang = detect_card_lang([final_card.get(field) for field in CONTENT_FIELDS])
            self_check = _self_check(final_card, card_lang)
        assembly = {
            "schema_version": "DesktopLongDocumentCoreCardAssembly-v1",
            "adapter_profile_revision": ADAPTER_PROFILE_REVISION,
            "source_manifest_hash": paper.manifest["source_manifest_hash"],
            "topology_hash": topology["topology_hash"],
            "completion_ledger_hash": completion["content_hash"],
            "segment_card_sha256s": [receipt["card_sha256"] for receipt in segment_receipts],
            "final_card_sha256": _file_sha256(card_path),
            **aggregation,
        }
        _atomic_json(self.evidence_root / "card_assembly.json", assembly)
        if route.by_size:
            effective_route = "SEGMENTED_BY_DOCUMENT_SIZE_ROUTE_SIGNAL"
        elif adaptive_fallback is not None:
            effective_route = "SEGMENTED_AFTER_OUTPUT_TRUNCATION"
        else:
            effective_route = route.decision.value
        self.last_metrics = {
            **route.evidence,
            "route": effective_route,
            "segment_count": len(topology["segments"]),
            "core_short_path_unchanged": False,
            "completion_state": completion["recovery_state"],
            "recovered_existing_final_card": recovered_existing_final_card,
            "assembly": assembly,
        }
        if adaptive_fallback is not None:
            self.last_metrics["adaptive_fallback"] = adaptive_fallback
        _atomic_json(self.evidence_root / "segmented_distill_summary.json", self.last_metrics)
        return DistillResult(
            status="completed",
            paper_id=frontmatter["paper_id"],
            card_path=str(card_path),
            distill_model=final_card["distill_model"],
            distilled_at=str(final_card["distilled_at"]),
            chunk_count=len(paper.records),
            self_check=self_check,
        )



__all__ = [
    "ADAPTER_PROFILE_REVISION",
    "ESTIMATOR_REVISION",
    "CoreSegmentedDistiller",
]

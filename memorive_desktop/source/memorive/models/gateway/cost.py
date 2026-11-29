"""Records each ModelGateway call's cost in the runtime log (accounting kernel when a price catalog is
configured). Missing date, region, alias or cache evidence gives NOT_ASSESSED, never a guessed zero
or cost.
"""
from __future__ import annotations

import warnings
from pathlib import Path

from memorive.platform.logs import log_accounting

from memorive.models.gateway.accounting import AccountingEnvelope, AccountingKernel, PriceCatalog, PriceQuery, UsageObservation
from memorive.models.gateway.accounting.contracts import legacy_float


class CostManager:
    def __init__(self, config):
        self.config = config
        catalog_path = getattr(config, "price_catalog_path", None)
        self.kernel = (
            AccountingKernel(PriceCatalog.load(catalog_path))
            if catalog_path is not None
            else None
        )

    def record(self, task_type: str, result: dict, slot, prompt_version, *, cache_hit: bool, retries: int = 0) -> dict:
        runtime_log_task, backend = _map_task_type(task_type)
        model_id = (result.get("model") if isinstance(result, dict) else None) or slot.model_id or "unknown"

        usage_raw = result.get("usage") if isinstance(result, dict) else None
        tokens = _map_tokens(usage_raw)
        envelope = self._observe(result if isinstance(result, dict) else {}, slot, model_id, usage_raw)
        envelope_payload = envelope.as_dict()
        est_cost = None
        if envelope.accounting_status in {"EXACT_FROM_REPORTED_USAGE", "CONSERVATIVE_QUOTE"}:
            est_cost = {
                "value": legacy_float(envelope.local_estimate),
                "currency": envelope.currency,
            }

        from memorive.models.gateway.cache_metrics import cache_metrics
        context = {"prompt_cache_metrics": cache_metrics(usage_raw, duration_ms=result.get("duration_ms"))}
        if backend:
            context["backend"] = backend
        context["pricing_status"] = self.config.pricing_status()
        context["accounting_status"] = envelope.accounting_status
        context["accounting_envelope"] = envelope_payload
        context["legacy_est_cost_projection"] = "BINARY_FLOAT_COMPATIBILITY_ONLY" if est_cost else "NOT_NUMERIC"
        if isinstance(result, dict):
            if result.get("thinking") is not None:
                context["thinking"] = result["thinking"]
            if result.get("effort") is not None:
                context["effort"] = result["effort"]
            if result.get("max_tokens") is not None:
                context["max_tokens"] = result["max_tokens"]

        try:
            log_accounting(
                runtime_log_task, model_id,
                prompt_version=prompt_version,
                tokens=tokens,
                est_cost=est_cost,
                quota_account=slot.api_key_env,
                retries=retries,
                cache_hit=cache_hit,
                context=context or None,
            )
        except Exception as exc:   # a failed cost record does not fail the call; warn and mark the result
            warnings.warn(f"RUNTIME_LOG 记账写入失败 (不影响本次调用结果): {exc!r}", stacklevel=2)
            if isinstance(result, dict):
                result["_accounting_error"] = repr(exc)
        return result

    def _observe(self, result, slot, returned_model, usage_raw):
        requested_model = getattr(slot, "model_id", None) or "unknown"
        profile_id = getattr(slot, "price_profile_id", None)
        profile_revision = getattr(slot, "price_profile_revision", None)
        if self.kernel is not None and (not profile_id or not profile_revision):
            inferred = self.kernel.catalog.profile_ref_for_model(returned_model)
            if inferred:
                profile_id, profile_revision = inferred
        observed_at = result.get("accounting_observed_at")
        region = result.get("accounting_region")
        alias_ref = result.get("model_alias_binding_ref")
        missing = [
            name
            for name, value in (
                ("ACCOUNTING_KERNEL_UNAVAILABLE", self.kernel),
                ("PRICE_PROFILE_ID_MISSING", profile_id),
                ("PRICE_PROFILE_REVISION_MISSING", profile_revision),
                ("OBSERVED_AT_MISSING", observed_at),
                ("REGION_MISSING", region),
                ("MODEL_ALIAS_BINDING_REF_MISSING", alias_ref),
            )
            if not value
        ]
        includes_cache = result.get("input_includes_cache")
        if not isinstance(includes_cache, bool):
            from memorive.models.gateway.prompt_cache import cache_usage

            fields = usage_raw or {}
            prompt_details = fields.get("prompt_tokens_details") or {}
            reported = cache_usage(fields)
            # Older provider fields also require an explicit basis before their counts are interpreted.
            if (any(reported["evidence_fields"].values()) or reported["write_tokens"]
                    or fields.get("cache_read_tokens") or prompt_details.get("cache_creation_tokens")
                    or prompt_details.get("cached_tokens") or fields.get("cache_read_input_tokens")
                    or fields.get("cache_write_input_tokens")):
                missing.append("INPUT_CACHE_INCLUSION_SEMANTICS_MISSING")
        usage = None
        if not missing:
            usage = UsageObservation.from_provider_usage(
                usage_raw,
                input_includes_cache=includes_cache if isinstance(includes_cache, bool) else True,
                source_evidence_ref=result.get("usage_evidence_ref"),
            )
            query = PriceQuery(
                price_profile_id=profile_id,
                price_profile_revision=profile_revision,
                requested_model=requested_model,
                returned_model=returned_model,
                model_alias_binding_ref=alias_ref,
                observed_at=observed_at,
                region=region,
                currency="CNY",
                service_tier=result.get("service_tier", "standard"),
                context_tokens=int(result.get("context_tokens", 0)),
            )
            return self.kernel.observe(
                query,
                usage,
                evidence_refs=tuple(filter(None, (result.get("usage_evidence_ref"), alias_ref))),
            )
        return AccountingEnvelope(
            stage="OBSERVED",
            accounting_status="NOT_ASSESSED",
            currency=None,
            local_estimate=None,
            breakdown=(),
            identity={
                "requested_model": requested_model,
                "returned_model": returned_model,
                "model_alias_binding_ref": alias_ref,
            },
            usage=None,
            price_binding=None,
            unavailable_reasons=tuple(sorted(set(missing))),
        )


def _map_task_type(task_type: str):
    """A gateway slot name as the cost record's task_type and backend: embed_cloud and embed_local
    are both task_type embed, with backend cloud or local."""
    if task_type in ("embed_cloud", "embed_local"):
        return "embed", task_type.split("_", 1)[1]
    return task_type, None


def _map_tokens(usage):
    if not usage:
        return None
    details = usage.get("completion_tokens_details") or {}
    return {
        "prompt": usage.get("prompt_tokens", 0),
        "completion": usage.get("completion_tokens", 0),
        "reasoning": details.get("reasoning_tokens", 0),   # part of completion, not added to it
        "total": usage.get("total_tokens", 0),             # as the provider counts it
    }

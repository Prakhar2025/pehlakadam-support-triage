"""Measured token accounting and cost-per-1,000-messages projections."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict

from pehlakadam_triage.policy import ModelPricing, PricingConfig

UsageStage = Literal["classify_batch", "classify_repair", "draft", "draft_repair"]


class CallUsage(BaseModel):
    """Token and latency telemetry recorded for a single LLM call."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    stage: UsageStage
    items_processed: int
    input_tokens: int
    output_tokens: int
    latency_ms: float


class StageCostBreakdown(BaseModel):
    """Aggregated token and monetary breakdown for a pipeline slice."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    calls: int
    input_tokens: int
    output_tokens: int
    cost_usd: float
    cost_inr: float


class CostReport(BaseModel):
    """Full measured unit-economics report scaled to 1,000 messages."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_id: str
    draft_model_id: str
    usd_to_inr: float
    input_price_per_1m_usd: float
    output_price_per_1m_usd: float
    draft_input_price_per_1m_usd: float
    draft_output_price_per_1m_usd: float
    dataset_messages: int
    unique_messages_sent: int
    cache_hits: int
    classification: StageCostBreakdown
    drafting: StageCostBreakdown
    total: StageCostBreakdown
    classification_per_1000_usd: float
    classification_per_1000_inr: float
    projected_naive_1by1_classify_per_1000_usd: float
    projected_naive_1by1_classify_per_1000_inr: float
    projected_full_classify_plus_draft_per_1000_usd: float
    projected_full_classify_plus_draft_per_1000_inr: float


def resolve_model_pricing(model_id: str, pricing: PricingConfig) -> ModelPricing:
    """Fetch pricing entry for model_id, raising a clear error if unknown."""
    if model_id in pricing.models:
        return pricing.models[model_id]
    raise ValueError(
        f"No pricing defined for model '{model_id}' in policy_config.json. "
        f"Available: {sorted(pricing.models)}"
    )


def compute_cost_usd(input_tokens: int, output_tokens: int, model_pricing: ModelPricing) -> float:
    """Compute exact USD cost from token counts and per-1M pricing."""
    return (input_tokens / 1_000_000.0) * model_pricing.input_per_1m_usd + (
        output_tokens / 1_000_000.0
    ) * model_pricing.output_per_1m_usd


def build_cost_report(
    *,
    model_id: str,
    draft_model_id: str | None = None,
    dataset_messages: int,
    unique_messages_sent: int,
    cache_hits: int,
    usages: list[CallUsage],
    pricing: PricingConfig,
    system_prompt_tokens_estimate: int,
    usd_to_inr_override: float | None = None,
) -> CostReport:
    """Aggregate exact measured telemetry and project per-1,000-message unit economics."""
    if dataset_messages <= 0:
        raise ValueError("dataset_messages must be positive")
    effective_draft_model = draft_model_id or model_id
    cls_pricing = resolve_model_pricing(model_id, pricing)
    drf_pricing = resolve_model_pricing(effective_draft_model, pricing)
    fx = usd_to_inr_override or pricing.usd_to_inr

    cls_usages = [u for u in usages if u.stage in ("classify_batch", "classify_repair")]
    drf_usages = [u for u in usages if u.stage in ("draft", "draft_repair")]

    def _summarize(
        items: list[CallUsage], item_pricing: ModelPricing
    ) -> tuple[StageCostBreakdown, float]:
        in_tok = sum(u.input_tokens for u in items)
        out_tok = sum(u.output_tokens for u in items)
        usd = compute_cost_usd(in_tok, out_tok, item_pricing)
        return (
            StageCostBreakdown(
                calls=len(items),
                input_tokens=in_tok,
                output_tokens=out_tok,
                cost_usd=round(usd, 8),
                cost_inr=round(usd * fx, 6),
            ),
            usd,
        )

    cls_cost, cls_raw_usd = _summarize(cls_usages, cls_pricing)
    drf_cost, drf_raw_usd = _summarize(drf_usages, drf_pricing)
    total_raw_usd = cls_raw_usd + drf_raw_usd
    total_cost = StageCostBreakdown(
        calls=cls_cost.calls + drf_cost.calls,
        input_tokens=cls_cost.input_tokens + drf_cost.input_tokens,
        output_tokens=cls_cost.output_tokens + drf_cost.output_tokens,
        cost_usd=round(total_raw_usd, 8),
        cost_inr=round(total_raw_usd * fx, 6),
    )

    scale = 1000.0 / float(dataset_messages)
    cls_per_1k_usd = cls_raw_usd * scale
    cls_per_1k_inr = cls_per_1k_usd * fx

    # Naive 1-by-1 baseline pays system prompt once per message (1,000 times per 1k messages).
    batch_calls = max(len(cls_usages), 1)
    variable_in_per_msg = max(
        0.0,
        (cls_cost.input_tokens - batch_calls * system_prompt_tokens_estimate)
        / max(unique_messages_sent, 1),
    )
    out_per_msg = cls_cost.output_tokens / max(unique_messages_sent, 1)
    naive_in_1k = round(1000 * (system_prompt_tokens_estimate + variable_in_per_msg))
    naive_out_1k = round(1000 * out_per_msg)
    naive_1k_usd = compute_cost_usd(naive_in_1k, naive_out_1k, cls_pricing)

    # Full pipeline projection: classify all 1,000 + draft 1,000 replies at measured per-draft cost.
    drafted_count = max(sum(u.items_processed for u in drf_usages if u.stage == "draft"), 1)
    draft_per_msg_usd = drf_raw_usd / drafted_count
    full_1k_usd = cls_per_1k_usd + (draft_per_msg_usd * 1000.0)

    return CostReport(
        model_id=model_id,
        draft_model_id=effective_draft_model,
        usd_to_inr=fx,
        input_price_per_1m_usd=cls_pricing.input_per_1m_usd,
        output_price_per_1m_usd=cls_pricing.output_per_1m_usd,
        draft_input_price_per_1m_usd=drf_pricing.input_per_1m_usd,
        draft_output_price_per_1m_usd=drf_pricing.output_per_1m_usd,
        dataset_messages=dataset_messages,
        unique_messages_sent=unique_messages_sent,
        cache_hits=cache_hits,
        classification=cls_cost,
        drafting=drf_cost,
        total=total_cost,
        classification_per_1000_usd=round(cls_per_1k_usd, 8),
        classification_per_1000_inr=round(cls_per_1k_inr, 6),
        projected_naive_1by1_classify_per_1000_usd=round(naive_1k_usd, 8),
        projected_naive_1by1_classify_per_1000_inr=round(naive_1k_usd * fx, 6),
        projected_full_classify_plus_draft_per_1000_usd=round(full_1k_usd, 8),
        projected_full_classify_plus_draft_per_1000_inr=round(full_1k_usd * fx, 6),
    )

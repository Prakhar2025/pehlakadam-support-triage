"""Core inbox triage pipeline: batched classification, repair, and guardrailed drafting."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict

from pehlakadam_triage.cost import CallUsage, CostReport, build_cost_report
from pehlakadam_triage.guard import GuardrailReport, validate_reply
from pehlakadam_triage.llm import LLMClient, LLMError, LLMParseError, extract_json_object
from pehlakadam_triage.policy import (
    MessageRecord,
    PolicyConfig,
    build_classifier_system_prompt,
    build_drafter_system_prompt,
    detect_language,
    normalize_for_cache,
)


class PipelineError(RuntimeError):
    """Raised when classification or drafting fails unrecoverably."""


class ClassifiedMessage(BaseModel):
    """Single classified message paired with its input metadata."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    message_id: str
    received_at: str
    message: str
    intent: str
    language: str
    from_cache: bool


class DraftedReply(BaseModel):
    """Policy-verified draft reply paired with its deterministic guardrail report."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    message_id: str
    intent: str
    customer_message: str
    draft_reply: str
    attempts: int
    guardrail: GuardrailReport


class PipelineResult(BaseModel):
    """Complete output from running the end-to-end support triage pipeline."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: str
    model_id: str
    draft_provider: str
    draft_model_id: str
    batch_size: int
    cache_enabled: bool
    classifications: tuple[ClassifiedMessage, ...]
    drafts: tuple[DraftedReply, ...]
    usages: tuple[CallUsage, ...]
    cost_report: CostReport
    intent_counts: dict[str, int]
    repair_calls: int


def _chunked(items: list[MessageRecord], size: int) -> list[list[MessageRecord]]:
    if size <= 0:
        raise ValueError("batch_size must be positive")
    return [items[i : i + size] for i in range(0, len(items), size)]


def _parse_batch_payload(
    raw_text: str,
    expected_ids: set[str],
    config: PolicyConfig,
) -> dict[str, str]:
    """Validate model JSON response against expected IDs and allowed intents."""
    data = extract_json_object(raw_text)
    raw_items: Any = data.get("items")
    if not isinstance(raw_items, list):
        raise LLMParseError("Model JSON missing 'items' list")

    parsed: dict[str, str] = {}
    for entry in raw_items:
        if not isinstance(entry, dict):
            continue
        mid = str(entry.get("message_id", "")).strip()
        intent = str(entry.get("intent", "")).strip()
        if mid in expected_ids and config.is_valid_intent(intent) and mid not in parsed:
            parsed[mid] = intent
    return parsed


def _classify_single_repair(
    record: MessageRecord,
    system_prompt: str,
    config: PolicyConfig,
    client: LLMClient,
) -> tuple[str, CallUsage]:
    """Recover a single message whose batch entry was missing or invalid."""
    user_payload = json.dumps(
        {"messages": [{"message_id": record.message_id, "text": record.message}]},
        ensure_ascii=True,
    )
    resp = client.complete(system_prompt, user_payload, max_tokens=160, temperature=0.0)
    usage = CallUsage(
        stage="classify_repair",
        items_processed=1,
        input_tokens=resp.input_tokens,
        output_tokens=resp.output_tokens,
        latency_ms=resp.latency_ms,
    )
    parsed = _parse_batch_payload(resp.text, {record.message_id}, config)
    intent = parsed.get(record.message_id)
    if not intent:
        raise PipelineError(
            f"Single-item repair failed for {record.message_id}: invalid or missing intent"
        )
    return intent, usage


def classify_messages(
    messages: list[MessageRecord],
    config: PolicyConfig,
    client: LLMClient,
    *,
    batch_size: int = 25,
    use_cache: bool = True,
) -> tuple[list[ClassifiedMessage], list[CallUsage], int, int]:
    """Classify every message in order using batching, optional dedup cache, and repair fallback."""
    if not messages:
        raise ValueError("Cannot classify an empty message list")

    system_prompt = build_classifier_system_prompt(config)
    usages: list[CallUsage] = []
    repair_calls = 0

    # Build deduplication map when enabled.
    work_items: list[MessageRecord] = []
    cache_key_by_id: dict[str, str] = {}
    rep_by_key: dict[str, MessageRecord] = {}
    for msg in messages:
        if not msg.message.strip():
            raise PipelineError(f"Message {msg.message_id} is empty or whitespace-only")
        if use_cache:
            key = normalize_for_cache(msg.message)
            cache_key_by_id[msg.message_id] = key
            if key not in rep_by_key:
                rep_by_key[key] = msg
                work_items.append(msg)
        else:
            work_items.append(msg)

    cache_hits = len(messages) - len(work_items)
    intent_by_rep_id: dict[str, str] = {}

    for batch in _chunked(work_items, batch_size):
        expected_ids = {m.message_id for m in batch}
        payload = json.dumps(
            {"messages": [{"message_id": m.message_id, "text": m.message} for m in batch]},
            ensure_ascii=True,
        )
        max_tokens = max(512, len(batch) * 48)
        parsed: dict[str, str] = {}
        try:
            resp = client.complete(system_prompt, payload, max_tokens=max_tokens, temperature=0.0)
            usages.append(
                CallUsage(
                    stage="classify_batch",
                    items_processed=len(batch),
                    input_tokens=resp.input_tokens,
                    output_tokens=resp.output_tokens,
                    latency_ms=resp.latency_ms,
                )
            )
            parsed = _parse_batch_payload(resp.text, expected_ids, config)
        except LLMParseError:
            parsed = {}

        intent_by_rep_id.update(parsed)
        missing = [m for m in batch if m.message_id not in parsed]
        for item in missing:
            repair_calls += 1
            repaired_intent, rep_usage = _classify_single_repair(
                item, system_prompt, config, client
            )
            usages.append(rep_usage)
            intent_by_rep_id[item.message_id] = repaired_intent

    results: list[ClassifiedMessage] = []
    for msg in messages:
        if use_cache:
            key = cache_key_by_id[msg.message_id]
            rep = rep_by_key[key]
            intent = intent_by_rep_id[rep.message_id]
            is_cached = msg.message_id != rep.message_id
        else:
            intent = intent_by_rep_id[msg.message_id]
            is_cached = False
        results.append(
            ClassifiedMessage(
                message_id=msg.message_id,
                received_at=msg.received_at,
                message=msg.message,
                intent=intent,
                language=detect_language(msg.message),
                from_cache=is_cached,
            )
        )

    return results, usages, cache_hits, repair_calls


def draft_selected_replies(
    classified: list[ClassifiedMessage],
    config: PolicyConfig,
    client: LLMClient,
    *,
    selected_ids: tuple[str, ...] | None = None,
    max_repair_attempts: int = 2,
) -> tuple[list[DraftedReply], list[CallUsage], int]:
    """Draft and deterministically validate replies for the configured sample messages."""
    by_id = {c.message_id: c for c in classified}
    target_ids = selected_ids or config.selected_reply_ids
    missing = [mid for mid in target_ids if mid not in by_id]
    if missing:
        raise PipelineError(f"Selected reply IDs missing from classified output: {missing}")

    system_prompt = build_drafter_system_prompt(config)
    usages: list[CallUsage] = []
    drafts: list[DraftedReply] = []
    repair_calls = 0

    for mid in target_ids:
        item = by_id[mid]
        intent_rule = config.reply_rules.per_intent[item.intent]
        lang: Literal["hinglish", "english"] = (
            "hinglish" if item.language == "hinglish" else "english"
        )
        if intent_rule.deterministic_templates and lang in intent_rule.deterministic_templates:
            template_reply = intent_rule.deterministic_templates[lang]
            report = validate_reply(
                intent=item.intent,
                customer_message=item.message,
                reply=template_reply,
                config=config,
            )
            if not report.passed:
                raise PipelineError(
                    f"Deterministic template for {mid} ({item.intent}) failed guardrails: "
                    f"{[v.detail for v in report.violations]}"
                )
            drafts.append(
                DraftedReply(
                    message_id=mid,
                    intent=item.intent,
                    customer_message=item.message,
                    draft_reply=template_reply,
                    attempts=1,
                    guardrail=report,
                )
            )
            continue

        base_payload: dict[str, Any] = {
            "message_id": item.message_id,
            "intent": item.intent,
            "target_language": item.language,
            "customer_message": item.message,
            "required_rule": config.reply_rules.per_intent[item.intent].rule_text,
        }
        feedback: list[str] = []
        last_reply: str = ""
        last_report: GuardrailReport | None = None

        for attempt in range(1, max_repair_attempts + 2):
            payload = dict(base_payload)
            stage: str = "draft" if attempt == 1 else "draft_repair"
            if feedback:
                repair_calls += 1
                payload["previous_draft"] = last_reply
                payload["previous_violations"] = feedback
                payload["fix_instruction"] = (
                    "Rewrite your previous_draft to fix EVERY item in previous_violations, "
                    "keeping under 60 words and matching target_language."
                )
            user_prompt = json.dumps(payload, ensure_ascii=True)
            try:
                resp = client.complete(system_prompt, user_prompt, max_tokens=220, temperature=0.0)
            except LLMError as exc:
                raise PipelineError(f"Drafting failed on {mid}: {exc}") from exc

            usages.append(
                CallUsage(
                    stage="draft" if stage == "draft" else "draft_repair",
                    items_processed=1,
                    input_tokens=resp.input_tokens,
                    output_tokens=resp.output_tokens,
                    latency_ms=resp.latency_ms,
                )
            )
            try:
                obj = extract_json_object(resp.text)
                reply_text = str(obj.get("draft_reply", "")).strip()
            except LLMParseError as exc:
                last_reply = resp.text.strip()
                feedback = [f"Return valid JSON with key 'draft_reply': {exc}"]
                continue

            last_reply = reply_text
            report = validate_reply(
                intent=item.intent,
                customer_message=item.message,
                reply=reply_text,
                config=config,
            )
            last_report = report
            if report.passed:
                drafts.append(
                    DraftedReply(
                        message_id=mid,
                        intent=item.intent,
                        customer_message=item.message,
                        draft_reply=reply_text,
                        attempts=attempt,
                        guardrail=report,
                    )
                )
                break
            feedback = [f"{v.rule}: {v.detail}" for v in report.violations]
        else:
            detail = feedback or (
                [v.detail for v in last_report.violations] if last_report else ["Unknown"]
            )
            raise PipelineError(
                f"Draft for {mid} ({item.intent}) failed guardrails after "
                f"{max_repair_attempts + 1} attempts: {detail}"
            )

    return drafts, usages, repair_calls


def run_pipeline(
    messages: list[MessageRecord],
    config: PolicyConfig,
    client: LLMClient,
    *,
    draft_client: LLMClient | None = None,
    batch_size: int = 25,
    use_cache: bool = True,
    usd_to_inr: float | None = None,
) -> PipelineResult:
    """Execute classification, selective policy-checked drafting, and cost accounting."""
    effective_draft_client = draft_client or client
    classified, cls_usages, cache_hits, cls_repairs = classify_messages(
        messages,
        config,
        client,
        batch_size=batch_size,
        use_cache=use_cache,
    )
    drafts, drf_usages, drf_repairs = draft_selected_replies(
        classified, config, effective_draft_client
    )
    all_usages = cls_usages + drf_usages

    # Approximate system prompt token count conservatively (~4 chars/token) strictly for the naive baseline row.
    sys_prompt_est = max(1, len(build_classifier_system_prompt(config)) // 4)
    cost_report = build_cost_report(
        model_id=client.model_id,
        draft_model_id=effective_draft_client.model_id,
        dataset_messages=len(messages),
        unique_messages_sent=len(messages) - cache_hits,
        cache_hits=cache_hits,
        usages=all_usages,
        pricing=config.pricing,
        system_prompt_tokens_estimate=sys_prompt_est,
        usd_to_inr_override=usd_to_inr,
    )

    counts = dict(sorted(Counter(c.intent for c in classified).items()))
    return PipelineResult(
        provider=client.provider,
        model_id=client.model_id,
        draft_provider=effective_draft_client.provider,
        draft_model_id=effective_draft_client.model_id,
        batch_size=batch_size,
        cache_enabled=use_cache,
        classifications=tuple(classified),
        drafts=tuple(drafts),
        usages=tuple(all_usages),
        cost_report=cost_report,
        intent_counts=counts,
        repair_calls=cls_repairs + drf_repairs,
    )

"""Hermetic unit tests for LLM JSON parsing, pipeline batching/repair, cost math, and exports."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from pehlakadam_triage.cost import build_cost_report
from pehlakadam_triage.export import export_sheet_csv, find_cluster_inconsistencies
from pehlakadam_triage.llm import (
    BudgetExceededError,
    GeminiClient,
    LLMError,
    LLMParseError,
    LLMResponse,
    extract_json_object,
)
from pehlakadam_triage.pipeline import PipelineError, run_pipeline
from pehlakadam_triage.policy import (
    Intent,
    MessageRecord,
    PolicyConfig,
    load_messages_csv,
    load_policy_config,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def _expected_intent_for_test(text: str) -> str:
    low = text.lower()
    if any(
        k in low for k in ("paisa kat", "payment failed", "payment pending", "transaction failed")
    ):
        return Intent.PAYMENT_FAILED
    if "refund" in low or "cancel my order" in low:
        return Intent.REFUND_REQUEST
    if "job" in low or "placement" in low or "internship" in low or "companies call" in low:
        return Intent.JOB_GUARANTEE_QUESTION
    if "certificate" in low:
        return Intent.CERTIFICATE_NOT_RECEIVED
    if any(k in low for k in ("otp", "login", "logout", "password", "user not found")):
        return Intent.LOGIN_ISSUE
    if any(k in low for k in ("locked", "videos", "audio", "khul nahi", "purchased course")):
        return Intent.COURSE_ACCESS
    if any(k in low for k in ("price", "discount", "emi", "mehenga")):
        return Intent.PRICE_QUESTION
    return Intent.STOP_MESSAGES


def _compliant_reply(intent: str, lang: str) -> str:
    if intent == Intent.PAYMENT_FAILED:
        if lang == "hinglish":
            return (
                "Pareshan mat hoiye. Failed payment ka paisa 5-7 working days me auto-reverse ho "
                "jata hai. Kripya apni UPI transaction ID share karein."
            )
        return (
            "Your debited amount will auto-reverse within 5-7 working days. "
            "Please share your UPI transaction ID so we can track this."
        )
    if intent == Intent.REFUND_REQUEST:
        return (
            "Aapko 7 days ke andar full refund mil sakta hai agar 30% se kam course dekha hai; "
            "varna hum aapko doosra course switch de sakte hain."
        )
    if intent == Intent.CERTIFICATE_NOT_RECEIVED:
        return (
            "Final test pass karne ke 24 hours me certificate mil jata hai; "
            "name correction me 48 hours lagte hain."
        )
    if intent == Intent.LOGIN_ISSUE:
        return "OTP ke liye app update karke dubara try karein aur apna registered number check karein."
    if intent == Intent.COURSE_ACCESS:
        return (
            "Please sign out, restart the app, and refresh your My Courses tab so the module "
            "syncs with your payment."
        )
    if intent == Intent.PRICE_QUESTION:
        if lang == "hinglish":
            return (
                "Standard courses Rs 249 ke hain aur Data Analytics Pro Rs 1,499 ka hai. "
                "Abhi koi discount code ya EMI option nahi hai."
            )
        return (
            "Each course is Rs 249 and Data Analytics Pro is Rs 1,499. "
            "No discount codes or EMI options are available right now."
        )
    if intent == Intent.JOB_GUARANTEE_QUESTION:
        return (
            "We never promise a job or placement calls. Our courses build practical skills, "
            "hands-on practice, and provide a certificate."
        )
    return "Aapko messages se unsubscribe kar diya gaya hai."


class FakeLLMClient:
    """Deterministic fake client supporting simulated malformed batches and bad initial drafts."""

    def __init__(
        self,
        *,
        model_id: str = "us.amazon.nova-micro-v1:0",
        drop_first_batch_id: bool = False,
        bad_first_draft: bool = False,
        always_fail_guard: bool = False,
        max_calls: int = 100,
    ) -> None:
        self.provider = "bedrock"
        self.model_id = model_id
        self.drop_first_batch_id = drop_first_batch_id
        self.bad_first_draft = bad_first_draft
        self.always_fail_guard = always_fail_guard
        self.max_calls = max_calls
        self.calls = 0
        self._dropped_once = False
        self._bad_draft_once = False

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int,
        temperature: float = 0.0,
    ) -> LLMResponse:
        del system_prompt, max_tokens, temperature
        self.calls += 1
        if self.calls > self.max_calls:
            raise BudgetExceededError("Mock call budget exceeded")

        payload = json.loads(user_prompt)
        if "messages" in payload:
            items = []
            for idx, msg in enumerate(payload["messages"]):
                if self.drop_first_batch_id and not self._dropped_once and idx == 0:
                    self._dropped_once = True
                    continue
                items.append(
                    {
                        "message_id": msg["message_id"],
                        "intent": _expected_intent_for_test(msg["text"]),
                    }
                )
            text = "```json\n" + json.dumps({"items": items}) + "\n```"
            return LLMResponse(
                text=text,
                input_tokens=400,
                output_tokens=150,
                latency_ms=42.0,
                provider=self.provider,
                model_id=self.model_id,
            )

        intent = payload["intent"]
        lang = payload["target_language"]
        if self.always_fail_guard:
            reply = "We promise a 100% job guarantee \U0001f680"
        elif self.bad_first_draft and not self._bad_draft_once:
            self._bad_draft_once = True
            reply = "Sure we give an instant refund \U0001f64f"
        else:
            reply = _compliant_reply(intent, lang)
        return LLMResponse(
            text=json.dumps({"draft_reply": reply}),
            input_tokens=300,
            output_tokens=45,
            latency_ms=30.0,
            provider=self.provider,
            model_id=self.model_id,
        )


def test_extract_json_object_strips_fences_and_prose() -> None:
    raw = 'Here is the result:\n```json\n{"items": [{"message_id": "M001"}]}\n```\nDone.'
    parsed = extract_json_object(raw)
    assert parsed == {"items": [{"message_id": "M001"}]}

    with pytest.raises(LLMParseError):
        extract_json_object("no json braces here")


def test_pipeline_end_to_end_with_cache_repair_and_csv_export(tmp_path: Path) -> None:
    config: PolicyConfig = load_policy_config()
    messages = load_messages_csv(REPO_ROOT / "support_messages_200.csv")
    client = FakeLLMClient(drop_first_batch_id=True, bad_first_draft=True)

    result = run_pipeline(messages, config, client, batch_size=25, use_cache=True)

    assert len(result.classifications) == 200
    assert [c.message_id for c in result.classifications] == [m.message_id for m in messages]
    assert result.cost_report.cache_hits == 27
    assert result.cost_report.unique_messages_sent == 173
    # 1 classification batch repair + 1 draft guardrail repair = 2 repairs total
    assert result.repair_calls == 2
    assert len(result.drafts) == 10
    # stop_messages (M004) uses deterministic template -> 9 drafted LLM calls + 1 repair = 10 draft calls
    assert result.cost_report.drafting.calls == 10
    assert all(d.guardrail.passed for d in result.drafts)
    assert find_cluster_inconsistencies(result) == []

    csv_out = tmp_path / "sheet.csv"
    export_sheet_csv(result, csv_out)
    exported_rows = list(csv.DictReader(csv_out.open(encoding="utf-8")))
    assert len(exported_rows) == 200
    assert list(exported_rows[0].keys()) == ["message_id", "intent", "draft_reply"]
    non_empty = [r for r in exported_rows if r["draft_reply"].strip()]
    assert len(non_empty) == 10
    assert {r["message_id"] for r in non_empty} == set(config.selected_reply_ids)


def test_pipeline_fails_explicitly_when_guardrails_cannot_pass() -> None:
    config = load_policy_config()
    messages = load_messages_csv(REPO_ROOT / "support_messages_200.csv")
    client = FakeLLMClient(always_fail_guard=True)

    with pytest.raises(PipelineError, match="failed guardrails"):
        run_pipeline(messages, config, client, batch_size=25, use_cache=True)


def test_pipeline_circuit_breaker_enforces_call_budget() -> None:
    config = load_policy_config()
    messages = load_messages_csv(REPO_ROOT / "support_messages_200.csv")
    client = FakeLLMClient(max_calls=3)

    with pytest.raises(BudgetExceededError):
        run_pipeline(messages, config, client, batch_size=25, use_cache=False)


def test_cost_report_scales_linearly_to_1000_messages() -> None:
    config = load_policy_config()
    from pehlakadam_triage.cost import CallUsage

    usages = [
        CallUsage(
            stage="classify_batch",
            items_processed=200,
            input_tokens=10_000,
            output_tokens=2_000,
            latency_ms=500.0,
        )
    ]
    report = build_cost_report(
        model_id="us.amazon.nova-micro-v1:0",
        dataset_messages=200,
        unique_messages_sent=200,
        cache_hits=0,
        usages=usages,
        pricing=config.pricing,
        system_prompt_tokens_estimate=400,
        usd_to_inr_override=85.0,
    )
    # 10k * 0.035/1M + 2k * 0.14/1M = 0.00035 + 0.00028 = $0.00063 per 200 -> $0.00315 per 1,000
    assert report.classification.cost_usd == pytest.approx(0.00063, rel=1e-6)
    assert report.classification_per_1000_usd == pytest.approx(0.00315, rel=1e-6)
    assert report.classification_per_1000_inr == pytest.approx(0.00315 * 85.0, rel=1e-6)
    assert (
        report.projected_naive_1by1_classify_per_1000_usd > report.classification_per_1000_usd * 3
    )


def test_gemini_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        GeminiClient(api_key=None)


def test_pipeline_rejects_empty_message() -> None:
    config = load_policy_config()
    client = FakeLLMClient()
    with pytest.raises(PipelineError, match="empty"):
        run_pipeline(
            [MessageRecord(message_id="M999", received_at="", message="   ")],
            config,
            client,
        )


def test_tiered_models_price_classification_and_drafting_separately() -> None:
    config = load_policy_config()
    messages = load_messages_csv(REPO_ROOT / "support_messages_200.csv")
    cls_client = FakeLLMClient(model_id="us.amazon.nova-micro-v1:0")
    drf_client = FakeLLMClient(model_id="us.amazon.nova-lite-v1:0")

    result = run_pipeline(
        messages,
        config,
        cls_client,
        draft_client=drf_client,
        batch_size=25,
        use_cache=True,
    )

    assert result.model_id == "us.amazon.nova-micro-v1:0"
    assert result.draft_model_id == "us.amazon.nova-lite-v1:0"
    assert result.cost_report.model_id == "us.amazon.nova-micro-v1:0"
    assert result.cost_report.draft_model_id == "us.amazon.nova-lite-v1:0"
    assert result.cost_report.draft_input_price_per_1m_usd == pytest.approx(0.06)
    assert result.cost_report.draft_output_price_per_1m_usd == pytest.approx(0.24)
    # 9 drafted LLM calls (M004 stop_messages uses deterministic template) * (300*0.06 + 45*0.24)/1M
    expected_draft_usd = 9 * ((300 / 1_000_000.0) * 0.06 + (45 / 1_000_000.0) * 0.24)
    assert result.cost_report.drafting.cost_usd == pytest.approx(expected_draft_usd, rel=1e-6)
    assert result.cost_report.total.cost_usd == pytest.approx(
        result.cost_report.classification.cost_usd + result.cost_report.drafting.cost_usd,
        rel=1e-6,
    )
    assert config.pricing.usd_to_inr == pytest.approx(92.73)

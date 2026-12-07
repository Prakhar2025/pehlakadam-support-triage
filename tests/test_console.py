"""Tests for the FastAPI local audit console and protected live triage sandbox."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from console.app import create_app
from pehlakadam_triage.llm import LLMClient, LLMResponse

REPO_ROOT = Path(__file__).resolve().parents[1]


class _ConsoleFakeClient:
    def __init__(self, provider: str = "bedrock", model_id: str | None = None) -> None:
        self.provider = provider
        self.model_id = model_id or "us.amazon.nova-micro-v1:0"

    def complete(
        self,
        system_prompt: str,
        user_prompt: str,
        *,
        max_tokens: int,
        temperature: float = 0.0,
    ) -> LLMResponse:
        del system_prompt, max_tokens, temperature
        payload = json.loads(user_prompt)
        if "messages" in payload:
            items = []
            for msg in payload["messages"]:
                txt = msg["text"].lower()
                if "paisa kat" in txt or "payment" in txt:
                    intent = "payment_failed"
                elif "companies call" in txt or "job" in txt:
                    intent = "job_guarantee_question"
                else:
                    intent = "stop_messages"
                items.append({"message_id": msg["message_id"], "intent": intent})
            return LLMResponse(
                text=json.dumps({"items": items}),
                input_tokens=220,
                output_tokens=60,
                latency_ms=20.0,
                provider=self.provider,
                model_id=self.model_id,
            )

        intent = payload["intent"]
        if intent == "payment_failed":
            reply = (
                "Pareshan mat hoiye. Debited paisa 5-7 working days me auto-reverse ho jata hai. "
                "Kripya apni UPI transaction ID share karein."
            )
        elif intent == "job_guarantee_question":
            reply = (
                "We cannot guarantee jobs or placements. Our course focuses on practical skills, "
                "hands-on practice, and a certificate."
            )
        else:
            reply = "You have been unsubscribed from our messages."
        return LLMResponse(
            text=json.dumps({"draft_reply": reply}),
            input_tokens=180,
            output_tokens=30,
            latency_ms=18.0,
            provider=self.provider,
            model_id=self.model_id,
        )


def _fake_factory(provider: str, model_id: str | None) -> LLMClient:
    return _ConsoleFakeClient(provider=provider, model_id=model_id)


def test_console_serves_ui_audit_and_policy() -> None:
    app = create_app(
        manifest_path=REPO_ROOT / "out" / "run_manifest.json",
        client_factory=_fake_factory,
        daily_cap=10,
    )
    client = TestClient(app)

    root = client.get("/")
    assert root.status_code == 200
    assert "Pehla Kadam Support Triage Console" in root.text

    health = client.get("/api/health")
    assert health.status_code == 200
    assert health.json()["daily_cap"] == 10
    assert health.json()["manifest_present"] is True

    audit = client.get("/api/audit")
    assert audit.status_code == 200
    manifest_data = audit.json()["manifest"]
    assert len(manifest_data["result"]["classifications"]) == 200
    assert len(manifest_data["result"]["drafts"]) == 10
    assert manifest_data["cluster_inconsistencies"] == []

    policy = client.get("/api/policy")
    assert policy.status_code == 200
    assert len(policy.json()["config"]["intents"]) == 8
    assert "5-7 working days" in policy.json()["drafter_system_prompt"]

    export_res = client.get("/api/export.csv")
    assert export_res.status_code == 200
    assert "text/csv" in export_res.headers["content-type"]
    csv_lines = [ln for ln in export_res.text.splitlines() if ln.strip()]
    assert csv_lines[0] == "message_id,intent,draft_reply"
    assert len(csv_lines) == 201


def test_console_live_sandbox_validation_and_daily_cap() -> None:
    app = create_app(
        manifest_path=REPO_ROOT / "out" / "run_manifest.json",
        client_factory=_fake_factory,
        daily_cap=2,
        max_chars_per_message=50,
    )
    client = TestClient(app)

    # Validation checks do not consume daily quota
    too_many = client.post("/api/triage", json={"messages": ["a", "b", "c", "d", "e", "f"]})
    assert too_many.status_code == 422

    too_long = client.post("/api/triage", json={"messages": ["x" * 51]})
    assert too_long.status_code == 422

    empty_msg = client.post("/api/triage", json={"messages": ["   "]})
    assert empty_msg.status_code == 422

    ok = client.post(
        "/api/triage",
        json={
            "messages": [
                "sir paisa kat gaya asap",
                "after certificate will companies call me ?",
            ],
            "draft_replies": True,
            "provider": "bedrock",
        },
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["daily_used"] == 1
    assert body["classifier_model"] == "us.amazon.nova-micro-v1:0"
    assert body["drafter_model"] == "us.amazon.nova-lite-v1:0"
    assert len(body["items"]) == 2
    assert body["items"][0]["intent"] == "payment_failed"
    assert body["items"][0]["guardrail"]["passed"] is True
    assert body["items"][1]["intent"] == "job_guarantee_question"
    assert body["items"][1]["guardrail"]["passed"] is True

    second = client.post(
        "/api/triage",
        json={"messages": ["STOP"], "draft_replies": False},
    )
    assert second.status_code == 200
    assert second.json()["daily_used"] == 2
    assert second.json()["items"][0]["draft_reply"] == ""

    capped = client.post("/api/triage", json={"messages": ["STOP"]})
    assert capped.status_code == 429

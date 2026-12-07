"""Local FastAPI audit console and protected live triage sandbox."""

from __future__ import annotations

import json
import os
import threading
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from pehlakadam_triage.cost import CallUsage, build_cost_report
from pehlakadam_triage.llm import (
    BudgetExceededError,
    LLMClient,
    LLMError,
    create_llm_client,
)
from pehlakadam_triage.pipeline import (
    DraftedReply,
    PipelineError,
    classify_messages,
    draft_selected_replies,
)
from pehlakadam_triage.policy import (
    MessageRecord,
    build_classifier_system_prompt,
    build_drafter_system_prompt,
    load_policy_config,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_MANIFEST_PATH = REPO_ROOT / "out" / "run_manifest.json"
DEFAULT_DRAFT_MODELS: dict[str, str | None] = {
    "bedrock": "us.amazon.nova-lite-v1:0",
    "gemini": None,
}

ClientFactory = Callable[[str, str | None], LLMClient]


class TriageRequest(BaseModel):
    """Validated live sandbox payload enforcing strict message and size limits."""

    model_config = ConfigDict(extra="forbid")

    messages: list[str] = Field(min_length=1, max_length=5)
    draft_replies: bool = True
    provider: Literal["bedrock", "gemini"] = "bedrock"


def _default_client_factory(provider: str, model_id: str | None) -> LLMClient:
    return create_llm_client(provider, model_id=model_id, max_calls_budget=15)


class _DailyLimiter:
    """Thread-safe UTC daily request budget guard for the live sandbox."""

    def __init__(self, cap: int) -> None:
        self.cap = cap
        self._lock = threading.Lock()
        self._day = datetime.now(UTC).strftime("%Y-%m-%d")
        self._used = 0

    def status(self) -> tuple[str, int, int]:
        with self._lock:
            today = datetime.now(UTC).strftime("%Y-%m-%d")
            if today != self._day:
                self._day = today
                self._used = 0
            return self._day, self._used, self.cap

    def consume_or_raise(self) -> int:
        with self._lock:
            today = datetime.now(UTC).strftime("%Y-%m-%d")
            if today != self._day:
                self._day = today
                self._used = 0
            if self._used >= self.cap:
                raise HTTPException(
                    status_code=429,
                    detail=f"Daily live sandbox cap ({self.cap} requests/UTC day) reached.",
                )
            self._used += 1
            return self._used


def create_app(
    *,
    manifest_path: Path | None = None,
    config_path: Path | None = None,
    client_factory: ClientFactory | None = None,
    daily_cap: int | None = None,
    max_chars_per_message: int = 300,
) -> FastAPI:
    """Construct configured FastAPI console application."""
    resolved_manifest = manifest_path or DEFAULT_MANIFEST_PATH
    factory = client_factory or _default_client_factory
    cap_value = daily_cap if daily_cap is not None else int(os.getenv("CONSOLE_DAILY_CAP", "100"))
    limiter = _DailyLimiter(max(1, cap_value))

    application = FastAPI(
        title="Pehla Kadam Support Triage Console",
        version="0.1.0",
    )
    application.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @application.get("/", include_in_schema=False)
    def serve_index() -> FileResponse:
        return FileResponse(
            STATIC_DIR / "index.html",
            headers={"Cache-Control": "no-store"},
        )

    @application.get("/api/health")
    def health() -> dict[str, Any]:
        day, used, cap = limiter.status()
        return {
            "status": "ok",
            "utc_day": day,
            "daily_used": used,
            "daily_cap": cap,
            "manifest_present": resolved_manifest.exists(),
        }

    @application.get("/api/policy")
    def policy_view() -> dict[str, Any]:
        cfg = load_policy_config(config_path)
        return {
            "config": cfg.model_dump(),
            "classifier_system_prompt": build_classifier_system_prompt(cfg),
            "drafter_system_prompt": build_drafter_system_prompt(cfg),
        }

    @application.get("/api/audit")
    def audit_data() -> dict[str, Any]:
        if not resolved_manifest.exists():
            raise HTTPException(
                status_code=404,
                detail=f"Run manifest not found at {resolved_manifest}. Run the CLI first.",
            )
        manifest = json.loads(resolved_manifest.read_text(encoding="utf-8"))
        cfg = load_policy_config(config_path)
        return {
            "manifest": manifest,
            "intents": list(cfg.intents),
            "company": cfg.company,
        }

    @application.get("/api/export.csv")
    def export_csv() -> Response:
        if not resolved_manifest.exists():
            raise HTTPException(
                status_code=404,
                detail=f"Run manifest not found at {resolved_manifest}. Run the CLI first.",
            )
        import csv
        import io

        manifest = json.loads(resolved_manifest.read_text(encoding="utf-8"))
        result = manifest.get("result", {})
        drafts = {d["message_id"]: d["draft_reply"] for d in result.get("drafts", [])}
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(["message_id", "intent", "draft_reply"])
        for row in result.get("classifications", []):
            writer.writerow([row["message_id"], row["intent"], drafts.get(row["message_id"], "")])
        return Response(
            content=buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": 'attachment; filename="pehlakadam_results.csv"'},
        )

    @application.post("/api/triage")
    def live_triage(payload: TriageRequest) -> dict[str, Any]:
        cleaned: list[str] = []
        for idx, raw in enumerate(payload.messages):
            text = raw.strip()
            if not text:
                raise HTTPException(status_code=422, detail=f"Message #{idx + 1} cannot be empty.")
            if len(text) > max_chars_per_message:
                raise HTTPException(
                    status_code=422,
                    detail=(
                        f"Message #{idx + 1} exceeds max length of {max_chars_per_message} chars."
                    ),
                )
            cleaned.append(text)

        used_after = limiter.consume_or_raise()
        cfg = load_policy_config(config_path)
        records = [
            MessageRecord(message_id=f"LIVE-{idx + 1:02d}", received_at="", message=msg)
            for idx, msg in enumerate(cleaned)
        ]

        try:
            cls_client = factory(payload.provider, None)
            draft_model = DEFAULT_DRAFT_MODELS.get(payload.provider)
            drf_client = (
                cls_client
                if (
                    not payload.draft_replies
                    or draft_model is None
                    or draft_model == cls_client.model_id
                )
                else factory(payload.provider, draft_model)
            )
            classified, cls_usages, cache_hits, cls_repairs = classify_messages(
                records, cfg, cls_client, batch_size=len(records), use_cache=True
            )
            drafts: list[DraftedReply] = []
            drf_usages: list[CallUsage] = []
            drf_repairs = 0
            if payload.draft_replies:
                drafts, drf_usages, drf_repairs = draft_selected_replies(
                    classified,
                    cfg,
                    drf_client,
                    selected_ids=tuple(r.message_id for r in records),
                )
        except BudgetExceededError as exc:
            raise HTTPException(status_code=429, detail=str(exc)) from exc
        except (LLMError, PipelineError) as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc

        all_usages = cls_usages + drf_usages
        sys_est = max(1, len(build_classifier_system_prompt(cfg)) // 4)
        report = build_cost_report(
            model_id=cls_client.model_id,
            draft_model_id=drf_client.model_id,
            dataset_messages=len(records),
            unique_messages_sent=len(records) - cache_hits,
            cache_hits=cache_hits,
            usages=all_usages,
            pricing=cfg.pricing,
            system_prompt_tokens_estimate=sys_est,
        )

        draft_by_id = {d.message_id: d for d in drafts}
        items = []
        for item in classified:
            d = draft_by_id.get(item.message_id)
            items.append(
                {
                    "message_id": item.message_id,
                    "message": item.message,
                    "intent": item.intent,
                    "language": item.language,
                    "from_cache": item.from_cache,
                    "draft_reply": d.draft_reply if d else "",
                    "attempts": d.attempts if d else 0,
                    "guardrail": d.guardrail.model_dump() if d else None,
                }
            )

        return {
            "provider": cls_client.provider,
            "classifier_model": cls_client.model_id,
            "drafter_model": drf_client.model_id,
            "daily_used": used_after,
            "daily_cap": limiter.cap,
            "repair_calls": cls_repairs + drf_repairs,
            "items": items,
            "cost_report": report.model_dump(),
        }

    return application


app = create_app()

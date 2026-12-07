"""Export verified Google Sheet CSV, JSON manifest, and Markdown evaluation report."""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from pehlakadam_triage.cost import CostReport
from pehlakadam_triage.pipeline import PipelineResult


def export_sheet_csv(result: PipelineResult, out_path: Path) -> None:
    """Write strictly 'message_id,intent,draft_reply' CSV matching the brief."""
    draft_by_id = {d.message_id: d.draft_reply for d in result.drafts}
    for d in result.drafts:
        if not d.guardrail.passed:
            raise ValueError(f"Refusing to export unverified draft for {d.message_id}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["message_id", "intent", "draft_reply"])
        for row in result.classifications:
            writer.writerow([row.message_id, row.intent, draft_by_id.get(row.message_id, "")])


def find_cluster_inconsistencies(result: PipelineResult) -> list[dict[str, object]]:
    """Verify whether identical core texts (ignoring prefix/suffix) ever got split intents."""
    prefixes = ("please help.", "pls reply", "hello sir,", "urgent!!", "hi,", "bhai", "sir")
    suffixes = ("thanks", "asap", "pls", "!!", "?")
    groups: dict[str, set[str]] = defaultdict(set)
    samples: dict[str, list[str]] = defaultdict(list)

    for item in result.classifications:
        core = item.message.strip().lower()
        changed = True
        while changed:
            changed = False
            for pref in prefixes:
                if core.startswith(pref):
                    core = core[len(pref) :].strip()
                    changed = True
            for suff in suffixes:
                if core.endswith(suff):
                    core = core[: -len(suff)].strip()
                    changed = True
        groups[core].add(item.intent)
        samples[core].append(f"{item.message_id}:{item.intent}")

    return [
        {"core": core, "intents": sorted(intents), "rows": samples[core]}
        for core, intents in sorted(groups.items())
        if len(intents) > 1
    ]


def export_eval_report(
    result: PipelineResult,
    out_path: Path,
    *,
    uncached_cost: CostReport | None = None,
) -> None:
    """Write a transparent Markdown report with measured tokens, costs, and draft audit."""
    cost = result.cost_report
    inconsistencies = find_cluster_inconsistencies(result)
    lines: list[str] = [
        "# Evaluation & Cost Report",
        "",
        f"- **Generated (UTC):** {datetime.now(UTC).strftime('%Y-%m-%d %H:%M:%S UTC')}",
        f"- **Classifier Model:** `{result.provider}` / `{result.model_id}`",
        f"- **Drafter Model:** `{result.draft_provider}` / `{result.draft_model_id}`",
        f"- **Batch size:** {result.batch_size} | **Dedup cache:** {result.cache_enabled}",
        (
            f"- **Dataset size:** {cost.dataset_messages} messages "
            f"({cost.unique_messages_sent} unique sent, {cost.cache_hits} cache hits)"
        ),
        f"- **Repair calls:** {result.repair_calls}",
        f"- **Core-text cluster inconsistencies:** {len(inconsistencies)}",
        "",
        "## Intent Distribution (200 Messages)",
        "",
        "| Intent | Count |",
        "|---|---|",
    ]
    for intent, cnt in result.intent_counts.items():
        lines.append(f"| `{intent}` | {cnt} |")

    lines.extend(
        [
            "",
            "## Cost Per 1,000 Messages (Measured API Usage)",
            "",
            (
                f"Pricing: classifier `${cost.input_price_per_1m_usd}/1M` in, "
                f"`${cost.output_price_per_1m_usd}/1M` out"
                + (
                    f"; drafter `${cost.draft_input_price_per_1m_usd}/1M` in, "
                    f"`${cost.draft_output_price_per_1m_usd}/1M` out"
                    if cost.draft_model_id != cost.model_id
                    else ""
                )
                + f"; `FX = Rs {cost.usd_to_inr}/USD`."
            ),
            "",
            "| Mode | Calls (per 200) | Input Tokens | Output Tokens | USD / 1,000 msgs | INR / 1,000 msgs |",
            "|---|---|---|---|---|---|",
        ]
    )
    if uncached_cost is not None:
        uc = uncached_cost
        lines.append(
            f"| Batched {result.batch_size}/call (no cache) | "
            f"{uc.classification.calls} | {uc.classification.input_tokens} | "
            f"{uc.classification.output_tokens} | `${uc.classification_per_1000_usd:.6f}` | "
            f"`Rs {uc.classification_per_1000_inr:.4f}` |"
        )
    lines.extend(
        [
            (
                f"| Batched {result.batch_size}/call "
                f"({'with dedup cache' if result.cache_enabled else 'no cache'}) | "
                f"{cost.classification.calls} | {cost.classification.input_tokens} | "
                f"{cost.classification.output_tokens} | `${cost.classification_per_1000_usd:.6f}` | "
                f"`Rs {cost.classification_per_1000_inr:.4f}` |"
            ),
            (
                f"| Naive 1-by-1 baseline (projected from prompt size) | 200 | - | - | "
                f"`${cost.projected_naive_1by1_classify_per_1000_usd:.6f}` | "
                f"`Rs {cost.projected_naive_1by1_classify_per_1000_inr:.4f}` |"
            ),
            (
                f"| Full classify + auto-draft all 1,000 replies | - | - | - | "
                f"`${cost.projected_full_classify_plus_draft_per_1000_usd:.6f}` | "
                f"`Rs {cost.projected_full_classify_plus_draft_per_1000_inr:.4f}` |"
            ),
            "",
            "## 10 Drafted Replies & Guardrail Verification",
            "",
            "| ID | Intent | Lang | Words | Guard | Customer Message | Draft Reply |",
            "|---|---|---|---|---|---|---|",
        ]
    )
    for d in result.drafts:
        status = "PASS" if d.guardrail.passed else "FAIL"
        msg = d.customer_message.replace("|", "/")
        rep = d.draft_reply.replace("|", "/")
        lines.append(
            f"| `{d.message_id}` | `{d.intent}` | `{d.guardrail.expected_language}` | "
            f"{d.guardrail.word_count} | {status} (att {d.attempts}) | {msg} | {rep} |"
        )

    if inconsistencies:
        lines.extend(["", "## Cluster Inconsistencies Flagged", ""])
        for inc in inconsistencies:
            lines.append(f"- `{inc['core']}` -> {inc['intents']} ({inc['rows']})")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def export_manifest_json(result: PipelineResult, out_path: Path) -> None:
    """Persist structured JSON run manifest for UI console and CI checks."""
    payload = {
        "generated_at_utc": datetime.now(UTC).isoformat(),
        "cluster_inconsistencies": find_cluster_inconsistencies(result),
        "result": json.loads(result.model_dump_json()),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

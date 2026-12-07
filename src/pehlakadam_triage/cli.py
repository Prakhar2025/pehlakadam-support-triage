"""Command-line interface for running support inbox triage and generating outputs."""

from __future__ import annotations

import argparse
from pathlib import Path

from pehlakadam_triage.cost import CostReport, build_cost_report
from pehlakadam_triage.export import export_eval_report, export_manifest_json, export_sheet_csv
from pehlakadam_triage.llm import create_llm_client
from pehlakadam_triage.pipeline import classify_messages, run_pipeline
from pehlakadam_triage.policy import (
    build_classifier_system_prompt,
    load_messages_csv,
    load_policy_config,
)


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser."""
    parser = argparse.ArgumentParser(description="Pehla Kadam WhatsApp support triage CLI")
    parser.add_argument(
        "--input",
        type=Path,
        default=Path("support_messages_200.csv"),
        help="Path to input CSV with columns message_id, received_at, message",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Optional path to custom policy_config.json",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("out"),
        help="Directory for generated CSV, Markdown report, and manifest JSON",
    )
    parser.add_argument(
        "--provider",
        choices=("bedrock", "gemini"),
        default="bedrock",
        help="LLM backend provider (default: bedrock)",
    )
    parser.add_argument(
        "--model",
        type=str,
        default=None,
        help="Override classifier model ID (defaults to provider standard)",
    )
    parser.add_argument(
        "--draft-provider",
        choices=("bedrock", "gemini"),
        default=None,
        help="Optional separate provider for reply drafting (defaults to --provider)",
    )
    parser.add_argument(
        "--draft-model",
        type=str,
        default=None,
        help="Optional separate model ID for reply drafting (defaults to Nova Lite on bedrock)",
    )
    parser.add_argument(
        "--batch-size", type=int, default=25, help="Messages per classification call"
    )
    parser.add_argument("--no-cache", action="store_true", help="Disable normalized dedup cache")
    parser.add_argument(
        "--compare-uncached",
        action="store_true",
        help="Also run classification without cache to benchmark exact token savings",
    )
    parser.add_argument("--usd-to-inr", type=float, default=None, help="Override USD/INR FX rate")
    parser.add_argument(
        "--max-calls-budget",
        type=int,
        default=60,
        help="Circuit-breaker max LLM API calls per CLI invocation",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run pipeline from CLI arguments and write deliverables."""
    args = build_parser().parse_args(argv)
    config = load_policy_config(args.config)
    messages = load_messages_csv(args.input)
    client = create_llm_client(
        args.provider,
        model_id=args.model,
        max_calls_budget=args.max_calls_budget,
    )

    draft_provider = args.draft_provider or args.provider
    draft_model = args.draft_model
    if draft_model is None and draft_provider == "bedrock" and args.model is None:
        draft_model = "us.amazon.nova-lite-v1:0"

    if draft_provider == args.provider and (draft_model is None or draft_model == client.model_id):
        draft_client = client
    else:
        draft_client = create_llm_client(
            draft_provider,
            model_id=draft_model,
            max_calls_budget=args.max_calls_budget,
        )

    uncached_cost: CostReport | None = None
    if args.compare_uncached and not args.no_cache:
        _, uc_usages, _, _ = classify_messages(
            messages,
            config,
            client,
            batch_size=args.batch_size,
            use_cache=False,
        )
        sys_est = max(1, len(build_classifier_system_prompt(config)) // 4)
        uncached_cost = build_cost_report(
            model_id=client.model_id,
            dataset_messages=len(messages),
            unique_messages_sent=len(messages),
            cache_hits=0,
            usages=uc_usages,
            pricing=config.pricing,
            system_prompt_tokens_estimate=sys_est,
            usd_to_inr_override=args.usd_to_inr,
        )

    result = run_pipeline(
        messages,
        config,
        client,
        draft_client=draft_client,
        batch_size=args.batch_size,
        use_cache=not args.no_cache,
        usd_to_inr=args.usd_to_inr,
    )

    out_dir: Path = args.output_dir
    export_sheet_csv(result, out_dir / "pehlakadam_results.csv")
    export_eval_report(result, out_dir / "eval_report.md", uncached_cost=uncached_cost)
    export_manifest_json(result, out_dir / "run_manifest.json")

    c = result.cost_report
    print(
        f"Classified {len(result.classifications)} messages (cls={result.model_id}, "
        f"draft={result.draft_model_id}, cache={result.cache_enabled}, "
        f"hits={c.cache_hits}, repairs={result.repair_calls})."
    )
    print(
        f"Classification cost per 1,000 msgs: ${c.classification_per_1000_usd:.6f} "
        f"(Rs {c.classification_per_1000_inr:.4f})"
    )
    print(f"Wrote outputs to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

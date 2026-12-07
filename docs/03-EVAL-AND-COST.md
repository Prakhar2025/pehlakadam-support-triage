# Evaluation & Cost Methodology

## 1. Intent Accuracy Strategy

The brief states: *"We grade your intents against our own labels, so accuracy matters more than polish."*

Instead of trusting zero-shot guesses blindly, we design the classifier prompt and verification
around the actual failure modes observed in `support_messages_200.csv`:

1. **Explicit boundary disambiguation in the classifier prompt:**
   - `payment_failed` vs `course_access`: money deducted / payment pending / transaction failed
     maps to `payment_failed`; course/module locked *after* payment or video/audio playback issue
     maps to `course_access`.
   - `job_guarantee_question` vs `certificate_not_received`: asking whether companies will call
     *after* getting a certificate (`M022`, `M050`, `M115`, `M123`, `M200`) maps to
     `job_guarantee_question`, not `certificate_not_received`.
   - `refund_request` vs `payment_failed`: buyer asking to cancel/return money because course was
     bought by mistake or not useful maps to `refund_request`; failed/debited UPI deduction maps
     to `payment_failed`.
   - `stop_messages`: unsubscribe requests even when wrapped in `"Please help."` or `"Hello sir,"`.

2. **Full 200-Row Post-Run Audit:**
   - Because the dataset is 200 short messages (189 unique strings), we programmatically group
     classifications by normalized core text and review every cluster after the live run to verify
     consistency and catch any borderline misclassifications before exporting.

## 2. Selection Criteria for the 10 Draft Replies

The brief asks for 10 messages covering at least one per intent. We select 10 messages that
cover **all 8 intents** plus **2 high-contrast language/policy edge cases**:

- All 8 intents covered at least once (`payment_failed`, `refund_request`,
  `certificate_not_received`, `login_issue`, `course_access`, `price_question`,
  `job_guarantee_question`, `stop_messages`).
- Extra 2 slots used to demonstrate:
  1. **English vs Hinglish parity** (e.g., `payment_failed` in Hinglish and English, or
     `price_question` on standard Rs 249 Spoken English vs Rs 1,499 Data Analytics Pro).
  2. **Deceptive-keyword case** (e.g., `M022` `"after certificate will companies call me ?"`).

Exact 10 selected `message_id` values will be locked in `policy_config.json` and logged in
`out/eval_report.md` after verifying the dataset classification output.

## 3. Cost-Per-1,000-Messages Formula

We measure exact `input_tokens` and `output_tokens` directly from API response metadata on
the 200-message dataset and scale linearly:

```text
cost_per_200 = (total_input_tokens / 1_000_000) * input_price_per_1m
             + (total_output_tokens / 1_000_000) * output_price_per_1m

cost_per_1000 = cost_per_200 * 5
```

### Modes We Benchmark and Compare

1. **Baseline (1 message per API call, unbatched):**
   - Pays the full system prompt and policy rules 200 times per 200 messages (`1,000` times per
     `1,000` messages), creating massive redundant input token overhead.
2. **Batched (`25` messages per API call, uncached):**
   - Pays the system prompt only 8 times for 200 messages (`40` calls per 1,000 messages).
3. **Batched + Normalized Dedup Cache (Production Mode):**
   - Deduplicates identical normalized message bodies before LLM inference (reducing 200 rows to
     unique normalized texts; in steady-state student WhatsApp traffic where common FAQs repeat,
     cache savings grow substantially over time).
4. **End-to-End With Auto-Drafting (Optional Full Pipeline Metric):**
   - We report **classification cost per 1,000 messages** separately from **classification +
     drafting cost per 1,000 messages** so the pricing math is 100% transparent.

### Reference Pricing Used (US East `us-east-1` On-Demand)

- **AWS Bedrock `us.amazon.nova-micro-v1:0`:** `$0.035 / 1M` input tokens, `$0.14 / 1M` output tokens.
- **AWS Bedrock `us.amazon.nova-lite-v1:0`:** `$0.06 / 1M` input tokens, `$0.24 / 1M` output tokens.
- INR conversions use an explicit, configurable USD-to-INR rate recorded in the run manifest
  (never hidden inside opaque constants).

All final numbers in `Part 1` of the Youform will be populated strictly from real measured runs,
never hand-estimated placeholders.

## 4. Measured Benchmark (AWS Bedrock, 2026-12-07)

Measured directly from `pehlakadam_triage.cli --provider bedrock --compare-uncached` using
tiered routing (`us.amazon.nova-micro-v1:0` classifier at `$0.035/$0.14` per 1M,
`us.amazon.nova-lite-v1:0` drafter at `$0.06/$0.24` per 1M, `FX = Rs 92.73/USD`):

| Mode | Calls (per 200) | Input Tokens | Output Tokens | USD / 1,000 msgs | INR / 1,000 msgs |
|---|---|---|---|---|---|
| Batched 25/call (no cache) | 10 | 13,859 | 3,170 | `$0.004644` | `Rs 0.4307` |
| Batched 25/call (with dedup cache) | 9 | 12,293 | 2,742 | `$0.004071` | `Rs 0.3775` |
| Naive 1-by-1 baseline (projected) | 200 | - | - | `$0.035463` | `Rs 3.2885` |
| Full classify + draft all 1,000 | - | - | - | `$0.069144` | `Rs 6.4117` |

Note on `Calls (per 200)`: Uncached `200` rows ran across `8` batch calls (`25/call`) + `2`
single-item `classify_repair` calls (`10` total). Dedup caching reduced `200` rows to `173`
unique normalized messages across `7` batch calls (`6 * 25 + 23`) + `2` `classify_repair` calls
(`9` total) while maintaining `200/200` ID coverage. Drafting covered all `10` selected IDs
(`9` `Nova Lite` initial calls + `1` self-repair retry on `M005` + `1` `$0` deterministic
`stop_messages` template), passing `10/10` guardrails.



# Architecture Decision Records (ADRs)

## ADR-001: Python + Bedrock Nova Micro over Zapier/Make and Free-Tier-Only Gemini

**Decision:** Build the core workflow as a typed Python 3.12 package using AWS Bedrock
(`us.amazon.nova-micro-v1:0`) as the primary engine, with an optional `--provider gemini` adapter.

**Why:**
- **No rate-limit failures during live evaluation:** Gemini free-tier quotas (10-15 RPM,
  500-1,500 RPD depending on model variant) risk `429` throttling during live interactive tests
  or re-runs. Bedrock `us.amazon.nova-micro-v1:0` is verified active on our AWS account at
  `$0.035/1M` input tokens and `$0.14/1M` output tokens.
- **Unit economics vs Zapier/Make:** No-code automation platforms charge per task/operation
  (quickly costing dollars per 1,000 multi-step messages), whereas batched Bedrock + Python runs
  at fractions of a cent per 1,000 messages with full version control and unit tests.
- **Portability for reviewers:** Including a `--provider gemini` flag lets anyone without AWS
  credentials rerun the exact same pipeline and prompts using a single `GEMINI_API_KEY`.

## ADR-002: Batched Classification (25 Messages/Call) + Normalized Cache over 1-by-1 Calls

**Decision:** Classify 25 messages per structured JSON request (`8` calls for 200 messages)
backed by an optional normalized-text deduplication cache.

**Why:**
- Sending 1 message per call repeats the system prompt and intent definitions 200 times, inflating
  input tokens ~10x-15x and increasing wall-clock latency.
- Batching 25 short messages (~1,100 chars per batch) fits comfortably inside output limits while
  retaining high classification precision.
- Any batch response missing an ID or returning an invalid intent triggers an automatic targeted
  single-item fallback so coverage stays 200/200.

## ADR-003: Deterministic Python Policy Guardrail ("Models Propose, Code Decides")

**Decision:** Enforce all 7 rules from `reply_policy.txt` using deterministic Python checks in
`guard.py` rather than relying on LLM self-verification alone.

**Why:**
- LLMs routinely slip conversational emojis, drift past 60 words, add polite extra sentences to
  `STOP` confirmations, or soften `"never promise a job"` disclaimers.
- Deterministic checks guarantee hard invariants (word count `< 60`, zero emojis, single-line
  `stop_messages`, banned promise phrases, required pricing/SLA tokens) and feed specific failure
  reasons back into an automated repair retry if any draft fails.

## ADR-004: Declarative Config (`policy_config.json`) for 30-Second Live-Call Edits

**Decision:** Store intents, policy rules, prices, and SLA constants in one declarative config
and prompt template rather than hardcoding them across multiple modules.

**Why:**
- The brief notes: *"If shortlisted, you will change your own work live on a short call."*
- Keeping rules declarative means adding a 9th intent or updating `Rs 249` -> `Rs 299` updates
  both the LLM prompt and the deterministic guardrails cleanly without refactoring code live.

## ADR-005: Local Console First, AWS Serverless Hosting Strictly Optional & Spend-Capped

**Decision:** Deliver the Google Sheet, GitHub repository, CI suite, and local FastAPI console
first (`Stages 1-4`), keeping AWS CloudFront + API Gateway + Lambda hosting (`Stage 5`) strictly
optional and protected by a hard DynamoDB daily cap (`DAILY_CAP = 100`).

**Why:**
- The submission rubric requires a public Google Sheet, cost math, and runnable workflow, not
  mandatory cloud hosting. Shipping Stages 1-4 cleanly guarantees we beat the deadline without
  wasting hours debugging CloudFormation if not needed.
- If Stage 5 is deployed, a DynamoDB atomic daily counter plus strict per-request caps
  (`<= 5` messages, `<= 300` chars) makes runaway AWS bills impossible while keeping the precomputed
  200-message audit tab completely zero-cost.

## ADR-006: Tiered Routing (`Nova Micro` Classification + `Nova Lite` Drafting)

**Decision:** Route high-volume 25-message classification to `us.amazon.nova-micro-v1:0`
(`$0.035/$0.14` per 1M) and customer-facing reply drafting to `us.amazon.nova-lite-v1:0`
(`$0.06/$0.24` per 1M).

**Why:**
- Classification only outputs constrained JSON labels (`message_id` + `intent`) where `Nova Micro`
  achieves `200/200` label consistency at `Rs 0.3592` per 1,000 messages (~8.4x cheaper than 1-by-1).
- Hinglish WhatsApp copywriting is customer-facing and requires clean tone without misspelled brand/course
  terms or awkward literal translations. Upgrading only the selective drafting step to `Nova Lite`
  eliminated draft repair retries (`10/10` pass on attempt 1) while keeping full classify+draft unit
  economics under `Rs 5` per 1,000 messages (`$0.0570 / 1k`).



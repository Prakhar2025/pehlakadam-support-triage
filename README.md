# Pehla Kadam Support Inbox Triage

Automated WhatsApp support triage, policy-checked Hinglish/English reply drafting, and
measured token-cost engine built for the Beep **Gen AI Tools & Automation** track.

**Status:** Stage 1 complete (design specifications, evaluation methodology, ADRs, runbook,
and repository scaffold locked ahead of implementation).

## Architecture Overview

**Core principle: Models propose, code decides.**

The LLM handles noisy Hinglish/English classification and natural reply phrasing, while
deterministic Python enforces strict ID completeness, enum integrity, deduplication caching,
measured token accounting, and all 7 reply policy invariants before export.

```mermaid
flowchart LR
    CSV["support_messages_200.csv"] --> NORM["Normalizer & Dedup Cache"]
    POL["policy_config.json<br/>(single source of truth)"] --> CLS["Batched LLM Classifier<br/>(25 msgs/call, Bedrock Nova Micro)"]
    NORM --> CLS
    CLS --> GUARD_ID{"200/200 IDs<br/>& 8 Intents Valid?"}
    GUARD_ID -- "Repair" --> CLS
    GUARD_ID -- "Pass" --> DRAFT["10-Case Hinglish/English Drafter"]
    DRAFT --> GUARD_POL["Deterministic Policy Guard<br/>(<60 words, 0 emojis, 1-line STOP,<br/>no banned promises, exact Rs/SLAs)"]
    GUARD_POL -- "Pass" --> OUT["Google Sheet CSV + Cost Report"]
```

## Planned Stack & Repository Layout

- `docs/` - Complete engineering specifications written before application code:
  - [00-PROJECT-BRIEF.md](docs/00-PROJECT-BRIEF.md) - Task requirements, dataset audit, and constraints
  - [01-ARCHITECTURE.md](docs/01-ARCHITECTURE.md) - System architecture, failure modes, and determinism
  - [02-ROADMAP.md](docs/02-ROADMAP.md) - Staged execution plan and acceptance criteria
  - [03-EVAL-AND-COST.md](docs/03-EVAL-AND-COST.md) - Classification eval design and cost-per-1,000 math
  - [04-DECISIONS.md](docs/04-DECISIONS.md) - Architecture Decision Records (ADRs)
  - [05-RUNBOOK.md](docs/05-RUNBOOK.md) - Setup, quality gates, and 30-second live-call edit guide
  - [what-broke.md](docs/what-broke.md) - Engineering issue log (real failures and discarded ideas)
- `support_messages_200.csv` - Input dataset (200 Hinglish and English messages, `M001` to `M200`)
- `reply_policy.txt` - Authoritative intent list and 7 reply rules
- `pyproject.toml`, `.env.example`, `.gitignore` - Python 3.12 project configuration

## Next Stages

See [docs/02-ROADMAP.md](docs/02-ROADMAP.md):
- **Stage 2:** Declarative `policy_config.json`, `guard.py` deterministic validator, and unit tests
- **Stage 3:** Bedrock + Gemini providers, batched classifier, 10-reply drafter, and cost/eval reports
- **Stage 4:** Local FastAPI audit console, GitHub Actions CI, and public Google Sheet export
- **Stage 5 (Optional):** Spend-capped AWS serverless demo (`S3 + CloudFront + API Gateway + Lambda + DynamoDB`)

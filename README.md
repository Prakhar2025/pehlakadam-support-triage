# Pehla Kadam Support Inbox Triage

Automated Hinglish/English WhatsApp support triage, policy-checked reply drafting, measured
token-cost engine, and interactive FastAPI audit console for the Beep **Gen AI Tools &
Automation** task.

## Live Console & Workflow Demo (80s Walkthrough)

https://github.com/user-attachments/assets/3d93887f-a288-4053-a75f-e5e0d578c5ab

## Verified Results (Measured on `support_messages_200.csv`)

- **Classification coverage:** `200 / 200` messages verified with `0` normalized core-text
  cluster inconsistencies (`out/pehlakadam_results.csv`, `out/eval_report.md`). Because Beep's
  private 200-label key is not shipped, this measures internal consistency across all `173`
  unique message shapes rather than external ground-truth accuracy.
- **Draft compliance:** `10 / 10` policy-verified replies (covering all 8 intents + Hinglish/English
  parity) passed deterministic guardrails (`9` on attempt 1, `1` auto-repaired on attempt 2).
- **Tiered model architecture:**
  - Classification: AWS Bedrock `us.amazon.nova-micro-v1:0` (`$0.035 / 1M` in, `$0.14 / 1M` out)
  - Drafting: AWS Bedrock `us.amazon.nova-lite-v1:0` (`$0.06 / 1M` in, `$0.24 / 1M` out)
  - `stop_messages`: `$0` declarative template in `policy_config.json`, still verified by `guard.py`
  - Portable fallback: `--provider gemini` (`gemini-2.5-flash`) with identical prompts & guardrails

| Mode (per 1,000 messages) | API Calls (per 200) | Measured USD / 1k | INR / 1k (`FX=92.73`) | Savings vs 1-by-1 |
|---|---:|---:|---:|---:|
| **Batched 25/call + Dedup Cache** | 9 (`7` batch + `2` repair) | **`$0.004071`** | **`Rs 0.3775`** | **88.5% lower** |
| Batched 25/call (no cache) | 10 (`8` batch + `2` repair) | `$0.004644` | `Rs 0.4307` | 86.9% lower |
| Naive 1-by-1 baseline (projected) | 200 | `$0.035463` | `Rs 3.2885` | baseline |
| Full pipeline (classify + auto-draft all 1k) | - | `$0.069144` | `Rs 6.4117` | - |

> Full methodology, failure log, and every measured figure are in [docs/03-EVAL-AND-COST.md](docs/03-EVAL-AND-COST.md)
> and [out/eval_report.md](out/eval_report.md). Genuine bugs caught and fixes are logged in
> [docs/what-broke.md](docs/what-broke.md).

## Architecture Overview ("Models Propose, Code Decides")

```mermaid
flowchart LR
    CSV["support_messages_200.csv"] --> NORM["Normalizer & Dedup Cache"]
    POL["policy_config.json<br/>(single source of truth)"] --> CLS["Batched Classifier<br/>(25 msgs/call, Nova Micro)"]
    NORM --> CLS
    CLS --> GUARD_ID{"200/200 IDs<br/>& 8 Intents Valid?"}
    GUARD_ID -- "Per-item repair" --> CLS
    GUARD_ID -- "Pass" --> DRAFT["10-Case Hinglish/English Drafter<br/>(Nova Lite + deterministic STOP)"]
    DRAFT --> GUARD_POL["Deterministic Policy Guard<br/>(<60 words, 0 emojis, 1-line STOP,<br/>no banned promises, exact Rs/SLAs)"]
    GUARD_POL -- "Pass" --> OUT["Google Sheet CSV + Eval Report + Audit Console"]
```

## 3-Minute Quickstart

### 1. Install (Python 3.12+)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,console]"
```

Optional Gemini fallback (`--provider gemini`):

```powershell
pip install -e ".[dev,console,gemini]"
```

### 2. Verify Offline Quality Gates (30 Tests, Strict Mypy, Ruff)

```powershell
ruff check src tests console
ruff format --check src tests console
mypy src tests console
pytest -q
```

### 3. Re-Run Full Pipeline Live

AWS Bedrock (default tiered `Nova Micro` classify + `Nova Lite` draft, expects active AWS CLI / IAM creds):

```powershell
python -m pehlakadam_triage.cli --provider bedrock --compare-uncached --max-calls-budget 45 --output-dir out
```

Or rerun via Gemini (`GEMINI_API_KEY` set in `.env` or environment):

```powershell
python -m pehlakadam_triage.cli --provider gemini --max-calls-budget 45 --output-dir out
```

Generated deliverables in `out/`:
- `out/pehlakadam_results.csv` - Google Sheet import (`message_id, intent, draft_reply` with 10 drafted replies)
- `out/eval_report.md` - Token counts, cost per 1,000 USD/INR table, and all 10 verified replies
- `out/run_manifest.json` - Full structured audit manifest consumed by the UI console

### 4. Launch Local Audit Console & Protected Sandbox

```powershell
uvicorn console.app:app --reload --port 8000
```

Open `http://127.0.0.1:8000` to inspect:
- Cost breakdown and intent distribution across all 200 rows
- Searchable 200-row audit filter & 10 policy-checked draft cards
- Live triage sandbox (capped at 5 messages / 300 chars and `CONSOLE_DAILY_CAP=100` UTC daily limit)
- Live compiled system prompts synced directly from `policy_config.json`

## 30-Second Live-Call Modifications

Every intent, example, Rs figure, SLA timeframe, and banned phrase lives in one declarative file:
[src/pehlakadam_triage/policy_config.json](src/pehlakadam_triage/policy_config.json). Both the
LLM system prompts (`policy.py`) and deterministic checks (`guard.py`) load directly from it.

- **Add a 9th intent:** Add the slug to `intents`, its definition/boundary under
  `intent_definitions`, and its reply rule under `reply_rules.per_intent`, then run `pytest -q`.
- **Change pricing or SLA (e.g., `Rs 249` -> `Rs 299`):** Update `rule_text` and
  `required_any_groups` under `reply_rules.per_intent.price_question`.

## Repository Map

- `src/pehlakadam_triage/` - `policy_config.json`, `policy.py`, `guard.py`, `llm.py`, `cost.py`, `pipeline.py`, `export.py`, `cli.py`
- `console/` - FastAPI audit server (`app.py`) and zero-dependency single-page console (`static/index.html`)
- `tests/` - 30 unit, guardrail, pipeline, cost, and FastAPI console tests
- `out/` - Verified 200-row Google Sheet CSV, evaluation report, and JSON run manifest
- `docs/` - [00-PROJECT-BRIEF.md](docs/00-PROJECT-BRIEF.md) to [05-RUNBOOK.md](docs/05-RUNBOOK.md) + [what-broke.md](docs/what-broke.md)
- `.github/workflows/ci.yml` - Automated lint, formatting, strict mypy, and pytest workflow

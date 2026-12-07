# Operations & Live-Call Runbook

This runbook documents environment setup, daily commands, and the 30-second live-call
modification playbook.

## 1. Local Setup (Python 3.12, No Docker)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev,console]"
```

Optional portable fallback (no AWS needed):

```powershell
pip install -e ".[dev,console,gemini]"
```

Configure environment variables from `.env.example` into `.env` (never commit `.env`).
For the default Bedrock path, ensure AWS CLI credentials are active (`aws sts get-caller-identity`).

## 2. Quality Gates (Run Before Every Commit)

```powershell
ruff check src tests console
ruff format --check src tests console
mypy src tests console
pytest -q
uvicorn console.app:app --reload --port 8000
```

## 3. Live-Call Modification Playbook (Under 30 Seconds)

If asked during a review call to adjust the system live:

### A. Add a 9th Intent (Example: `emi_inquiry`)
1. Open `src/pehlakadam_triage/policy_config.json`:
   - Add `"emi_inquiry"` to `intents`.
   - Add its description and boundary examples under `intent_definitions` and its reply rule
     (`rule_text`, `required_any_groups`, `forbidden_phrases`) under `reply_rules.per_intent`.
2. Run `pytest -q` to verify schema/config validation passes.
3. Re-run the pipeline CLI on the CSV or test live in the local console (`http://127.0.0.1:8000`).

### B. Change a Price, SLA, or Word Cap (Example: `Rs 249` -> `Rs 299`)
1. Update the price/SLA field in `src/pehlakadam_triage/policy_config.json` (`rule_text` + `required_any_groups`).
2. Because both the prompt builder and `guard.py` read directly from `policy_config.json`, no
   code edits are required; re-run `pytest -q` and regenerate drafts.

### C. Switch Provider Without AWS Credentials
Run the pipeline CLI with `--provider gemini` using `GEMINI_API_KEY` to compare outputs and
token costs across models using identical prompts and guardrails.

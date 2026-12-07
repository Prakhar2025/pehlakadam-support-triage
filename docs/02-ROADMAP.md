# Roadmap

Execution roadmap across clean, testable stages. Each stage ends with passing checks and a
focused Conventional Commit before moving to the next stage.

## Stage 1: Project Foundation & Documentation

- [x] Initialize git repository, `.gitignore`, `.env.example`, and `pyproject.toml`
- [x] Author design docs (`00-PROJECT-BRIEF.md` through `05-RUNBOOK.md`, `what-broke.md`, `README.md`)
- [x] Review docs and architecture decisions with user before writing application code

Acceptance: repo structure clean, zero em/en dashes, design locked.

## Stage 2: Declarative Policy Config & Deterministic Guardrails

Goal: build and unit-test the `"Models propose, code decides"` verification layer before
calling any LLM API.

- [x] `src/pehlakadam_triage/policy.py` + `policy_config.json`: exact 8 `Intent` enums,
      declarative rules, normalization helper, and prompt loader
- [x] `src/pehlakadam_triage/guard.py`: deterministic validator covering `< 60` word cap,
      zero emojis, 1-line `stop_messages`, banned promises, required intent facts, and
      Hinglish/English alignment
- [x] `tests/test_policy_and_guard.py`: thorough unit tests for edge cases and failure modes

Acceptance: `py -3.12 -m pytest`, `ruff check`, and `mypy src` pass green.

## Stage 3: LLM Providers, Batched Classification, 10-Reply Drafter & Cost Engine

Goal: classify all 200 messages accurately, draft 10 policy-verified replies, audit edge cases,
and record real measured token costs.

- [x] `src/pehlakadam_triage/llm.py`: AWS Bedrock (`us.amazon.nova-micro-v1:0` /
      `us.amazon.nova-lite-v1:0`) client plus optional `Gemini` adapter (`--provider gemini`)
      returning exact API token usage
- [x] `src/pehlakadam_triage/pipeline.py`: batched classifier (`25 msgs/call`), normalization
      dedup cache (`--no-cache` toggle), retry/repair fallback, tiered drafting, and guard loop
- [x] `src/pehlakadam_triage/cost.py` & `export.py`: measured token/USD/INR per-1,000 math,
      CSV exporter (`message_id, intent, draft_reply`), and Markdown eval/cost report
- [x] Run live against `support_messages_200.csv` (both `--no-cache` and cached modes), audit all
      200 labels manually on tricky clusters (`M022`, `M061`, `M010`, `M004`, `M080`), and update
      `docs/what-broke.md` with real failures caught
- [x] Unit tests with mocked providers covering JSON parse recovery, missing-ID fallback,
      tiered cost accounting, and guardrail retry loops

Acceptance: 200/200 messages classified cleanly, 10/10 replies pass all guardrails, real measured
cost report generated, all tests/lint/typechecks pass.

## Stage 4: Local Ops Console, CI & Submission Packaging

Goal: interactive reviewer demo, CI pipeline, README quickstart, public Google Sheet export,
and final Youform answers.

- [ ] `console/app.py` + `console/static/index.html`: FastAPI + vanilla HTML/CSS/JS audit console
      and live test sandbox (strict per-request limits + optional daily budget counter)
- [ ] `.github/workflows/ci.yml`: automated `ruff`, `mypy`, and `pytest` on push
- [ ] `README.md`: crisp overview, measured metrics, 3-minute quickstart, and live-call edit guide
- [ ] Import `out/pehlakadam_results.csv` to a public Google Sheet (`Anyone with the link can view`)
- [ ] Push clean commit history to `github.com/Prakhar2025/pehlakadam-support-triage`

Acceptance: fresh clone runs CI + console cleanly, public Google Sheet matches schema, Youform
ready to submit ahead of Thu 10 Dec, 11:59 PM IST.

## Stage 5: Optional AWS Serverless Hosting (Time-Permitting Bonus)

Goal: deploy the FastAPI console and protected live sandbox to S3 + CloudFront + API Gateway +
Python 3.12 Lambda + DynamoDB atomic daily cap (`100` calls/day max) with `infra/teardown.py`.

- [ ] Only started after Stages 1-4 and the Google Sheet are 100% submission-ready.


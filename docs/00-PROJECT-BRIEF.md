# Project Brief

## Context

Beep (EventBeep) shortlisted our application for the **Gen AI Tools & Automation** track.
The task simulates **Pehla Kadam** (a fictional edtech product selling Rs 249 skill courses
and Data Analytics Pro at Rs 1,499) receiving student WhatsApp support messages in mixed
Hinglish and English.

Deadline: **Thursday, 10 December 2026, 11:59 PM IST**.

## Requirements from the Brief

1. **Tag all 200 messages** in `support_messages_200.csv` with **exactly one** of the 8 intents
   defined in `reply_policy.txt`:
   - `payment_failed`
   - `refund_request`
   - `certificate_not_received`
   - `login_issue`
   - `course_access`
   - `price_question`
   - `job_guarantee_question`
   - `stop_messages`
2. **Draft 10 replies** (at least one per intent) strictly following all 7 policy rules:
   - Payment failed with money debited: auto-reversal within 5-7 working days, ask for UPI
     transaction ID, never promise an instant refund.
   - Refunds: full refund within 7 days of purchase if under 30% of the course is watched;
     otherwise no refund, offer a course switch.
   - Certificates: issued within 24 hours of passing the final test; name corrections take
     48 hours.
   - Job guarantee questions: never promise a job, placement, or internship; explain what the
     course provides (skills, a certificate, practice).
   - Prices: Rs 249 per course, Data Analytics Pro Rs 1,499, no discount codes right now,
     EMI not available.
   - STOP or similar: confirm they are unsubscribed in one line, nothing else.
   - Formatting & tone: under 60 words, Hinglish if customer wrote Hinglish, polite, zero emojis.
3. **Output a Google Sheet** (public view link) with exact columns:
   `message_id, intent, draft_reply` (`draft_reply` populated only for the 10 chosen messages).
4. **Report cost per 1,000 messages** and show exact token math.
5. **Share a runnable workflow** (code + exact prompts) that reviewers can rerun and that we
   can modify live on a short call if shortlisted.

## Dataset Audit Findings (`support_messages_200.csv`)

- **Rows:** 200 messages (`M001` to `M200`), dated `2026-11-01 19:35` to `2026-11-28 16:34`.
- **Length:** 8,575 characters total, 1,557 words total (2 to 12 words/message, average 7.8).
- **Exact duplicates:** 189 unique raw strings (11 exact repeats, e.g., `Please help. mat bhejo message baar baar`).
- **Tricky boundary pairs identified upfront:**
  - `M022` / `M050` (`"after certificate will companies call me ?"`): contains `"certificate"`
    but belongs to `job_guarantee_question`, not `certificate_not_received`.
  - `M061` (`"Hello sir, module 3 locked even after payment? thanks"`) vs `M010` (`"sir paisa kat gaya but course nahi khula asap"`):
    the first is `course_access` (post-payment lock), the second is `payment_failed` (money debited).
  - `M004` (`"Please help. mat bhejo message baar baar"`): polite wrapper around an unsubscribe demand (`stop_messages`).

## Engineering & Machine Constraints

- **Python 3.12** (`py -3.12 -m venv .venv`), **no Docker**, lightweight dependencies.
- **No em dash or en dash characters** in repository docs, commits, or generated replies.
- **Live-call editability:** keep intents, rules, and prompts declarative in config/prompt files
  so adding a 9th intent or changing a price/threshold takes under 30 seconds live.
- **Models propose, code decides:** LLMs classify and draft candidates, while deterministic Python
  code validates enum membership, ID completeness, and all 7 policy rules before export.
- **No secrets in repo:** `.env` stays gitignored; `.env.example` documents config keys.

## Non-Goals

- No speculative multi-service infra or heavy React/Next.js build pipelines that slow down
  live-call modifications.
- No fake evaluation numbers: every token count, cost metric, and failure case comes from
  measured runs.


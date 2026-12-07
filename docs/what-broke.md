# What Broke and What We Threw Away

Running log of real engineering issues, discarded approaches, and fixes encountered during design
and implementation. Used directly to answer Part 3 of the submission form honestly.

## Log

1. **System Python 3.9 vs Project Python 3.12 (`boto3` deprecation warning)**
   - **What happened:** Default `python` on `PATH` points to Python 3.9.10, triggering `boto3`
     deprecation warnings and blocking modern type-hint features (`type | None`).
   - **Fix / Dropped:** Dropped global Python 3.9 usage and pinned `.venv` to `py -3.12`
     (Python 3.12.10 verified installed locally).

2. **Naive Keyword Heuristics Tripping on Overlapping Terms (Before Coding)**
   - **What happened:** Inspecting `support_messages_200.csv` revealed immediate collisions for
     rule-based matching: `"after certificate will companies call me ?"` (`M022`) contains
     `"certificate"` yet is `job_guarantee_question`, and `"module 3 locked even after payment?"`
     (`M061`) contains `"payment"` yet is `course_access` rather than `payment_failed`.
   - **Decision:** Dropped pure regex/keyword routing as primary classifier; moved to LLM
     classification with explicit boundary examples in the prompt and full-dataset audit.

*(Additional runtime/eval findings from Stages 2-4 will be appended here as encountered.)*


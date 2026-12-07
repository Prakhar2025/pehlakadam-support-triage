# What Broke (Living Log)

Genuine failures, calibration misses, and discarded approaches hit during implementation, testing,
and live evaluation. Appended as encountered with root cause and fix; never pre-filled with
placeholder speculation.

| Date (IST) | Stage | What broke | Root cause | Fix / Discarded |
|---|---|---|---|---|
| 2026-12-07 | Stage 2 | `normalize_for_cache` failed to fold `"milega? !!"` with `"milega"` | Regex `[!?.,]+$` stripped only trailing `"!!"`, leaving the space and `"?"` intact | Changed to `[\s!?.,]+$` so interleaved trailing spaces and punctuation collapse cleanly |
| 2026-12-07 | Stage 2 | `validate_reply` rejected valid denial `"We do not guarantee a job..."` | Substring matcher flagged banned phrases without checking clause-scoped negation | Added same-clause 4-token negation window in `_contains_unnegated_banned_phrase`; unnegated promises and cross-clause promises remain blocked |
| 2026-12-07 | Stage 2 | `stop_messages` guard rejected `"unsubscribe"` | `policy_config.json` used stem `"unsubscrib"` while `_contains_phrase` enforced `\b...\b` word boundaries | Replaced truncated stem with explicit whole-word inflection forms (`"unsubscribe"`, `"unsubscribed"`, `"removed"`, etc.) |

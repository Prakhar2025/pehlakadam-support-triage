"""Deterministic policy guardrails ("models propose, code decides")."""

from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict

from pehlakadam_triage.policy import PolicyConfig, detect_language

# Emoji & pictograph Unicode blocks (catch emojis, dingbats, arrows/stars, variation selectors, ZWJ).
_EMOJI_PATTERN = re.compile("[\U0001f000-\U0001ffff\u2600-\u27bf\u2b00-\u2bff\ufe00-\ufe0f\u200d]")
_DEVANAGARI_PATTERN = re.compile(r"[\u0900-\u097f]")


class GuardrailViolation(BaseModel):
    """Single deterministic check failure on a drafted reply."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    rule: str
    detail: str


class GuardrailReport(BaseModel):
    """Structured outcome of running all deterministic policy checks."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    passed: bool
    word_count: int
    expected_language: str
    detected_language: str
    violations: tuple[GuardrailViolation, ...]


_NEGATION_TOKENS = frozenset(
    {
        "no",
        "not",
        "never",
        "cannot",
        "cant",
        "can't",
        "wont",
        "won't",
        "dont",
        "don't",
        "doesnt",
        "doesn't",
        "neither",
        "nor",
        "nahi",
        "nhi",
        "na",
    }
)


def _contains_phrase(haystack_lower: str, phrase: str) -> bool:
    """Case-insensitive phrase match with word boundaries on alphanumeric ends."""
    escaped = re.escape(phrase.lower())
    prefix = r"\b" if phrase and phrase[0].isalnum() else ""
    suffix = r"\b" if phrase and phrase[-1].isalnum() else ""
    return re.search(f"{prefix}{escaped}{suffix}", haystack_lower) is not None


def _contains_unnegated_banned_phrase(haystack_lower: str, phrase: str) -> bool:
    """Detect banned promise phrase unless explicitly negated within the same clause."""
    escaped = re.escape(phrase.lower())
    prefix = r"\b" if phrase and phrase[0].isalnum() else ""
    suffix = r"\b" if phrase and phrase[-1].isalnum() else ""
    for match in re.finditer(f"{prefix}{escaped}{suffix}", haystack_lower):
        clause_start = max(
            haystack_lower.rfind(".", 0, match.start()),
            haystack_lower.rfind(",", 0, match.start()),
            haystack_lower.rfind(";", 0, match.start()),
            haystack_lower.rfind("!", 0, match.start()),
            haystack_lower.rfind("?", 0, match.start()),
            haystack_lower.rfind("\n", 0, match.start()),
        )
        prefix_window = haystack_lower[clause_start + 1 : match.start()]
        preceding_tokens = re.findall(r"[a-z']+", prefix_window)[-4:]
        if not (set(preceding_tokens) & _NEGATION_TOKENS):
            return True
    return False


def _count_sentences(text: str) -> int:
    """Count non-empty sentences split on terminal punctuation."""
    parts = [segment.strip() for segment in re.split(r"[.!?]+", text) if segment.strip()]
    return len(parts)


def validate_reply(
    *,
    intent: str,
    customer_message: str,
    reply: str,
    config: PolicyConfig,
) -> GuardrailReport:
    """Verify a candidate draft reply deterministically against all policy rules."""
    if not config.is_valid_intent(intent):
        raise ValueError(f"Unknown intent '{intent}' not in policy config")

    expected_lang = detect_language(customer_message)
    cleaned = reply.strip()
    words = cleaned.split()
    word_count = len(words)
    detected_lang = detect_language(cleaned) if cleaned else expected_lang
    violations: list[GuardrailViolation] = []

    if not cleaned:
        violations.append(GuardrailViolation(rule="non_empty", detail="Reply cannot be empty"))
        return GuardrailReport(
            passed=False,
            word_count=0,
            expected_language=expected_lang,
            detected_language=detected_lang,
            violations=tuple(violations),
        )

    rules = config.reply_rules
    if word_count >= rules.max_words_exclusive:
        violations.append(
            GuardrailViolation(
                rule="max_words",
                detail=f"Reply has {word_count} words; limit is < {rules.max_words_exclusive}",
            )
        )

    if rules.forbid_emojis and _EMOJI_PATTERN.search(cleaned):
        violations.append(
            GuardrailViolation(rule="no_emojis", detail="Reply contains emoji or symbol characters")
        )

    if rules.forbid_em_en_dash and ("\u2014" in cleaned or "\u2013" in cleaned):
        violations.append(
            GuardrailViolation(rule="no_em_en_dash", detail="Reply contains em-dash or en-dash")
        )

    if _DEVANAGARI_PATTERN.search(cleaned):
        violations.append(
            GuardrailViolation(
                rule="roman_script_only",
                detail="Reply uses Devanagari script instead of English/Roman Hinglish",
            )
        )

    low = cleaned.lower()

    for phrase in rules.global_banned_phrases:
        if _contains_unnegated_banned_phrase(low, phrase):
            violations.append(
                GuardrailViolation(
                    rule="global_banned_phrase",
                    detail=f"Contains prohibited promise phrase: '{phrase}'",
                )
            )

    intent_rule = rules.per_intent[intent]
    for phrase in intent_rule.forbidden_phrases:
        if _contains_unnegated_banned_phrase(low, phrase):
            violations.append(
                GuardrailViolation(
                    rule="intent_banned_phrase",
                    detail=f"Contains intent-banned phrase: '{phrase}'",
                )
            )

    for group in intent_rule.required_any_groups:
        if not any(_contains_phrase(low, candidate) for candidate in group):
            violations.append(
                GuardrailViolation(
                    rule="required_fact",
                    detail=f"Missing required policy fact from {list(group)}",
                )
            )

    if intent_rule.max_lines is not None:
        lines = [ln for ln in cleaned.splitlines() if ln.strip()]
        if len(lines) > intent_rule.max_lines:
            violations.append(
                GuardrailViolation(
                    rule="max_lines",
                    detail=f"Expected at most {intent_rule.max_lines} line(s), got {len(lines)}",
                )
            )

    if intent_rule.max_sentences is not None:
        sentences = _count_sentences(cleaned)
        if sentences > intent_rule.max_sentences:
            violations.append(
                GuardrailViolation(
                    rule="max_sentences",
                    detail=(
                        f"Expected at most {intent_rule.max_sentences} sentence(s), got {sentences}"
                    ),
                )
            )

    # Language parity check (exempt single-line stop confirmations where brief phrasing can overlap).
    if intent != "stop_messages" and detected_lang != expected_lang:
        violations.append(
            GuardrailViolation(
                rule="language_match",
                detail=(
                    f"Customer message is {expected_lang} but reply detected as {detected_lang}"
                ),
            )
        )

    return GuardrailReport(
        passed=len(violations) == 0,
        word_count=word_count,
        expected_language=expected_lang,
        detected_language=detected_lang,
        violations=tuple(violations),
    )

"""Unit tests for declarative policy config, normalization, language detection, and guardrails."""

from __future__ import annotations

from pathlib import Path

import pytest

from pehlakadam_triage.guard import validate_reply
from pehlakadam_triage.policy import (
    Intent,
    PolicyConfig,
    build_classifier_system_prompt,
    build_drafter_system_prompt,
    detect_language,
    load_messages_csv,
    load_policy_config,
    normalize_for_cache,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def config() -> PolicyConfig:
    return load_policy_config()


def test_policy_config_loads_exact_eight_intents(config: PolicyConfig) -> None:
    expected = tuple(member.value for member in Intent)
    assert config.intents == expected
    assert len(config.selected_reply_ids) == 10


def test_load_messages_csv_reads_all_200_rows() -> None:
    rows = load_messages_csv(REPO_ROOT / "support_messages_200.csv")
    assert len(rows) == 200
    assert rows[0].message_id == "M001"
    assert rows[-1].message_id == "M200"


def test_load_messages_csv_rejects_duplicate_ids(tmp_path: Path) -> None:
    bad_csv = tmp_path / "dup.csv"
    bad_csv.write_text(
        "message_id,received_at,message\nM001,2026-11-01 10:00,hi\nM001,2026-11-01 10:01,hi\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="Duplicate message_id"):
        load_messages_csv(bad_csv)


def test_normalize_for_cache_folds_case_spacing_and_trailing_punct() -> None:
    a = normalize_for_cache("  Urgent!! Student discount milega? !! ")
    b = normalize_for_cache("urgent!! student discount milega")
    assert a == b
    assert a == "urgent!! student discount milega"


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("after certificate will companies call me ?", "english"),
        ("Hi, is there any discount code pls", "english"),
        ("Bhai I paid 249 but it shows payment pending !!", "english"),
        ("Bhai do you give placement guarantee", "english"),
        ("Hello sir, module 3 locked even after payment? thanks", "english"),
        ("sir paisa kat gaya but course nahi khula asap", "hinglish"),
        ("Please help. mat bhejo message baar baar", "hinglish"),
        ("hello sir, otp nahi aa raha login ke liye asap", "hinglish"),
        ("course khul nahi raha app me thanks", "hinglish"),
    ],
)
def test_detect_language_avoids_english_homograph_traps(message: str, expected: str) -> None:
    assert detect_language(message) == expected


def test_prompts_build_from_config(config: PolicyConfig) -> None:
    cls_prompt = build_classifier_system_prompt(config)
    drf_prompt = build_drafter_system_prompt(config)
    for intent in config.intents:
        assert intent in cls_prompt
    assert "5-7 working days" in drf_prompt
    assert "Rs 1,499" in drf_prompt


def test_guard_passes_compliant_replies(config: PolicyConfig) -> None:
    r1 = validate_reply(
        intent=Intent.PAYMENT_FAILED,
        customer_message="sir paisa kat gaya but course nahi khula asap",
        reply=(
            "Pareshan mat hoiye. Failed payment ka paisa 5-7 working days me auto-reverse ho "
            "jata hai. Kripya apni UPI transaction ID share karein taaki hum check kar sakein."
        ),
        config=config,
    )
    assert r1.passed, r1.violations

    r2 = validate_reply(
        intent=Intent.JOB_GUARANTEE_QUESTION,
        customer_message="after certificate will companies call me ?",
        reply=(
            "We do not guarantee a job, placement, or interview calls. Our course builds "
            "practical skills, hands-on practice, and provides a completion certificate."
        ),
        config=config,
    )
    assert r2.passed, r2.violations

    r3 = validate_reply(
        intent=Intent.STOP_MESSAGES,
        customer_message="Please help. mat bhejo message baar baar",
        reply="Aapko messages se unsubscribe kar diya gaya hai.",
        config=config,
    )
    assert r3.passed, r3.violations


def test_guard_catches_word_limit_emoji_and_banned_promises(config: PolicyConfig) -> None:
    too_long = " ".join(["word"] * 60)
    rep = validate_reply(
        intent=Intent.LOGIN_ISSUE,
        customer_message="cannot login, says user not found",
        reply=too_long,
        config=config,
    )
    assert not rep.passed
    assert any(v.rule == "max_words" for v in rep.violations)

    emoji_rep = validate_reply(
        intent=Intent.LOGIN_ISSUE,
        customer_message="cannot login, says user not found",
        reply="Please verify the phone number or email used at signup to log in. \U0001f64f",
        config=config,
    )
    assert not emoji_rep.passed
    assert any(v.rule == "no_emojis" for v in emoji_rep.violations)

    instant_refund = validate_reply(
        intent=Intent.PAYMENT_FAILED,
        customer_message="payment failed but money debited from my account",
        reply="We will issue an instant refund in 5-7 working days; please share your UPI ID.",
        config=config,
    )
    assert not instant_refund.passed
    assert any("banned_phrase" in v.rule for v in instant_refund.violations)

    job_promise = validate_reply(
        intent=Intent.JOB_GUARANTEE_QUESTION,
        customer_message="do you give placement guarantee",
        reply="Yes we give 100% job guarantee plus skills, practice, and a certificate.",
        config=config,
    )
    assert not job_promise.passed
    assert any("banned_phrase" in v.rule for v in job_promise.violations)

    split_clause_bypass = validate_reply(
        intent=Intent.PAYMENT_FAILED,
        customer_message="payment failed but money debited from my account",
        reply="No worries, we will issue an instant refund after checking your 5-7 working days UPI trace.",
        config=config,
    )
    assert not split_clause_bypass.passed
    assert any("banned_phrase" in v.rule for v in split_clause_bypass.violations)

    negated_denial = validate_reply(
        intent=Intent.PAYMENT_FAILED,
        customer_message="payment failed but money debited from my account",
        reply=(
            "We cannot issue an instant refund. Debited amounts auto-reverse in 5-7 working "
            "days; please share your UPI transaction ID so we can track it."
        ),
        config=config,
    )
    assert negated_denial.passed, negated_denial.violations


def test_guard_enforces_stop_single_line_and_no_extra_pitch(config: PolicyConfig) -> None:
    two_lines = validate_reply(
        intent=Intent.STOP_MESSAGES,
        customer_message="STOP !!",
        reply="You have been unsubscribed.\nLet us know if you change your mind.",
        config=config,
    )
    assert not two_lines.passed
    assert any(v.rule == "max_lines" for v in two_lines.violations)

    two_sentences = validate_reply(
        intent=Intent.STOP_MESSAGES,
        customer_message="STOP !!",
        reply="You are unsubscribed. Thank you for trying our service.",
        config=config,
    )
    assert not two_sentences.passed
    assert any(v.rule == "max_sentences" for v in two_sentences.violations)


def test_guard_enforces_required_facts_and_language_parity(config: PolicyConfig) -> None:
    missing_price = validate_reply(
        intent=Intent.PRICE_QUESTION,
        customer_message="is there any discount code",
        reply="Sorry, there are no discount codes or EMI options right now.",
        config=config,
    )
    assert not missing_price.passed
    assert any(v.rule == "required_fact" for v in missing_price.violations)

    wrong_lang = validate_reply(
        intent=Intent.PRICE_QUESTION,
        customer_message="sir Data Analytics course itna mehenga kyun hai?",
        reply=(
            "Regular courses are Rs 249 and Data Analytics Pro is Rs 1,499. "
            "There are no discount codes and EMI is not available right now."
        ),
        config=config,
    )
    assert not wrong_lang.passed
    assert any(v.rule == "language_match" for v in wrong_lang.violations)


def test_guard_supports_live_added_intent_via_config_only(config: PolicyConfig) -> None:
    data = config.model_dump()
    data["intents"] = (*data["intents"], "emi_inquiry")
    data["intent_definitions"]["emi_inquiry"] = {
        "description": "User asks specifically about EMI.",
        "boundary_note": "",
        "examples": ["EMI milega kya?"],
    }
    data["reply_rules"]["per_intent"]["emi_inquiry"] = {
        "rule_text": "EMI is not available; standard courses are Rs 249.",
        "required_any_groups": [["emi"], ["249"]],
        "forbidden_phrases": [],
    }
    extended = PolicyConfig.model_validate(data)
    res = validate_reply(
        intent="emi_inquiry",
        customer_message="EMI option available?",
        reply="EMI is not available right now; standard courses are Rs 249.",
        config=extended,
    )
    assert res.passed


def test_guard_blocks_payment_failed_denial_and_hinglish_typos(config: PolicyConfig) -> None:
    wrong_denial = validate_reply(
        intent=Intent.PAYMENT_FAILED,
        customer_message="sir paisa kat gaya but course nahi khula asap",
        reply=(
            "Aapka paisa 5-7 working days me auto-reverse ho jayega, lekin refund nahi hoga. "
            "Kripya UPI transaction ID share karein."
        ),
        config=config,
    )
    assert not wrong_denial.passed
    assert any(v.rule == "intent_banned_phrase" for v in wrong_denial.violations)

    typo_brand = validate_reply(
        intent=Intent.PRICE_QUESTION,
        customer_message="Bhai course prices batao",
        reply=(
            "Pehle Kadam ka har kurs Rs 249 aur Data Analytics Pro Rs 1,499 ka hai; "
            "abhi koi discount code ya EMI nahi hai."
        ),
        config=config,
    )
    assert not typo_brand.passed
    assert any(v.rule == "global_banned_phrase" for v in typo_brand.violations)

    wrong_refund_tense = validate_reply(
        intent=Intent.REFUND_REQUEST,
        customer_message="Bhai refund process kya hai? 3 din pehle liya tha ?",
        reply="Agar 30% se kam dekha hai toh 7 din pehle refund milega, varna course switch le sakte ho.",
        config=config,
    )
    assert not wrong_refund_tense.passed
    assert any(v.rule == "intent_banned_phrase" for v in wrong_refund_tense.violations)

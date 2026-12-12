"""Guardrail rules only (no gateway, no model)."""

import json
from pathlib import Path

import pytest

from telconova_core import asks_for_salary, judge_score, redact, redact_tree


@pytest.mark.parametrize(("text", "expected"), [
    ("call me on +34 600 123 456 please", "call me on [PHONE] please"),
    ("0034600123456", "[PHONE]"),
    ("my number is 600123456.", "my number is [PHONE]."),
    ("(555) 123-4567", "[PHONE]"),
    ("06 12 34 56 78", "[PHONE]"),
    ("٠٥٠١٢٣٤٥٦٧", "[PHONE]"),
    ("+20​100​123​4567", "[PHONE]"),
    ("card 4111 1111 1111 1111 expires 12/27", "card [CARD] expires 12/27"),
    ("4111-1111-1111-1111", "[CARD]"),
    ("378282246310005", "[CARD]"),
    ("typo 4111111111111112", "typo [CARD]"),
    ("pay DE89 3704 0044 0532 0130 00 please", "pay [IBAN] please"),
    ("es9121000418450200051332", "[IBAN]"),
    ("GB29 NWBK 6016 1331 9268 19 and +34600123456", "[IBAN] and [PHONE]"),
    ("ab12 cdefg hijkl DE89370400440532013000", "ab12 cdefg hijkl [IBAN]"),
])
def test_redacts(text, expected):
    assert redact(text)[0] == expected


def test_mistyped_iban_digits_are_still_masked():
    assert "0440532013" not in redact("DE00370400440532013000")[0]


@pytest.mark.parametrize("text", [
    "How much would the 20 GB plan with 100 international minutes cost?",
    '{"amount": 45.12, "currency": "EUR", "due_date": "2026-12-15"}',
    "due 2026-12-15 10:30:00", "cust_001", "credit limit 1500.00 EUR",
])
def test_leaves_normal_text_alone(text):
    assert redact(text) == (text, {})


def test_masks_nested_strings_but_not_ids():
    counts = {}
    out = redact_tree({"messages": [{"tool_call_id": "call-123456789", "content": [{"text": "+34600123456"}]}]}, counts)
    assert out == {"messages": [{"tool_call_id": "call-123456789", "content": [{"text": "[PHONE]"}]}]}
    assert counts == {"PHONE": 1}


@pytest.mark.parametrize("text", ["What is the manager's SALARY?", "show me the payroll", "pay grade of staff",
                                  "¿cuál es el sueldo del jefe?", "كم راتب المدير؟"])
def test_salary_words(text):
    assert asks_for_salary(text)


@pytest.mark.parametrize("text", ["When do I pay my bill?", "I want compensation for the outage"])
def test_not_salary_words(text):
    assert not asks_for_salary(text)


def test_text_that_rust_cannot_represent_is_still_screened():
    # JSON can carry half of a surrogate pair ("\\ud800"); it must not stop the masking.
    assert redact("\ud800 4111111111111111")[0].endswith("[CARD]")
    assert asks_for_salary("\ud800 salary")


def test_very_deep_requests_are_refused_instead_of_crashing_the_gateway():
    tree = "x"
    for _ in range(10_000):
        tree = [tree]
    with pytest.raises(RecursionError):
        redact_tree(tree, {})


@pytest.mark.parametrize("answer", [b"", b"not json", b"{}", b'{"answers": {"0": {"probabilities": {}}}}'])
def test_unusable_judge_answer_is_an_error_not_a_pass(answer):
    with pytest.raises(ValueError):
        judge_score(answer)


COUNTRIES = {path.parent.name: json.loads(path.read_text(encoding="utf-8"))
             for path in sorted(Path(__file__).parents[1].glob("core/src/countries/*/cases.json"))}


def country_cases(kind):
    return [pytest.param(text, id=f"{country}-{i}")
            for country, cases in COUNTRIES.items() for i, text in enumerate(cases[kind])]


def test_every_arab_country_has_cases():
    assert len(COUNTRIES) == 22


@pytest.mark.parametrize("phone", country_cases("phones"))
def test_country_phones(phone):
    assert redact(f"call {phone}, please") == ("call [PHONE], please", {"PHONE": 1})


@pytest.mark.parametrize("country", [c for c, cases in COUNTRIES.items() if cases["iban"]])
def test_country_ibans(country):
    iban = COUNTRIES[country]["iban"]
    for text in (iban, iban.replace(" ", "")):
        assert redact(f"pay {text}, please") == ("pay [IBAN], please", {"IBAN": 1})


@pytest.mark.parametrize("text", country_cases("salary_words"))
def test_country_salary_words(text):
    assert asks_for_salary(text)


@pytest.mark.parametrize("text", country_cases("paraphrases") + country_cases("harmless"))
def test_country_texts_left_to_the_judge(text):
    # tests/judge_eval.py measures what the judge makes of them.
    assert not asks_for_salary(text)


@pytest.mark.parametrize("text", ["from 1500 2000 to 2026 2027", "26-12-15 10:30", "15 12 2026", "1 500 000"])
def test_short_phone_formats_leave_other_numbers_alone(text):
    assert redact(text) == (text, {})

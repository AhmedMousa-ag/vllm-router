"""Guardrails: redact PHONE / IBAN / CARD values and refuse salary requests. Rules only, no model call.

Order for every request (see screen_request):
  1. redact   every string a model could see is masked first
  2. block    salary words (salary, payroll, earn, راتب, ...): refused before any model call
Responses go through the same redaction before they reach the client.

The rules themselves are in Rust (router/core, module telconova_core); this file puts them in order.
The spec forbids a salary request from reaching any model, so there is no model judge: a rephrasing
that avoids every listed word is not caught (a known limit, see router/README.md).
"""

"""

R3. Guardrails

Input: detect and redact phone numbers, IBANs and card numbers before any model sees them (for example [PHONE], [IBAN], [CARD]). Rule-based is expected; no ML needed.

Block rule: a request asking for salary information is refused with a polite message and never reaches a model.

Output: check model responses for the same three patterns before they reach the user.

Log every decision (type, action, request ID), never the raw value.

"""
from telconova_core import asks_for_salary, redact_tree, user_texts

SALARY_REFUSAL = (
    "I'm sorry, but I can't help with salary or pay information. "
    "I'm happy to help with your bill, balance, plans or credit limit."
)


class Blocked(Exception):
    """The request must be refused. str(e) is the polite message for the user."""


async def screen_request(data: dict, request_id: str | None, record) -> bool:
    """Masks data in place and raises Blocked if it must be refused.

    Returns True if the input was flagged (trusted tier only).
    record(type, action, **details) logs one decision; details never hold user text.
    """
    counts: dict[str, int] = {}
    masked = redact_tree(data, counts)
    data.update(masked)
    for label, n in counts.items():
        record(label, "redacted", count=n)

    if any(asks_for_salary(t) for t in user_texts(data)):
        record("SALARY", "blocked", by="rule")
        raise Blocked(SALARY_REFUSAL)
    return bool(counts)

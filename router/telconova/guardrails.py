"""Guardrails: redact PHONE / IBAN / CARD values and refuse salary requests.

Order for every request (see screen_request):
  1. redact   rules; every string a model could see is masked first
  2. block    rule on the words (salary, payroll, ...): refused before any model call
  3. judge    paraphrases ("what does the CEO earn?"): the trusted model answers one
              multiple-choice question about the masked text through vLLM's
              /v1/systemone (one token per read, probabilities only)
Responses go through the same redaction before they reach the client.

The rules themselves are in Rust (router/core, module telconova_core). This file puts them
in order and makes the one network call, to the judge.

The judge is the trusted model, never the external one, because it sees customer
messages. If it does not answer, the request is flagged, so it can only go to trusted.
"""

"""

R3. Guardrails

Input: detect and redact phone numbers, IBANs and card numbers before any model sees them (for example [PHONE], [IBAN], [CARD]). Rule-based is expected; no ML needed.

Block rule: a request asking for salary information is refused with a polite message and never reaches a model.

Output: check model responses for the same three patterns before they reach the user.

Log every decision (type, action, request ID), never the raw value.

"""
import os
import time

import httpx
from telconova_core import asks_for_salary, judge_request, judge_score, redact_tree, user_texts

SALARY_REFUSAL = (
    "I'm sorry, but I can't help with salary or pay information. "
    "I'm happy to help with your bill, balance, plans or credit limit."
)

JUDGE_THRESHOLD = float(os.getenv("GUARDRAIL_JUDGE_THRESHOLD", "0.5"))
_JUDGE_MODEL = os.getenv("GUARDRAIL_JUDGE_MODEL", "qwen3-1.7b")
_JUDGE_TIMEOUT = float(os.getenv("GUARDRAIL_JUDGE_TIMEOUT", "5"))


async def salary_probability(text: str, request_id: str | None = None) -> float:
    """Probability that the (already masked) text asks what someone earns. Raises if the judge fails."""
    async with httpx.AsyncClient(timeout=_JUDGE_TIMEOUT) as client:
        response = await client.post(
            f"{os.environ['TRUSTED_API_BASE'].rstrip('/')}/systemone",
            headers={
                "Authorization": f"Bearer {os.getenv('TRUSTED_API_KEY', '')}",
                "Content-Type": "application/json",
                **({"X-Request-Id": request_id} if request_id else {}),
            },
            content=judge_request(_JUDGE_MODEL, text),
        )
    response.raise_for_status()
    return judge_score(response.content)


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

    texts = user_texts(data)
    if any(asks_for_salary(t) for t in texts):
        record("SALARY", "blocked", by="rule")
        raise Blocked(SALARY_REFUSAL)
    if not texts:
        return bool(counts)

    start = time.monotonic()
    try:
        # Earlier turns were judged when they were the last one.
        probability = await salary_probability(texts[-1], request_id)
    except Exception as e:  # noqa: BLE001 - whatever went wrong, the text is unscreened
        record("SALARY", "judge_unavailable", by="judge", error=type(e).__name__)
        return True
    details = {
        "by": "judge",
        "probability": round(probability, 3),
        "latency_ms": round((time.monotonic() - start) * 1000),
    }
    if probability >= JUDGE_THRESHOLD:
        record("SALARY", "blocked", **details)
        raise Blocked(SALARY_REFUSAL)
    record("SALARY", "allowed", **details)
    return bool(counts)

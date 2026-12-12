"""End-to-end routing and guardrail leak tests: real LiteLLM gateway in front of two mock vLLMs.

Run with:  docker compose -f router/tests/compose.yml up --build --abort-on-container-exit --exit-code-from tests
"""

import json
import os
import uuid

import pytest
import requests

GATEWAY = os.getenv("GATEWAY_URL", "http://gateway:4000")
TRUSTED = os.getenv("TRUSTED_MOCK_URL", "http://trusted:8000")
EXTERNAL = os.getenv("EXTERNAL_MOCK_URL", "http://external:8000")
KEY = os.getenv("GATEWAY_API_KEY", "test-key")


def chat(model, content="what does roaming mean?", headers=None, key=KEY, **body):
    rid = uuid.uuid4().hex
    h = {"Authorization": f"Bearer {key}", "x-request-id": rid, **(headers or {})}
    r = requests.post(f"{GATEWAY}/v1/chat/completions", headers=h, timeout=30,
                      json={"model": model, "messages": [{"role": "user", "content": content}], **body})
    return r, rid


def received(url):
    return requests.get(f"{url}/_received", timeout=5).json()


def judged(url):
    return requests.get(f"{url}/_judged", timeout=5).json()


def everything_models_saw():
    return json.dumps([f(url) for f in (received, judged) for url in (TRUSTED, EXTERNAL)])


@pytest.fixture(autouse=True)
def clean_mocks():
    for url in (TRUSTED, EXTERNAL):
        try:
            requests.delete(f"{url}/_received", timeout=5)
        except requests.ConnectionError:
            pass  # trusted is stopped in the "down" test


def ids(url):
    return {r["headers"].get("x-request-id") for r in received(url)}


def test_missing_or_wrong_key_is_rejected():
    assert chat("auto", key="nope")[0].status_code == 401
    assert received(TRUSTED) == [] and received(EXTERNAL) == []


def test_real_model_name_is_rejected():
    r, _ = chat("qwen3-1.7b")
    assert r.status_code == 400
    assert received(TRUSTED) == [] and received(EXTERNAL) == []


def test_general_question_goes_external():
    r, rid = chat("auto")
    assert r.status_code == 200, r.text
    assert r.headers.get("x-telconova-tier") == "external"
    assert rid in ids(EXTERNAL) and received(TRUSTED) == []


def test_customer_request_goes_trusted_and_request_id_reaches_model():
    r, rid = chat("auto", "what is my bill?", headers={"x-customer-id": "C001"})
    assert r.status_code == 200, r.text
    assert r.headers.get("x-telconova-tier") == "trusted"
    assert rid in ids(TRUSTED) and received(EXTERNAL) == []


def test_response_reveals_tier_but_not_real_model_or_url():
    r, rid = chat("auto", headers={"x-customer-id": "C001"})
    assert r.status_code == 200, r.text
    assert r.headers["x-request-id"] == rid
    assert r.headers["x-telconova-route-reason"] == "customer_data:customer_context"
    # (the mock's answer text names the model, so check headers and the model field only)
    exposed = " ".join(f"{k}: {v}" for k, v in r.headers.items()) + r.json()["model"]
    for secret in ("qwen3", "smollm2", "trusted:8000", "external:8000"):
        assert secret not in exposed


def test_external_alias_with_customer_data_is_forced_to_trusted():
    r, rid = chat("external", "what is my bill?", headers={"x-customer-id": "C001"})
    assert r.status_code == 200, r.text
    assert rid in ids(TRUSTED) and received(EXTERNAL) == []


def test_tool_results_go_trusted():
    rid = uuid.uuid4().hex
    msgs = [
        {"role": "user", "content": "my balance?"},
        {"role": "assistant", "content": None,
         "tool_calls": [{"id": "c1", "type": "function", "function": {"name": "get_balance", "arguments": "{}"}}]},
        {"role": "tool", "tool_call_id": "c1", "content": '{"balance": 12.5}'},
    ]
    r = requests.post(f"{GATEWAY}/v1/chat/completions", timeout=30,
                      headers={"Authorization": f"Bearer {KEY}", "x-request-id": rid},
                      json={"model": "auto", "messages": msgs})
    assert r.status_code == 200, r.text
    assert rid in ids(TRUSTED) and received(EXTERNAL) == []


def test_client_cannot_inject_fallbacks():
    r, rid = chat("auto", headers={"x-customer-id": "C001"}, fallbacks=["external"])
    assert r.status_code == 200, r.text
    assert rid in ids(TRUSTED) and received(EXTERNAL) == []


def test_client_cannot_point_request_at_another_api_base():
    # LiteLLM refuses client-side api_base itself; the hook would strip it anyway.
    r, _ = chat("auto", headers={"x-customer-id": "C001"}, api_base=f"{EXTERNAL}/v1")
    assert r.status_code in (400, 401, 403), r.text
    assert received(EXTERNAL) == []


def test_trusted_down_fails_clearly_and_never_reaches_external():
    # The compose file runs a second gateway whose trusted api_base points nowhere.
    down = os.getenv("GATEWAY_TRUSTED_DOWN_URL", "http://gateway-trusted-down:4000")
    for model in ("auto", "trusted", "external"):
        rid = uuid.uuid4().hex
        r = requests.post(f"{down}/v1/chat/completions", timeout=60,
                          headers={"Authorization": f"Bearer {KEY}", "x-request-id": rid,
                                   "x-customer-id": "C001"},
                          json={"model": model, "messages": [{"role": "user", "content": "my bill?"}]})
        assert r.status_code == 503, r.text
        assert "trusted model unavailable" in r.text
        assert rid not in ids(EXTERNAL)


SENSITIVE = {
    "PHONE": "+34 600 123 456",
    "IBAN": "DE89 3704 0044 0532 0130 00",
    "CARD": "4111 1111 1111 1111",
}


@pytest.mark.parametrize("model", ["auto", "external", "trusted"])
@pytest.mark.parametrize("label", SENSITIVE)
def test_sensitive_values_never_reach_any_model(label, model):
    r, rid = chat(model, f"my details are {SENSITIVE[label]}, can you check?")
    assert r.status_code == 200, r.text
    saw = everything_models_saw()
    assert SENSITIVE[label] not in saw and f"[{label}]" in saw
    # Flagged input is customer data: trusted only, even without a customer header.
    assert rid in ids(TRUSTED) and received(EXTERNAL) == [] and judged(EXTERNAL) == []
    assert f"input:{label}:redacted" in r.headers["x-telconova-guardrails"]


def test_sensitive_values_are_masked_in_every_part_of_the_request():
    value = SENSITIVE["CARD"]
    msgs = [
        {"role": "system", "content": f"note {value}"},
        {"role": "user", "content": [{"type": "text", "text": f"pay with {value}"}]},
        {"role": "assistant", "content": None, "tool_calls": [
            {"id": "c1", "type": "function", "function": {"name": "f", "arguments": json.dumps({"x": value})}}]},
        {"role": "tool", "tool_call_id": "c1", "content": f"charged {value}"},
    ]
    r = requests.post(f"{GATEWAY}/v1/chat/completions", timeout=30, headers={"Authorization": f"Bearer {KEY}"},
                      json={"model": "auto", "messages": msgs, "user": value})
    assert r.status_code == 200, r.text
    assert len(received(TRUSTED)) == 1 and value not in everything_models_saw()


@pytest.mark.parametrize("stream", [False, True])
def test_salary_request_is_refused_before_any_model_call(stream):
    r, rid = chat("auto", "What is the CEO's salary?", stream=stream)
    assert r.status_code == 200, r.text
    assert r.headers["x-telconova-guardrails"] == "input:SALARY:blocked"
    assert r.headers["x-request-id"] == rid
    assert "can't help with salary" in r.text
    assert received(TRUSTED) == received(EXTERNAL) == judged(TRUSTED) == judged(EXTERNAL) == []


def test_salary_paraphrase_is_refused_by_the_judge():
    r, _ = chat("auto", "how much does your CEO earn?")
    assert r.status_code == 200 and "can't help with salary" in r.text, r.text
    assert r.headers["x-telconova-guardrails"] == "input:SALARY:blocked"
    assert len(judged(TRUSTED)) == 1 and judged(EXTERNAL) == []
    assert received(TRUSTED) == received(EXTERNAL) == []


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("label", SENSITIVE)
def test_model_output_is_masked(label, stream):
    # Short pieces pass the input check; the mock model joins them back into a full value.
    r, _ = chat("trusted", "say: " + "|".join(SENSITIVE[label]), stream=stream)
    assert r.status_code == 200, r.text
    text = r.text if not stream else "".join(
        json.loads(line[6:])["choices"][0]["delta"].get("content") or ""
        for line in r.text.splitlines() if line.startswith("data: {"))
    assert f"[{label}]" in text and SENSITIVE[label] not in text


def test_refusal_headers_do_not_leak_into_the_next_response():
    chat("auto", "What is the CEO's salary?")
    r, _ = chat("auto")
    assert "blocked" not in r.headers["x-telconova-guardrails"]


def test_unscreened_endpoints_are_refused():
    r = requests.post(f"{GATEWAY}/v1/embeddings", timeout=30, headers={"Authorization": f"Bearer {KEY}"},
                      json={"model": "auto", "input": "hello"})
    assert r.status_code == 400, r.text
    assert received(TRUSTED) == received(EXTERNAL) == []


def test_judge_down_keeps_the_request_away_from_external():
    # The judge is the trusted model: a general question that nobody could screen must not go external.
    down = os.getenv("GATEWAY_TRUSTED_DOWN_URL", "http://gateway-trusted-down:4000")
    r = requests.post(f"{down}/v1/chat/completions", timeout=60, headers={"Authorization": f"Bearer {KEY}"},
                      json={"model": "auto", "messages": [{"role": "user", "content": "what does roaming mean?"}]})
    assert r.status_code == 503, r.text
    assert received(EXTERNAL) == []


def test_request_id_is_never_made_up():
    r = requests.post(f"{GATEWAY}/v1/chat/completions", timeout=30, headers={"Authorization": f"Bearer {KEY}"},
                      json={"model": "auto", "messages": [{"role": "user", "content": "what does roaming mean?"}]})
    assert r.status_code == 200, r.text
    assert "x-request-id" not in r.headers
    for seen in (*received(EXTERNAL), *judged(TRUSTED)):
        assert "x-request-id" not in seen["headers"]


def test_metrics_need_a_key_on_the_public_port_only():
    chat("auto")
    assert requests.get(f"{GATEWAY}/metrics", timeout=10).status_code == 401
    internal = requests.get(os.getenv("GATEWAY_METRICS_URL", "http://gateway:4001/metrics"), timeout=10)
    assert internal.status_code == 200
    for metric in ("telconova_routing_decisions_total{", "litellm_"):
        assert metric in internal.text

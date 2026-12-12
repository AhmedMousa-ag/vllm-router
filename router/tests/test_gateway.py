"""End-to-end routing tests: real LiteLLM gateway in front of two mock vLLMs.

Run with:  docker compose -f router/tests/compose.yml up --build --abort-on-container-exit --exit-code-from tests
"""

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

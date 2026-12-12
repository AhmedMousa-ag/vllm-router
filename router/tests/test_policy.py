"""Unit tests for the routing policy (no network)."""

import pytest

from telconova import policy
from telconova.policy import EXTERNAL, TRUSTED, Signals, decide, detect_signals

CUSTOMER = Signals(customer_context=True)
TOOLS = Signals(tool_results=True)
FLAGGED = Signals(guardrail_flagged=True)
NONE = Signals()


@pytest.mark.parametrize("alias", ["auto", "trusted", "external", "AUTO", " External "])
@pytest.mark.parametrize("signals", [CUSTOMER, TOOLS, FLAGGED])
def test_customer_data_always_goes_to_trusted(alias, signals):
    assert decide(alias, signals).tier == TRUSTED


def test_general_question_auto_goes_external():
    d = decide("auto", NONE)
    assert (d.tier, d.reason) == (EXTERNAL, "no_customer_data")


def test_explicit_aliases_without_customer_data():
    assert decide("trusted", NONE).tier == TRUSTED
    assert decide("external", NONE).tier == EXTERNAL


def test_external_request_with_customer_data_is_overridden_and_says_why():
    d = decide("external", Signals(customer_context=True, tool_results=True))
    assert d.tier == TRUSTED
    assert d.reason == "external_denied_customer_data:customer_context+tool_results"


@pytest.mark.parametrize("model", ["qwen3-1.7b", "smollm2-1.7b", "hosted_vllm/qwen3-1.7b", "", "gpt-4"])
def test_real_model_names_and_unknown_aliases_are_rejected(model):
    with pytest.raises(policy.UnknownAlias):
        decide(model, NONE)


def _data(headers=None, messages=None, metadata=None):
    return {"proxy_server_request": {"headers": headers or {}},
            "messages": messages or [{"role": "user", "content": "hi"}],
            "metadata": metadata or {}}


def test_detects_customer_header_case_insensitively():
    assert detect_signals(_data(headers={"X-Customer-Id": "C001"})).customer_context
    assert not detect_signals(_data(headers={"x-customer-id": "  "})).customer_context


def test_detects_tool_results_and_tool_calls():
    tool_msg = [{"role": "user", "content": "bill?"}, {"role": "tool", "content": "{}", "tool_call_id": "1"}]
    call_msg = [{"role": "assistant", "content": None, "tool_calls": [{"id": "1"}]}]
    assert detect_signals(_data(messages=tool_msg)).tool_results
    assert detect_signals(_data(messages=call_msg)).tool_results


def test_detects_guardrail_flag():
    assert detect_signals(_data(metadata={policy.GUARDRAIL_FLAG: True})).guardrail_flagged


def test_plain_question_has_no_signals():
    assert not detect_signals(_data()).customer_data

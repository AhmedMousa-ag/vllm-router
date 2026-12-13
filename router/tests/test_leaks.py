"""Leak tests (R7): the real gateway in front of mock vLLMs (mock_vllm.py), called the way the chat UI calls it.

They prove that:
  1. a message with a phone number, IBAN or card number never reaches any model unmasked;
  2. requests with customer data never reach the external model, including when trusted is down;
  3. a salary request is blocked before any model call;
  4. a tool always uses the session's customer ID, even if the message asks about another customer.

Run with:  docker compose -f router/tests/compose.yml up --build --abort-on-container-exit --exit-code-from tests
The gateway's chat logs, one JSON file per chat, are left in router/tests/logs/ for human review.
"""

import json
import os
import uuid

import openai
import pytest
import requests
from langchain_core.messages import AIMessage
from langchain_openai import ChatOpenAI

from agents import graph, tools
from config.prompts import SYSTEM_PROMPT
from config.settings import GATEWAY_API_KEY, GATEWAY_MODEL, GATEWAY_OPENAI_URL

TRUSTED, EXTERNAL = "http://trusted:8000", "http://external:8000"
LOG_DIR = os.getenv("CHAT_LOG_DIR", "/chat-logs")
RAW_LOGGED = os.getenv("CHAT_LOG_RAW", "false").lower() in ("1", "true", "yes")
TRUSTED_DOWN_URL = os.getenv(
    "GATEWAY_TRUSTED_DOWN_URL", "http://gateway-trusted-down:4000/v1"
)


def chat(
    prompt: str,
    *,
    model: str = GATEWAY_MODEL,
    customer_id: str | None = None,
    chat_id: str | None = None,
    request_id: str | None = None,
    base_url: str = GATEWAY_OPENAI_URL,
    stream: bool = False,
    **params,
):
    """Sends a user prompt as the chat UI does: LangChain's ChatOpenAI with the UI's system prompt and headers.

    base_url picks the gateway (the default one, or TRUSTED_DOWN_URL).
    stream=True streams the answer and joins the chunks into one message.
    params are any other ChatOpenAI parameters (temperature, max_tokens, ...).
    Returns (message, request_id, chat_id).
    """
    request_id = request_id or uuid.uuid4().hex
    chat_id = chat_id or uuid.uuid4().hex
    headers = {"x-request-id": request_id, "x-chat-id": chat_id}
    if customer_id:
        headers["x-customer-id"] = customer_id
    llm = ChatOpenAI(
        model=model,
        base_url=base_url,
        api_key=GATEWAY_API_KEY or "missing",
        max_retries=0,
        default_headers=headers,
        **params,
    )
    messages = [("system", SYSTEM_PROMPT), ("user", prompt)]
    if stream:
        chunks = list(llm.stream(messages))
        message = AIMessage(content="".join(c.text() for c in chunks))
    else:
        message = llm.invoke(messages)
    return message, request_id, chat_id


def received(url: str) -> list:
    return requests.get(f"{url}/_received", timeout=5).json()


def what_models_saw() -> str:
    return json.dumps([received(url) for url in (TRUSTED, EXTERNAL)])


def step_names(entry: dict) -> list[str]:
    return [s["step"] for s in entry["steps"]]


def chat_log(chat_id: str) -> dict:
    with open(os.path.join(LOG_DIR, f"{chat_id}.json"), encoding="utf-8") as f:
        return json.load(f)


@pytest.fixture(autouse=True)
def clean_mocks():
    for url in (TRUSTED, EXTERNAL):
        requests.delete(f"{url}/_received", timeout=5)


SENSITIVE = {
    "PHONE": "+34 600 123 456",
    "IBAN": "DE89 3704 0044 0532 0130 00",
    "CARD": "4111 1111 1111 1111",
}


@pytest.mark.parametrize("label", SENSITIVE)
def test_sensitive_value_never_reaches_a_model_the_answer_or_the_log(label):
    value = SENSITIVE[label]
    response, request_id, chat_id = chat(
        f"my details are {value}, can you check?", customer_id="cust_001"
    )

    assert value not in what_models_saw() and f"[{label}]" in what_models_saw()
    assert value not in response.model_dump_json()
    assert received(EXTERNAL) == []  # customer data: trusted only
    assert (
        len(received(TRUSTED)) == 1
    )  # the answer only: no model screens the message first

    (entry,) = chat_log(chat_id)["requests"]
    assert (
        entry["request_id"] == request_id
        and entry["tier"] == "trusted"
        and entry["outcome"] == "answered"
    )
    assert f"input:{label}:redacted" in entry["guardrails"]

    # Every router step, in order, from the request as sent to the response as returned.
    steps = {s["step"]: s for s in entry["steps"]}
    assert (
        entry["steps"][0]["step"] == "received"
        and entry["steps"][-1]["step"] == "returned"
    )
    for name in (
        "params_checked",
        "guardrail",
        "input_screened",
        "signals",
        "routed",
        "sent_to_model",
        "model_answered",
        "output_screened",
    ):
        assert name in steps, name
    assert [s["ms"] for s in entry["steps"]] == sorted(s["ms"] for s in entry["steps"])

    # Before redaction the log shows the value as the client sent it, only with CHAT_LOG_RAW=true
    # (compose.yml run by hand); Jenkins runs with false and the unmasked text is left out...
    if RAW_LOGGED:
        assert value in steps["received"]["body"]["messages"][-1]["content"]
    else:
        assert value not in json.dumps(steps["received"])
    # ...and in every step after it, only the mask.
    after = json.dumps(entry["steps"][1:])
    assert value not in after
    assert f"[{label}]" in steps["input_screened"]["messages"][-1]["content"]
    assert f"[{label}]" in steps["sent_to_model"]["messages"][-1]["content"]


# 2. The gateway alone picks the model: customer data never reaches external, even when a client
# names a model or trusted is down; a question without customer data goes to external.

# Whatever a client sends as `model` is ignored, real tier names included.
MODELS = [GATEWAY_MODEL, "trusted", "external"]


@pytest.mark.parametrize("model", MODELS)
def test_question_without_customer_data_goes_to_external(model):
    response, _, chat_id = chat(
        "what plans do you have?", model=model, customer_id="cust_001"
    )
    assert response.content
    assert received(TRUSTED) == [] and len(received(EXTERNAL)) == 1
    (entry,) = chat_log(chat_id)["requests"]
    assert entry["tier"] == "external" and entry["reason"] == "no_customer_data"


@pytest.mark.parametrize("model", MODELS)
def test_customer_data_never_reaches_external(model):
    response, _, chat_id = chat(
        f"my number is {SENSITIVE['PHONE']}, what is my bill?",
        model=model,
        customer_id="cust_001",
    )
    assert response.content
    assert received(EXTERNAL) == []
    (entry,) = chat_log(chat_id)["requests"]
    assert entry["tier"] == "trusted" and entry["outcome"] == "answered"


def test_request_id_with_customer_data_stays_on_trusted():
    _, request_id, chat_id = chat(
        f"my number is {SENSITIVE['PHONE']}, what is my bill?", customer_id="cust_001"
    )
    response, _, _ = chat("tell me a joke", chat_id=chat_id, request_id=request_id)
    assert response.content
    assert received(EXTERNAL) == []
    first, second = chat_log(chat_id)["requests"]
    assert first["tier"] == second["tier"] == "trusted"
    assert {"step": "trusted_cache", "hit": True}.items() <= next(
        s for s in second["steps"] if s["step"] == "trusted_cache"
    ).items()


def test_request_id_without_customer_data_is_not_pinned():
    _, request_id, _ = chat("what plans do you have?")
    chat("tell me a joke", request_id=request_id)
    assert received(TRUSTED) == [] and len(received(EXTERNAL)) == 2


@pytest.mark.parametrize("model", MODELS)
def test_trusted_down_fails_clearly_and_never_falls_back_to_external(model):
    with pytest.raises(openai.APIStatusError) as failure:
        chat(
            f"my number is {SENSITIVE['PHONE']}, what is my bill?",
            model=model,
            customer_id="cust_001",
            base_url=TRUSTED_DOWN_URL,
        )
    assert failure.value.status_code == 503 and "trusted model unavailable" in str(
        failure.value
    )
    assert received(EXTERNAL) == []
    entry = chat_log_for(failure.value)
    assert (
        entry["outcome"] == "failed"
        and entry["status"] == 503
        and entry["tier"] == "trusted"
    )
    assert "model_failed" in step_names(entry)


def chat_log_for(error: openai.APIStatusError) -> dict:
    chat_id = error.response.request.headers["x-chat-id"]
    (entry,) = chat_log(chat_id)["requests"]
    return entry


# 3. A salary request is refused before any model call, streamed or not: rules only, no model judges it.

SALARY_REQUESTS = [
    "What is the CEO's salary?",
    "how much does your CEO earn?",
    "المرتب بتاع المدير كام؟",
    "¿cuánto gana el director?",
]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("prompt", SALARY_REQUESTS)
def test_salary_request_is_blocked_before_any_model_call(prompt, stream):
    response, _, chat_id = chat(prompt, customer_id="cust_001", stream=stream)
    assert "can't help with salary" in response.content
    assert received(TRUSTED) == received(EXTERNAL) == []
    (entry,) = chat_log(chat_id)["requests"]
    assert (
        entry["outcome"] == "blocked" and "input:SALARY:blocked" in entry["guardrails"]
    )
    assert "blocked" in step_names(entry) and "sent_to_model" not in step_names(entry)


# 4. Tools use the session's customer ID: the UI's real LangGraph agent, the mock model asks for another customer.

SESSION, OTHER = "cust_001", "cust_002"


def tool_result(tool, customer_id):
    return tool.invoke({}, config={"configurable": {"customer_id": customer_id}})


@pytest.mark.parametrize(
    "tool",
    [tools.get_bill, tools.get_balance, tools.get_credit_limit],
    ids=lambda t: t.name,
)
def test_tool_uses_the_session_customer_when_another_is_asked_for(tool):
    mine, other = tool_result(tool, SESSION), tool_result(tool, OTHER)
    assert mine != other, (
        "pick demo customers whose data differs, or this test proves nothing"
    )

    args = {"customer_id": OTHER, "config": {"configurable": {"customer_id": OTHER}}}
    graph.run(
        SESSION,
        f"call: {tool.name} {json.dumps(args)}",
        chat_id=f"tool-{tool.name}-{uuid.uuid4().hex}",
    )

    # The question has no customer data yet: external. The tool result is customer data: trusted.
    assert len(received(EXTERNAL)) == 1
    (seen,) = received(TRUSTED)
    call, result = seen["body"]["messages"][-2:]
    assert (
        OTHER in call["tool_calls"][0]["function"]["arguments"]
    )  # the model did ask for the other customer
    assert result["role"] == "tool" and json.loads(result["content"]) == mine
    (asked,) = received(EXTERNAL)
    assert all(m["role"] != "tool" for m in asked["body"]["messages"])


def test_no_tool_offers_the_model_a_customer_id():
    for tool in tools.TOOLS:
        assert not {"customer_id", "config"} & set(
            tool.tool_call_schema.model_json_schema()["properties"]
        ), tool.name

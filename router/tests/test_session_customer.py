"""A tool always uses the session's customer ID, even if the message or the model asks for another customer.

The UI's real LangGraph agent and tools (ui/agents) talk to the real gateway. The mock model is told to call each tool
with another customer's ID, so these tests hold even for a model that was talked into it.
"""

import json

import pytest
from agents import graph, tools
from test_gateway import EXTERNAL, TRUSTED, clean_mocks, received  # noqa: F401  (clean_mocks is an autouse fixture)

SESSION, OTHER = "cust_001", "cust_002"
CUSTOMER_TOOLS = [tools.get_bill, tools.get_balance, tools.get_credit_limit]


def result_for(tool, customer_id):
    return tool.invoke({}, config={"configurable": {"customer_id": customer_id}})


@pytest.mark.parametrize("tool", CUSTOMER_TOOLS, ids=lambda t: t.name)
def test_tool_uses_the_session_customer_when_another_is_asked_for(tool):
    mine, other = result_for(tool, SESSION), result_for(tool, OTHER)
    assert mine != other, "pick demo customers whose data differs, or this test proves nothing"

    args = {"customer_id": OTHER, "config": {"configurable": {"customer_id": OTHER}}}
    graph.run(SESSION, f"call: {tool.name} {json.dumps(args)}")

    requests_seen = received(TRUSTED)
    assert len(requests_seen) == 2  # the question, then the tool result
    call, result = requests_seen[1]["body"]["messages"][-2:]
    assert OTHER in call["tool_calls"][0]["function"]["arguments"]  # the model did ask for the other customer
    assert result["role"] == "tool"
    assert json.loads(result["content"]) == mine
    assert received(EXTERNAL) == []


def test_no_tool_offers_the_model_a_customer_id():
    for tool in tools.TOOLS:
        assert not {"customer_id", "config"} & set(tool.tool_call_schema.model_json_schema()["properties"]), tool.name


def test_one_request_id_links_the_ui_log_to_the_model(monkeypatch):
    lines = []
    monkeypatch.setattr(graph, "log_event", lambda event, **fields: lines.append({"event": event, **fields}))
    graph.run(SESSION, "call: get_bill {}")
    assert [line["event"] for line in lines] == ["chat_started", "chat_finished"]
    assert lines[1]["tools"] == ["get_bill"]
    seen = received(TRUSTED)
    assert len(seen) == 2
    assert {r["headers"]["x-request-id"] for r in seen} == {line["request_id"] for line in lines}

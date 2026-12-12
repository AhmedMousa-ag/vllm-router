"""LangGraph agent: system prompt + mock tools + user input, via the gateway."""

import uuid

from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from agents.tools import TOOLS
from config.prompts import CHAT_PROMPT
from config.settings import (
    AGENT_MODEL_ALIAS,
    GATEWAY_API_KEY,
    GATEWAY_OPENAI_URL,
    LLM_TEMPERATURE,
    REQUEST_TIMEOUT_SECONDS,
)


def _agent(customer_id: str, request_id: str):
    # The gateway routes on these headers: x-customer-id marks the request as
    # carrying customer data (trusted tier only); x-request-id traces one
    # message through UI -> gateway -> vLLM.
    llm = ChatOpenAI(
        model=AGENT_MODEL_ALIAS,
        base_url=GATEWAY_OPENAI_URL,
        api_key=GATEWAY_API_KEY or "missing",
        timeout=REQUEST_TIMEOUT_SECONDS,
        temperature=LLM_TEMPERATURE,
        default_headers={"x-customer-id": customer_id, "x-request-id": request_id},
    )
    return create_react_agent(llm, TOOLS)


def run(customer_id: str, message: str) -> str:
    state = _agent(customer_id, uuid.uuid4().hex).invoke(
        {"messages": CHAT_PROMPT.format_messages(message=message)},
        config={
            "configurable": {"customer_id": customer_id, "thread_id": uuid.uuid4().hex}
        },
    )
    return state["messages"][-1].content

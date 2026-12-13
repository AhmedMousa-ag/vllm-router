"""LangGraph agent: system prompt + mock tools + user input, via the gateway."""

import time
import uuid

from langchain_core.messages import ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import create_react_agent

from agents.tools import TOOLS
from config.logs import log_event
from config.prompts import CHAT_PROMPT
from config.settings import (
    AGENT_MODEL_ALIAS,
    GATEWAY_API_KEY,
    GATEWAY_OPENAI_URL,
    LLM_TEMPERATURE,
    REQUEST_TIMEOUT_SECONDS,
)


def _agent(customer_id: str, request_id: str, chat_id: str):
    # The gateway routes on these headers: x-customer-id marks the request as
    # carrying customer data (trusted tier only); x-request-id traces one
    # message through UI -> gateway -> vLLM; x-chat-id groups a conversation's
    # requests into one file of the gateway's chat log.
    llm = ChatOpenAI(
        model=AGENT_MODEL_ALIAS,
        base_url=GATEWAY_OPENAI_URL,
        api_key=GATEWAY_API_KEY or "missing",
        timeout=REQUEST_TIMEOUT_SECONDS,
        temperature=LLM_TEMPERATURE,
        default_headers={
            "x-customer-id": customer_id,
            "x-request-id": request_id,
            "x-chat-id": chat_id,
        },
    )
    return create_react_agent(llm, TOOLS)


def run(customer_id: str, message: str, chat_id: str | None = None) -> str:
    request_id = uuid.uuid4().hex
    chat_id = chat_id or request_id
    start = time.monotonic()
    log_event("chat_started", request_id=request_id, chat_id=chat_id)
    try:
        state = _agent(customer_id, request_id, chat_id).invoke(
            {"messages": CHAT_PROMPT.format_messages(message=message)},
            config={
                "configurable": {
                    "customer_id": customer_id,
                    "thread_id": uuid.uuid4().hex,
                }
            },
        )
    except Exception as e:
        log_event(
            "chat_failed",
            request_id=request_id,
            error=type(e).__name__,
            latency_ms=round((time.monotonic() - start) * 1000),
        )
        raise
    log_event(
        "chat_finished",
        request_id=request_id,
        tools=[m.name for m in state["messages"] if isinstance(m, ToolMessage)],
        latency_ms=round((time.monotonic() - start) * 1000),
    )
    return state["messages"][-1].content

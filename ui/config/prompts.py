"""Prompts used by the agent."""

from langchain_core.prompts import ChatPromptTemplate

# from langchain_core.messages import SystemMessage, HumanMessage

SYSTEM_PROMPT = (
    "You are TelcoNova's customer assistant. Use the available tools to answer "
    "questions about the customer's bill, balance, plan prices and credit limit. "
    "The customer is already identified; never ask for a customer ID."
)

USER_PROMPT = "{message}"

CHAT_PROMPT = ChatPromptTemplate.from_messages(
    [("system", SYSTEM_PROMPT), ("user", USER_PROMPT)]
)

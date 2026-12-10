"""Mock telco tools. customer_id comes from the session (run config), never the LLM."""

import hashlib
from datetime import date, timedelta

from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool

from config.settings import (
    CURRENCY,
    QUOTE_BASE_PRICE,
    QUOTE_PRICE_PER_GB,
    QUOTE_PRICE_PER_INTL_MINUTE,
)


def _customer_id(config: RunnableConfig) -> str:
    return config["configurable"]["customer_id"]


def _seed(customer_id: str) -> int:
    return int(hashlib.sha256(customer_id.encode()).hexdigest(), 16)


@tool
def get_bill(config: RunnableConfig) -> dict:
    """Get the customer's current monthly bill."""
    s = _seed(_customer_id(config))
    due = (date.today().replace(day=1) + timedelta(days=45)).replace(day=15)
    return {
        "amount": round(20 + s % 8000 / 100, 2),
        "currency": CURRENCY,
        "due_date": due.isoformat(),
    }


@tool
def get_balance(config: RunnableConfig) -> dict:
    """Get the customer's current account balance."""
    return {
        "balance": round(_seed(_customer_id(config)) % 5000 / 100, 2),
        "currency": CURRENCY,
    }


@tool
def get_credit_limit(config: RunnableConfig) -> dict:
    """Get the customer's credit limit."""
    return {
        "credit_limit": 100 + (_seed(_customer_id(config)) % 5) * 50,
        "currency": CURRENCY,
    }


@tool
def get_quote(data_gb: int, international_minutes: int = 0) -> dict:
    """Quote the monthly price of a plan with data_gb GB of data and international_minutes international minutes."""
    price = (
        QUOTE_BASE_PRICE
        + data_gb * QUOTE_PRICE_PER_GB
        + international_minutes * QUOTE_PRICE_PER_INTL_MINUTE
    )
    return {
        "plan": f"{data_gb} GB + {international_minutes} intl min",
        "monthly_price": round(price, 2),
        "currency": CURRENCY,
    }


TOOLS = [get_bill, get_balance, get_credit_limit, get_quote]

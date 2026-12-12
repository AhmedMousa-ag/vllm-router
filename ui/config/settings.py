"""Central configuration constants for the UI (overridable via environment)."""

import os

GATEWAY_BASE_URL = os.getenv("GATEWAY_BASE_URL", "http://localhost:4000")
GATEWAY_OPENAI_URL = f"{GATEWAY_BASE_URL}/v1"
HEALTH_ENDPOINT = f"{GATEWAY_BASE_URL}/health"
GATEWAY_API_KEY = os.getenv("GATEWAY_API_KEY", "")
REQUEST_TIMEOUT_SECONDS = int(os.getenv("REQUEST_TIMEOUT_SECONDS", "30"))

# Model alias exposed by the gateway (never a real model name).
AGENT_MODEL_ALIAS = os.getenv("AGENT_MODEL_ALIAS", "trusted")

APP_TITLE = "TelcoNova Assistant"
GRAFANA_URL = os.getenv("GRAFANA_URL", "http://localhost:3000")

# Agents
LLM_TEMPERATURE = float(os.getenv("LLM_TEMPERATURE", "0"))
CURRENCY = "EUR"

# Mock plan pricing (get_quote)
QUOTE_BASE_PRICE = 5.0
QUOTE_PRICE_PER_GB = 0.9
QUOTE_PRICE_PER_INTL_MINUTE = 0.05

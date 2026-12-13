"""Every setting of the gateway in one place: environment variables first, then fixed constants."""

import os

# --- environment ---
# One API key per client: "client=key,client=key" (env file / k8s Secret, never in the repo).
GATEWAY_CLIENT_KEYS = os.getenv("GATEWAY_CLIENT_KEYS", "")
# Prometheus port without auth, kept inside the cluster by k8s/router/gateway.yml.
METRICS_PORT = int(os.getenv("METRICS_PORT", "4001"))
# Where the per-chat JSON logs go, and whether they may hold unmasked text.
CHAT_LOG_DIR = os.getenv("CHAT_LOG_DIR", "logs")
CHAT_LOG_RAW = os.getenv("CHAT_LOG_RAW", "false").lower() in ("1", "true", "yes")
# How long a request ID that once carried customer data stays pinned to the trusted tier.
TRUSTED_CHAT_TTL = int(os.getenv("TRUSTED_CHAT_TTL", "86400"))

# --- request metadata keys ---
META_KEY = "telconova_routing"
GUARD_KEY = "telconova_guardrails"
TRACE_KEY = "telconova_trace"

# --- requests ---
# The endpoints whose input and output the guardrails understand. Others are refused.
CALL_TYPES = frozenset(
    {"completion", "acompletion", "text_completion", "atext_completion"}
)
CHAT_ID_HEADER = "x-chat-id"
# Client headers copied into the chat log's "received" step.
ECHOED_HEADERS = ("x-request-id", "x-chat-id", "x-customer-id", "user-agent")
# LiteLLM's own bookkeeping, added to the request body: not what the client sent, so kept out of the chat log.
UNLOGGED_BODY_KEYS = frozenset({"metadata", "requester_metadata", "litellm_metadata"})

# --- responses ---
# Response fields that can carry model text, masked on the way out.
TEXT_FIELDS = ("content", "reasoning_content", "text")
SALARY_REFUSAL = (
    "I'm sorry, but I can't help with salary or pay information. "
    "I'm happy to help with your bill, balance, plans or credit limit."
)

"""Routing policy: which tier a request may reach. Pure functions, no LiteLLM imports.

Clients ask for an alias, never a real model:
  auto     -> the gateway picks: trusted if the request carries customer data, else external
  trusted  -> always trusted
  external -> external, unless the request carries customer data (then trusted)

Customer data = the logged-in customer (x-customer-id header), tool results in
the conversation, or input the guardrails flagged. Such requests go to trusted
only; if trusted is down they fail, they are never re-routed to external.
"""

from dataclasses import dataclass, field

TRUSTED = "trusted"
EXTERNAL = "external"
AUTO = "auto"
ALIASES = frozenset({AUTO, TRUSTED, EXTERNAL})

CUSTOMER_HEADER = "x-customer-id"
REQUEST_ID_HEADER = "x-request-id"
# Set in request metadata by the guardrail hook (which runs before routing).
GUARDRAIL_FLAG = "guardrail_flagged"

# Request-body keys a client could use to reach another model or endpoint
# behind the gateway's back. Removed before the request is routed.
FORBIDDEN_CLIENT_PARAMS = (
    "fallbacks",
    "context_window_fallbacks",
    "content_policy_fallbacks",
    "api_base",
    "base_url",
    "api_key",
    "custom_llm_provider",
    "mock_response",
)


class UnknownAlias(ValueError):
    pass


@dataclass(frozen=True)
class Signals:
    customer_context: bool = False
    tool_results: bool = False
    guardrail_flagged: bool = False

    @property
    def customer_data(self) -> bool:
        return self.customer_context or self.tool_results or self.guardrail_flagged

    def names(self) -> list[str]:
        return [n for n in ("customer_context", "tool_results", "guardrail_flagged") if getattr(self, n)]


@dataclass(frozen=True)
class Decision:
    requested: str
    tier: str
    reason: str
    signals: Signals = field(default_factory=Signals)


def _header(headers: dict, name: str) -> str:
    for k, v in (headers or {}).items():
        if k.lower() == name:
            return str(v).strip()
    return ""


def detect_signals(data: dict) -> Signals:
    headers = (data.get("proxy_server_request") or {}).get("headers") or {}
    metadata = data.get("metadata") or {}
    messages = data.get("messages") or []
    tool_results = any(
        isinstance(m, dict)
        and (m.get("role") in ("tool", "function") or m.get("tool_calls"))
        for m in messages
    )
    return Signals(
        customer_context=bool(_header(headers, CUSTOMER_HEADER)),
        tool_results=tool_results,
        guardrail_flagged=bool(metadata.get(GUARDRAIL_FLAG)),
    )


def decide(requested: str, signals: Signals) -> Decision:
    alias = (requested or "").strip().lower()
    if alias not in ALIASES:
        raise UnknownAlias(f"unknown model alias {requested!r}; use one of {sorted(ALIASES)}")

    if signals.customer_data:
        reason = "customer_data:" + "+".join(signals.names())
        if alias == EXTERNAL:
            reason = "external_denied_" + reason
        return Decision(alias, TRUSTED, reason, signals)
    if alias == TRUSTED:
        return Decision(alias, TRUSTED, "client_requested_trusted", signals)
    if alias == EXTERNAL:
        return Decision(alias, EXTERNAL, "client_requested_external", signals)
    return Decision(alias, EXTERNAL, "no_customer_data", signals)


def request_id(data: dict) -> str:
    headers = (data.get("proxy_server_request") or {}).get("headers") or {}
    return _header(headers, REQUEST_ID_HEADER)
